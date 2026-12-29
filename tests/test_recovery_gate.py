"""AC-305, AC-310, AC-317: recovery gating, the resume contract and the recovery-attempt bound (plan 08-07).

Offline; fakes and fabricated values only. EVERY resume test and report line here is labelled:
contract only (fake executor); real cmd_publish re-entry not changed (P8-D2). The "executor" is a fake that
only counts the effect classes it would run; no model, GitHub, network or real executor is involved.
SCOPE: LOCAL SAME-HOST exclusion only. There is no cross-host guarantee, no fence mechanism exists (DR-06
stays UNRESOLVED) and recovery across hosts is BLOCKED and not claimed (U-03, U-11 stay UNKNOWN). A read-back
that shows an effect absent at one instant is never terminal. Phase 8 builds NO abandon and NO counter reset
(P8-D3; P-03(b) stays open).
"""

import ast
import fcntl
import inspect
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIRST_COMMENT, FIXTURE_TARGET, ROOT, FakeEffectExecutor, FixtureLimits,
                                 admit_under_lock, created_event, creation_lock, fill_store, fixture_allowlist_check,
                                 fixture_nomination, make_store, offline_effect_guard, phase8_module_names,
                                 tree_digest)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _effect_checkpoint
import _effect_fence
import _nominated_runner
import _nomination_store
import _recovery_gate
from _controller_claim import ClaimError, acquire, require_held
from _effect_checkpoint import bind_digest, effect_name
from _effect_fence import (AttemptRegistry, FenceDescription, age_evidence, authorize_transfer, revision_evidence,
                           same_host_evidence, transfer_authorizer)
from _nomination_authority import CONFIRMED, REFUSED, STARTED, UNKNOWN, NominationAuthority
from _nomination_store import NominationRefused
from _recovery_gate import BLOCKERS, GateError, RecoveryGate, record_merge_read_back, resume_point
from _validation_state import ValidationError, new_run, save_run

SECOND = "fixture-controller-2"
LABEL = "contract only (fake executor); real cmd_publish re-entry not changed"


class ReadBack:
    """A fake authoritative read-back: one answer (or an exception) for every effect; it records the questions."""

    def __init__(self, answer="absent"):
        self.answer, self.asked = answer, []

    def __call__(self, effect):
        self.asked.append(effect)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


class RecoveryTestCase(unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        _effect_checkpoint.reset()
        _controller_claim.reset_claim()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_effect_checkpoint.reset)
        self.addCleanup(_controller_claim.reset_claim)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    # ---- helpers ------------------------------------------------------------------

    def gate_for(self, box, limit=FixtureLimits.recovery_attempts_per_job):
        return RecoveryGate(box.directory, FIXTURE_TARGET, box.authority, box.registry, box.clock,
                            attempt_limit=limit)

    def setup_job(self, name="box", *, limit=FixtureLimits.recovery_attempts_per_job):
        box = Sandbox(self, name)
        job, _ = box.add_job(0)
        box.authority.load(job)
        box.run_path = box.directory / "run.json"
        save_run(box.run_path, new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}))
        box.registry = AttemptRegistry(box.directory)
        box.executor = FakeEffectExecutor()
        box.gate = self.gate_for(box, limit)
        return box, job

    def revision(self, box, job):
        return box.authority.load(job)["revision"]

    def pause(self, box, job, reason="eligibility lost"):
        return box.authority.pause(job, reason, revision=self.revision(box, job))

    def begin(self, box, job, effect_class, label="a"):
        name = effect_name(effect_class, bind_digest(effect_class, job["id"], {"label": label}))
        box.authority.begin_effect(job, name, revision=self.revision(box, job))
        return name

    def confirmed_effect(self, box, job, effect_class, label="a"):
        name = self.begin(box, job, effect_class, label)
        box.authority.confirm_effect(job, name, revision=self.revision(box, job))
        return name

    def unknown_effect(self, box, job, effect_class="push", label="a"):
        name = self.begin(box, job, effect_class, label)
        box.authority.mark_unknown(job, name, revision=self.revision(box, job))
        return name

    def resume(self, box, job, event, **kwargs):
        with creation_lock(box.lock_path) as handle:
            return box.gate.resume(job, event, box.run_path, creation_lock=handle, executor=box.executor, **kwargs)

    def claim_bytes(self, box):
        return (box.directory / "controller" / "claim.json").read_bytes()

    def files(self, box, job):
        registry = box.directory / "fence" / f"i-{job['id']}.json"
        return (tree_digest(box.directory / "authority"), tree_digest(box.directory / "nominations"),
                tree_digest(box.directory / "controller"), registry.read_bytes() if registry.exists() else None)

    def assert_not_held(self):
        with self.assertRaises(ClaimError) as held:
            require_held()
        self.assertEqual(held.exception.category, "not held")

    def lock_file(self, box):
        return str(box.run_path) + ".lock"

    # ---- scenarios -------------------------------------------------------------------

    def test_scenario_fresh_authorized_resume(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        self.confirmed_effect(box, job, "launch")
        push = self.confirmed_effect(box, job, "push")
        self.pause(box, job)  # permission was lost: the job is paused with push confirmed, pr_create not started
        event = box.fresh(FIRST_COMMENT + 1)
        jobs_before, claim_before = box.store.active_bound_jobs(), self.claim_bytes(box)
        with patch.object(box.store, "admit", Mock(wraps=box.store.admit)) as admit:
            decision = self.resume(box, job, event)
        with self.subTest(LABEL):
            self.assertTrue(decision.allowed)
            self.assertEqual((decision.blocker, decision.resume_point, decision.executed, decision.counted),
                             (None, "pr_create", True, True))
            self.assertEqual(box.executor.calls, ["pr_create"])
            self.assertEqual(box.executor.counts["push"], 0)  # the push is not run again
            self.assertEqual(box.raw(job)["ledger"][push], CONFIRMED)
        with self.subTest("the same job continues: no second job and no slot is requested"):
            self.assertEqual(box.store.active_bound_jobs(), jobs_before)
            self.assertEqual(len(jobs_before), 1)
            admit.assert_not_called()  # admit is the only consumer of the capacity callable
            names = set(inspect.signature(RecoveryGate.resume).parameters)
            self.assertFalse(names & {"capacity", "active_jobs", "claim_check"})
            self.assertEqual(self.claim_bytes(box), claim_before)
        with self.subTest("the authority moved to the fresh nomination through the transition"):
            state = box.raw(job)
            self.assertEqual((state["paused"], state["active"]["comment_id"], len(state["history"])),
                             (False, FIRST_COMMENT + 1, 1))
            self.assertEqual(box.gate.attempts(job)["attempts"], 1)

    def test_scenario_restored_permission_alone(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        self.confirmed_effect(box, job, "launch")
        self.pause(box, job)
        box.reader.role = "write"  # permission is restored; nothing else happens
        before = self.files(box, job)
        with self.subTest("restored permission alone"):
            decision = box.gate.evaluate(job, box.run_path)
            self.assertEqual((decision.allowed, decision.blocker), (False, "no fresh nomination"))
            self.assertTrue(box.raw(job)["paused"])
        with self.subTest("the original request presented again: its identity is consumed"):
            decision = self.resume(box, job, created_event(FIRST_COMMENT))
            self.assertEqual((decision.allowed, decision.blocker, decision.executed),
                             (False, "no fresh nomination", False))
            state = box.raw(job)
            self.assertEqual((state["paused"], state["active"]["comment_id"], state["history"]),
                             (True, FIRST_COMMENT, []))
            self.assertEqual(box.executor.calls, [])
        with self.subTest("nothing authoritative changed"):
            self.assertEqual(self.files(box, job)[:2], before[:2])
        with self.subTest("positive control: a distinct fresh nomination does resume"):
            self.assertTrue(self.resume(box, job, box.fresh(FIRST_COMMENT + 1)).allowed)

    def test_scenario_unknown_outcome(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        name = self.unknown_effect(box, job)
        self.pause(box, job)
        event = box.fresh(FIRST_COMMENT + 1)
        with self.subTest("no read-back can be asked"):
            decision = self.resume(box, job, event)
            self.assertEqual((decision.allowed, decision.blocker), (False, "in-flight unconfirmed"))
        with self.subTest("the read-back is unavailable"):
            decision = self.resume(box, job, event, read_back=ReadBack(OSError("fabricated outage")))
            self.assertEqual((decision.allowed, decision.blocker), (False, "escaped effect not terminal"))
        with self.subTest("the effect stays UNKNOWN, the job stays paused and nothing is dispatched"):
            state = box.raw(job)
            self.assertEqual((state["ledger"][name], state["paused"], state["active"]["comment_id"]),
                             (UNKNOWN, True, FIRST_COMMENT))
            self.assertEqual(box.executor.calls, [])
            self.assertEqual(sum(box.executor.counts.values()), 0)

    def test_scenario_same_host_replacement_meets_a_surviving_worker(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        identity = box.registry.issue(job, "push-aaaa")
        self.pause(box, job)
        claim_before = self.claim_bytes(box)
        _controller_claim.reset_claim()  # the previous controller is gone; a replacement starts
        with self.subTest("a second descriptor still holds the run lock"):
            fd = os.open(self.lock_file(box), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = box.gate.take_over(SECOND, [job], box.run_path)
            finally:
                os.close(fd)
            self.assertEqual((result["established"], result["excluded"], result["category"]),
                             (False, False, "transfer not authorized"))
            self.assertEqual(self.claim_bytes(box), claim_before)  # no epoch was taken
            self.assert_not_held()
            self.assertEqual(box.registry.status(job, identity), "issued")  # nothing was spent
        with self.subTest("a forked child holds an inherited descriptor"):
            reader, writer = os.pipe()
            fd = os.open(self.lock_file(box), os.O_RDWR | os.O_CREAT, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            pid = os.fork()
            if pid == 0:
                try:
                    os.close(writer)
                    os.read(reader, 1)
                finally:
                    os._exit(0)
            os.close(reader)
            os.close(fd)  # the parent lets go; the child's inherited descriptor keeps the lock
            try:
                result = box.gate.take_over(SECOND, [job], box.run_path)
                self.assertEqual((result["established"], result["excluded"], result["category"]),
                                 (False, False, "transfer not authorized"))
                self.assertEqual(self.claim_bytes(box), claim_before)
                self.assert_not_held()
                decision = box.gate.evaluate(job, box.run_path, event=box.fresh(FIRST_COMMENT + 1))
                self.assertEqual((decision.allowed, decision.blocker), (False, "claim not held"))
            finally:
                os.write(writer, b"x")
                os.close(writer)
                self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 0)
        with self.subTest("nothing was replayed"):
            self.assertEqual(sum(box.executor.counts.values()), 0)
            self.assertTrue(box.raw(job)["paused"])
        with self.subTest("positive control: with the survivor gone the replacement takes the claim"):
            result = box.gate.take_over(SECOND, [job], box.run_path)
            self.assertEqual((result["established"], result["epoch"], result["spent"]), (True, 2, 1))
            self.assertEqual(box.registry.status(job, identity), "spent")

    def test_scenario_delayed_result_after_same_host_restart(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        self.begin(box, job, "push")
        identity = box.registry.issue(job, "push-aaaa")  # an attempt of the previous controller's epoch
        self.pause(box, job)
        _controller_claim.reset_claim()
        result = box.gate.take_over(SECOND, [job], box.run_path)
        self.assertEqual((result["established"], result["epoch"], result["spent"]), (True, 2, 1))
        with self.subTest("the previous epoch's identity is spent"):
            self.assertTrue(box.registry.is_spent(job, identity))
        before = self.files(box, job)
        ledger_before = box.raw(job)["ledger"]
        outcome = box.registry.submit_result(job, identity, {"late": "result"}, authority=box.authority,
                                             clock=box.clock)
        with self.subTest("a delayed result is quarantined and advances no state"):
            self.assertEqual(outcome, {"status": "quarantined", "reason": "spent identity"})
            self.assertEqual(self.files(box, job), before)
            self.assertEqual(box.raw(job)["ledger"], ledger_before)
            self.assertEqual([item["reason"] for item in box.registry.quarantined(job)], ["spent identity"])
        with self.subTest("no effect is replayed"):
            self.assertEqual(sum(box.executor.counts.values()), 0)
            self.assertEqual(require_held()["epoch"], 2)

    def test_scenario_same_host_restart_without_exclusion_evidence(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        name = self.unknown_effect(box, job)
        identity = box.registry.issue(job, name)
        self.pause(box, job)
        claim_before = self.claim_bytes(box)
        _controller_claim.reset_claim()
        corrupt = box.directory / "corrupt-run.json"
        corrupt.write_text("{not json")
        corrupt.chmod(0o600)
        for label, run_path in (("the run record cannot be read", corrupt),
                                ("the run directory is missing", box.directory / "absent" / "run.json")):
            with self.subTest(label):
                result = box.gate.take_over(SECOND, [job], run_path)
                self.assertEqual((result["established"], result["excluded"], result["category"]),
                                 (False, None, "transfer not authorized"))
                self.assertEqual(self.claim_bytes(box), claim_before)
                self.assert_not_held()
        with self.subTest("the authorizer refuses unknown, false and non-exclusion evidence"):
            previous = json.loads(claim_before)
            for excluded, category in ((None, "exclusion unknown"), (False, "old path not excluded")):
                decision = authorize_transfer(same_host_evidence(previous["epoch"], excluded), previous)
                self.assertEqual((decision.granted, decision.category), (False, category))
        with self.subTest("recovery stays blocked and the effect stays UNKNOWN"):
            decision = box.gate.evaluate(job, box.run_path, event=box.fresh(FIRST_COMMENT + 1))
            self.assertEqual((decision.allowed, decision.blocker), (False, "claim not held"))
            self.assertEqual(box.raw(job)["ledger"][name], UNKNOWN)
            self.assertEqual(box.registry.status(job, identity), "issued")
            self.assertEqual(sum(box.executor.counts.values()), 0)

    def test_scenario_escaped_effect_read_back_absent(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        name = self.begin(box, job, "push")  # started: the request may have escaped
        identity = box.registry.issue(job, name)
        self.pause(box, job)
        event = box.fresh(FIRST_COMMENT + 1)
        absent = ReadBack("absent")
        for attempt in (1, 2):
            with self.subTest(read_back=attempt):
                decision = self.resume(box, job, event, read_back=absent)
                self.assertEqual((decision.allowed, decision.blocker), (False, "escaped effect not terminal"))
                self.assertEqual(box.raw(job)["ledger"][name], UNKNOWN)
                box.clock.advance(1000)  # time passing changes nothing
        with self.subTest("the absent observations are recorded and are not terminal"):
            self.assertEqual([item["observed"] for item in _effect_fence.observations(box.directory, job["id"])],
                             ["absent", "absent"])
            self.assertEqual((box.executor.calls, box.raw(job)["paused"]), ([], True))
        before = self.files(box, job)
        with self.subTest("a result arriving after the read-back is quarantined; every authoritative file is identical"):
            outcome = box.registry.submit_result(job, identity, {"landed": True}, authority=box.authority,
                                                 clock=box.clock)
            self.assertEqual(outcome, {"status": "quarantined", "reason": "after pause"})
            self.assertEqual(self.files(box, job), before)
            self.assertEqual(box.raw(job)["ledger"][name], UNKNOWN)

    def test_scenario_escaped_effect_read_back_completed(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job("completed")
        self.confirmed_effect(box, job, "launch")
        push = self.begin(box, job, "push")
        self.pause(box, job)
        with self.subTest("read back as completed: terminal, and recovery may continue after the push"):
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1), read_back=ReadBack("completed"))
            self.assertEqual((decision.allowed, decision.resume_point, decision.blocker), (True, "pr_create", None))
            self.assertEqual(box.raw(job)["ledger"][push], CONFIRMED)
            self.assertEqual((box.executor.calls, box.executor.counts["push"]), (["pr_create"], 0))
        refused_box, refused_job = self.setup_job("refused")
        self.confirmed_effect(refused_box, refused_job, "launch")
        push = self.begin(refused_box, refused_job, "push")
        self.pause(refused_box, refused_job)
        with self.subTest("a recorded definitive refusal is terminal: the effect did not happen"):
            decision = self.resume(refused_box, refused_job, refused_box.fresh(FIRST_COMMENT + 1),
                                   read_back=ReadBack("refused"))
            self.assertEqual((decision.allowed, decision.resume_point), (True, "push"))
            self.assertEqual(refused_box.raw(refused_job)["ledger"][push], REFUSED)
        fence_box, fence_job = self.setup_job("fence")
        self.confirmed_effect(fence_box, fence_job, "launch")
        stuck = self.unknown_effect(fence_box, fence_job)
        self.pause(fence_box, fence_job)
        _controller_claim.reset_claim()
        self.assertTrue(fence_box.gate.take_over(SECOND, [fence_job], fence_box.run_path)["established"])
        event = fence_box.fresh(FIRST_COMMENT + 1)
        with self.subTest("a FAKE fence that does not report the old path excluded does not make it terminal"):
            for excluded in (False, None):
                decision = self.resume(fence_box, fence_job, event, fence=FenceDescription(1, excluded))
                self.assertEqual((decision.allowed, decision.blocker), (False, "in-flight unconfirmed"))
        with self.subTest("a FAKE fence reporting the old epoch excluded: NOT terminal (remediation A, F1); the "
                          "effect stays UNKNOWN, is listed, and is not re-dispatched"):
            # Superseded assertion: this used to assert allowed True with unknown_effects (stuck,), which
            # permitted re-dispatching an UNKNOWN effect on a fence report alone (D-07 violation).
            decision = self.resume(fence_box, fence_job, event, fence=FenceDescription(1, True))
            self.assertEqual((decision.allowed, decision.unknown_effects), (False, (stuck,)))
            self.assertEqual(decision.blocker, "escaped effect not terminal")
            self.assertEqual(fence_box.raw(fence_job)["ledger"][stuck], UNKNOWN)  # never silently confirmed

    def fenced_unknown(self, name, effect_class="push", *, started_only=False):
        """A job with a confirmed launch and one in-doubt effect, taken over by a second epoch, so that a FAKE
        fence reporting the old epoch (1) excluded can be presented. Returns (box, job, effect, event)."""
        box, job = self.setup_job(name)
        self.confirmed_effect(box, job, "launch")
        stuck = self.begin(box, job, effect_class) if started_only else self.unknown_effect(box, job, effect_class)
        self.pause(box, job)
        _controller_claim.reset_claim()
        self.assertTrue(box.gate.take_over(SECOND, [job], box.run_path)["established"])
        return box, job, stuck, box.fresh(FIRST_COMMENT + 1)

    def test_remediation_f1_fence_excluded_never_replays_an_in_doubt_effect(self):
        """Remediation A, F1 (D-07): a report that the OLD PATH IS EXCLUDED means no LATE write can land; it does
        not show the effect did not happen. An UNKNOWN or STARTED effect is therefore never re-dispatched on a
        fence report alone. contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        for state in ("unknown", "started"):
            box, job, stuck, event = self.fenced_unknown(f"f1-{state}", started_only=state == "started")
            fence = FenceDescription(1, True)
            with self.subTest(state=state, case="fence excluded, no read-back: blocked, never push"):
                decision = self.resume(box, job, event, fence=fence)
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.blocker, "escaped effect not terminal")
                self.assertNotEqual(decision.resume_point, "push")
                self.assertIsNone(decision.resume_point)
                self.assertFalse(decision.executed)
                self.assertEqual((box.executor.calls, sum(box.executor.counts.values())), ([], 0))
                self.assertEqual(box.raw(job)["ledger"][stuck], STARTED if state == "started" else UNKNOWN)
                self.assertTrue(box.raw(job)["paused"])
            with self.subTest(state=state, case="the evaluation alone does not allow it either"):
                decision = box.gate.evaluate(job, box.run_path, event=event, fence=fence)
                self.assertEqual((decision.allowed, decision.blocker, decision.resume_point),
                                 (False, "escaped effect not terminal", None))
            with self.subTest(state=state, case="fence excluded plus an absent read-back is still not terminal"):
                decision = self.resume(box, job, event, fence=fence, read_back=ReadBack("absent"))
                self.assertEqual((decision.allowed, decision.blocker, decision.resume_point),
                                 (False, "escaped effect not terminal", None))
                self.assertEqual((box.executor.calls, box.raw(job)["ledger"][stuck]), ([], UNKNOWN))
                self.assertEqual(decision.unknown_effects, (stuck,))  # listed, never silently dropped
        box, job, stuck, event = self.fenced_unknown("f1-confirmed")
        with self.subTest("an authoritative read-back of completed continues AFTER the effect"):
            decision = self.resume(box, job, event, fence=FenceDescription(1, True), read_back=ReadBack("completed"))
            self.assertEqual((decision.allowed, decision.resume_point), (True, "pr_create"))
            self.assertEqual((box.executor.calls, box.executor.counts["push"]), (["pr_create"], 0))
        box, job, stuck, event = self.fenced_unknown("f1-refused")
        with self.subTest("a definitive refusal lets the effect be begun again (a new identity)"):
            decision = self.resume(box, job, event, fence=FenceDescription(1, True), read_back=ReadBack("refused"))
            self.assertEqual((decision.allowed, decision.resume_point), (True, "push"))
            self.assertEqual(box.raw(job)["ledger"][stuck], REFUSED)

    def test_remediation_f2_epoch_change_dispatches_nothing_until_escaped_effects_are_terminal(self):
        """Remediation A, F2 (interpretation (b), maintainer confirmation required): take_over may change the claim
        epoch on same-host exclusion evidence (the run lock was free), because every read-back writes the ledger
        and so needs the new claim; no effect can be dispatched until every escaped effect is terminal and the
        previous epochs' identities are spent. contract only (fake executor); real cmd_publish re-entry not
        changed (P8-D2)."""
        box, job = self.setup_job("f2")
        self.confirmed_effect(box, job, "launch")
        stuck = self.unknown_effect(box, job)
        identity = box.registry.issue(job, stuck)
        self.pause(box, job)
        _controller_claim.reset_claim()
        result = box.gate.take_over(SECOND, [job], box.run_path)
        self.assertEqual((result["established"], result["epoch"], result["spent"]), (True, 2, 1))
        event = box.fresh(FIRST_COMMENT + 1)
        with self.subTest("the previous epoch's identity is spent; a late result is quarantined"):
            self.assertTrue(box.registry.is_spent(job, identity))
            outcome = box.registry.submit_result(job, identity, {"late": True}, authority=box.authority,
                                                 clock=box.clock)
            self.assertEqual(outcome, {"status": "quarantined", "reason": "spent identity"})
        for label, kwargs, blocker in (
                ("no read-back", {}, "in-flight unconfirmed"),
                ("a fence that does not report exclusion", {"fence": FenceDescription(1, False)},
                 "in-flight unconfirmed"),
                ("a read-back that shows it absent", {"read_back": ReadBack("absent")}, "escaped effect not terminal"),
                ("an unavailable read-back", {"read_back": ReadBack("unavailable")}, "escaped effect not terminal")):
            with self.subTest(f"after the epoch change, with {label}: no effect is dispatched"):
                decision = box.gate.evaluate(job, box.run_path, event=event, **kwargs)
                self.assertEqual((decision.allowed, decision.blocker, decision.resume_point),
                                 (False, blocker, None))
                decision = self.resume(box, job, event, **kwargs)
                self.assertEqual((decision.allowed, decision.blocker, decision.executed), (False, blocker, False))
                self.assertEqual((box.executor.calls, sum(box.executor.counts.values())), ([], 0))
                self.assertEqual((box.raw(job)["ledger"][stuck], box.raw(job)["paused"]), (UNKNOWN, True))
        failing_box, failing_job = self.setup_job("f2-spend-fails")
        failing_identity = failing_box.registry.issue(failing_job, "push-aaaa")
        self.pause(failing_box, failing_job)
        _controller_claim.reset_claim()
        with self.subTest("the epoch changed but spending the previous identities failed: not established, blocked"):
            with patch.object(failing_box.registry, "spend_epoch",
                              side_effect=_effect_fence.FenceError("authority unreadable")):
                result = failing_box.gate.take_over(SECOND, [failing_job], failing_box.run_path)
            self.assertEqual((result["established"], result["epoch"], result["category"]),
                             (False, 2, "authority unreadable"))
            self.assertEqual(failing_box.registry.status(failing_job, failing_identity), "issued")
            decision = self.resume(failing_box, failing_job, failing_box.fresh(FIRST_COMMENT + 1))
            self.assertEqual((decision.allowed, decision.blocker), (False, "exclusion not established"))
            self.assertEqual((failing_box.executor.calls, failing_box.raw(failing_job)["paused"]), ([], True))

    def test_remediation_f7_recovery_accounting_is_durable_and_never_resets(self):
        """Remediation A, F7: the attempt is reserved durably BEFORE the new authority is installed (record, then
        act), and a missing counter fails closed when the job has any recovery history; it never resets to zero.
        contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        with self.subTest("a failure between the reservation and the install leaves the attempt counted"):
            box, job = self.setup_job("f7-reserve")
            self.pause(box, job)
            with patch.object(box.authority, "supersede_and_install", side_effect=RuntimeError("crash")):
                with self.assertRaises(RuntimeError):
                    self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
            self.assertEqual(box.gate.attempts(job)["attempts"], 1)
            self.assertEqual((box.executor.calls, box.raw(job)["paused"], len(box.raw(job)["history"])),
                             ([], True, 0))  # nothing installed, nothing dispatched
        with self.subTest("a clean refusal of the transition (the original request again) counts nothing extra"):
            box, job = self.setup_job("f7-clean")
            self.pause(box, job)
            decision = self.resume(box, job, created_event(FIRST_COMMENT))
            self.assertEqual((decision.allowed, decision.blocker, box.gate.attempts(job)["attempts"]),
                             (False, "no fresh nomination", 1 if decision.counted else 0))
        with self.subTest("a job that never had a recovery record starts at zero (positive control)"):
            box, job = self.setup_job("f7-new")
            self.assertEqual(box.gate.attempts(job)["attempts"], 0)
        with self.subTest("counted blocked evaluations only (no resume was ever installed): a deleted counter is "
                          "still never a reset to zero"):
            box, job = self.setup_job("f7-blocked-only")
            self.begin(box, job, "push")
            self.pause(box, job)
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1), read_back=ReadBack("absent"))
            self.assertEqual((decision.blocker, decision.counted, box.gate.attempts(job)["attempts"]),
                             ("escaped effect not terminal", True, 1))
            self.assertEqual(len(box.raw(job)["history"]), 0)
            (box.directory / "recovery" / f"c-{job['id']}.json").unlink()
            with self.assertRaises(GateError) as refused:
                box.gate.attempts(job)
            self.assertEqual(refused.exception.category, "state unreadable")
            with self.assertRaises(GateError):
                box.gate.evaluate(job, box.run_path, event=box.fresh(FIRST_COMMENT + 2), read_back=ReadBack("absent"))
        for label, damage in (("the counter file deleted", lambda box, job: (
                box.directory / "recovery" / f"c-{job['id']}.json").unlink()),
                              ("the whole recovery directory deleted", lambda box, job: __import__("shutil").rmtree(
                                  box.directory / "recovery"))):
            with self.subTest(label):
                box, job = self.setup_job(f"f7-{len(label)}")
                self.pause(box, job)
                self.assertTrue(self.resume(box, job, box.fresh(FIRST_COMMENT + 1)).allowed)  # one real attempt
                self.assertEqual(box.gate.attempts(job)["attempts"], 1)
                damage(box, job)
                self.pause(box, job)
                calls = list(box.executor.calls)
                with self.assertRaises(GateError) as refused:
                    box.gate.attempts(job)
                self.assertEqual(refused.exception.category, "state unreadable")  # never a silent zero
                for run in (lambda: self.resume(box, job, box.fresh(FIRST_COMMENT + 2)),
                            lambda: box.gate.evaluate(job, box.run_path, event=box.fresh(FIRST_COMMENT + 3))):
                    with self.assertRaises(GateError):
                        run()
                self.assertEqual((box.executor.calls, box.raw(job)["paused"]), (calls, True))
                self.assertFalse((box.directory / "recovery" / f"c-{job['id']}.json").exists())  # not recreated

    # ---- remediation A, F4: the shared pause is a barrier ------------------------------------

    def write_shared_pause(self, box, kinds=("repository-safety signal",), jobs=()):
        path = box.directory / "controller" / "shared-pause.json"
        path.write_text(json.dumps({"version": 1, "kinds": sorted(kinds), "at": box.clock.now,
                                    "jobs": sorted(jobs)}))
        path.chmod(0o600)
        return path

    def test_remediation_f4_checkpoint_refuses_at_each_effect_boundary_while_a_shared_pause_is_active(self):
        """F4(a): the checkpoint consults the shared pause at the effect boundary, so a job whose own authority is
        not paused (a job the pause record does not name, or one created after it) still cannot start an effect."""
        box, job = self.setup_job("f4-checkpoint")
        _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
        digest = bind_digest("push", job["id"], {"label": "a"})
        launch = bind_digest("launch", job["id"], {"label": "a"})
        path = self.write_shared_pause(box, jobs=())  # names no job at all: only "other" jobs
        with self.subTest("before: refused; nothing is begun"):
            with self.assertRaises(_effect_checkpoint.CheckpointRefused) as caught:
                _effect_checkpoint.effect_checkpoint(job, "push", digest, "before")
            self.assertEqual(caught.exception.category, "paused")
            self.assertEqual((box.raw(job)["ledger"], box.raw(job)["paused"]), ({}, False))
        with self.subTest("an unreadable shared pause record fails closed"):
            path.write_text("{not json")
            with self.assertRaises(_effect_checkpoint.CheckpointRefused) as caught:
                _effect_checkpoint.effect_checkpoint(job, "push", digest, "before")
            self.assertEqual(caught.exception.category, "paused")
            self.assertEqual(box.raw(job)["ledger"], {})
        path.unlink()
        with self.subTest("positive control: with no shared pause the same effect begins"):
            self.assertEqual(_effect_checkpoint.effect_checkpoint(job, "launch", launch, "before").effect_class,
                             "launch")
        self.write_shared_pause(box)
        with self.subTest("a launch boundary re-check under a shared pause leaves the launch UNKNOWN"):
            with self.assertRaises(_effect_checkpoint.CheckpointRefused) as caught:
                _effect_checkpoint.effect_checkpoint(job, "launch", launch, "after")
            self.assertEqual(caught.exception.category, "paused")
            self.assertEqual(box.raw(job)["ledger"][effect_name("launch", launch)], UNKNOWN)

    def test_remediation_f4_pause_record_is_created_even_if_enumeration_fails(self):
        """F4(b): a shared failure writes the pause record first; failing to enumerate the active jobs must not
        prevent it (fail closed), and the failure is still reported."""
        box, job = self.setup_job("f4-enumerate")
        with patch.object(box.store, "active_bound_jobs", side_effect=_nomination_store.NominationStoreError("x")):
            with self.assertRaises(ClaimError) as caught:
                _controller_claim.report_failure(box.directory, "genesis lost", authority=box.authority,
                                                 store=box.store, clock=box.clock)
        self.assertEqual(caught.exception.category, "record unreadable")
        pause = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
        self.assertEqual(pause["kinds"], ["genesis lost"])
        self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))

    def test_remediation_f4_concurrent_reports_merge_their_kinds(self):
        """F4(c): shared pause updates are serialized and merged: a report that read the record before another
        report wrote must not overwrite the other's kind."""
        box, job = self.setup_job("f4-concurrent")
        original, second = _controller_claim._read_shared_pause, {}

        def report(kind):
            try:
                _controller_claim.report_failure(box.directory, kind, authority=box.authority, store=box.store,
                                                 clock=box.clock)
            except BaseException as error:  # reported to the main thread below
                second["error"] = error

        started = []

        def slow_read(directory):
            data = original(directory)
            if not started:  # the first report has read; a second report now races it
                started.append(True)
                thread = threading.Thread(target=report, args=("state divergence",))
                second["thread"] = thread
                thread.start()
                time.sleep(0.4)
            return data

        with patch.object(_controller_claim, "_read_shared_pause", side_effect=slow_read):
            _controller_claim.report_failure(box.directory, "genesis lost", authority=box.authority,
                                             store=box.store, clock=box.clock)
            second["thread"].join(10)
        self.assertNotIn("error", second)
        pause = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
        self.assertEqual(pause["kinds"], ["genesis lost", "state divergence"])

    def test_remediation_f4_failed_clear_prevents_dispatch(self):
        """F4(d): when the shared pause cannot be cleared, recovery dispatches nothing; the authority is paused
        again, the attempt stays counted and the pause record stays, so the barrier holds.
        contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job("f4-clear")
        _controller_claim.report_failure(box.directory, "repository-safety signal", authority=box.authority,
                                         store=box.store, clock=box.clock)
        self.assertTrue(box.raw(job)["paused"])
        before = box.gate.attempts(job)["attempts"]
        with patch.object(box.gate, "_clear_shared_pause", return_value=False):
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
        self.assertEqual((decision.allowed, decision.blocker, decision.executed),
                         (False, "shared pause active", False))
        self.assertEqual((box.executor.calls, box.raw(job)["paused"], len(box.raw(job)["history"])), ([], True, 1))
        self.assertTrue((box.directory / "controller" / "shared-pause.json").exists())
        self.assertEqual(box.gate.attempts(job)["attempts"], before + 1)  # the transition happened: counted
        with self.subTest("positive control: when the clear succeeds the resume proceeds and clears it"):
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 2))
            self.assertEqual((decision.allowed, decision.cleared_shared_pause), (True, True))
            self.assertFalse((box.directory / "controller" / "shared-pause.json").exists())

    # ---- remediation C, C2: clearing the shared pause is locked and strictly validated ---------------

    def shared_failure(self, name):
        """A job paused by a shared failure whose pause record names only this job."""
        box, job = self.setup_job(name)
        _controller_claim.report_failure(box.directory, "repository-safety signal", authority=box.authority,
                                         store=box.store, clock=box.clock)
        self.assertTrue(box.raw(job)["paused"])
        return box, job, box.directory / "controller" / "shared-pause.json"

    def test_remediation_c2_a_malformed_shared_pause_record_is_never_cleared(self):
        """C2: the clearing path uses the SAME strict validator as the readers: a record with empty kinds,
        unknown kinds, duplicate kinds, extra keys or another job set is not clearable (fail closed).
        contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        for label, build in (
                ("empty kinds", lambda job: {"version": 1, "kinds": [], "at": 1, "jobs": [job]}),
                ("an unknown kind", lambda job: {"version": 1, "kinds": ["bogus kind"], "at": 1, "jobs": [job]}),
                ("duplicate kinds", lambda job: {"version": 1, "kinds": ["repository-safety signal"] * 2, "at": 1,
                                                 "jobs": [job]}),
                ("an extra key", lambda job: {"version": 1, "kinds": ["repository-safety signal"], "at": 1,
                                              "jobs": [job], "note": "x"}),
                ("a non-integer time", lambda job: {"version": 1, "kinds": ["repository-safety signal"],
                                                    "at": "now", "jobs": [job]}),
                ("another job set", lambda job: {"version": 1, "kinds": ["repository-safety signal"], "at": 1,
                                                 "jobs": ["999-another-job"]})):
            with self.subTest(label):
                box, job, path = self.shared_failure("c2-" + label.replace(" ", "-"))
                path.write_text(json.dumps(build(job["id"])))
                before = path.read_bytes()
                decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
                self.assertEqual((decision.allowed, decision.blocker, decision.executed, decision.cleared_shared_pause),
                                 (False, "shared pause active", False, False))
                self.assertEqual((box.executor.calls, path.read_bytes(), box.raw(job)["paused"]), ([], before, True))
                self.assertFalse(box.gate._clear_shared_pause(job["id"]))  # the clearing path refuses it too
                self.assertEqual(path.read_bytes(), before)
        with self.subTest("positive control: a strictly valid record naming only this job is cleared"):
            box, job, path = self.shared_failure("c2-valid")
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
            self.assertEqual((decision.allowed, decision.cleared_shared_pause), (True, True))
            self.assertFalse(path.exists())

    def test_remediation_c2_a_report_between_the_read_and_the_clear_is_not_erased(self):
        """C2: the decision read the record as clearable; a concurrent report then adds `state divergence`.
        The clear rechecks the record under shared-pause.lock, so it refuses and the record stays."""
        box, job, path = self.shared_failure("c2-interleave")
        original = box.gate._clear_shared_pause

        def concurrent_report_then_clear(*args):
            _controller_claim.report_failure(box.directory, "state divergence", authority=box.authority,
                                             store=box.store, clock=box.clock)  # exactly between read and unlink
            return original(*args)

        with patch.object(box.gate, "_clear_shared_pause", side_effect=concurrent_report_then_clear):
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
        self.assertEqual((decision.allowed, decision.blocker, decision.executed), (False, "shared pause active", False))
        record = json.loads(path.read_text())
        self.assertEqual(record["kinds"], ["repository-safety signal", "state divergence"])
        self.assertEqual((box.executor.calls, box.raw(job)["paused"]), ([], True))
        self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))

    def test_remediation_c2_the_clear_holds_the_lock_so_a_concurrent_report_cannot_be_erased(self):
        """C2: a report that arrives while the clear is between its recheck and its unlink waits for the
        lock, so it is written AFTER the unlink and survives; without the lock it would be merged into the
        record and then erased by the unlink. contract only (fake executor); real cmd_publish re-entry
        not changed (P8-D2)."""
        box, job, path = self.shared_failure("c2-lock")
        real_unlink, outcome = os.unlink, {}

        def report():
            try:
                _controller_claim.report_failure(box.directory, "state divergence", authority=box.authority,
                                                 store=box.store, clock=box.clock)
            except BaseException as error:  # reported to the main thread below
                outcome["error"] = error

        def unlink(target, *args, **kwargs):
            if target == "shared-pause.json" and "thread" not in outcome:
                thread = outcome["thread"] = threading.Thread(target=report)
                thread.start()
                thread.join(0.5)
                outcome["blocked_while_clearing"] = thread.is_alive()
            return real_unlink(target, *args, **kwargs)

        with patch.object(_controller_claim.os, "unlink", side_effect=unlink):
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
        outcome["thread"].join(10)
        self.assertNotIn("error", outcome)
        self.assertEqual((decision.allowed, decision.cleared_shared_pause), (True, True))
        self.assertTrue(outcome["blocked_while_clearing"])  # the report waited for the clear's lock
        self.assertEqual(json.loads(path.read_text())["kinds"], ["state divergence"])  # and survived
        self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))

    # ---- review fix B2: the decision is bound to the pause record's generation ----------------------

    def test_review_b2_a_repeated_report_after_the_decision_is_neither_dispatched_over_nor_erased(self):
        """A repeated IDENTICAL shared failure (same kind, job and clock) after the decision changes the record's
        generation: recovery dispatches nothing and keeps the record. contract only (fake executor); real
        cmd_publish re-entry not changed (P8-D2)."""
        for label, name, point, written in (("before the resume write", "b2-before", "_reserve", False),
                                            ("before the clear", "b2-clear", "_clear_shared_pause", True)):
            with self.subTest(label):
                box, job, path = self.shared_failure(name)
                first = json.loads(path.read_text())
                original = getattr(box.gate, point)

                def report():
                    _controller_claim.report_failure(box.directory, "repository-safety signal",
                                                     authority=box.authority, store=box.store, clock=box.clock)

                def interleaved(*args, **kwargs):
                    if point == "_reserve":
                        result = original(*args, **kwargs)
                        report()
                        return result
                    report()
                    return original(*args, **kwargs)

                with patch.object(box.gate, point, side_effect=interleaved):
                    decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
                self.assertEqual((decision.allowed, decision.blocker, decision.executed, decision.cleared_shared_pause),
                                 (False, "shared pause active", False, False))
                self.assertEqual((box.executor.calls, box.raw(job)["paused"]), ([], True))
                record = json.loads(path.read_text())  # the second report survived
                self.assertEqual([record[key] for key in ("kinds", "jobs", "at")],
                                 [first[key] for key in ("kinds", "jobs", "at")])
                self.assertNotEqual(record["generation"], first["generation"])
                self.assertEqual((decision.counted, len(box.raw(job)["history"])), (written, int(written)))
                decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 2))  # a decision on the new record
                self.assertEqual((decision.allowed, decision.cleared_shared_pause), (True, True))
                self.assertFalse(path.exists())

    def test_review_b2_the_generation_is_new_on_every_report_and_strictly_validated(self):
        """The generation is unique per report, so it does not repeat after a clear. A malformed value is never
        cleared. A record without the field (no production writer exists) keeps the earlier handling.
        contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job, path = self.shared_failure("b2-values")
        base = json.loads(path.read_text())
        seen = [base["generation"]]
        for _ in range(2):
            path.unlink()  # a clear: a counter derived from the record would start again here
            _controller_claim.report_failure(box.directory, "repository-safety signal", authority=box.authority,
                                             store=box.store, clock=box.clock)
            seen.append(json.loads(path.read_text())["generation"])
        self.assertEqual(len(set(seen)), 3)
        for value in (None, "", 1, True, "a" * 31, "a" * 33, "A" * 32, "g" * 32, ["a" * 32]):
            with self.subTest(value=value):
                path.write_text(json.dumps({**base, "generation": value}))
                self.assertEqual(_controller_claim.shared_pause_record(box.directory), "unreadable")
                self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))
                self.assertFalse(_controller_claim.clear_shared_pause(box.directory, lambda record: True))
                self.assertTrue(path.exists())
        with self.subTest("a record without the field still pauses, and its job's recovery clears it"):
            path.write_text(json.dumps({key: value for key, value in base.items() if key != "generation"}))
            self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 1))
            self.assertEqual((decision.allowed, decision.cleared_shared_pause), (True, True))
            self.assertFalse(path.exists())

    # ---- remediation C, C4(b): the attempt limit is rechecked and reserved atomically ------------

    def test_remediation_c4_the_attempt_limit_is_rechecked_when_the_attempt_is_reserved(self):
        """C4(b): two evaluations both pass the limit check on the same counter; the first one to reach the
        reservation takes the last attempt and the other finds it gone under the counter lock, so the limit is
        never exceeded and only one dispatches. The interleaving is injected at the exact point between the
        limit check and the reservation. contract only (fake executor); real cmd_publish re-entry not changed
        (P8-D2)."""
        box, job = self.setup_job("c4-limit", limit=1)
        self.pause(box, job)
        run_second = box.directory / "run-second.json"  # a second evaluator on its own run state (its own run lock)
        save_run(run_second, new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}))
        first, second = box.fresh(FIRST_COMMENT + 1), box.fresh(FIRST_COMMENT + 2)
        original, state = box.gate._reserve, {"nested": None}
        executors = {"first": FakeEffectExecutor(), "second": FakeEffectExecutor()}

        def interleaved(job_id, snapshot):
            if state["nested"] is None:  # the FIRST evaluation is about to reserve: a second one runs completely
                state["nested"] = "running"
                # the same held creation-lock handle: one thread, and the lock is not re-entrant across opens
                state["second"] = box.gate.resume(job, second, run_second, creation_lock=state["handle"],
                                                  executor=executors["second"])
                state["nested"] = "done"
            return original(job_id, snapshot)

        with patch.object(box.gate, "_reserve", side_effect=interleaved):
            with creation_lock(box.lock_path) as handle:
                state["handle"] = handle
                outcome = box.gate.resume(job, first, box.run_path, creation_lock=handle, executor=executors["first"])
        with self.subTest("the evaluation that reserved first took the last attempt and dispatched"):
            self.assertEqual((state["second"].allowed, state["second"].counted, state["second"].attempts),
                             (True, True, 1))
            self.assertEqual(len(executors["second"].calls), 1)
        with self.subTest("the other one found the limit reached at the reservation and dispatched nothing"):
            self.assertEqual((outcome.allowed, outcome.blocker, outcome.executed),
                             (False, "recovery limit reached", False))
            self.assertEqual(executors["first"].calls, [])
        with self.subTest("the counter never exceeds the limit"):
            self.assertEqual(box.gate.attempts(job)["attempts"], 1)
        with self.subTest("positive control: below the limit two sequential evaluations both proceed"):
            box2, job2 = self.setup_job("c4-limit-ok", limit=2)
            self.pause(box2, job2)
            self.assertTrue(self.resume(box2, job2, box2.fresh(FIRST_COMMENT + 1)).allowed)
            self.pause(box2, job2)
            self.assertTrue(self.resume(box2, job2, box2.fresh(FIRST_COMMENT + 2)).allowed)
            self.assertEqual(box2.gate.attempts(job2)["attempts"], 2)

    def test_scenario_recovery_attempt_limit(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        limit = FixtureLimits.recovery_attempts_per_job
        self.assertEqual(limit, 3)
        box, job = self.setup_job(limit=limit)
        for attempt in range(1, limit + 1):
            with self.subTest(attempt=attempt):
                self.pause(box, job)
                decision = self.resume(box, job, box.fresh(FIRST_COMMENT + attempt))
                self.assertEqual((decision.allowed, decision.counted, decision.attempts), (True, True, attempt))
            if attempt == 2:
                box.restart()  # across a restart: new store, authority and gate, the same state directory
                box.gate = self.gate_for(box, limit)
                self.assertEqual(box.gate.attempts(job)["attempts"], 2)
        self.assertEqual(box.gate.attempts(job)["attempts"], 3)
        with self.subTest("beyond the limit, with every other condition holding"):
            self.pause(box, job)
            calls = list(box.executor.calls)
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 4))
            self.assertEqual((decision.allowed, decision.blocker, decision.executed),
                             (False, "recovery limit reached", False))
            state = box.raw(job)
            self.assertEqual((state["paused"], state["active"]["comment_id"]), (True, FIRST_COMMENT + 3))
            self.assertEqual(box.executor.calls, calls)
        with self.subTest("across a restart at the limit"):
            box.restart()
            box.gate = self.gate_for(box, limit)
            self.assertEqual(box.gate.attempts(job)["attempts"], 3)
            decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 5))
            self.assertEqual((decision.allowed, decision.blocker), (False, "recovery limit reached"))
            self.assertEqual(box.gate.attempts(job)["attempts"], 3)

    def test_recovery_blocked_polls_do_not_exhaust_limit(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        name = self.unknown_effect(box, job)
        self.pause(box, job)
        with self.subTest("polls with an unavailable read-back are never counted"):
            outage = ReadBack(OSError("fabricated outage"))
            for _ in range(50):
                self.assertEqual(box.gate.evaluate(job, box.run_path, read_back=outage).blocker,
                                 "escaped effect not terminal")
            counter = box.gate.attempts(job)
            self.assertEqual((counter["attempts"], counter["last_counted"]), (0, None))
            self.assertIsNotNone(counter["last_poll"])  # only the last-poll marker moved
        absent = ReadBack("absent")
        with self.subTest("50 repeated blocked polls with an identical snapshot count once, not 50 times"):
            for _ in range(50):
                self.assertEqual(box.gate.evaluate(job, box.run_path, read_back=absent).blocker,
                                 "escaped effect not terminal")
            self.assertEqual(box.gate.attempts(job)["attempts"], 1)
        with self.subTest("a poll without the claim is not counted"):
            _controller_claim.reset_claim()
            for _ in range(5):
                self.assertEqual(box.gate.evaluate(job, box.run_path, read_back=absent).blocker, "claim not held")
            self.assertEqual(box.gate.attempts(job)["attempts"], 1)
            _controller_claim.acquire(box.directory, FIXTURE_TARGET, "fixture-controller-1", clock=box.clock,
                                      authorizer=lambda previous, controller: True)
        with self.subTest("a changed snapshot with every read available counts once"):
            event = box.fresh(FIRST_COMMENT + 1)
            for _ in range(5):
                box.gate.evaluate(job, box.run_path, event=event, read_back=absent)
            self.assertEqual(box.gate.attempts(job)["attempts"], 2)
        self.assertEqual(box.raw(job)["ledger"][name], UNKNOWN)

    def test_recovery_at_limit_stays_blocked_and_holds_slot(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        self.confirmed_effect(box, job, "launch")
        self.pause(box, job)
        event = box.fresh(FIRST_COMMENT + 1)
        self.assertEqual(box.gate.evaluate(job, box.run_path).blocker, "no fresh nomination")
        fd = os.open(self.lock_file(box), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(box.gate.evaluate(job, box.run_path).blocker, "exclusion not established")
            self.assertEqual(box.gate.evaluate(job, box.run_path, event=event).blocker,
                             "exclusion not established")
        finally:
            os.close(fd)
        self.assertEqual(box.gate.attempts(job)["attempts"], FixtureLimits.recovery_attempts_per_job)
        with self.subTest("at the limit the decision is the fixed category even with everything else holding"):
            decision = self.resume(box, job, event)
            self.assertEqual((decision.allowed, decision.blocker), (False, "recovery limit reached"))
            self.assertEqual(box.executor.calls, [])
            self.assertIn("recovery limit reached", BLOCKERS)
        with self.subTest("the job stays paused and keeps its slot (P-05)"):
            self.assertTrue(box.raw(job)["paused"])
            self.assertEqual([item["id"] for item in box.store.active_bound_jobs()], [job["id"]])
            self.assertEqual(box.gate.attempts(job)["attempts"], FixtureLimits.recovery_attempts_per_job)
        with self.subTest("no Phase 8 module offers an abandon or a counter reset (positive controls included)"):
            def offenders(source):
                return [node.name for node in ast.walk(ast.parse(source))
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and ("abandon" in node.name.lower() or "reset_attempt" in node.name.lower()
                             or "reset_counter" in node.name.lower() or "release_slot" in node.name.lower())]

            for name in phase8_module_names():
                source = (ROOT / "factory" / "bin" / f"{name}.py").read_text()
                self.assertEqual(offenders(source), [], name)
            self.assertIn("_recovery_gate", phase8_module_names())  # the scan covers this plan's own module
            for control in ("def abandon(job):\n    pass\n", "async def reset_attempts(job):\n    pass\n",
                            "class A:\n    def abandon_job(self):\n        pass\n"):
                self.assertNotEqual(offenders(control), [], control)

    def test_recovery_no_takeover_by_clock(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job()
        name = self.unknown_effect(box, job)
        self.pause(box, job)
        event = box.fresh(FIRST_COMMENT + 1)
        absent = ReadBack("absent")
        previous = json.loads(self.claim_bytes(box))
        box.clock.advance(1_000_000)
        with self.subTest("a very large clock advance never turns a blocked decision into an allowed one"):
            for _ in range(2):
                decision = self.resume(box, job, event, read_back=absent)
                self.assertEqual((decision.allowed, decision.blocker), (False, "escaped effect not terminal"))
            self.assertEqual((box.raw(job)["ledger"][name], box.executor.calls), (UNKNOWN, []))
        _controller_claim.reset_claim()
        claim_before = self.claim_bytes(box)
        evidences = [age_evidence(kind, previous, box.clock, 60) for kind in ("timeout", "lease", "heartbeat")]
        evidences.append(revision_evidence(previous, 1, 10 ** 6))
        for evidence in evidences:
            with self.subTest(kind=evidence.kind):
                self.assertTrue(evidence.excluded)  # the hint says "excluded"; it is not authority
                decision = authorize_transfer(evidence, previous)
                self.assertEqual((decision.granted, decision.category), (False, "not exclusion evidence"))
                with self.assertRaises(ClaimError) as refused:
                    acquire(box.directory, FIXTURE_TARGET, SECOND, clock=box.clock,
                            authorizer=transfer_authorizer(evidence))
                self.assertEqual(refused.exception.category, "transfer not authorized")
                self.assertEqual(self.claim_bytes(box), claim_before)
                self.assert_not_held()

    def test_recovery_resume_uses_headroom_not_capacity(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box, job = self.setup_job(limit=5)
        box.store = make_store(box.directory, box.clock, box.lock_path, box.jobs, tombstone_ceiling=6,
                               resume_headroom=2)
        _nomination_store.configure_gate(box.store)
        box.authority = NominationAuthority(box.store, box.provider, box.reader, fixture_allowlist_check)
        box.gate = self.gate_for(box, 5)
        fill_store(box.store, box.lock_path, 3, first_comment=5100, first_issue=400)
        self.assertEqual(len(box.store.entries()), 4)  # ceiling 6 minus headroom 2
        with self.subTest("new work is refused at the ceiling minus the headroom"):
            with self.assertRaises(NominationRefused) as refused:
                admit_under_lock(box.store, box.lock_path, fixture_nomination(5200, issue=500, created_at=box.clock.now))
            self.assertEqual(refused.exception.args[0], "tombstone ceiling")
        with patch.object(box.store, "admit", Mock(wraps=box.store.admit)) as admit:
            for number, expected in ((1, 5), (2, 6)):
                with self.subTest(resume=number):
                    self.pause(box, job)
                    decision = self.resume(box, job, box.fresh(FIRST_COMMENT + number))
                    self.assertTrue(decision.allowed)
                    self.assertEqual(len(box.store.entries()), expected)  # resume used the reserved headroom
            with self.subTest("beyond the ceiling resume is refused too"):
                self.pause(box, job)
                decision = self.resume(box, job, box.fresh(FIRST_COMMENT + 3))
                self.assertEqual((decision.allowed, decision.blocker), (False, "no fresh nomination"))
                self.assertEqual(len(box.store.entries()), 6)
            admit.assert_not_called()  # resume never requests new-work capacity

    # ---- gap closure 08.1: the capped poll counter (O-18) and the resume write recheck (O-15) ---------

    def test_gap_o18_a_counted_blocked_poll_never_passes_the_limit(self):
        """O-18: two blocked polls both pass the limit check on the same counter. The second one runs completely
        inside the first one's read-back and takes the last attempt; the first is then not counted.
        contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        for label, limit, counted, total in (("one attempt left", 1, False, 1),
                                             ("positive control: two attempts left, both polls count", 2, True, 2)):
            with self.subTest(label):
                box, job = self.setup_job(f"o18-{limit}", limit=limit)
                self.unknown_effect(box, job)
                self.pause(box, job)
                run_second = box.directory / "run-second.json"  # its own run state, so its own run lock
                save_run(run_second, new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}))
                event, nested = box.fresh(FIRST_COMMENT + 1), []

                def interleaving(effect):
                    nested.append(box.gate.evaluate(job, run_second, event=event, read_back=ReadBack("absent")))
                    return "absent"

                outer = box.gate.evaluate(job, box.run_path, read_back=interleaving)
                second = nested[0]
                self.assertEqual((second.blocker, second.counted, second.attempts),
                                 ("escaped effect not terminal", True, 1))
                self.assertNotEqual(outer.snapshot, second.snapshot)
                self.assertEqual((outer.blocker, outer.counted, outer.attempts),
                                 ("escaped effect not terminal", counted, total))
                counter = box.gate.attempts(job)
                self.assertEqual(counter["attempts"], total)
                self.assertEqual(counter["last_poll"], outer.snapshot)  # the last-poll marker still moves

    def test_gap_o15_a_pause_recorded_around_the_resume_write_dispatches_nothing(self):
        """O-15: a shared pause recorded after the recovery decision, before, during or after the resume write,
        dispatches nothing. contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""

        def report(box):
            _controller_claim.report_failure(box.directory, "repository-safety signal", authority=box.authority,
                                             store=box.store, clock=box.clock)

        def paused_job(name):
            box, job = self.setup_job(name)
            self.pause(box, job)
            return box, job, box.fresh(FIRST_COMMENT + 1)

        with self.subTest("after the decision and before the resume write"):
            box, job, event = paused_job("o15-before")
            original = box.gate._reserve

            def reserve(*args):
                reservation = original(*args)
                report(box)
                return reservation

            written = (tree_digest(box.directory / "authority"), tree_digest(box.directory / "nominations"))
            with patch.object(box.gate, "_reserve", side_effect=reserve):
                decision = self.resume(box, job, event)
            self.assertEqual((decision.allowed, decision.blocker, decision.executed, decision.counted),
                             (False, "shared pause active", False, False))
            self.assertEqual(box.executor.calls, [])
            self.assertEqual((tree_digest(box.directory / "authority"), tree_digest(box.directory / "nominations")),
                             written)  # no transition and no consumed nomination
            self.assertEqual((decision.attempts, box.gate.attempts(job)["attempts"]), (0, 0))  # released

        for label, name, during in (("during the resume write", "o15-during", True),
                                    ("after the resume write and before dispatch", "o15-after", False)):
            with self.subTest(label):
                box, job, event = paused_job(name)
                original = box.authority.supersede_and_install

                def write(*args, **kwargs):
                    if during:
                        report(box)  # the job is still paused here, so the report cannot pause it again
                    original(*args, **kwargs)
                    if not during:
                        report(box)

                with patch.object(box.authority, "supersede_and_install", side_effect=write):
                    decision = self.resume(box, job, event)
                self.assertEqual((decision.allowed, decision.blocker, decision.executed, decision.counted),
                                 (False, "shared pause active", False, True))
                self.assertEqual(box.executor.calls, [])
                state = box.raw(job)
                self.assertEqual((state["paused"], state["active"]["comment_id"], len(state["history"])),
                                 (True, FIRST_COMMENT + 1, 1))
                self.assertEqual(box.gate.attempts(job)["attempts"], 1)  # the transition happened: counted
                self.assertTrue((box.directory / "controller" / "shared-pause.json").exists())

        with self.subTest("positive control: with no pause the resume writes and dispatches"):
            box, job, event = paused_job("o15-control")
            decision = self.resume(box, job, event)
            self.assertEqual((decision.allowed, decision.executed, box.executor.calls), (True, True, ["launch"]))
        with self.subTest("positive control: a clearable pause present at the decision still resumes"):
            box, job, event = paused_job("o15-clearable")
            report(box)
            decision = self.resume(box, job, event)
            self.assertEqual((decision.allowed, decision.executed, decision.cleared_shared_pause), (True, True, True))

    def test_gap_o15_the_resume_write_path_has_only_the_gate_as_caller(self):
        """O-15: the recheck lives in the gate because the gate is the only production caller of the resume write
        path. A new caller of any link fails here. A static scan by name: a call through another name is not seen."""
        links = ("check_resume", "record_resume", "admit_resume", "_apply", "supersede_and_install", "recover",
                 "_install")

        def callers(sources):
            found = {link: set() for link in links}

            def visit(module, node, function):
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, ast.Call):
                        name = getattr(child.func, "attr", getattr(child.func, "id", None))
                        # NominationAuthority.recover takes creation_lock; _intake_admission.recover does not.
                        if name in found and (name != "recover"
                                              or any(word.arg == "creation_lock" for word in child.keywords)):
                            found[name].add(f"{module}:{function}")
                    visit(module, child, child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                          else function)

            for module, source in sources.items():
                visit(module, ast.parse(source), "<module>")
            return found

        sources = {path.stem: path.read_text() for path in (ROOT / "factory" / "bin").iterdir()
                   if path.is_file() and path.suffix in ("", ".py")}
        self.assertLessEqual({"job", "_recovery_gate", "_nomination_authority", "_intake_admission"}, set(sources))
        expected = {"check_resume": {"_nomination_authority:supersede_and_install"},
                    "record_resume": {"_nomination_authority:_apply"},
                    "admit_resume": set(),
                    "_apply": {"_nomination_authority:supersede_and_install", "_nomination_authority:recover"},
                    "supersede_and_install": {"_recovery_gate:_install"},
                    "recover": set(),
                    "_install": {"_recovery_gate:_inner"}}
        self.assertEqual(callers(sources), expected)
        with self.subTest("positive controls: an added caller of each link is reported"):
            for link in links:
                added = f"def sneak(thing):\n    thing.{link}(creation_lock=None)\n"
                self.assertIn("synthetic:sneak", callers({**sources, "synthetic": added})[link], link)
        with self.subTest("the unrelated recover without a creation lock is not counted"):
            self.assertEqual(callers({"other": "def f():\n    recover(JOBS, expected)\n"})["recover"], set())

    def test_reconcile_interrupted_merge_records_ledger_for_nominated_job(self):
        """The runner's read-back wiring, at the unit level (a full run needs a real subprocess fixture)."""
        box, job = self.setup_job()
        recorded = {"merge_pr": 12, "head": "a" * 40, "merge_method": "merge"}
        name = effect_name("merge", bind_digest("merge", job["id"], {
            "pr": 12, "head": "a" * 40, "repository": "o/r", "method": "merge"}))
        box.authority.begin_effect(job, name, revision=self.revision(box, job))
        with self.subTest("a verified read-back confirms the started merge effect through reconcile"):
            _nominated_runner._record_merge_ledger(job, "o/r", recorded, True)
            self.assertEqual(box.raw(job)["ledger"][name], CONFIRMED)
            self.assertEqual([item["observed"] for item in _effect_fence.observations(box.directory, job["id"])],
                             ["completed"])
        other_box, other_job = self.setup_job("unverified")
        other_name = effect_name("merge", bind_digest("merge", other_job["id"], {
            "pr": 12, "head": "a" * 40, "repository": "o/r", "method": "merge"}))
        other_box.authority.begin_effect(other_job, other_name, revision=self.revision(other_box, other_job))
        with self.subTest("an unconfirmed read-back leaves it UNKNOWN (never terminal)"):
            _nominated_runner._record_merge_ledger(other_job, "o/r", recorded, False)
            self.assertEqual(other_box.raw(other_job)["ledger"][other_name], UNKNOWN)
            self.assertEqual(record_merge_read_back(other_job, "o/r", recorded, "completed", clock=box.clock)["status"],
                             CONFIRMED)  # an UNKNOWN effect can later be confirmed by an authoritative read-back
        with self.subTest("a job without the marker behaves exactly as before: no Phase 8 call at all"):
            with patch("_recovery_gate.record_merge_read_back") as spy:
                self.assertIsNone(_nominated_runner._record_merge_ledger({"id": "001-legacy"}, "o/r", recorded, True))
                self.assertIsNone(_nominated_runner._record_merge_ledger({"id": "001-legacy"}, "o/r", recorded, False))
            spy.assert_not_called()
        with self.subTest("a nominated job without the claim refuses with an instruction not to replay"):
            _controller_claim.reset_claim()
            with self.assertRaises(ValidationError) as refused:
                _nominated_runner._record_merge_ledger(other_job, "o/r", recorded, True)
            self.assertIn("do not replay", str(refused.exception))
        with self.subTest("the call site: _reconcile_interrupted_merge calls the hook once, after saving the run"):
            tree = ast.parse((ROOT / "factory" / "bin" / "_nominated_runner.py").read_text())
            function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                            and node.name == "_reconcile_interrupted_merge")
            calls = [node.func.id for node in sorted(
                (node for node in ast.walk(function) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)
                 and node.func.id in ("save_run", "_publish", "_record_merge_ledger")),
                key=lambda node: (node.lineno, node.col_offset))]
            self.assertEqual(calls.count("_record_merge_ledger"), 1)
            self.assertEqual(calls[-3:], ["save_run", "_publish", "_record_merge_ledger"])
        with self.subTest("resume_point follows the last confirmed class"):
            names = {"launch-a": CONFIRMED, "push-a": CONFIRMED, "pr_create-a": UNKNOWN}
            self.assertEqual((resume_point({}), resume_point(names), resume_point({"merge-a": CONFIRMED})),
                             ("launch", "pr_create", None))
            with self.assertRaises(GateError):
                RecoveryGate(box.directory, FIXTURE_TARGET, box.authority, box.registry, box.clock, attempt_limit=0)


if __name__ == "__main__":
    unittest.main()
