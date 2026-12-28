"""AC-305: one shared checkpoint before each protected remote effect (plan 08-03).

Offline; fakes and fabricated values only. The checkpoint runs against a fake comment
provider, a fake permission reader and a real temporary directory; the real store runs
under a real creation lock. Every "effect" is a counter: nothing is dispatched.
Effects performed inside a launched role subprocess are gated only before and after the
launch and stay ungated and UNKNOWN (U-12, P-04 accepted); the permission check-to-effect
race, real permission-query identity and real delivery authenticity stay UNKNOWN
(U-06, U-07, U-10). Contract only (fake executor); real cmd_publish re-entry not changed (P8-D2).
"""

import contextlib
import io
import json
import runpy
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from nomination_fixtures import (FIRST_COMMENT, FakePermissionReader, FakeProvider, fixture_allowlist_check,
                                 offline_effect_guard)
from test_nomination_invalidation import Sandbox
import _effect_checkpoint
import _nomination_store
from _effect_checkpoint import CheckpointRefused, bind_digest, effect_checkpoint, effect_name
from _nomination_authority import CONFIRMED, STARTED, UNKNOWN


class CheckpointTestCase(unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        _effect_checkpoint.reset()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_effect_checkpoint.reset)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        self.dispatched = []

    # ---- helpers ------------------------------------------------------------

    def box_and_job(self, name="box", index=0):
        box = Sandbox(self, name)
        job, nomination = box.add_job(index)
        box.nomination = nomination
        _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
        return box, job

    @staticmethod
    def digest(job, effect_class, label="a"):
        return bind_digest(effect_class, job["id"], {"label": label})

    def refused(self, category, job, effect_class, digest, phase="before"):
        with self.assertRaises(CheckpointRefused) as caught:
            effect_checkpoint(job, effect_class, digest, phase)
        self.assertEqual(caught.exception.category, category)

    def protected_effect(self, job, effect_class, label):
        """A fake protected effect: checkpoint, then the (counted) effect, then the outcome."""
        digest = self.digest(job, effect_class, label)
        evidence = effect_checkpoint(job, effect_class, digest, "before")
        self.dispatched.append(label)
        effect_checkpoint(job, effect_class, digest, "confirm")
        return evidence

    @staticmethod
    def ledger(box, job):
        return box.raw(job)["ledger"]

    # ---- the seven Task 1 tests ---------------------------------------------

    def test_scenario_unbound_effect_permission(self):
        box, job = self.box_and_job()
        baseline = (list(box.provider.requested), list(box.reader.asked))  # setup validated the nomination once
        good = self.digest(job, "push")
        for digest in (None, "", "abc", "A" * 64, 7):
            with self.subTest(digest=digest):
                self.refused("unbound effect", job, "push", digest)
        with self.subTest("unknown effect class"):
            self.refused("invalid effect", job, "bogus", good)
        with self.subTest("unknown phase"):
            self.refused("invalid effect", job, "push", good, "sideways")
        self.assertEqual(((box.provider.requested, box.reader.asked), self.dispatched), (baseline, []))
        with self.subTest("no bound permission snapshot: unconfigured context"):
            _effect_checkpoint.reset()
            self.refused("unconfigured", job, "push", good)
            self.assertEqual((box.provider.requested, box.reader.asked), baseline)
        with self.subTest("positive control: a bound effect passes with evidence tied to its digest"):
            _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
            evidence = effect_checkpoint(job, "push", good, "before")
            self.assertEqual((evidence.action_digest, evidence.effect_class, evidence.job_id),
                             (good, "push", job["id"]))
            self.assertEqual(evidence.eligibility, (("allowlisted", True), ("role", "write")))
            self.assertEqual(self.ledger(box, job), {effect_name("push", good): STARTED})
            self.assertEqual(box.reader.asked, [evidence.author_id])

    def test_scenario_pause_on_permission_loss(self):
        box, job = self.box_and_job()
        self.protected_effect(job, "push", "first")
        first = effect_name("push", self.digest(job, "push", "first"))
        self.assertEqual(self.ledger(box, job), {first: CONFIRMED})
        box.reader.role = "read"
        self.refused("eligibility lost", job, "pr_create", self.digest(job, "pr_create", "second"))
        state = box.authority.load(job)
        self.assertEqual((state["paused"], state["pause_reason"]), (True, "eligibility lost"))
        self.assertEqual(state["ledger"], {first: CONFIRMED})  # first stays recorded, no second entry
        self.assertEqual(self.dispatched, ["first"])
        with self.subTest("a paused job refuses every later effect and dispatches no replacement"):
            box.reader.role = "write"
            self.refused("paused", job, "pr_create", self.digest(job, "pr_create", "third"))
            self.refused("paused", job, "push", self.digest(job, "push", "first"))
            self.assertEqual(self.dispatched, ["first"])
        with self.subTest("uncertain permission pauses too"):
            other, other_job = self.box_and_job("other", 1)
            other.reader.error = RuntimeError("fixture permission read failed")
            self.refused("permission uncertain", other_job, "push", self.digest(other_job, "push"))
            self.assertEqual(other.authority.load(other_job)["pause_reason"], "eligibility lost")

    def test_scenario_edit_while_a_job_runs(self):
        for how in ("edit", "delete"):
            with self.subTest(how=how):
                box, job = self.box_and_job(how, 0 if how == "edit" else 1)
                comment = box.nomination.comment_id
                self.protected_effect(job, "push", "before-the-change")
                if how == "edit":
                    box.provider.edit(comment, "/factory run --now", box.clock.now + 5)
                    expected = "nomination edited"
                else:
                    box.provider.delete(comment)
                    expected = "nomination deleted"
                dispatched = list(self.dispatched)
                self.refused(expected, job, "merge", self.digest(job, "merge", "after-the-change"))
                state = box.authority.load(job)
                self.assertEqual((state["paused"], state["pause_reason"]), (True, expected))
                self.assertEqual(self.dispatched, dispatched)  # nothing further was dispatched
                self.assertNotIn(effect_name("merge", self.digest(job, "merge", "after-the-change")),
                                 state["ledger"])
        with self.subTest("unavailable re-fetch also blocks"):
            box, job = self.box_and_job("unavailable", 2)
            box.provider.unavailable = True
            self.refused("re-fetch unavailable", job, "push", self.digest(job, "push"))
            self.assertEqual(box.authority.load(job)["pause_reason"], "re-fetch unavailable")

    def test_scenario_role_subprocess_boundary(self):
        def launch(job, digest, launcher):
            """The shape of the real boundary: checkpoint, launch, checkpoint (in a finally)."""
            effect_checkpoint(job, "launch", digest, "before")
            try:
                launcher()
            finally:
                effect_checkpoint(job, "launch", digest, "after")

        calls = []
        with self.subTest("positive control: an intact launch is confirmed"):
            box, job = self.box_and_job("intact", 0)
            digest = self.digest(job, "launch")
            launch(job, digest, lambda: calls.append("launched"))
            self.assertEqual(calls, ["launched"])
            self.assertEqual(self.ledger(box, job), {effect_name("launch", digest): CONFIRMED})
        with self.subTest("loss before the launch blocks it"):
            box, job = self.box_and_job("before", 1)
            box.provider.edit(box.nomination.comment_id, "/factory run --now", box.clock.now + 5)
            launches = []
            with self.assertRaises(CheckpointRefused) as caught:
                effect_checkpoint(job, "launch", self.digest(job, "launch"), "before")
                launches.append("launched")  # never reached
            self.assertEqual((caught.exception.category, launches), ("nomination edited", []))
            self.assertTrue(box.authority.load(job)["paused"])
        for name, index, change, expected in (
                ("edit during the launch", 2, lambda box: box.provider.edit(
                    box.nomination.comment_id, "/factory run --now", box.clock.now + 5), "nomination edited"),
                ("deletion during the launch", 3, lambda box: box.provider.delete(box.nomination.comment_id),
                 "nomination deleted"),
                ("permission loss during the launch", 4, lambda box: setattr(box.reader, "role", "read"),
                 "eligibility lost")):
            with self.subTest(name):
                box, job = self.box_and_job(f"during-{index}", index)
                digest = self.digest(job, "launch")
                with self.assertRaises(CheckpointRefused) as caught:
                    launch(job, digest, lambda: change(box))
                self.assertEqual(caught.exception.category, expected)
                state = box.authority.load(job)
                self.assertTrue(state["paused"])
                # the launch and every effect inside it are ungated and UNKNOWN, never CONFIRMED
                self.assertEqual(state["ledger"], {effect_name("launch", digest): UNKNOWN})

    def test_pause_side_unknown_outcome(self):
        box, job = self.box_and_job()
        digest = self.digest(job, "push", "left-started")
        effect_checkpoint(job, "push", digest, "before")  # begun, never confirmed (a crash or failure)
        name = effect_name("push", digest)
        self.assertEqual(self.ledger(box, job), {name: STARTED})
        for attempt in range(2):
            with self.subTest(attempt=attempt):
                self.refused("unconfirmed effect", job, "pr_create", self.digest(job, "pr_create", "next"))
                self.assertEqual(self.ledger(box, job), {name: UNKNOWN})
        self.assertEqual(self.dispatched, [])
        with self.subTest("a job that is also paused stays paused with the outcome UNKNOWN"):
            box.reader.role = "read"
            # the unknown outcome is reported first; the pause flag is left exactly as it is
            self.refused("unconfirmed effect", job, "pr_create", self.digest(job, "pr_create", "later"))
            box.authority.pause(job, "eligibility lost", revision=box.authority.load(job)["revision"])
            self.refused("unconfirmed effect", job, "push", self.digest(job, "push", "again"))
            state = box.authority.load(job)
            self.assertEqual((state["paused"], state["ledger"][name]), (True, UNKNOWN))
        with self.subTest("the same effect is never replayed"):
            self.refused("unconfirmed effect", job, "push", digest)

    def test_checkpoint_inactive_for_legacy_job(self):
        provider, reader = FakeProvider(), FakePermissionReader("write")
        provider.seed(FIRST_COMMENT)
        legacy = {"id": "001-legacy-job", "issue": 301, "stage": "build"}
        store = Sandbox(self).store
        for configured in (False, True):
            if configured:
                _effect_checkpoint.configure(store, provider, reader, fixture_allowlist_check)
            for effect_class in _effect_checkpoint.EFFECT_CLASSES:
                for phase in _effect_checkpoint.PHASES:
                    with self.subTest(configured=configured, effect_class=effect_class, phase=phase):
                        self.assertIsNone(effect_checkpoint(legacy, effect_class, None, phase))
        self.assertEqual((provider.reads, provider.requested, reader.reads, reader.asked), (0, [], 0, []))

    def test_checkpoint_fails_closed_on_unreadable_authority(self):
        box, job = self.box_and_job()
        self.protected_effect(job, "push", "control")  # positive control: readable authority passes
        self.assertEqual(self.dispatched, ["control"])
        path = box.authority_path(job)
        for name, content in (("garbage", b"{not json"), ("empty", b""), ("wrong shape", b"[]\n")):
            with self.subTest(name):
                path.write_bytes(content)
                path.chmod(0o600)
                asked = len(box.reader.asked)
                self.refused("authority unreadable", job, "pr_create", self.digest(job, "pr_create", name))
                self.assertEqual(self.dispatched, ["control"])
                self.assertEqual(len(box.reader.asked), asked)  # nothing was read after the refusal
        with self.subTest("malformed marker"):
            self.refused("authority unreadable", {**job, "nomination": {"key": "nope"}}, "push",
                         self.digest(job, "push", "marker"))
        with self.subTest("store not configured for a marked job"):
            _nomination_store.reset_gate()
            self.refused("authority unreadable", job, "push", self.digest(job, "push", "store"))
        self.assertEqual(self.dispatched, ["control"])

    # ---- the push-to-pull-request gap, through a runpy copy of the real cmd_publish -------------

    def publish_case(self, name, index, *, after_push=None, bound=True):
        """Run the real cmd_publish with fakes assigned through its own globals.

        The job script is loaded with runpy.run_path (not through with_job_intake, which re-executes
        it on every call and would discard fakes); fakes are assigned into cmd_publish.__globals__
        (assigning into the dictionary run_path returns would not reach the functions). The checkpoint
        context lives in _effect_checkpoint, a normally imported module that persists in sys.modules.
        """
        box, job = self.box_and_job(name, index)
        folder = self.directory / f"job-{name}"
        folder.mkdir()
        head, base = "a" * 40, "b" * 40
        if not bound:
            job = {key: value for key, value in job.items() if key != "nomination"}
        job.update(pipeline="nominated", stage="build", branch=f"factory/{job['id']}", title="Fixture",
                   worktree=str(folder / "worktree"),
                   candidate={"publication": "not-started", "head": head, "base": base})
        approval = folder / "approval.json"
        approval.write_text(json.dumps({"publish": True, "issue": job["issue"], "branch": job["branch"],
                                        "head": head, "repository": "owner/repo", "operator": "fixture-operator"}))
        namespace = runpy.run_path(str(ROOT / "factory" / "bin" / "job"))
        publish = namespace["cmd_publish"]
        scope = publish.__globals__
        record = types.SimpleNamespace(box=box, job=job, pushes=[], pr_creates=[], git_calls=[], saves=[],
                                       pushed=False, pr_exists=False, error=None, output="")

        def git(_job, *args, check=True):
            record.git_calls.append(args)
            if args[:2] == ("status", "--porcelain"):
                out = ""
            elif args[0] == "branch":
                out = job["branch"]
            elif args[:2] == ("rev-parse", "HEAD"):
                out = head
            elif args[0] == "rev-parse":
                out = base
            elif args[0] == "ls-remote" and args[-1] == f"refs/heads/{scope['BASE']}":
                out = f"{base}\t{args[-1]}"
            elif args[0] == "ls-remote":
                out = f"{head}\t{args[-1]}" if record.pushed else ""
            elif args[0] == "push":
                record.pushes.append(args)
                record.pushed = True
                if after_push is not None:
                    after_push(record)
                out = ""
            else:
                raise AssertionError(f"unexpected git call {args}")
            return types.SimpleNamespace(stdout=out, stderr="", returncode=0)

        def gh(*args):
            if args[:2] == ("pr", "create"):
                record.pr_creates.append(args)
                record.pr_exists = True
                return ""
            if args[0] == "api":
                return "fixture-operator\n"
            raise AssertionError(f"unexpected gh call {args}")

        def gh_json(*args):
            if args[:2] == ("issue", "view"):
                return {"state": "OPEN", "number": job["issue"]}
            if args[:2] == ("pr", "list"):
                return [{"number": 9, "url": "https://example.invalid/pull/9", "headRefOid": head,
                         "baseRefName": scope["BASE"], "isCrossRepository": False}] if record.pr_exists else []
            raise AssertionError(f"unexpected gh_json call {args}")

        fakes = {"git": git, "gh": gh, "gh_json": gh_json, "origin_repository": lambda _job: "owner/repo",
                 "job_dir": lambda _id: folder,
                 "save_intent": lambda j: record.saves.append(("intent", j["candidate"]["publication"])),
                 "save_confirmation": lambda j: record.saves.append(("confirmation", j["candidate"]["publication"]))}

        def call():
            with patch.dict(scope, fakes), contextlib.redirect_stdout(io.StringIO()) as out:
                try:
                    publish(job, str(approval))
                except (scope["Refused"], CheckpointRefused) as error:
                    record.error = str(error)
                record.output = out.getvalue()
            return record

        record.call = call
        return record

    def assert_gap_blocked(self, record, expected_category):
        """The shared outcome of a loss between the push and the pull-request creation."""
        self.assertEqual(record.error, f"effect checkpoint refused: {expected_category}")
        self.assertEqual(len(record.pushes), 1)  # the push ran once and is never repeated
        self.assertEqual(record.pr_creates, [])  # the pull request was never created
        # no rollback or replacement: the only state-changing git call is that one push
        changing = [c for c in record.git_calls if c[0] in {"push", "reset", "checkout", "clean", "update-ref"}]
        self.assertEqual(changing, [record.pushes[0]])
        self.assertEqual(record.job["candidate"]["publication"], "push-started")  # state machine unchanged
        self.assertEqual(record.saves, [("intent", "push-started")])  # pr-started was never reached
        state = record.box.authority.load(record.job)
        self.assertTrue(state["paused"])
        # the ledger shows the push confirmed and no pr_create entry at all (not started)
        self.assertEqual(len(state["ledger"]), 1)
        (name, status), = state["ledger"].items()
        self.assertTrue(name.startswith("push-"))
        self.assertEqual(status, CONFIRMED)
        return state

    def test_scenario_permission_loss_between_push_and_pull_request_creation(self):
        with self.subTest("positive control: without a loss the publication completes"):
            record = self.publish_case("whole", 0).call()
            self.assertIsNone(record.error)
            self.assertEqual((len(record.pushes), len(record.pr_creates)), (1, 1))
            self.assertEqual(record.job["candidate"]["publication"], "confirmed")
            self.assertEqual(sorted(record.box.raw(record.job)["ledger"].values()), [CONFIRMED, CONFIRMED])
        with self.subTest("eligibility lost after the push"):
            record = self.publish_case("lost", 1, after_push=lambda r: setattr(r.box.reader, "role", "read")).call()
            state = self.assert_gap_blocked(record, "eligibility lost")
            self.assertEqual(state["pause_reason"], "eligibility lost")
        with self.subTest("permission uncertain after the push"):
            record = self.publish_case("uncertain", 2, after_push=lambda r: setattr(
                r.box.reader, "error", RuntimeError("fixture permission read failed"))).call()
            self.assert_gap_blocked(record, "permission uncertain")
        with self.subTest("re-entry is unchanged: the existing refusal to continue still applies"):
            again = record.call()
            self.assertIn("publication already started", again.error)
            self.assertEqual(len(record.pushes), 1)
        with self.subTest("legacy job: cmd_publish makes zero checkpoint reads and behaves as before"):
            spy_provider, spy_reader = FakeProvider(), FakePermissionReader("write")
            record = self.publish_case("legacy", 3, bound=False)
            _effect_checkpoint.configure(record.box.store, spy_provider, spy_reader, fixture_allowlist_check)
            self.assertNotIn("nomination", record.job)
            record.call()
            self.assertIsNone(record.error)
            self.assertEqual((len(record.pushes), len(record.pr_creates)), (1, 1))
            self.assertEqual(record.job["candidate"]["publication"], "confirmed")
            self.assertEqual((spy_provider.reads, spy_reader.reads), (0, 0))

    def test_scenario_edit_between_push_and_pull_request_creation(self):
        with self.subTest("edit after the push"):
            record = self.publish_case("edited", 0, after_push=lambda r: r.box.provider.edit(
                r.box.nomination.comment_id, "/factory run --now", r.box.clock.now + 5)).call()
            state = self.assert_gap_blocked(record, "nomination edited")
            self.assertEqual(state["pause_reason"], "nomination edited")
        with self.subTest("deletion after the push"):
            record = self.publish_case("deleted", 1, after_push=lambda r: r.box.provider.delete(
                r.box.nomination.comment_id)).call()
            state = self.assert_gap_blocked(record, "nomination deleted")
            self.assertEqual(state["pause_reason"], "nomination deleted")
        with self.subTest("unavailable re-fetch after the push"):
            record = self.publish_case("unavailable", 2, after_push=lambda r: setattr(
                r.box.provider, "unavailable", True)).call()
            self.assert_gap_blocked(record, "re-fetch unavailable")


if __name__ == "__main__":
    unittest.main()
