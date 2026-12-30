"""Plan 10-02: the open safety defects of the unconnected Phase 8 modules (O-04, O-05, O-06, O-19, O-24).

Offline; fakes and fabricated values only. No production code builds these modules, so every result here is
shown against fakes. A lost record or a failure that cannot be recorded must stop, never look like a clean start.
"""

import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIRST_COMMENT, FIXTURE_TARGET, FakeEffectExecutor, FixtureLimits, creation_lock,
                                 crash_after_writes, Crash, fixture_allowlist_check, genesis_id_of, make_store,
                                 offline_effect_guard, tree_digest)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _effect_checkpoint
import _nomination_authority
import _nomination_store
from _effect_checkpoint import bind_digest, effect_name
from _effect_fence import AttemptRegistry, FenceError
from _nomination_authority import AuthorityError, NominationAuthority
from _nomination_store import HEADER_NAME
from _recovery_gate import GateError, RecoveryGate
from _retry_budget import RetryBudget, RetryError
from _validation_state import PreDispatchRefused, new_run, save_run

OTHER_GENESIS = "0" * 32
REFUSED_BEFORE_DISPATCH = PreDispatchRefused("a read-only guard stopped the action")


class HeaderlessSandbox(Sandbox):
    """The legacy shape: a store with no genesis check and no header."""

    def restart(self):
        self.store = make_store(self.directory, self.clock, self.lock_path, self.jobs, genesis=False,
                                tombstone_ceiling=30, resume_headroom=2)
        _nomination_store.configure_gate(self.store)
        self.authority = NominationAuthority(self.store, self.provider, self.reader, fixture_allowlist_check)
        return self.authority


class SafetyTestCase(unittest.TestCase):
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

    def box_and_job(self, name="box", *, sandbox=Sandbox, load=True):
        box = sandbox(self, name)
        job, _ = box.add_job(0)
        if load:
            box.authority.load(job)
        return box, job

    def refused(self, category, call, *args, **kwargs):
        with self.assertRaises((AuthorityError, FenceError, GateError, RetryError)) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.category, category)

    @staticmethod
    def witness(box, name):
        return box.directory / "witness" / name

    @staticmethod
    def revision(box, job):
        return box.authority.load(job)["revision"]

    def pause(self, box, job):
        return box.authority.pause(job, "eligibility lost", revision=self.revision(box, job))

    def started(self, box, job, effect):
        box.authority.begin_effect(job, effect, revision=self.revision(box, job))
        return effect

    @staticmethod
    def run_path(box, name="run.json"):
        path = box.directory / name
        save_run(path, new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}))
        return path

    @staticmethod
    def gate(box, registry=None):
        return RecoveryGate(box.directory, FIXTURE_TARGET, box.authority, registry or AttemptRegistry(box.directory),
                            box.clock, attempt_limit=FixtureLimits.recovery_attempts_per_job)

    @staticmethod
    def budget(box):
        return RetryBudget(box.directory, box.authority, AttemptRegistry(box.directory),
                           retry_limit=FixtureLimits.retry_limit)

    @staticmethod
    def rewrite(path, **changes):
        data = json.loads(path.read_text())
        for key, value in changes.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        path.write_text(json.dumps(data))


# ---- O-04: a lost authority record is a refusal ------------------------------------------


class AuthorityLossTests(SafetyTestCase):
    def test_a_deleted_record_and_marker_are_refused_and_not_recreated(self):
        box, job = self.box_and_job()
        path = box.authority_path(job)
        marker = path.parent / f"m-{job['id']}.json"
        path.unlink()
        marker.unlink()
        for label, call in (("load", lambda: box.authority.load(job)),
                            ("a restarted authority", lambda: box.restart().load(job)),
                            ("begin_effect", lambda: box.authority.begin_effect(job, "launch", revision=1)),
                            ("pause", lambda: box.authority.pause(job, "eligibility lost", revision=1))):
            with self.subTest(label):
                self.refused("authority unreadable", call)
                self.assertFalse(path.exists())
                self.assertFalse(marker.exists())
        self.assertTrue(self.witness(box, f"a-{job['id']}").exists())  # the record of the loss stays

    def test_a_deleted_authority_directory_is_refused_and_not_recreated(self):
        box, job = self.box_and_job()
        directory = box.authority_path(job).parent
        shutil.rmtree(directory)

        def recover():
            with creation_lock(box.lock_path) as handle:
                box.authority.recover(job, creation_lock=handle)

        for label, call in (("load", lambda: box.authority.load(job)), ("recover", recover),
                            ("pause", lambda: box.authority.pause(job, "eligibility lost", revision=1))):
            with self.subTest(label):
                self.refused("authority unreadable", call)
                self.assertFalse(directory.exists())

    def test_a_legacy_authority_gets_a_witness_on_its_next_load(self):
        box, job = self.box_and_job()
        witness = self.witness(box, f"a-{job['id']}")
        shutil.rmtree(witness.parent)
        box.authority.load(job)
        metadata = os.lstat(witness)
        self.assertEqual((stat.S_IMODE(metadata.st_mode), metadata.st_size), (0o600, 0))
        self.assertEqual(stat.S_IMODE(os.lstat(witness.parent).st_mode), 0o700)

    def test_every_load_syncs_the_witness_directory_and_the_state_root_and_a_failed_sync_is_retried(self):
        box, job = self.box_and_job(load=False)
        targets = {"witness": box.directory / "witness", "state root": box.directory}
        real = os.fsync

        def watch(failing, seen):
            def fsync(fd):
                found = os.fstat(fd)
                for label, path in targets.items():
                    if path.exists() and os.path.samestat(found, os.stat(path)):
                        seen.append(label)
                        if label == failing:
                            raise OSError("injected sync failure")
                return real(fd)
            return patch.object(os, "fsync", side_effect=fsync)

        for failing in ("witness", "state root"):
            with self.subTest(failing=failing):
                for attempt in (1, 2):  # the second load finds the witness and must sync again
                    seen = []
                    with watch(failing, seen):
                        self.refused("authority unreadable", box.authority.load, job)
                    self.assertIn(failing, seen, attempt)
        with self.subTest("record_witness raises on each sync"):
            for failing in ("witness", "state root"):
                with watch(failing, []):
                    with self.assertRaises(OSError):
                        _nomination_authority.record_witness(box.directory, "a-" + job["id"])
        with self.subTest("every successful load syncs both, also when the witness is there"):
            for _ in range(2):
                seen = []
                with watch(None, seen):
                    self.assertEqual(box.authority.load(job)["revision"], 1)
                self.assertEqual(seen[-2:], ["witness", "state root"])

    def test_witness_presence_treats_only_a_missing_entry_as_absent(self):
        present, record = _nomination_authority.witness_present, _nomination_authority.record_witness
        root = self.directory / "root"
        root.mkdir()
        self.assertFalse(present(root, "a-001-x"))
        record(root, "a-001-x")
        record(root, "a-001-x")  # an existing witness is fine
        self.assertTrue(present(root, "a-001-x"))
        (root / "witness" / "a-002-x").symlink_to(root / "nowhere")
        self.assertTrue(present(root, "a-002-x"))  # any entry at the name counts
        shutil.rmtree(root / "witness")
        (root / "witness").write_text("not a directory")
        with self.assertRaises(OSError):
            present(root, "a-001-x")


# ---- O-04 for the attempt registry ----------------------------------------------------


class RegistryLossTests(SafetyTestCase):
    def issued(self, name):
        box, job = self.box_and_job(name)
        registry = AttemptRegistry(box.directory, genesis_id=genesis_id_of(box.directory))
        identity = registry.issue(job, "push-a")
        self.assertTrue(self.witness(box, f"i-{job['id']}").exists())
        return box, job, registry, identity

    def test_a_lost_stamped_registry_is_refused_and_not_recreated(self):
        for label, damage in (("the file deleted", lambda box, job: (box.directory / "fence"
                                                                     / f"i-{job['id']}.json").unlink()),
                              ("the fence directory deleted", lambda box, job: shutil.rmtree(box.directory / "fence"))):
            with self.subTest(label):
                box, job, registry, identity = self.issued(f"registry-{len(label)}")
                self.pause(box, job)
                gate, run_path = self.gate(box, registry), self.run_path(box)
                self.assertEqual(gate.evaluate(job, run_path).blocker, "no fresh nomination")  # positive control
                damage(box, job)
                fence = box.directory / "fence"
                existed = fence.exists()
                for use, call in (("status", lambda: registry.status(job, identity)),
                                  ("attempt_counter", lambda: registry.attempt_counter(job)),
                                  ("issue", lambda: registry.issue(job, "push-b")),
                                  ("spend_epoch", lambda: registry.spend_epoch(job, 1))):
                    with self.subTest(use):
                        self.refused("registry unreadable", call)
                        self.assertFalse((fence / f"i-{job['id']}.json").exists())
                        self.assertEqual(fence.exists(), existed)
                self.assertEqual(gate.evaluate(job, run_path).blocker, "exclusion not established")

    def test_a_headerless_registry_may_still_start_afresh(self):
        box, job = self.box_and_job()
        registry = AttemptRegistry(box.directory)
        registry.issue(job, "push-a")
        shutil.rmtree(box.directory / "fence")
        self.assertEqual(registry.attempt_counter(job), 0)
        self.assertEqual(registry.status(job, registry.issue(job, "push-a")), "issued")
        self.assertFalse(self.witness(box, f"i-{job['id']}").exists())


# ---- O-06: no authority effect is written after genesis loss ---------------------------------


class GenesisLossTests(SafetyTestCase):
    def lose_genesis(self, box):
        (box.directory / "genesis" / "genesis.json").unlink()

    def unchanged(self, box, call):
        before = tree_digest(box.directory)
        self.refused("authority unreadable", call)
        self.assertEqual(tree_digest(box.directory), before)

    def test_no_effect_is_written_after_genesis_loss_and_the_job_can_still_be_paused(self):
        box, job = self.box_and_job()
        auth = box.authority
        self.started(box, job, "launch")
        revision = self.revision(box, job)
        self.lose_genesis(box)
        for label, call in (
                ("begin_effect", lambda: auth.begin_effect(job, "push", revision=revision)),
                ("confirm_effect", lambda: auth.confirm_effect(job, "launch", revision=revision)),
                ("mark_unknown", lambda: auth.mark_unknown(job, "launch", revision=revision)),
                ("refuse_effect", lambda: auth.refuse_effect(job, "push", revision=revision)),
                ("reconcile_effect", lambda: auth.reconcile_effect(job, "launch", "confirmed", revision=revision))):
            with self.subTest(label):
                self.unchanged(box, call)
        paused = auth.pause(job, "eligibility lost", revision=revision)
        self.assertEqual((paused["paused"], paused["ledger"]), (True, {"launch": "started"}))

    def test_no_authority_is_initialized_after_genesis_loss(self):
        box, job = self.box_and_job(load=False)
        self.lose_genesis(box)
        self.refused("authority unreadable", box.authority.load, job)
        self.assertFalse(box.authority_path(job).exists())
        self.assertFalse(self.witness(box, f"a-{job['id']}").exists())

    def transition(self, box, job, event, revision):
        with creation_lock(box.lock_path) as handle:
            return box.authority.supersede_and_install(job, event, revision=revision, creation_lock=handle,
                                                       in_flight_confirmed=lambda: True)

    def test_no_authority_is_superseded_after_genesis_loss(self):
        box, job = self.box_and_job()
        revision = self.pause(box, job)["revision"]
        event = box.fresh(FIRST_COMMENT + 1)
        self.lose_genesis(box)
        self.unchanged(box, lambda: self.transition(box, job, event, revision))
        self.assertEqual(box.intents(), [])

    def test_a_recorded_transition_is_not_applied_after_genesis_loss(self):
        box, job = self.box_and_job()
        revision = self.pause(box, job)["revision"]
        event = box.fresh(FIRST_COMMENT + 1)
        with crash_after_writes(1):  # the intent is written, nothing is applied
            with self.assertRaises(Crash):
                self.transition(box, job, event, revision)
        self.assertEqual(len(box.intents()), 1)
        self.lose_genesis(box)

        def recover():
            with creation_lock(box.lock_path) as handle:
                box.authority.recover(job, creation_lock=handle)

        self.unchanged(box, recover)


# ---- O-19: a lost counter is never read as zero ---------------------------------------------


class CounterLossTests(SafetyTestCase):
    def polled(self, name, sandbox=Sandbox):
        """A paused job with one counted blocked poll and no other recovery history."""
        box, job = self.box_and_job(name, sandbox=sandbox)
        self.pause(box, job)
        gate = self.gate(box)
        decision = gate.evaluate(job, self.run_path(box))
        self.assertEqual((decision.blocker, decision.counted), ("no fresh nomination", True))
        return box, job, gate, box.directory / "recovery" / f"c-{job['id']}.json"

    def test_a_deleted_recovery_directory_is_refused_not_read_as_zero(self):
        box, job, gate, path = self.polled("poll")
        self.assertTrue(self.witness(box, f"c-{job['id']}").exists())
        shutil.rmtree(path.parent)
        self.refused("state unreadable", gate.attempts, job)
        self.refused("state unreadable", gate.evaluate, job, self.run_path(box))
        self.assertFalse(path.parent.exists())

    def test_a_witnessed_counter_without_its_history_marker_is_refused(self):
        box, job, gate, path = self.polled("marker")
        path.unlink()
        (path.parent / f"c-{job['id']}.started").unlink()
        self.refused("state unreadable", gate.attempts, job)
        self.assertFalse(path.exists())

    def test_a_deleted_retry_count_is_refused_not_read_as_zero(self):
        for label, damage in (("the count file deleted", lambda path: path.unlink()),
                              ("the retry directory deleted", lambda path: shutil.rmtree(path.parent))):
            with self.subTest(label):
                box, job = self.box_and_job(f"retry-{len(label)}")
                budget = self.budget(box)
                effect = effect_name("push", bind_digest("push", job["id"], {"label": "a"}))
                self.assertEqual(budget.used(job, effect), 0)
                budget.take(job, effect, REFUSED_BEFORE_DISPATCH)
                path = box.directory / "retry" / f"b-{job['id']}.json"
                self.assertTrue(self.witness(box, f"b-{job['id']}").exists())
                damage(path)
                self.refused("state unreadable", budget.used, job, effect)
                self.refused("state unreadable", budget.take, job, effect, REFUSED_BEFORE_DISPATCH)
                self.assertFalse(path.exists())

    def counters(self, name, sandbox):
        box, job, gate, recovery = self.polled(name, sandbox)
        budget = self.budget(box)
        effect = effect_name("push", bind_digest("push", job["id"], {"label": "a"}))
        budget.take(job, effect, REFUSED_BEFORE_DISPATCH)
        readers = ((recovery, lambda: gate.attempts(job)["attempts"]),
                   (box.directory / "retry" / f"b-{job['id']}.json", lambda: budget.used(job, effect)))
        return box, job, readers

    def test_a_counter_header_must_equal_the_store_header(self):
        box, job, readers = self.counters("stamped", Sandbox)
        header = box.store.genesis_id()
        for path, read in readers:
            good = path.read_bytes()
            self.assertEqual((json.loads(good)["genesis_id"], read()), (header, 1))
            for label, value in (("another genesis", OTHER_GENESIS), ("no header", None)):
                with self.subTest(path.name, counter=label):
                    self.rewrite(path, genesis_id=value)
                    self.refused("state unreadable", read)
                    path.write_bytes(good)
        with self.subTest("an unreadable store header"):
            (box.store.directory / HEADER_NAME).write_text("{not json")
            for path, read in readers:
                self.refused("state unreadable", read)

    def test_a_headerless_counter_beside_a_headerless_store_is_accepted(self):
        box, job, readers = self.counters("legacy", HeaderlessSandbox)
        self.assertIsNone(box.store.genesis_id())
        for path, read in readers:
            with self.subTest(path.name):
                self.assertNotIn("genesis_id", json.loads(path.read_text()))
                self.assertEqual(read(), 1)
                self.rewrite(path, genesis_id=OTHER_GENESIS)
                self.refused("state unreadable", read)


if __name__ == "__main__":
    unittest.main()
