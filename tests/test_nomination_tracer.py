"""Tracer for the Phase 8 nomination contract. Offline; fakes and fabricated values only.

Fixture-only composition: the production executor never passes a nomination, so
this path is reachable only through tests/nomination_fixtures.py. It proves the
contract against fakes; it is NOT a usable production nomination path (P8-D1).
"""

import contextlib
import dataclasses
import io
import json
import os
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_EPOCH, REPOSITORY, FixtureClock, FixtureLimits, FakeProvider, CheckoutMixin,
                                 creation_lock, fixture_nomination, install_spies, make_store, tree_digest,
                                 offline_effect_guard)
import _effect_checkpoint
import _nomination_store
from _intake_admission import publication
from _nominated_runner import cancel_admission
from _nomination_store import (ADMITTED, ADMITTED_UNPUBLISHED, IGNORED_DUPLICATE, QUEUED, Limits,
                               LimitsError, NominationBindingError, NominationStore, NominationStoreError,
                               nomination_binding)
from _validation_state import ValidationError, read_run

LEGACY_KEYS = {"id", "issue", "title", "issue_url", "pr", "pr_url", "branch", "worktree", "stage", "round",
               "round_limit", "intake", "agents", "model_policy", "gate", "reviews", "cost_usd", "started",
               "ended"}
TARGET = "001-add-a-number"
SECOND = "002-add-a-number"
HEAD, BASE_SHA, INTENT = "b" * 40, "c" * 40, "d" * 64  # fabricated values for the merge fakes


def legacy_issue(number):
    return {"number": number, "title": "Legacy fixture", "url": f"https://github.com/x/y/issues/{number}",
            "body": "A legacy fixture.", "author": {"login": "author"}, "comments": [], "state": "OPEN",
            "labels": []}


class NominationTracerTests(CheckoutMixin, unittest.TestCase):
    def setUp(self):
        self.clock = FixtureClock()
        _nomination_store.reset_gate()
        self.addCleanup(_nomination_store.reset_gate)

    def plain_store(self, **overrides):
        """A store with no checkout, for tests that never run job creation."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.lock_path = self.directory / ".creation.lock"
        self.jobs = self.directory / "jobs"
        return make_store(self.directory, self.clock, self.lock_path, self.jobs, **overrides)

    def legacy_create(self, number):
        """Run a legacy cmd_create in the checkout copy; spies see it via _intake_admission."""
        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))
        namespace["cmd_create"].__globals__["CONCURRENCY"] = 2  # through __globals__, not the returned dict
        try:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                namespace["cmd_create"](str(number), issue=legacy_issue(number), operator_login="operator")
        finally:
            namespace["close_intake_locks"]()
        return output.getvalue().strip()

    def attempt(self, nomination, *, name, issue_number, target):
        state, target, provider, _ = self.configure_nominated_admission(
            name=name, issue_number=issue_number, target=target)
        outcomes = []
        try:
            self.run_nominated_create(state, provider, nomination, outcomes)
            error = None
        except ValidationError as exc:
            error = exc
        return outcomes, error

    def cancel_approval(self, state, job_id):
        run = read_run(state)
        action = next(item for item in run["history"] if item["operation"] == "create")
        return {"approved": True, "run_id": run["id"], "job": job_id, "action_id": action["id"],
                "action_digest": action["digest"], "reason": "Withdraw the offline nomination."}

    def factory_merge(self, function, job_id=TARGET):
        """Shape a published job as a lifecycle-valid started job at the approval stage, then drive `function`
        (cmd_merge_nominated or cmd_record_verified_merge) itself. Remote calls, evidence checks and the effect
        checkpoint are fakes; the durable saves are real. Fabricated values only."""
        read_back = function == "cmd_record_verified_merge"
        path = self.jobs / job_id / "job.json"
        job = json.loads(path.read_text())
        candidate = {"publication": "confirmed", "head": HEAD, "base": BASE_SHA}
        if read_back:
            candidate.update(merge="started", merge_intent=INTENT)
        job["admission"] = {**job["admission"], "effect": "started", "started_by": "a" * 64}
        job.update(stage="approve", pr=1, pr_url=f"https://github.com/{REPOSITORY}/pull/1", candidate=candidate,
                   remote_gate="PASS")
        path.write_text(json.dumps(job, indent=2) + "\n")
        (self.jobs / job_id / "decision.md").write_text(f"APPROVE\nCOMMIT: {HEAD}\n")
        self.assertEqual(publication(self.jobs, job)["effect"], "started")  # the shape is lifecycle-valid

        def gh_json(*args):
            if args[:2] == ("issue", "view"):
                return {"number": job["issue"], "state": "OPEN"}
            if "isDraft" in args:
                return {"isDraft": False}
            return {"state": "MERGED", "headRefOid": HEAD, "baseRefName": "main"}

        def passed(job):
            job["reviews"] = {"code": "PASS"}
            return job

        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))
        namespace[function].__globals__.update(
            origin_repository=lambda job: REPOSITORY, gh=lambda *args: "operator\n", gh_json=gh_json, sync=passed,
            check_nominated_approver_evidence=lambda *args: None, check_reviews_done=lambda job: None,
            check_nominated_remote=lambda job: None)
        receipt = ({"repository": REPOSITORY, "job": job_id, "pr": 1, "head": HEAD, "base": "main",
                    "base_sha": BASE_SHA, "branch": job["branch"], "intent": INTENT, "method": "merge",
                    "state": "MERGED", "on_base": True, "parents": [BASE_SHA, HEAD],
                    "request_attribution": "unknown", "commit": "e" * 40} if read_back else
                   {"merge": True, "ready": True, "issue": job["issue"], "pr": 1, "branch": job["branch"],
                    "head": HEAD, "repository": REPOSITORY, "operator": "operator"})
        receipt_path = self.directory / f"{function}.json"
        receipt_path.write_text(json.dumps(receipt))
        try:
            with patch.object(_effect_checkpoint, "effect_checkpoint", lambda *args: None), \
                    contextlib.redirect_stdout(io.StringIO()):
                namespace[function](namespace["load"](job_id), str(receipt_path))
        finally:
            namespace["close_intake_locks"]()

    # ---- Phase 08.1: the local lifecycle of a finished nomination-bound job -----

    def test_gap_o01_o02_fresh_nomination_after_a_terminal_job_creates_a_second_job(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        first = fixture_nomination(5001)
        outcomes, error = self.attempt(first, name="run1", issue_number=301, target=TARGET)
        self.assertEqual((outcomes, error), ([TARGET], None))
        state = self.directory / "run1.json"
        self.clock.advance(7)
        result = cancel_admission(state, self.root, self.cancel_approval(state, TARGET))
        self.assertEqual(result["status"], "CANCELLED")
        job_file = self.jobs / TARGET / "job.json"
        cancelled = job_file.read_bytes()
        self.assertEqual(json.loads(cancelled)["stage"], "cancelled")
        self.assertEqual(publication(self.jobs, json.loads(cancelled))["effect"], "cancelled")  # acknowledged
        with self.subTest("retention starts at the cancellation"):
            self.assertEqual(store.read_record(first.key)["terminal_at"], FIXTURE_EPOCH + 7)
        with self.subTest("a fresh comment creates a second job"):
            second = fixture_nomination(5002)
            outcomes, error = self.attempt(second, name="run2", issue_number=301, target=SECOND)
            self.assertIsNone(error)
            self.assertEqual(outcomes, [SECOND])
            job = json.loads((self.jobs / SECOND / "job.json").read_text())
            self.assertEqual(job["nomination"], {"key": second.key, "digest": second.digest})
            self.assertEqual(job_file.read_bytes(), cancelled)
            record = store.read_record(second.key)
            self.assertEqual((record["disposition"], record["job_id"]), (ADMITTED, SECOND))

    def test_gap_o02_a_factory_merge_starts_retention_through_the_durable_save(self):
        for function in ("cmd_merge_nominated", "cmd_record_verified_merge"):
            with self.subTest(function):
                self.make_checkout()
                _nomination_store.reset_gate()
                store = self.configure_gate(self.clock)
                nomination = fixture_nomination(5001, created_at=self.clock.now)
                outcomes, error = self.attempt(nomination, name="run1", issue_number=301, target=TARGET)
                self.assertEqual((outcomes, error), ([TARGET], None))
                self.assertIsNone(store.read_record(nomination.key)["terminal_at"])
                self.clock.advance(7)
                self.factory_merge(function)
                merged = json.loads((self.jobs / TARGET / "job.json").read_text())
                self.assertEqual((merged["stage"], merged["candidate"]["merge"]), ("merged", "confirmed"))
                self.assertEqual(store.read_record(nomination.key)["terminal_at"], self.clock.now)
                if function == "cmd_merge_nominated":
                    second = fixture_nomination(5002, created_at=self.clock.now)
                    outcomes, error = self.attempt(second, name="run2", issue_number=301, target=SECOND)
                    self.assertIsNone(error)
                    self.assertEqual(outcomes, [SECOND])
                    self.assertEqual(json.loads((self.jobs / SECOND / "job.json").read_text())["nomination"],
                                     {"key": second.key, "digest": second.digest})

    # ---- the tracer -------------------------------------------------------

    def test_tracer_nomination_end_to_end(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        state, target, provider, _ = self.configure_nominated_admission()
        nomination = fixture_nomination(provider=FakeProvider())
        outcomes = []
        self.run_nominated_create(state, provider, nomination, outcomes)
        self.assertEqual(outcomes, [target])
        job = json.loads((self.jobs / target / "job.json").read_text())
        self.assertEqual(job["nomination"], {"key": nomination.key, "digest": nomination.digest})
        self.assertEqual((job["stage"], job["admission"]["effect"]), ("accepted", "not-started"))
        record = store.read_record(nomination.key)
        self.assertEqual((record["disposition"], record["job_id"], record["digest"]),
                         (ADMITTED, target, nomination.digest))
        bound = record["nomination"]
        self.assertEqual((bound["repository_id"], bound["issue"], bound["comment_id"], bound["author_id"]),
                         (9001, 301, 5001, 7001))
        self.assertEqual((bound["body"], bound["event_type"], bound["created_at"]),
                         ("/factory run", "issue_comment.created", FIXTURE_EPOCH))
        self.assertEqual(bound["eligibility"], [["allowlisted", True], ["role", "write"]])
        self.assertEqual(nomination_binding(job)["disposition"], ADMITTED)
        for field, value in (("repository_id", 9002), ("issue", 302), ("comment_id", 5002), ("author_id", 7002),
                             ("body", "/factory run "), ("event_type", "x"), ("created_at", FIXTURE_EPOCH + 1),
                             ("eligibility", (("allowlisted", True), ("role", "admin")))):
            with self.subTest(field=field):
                self.assertNotEqual(dataclasses.replace(nomination, **{field: value}).digest, nomination.digest)

    def test_tracer_publish_and_holds_are_called(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        calls = install_spies(self)
        first = fixture_nomination(5001)

        def reset():
            calls.update(publish=0, holds=0)

        # ADMITTED: the real publish runs once and the capacity consult reaches holds.
        outcomes, error = self.attempt(first, name="run1", issue_number=301, target=TARGET)
        self.assertIsNone(error)
        self.assertEqual(outcomes, [TARGET])
        self.assertEqual(calls["publish"], 1)
        self.assertGreaterEqual(calls["holds"], 1)
        self.assertTrue((self.jobs / TARGET / "job.json").is_file())
        # IGNORED_DUPLICATE for a redelivery and for a distinct comment during the active job:
        # zero publish, zero holds, and the jobs tree is untouched.
        for comment in (first, fixture_nomination(5002)):
            reset()
            before = (sorted(path.name for path in self.jobs.iterdir()), tree_digest(self.jobs))
            outcomes, error = self.attempt(comment, name=f"dup{comment.comment_id}", issue_number=301,
                                           target="002-add-a-number")
            self.assertEqual(outcomes, [IGNORED_DUPLICATE])
            self.assertIsInstance(error, ValidationError)
            self.assertEqual((calls["publish"], calls["holds"]), (0, 0))
            self.assertEqual((sorted(path.name for path in self.jobs.iterdir()), tree_digest(self.jobs)), before)
        # Positive control for the unchanged-state comparison: it ignores ONLY an empty `.lock`
        # (what legacy all_jobs()/load() creates beside existing jobs) and detects every real change.
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch) / "jobs"
            shutil.copytree(self.jobs, copy)
            base = tree_digest(copy)
            self.assertEqual(base, tree_digest(self.jobs))
            job_file = copy / TARGET / "job.json"
            original = job_file.read_bytes()
            mutations = {
                "job.json content": lambda: job_file.write_bytes(original + b" "),
                "new file": lambda: (copy / TARGET / "extra.json").write_bytes(b""),
                "new job directory": lambda: (copy / "999-new-job").mkdir(),
                "non-empty .lock": lambda: (copy / TARGET / ".lock").write_bytes(b"x"),
                "removed file": lambda: (copy / TARGET / "issue.md").unlink(),
            }
            for label, mutate in mutations.items():
                with self.subTest(change=label):
                    mutate()
                    self.assertNotEqual(tree_digest(copy), base)
                    shutil.rmtree(copy)
                    shutil.copytree(self.jobs, copy)
            with self.subTest(change="empty .lock only"):
                (copy / TARGET / ".lock").write_bytes(b"")
                (copy / "000-empty-lock-only").mkdir()
                self.assertNotEqual(tree_digest(copy), base)  # a new directory is never hidden
                (copy / "000-empty-lock-only").rmdir()
                self.assertEqual(tree_digest(copy), base)  # an empty .lock alone is ignored
        # QUEUED: the job holds the only slot, so another issue waits; no publish, no intent, no job.
        reset()
        listing = sorted(path.name for path in self.jobs.iterdir())  # includes the ADMITTED job's own published intent
        queued = fixture_nomination(5003, issue=302)
        outcomes, error = self.attempt(queued, name="queued", issue_number=302, target="002-add-a-number")
        self.assertEqual(outcomes, [QUEUED])
        self.assertIsInstance(error, ValidationError)
        self.assertEqual(calls["publish"], 0)
        self.assertGreaterEqual(calls["holds"], 1)
        # No new intent and no new job directory: the listing is exactly what it was before.
        self.assertEqual(sorted(path.name for path in self.jobs.iterdir()), listing)
        self.assertEqual([name for name in listing if not name.startswith(".intake-intent-")], [TARGET])
        # Legacy control: require_slot (so holds) runs on the legacy path too; only publish tells
        # the paths apart, and the job has neither a nomination nor an admission key.
        reset()
        self.assertEqual(self.legacy_create(401), "002-legacy-fixture")
        self.assertEqual(calls["publish"], 0)
        self.assertGreaterEqual(calls["holds"], 1)
        legacy = json.loads((self.jobs / "002-legacy-fixture" / "job.json").read_text())
        self.assertNotIn("nomination", legacy)
        self.assertNotIn("admission", legacy)
        self.assertEqual(store.read_record(queued.key)["disposition"], QUEUED)

    def test_scenario_deduplication_of_redelivery(self):
        store = self.plain_store()
        nomination = fixture_nomination()
        self.lock_path.touch()
        # Admission without proof of the creation lock is refused.
        with open(self.lock_path, "a") as unlocked:
            for handle in (unlocked, None):
                with self.assertRaises(NominationStoreError):
                    store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                capacity=lambda: False)
        self.assertEqual(store.entries(), {})
        # Two concurrent deliveries of the same comment contend on one real creation lock file.
        children = []
        for _ in range(2):
            pid = os.fork()
            if pid == 0:
                code = 99
                try:
                    with creation_lock(self.lock_path) as handle:
                        result = store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                             capacity=lambda: False)
                    code = {ADMITTED: 10, IGNORED_DUPLICATE: 11}.get(result, 12)
                finally:
                    os._exit(code)
            children.append(pid)
        codes = sorted(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) for pid in children)
        self.assertEqual(codes, [10, 11])
        entries = store.entries()
        self.assertEqual(list(entries), [nomination.key])
        self.assertEqual(entries[nomination.key]["disposition"], ADMITTED_UNPUBLISHED)

    def test_scenario_duplicate_during_active_job(self):
        store = self.plain_store()
        first, second = fixture_nomination(5001), fixture_nomination(5002)
        consulted = []
        with creation_lock(self.lock_path) as handle:
            result = store.admit(first, creation_lock=handle, active_jobs=lambda issue: [], capacity=lambda: False)
            self.assertEqual(result, ADMITTED)
            store.bind_job(first.key, TARGET, creation_lock=handle)
            store.mark_published(first.key, creation_lock=handle)
            result = store.admit(second, creation_lock=handle, active_jobs=lambda issue: [TARGET],
                                 capacity=lambda: consulted.append("capacity") or False)
        self.assertEqual(result, IGNORED_DUPLICATE)
        self.assertEqual(consulted, [])
        self.assertEqual(store.read_record(second.key)["disposition"], IGNORED_DUPLICATE)
        self.assertFalse(self.jobs.exists())

    def test_tracer_capacity_queues_without_intent(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        calls = install_spies(self)
        legacy = self.jobs / "001-legacy-intake"
        legacy.mkdir(parents=True)
        original = json.dumps({"id": legacy.name, "stage": "intake", "issue": 55}).encode()
        (legacy / "job.json").write_bytes(original)
        nomination = fixture_nomination()
        outcomes, error = self.attempt(nomination, name="queued", issue_number=301, target="002-add-a-number")
        self.assertEqual(outcomes, [QUEUED])
        self.assertIsInstance(error, ValidationError)
        record = store.read_record(nomination.key)
        self.assertEqual((record["disposition"], record["terminal_at"], record["job_id"]), (QUEUED, None, None))
        self.assertEqual(sorted(path.name for path in self.jobs.iterdir()), [legacy.name])
        self.assertEqual((legacy / "job.json").read_bytes(), original)
        self.assertEqual(calls["publish"], 0)
        self.assertGreaterEqual(calls["holds"], 1)

    def test_nomination_requires_admission_path(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))
        try:
            with self.assertRaises(namespace["Refused"]):
                namespace["cmd_create"]("301", nominated=True, nomination=fixture_nomination())
        finally:
            namespace["close_intake_locks"]()
        self.assertFalse(self.jobs.exists())
        self.assertEqual(store.entries(), {})

    def test_nomination_refused_without_limits(self):
        with self.assertRaises(NominationStoreError):
            _nomination_store.gate_store()
        good = FixtureLimits.store_values()
        missing = {key: value for key, value in good.items() if key != "audit_retention"}
        with self.assertRaises(LimitsError):
            Limits(**missing)
        for name in FixtureLimits.STORE_FIELDS:
            for bad in ("5", 0, -1, True, 1.5, None):
                with self.subTest(limit=name, value=bad):
                    with self.assertRaises(LimitsError):
                        Limits(**{**good, name: bad})
        self.make_checkout()
        state, target, provider, _ = self.configure_nominated_admission()
        outcomes = []
        with self.assertRaises(ValidationError):
            self.run_nominated_create(state, provider, fixture_nomination(), outcomes)
        self.assertEqual(outcomes, [])
        self.assertFalse(self.jobs.exists() and any(self.jobs.iterdir()))

    def test_nomination_marker_legacy_job_inactive(self):
        self.make_checkout()
        with patch.object(_nomination_store, "gate_store", side_effect=AssertionError("no store read")), \
                patch.object(NominationStore, "read_record", side_effect=AssertionError("no record read")):
            self.assertIsNone(nomination_binding({"id": TARGET, "stage": "intake"}))
        self.assertEqual(self.legacy_create(401), "001-legacy-fixture")
        legacy = json.loads((self.jobs / "001-legacy-fixture" / "job.json").read_text())
        self.assertEqual(set(legacy), LEGACY_KEYS)

    def test_nomination_marker_malformed_fails_closed(self):
        store = self.plain_store()
        _nomination_store.configure_gate(store)
        digest = "a" * 64
        key = "9001:301:5001"
        for marker in ("x", None, [], {}, {"key": key}, {"digest": digest},
                       {"key": key, "digest": digest, "extra": 1}, {"key": key, "digest": "A" * 64},
                       {"key": key, "digest": "a" * 63}, {"key": key, "digest": 5}, {"key": "bad", "digest": digest},
                       {"key": 5, "digest": digest}):
            with self.subTest(marker=marker):
                with self.assertRaises(NominationBindingError) as caught:
                    nomination_binding({"id": TARGET, "nomination": marker})
                self.assertEqual(caught.exception.category, "malformed marker")

    def test_nomination_marker_unreadable_record_fails_closed(self):
        store = self.plain_store()
        nomination = fixture_nomination()
        marker = {"key": nomination.key, "digest": nomination.digest}
        job = {"id": TARGET, "nomination": marker}

        def category():
            with self.assertRaises(NominationBindingError) as caught:
                nomination_binding(job)
            return caught.exception.category

        self.assertEqual(category(), "store unavailable")  # nothing configured
        _nomination_store.configure_gate(store)
        self.assertEqual(category(), "record unavailable")  # no such record
        with creation_lock(self.lock_path) as handle:
            store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [], capacity=lambda: False)
            store.bind_job(nomination.key, TARGET, creation_lock=handle)
        self.assertEqual(nomination_binding(job)["key"], nomination.key)
        self.assertEqual(self._with(job, id="002-other-job", expect="job mismatch"), "job mismatch")
        other = {**marker, "digest": "b" * 64}
        self.assertEqual(self._with({"id": TARGET, "nomination": other}, expect="digest mismatch"),
                         "digest mismatch")
        record_file = next((store.directory).glob("n-*.json"))
        record_file.write_text("{not json")
        self.assertEqual(category(), "record unreadable")
        shutil.rmtree(store.directory)  # the whole store directory is gone: still not inactive
        self.assertEqual(category(), "record unavailable")

    def _with(self, job, id=None, expect=None):
        job = dict(job, **({"id": id} if id else {}))
        with self.assertRaises(NominationBindingError) as caught:
            nomination_binding(job)
        return caught.exception.category


if __name__ == "__main__":
    unittest.main()
