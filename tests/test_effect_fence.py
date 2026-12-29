"""AC-307, AC-308: the transfer-authorization contract and ambiguous-effect reconciliation (plan 08-05).

Offline; fakes and fabricated values only. Every "effect" is a ledger entry or a counter: nothing is
dispatched, no model runs and nothing reaches GitHub. SCOPE: this exercises a LOCAL FENCE CONTRACT
against FAKE observations. DR-06 stays UNRESOLVED: no fence mechanism exists, the positive cross-host
fence and late writes across a real transfer are NOT provable offline and stay UNKNOWN (U-02, U-05),
and complete HOST-02 stays unmet in v0.3. A read-back that shows an effect absent at one instant is
not terminal.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_TARGET, FakeFence, FixtureClock, ensure_claim, fixture_allowlist_check,
                                 genesis_id_of, offline_effect_guard, tree_digest)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _effect_checkpoint
import _effect_fence
import _nomination_store
from _controller_claim import ClaimError, require_held
from _effect_checkpoint import CheckpointRefused, bind_digest, effect_checkpoint, effect_name
from _effect_fence import (AGE_KINDS, DENIAL_CATEGORIES, EXCLUSION_KINDS, QUARANTINE_REASONS, AttemptRegistry,
                           FenceError, TransferEvidence, _identity_for, age_evidence, authorize_transfer,
                           observations, reconcile, revision_evidence, same_host_evidence, transfer_authorizer)
from _nomination_authority import CONFIRMED, REFUSED, STARTED, UNKNOWN, AuthorityError
from _nomination_store import CLAIM_NOT_BOUND
from _validation_state import new_run, propose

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

    # ---- the three Task 2 tests -----------------------------------------------

    @staticmethod
    def registry_path(box, job):
        return box.directory / "fence" / f"i-{job['id']}.json"

    @staticmethod
    def authoritative(box):
        """A digest of every authoritative tree: authority records, nomination store and claim."""
        return {name: tree_digest(box.directory / name) for name in ("authority", "nominations", "controller")}

    def test_scenario_unique_attempt_identities(self):
        box, job = self.box_and_job()
        registry = AttemptRegistry(box.directory)
        self.assertEqual(registry.attempt_counter(job), 0)
        first, again, other = (registry.issue(job, "push-a"), registry.issue(job, "push-a"),
                               registry.issue(job, "pr-b"))
        with self.subTest("separate attempts are distinct, stable and 64 hex characters"):
            self.assertEqual(len({first, again, other}), 3)
            for identity in (first, again, other):
                self.assertRegex(identity, r"^[a-f0-9]{64}$")
            self.assertEqual(registry.attempt_counter(job), 3)
        with self.subTest("the identity combines key digest, action, attempt, epoch and a random component"):
            fixed = AttemptRegistry(box.directory, random_source=lambda: "fixed-nonce")
            key_digest = hashlib.sha256(job["nomination"]["key"].encode()).hexdigest()
            identity = fixed.issue(job, "push-a")
            self.assertEqual(identity, _identity_for(key_digest, "push-a", 4, 1, "fixed-nonce"))
            for changed in (_identity_for("0" * 64, "push-a", 4, 1, "fixed-nonce"),
                            _identity_for(key_digest, "push-b", 4, 1, "fixed-nonce"),
                            _identity_for(key_digest, "push-a", 5, 1, "fixed-nonce"),
                            _identity_for(key_digest, "push-a", 4, 2, "fixed-nonce"),
                            _identity_for(key_digest, "push-a", 4, 1, "other-nonce")):
                self.assertNotEqual(identity, changed)
            self.assertEqual(AttemptRegistry(box.directory).attempt_counter(job), 4)
        with self.subTest("the identities and the counter survive a restart"):
            restarted = AttemptRegistry(box.directory)
            self.assertEqual(restarted.attempt_counter(job), 4)
            self.assertEqual({restarted.status(job, name) for name in (first, again, other)}, {"issued"})
        with self.subTest("a spent identity is refused and an unknown identity is not spendable"):
            registry.spend(job, first)
            self.assertTrue(registry.is_spent(job, first))
            with self.assertRaises(FenceError) as caught:
                registry.spend(job, first)
            self.assertEqual(caught.exception.category, "spent identity")
            for unknown in ("f" * 64, "x", 7, None):
                with self.assertRaises(FenceError) as caught:
                    registry.spend(job, unknown)
                self.assertEqual(caught.exception.category, "unknown identity")
                self.assertEqual(registry.status(job, unknown), "unissued")
            self.assertEqual({registry.status(job, again), registry.status(job, other)}, {"issued"})
        with self.subTest("reconcile never issues an identity: the counter and the registry file are unchanged"):
            for answer in ("completed", "absent"):
                effect = f"e-recon-{answer}"
                box.authority.begin_effect(job, effect, revision=self.revision(box, job))
                counter = registry.attempt_counter(job)
                content = self.registry_path(box, job).read_bytes()
                reconcile(box.authority, job, effect, ScriptedReadBack(default=answer), clock=box.clock)
                self.assertEqual(registry.attempt_counter(job), counter)
                self.assertEqual(self.registry_path(box, job).read_bytes(), content)
        with self.subTest("an identity is issued only under the held claim"):
            _controller_claim.reset_claim()
            with self.assertRaises(FenceError) as caught:
                registry.issue(job, "push-c")
            self.assertEqual(caught.exception.category, "claim not held")
            self.assertEqual(registry.attempt_counter(job), 4)

    def test_scenario_late_write_quarantine(self):
        box, job = self.box_and_job()
        registry = AttemptRegistry(box.directory)
        active = registry.issue(job, "push-active")
        previous_epoch = registry.issue(job, "push-old")
        spent = registry.issue(job, "push-spent")
        registry.spend(job, spent)
        quarantined = []

        def late(identity, reason, payload=None):
            """Submit a result that must be quarantined: every authoritative tree and the registry stay
            byte-identical, and exactly one retained quarantine record is added."""
            before = (self.authoritative(box), self.registry_path(box, job).read_bytes(), len(quarantined))
            result = registry.submit_result(job, identity, payload or {"value": "fixture"}, authority=box.authority,
                                            clock=box.clock)
            self.assertEqual(result, {"status": "quarantined", "reason": reason})
            self.assertEqual((self.authoritative(box), self.registry_path(box, job).read_bytes()), before[:2])
            records = registry.quarantined(job)
            self.assertEqual(len(records), before[2] + 1)
            self.assertEqual(records[-1]["reason"], reason)
            quarantined.append(records[-1])
            self.assertEqual(registry.quarantined(job), quarantined)  # earlier records retained

        with self.subTest("a result with an unknown identity"):
            for unknown in ("f" * 64, "short", 7, None):
                late(unknown, "unknown identity")
        with self.subTest("a result with a spent identity"):
            late(spent, "spent identity")
        with self.subTest("an unserializable or very large payload is still retained (by digest)"):
            late("e" * 64, "unknown identity", payload={"big": "x" * 10000})
            self.assertIsNone(quarantined[-1]["payload"])
            self.assertRegex(quarantined[-1]["payload_digest"], r"^[a-f0-9]{64}$")
            late("d" * 64, "unknown identity", payload={1, 2})
        with self.subTest("a result from a previous epoch (after a transfer)"):
            _controller_claim.reset_claim()
            self.assertEqual(self.acquire(box, SECOND, FakeFence(True).authorizer())["epoch"], 2)
            late(previous_epoch, "previous epoch")
            late(active, "previous epoch")
            self.assertEqual(registry.status(job, active), "issued")  # quarantine never spends
        current = registry.issue(job, "push-new")
        with self.subTest("a result for the active identity of the current epoch is accepted exactly once"):
            authority_before = self.authoritative(box)
            result = registry.submit_result(job, current, {"value": "fixture"}, authority=box.authority,
                                            clock=box.clock)
            self.assertEqual(result, {"status": "accepted", "identity": current})
            self.assertTrue(registry.is_spent(job, current))
            self.assertEqual(self.authoritative(box), authority_before)  # advancing state is the caller's act
            late(current, "spent identity")  # the second submission is a late write
        with self.subTest("a result arriving without the claim is quarantined"):
            unclaimed = registry.issue(job, "push-unclaimed")
            _controller_claim.reset_claim()
            late(unclaimed, "claim not held")
            self.assertEqual(registry.status(job, unclaimed), "issued")
        with self.subTest("a full quarantine drops nothing and accepts nothing"):
            count = len(registry.quarantined(job))
            with patch.object(_effect_fence, "MAX_QUARANTINE", count):
                with self.assertRaises(FenceError) as caught:
                    registry.submit_result(job, "c" * 64, {}, authority=box.authority, clock=box.clock)
            self.assertEqual(caught.exception.category, "quarantine full")
            self.assertEqual(registry.quarantined(job), quarantined)
        with self.subTest("the reasons are the closed set"):
            self.assertEqual({item["reason"] for item in quarantined}, set(QUARANTINE_REASONS) - {"after pause"})
        # A fresh job (and claim) for the pause case: a result that arrives after a pause is quarantined.
        other, other_job = self.box_and_job("paused-box", 1)
        other_registry = AttemptRegistry(other.directory)
        identity = other_registry.issue(other_job, "push-active")
        other.authority.pause(other_job, "nomination edited", revision=self.revision(other, other_job))
        with self.subTest("a result arriving after a pause"):
            before = (self.authoritative(other), self.registry_path(other, other_job).read_bytes())
            result = other_registry.submit_result(other_job, identity, {"value": "fixture"},
                                                  authority=other.authority, clock=other.clock)
            self.assertEqual(result, {"status": "quarantined", "reason": "after pause"})
            self.assertEqual((self.authoritative(other), self.registry_path(other, other_job).read_bytes()), before)
            self.assertEqual([item["reason"] for item in other_registry.quarantined(other_job)], ["after pause"])
            self.assertEqual(other_registry.status(other_job, identity), "issued")

    def test_begin_effect_registers_identity(self):
        box, job = self.box_and_job()
        registry = AttemptRegistry(box.directory, genesis_id=genesis_id_of(box.directory))  # G6: the checkpoint stamps it
        key_sets = (frozenset(new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1})),
                    frozenset(propose(new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}),
                                      "read", "failing-check", {"a": 1})))
        with self.subTest("a confirmed effect cannot begin again and consumes no identity"):
            digest_a = bind_digest("push", job["id"], {"label": "a"})
            evidence = effect_checkpoint(job, "push", digest_a, "before")
            self.assertRegex(evidence.attempt_identity, r"^[a-f0-9]{64}$")
            self.assertEqual(registry.status(job, evidence.attempt_identity), "issued")
            self.assertEqual(registry.attempt_counter(job), 1)
            self.assertEqual(box.raw(job)["ledger"], {effect_name("push", digest_a): STARTED})
            effect_checkpoint(job, "push", digest_a, "confirm")
            with self.assertRaises(CheckpointRefused) as caught:
                effect_checkpoint(job, "push", digest_a, "before")
            self.assertEqual(caught.exception.category, "effect already begun")
            self.assertEqual(registry.attempt_counter(job), 1)
        with self.subTest("a second begin on a started effect is refused and issues no further identity"):
            digest_b = bind_digest("pr_create", job["id"], {"label": "b"})
            second = effect_checkpoint(job, "pr_create", digest_b, "before")
            self.assertNotEqual(second.attempt_identity, evidence.attempt_identity)
            self.assertEqual(registry.attempt_counter(job), 2)
            with self.assertRaises(CheckpointRefused):
                effect_checkpoint(job, "pr_create", digest_b, "before")
            self.assertEqual(registry.attempt_counter(job), 2)
            self.assertEqual(box.raw(job)["ledger"][effect_name("pr_create", digest_b)], UNKNOWN)
        with self.subTest("a spent identity is refused by the checkpoint before anything starts"):
            other, other_job = self.box_and_job("spent-box", 1)
            digest = bind_digest("push", other_job["id"], {"label": "c"})
            with patch.object(AttemptRegistry, "is_spent", return_value=True):
                with self.assertRaises(CheckpointRefused) as caught:
                    effect_checkpoint(other_job, "push", digest, "before")
            self.assertEqual(caught.exception.category, "spent identity")
            self.assertEqual(other.raw(other_job)["ledger"], {})  # nothing began
            self.assertRegex(effect_checkpoint(other_job, "push", digest, "before").attempt_identity,
                             r"^[a-f0-9]{64}$")
        with self.subTest("no key was added to any digest-bound dict, the authority record or the marker"):
            run = new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1})
            self.assertEqual((frozenset(run), frozenset(propose(run, "read", "failing-check", {"a": 1}))), key_sets)
            self.assertEqual(key_sets[0], frozenset({
                "active", "base", "blocker", "check", "cursor", "dashboard", "history", "id", "issue", "model",
                "operator", "pending", "presentation", "repository", "scenario", "scenarios", "status", "version"}))
            self.assertEqual(key_sets[1], frozenset({
                "base", "check", "checkout", "context", "digest", "id", "issue", "model", "operation", "operator",
                "repository", "run", "scenario"}))
            # Plan 08-06 header edit (the only 08-05 test edit): the fixture store is genesis-stamped, so the
            # authority record now carries exactly ONE added key, the genesis id header, equal to the store's.
            self.assertEqual(set(box.raw(job)), {"version", "job_id", "revision", "active", "history", "paused",
                                                 "pause_reason", "ledger", "genesis_id"})
            self.assertEqual(box.raw(job)["genesis_id"], box.store.genesis_id())
            self.assertEqual(set(job["nomination"]), {"key", "digest"})
            for names in key_sets:
                self.assertNotIn("attempt_identity", names)

    # ---- gap closure 08.1: the claim's root and target bind fence use (O-16) ------------------

    def claim_for_another_target(self, box):
        """The claim at THIS root, built for another target (as the C4 checkpoint test builds it)."""
        other = {"repository_id": FIXTURE_TARGET["repository_id"] + 1, "repository": "other-owner/other"}
        _controller_claim.reset_claim()
        shutil.rmtree(box.directory / "controller")
        _controller_claim.initialize(box.directory, other)
        _controller_claim.acquire(box.directory, other, "fixture-c1", clock=box.clock)

    def claim_for_another_root(self, box):
        other = self.directory / f"{box.directory.name}-other-root"
        other.mkdir()
        ensure_claim(other, box.clock)

    def claim_for_this_root(self, box):
        _controller_claim.reset_claim()
        shutil.rmtree(box.directory / "controller")
        ensure_claim(box.directory, box.clock)

    def test_gap_o16_reconcile_refuses_a_claim_for_another_root_or_target(self):
        """O-16: reconcile writes the ledger and an observation only under a claim for the authority store's
        root and target. A refusal asks nothing and writes nothing."""
        box, job = self.box_and_job("o16-reconcile")
        for effect in ("push-root", "push-target", "push-own"):
            self.begin(box, job, effect)
        read_back = ScriptedReadBack(default="completed")

        for label, move_claim, effect in (("another state root", self.claim_for_another_root, "push-root"),
                                          ("another target", self.claim_for_another_target, "push-target")):
            with self.subTest(label):
                move_claim(box)
                before = tree_digest(box.directory)
                with self.assertRaises(FenceError) as caught:
                    reconcile(box.authority, job, effect, read_back, clock=box.clock)
                self.assertEqual(caught.exception.category, CLAIM_NOT_BOUND)
                self.assertEqual(tree_digest(box.directory), before)  # ledger and observations unchanged
                self.assertEqual(read_back.asked, [])
        with self.subTest("positive control: the claim of this root and target reconciles"):
            self.claim_for_this_root(box)
            self.assertEqual(reconcile(box.authority, job, "push-own", read_back, clock=box.clock),
                             {"effect": "push-own", "observed": "completed", "status": CONFIRMED})

    def test_gap_o16_registry_epoch_use_refuses_a_claim_for_another_root_or_target(self):
        """O-16: issue and submit_result use the claim's epoch only for a claim at the registry's root and, when
        the registry is bound to a store, for that store's target. The two checks are exercised apart because
        the store binding compares the root too and would hide a missing root check."""
        for label, name, bound, move_claim in (
                ("unbound registry, claim for another root", "o16-unbound", False, self.claim_for_another_root),
                ("bound registry, claim for another target", "o16-bound", True, self.claim_for_another_target)):
            with self.subTest(label):
                box, job = self.box_and_job(name)
                binding = {"claim_binding": box.store.verify_claim_binding} if bound else {}
                registry = AttemptRegistry(box.directory, **binding)
                identity = registry.issue(job, "push-a")  # positive control: the right claim issues
                epoch = require_held()["epoch"]
                move_claim(box)
                self.assertEqual(require_held()["epoch"], epoch)  # a foreign claim of the SAME epoch
                with self.subTest(label, use="issue"):
                    before = tree_digest(box.directory)
                    with self.assertRaises(FenceError) as caught:
                        registry.issue(job, "push-b")
                    self.assertEqual(caught.exception.category, CLAIM_NOT_BOUND)
                    self.assertEqual(tree_digest(box.directory), before)  # no identity, no counter step
                with self.subTest(label, use="submit_result"):
                    before = (self.authoritative(box), self.registry_path(box, job).read_bytes())
                    result = registry.submit_result(job, identity, {"value": "fixture"}, authority=box.authority,
                                                    clock=box.clock)
                    self.assertEqual(result, {"status": "quarantined", "reason": "claim not held"})
                    self.assertEqual((self.authoritative(box), self.registry_path(box, job).read_bytes()), before)
                with self.subTest(label, use="positive control: the right claim issues and accepts"):
                    self.claim_for_this_root(box)
                    fresh = registry.issue(job, "push-c")
                    self.assertEqual(registry.submit_result(job, fresh, {"value": "fixture"},
                                                            authority=box.authority, clock=box.clock),
                                     {"status": "accepted", "identity": fresh})


if __name__ == "__main__":
    unittest.main()
