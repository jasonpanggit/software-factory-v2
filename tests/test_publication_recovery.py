"""Combined publication proof with independent synthetic remote state."""

import copy
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "factory" / "bin"))
import _draft_recovery as draft
import _merge_recovery as merge
import _push_recovery as push
import _ready_recovery as ready
from _proof import evidence_digest
from _validation_state import ValidationError, locked_run, new_run, propose, read_run, save_run


OPERATIONS = ("first-push", "create-draft", "mark-ready", "merge-ready")
RESULTS = ("push-ref-confirmed", "draft-confirmed", "ready-confirmed", "merge-confirmed")
REPO, BRANCH, BASE = "example/sandbox", "fixture", "main"
HEAD, BASE_SHA, COMMIT = "a" * 40, "b" * 40, "e" * 40
JOB, PR, PR_ID = "001-fixture", 9, "PR_fixture"
ACTOR = {"actor_type": "User", "actor_id": 7}
CHECKS = {"checks_digest": "c" * 64, "review_digest": "d" * 64}


class RemoteFixture:
    def __init__(self):
        self.head = None
        self.base_sha = BASE_SHA
        self.pull = None
        self.events = []
        self.writes = Counter()
        self.lose_response = None
        self.ambiguous_draft = False
        self.ready_boundary = 10
        self.merge_event = None

    def effect(self, slot):
        self.writes[slot] += 1
        if self.lose_response == slot:
            raise ConnectionError("synthetic lost response")

    def push(self, expected, *, expected_previous, attempt):
        if expected_previous is not None or self.head is not None or not attempt:
            raise AssertionError("invalid synthetic push")
        self.head = expected["head"]
        self.effect(0)

    def read_push(self, repository, ref, base_ref):
        return {"repository": REPO, "ref": f"refs/heads/{BRANCH}", "head": self.head,
                "base_ref": f"refs/heads/{BASE}", "base_sha": self.base_sha}

    def create(self, expected):
        if self.pull is not None:
            raise AssertionError("duplicate synthetic draft")
        self.pull = {**expected, "number": PR, "pr_id": PR_ID}
        self.effect(1)

    def read_draft(self, repository, branch):
        pulls = [self.pull] if self.pull is not None else []
        if self.ambiguous_draft:
            pulls *= 2
        return copy.deepcopy({"ref": (f"refs/heads/{BRANCH}", self.head),
                              "base_sha": self.base_sha, "pulls": pulls})

    def identity(self):
        return {"repository": REPO, "pr": self.pull["number"], "pr_id": self.pull["pr_id"],
                "head": self.head, "base": self.pull["base"]}

    def ready(self, expected, *, attempt):
        self.pull["draft"] = False
        self.events = [{**self.identity(), **ACTOR, "kind": "ready", "sequence": 11}]
        self.effect(2)

    def read_ready(self, repository, pr_id, boundary):
        return copy.deepcopy({"complete": True, "boundary": self.ready_boundary,
                              "base_sha": self.base_sha, "events": self.events,
                              "pr": {**self.identity(), "state": self.pull["state"],
                                     "draft": self.pull["draft"]}})

    def merge(self, expected, *, attempt):
        self.pull["state"] = "MERGED"
        self.merge_event = {**self.merge_identity(), **ACTOR, "id": "event_9", "commit": COMMIT}
        self.effect(3)

    def merge_identity(self):
        identity = self.identity()
        base = identity.pop("base")
        return {**identity, "base_ref": f"refs/heads/{base}"}

    def read_merge(self, repository, pr, base_ref):
        identity = self.merge_identity()
        if self.merge_event is None:
            return {**identity, **ACTOR, **CHECKS, "base_sha": self.base_sha, "method": "merge",
                    "state": self.pull["state"], "draft": self.pull["draft"]}
        return {"pr": {**identity, "state": self.pull["state"]}, "commit": COMMIT, "tip": COMMIT,
                "events": [dict(self.merge_event)], "parents": [self.base_sha, self.head],
                "ancestry": {"repository": REPO, "ref": f"refs/heads/{BASE}",
                             "ancestor": COMMIT, "tip": COMMIT, "contains": True}}


def approve_fixture(action):
    """Separate synthetic approver: sign the displayed action, not executor state."""
    return {"approved": True, "action_id": action["id"], "digest": action["digest"]}


class PublicationRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "run.json"
        for target in ("socket.socket", "subprocess.Popen"):
            guard = patch(target, side_effect=AssertionError("real transport invoked"))
            guard.start()
            self.addCleanup(guard.stop)

    def reset(self):
        run = new_run(REPO, "operator", 1, "gpt-6-luna", BASE, {"name": "checks", "app_id": 42})
        run.update(version=3, combined_recovery=True, push_recovery=True, draft_recovery=True,
                   ready_recovery=True, merge_recovery=True)
        run["scenarios"][run["scenario"]]["job"] = JOB
        save_run(self.path, run)
        draft._save_job(self.path, {"id": JOB, "publication": "not-started", "branch": BRANCH,
                                    "head": HEAD, "pr": None})
        self.remote = RemoteFixture()
        self.steps = (
            (push.first_push, push.reconcile_push, self.remote.push, self.remote.read_push),
            (draft.create_draft, draft.reconcile_draft, self.remote.create, self.remote.read_draft),
            (ready.mark_ready, ready.reconcile_ready, self.remote.ready, self.remote.read_ready),
            (merge.merge_ready, merge.reconcile_merge, self.remote.merge, self.remote.read_merge),
        )

    def proposed(self, slot, **changes):
        with locked_run(self.path) as run:
            ctx = {"job": JOB, "head": HEAD, "base_sha": BASE_SHA}
            if slot < 2:
                ctx["job_digest"] = evidence_digest(draft._job(self.path))
            if slot == 0:
                ctx["previous_head"] = None
            elif run["history"]:
                ctx["predecessor"] = evidence_digest(run["history"][-1])
            if slot >= 2:
                ctx.update(pr=PR, pr_id=PR_ID, **ACTOR)
            if slot == 2:
                ctx["boundary"] = 10
            if slot == 3:
                ctx.update(method="merge", **CHECKS)
            action = propose(run, OPERATIONS[slot], run["scenario"], {**ctx, **changes})
            save_run(self.path, run)
        return approve_fixture(action)

    def execute(self, slot, approval):
        start, _, write, read = self.steps[slot]
        return start(self.path, approval, write, read)

    def resume(self, slot):
        _, reconcile, _, read = self.steps[slot]
        return reconcile(self.path, read)

    def advance_to(self, slot):
        for prior in range(slot):
            self.assertEqual(self.execute(prior, self.proposed(prior)), RESULTS[prior])

    def test_clean_and_lost_response_at_each_write(self):
        for crash in (None, *range(4)):
            with self.subTest(crash=crash):
                self.reset()
                self.remote.lose_response = crash
                for slot in range(4):
                    result = self.execute(slot, self.proposed(slot))
                    if slot == crash:
                        self.assertTrue(result.endswith("dispatch-unconfirmed")
                                        or result == "draft-create-unconfirmed")
                        self.assertEqual(read_run(self.path)["cursor"], slot)
                        self.assertEqual(self.resume(slot), RESULTS[slot])
                        self.assertEqual(self.resume(slot), RESULTS[slot])
                    else:
                        self.assertEqual(result, RESULTS[slot])
                run = read_run(self.path)
                self.assertEqual(run["cursor"], 4)
                self.assertEqual([item["operation"] for item in run["history"]], list(OPERATIONS))
                self.assertEqual(self.remote.writes, Counter({slot: 1 for slot in range(4)}))
                self.assertEqual(run["history"][-1]["merge_confirmation"]["commit"], COMMIT)

    def test_wrong_approvals_leave_each_pending_action_unchanged(self):
        for slot in range(4):
            with self.subTest(slot=slot):
                self.reset()
                self.advance_to(slot)
                approval = self.proposed(slot)
                prior = read_run(self.path)
                with self.assertRaisesRegex(ValidationError, "approval does not match"):
                    self.execute(slot, {**approval, "action_id": "stale"})
                self.assertEqual(read_run(self.path), prior)
                self.assertEqual(self.remote.writes[slot], 0)

    def test_wrong_successor_identity_or_fresh_state_blocks_dispatch(self):
        for slot, change in ((1, "base"), (2, "head"), (2, "identity"),
                             (2, "already-ready"), (3, "base"), (3, "draft"), (3, "identity")):
            with self.subTest(slot=slot, change=change):
                self.reset()
                self.advance_to(slot)
                if change == "identity":
                    approval = self.proposed(slot, pr_id="PR_other")
                    with self.assertRaisesRegex(ValidationError, "identity differs"):
                        self.execute(slot, approval)
                else:
                    approval = self.proposed(slot)
                    if change == "base":
                        self.remote.base_sha = "f" * 40
                    elif change == "head":
                        self.remote.head = "f" * 40
                    else:
                        self.remote.pull["draft"] = change == "draft"
                    self.assertTrue(self.execute(slot, approval).endswith("unconfirmed"))
                self.assertEqual(read_run(self.path)["cursor"], slot)
                self.assertEqual(self.remote.writes[slot], 0)

    def test_ambiguous_draft_blocks_ready_dispatch(self):
        self.reset()
        self.advance_to(1)
        self.remote.lose_response = 1
        self.execute(1, self.proposed(1))
        self.remote.ambiguous_draft = True
        self.assertEqual(self.resume(1), "draft-match-not-unique")
        with self.assertRaises(ValidationError):
            self.proposed(2)
        self.assertEqual(read_run(self.path)["cursor"], 1)
        self.assertEqual(self.remote.writes, Counter({0: 1, 1: 1}))

    def test_ambiguous_evidence_at_other_slots_blocks_without_replay(self):
        for slot in (0, 2, 3):
            with self.subTest(slot=slot):
                self.reset()
                self.advance_to(slot)
                self.remote.lose_response = slot
                approval = self.proposed(slot)
                self.execute(slot, approval)
                if slot == 0:
                    self.remote.head = None
                elif slot == 2:
                    self.remote.events *= 2
                else:
                    self.remote.merge_event["actor_id"] = 8
                self.assertTrue(self.resume(slot).endswith("unconfirmed"))
                with self.assertRaises(ValidationError):
                    self.execute(slot, approval)
                if slot < 3:
                    with self.assertRaises(ValidationError):
                        self.proposed(slot + 1)
                self.assertEqual(read_run(self.path)["cursor"], slot)
                self.assertEqual(self.remote.writes, Counter({i: 1 for i in range(slot + 1)}))

    def test_crash_after_each_intent_before_effect_blocks_successor(self):
        for slot, module in enumerate((push, draft, ready, merge)):
            with self.subTest(slot=slot):
                self.reset()
                self.advance_to(slot)
                approval = self.proposed(slot)

                def interrupt(path, run):
                    save_run(path, run)
                    raise SystemExit

                with patch.object(module, "save_run", side_effect=interrupt):
                    with self.assertRaises(SystemExit):
                        self.execute(slot, approval)
                self.assertTrue(self.resume(slot).endswith(("unconfirmed", "not-unique")))
                if slot < 3:
                    with self.assertRaises(ValidationError):
                        self.proposed(slot + 1)
                self.assertEqual(read_run(self.path)["cursor"], slot)
                self.assertEqual(self.remote.writes, Counter({i: 1 for i in range(slot)}))
