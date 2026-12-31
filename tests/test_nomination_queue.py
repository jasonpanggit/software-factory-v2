"""AC-314, AC-316, AC-317: durable queued nominations, the bounded claim-holder wake-up pass and the
resume bypass (plan 08-08). Offline; fakes and fabricated values only.

Phase 8 delivers the nomination contract against fakes. It is NOT a usable production nomination path:
no production admitter exists, the admitter below is a fixture, and a production comment-to-acceptance
mapping is a separate future decision (P8-D1). Every resume line is labelled: contract only (fake
executor); real cmd_publish re-entry not changed (P8-D2). A wake-up is a hint only; how a real deployment
would trigger it, and how GitHub duplicates or loses events, stays UNKNOWN (U-07).
"""

import dataclasses
import inspect
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FABRICATED_SECRET, FIRST_COMMENT, FIXTURE_EPOCH, FIXTURE_TARGET, ROOT,
                                 TARGET_FIXTURE, CheckoutMixin, FakeEffectExecutor, FakePermissionReader,
                                 FakeProvider, FixtureAdmitter, FixtureClock, FixtureLimits, admit_under_lock,
                                 created_event, creation_lock, ensure_claim, finish_job, fixture_allowlist_check,
                                 fixture_nomination, make_store, offline_effect_guard, tree_digest)
from test_nomination_invalidation import Sandbox
import controller_fixtures
from nomination_fixtures import REPOSITORY
import _controller_claim
import _effect_checkpoint
import _nomination_store
from _effect_checkpoint import bind_digest, effect_checkpoint, effect_name
from _effect_fence import AttemptRegistry
from _nomination_authority import CONFIRMED, NominationAuthority
from _nomination_provenance import Nomination
from _nomination_queue import (ACTIVE_JOB, NEW, NO_CLAIM, NO_JOB, PAUSED_JOB, REJECTED, RESUME, PassConfig,
                               PassNomination, _PassToken, receive, wake_up)
from _nomination_store import (ADMITTED, IGNORED_DUPLICATE, INVALID, QUEUED, NominationRefused,
                               NominationStoreError)
from _recovery_gate import RecoveryGate
from _validation_state import new_run, save_run

LABEL = "contract only (fake executor); real cmd_publish re-entry not changed"
CONFIG = PassConfig(FixtureLimits.wake_up_nominations_per_pass, FixtureLimits.wake_up_scan_deadline_seconds,
                    FixtureLimits.long_wait_audit_seconds)
FIRST = "001-add-a-number"


class AdvancingProvider(FakeProvider):
    """A fake provider whose every successful re-fetch advances the fixture clock (the scan deadline)."""

    def __init__(self, clock):
        super().__init__()
        self.clock, self.step = clock, 0

    def get_comment(self, repository_id, comment_id):
        result = super().get_comment(repository_id, comment_id)
        self.clock.advance(self.step)
        return result

    def reset(self):
        self.reads = 0
        self.requested.clear()


class StoreAdmitter:
    """A store-level fixture admitter: the SAME promotion gate the creation path uses, under the real
    creation lock, but no job directory. It binds and publishes the record so the store sees a job.
    `full` stands in for the concurrency check (default: the limit of ADMITTED, non-terminal records)."""

    def __init__(self, owner, full=None):
        self.owner = owner
        self.full = full or (lambda: len(owner.store.active_bound_jobs()) >= owner.store.limits.concurrency)
        self.calls, self.jobs = [], []

    def __call__(self, nomination):
        store = self.owner.store
        self.calls.append(nomination.key)
        with creation_lock(self.owner.lock_path) as handle:
            outcome = store.promote_queued(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                           capacity=self.full)
            if outcome != ADMITTED:
                return outcome
            job_id = f"{len(self.jobs) + 1:03d}-fixture-job"
            store.bind_job(nomination.key, job_id, creation_lock=handle)
            store.mark_published(nomination.key, creation_lock=handle)
        self.jobs.append(job_id)
        return job_id


def wake(owner, admitter, config=CONFIG):
    return wake_up(owner.store, admitter, provider=owner.provider, reader=owner.reader,
                   allowlist_check=fixture_allowlist_check, creation_lock=lambda: creation_lock(owner.lock_path),
                   config=config)


class World:
    """One state root with a store (ceiling 30 so five nominations can queue), provider, reader, the real
    claim and a store-level admitter."""

    def __init__(self, case, name, **overrides):
        self.directory = case.directory / name
        self.directory.mkdir()
        self.clock = FixtureClock()
        self.lock_path = self.directory / ".creation.lock"
        self.jobs = self.directory / "jobs"
        self.provider = AdvancingProvider(self.clock)
        self.reader = FakePermissionReader("write")
        self.overrides = {"tombstone_ceiling": 30, "resume_headroom": 2, **overrides}
        self.restart()
        self.admitter = StoreAdmitter(self, full=lambda: False)  # capacity never limits unless a test says so

    def restart(self):
        """A new store on the same directory (a restart); the claim is taken again."""
        self.store = make_store(self.directory, self.clock, self.lock_path, self.jobs, **self.overrides)
        _nomination_store.configure_gate(self.store)
        ensure_claim(self.directory, self.clock)

    def queue(self, count, *, first_comment=5101, first_issue=401):
        """`count` nominations on distinct issues, each QUEUED (capacity reported full), seeded in the
        shared provider so a later re-fetch finds them."""
        found = []
        for offset in range(count):
            nomination = fixture_nomination(first_comment + offset, issue=first_issue + offset,
                                            created_at=FIXTURE_EPOCH, provider=self.provider)
            self.admit(nomination, full=True)
            found.append(nomination)
        self.provider.reset()
        return found

    def admit(self, nomination, *, full):
        return admit_under_lock(self.store, self.lock_path, nomination, full=full)

    def state(self, nomination):
        return self.store.read_record(nomination.key)


class QueueStoreTests(unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        _nomination_store.clear_pass_nonce()
        _controller_claim.reset_claim()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_nomination_store.clear_pass_nonce)
        self.addCleanup(_controller_claim.reset_claim)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    # ---- AC-314 ---------------------------------------------------------------------

    def test_scenario_wake_up_only_reconciliation(self):
        with self.subTest("a wake-up without the claim changes and reads nothing"):
            world = World(self, "noclaim")
            nominations = world.queue(2)
            _controller_claim.reset_claim()
            before = tree_digest(world.directory)
            records = [world.state(n) for n in nominations]
            with patch.object(world.store, "entries", wraps=world.store.entries) as entries, \
                    patch.object(world.store, "queued", wraps=world.store.queued) as queued:
                result = wake(world, world.admitter)
                self.assertIs(result, NO_CLAIM)
                entries.assert_not_called()
                queued.assert_not_called()
            self.assertEqual((result.ran, result.read, result.admitted), (False, 0, ()))
            self.assertEqual(tree_digest(world.directory), before)
            self.assertEqual([world.state(n) for n in nominations], records)
            # zero dispatch, and no job, pull request, check or merge mutation: the admitter is the only
            # path to a job and it was never called
            self.assertEqual((world.provider.reads, world.reader.reads, world.admitter.calls, world.admitter.jobs,
                              world.jobs.exists()), (0, 0, [], [], False))
            with self.subTest("positive control: the same call with the claim held does run"):
                ensure_claim(world.directory, world.clock)
                ran = wake(world, world.admitter)
                self.assertEqual((ran.ran, ran.read), (True, 2))
        with self.subTest("wake-up takes no argument that confers authority"):
            names = set(inspect.signature(wake_up).parameters)
            self.assertFalse(names & {"claim", "claim_check", "token", "pass_token", "nomination", "authority",
                                      "held", "nonce"})
            with self.assertRaises(TypeError):
                wake_up(world.store, world.admitter, provider=world.provider, reader=world.reader,
                        allowlist_check=fixture_allowlist_check, creation_lock=lambda: None, config=CONFIG,
                        claim_check=lambda: True)
        with self.subTest("a duplicated wake-up admits nothing extra"):
            world = World(self, "duplicate")
            (only,) = world.queue(1)
            first, second = wake(world, world.admitter), wake(world, world.admitter)
            self.assertEqual((first.admitted, first.read), ((only.key,), 1))
            self.assertEqual((second.admitted, second.read, second.reason), ((), 0, None))
            self.assertEqual((world.admitter.calls, len(world.admitter.jobs)), ([only.key], 1))
            self.assertEqual(world.state(only)["disposition"], ADMITTED)
        with self.subTest("a lost wake-up leaves the nominations for a later pass"):
            world = World(self, "lost")
            nominations = world.queue(2)
            before = tree_digest(world.directory)
            self.assertEqual(tree_digest(world.directory), before)  # no wake-up: nothing moves
            self.assertEqual([world.state(n)["disposition"] for n in nominations], [QUEUED, QUEUED])
            later = wake(world, world.admitter)
            self.assertEqual(later.admitted, tuple(n.key for n in nominations))
        with self.subTest("the pass bound: at, beyond and across a restart"):
            world = World(self, "bound-at")
            at = world.queue(3)
            result = wake(world, world.admitter)
            self.assertEqual((result.read, result.admitted, world.store.queued()), (3, tuple(n.key for n in at), []))
            world = World(self, "bound-beyond")
            five = world.queue(5)
            ids = [n.comment_id for n in five]
            keys = [n.key for n in five]
            first = wake(world, world.admitter)
            self.assertEqual((first.read, first.admitted, first.reason), (3, tuple(keys[:3]), None))
            self.assertEqual(world.provider.requested, ids[:3])  # oldest first, and it stopped
            remaining = [world.state(n) for n in five[3:]]
            self.assertEqual([item["disposition"] for item in remaining], [QUEUED, QUEUED])
            world.restart()  # across a restart: the rest is still there
            world.provider.reset()
            self.assertEqual([r["key"] for r in world.store.queued()], keys[3:])
            self.assertEqual([world.state(n) for n in five[3:]], remaining)
            second = wake(world, world.admitter)
            self.assertEqual((second.read, second.admitted), (2, tuple(keys[3:])))
            self.assertEqual(world.provider.requested, ids[3:])
            third = wake(world, world.admitter)
            self.assertEqual((third.read, third.admitted), (0, ()))
            self.assertEqual(world.admitter.calls, keys)  # each admitted exactly once, in order
        with self.subTest("the scan deadline stops a pass early"):
            for step, expected_read, expected_reason in ((10, 3, None), (20, 2, "scan deadline"),
                                                         (29, 2, "scan deadline"), (30, 1, "scan deadline")):
                with self.subTest(step=step):
                    world = World(self, f"deadline-{step}")
                    world.queue(5)
                    world.provider.step = step
                    result = wake(world, world.admitter)
                    self.assertEqual((result.read, result.reason), (expected_read, expected_reason))
                    self.assertEqual(len(world.admitter.calls), expected_read)
        with self.subTest("only the claim-holder pass can promote: a direct or forged call is refused"):
            world = World(self, "forged")
            (target,) = world.queue(1)
            record = world.state(target)
            plain = Nomination(**{f.name: getattr(target, f.name) for f in dataclasses.fields(Nomination)})
            forged = PassNomination(**{f.name: getattr(target, f.name) for f in dataclasses.fields(Nomination)},
                                    pass_token=_PassToken("a" * 32, target.key))

            def promote(nomination):
                with creation_lock(world.lock_path) as handle:
                    return world.store.promote_queued(nomination, creation_lock=handle,
                                                      active_jobs=lambda issue: [], capacity=lambda: False)

            for label, candidate in (("no token", plain), ("forged token outside a pass", forged)):
                with self.subTest(label), self.assertRaises(NominationStoreError):
                    promote(candidate)
            self.assertEqual(world.admit(plain, full=False), IGNORED_DUPLICATE)  # the legacy path cannot promote
            self.assertEqual(world.state(target), record)

            def forging_admitter(nomination):
                wrong = dataclasses.replace(nomination, pass_token=_PassToken("0" * 32, nomination.key))
                with self.assertRaises(NominationStoreError):
                    promote(wrong)
                return QUEUED

            result = wake(world, forging_admitter)
            self.assertEqual((result.reason, world.state(target)), ("capacity", record))
            with self.subTest("no module but the store and the queue touches the pass nonce"):
                holders = sorted(path.name for path in (ROOT / "factory" / "bin").iterdir()
                                 if path.is_file() and "register_pass_nonce" in path.read_text())
                self.assertEqual(holders, ["_nomination_queue.py", "_nomination_store.py"])
                builders = sorted(path.name for path in (ROOT / "factory" / "bin").iterdir()
                                  if path.is_file() and re.search(r"PassNomination|_PassToken", path.read_text()))
                self.assertEqual(builders, ["_nomination_queue.py"])

    # ---- AC-317 (resume bypass) -----------------------------------------------------------

    def test_scenario_resume_nomination_at_the_concurrency_limit(self):
        """contract only (fake executor); real cmd_publish re-entry not changed (P8-D2)."""
        box = Sandbox(self)
        box.reader.role = "write"
        job, first = box.add_job(0)  # the only slot (concurrency 1) is held by this job
        older = fixture_nomination(5201, issue=402, provider=box.provider)
        self.assertEqual(admit_under_lock(box.store, box.lock_path, older, full=True), QUEUED)
        for effect_class in ("launch", "push"):
            name = effect_name(effect_class, bind_digest(effect_class, job["id"], {"label": "a"}))
            box.authority.begin_effect(job, name, revision=box.authority.load(job)["revision"])
            box.authority.confirm_effect(job, name, revision=box.authority.load(job)["revision"])
        box.authority.pause(job, "eligibility lost", revision=box.authority.load(job)["revision"])
        run_path = box.directory / "run.json"
        save_run(run_path, new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}))
        gate = RecoveryGate(box.directory, FIXTURE_TARGET, box.authority, AttemptRegistry(box.directory), box.clock,
                            attempt_limit=FixtureLimits.recovery_attempts_per_job)
        executor, admitted = FakeEffectExecutor(), []

        def resume(paused, event):
            with creation_lock(box.lock_path) as handle:
                return gate.resume(paused, event, run_path, creation_lock=handle, executor=executor)

        def job_state(issue):
            return (PAUSED_JOB, job) if issue == job["issue"] else (NO_JOB, None)

        queued_record, active_before = box.store.read_record(older.key), box.store.active_bound_jobs()
        event = box.fresh(FIRST_COMMENT + 1)
        with patch.object(box.store, "admit", wraps=box.store.admit) as admit, \
                patch.object(box.store, "queued", wraps=box.store.queued) as queued, \
                patch.object(box.store, "promote_queued", wraps=box.store.promote_queued) as promote:
            arrival = receive(event, provider=box.provider, reader=box.reader,
                              allowlist_check=fixture_allowlist_check, target=TARGET_FIXTURE, store=box.store,
                              job_state=job_state, resume=resume, admit=admitted.append)
            with self.subTest(LABEL + ": the arrival is classified RESUME and handled outside the queue"):
                self.assertEqual(arrival.kind, RESUME)
                self.assertTrue(arrival.result.allowed)
                self.assertEqual((arrival.result.blocker, arrival.result.resume_point, executor.calls),
                                 (None, "pr_create", ["pr_create"]))
                self.assertEqual(executor.counts["push"], 0)  # a confirmed push is not run again
                self.assertEqual(box.authority.load(job)["active"]["comment_id"], FIRST_COMMENT + 1)
            with self.subTest(LABEL + ": no slot, no capacity request and no queue access"):
                self.assertEqual(admitted, [])  # the new-work path was never taken
                admit.assert_not_called()  # admit is the only consumer of the capacity callable
                queued.assert_not_called()
                promote.assert_not_called()
                self.assertEqual(box.store.active_bound_jobs(), active_before)  # the paused job keeps ITS slot
                self.assertEqual(len(active_before), 1)
            with self.subTest("the older queued nomination stays queued and unconsumed"):
                self.assertEqual(box.store.read_record(older.key), queued_record)
                self.assertEqual(queued_record["disposition"], QUEUED)
        with self.subTest("while the job holds the slot a pass cannot admit it either"):
            stopped = wake(box, StoreAdmitter(box))
            self.assertEqual((stopped.reason, stopped.admitted), ("capacity", ()))
            self.assertEqual(box.store.read_record(older.key), queued_record)
        with self.subTest("once the job is terminal the next pass admits it"):
            with creation_lock(box.lock_path) as handle:
                box.store.mark_terminal(first.key, creation_lock=handle)
            admitter = StoreAdmitter(box)
            result = wake(box, admitter)
            self.assertEqual((result.admitted, result.reason), ((older.key,), None))
            self.assertEqual(box.store.read_record(older.key)["disposition"], ADMITTED)
        with self.subTest("an arrival on an active job or no job takes the new-work path"):
            for state in (NO_JOB, ACTIVE_JOB):
                arrival = receive(box.fresh(FIRST_COMMENT + 7, issue=401), provider=box.provider, reader=box.reader,
                                  allowlist_check=fixture_allowlist_check, target=TARGET_FIXTURE, store=box.store,
                                  job_state=lambda issue, state=state: (state, None), resume=resume,
                                  admit=admitted.append)
                self.assertEqual(arrival.kind, NEW)
            self.assertEqual(len(admitted), 2)
            rejected = receive(created_event(9999, issue=401), provider=box.provider, reader=box.reader,
                               allowlist_check=fixture_allowlist_check, target=TARGET_FIXTURE, store=box.store,
                               job_state=job_state, resume=resume, admit=admitted.append)
            self.assertEqual((rejected.kind, len(admitted)), (REJECTED, 2))

    # ---- AC-316 (expiry) --------------------------------------------------------------------

    def test_scenario_queued_nomination_expiry(self):
        with self.subTest("the admission window applies at receipt: at its limit and beyond"):
            world = World(self, "window")
            world.clock.advance(FixtureLimits.window_seconds)  # age exactly 900
            edge = fixture_nomination(5301, issue=410, created_at=FIXTURE_EPOCH, provider=world.provider)
            self.assertEqual(world.admit(edge, full=True), QUEUED)
            world.clock.advance(1)  # age 901
            late = fixture_nomination(5302, issue=411, created_at=FIXTURE_EPOCH, provider=world.provider)
            with self.assertRaises(NominationRefused) as refused:
                world.admit(late, full=True)
            self.assertEqual(refused.exception.category, "stale")
            self.assertIsNone(world.state(late))
        with self.subTest("no queue-age cap: a valid nomination waits indefinitely; a long wait is audited once"):
            world = World(self, "wait")
            (waiting,) = world.queue(1, first_comment=5311, first_issue=420)
            held = StoreAdmitter(world, full=lambda: True)
            categories = lambda: [item["category"] for item in world.store.audit_records()]  # noqa: E731
            world.clock.advance(FixtureLimits.long_wait_audit_seconds - 1)
            self.assertEqual((wake(world, held).long_waits, categories()), ((), []))  # 599: nothing yet
            world.clock.advance(1)
            at_limit = wake(world, held)  # 600: written
            self.assertEqual((at_limit.long_waits, at_limit.reason), ((waiting.key,), "capacity"))
            self.assertEqual(categories(), ["long wait"])
            world.clock.advance(100)
            self.assertEqual((wake(world, held).long_waits, categories()), ((), ["long wait"]))  # once
            (entry,) = world.store.audit_records()
            self.assertEqual(set(entry), {"seq", "at", "category", "key"})
            self.assertEqual(entry["key"], waiting.key)
            dumped = json.dumps(world.store.audit_records())
            self.assertNotIn(waiting.body, dumped)
            self.assertNotIn(FABRICATED_SECRET, dumped)
            world.clock.advance(9000 - 700)  # 9000 fixture seconds after it was queued
            self.assertEqual(world.state(waiting)["disposition"], QUEUED)
            admitted = wake(world, world.admitter)
            self.assertEqual((admitted.admitted, admitted.invalid, admitted.long_waits), ((waiting.key,), (), ()))
            self.assertEqual(world.state(waiting)["disposition"], ADMITTED)
        with self.subTest("a nomination that fails re-validation becomes INVALID and stays consumed"):
            world = World(self, "consumed")
            (stale,) = world.queue(1, first_comment=5321, first_issue=430)
            world.provider.edit(stale.comment_id, "/factory run now", FIXTURE_EPOCH + 5)
            result = wake(world, world.admitter)
            self.assertEqual((result.invalid, result.admitted, world.admitter.calls), ((stale.key,), (), []))
            record = world.state(stale)
            self.assertEqual(record["disposition"], INVALID)
            self.assertIsNotNone(record["terminal_at"])
            self.assertEqual(world.admit(stale, full=False), IGNORED_DUPLICATE)  # the same comment id never works
            self.assertEqual(world.admitter.jobs, [])
            fresh = fixture_nomination(5322, issue=430, provider=world.provider)  # a fresh comment does
            self.assertEqual(world.admit(fresh, full=False), ADMITTED)

    # ---- AC-314 (invalid nomination) -----------------------------------------------------------

    def test_scenario_wake_up_for_invalid_nomination(self):
        def edited(world, nomination):
            world.provider.edit(nomination.comment_id, "/factory run now", FIXTURE_EPOCH + 5)

        def deleted(world, nomination):
            world.provider.delete(nomination.comment_id)

        def ineligible(world, nomination):
            world.reader.role = "read"

        for name, change in (("edited", edited), ("deleted", deleted), ("ineligible", ineligible)):
            with self.subTest(name):
                world = World(self, name)
                (nomination,) = world.queue(1)
                change(world, nomination)
                result = wake(world, world.admitter)
                self.assertEqual((result.invalid, result.admitted, result.reason), ((nomination.key,), (), None))
                self.assertEqual(world.state(nomination)["disposition"], INVALID)
                # no job, no effect: the admitter (the only path to either) was never called
                self.assertEqual((world.admitter.calls, world.admitter.jobs, world.jobs.exists(),
                                  (world.directory / "authority").exists()), ([], [], False, False))
        for name, change in (("re-fetch unavailable", lambda w, n: setattr(w.provider, "unavailable", True)),
                             ("permission read fails", lambda w, n: setattr(w.reader, "error", RuntimeError("x"))),
                             ("permission read unknown", lambda w, n: setattr(w.reader, "role", "mystery"))):
            with self.subTest(name + ": undecidable, so it stays queued and the pass stops"):
                world = World(self, name.replace(" ", "-"))
                nominations = world.queue(2)
                change(world, nominations[0])
                record = world.state(nominations[0])
                result = wake(world, world.admitter)
                self.assertEqual((result.reason, result.invalid, result.admitted, result.read),
                                 ("revalidation unavailable", (), (), 1))
                self.assertEqual((world.state(nominations[0]), world.state(nominations[1])["disposition"]),
                                 (record, QUEUED))  # nothing skipped, nothing consumed
                self.assertEqual(world.admitter.calls, [])

    # ---- remediation B, G10 and W-C: a definite answer is needed to promote or to invalidate -------------

    def test_remediation_g10_revalidation_requires_a_definite_issue_result(self):
        def flag(value):
            def change(world, nomination):
                world.provider.comments[nomination.comment_id]["is_pull_request"] = value
            return change

        def missing(world, nomination):
            del world.provider.comments[nomination.comment_id]["is_pull_request"]

        with self.subTest("positive control: a re-fetch that positively says issue is promoted"):
            world = World(self, "g10-issue")
            (nomination,) = world.queue(1)
            flag(False)(world, nomination)
            result = wake(world, world.admitter)
            self.assertEqual((result.admitted, result.invalid, result.reason), ((nomination.key,), (), None))
        with self.subTest("a re-fetch that says pull request is definitively not an issue: INVALID, consumed"):
            world = World(self, "g10-pr")
            (nomination,) = world.queue(1)
            flag(True)(world, nomination)
            result = wake(world, world.admitter)
            self.assertEqual((result.invalid, result.admitted, world.admitter.calls), ((nomination.key,), (), []))
            self.assertEqual(world.state(nomination)["disposition"], INVALID)
        for label, change in (("the issue type is missing", missing), ("the issue type is null", flag(None)),
                              ("the issue type is a string", flag("false")), ("the issue type is zero", flag(0))):
            with self.subTest(label + ": not promoted, stays queued as unavailable, the pass stops"):
                world = World(self, "g10-" + label.replace(" ", "-"))
                nominations = world.queue(2)
                change(world, nominations[0])
                record = world.state(nominations[0])
                result = wake(world, world.admitter)
                self.assertEqual((result.reason, result.admitted, result.invalid, result.read),
                                 ("revalidation unavailable", (), (), 1))
                self.assertEqual((world.state(nominations[0]), world.state(nominations[1])["disposition"]),
                                 (record, QUEUED))
                self.assertEqual((world.admitter.calls, world.admitter.jobs), ([], []))

    def test_remediation_w_c_an_unavailable_allowlist_check_leaves_the_nomination_queued(self):
        def raising(actor_id):
            raise RuntimeError("allowlist source unavailable")

        def run(world, check):
            return wake_up(world.store, world.admitter, provider=world.provider, reader=world.reader,
                           allowlist_check=check, creation_lock=lambda: creation_lock(world.lock_path),
                           config=CONFIG)

        with self.subTest("an allowlist check that raises is uncertain: stays queued, the pass stops"):
            world = World(self, "wc-raises")
            nominations = world.queue(2)
            record = world.state(nominations[0])
            result = run(world, raising)
            self.assertEqual((result.reason, result.invalid, result.admitted, result.read),
                             ("revalidation unavailable", (), (), 1))
            self.assertEqual((world.state(nominations[0]), world.state(nominations[1])["disposition"]),
                             (record, QUEUED))
            self.assertEqual(world.admitter.calls, [])
            with self.subTest("a later pass with a working check still admits the same nomination"):
                later = run(world, fixture_allowlist_check)
                self.assertEqual(later.admitted, tuple(n.key for n in nominations))
        with self.subTest("an allowlist check that answers neither True nor False is uncertain too"):
            world = World(self, "wc-ambiguous")
            (nomination,) = world.queue(1)
            record = world.state(nomination)
            result = run(world, lambda actor_id: None)
            self.assertEqual((result.reason, result.invalid, result.admitted), ("revalidation unavailable", (), ()))
            self.assertEqual(world.state(nomination), record)
        with self.subTest("an allowlist check that answers not listed is definitive: INVALID, consumed"):
            world = World(self, "wc-denied")
            (nomination,) = world.queue(1)
            result = run(world, lambda actor_id: False)
            self.assertEqual((result.invalid, result.admitted, world.admitter.calls), ((nomination.key,), (), []))
            self.assertEqual(world.state(nomination)["disposition"], INVALID)

    # ---- AC-316 (ceiling drain) ---------------------------------------------------------------

    def test_ceiling_full_of_queued_drains_after_terminal(self):
        world = World(self, "ceiling", tombstone_ceiling=FixtureLimits.tombstone_ceiling,
                      resume_headroom=FixtureLimits.resume_headroom)
        allowed = FixtureLimits.tombstone_ceiling - FixtureLimits.resume_headroom
        queued = world.queue(allowed)
        newcomer = fixture_nomination(5900, issue=900, provider=world.provider)
        with self.subTest("QUEUED entries fill the new-work ceiling: new work is refused and audited"):
            with self.assertRaises(NominationRefused) as refused:
                world.admit(newcomer, full=False)
            self.assertEqual(refused.exception.category, "tombstone ceiling")
            self.assertEqual([item["category"] for item in world.store.audit_records()], ["tombstone ceiling"])
            self.assertEqual(len(world.store.entries()), allowed)
        with self.subTest("the queued nominations are admitted by passes of the declared size"):
            never_full = StoreAdmitter(world, full=lambda: False)
            first, second = wake(world, never_full), wake(world, never_full)
            self.assertEqual((first.read, len(first.admitted), second.read, len(second.admitted)),
                             (FixtureLimits.wake_up_nominations_per_pass, 3, 1, 1))
            self.assertEqual(never_full.calls, [n.key for n in queued])
        with self.subTest("admitted but not yet expired: capacity has not returned"):
            with creation_lock(world.lock_path) as handle:
                for nomination in queued:
                    world.store.mark_terminal(nomination.key, creation_lock=handle)
            with self.assertRaises(NominationRefused):
                world.admit(newcomer, full=False)
            world.clock.advance(FixtureLimits.retention_seconds + 1)  # now tombstones, which still count
            with self.assertRaises(NominationRefused):
                world.admit(newcomer, full=False)
        with self.subTest("after the tombstones are pruned a fresh new-work nomination is accepted"):
            world.clock.advance(FixtureLimits.window_seconds + FixtureLimits.skew_margin_seconds)
            fresh = fixture_nomination(5901, issue=901, created_at=world.clock.now, provider=world.provider)
            self.assertEqual(world.admit(fresh, full=False), ADMITTED)
            self.assertEqual(sorted(world.store.entries()), [fresh.key])


class QueueCheckoutTests(CheckoutMixin, unittest.TestCase):
    """The queue pass through the REAL creation gate (cmd_create) in a temporary checkout, with the
    fixture-only admitter. No production admitter exists (P8-D1)."""

    def setUp(self):
        _nomination_store.reset_gate()
        _nomination_store.clear_pass_nonce()
        _effect_checkpoint.reset()
        _controller_claim.reset_claim()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_nomination_store.clear_pass_nonce)
        self.addCleanup(_effect_checkpoint.reset)
        self.addCleanup(_controller_claim.reset_claim)
        self.clock = FixtureClock()
        controller_fixtures.claim_after(self, self, "make_checkout", lambda: self.root, repository=REPOSITORY)

    def environment(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        return SimpleNamespace(store=store, provider=AdvancingProvider(self.clock),
                               reader=FakePermissionReader("write"), lock_path=self.lock_path)

    def job_ids(self):
        return sorted(path.name for path in self.jobs.iterdir() if re.match(r"\d{3}-", path.name))

    # ---- AC-316 -----------------------------------------------------------------------------

    def test_scenario_queued_nomination_end_to_end(self):
        env = self.environment()
        store, provider, reader = env.store, env.provider, env.reader
        first = fixture_nomination(5001, issue=301, provider=provider)
        second = fixture_nomination(5002, issue=302, provider=provider)
        arrivals, admitter = FixtureAdmitter(self, "arrival"), FixtureAdmitter(self)
        self.assertEqual(arrivals(first), FIRST)  # admitted at arrival: it takes the only slot
        self.assertEqual(arrivals(second), QUEUED)  # capacity refusal: queued, not consumed
        queued = store.read_record(second.key)
        self.assertEqual((queued["disposition"], queued["job_id"]), (QUEUED, None))
        provider.reset()
        reader.reads, reader.asked = 0, []
        with self.subTest("at capacity the pass re-validates, asks the admitter and leaves it queued"):
            result = wake(env, admitter)
            self.assertEqual((result.ran, result.reason, result.read, result.admitted), (True, "capacity", 1, ()))
            self.assertEqual(store.read_record(second.key), queued)  # unchanged and unconsumed
            self.assertEqual(self.job_ids(), [FIRST])
            self.assertEqual((provider.requested, reader.asked), ([5002], [7001]))
        finish_job(self.jobs, FIRST)  # the earlier job turns terminal
        provider.reset()
        reader.reads, reader.asked = 0, []
        with self.subTest("the next pass admits it exactly once through the same gate cmd_create uses"):
            with patch.object(store, "promote_queued", wraps=store.promote_queued) as promote, \
                    patch.object(store, "admit", wraps=store.admit) as admit:
                result = wake(env, admitter)
            self.assertEqual((result.admitted, result.read, result.reason), ((second.key,), 1, None))
            promote.assert_called_once()
            self.assertEqual(type(promote.call_args.args[0]).__name__, "PassNomination")
            admit.assert_not_called()
            self.assertEqual((provider.requested, reader.asked), ([5002], [7001]))  # re-fetch, edit check, eligibility
            second_job = "002-add-a-number"
            self.assertEqual(self.job_ids(), [FIRST, second_job])
            job = json.loads((self.jobs / second_job / "job.json").read_text())
            self.assertEqual(job["nomination"], {"key": second.key, "digest": second.digest})
            record = store.read_record(second.key)
            self.assertEqual((record["disposition"], record["job_id"]), (ADMITTED, second_job))
            again = wake(env, admitter)
            self.assertEqual((again.read, again.admitted), (0, ()))
            self.assertEqual(admitter.outcomes, [QUEUED, second_job])  # admitted exactly once
        with self.subTest("processed to its first protected effect: the shared checkpoint applies its checks"):
            _effect_checkpoint.configure(store, provider, reader, fixture_allowlist_check)
            provider.reset()
            reader.reads, reader.asked = 0, []
            digest, launches = bind_digest("launch", job["id"], {"label": "queued"}), []
            effect_checkpoint(job, "launch", digest, "before")
            launches.append("launched")  # the fake launcher runs once
            effect_checkpoint(job, "launch", digest, "after")
            self.assertEqual(launches, ["launched"])
            self.assertIn(5002, provider.requested)  # the edit check
            self.assertIn(7001, reader.asked)  # the permission check
            ledger = NominationAuthority(store, provider, reader, fixture_allowlist_check).load(job)["ledger"]
            self.assertEqual(ledger, {effect_name("launch", digest): CONFIRMED})

    def test_scenario_queue_ordering_and_fairness(self):
        env = self.environment()
        store, provider = env.store, env.provider
        nominations = [fixture_nomination(5001 + n, issue=301 + n, provider=provider) for n in range(3)]
        first, second, third = nominations
        arrivals, admitter = FixtureAdmitter(self, "arrival"), FixtureAdmitter(self)
        self.assertEqual([arrivals(n) for n in nominations], [FIRST, QUEUED, QUEUED])
        before = [store.read_record(n.key) for n in (second, third)]
        self.assertLess(before[0]["seq"], before[1]["seq"])  # oldest first by durable sequence
        provider.reset()
        with self.subTest("the pass stops at the first capacity refusal; a newer one never jumps the queue"):
            result = wake(env, admitter)
            self.assertEqual((result.reason, result.read, result.admitted), ("capacity", 1, ()))
            self.assertEqual(provider.requested, [second.comment_id])  # the newer one was not even read
            self.assertEqual(admitter.calls, [second.key])
            self.assertEqual([store.read_record(n.key) for n in (second, third)], before)  # records unchanged
            self.assertEqual(self.job_ids(), [FIRST])
        finish_job(self.jobs, FIRST)
        provider.reset()
        with self.subTest("the older is admitted first; the newer stays queued until its job is terminal"):
            result = wake(env, admitter)
            self.assertEqual((result.admitted, result.reason), ((second.key,), "capacity"))
            self.assertEqual(admitter.calls, [second.key, second.key, third.key])
            self.assertEqual(self.job_ids(), [FIRST, "002-add-a-number"])
            self.assertEqual(store.read_record(second.key)["job_id"], "002-add-a-number")
            self.assertEqual(store.read_record(third.key), before[1])  # unchanged and unconsumed
            finish_job(self.jobs, "002-add-a-number")
            result = wake(env, admitter)
            self.assertEqual(result.admitted, (third.key,))
            self.assertEqual(store.read_record(third.key)["job_id"], "003-add-a-number")
        with self.subTest("equal sequences order by comment id"):
            records = {n.key: {**store.read_record(n.key), "seq": 1, "disposition": QUEUED, "job_id": None,
                               "terminal_at": None} for n in (third, second)}  # deliberately reversed
            with patch.object(store, "entries", return_value=records):
                self.assertEqual([r["comment_id"] for r in store.queued()], [5002, 5003])
