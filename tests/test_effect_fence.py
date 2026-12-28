"""AC-307, AC-308: the transfer-authorization contract and ambiguous-effect reconciliation (plan 08-05).

Offline; fakes and fabricated values only. Every "effect" is a ledger entry or a counter: nothing is
dispatched, no model runs and nothing reaches GitHub. SCOPE: this exercises a LOCAL FENCE CONTRACT
against FAKE observations. DR-06 stays UNRESOLVED: no fence mechanism exists, the positive cross-host
fence and late writes across a real transfer are NOT provable offline and stay UNKNOWN (U-02, U-05),
and complete HOST-02 stays unmet in v0.3. A read-back that shows an effect absent at one instant is
not terminal.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_TARGET, FakeFence, FixtureClock, fixture_allowlist_check,
                                 offline_effect_guard)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _effect_checkpoint
import _nomination_store
from _controller_claim import ClaimError, require_held
from _effect_checkpoint import CheckpointRefused, bind_digest, effect_checkpoint, effect_name
from _effect_fence import (AGE_KINDS, DENIAL_CATEGORIES, EXCLUSION_KINDS, FenceError, TransferEvidence,
                           age_evidence, authorize_transfer, observations, reconcile, revision_evidence,
                           same_host_evidence, transfer_authorizer)
from _nomination_authority import CONFIRMED, REFUSED, STARTED, UNKNOWN, AuthorityError

SECOND = "fixture-controller-2"
THIRD = "fixture-controller-3"


class ScriptedReadBack:
    """A fake authoritative read-back. It answers per effect name and records every question."""

    def __init__(self, answers=None, default="absent"):
        self.answers, self.default, self.asked = dict(answers or {}), default, []

    def __call__(self, effect):
        self.asked.append(effect)
        answer = self.answers.get(effect, self.default)
        if isinstance(answer, BaseException):
            raise answer
        return answer


class FenceTestCase(unittest.TestCase):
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

    # ---- helpers ------------------------------------------------------------

    def box_and_job(self, name="box", index=0):
        box = Sandbox(self, name)
        job, nomination = box.add_job(index)
        box.nomination = nomination
        box.authority.load(job)  # initialise the authority record (revision 1) before any assertion reads it
        _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
        return box, job

    @staticmethod
    def claim_path(box):
        return box.directory / "controller" / "claim.json"

    def claim_bytes(self, box):
        return self.claim_path(box).read_bytes()

    def claim_record(self, box):
        return json.loads(self.claim_path(box).read_text())

    def acquire(self, box, controller, authorizer):
        return _controller_claim.acquire(box.directory, FIXTURE_TARGET, controller, clock=box.clock,
                                         authorizer=authorizer)

    def assert_transfer_refused(self, box, controller, authorizer):
        """The claim refuses, changes nothing and this process holds no claim afterwards."""
        before = self.claim_bytes(box)
        with self.assertRaises(ClaimError) as caught:
            self.acquire(box, controller, authorizer)
        self.assertEqual(caught.exception.category, "transfer not authorized")
        self.assertEqual(self.claim_bytes(box), before)
        with self.assertRaises(ClaimError) as held:
            require_held()
        self.assertEqual(held.exception.category, "not held")

    def assert_effects_blocked(self, box, job, label):
        """Recovery stays blocked: the checkpoint defers with no read and no ledger entry."""
        asked = (list(box.provider.requested), list(box.reader.asked), box.raw(job)["ledger"])
        with self.assertRaises(CheckpointRefused) as caught:
            effect_checkpoint(job, "push", bind_digest("push", job["id"], {"label": label}), "before")
        self.assertEqual(caught.exception.category, "claim not held")
        self.assertEqual((list(box.provider.requested), list(box.reader.asked), box.raw(job)["ledger"]), asked)

    def revision(self, box, job):
        return box.authority.load(job)["revision"]

    def begin(self, box, job, effect):
        return box.authority.begin_effect(job, effect, revision=self.revision(box, job))

    # ---- the five Task 1 tests ------------------------------------------------

    def test_scenario_stale_revisions(self):
        box, job = self.box_and_job()
        old = self.revision(box, job)
        box.authority.refuse_effect(job, "bump-1", revision=old)  # a valid write moves the revision
        current = self.revision(box, job)
        self.assertEqual(current, old + 1)
        authority_before = box.authority_path(job).read_bytes()
        claim_before = self.claim_bytes(box)
        calls = {
            "pause": lambda: box.authority.pause(job, "nomination edited", revision=old),
            "begin_effect": lambda: box.authority.begin_effect(job, "late-effect", revision=old),
            "confirm_effect": lambda: box.authority.confirm_effect(job, "bump-1", revision=old),
            "mark_unknown": lambda: box.authority.mark_unknown(job, "bump-1", revision=old),
            "refuse_effect": lambda: box.authority.refuse_effect(job, "late-effect", revision=old),
            "reconcile_effect": lambda: box.authority.reconcile_effect(job, "bump-1", "confirmed", revision=old),
        }
        for name, call in calls.items():
            with self.subTest(write=name):
                with self.assertRaises(AuthorityError) as caught:
                    call()
                self.assertEqual(caught.exception.category, "stale revision")
                self.assertEqual(box.authority_path(job).read_bytes(), authority_before)  # changes nothing
        with self.subTest("no authority was transferred"):
            self.assertEqual(self.claim_bytes(box), claim_before)
            record = require_held()  # this controller still holds the claim, same epoch
            self.assertEqual((record["epoch"], record["controller_id"]), (1, "fixture-controller-1"))
            self.assertEqual(box.raw(job)["ledger"], {"bump-1": REFUSED})
        with self.subTest("positive control: the current revision is accepted"):
            box.authority.refuse_effect(job, "bump-2", revision=current)
            self.assertEqual(self.revision(box, job), current + 1)

    def test_scenario_cas_only_handoff_refusal(self):
        box, job = self.box_and_job()
        revision = self.revision(box, job)
        previous = self.claim_record(box)
        claim_before = self.claim_bytes(box)
        # The second controller is a different holder: this process stops holding the claim, and the
        # second controller wins a perfectly valid revision bump on the authority record.
        _controller_claim.reset_claim()
        bumped = box.authority.refuse_effect(job, "bump-1", revision=revision)
        self.assertEqual(bumped["revision"], revision + 1)
        with self.subTest("it cannot pass the checkpoint without the claim: it defers, zero effects"):
            self.assert_effects_blocked(box, job, "after-the-bump")
            self.assertEqual(box.raw(job)["ledger"], {"bump-1": REFUSED})  # no effect was started
        evidence = revision_evidence(previous, revision, bumped["revision"])
        with self.subTest("a revision change alone is rejected as transfer evidence"):
            self.assertTrue(evidence.excluded)  # the hint a naive reader might trust
            decision = authorize_transfer(evidence, previous)
            self.assertEqual((decision.granted, decision.category), (False, "not exclusion evidence"))
            self.assert_transfer_refused(box, SECOND, transfer_authorizer(evidence))
            self.assertEqual(self.claim_bytes(box), claim_before)
        with self.subTest("recovery stays blocked after the refused transfer"):
            self.assert_effects_blocked(box, job, "still-blocked")

    def test_scenario_timeout_and_heartbeat_takeover_refusal(self):
        box, job = self.box_and_job()
        previous = self.claim_record(box)
        claim_before = self.claim_bytes(box)
        _controller_claim.reset_claim()  # the previous holder is gone
        clock = FixtureClock()
        clock.advance(10 ** 7)  # far beyond any lease or heartbeat age
        self.assertEqual(sorted(AGE_KINDS), ["heartbeat", "lease", "timeout"])
        for kind in AGE_KINDS:
            with self.subTest(kind=kind):
                evidence = age_evidence(kind, previous, clock, 60)
                self.assertTrue(evidence.excluded)  # "very old" is only a hint, never authority
                decision = authorize_transfer(evidence, previous)
                self.assertEqual((decision.granted, decision.category), (False, "not exclusion evidence"))
                self.assert_transfer_refused(box, SECOND, transfer_authorizer(evidence))
                self.assertEqual(self.claim_record(box)["epoch"], 1)  # no epoch was taken
                self.assertEqual(self.claim_bytes(box), claim_before)
                self.assert_effects_blocked(box, job, kind)
        with self.subTest("a young claim is no different: age is simply not evidence"):
            self.assertFalse(age_evidence("lease", previous, box.clock, 60).excluded)
            self.assert_transfer_refused(box, SECOND,
                                        transfer_authorizer(age_evidence("lease", previous, box.clock, 60)))
        with self.subTest("positive control: the claim is otherwise acquirable (exclusion evidence)"):
            self.assertEqual(self.acquire(box, SECOND, FakeFence(True).authorizer())["epoch"], 2)

    def test_scenario_fence_contract(self):
        box, job = self.box_and_job()
        previous = self.claim_record(box)
        self.assertEqual(previous["epoch"], 1)
        with self.subTest("only the two exclusion kinds can grant, and only when excluded is exactly True"):
            self.assertEqual(sorted(EXCLUSION_KINDS), ["fence", "same-host-exclusion"])
            for kind in ("revision", "timeout", "lease", "heartbeat"):
                self.assertEqual(authorize_transfer(TransferEvidence(kind, 1, True), previous).category,
                                 "not exclusion evidence")
            for kind in EXCLUSION_KINDS:
                self.assertEqual(authorize_transfer(TransferEvidence(kind, 1, True), previous).granted, True)
                self.assertEqual(authorize_transfer(TransferEvidence(kind, 1, False), previous).category,
                                 "old path not excluded")
                for unknown in (None, "true", 1, "unknown"):
                    self.assertEqual(authorize_transfer(TransferEvidence(kind, 1, unknown), previous).category,
                                     "exclusion unknown")
                self.assertEqual(authorize_transfer(TransferEvidence(kind, 0, True), previous).category,
                                 "stale evidence")  # evidence about another epoch
            for bad in ("fence", None, TransferEvidence("bogus", 1, True), TransferEvidence("fence", "1", True)):
                self.assertEqual(authorize_transfer(bad, previous).category, "invalid evidence")
            self.assertEqual(authorize_transfer(TransferEvidence("fence", 1, True), "record").category,
                             "invalid evidence")
            self.assertTrue(set(DENIAL_CATEGORIES) >= {"invalid evidence", "stale evidence"})
        for controller, label in ((SECOND, "another controller"), ("fixture-controller-1", "a restart"),
                                  (THIRD, "a same-host replacement")):
            for excluded in (False, None):
                with self.subTest(fence=excluded, case=label):
                    _controller_claim.reset_claim()
                    fence = FakeFence(excluded)
                    self.assert_transfer_refused(box, controller, fence.authorizer())
                    self.assertEqual(fence.asked, [1])  # the fake was asked about the old epoch
                    self.assert_effects_blocked(box, job, f"{label}-{excluded}")
        for excluded in (False, None):
            with self.subTest(same_host=excluded):
                _controller_claim.reset_claim()
                self.assert_transfer_refused(box, THIRD, transfer_authorizer(same_host_evidence(1, excluded)))
        with self.subTest("stale same-host evidence grants nothing"):
            _controller_claim.reset_claim()
            self.assert_transfer_refused(box, THIRD, transfer_authorizer(same_host_evidence(0, True)))
        with self.subTest("an exclusion fake that says excluded grants the transfer, for any controller"):
            _controller_claim.reset_claim()
            fence = FakeFence(True)
            record = self.acquire(box, SECOND, fence.authorizer())
            self.assertEqual((record["epoch"], record["controller_id"]), (2, SECOND))
            self.assertEqual(require_held()["epoch"], 2)
            evidence = effect_checkpoint(job, "push", bind_digest("push", job["id"], {"label": "after"}), "before")
            self.assertEqual(evidence.effect_class, "push")  # recovery unblocked by the grant only
        with self.subTest("a restart of the same controller needs the same evidence"):
            _controller_claim.reset_claim()
            self.assert_transfer_refused(box, SECOND, FakeFence(False).authorizer())
            self.assertEqual(self.acquire(box, SECOND, transfer_authorizer(same_host_evidence(2, True)))["epoch"], 3)
        with self.subTest("the fence module is handed in by the caller; the claim never imports it"):
            source = Path(_controller_claim.__file__).read_text()
            self.assertNotIn("_effect_fence", source)

    def test_scenario_ambiguous_effect_replay_refusal(self):
        box, job = self.box_and_job()
        clock = box.clock
        with self.subTest("begin on a started, unknown or confirmed effect is refused"):
            for name in ("e-started", "e-unknown", "e-confirmed"):
                self.begin(box, job, name)
            box.authority.mark_unknown(job, "e-unknown", revision=self.revision(box, job))
            box.authority.confirm_effect(job, "e-confirmed", revision=self.revision(box, job))
            ledger = box.raw(job)["ledger"]
            self.assertEqual(ledger, {"e-started": STARTED, "e-unknown": UNKNOWN, "e-confirmed": CONFIRMED})
            before = box.authority_path(job).read_bytes()
            for name in ledger:
                with self.assertRaises(AuthorityError) as caught:
                    self.begin(box, job, name)
                self.assertEqual(caught.exception.category, "effect already begun")
            self.assertEqual(box.authority_path(job).read_bytes(), before)  # nothing replayed or cancelled
        with self.subTest("an effect that is not started or unknown is not reconciled"):
            read_back = ScriptedReadBack()
            for name in ("e-confirmed", "never-begun"):
                with self.assertRaises(FenceError) as caught:
                    reconcile(box.authority, job, name, read_back, clock=clock)
                self.assertEqual(caught.exception.category, "nothing to reconcile")
            self.assertEqual((read_back.asked, box.authority_path(job).read_bytes()), ([], before))
        with self.subTest("reconcile maps each read-back to exactly one ledger outcome"):
            cases = {"r-completed": ("completed", CONFIRMED), "r-refused": ("refused", REFUSED),
                     "r-absent": ("absent", UNKNOWN), "r-unavailable": ("unavailable", UNKNOWN),
                     "r-error": (RuntimeError("fixture read-back failed"), UNKNOWN),
                     "r-garbage": ("maybe", UNKNOWN), "r-none": (None, UNKNOWN)}
            for name in cases:
                self.begin(box, job, name)
            read_back = ScriptedReadBack({name: answer for name, (answer, _) in cases.items()})
            for name, (answer, expected) in cases.items():
                result = reconcile(box.authority, job, name, read_back, clock=clock)
                self.assertEqual(result["status"], expected, name)
                self.assertEqual(box.raw(job)["ledger"][name], expected, name)
            self.assertEqual(read_back.asked, list(cases))
            seen = {item["effect"]: item["observed"] for item in observations(box.directory, job["id"])}
            self.assertEqual(seen, {"r-completed": "completed", "r-refused": "refused", "r-absent": "absent",
                                    "r-unavailable": "unavailable", "r-error": "unavailable",
                                    "r-garbage": "unavailable", "r-none": "unavailable"})
        with self.subTest("an absent read-back is not terminal: it never becomes refused or confirmed"):
            self.assertEqual(box.raw(job)["ledger"]["r-absent"], UNKNOWN)
            with self.assertRaises(AuthorityError) as caught:  # still no replay of the unknown effect
                self.begin(box, job, "r-absent")
            self.assertEqual(caught.exception.category, "effect already begun")
        with self.subTest("no timeout and no restart converts unknown to success or failure"):
            unknown = {name: state for name, state in box.raw(job)["ledger"].items() if state == UNKNOWN}
            self.assertGreaterEqual(len(unknown), 5)
            before = box.authority_path(job).read_bytes()
            clock.advance(10 ** 7)
            authority = box.restart()  # a new store and authority on the same directories
            self.assertEqual(authority.load(job)["ledger"], box.raw(job)["ledger"])  # reloaded unchanged
            self.assertEqual(box.authority_path(job).read_bytes(), before)
            for name in unknown:  # a further absent or unavailable read-back changes nothing, not even revision
                result = reconcile(authority, job, name, ScriptedReadBack(default="absent"), clock=clock)
                self.assertEqual(result["status"], UNKNOWN)
                result = reconcile(authority, job, name, ScriptedReadBack(default="unavailable"), clock=clock)
                self.assertEqual(result["status"], UNKNOWN)
            self.assertEqual(box.authority_path(job).read_bytes(), before)
        with self.subTest("only an authoritative completed read-back confirms an unknown effect"):
            result = reconcile(box.authority, job, "r-absent", ScriptedReadBack(default="completed"), clock=clock)
            self.assertEqual(result["status"], CONFIRMED)
            self.assertEqual(box.raw(job)["ledger"]["r-absent"], CONFIRMED)
        with self.subTest("reconcile needs the claim and changes nothing without it"):
            _controller_claim.reset_claim()
            before = box.authority_path(job).read_bytes()
            read_back = ScriptedReadBack(default="completed")
            with self.assertRaises(FenceError) as caught:
                reconcile(box.authority, job, "r-garbage", read_back, clock=clock)
            self.assertEqual(caught.exception.category, "claim not held")
            self.assertEqual((read_back.asked, box.authority_path(job).read_bytes()), ([], before))


if __name__ == "__main__":
    unittest.main()
