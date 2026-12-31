"""AC-302 and AC-304: the durable record, replay protection and audit contract.

Offline; fakes and fabricated values only. Every test injects a temporary
directory and the fixture clock; nothing reads the wall clock, the network or the
real factory tree. Limits come from the declared fixture table
(tests/nomination_fixtures.py FixtureLimits), never from a production default.
"""

import dataclasses
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FABRICATED_SECRET, FIXTURE_EPOCH, REPOSITORY_ID, ROOT, CheckoutMixin,
                                 FakePermissionReader, FakeProvider, FixtureClock, admit_under_lock, created_event,
                                 creation_lock, fill_store, fixture_allowlist_check, fixture_nomination, make_store,
                                 offline_effect_guard, tree_digest)
import controller_fixtures
from nomination_fixtures import REPOSITORY
import _intake_admission
import _nomination_store
from _intake_admission import STAGE_PREFIX
from _nomination_provenance import Nomination, Rejected, validate_event
from _nomination_queue import PassNomination, _PassToken
from _nomination_store import (ADMITTED, ADMITTED_UNPUBLISHED, AUDIT_CATEGORIES, CLOSED_UNPUBLISHED, IGNORED_DUPLICATE,
                               QUEUED, RESUME, TEMPORARY_PREFIX, TERMINAL_STAGES, TOMBSTONE_KEYS, NominationRefused,
                               NominationStoreError)
from _validation_state import ValidationError

TARGET = "001-add-a-number"


class StoreTestCase(CheckoutMixin, unittest.TestCase):
    def setUp(self):
        self.clock = FixtureClock()
        _nomination_store.reset_gate()
        self.addCleanup(_nomination_store.reset_gate)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.lock_path = self.directory / ".creation.lock"
        self.jobs = self.directory / "jobs"
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        self.store = self.reopen()
        controller_fixtures.claim_after(self, self, "make_checkout", lambda: self.root, repository=REPOSITORY)

    # ---- helpers ------------------------------------------------------------

    def reopen(self, **overrides):
        """A new store instance on the same directory: a restart."""
        return make_store(self.directory, self.clock, self.lock_path, self.jobs, **overrides)

    def locked(self, store, method, *args, **kwargs):
        with creation_lock(self.lock_path) as handle:
            return getattr(store, method)(*args, creation_lock=handle, **kwargs)

    def admit(self, store, nomination, **kwargs):
        return admit_under_lock(store, self.lock_path, nomination, **kwargs)

    def publish(self, store, nomination, job_id=TARGET, *, terminal=False):
        self.assertEqual(self.admit(store, nomination), ADMITTED)
        self.locked(store, "bind_job", nomination.key, job_id)
        self.locked(store, "mark_published", nomination.key)
        if terminal:
            self.locked(store, "mark_terminal", nomination.key)

    def record_files(self, store=None):
        return sorted(name for name in os.listdir((store or self.store).directory) if name.startswith("n-"))

    def temporary_files(self, store=None):
        return sorted(name for name in os.listdir((store or self.store).directory)
                      if name.startswith(TEMPORARY_PREFIX))

    def audit_categories(self, store=None):
        return [record["category"] for record in (store or self.store).audit_records()]

    def refused(self, store, nomination, method="admit", **kwargs):
        with creation_lock(self.lock_path) as handle:
            with self.assertRaises(NominationRefused) as caught:
                if method == "admit":
                    store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                capacity=lambda: kwargs.get("full", False))
                else:
                    store.admit_resume(nomination, creation_lock=handle)
        return caught.exception.category

    def now_nomination(self, comment_id, issue, *, offset=0):
        return fixture_nomination(comment_id, issue=issue, created_at=self.clock.now + offset)

    # ---- AC-302 scenarios ---------------------------------------------------

    def test_scenario_redelivery_after_retention(self):
        nomination = fixture_nomination()
        self.publish(self.store, nomination, terminal=True)
        self.clock.advance(300)  # exactly retention: kept as a full record
        self.locked(self.store, "maintain")
        self.assertFalse(self.store.read_record(nomination.key)["tombstone"])
        self.clock.advance(100)  # 400 seconds after the terminal disposition
        self.locked(self.store, "maintain")
        record = self.store.read_record(nomination.key)
        self.assertTrue(record["tombstone"])
        self.assertEqual(set(record), TOMBSTONE_KEYS)
        self.assertEqual((record["repository_id"], record["issue"], record["comment_id"], record["created_at"],
                          record["disposition"]), (REPOSITORY_ID, 301, 5001, FIXTURE_EPOCH, ADMITTED))
        raw = (self.store.directory / self.record_files()[0]).read_text()
        self.assertNotIn("/factory run", raw)
        self.assertNotIn("body", raw)
        self.assertEqual(self.admit(self.store, nomination), IGNORED_DUPLICATE)
        self.assertEqual(len(self.store.entries()), 1)
        self.assertFalse(self.jobs.exists())

    def test_scenario_stale_delivery_outside_the_admission_window(self):
        old = fixture_nomination(5001, issue=301, created_at=FIXTURE_EPOCH - 901)
        edge = fixture_nomination(5002, issue=302, created_at=FIXTURE_EPOCH - 900)
        self.assertEqual(self.refused(self.store, old), "stale")
        self.assertEqual(self.store.entries(), {})
        self.assertEqual(self.record_files(), [])
        missing = SimpleNamespace(created_at=None, key="9001:303:5003", issue=303, comment_id=5003)
        self.assertEqual(self.refused(self.store, missing), "stale")
        self.assertEqual(self.store.entries(), {})
        self.assertEqual(self.admit(self.store, edge), ADMITTED)  # exactly 900 is accepted
        self.assertEqual(self.audit_categories(), ["stale", "stale"])

    def test_scenario_tombstone_ceiling(self):
        fill_store(self.store, self.lock_path, 4)
        newcomer = self.now_nomination(5200, 500)
        self.assertEqual(self.refused(self.store, newcomer), "tombstone ceiling")
        self.assertEqual(len(self.store.entries()), 4)  # nothing pruned, nothing partially written
        self.assertEqual((len(self.record_files()), self.temporary_files()), (4, []))
        self.assertEqual(self.audit_categories(), ["tombstone ceiling"])
        for number, expected_count in ((0, 5), (1, 6)):  # RESUME is accepted at 4 and at 5 entries
            resume = self.now_nomination(5300 + number, 600 + number)
            self.assertEqual(self.locked(self.store, "admit_resume", resume), RESUME)
            self.assertEqual(len(self.store.entries()), expected_count)
        self.assertEqual(self.refused(self.store, self.now_nomination(5302, 602), "resume"), "tombstone ceiling")
        self.assertEqual(len(self.store.entries()), 6)

    def test_scenario_ignored_duplicate_consumed(self):
        first, second = fixture_nomination(5001), fixture_nomination(5002)
        self.publish(self.store, first)
        self.assertEqual(self.admit(self.store, second, active=[TARGET]), IGNORED_DUPLICATE)
        ignored = self.store.read_record(second.key)
        self.assertEqual((ignored["disposition"], ignored["terminal_at"]), (IGNORED_DUPLICATE, FIXTURE_EPOCH))
        self.locked(self.store, "mark_terminal", first.key)  # the job completes
        self.clock.advance(301)  # both records expire into tombstones
        self.locked(self.store, "maintain")
        self.assertTrue(all(record["tombstone"] for record in self.store.entries().values()))
        self.assertEqual(self.admit(self.store, second), IGNORED_DUPLICATE)  # consumed: cannot start a run
        self.assertFalse(self.jobs.exists())
        self.assertEqual(self.admit(self.store, self.now_nomination(5003, 301, offset=-301)), ADMITTED)

    def test_scenario_concurrent_admission_at_the_last_tombstone_slot(self):
        fill_store(self.store, self.lock_path, 3)  # one new-work slot left (ceiling 6, headroom 2)
        children = []
        for number in range(2):
            nomination = self.now_nomination(5400 + number, 700 + number)
            pid = os.fork()
            if pid == 0:
                code = 99
                try:
                    with creation_lock(self.lock_path) as handle:
                        try:
                            self.store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                             capacity=lambda: False)
                            code = 10
                        except NominationRefused:
                            code = 13
                finally:
                    os._exit(code)
            children.append(pid)
        codes = sorted(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) for pid in children)
        self.assertEqual(codes, [10, 13])
        self.assertEqual(len(self.store.entries()), 4)  # every record on disk loads: nothing partial
        self.assertEqual(self.temporary_files(), [])
        self.assertEqual(self.audit_categories(), ["tombstone ceiling"])

    def test_scenario_crash_at_the_ceiling(self):
        fill_store(self.store, self.lock_path, 3)
        nomination = self.now_nomination(5500, 800)
        with creation_lock(self.lock_path) as handle:
            with patch("os.replace", side_effect=OSError("simulated failure after the temporary write")):
                with self.assertRaises(OSError):
                    self.store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                     capacity=lambda: False)
        fresh = self.reopen()
        self.assertEqual((len(fresh.entries()), fresh.read_record(nomination.key)), (3, None))
        pid = os.fork()  # a forked child exits abruptly in the middle of the atomic replace
        if pid == 0:
            code = 99
            try:
                os.replace = lambda *args, **kwargs: os._exit(3)
                with creation_lock(self.lock_path) as handle:
                    self.store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                     capacity=lambda: False)
            finally:
                os._exit(code)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 3)
        self.assertEqual(len(self.temporary_files()), 1)  # the orphan the crash left behind
        fresh = self.reopen()
        self.assertEqual((len(fresh.entries()), fresh.read_record(nomination.key)), (3, None))  # recounted
        self.assertEqual(self.admit(fresh, nomination), ADMITTED)  # the last slot is still usable
        self.assertEqual(len(fresh.entries()), 4)
        self.locked(fresh, "reconcile")
        self.assertEqual(self.temporary_files(), [])  # reconcile removes the orphan

    def test_scenario_unauthorized_flood(self):
        provider = FakeProvider()
        target = {"repository_id": REPOSITORY_ID}
        variants = (("hello " + FABRICATED_SECRET, 7001, "write"), ("/factory run", 7003, "write"),
                    ("/factory run", 7001, "read"), ("/factory run", 7001, None))
        for number in range(50):
            comment_id = 6000 + number
            body, actor, role = variants[number % len(variants)]
            provider.seed(comment_id, issue=301 + number, author=actor, body=body)
            with self.assertRaises(Rejected) as caught:
                validate_event(created_event(comment_id, issue=301 + number, actor=actor), provider,
                               FakePermissionReader(role), fixture_allowlist_check, target)
            self.store.audit(caught.exception.category)
        self.assertEqual(self.store.entries(), {})  # no tombstone capacity consumed
        self.assertEqual(self.record_files(), [])
        records = self.store.audit_records()
        self.assertEqual(len(records), 8)
        self.assertEqual({record["category"] for record in records} - set(AUDIT_CATEGORIES), set())
        self.assertEqual([record["seq"] for record in records], list(range(43, 51)))
        self.assertEqual(provider.posts, [])  # no issue comment is posted
        self.assertNotIn(FABRICATED_SECRET, (self.store.directory / "audit.json").read_text())

    def test_scenario_tombstone_pruning(self):
        nomination = fixture_nomination()
        self.publish(self.store, nomination, terminal=True)
        self.clock.now = FIXTURE_EPOCH + 960  # age 960 = window 900 + margin 60: kept
        self.locked(self.store, "maintain")
        self.assertTrue(self.store.read_record(nomination.key)["tombstone"])
        restarted = self.reopen()
        self.assertEqual(list(restarted.entries()), [nomination.key])  # kept across a restart
        self.clock.now = FIXTURE_EPOCH + 961  # beyond: pruned, measured from the comment creation time
        self.locked(restarted, "maintain")
        self.assertEqual(restarted.entries(), {})
        self.assertEqual(self.reopen().entries(), {})  # still pruned across another restart
        self.assertEqual(self.refused(self.reopen(), nomination), "stale")  # that old: the window rejects it
        self.assertEqual(self.record_files(), [])

    def test_scenario_staged_but_unpublished_window(self):
        self.make_checkout()
        store = self.configure_gate(self.clock)
        state, target, provider, _ = self.configure_nominated_admission()
        nomination = fixture_nomination()
        real_write_private = _intake_admission.write_private

        def fail_before_intent(directory, name, content, **options):
            if name.startswith(".intake-intent-"):
                raise OSError("simulated interruption before intent")
            return real_write_private(directory, name, content, **options)

        with patch("_intake_admission.write_private", side_effect=fail_before_intent):
            with self.assertRaises(ValidationError):
                self.run_nominated_create(state, provider, nomination, [])
        record = store.read_record(nomination.key)
        self.assertEqual((record["disposition"], record["job_id"]), (ADMITTED_UNPUBLISHED, target))
        self.assertFalse((self.jobs / target).exists())
        self.assertEqual(self.admit(store, nomination), IGNORED_DUPLICATE)  # a redelivery changes nothing
        self.assertEqual(self.admit(store, nomination, active=[]), IGNORED_DUPLICATE)
        other = self.now_nomination(5002, 301)
        self.assertEqual(self.admit(store, other), IGNORED_DUPLICATE)  # a distinct comment: no second job
        self.assertFalse((self.jobs / target).exists())
        # A staged folder is not a hold: the legacy listing never counts it.
        (self.jobs / (STAGE_PREFIX + "unpublished")).mkdir(parents=True, exist_ok=True)
        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))
        try:
            self.assertEqual(namespace["all_jobs"](), [])
        finally:
            namespace["close_intake_locks"]()
        # Reconcile on open (under the creation lock) consumes the record and never creates a job.
        self.locked(store, "reconcile")
        record = store.read_record(nomination.key)
        self.assertEqual(record["disposition"], CLOSED_UNPUBLISHED)
        self.assertIsNotNone(record["terminal_at"])
        self.assertFalse((self.jobs / target).exists())
        self.assertEqual(self.admit(store, nomination), IGNORED_DUPLICATE)  # consumed: a fresh comment is needed
        self.assertEqual(self.admit(store, self.now_nomination(5003, 301)), ADMITTED)
        # A record whose job directory exists with a matching marker becomes published instead.
        published = self.now_nomination(5004, 302)
        self.assertEqual(self.admit(store, published), ADMITTED)
        self.locked(store, "bind_job", published.key, "002-other")
        (self.jobs / "002-other").mkdir()
        (self.jobs / "002-other" / "job.json").write_text(json.dumps(
            {"id": "002-other", "nomination": {"key": published.key, "digest": published.digest}}))
        self.locked(store, "reconcile")
        self.assertEqual(store.read_record(published.key)["disposition"], ADMITTED)

    def test_remediation_w_b_job_marker_reads_are_no_follow_regular_and_bounded(self):
        marker = lambda nomination, job_id: {"id": job_id, "nomination": {"key": nomination.key,
                                                                         "digest": nomination.digest}}

        def real(root, nomination, job_id):
            (root / "jobs" / job_id).mkdir(parents=True)
            (root / "jobs" / job_id / "job.json").write_text(json.dumps(marker(nomination, job_id)))

        def symlinked_directory(root, nomination, job_id):
            elsewhere = root / "elsewhere" / job_id
            elsewhere.mkdir(parents=True)
            (elsewhere / "job.json").write_text(json.dumps(marker(nomination, job_id)))
            (root / "jobs").mkdir()
            (root / "jobs" / job_id).symlink_to(elsewhere, target_is_directory=True)

        def symlinked_file(root, nomination, job_id):
            outside = root / "outside.json"
            outside.write_text(json.dumps(marker(nomination, job_id)))
            (root / "jobs" / job_id).mkdir(parents=True)
            (root / "jobs" / job_id / "job.json").symlink_to(outside)

        def oversized(root, nomination, job_id):
            (root / "jobs" / job_id).mkdir(parents=True)
            (root / "jobs" / job_id / "job.json").write_text(
                json.dumps({**marker(nomination, job_id), "padding": "x" * (2 * 1024 * 1024)}))

        def directory_instead(root, nomination, job_id):
            (root / "jobs" / job_id / "job.json").mkdir(parents=True)

        cases = (("a real job directory with a matching marker", real, ADMITTED),
                 ("the job directory is a symlink", symlinked_directory, None),
                 ("job.json is a symlink", symlinked_file, None),
                 ("job.json is larger than the bound", oversized, None),
                 ("job.json is a directory", directory_instead, None))
        for number, (label, build, settled) in enumerate(cases):
            with self.subTest(label):
                root = self.directory / f"wb{number}"
                root.mkdir()
                store = make_store(root, self.clock, self.lock_path, root / "jobs")
                nomination = fixture_nomination(5200 + number, issue=820 + number)
                job_id = f"{number + 1:03d}-marker-job"
                self.assertEqual(self.admit(store, nomination), ADMITTED)
                self.locked(store, "bind_job", nomination.key, job_id)
                build(root, nomination, job_id)
                if settled is not None:
                    self.locked(store, "reconcile")
                    self.assertEqual(store.read_record(nomination.key)["disposition"], settled)
                else:
                    with self.assertRaises(NominationStoreError):
                        self.locked(store, "reconcile")
                    # nothing was settled from a marker that could not be trusted
                    self.assertEqual(store.read_record(nomination.key)["disposition"], ADMITTED_UNPUBLISHED)

    def test_scenario_fresh_nomination_after_terminal_completion(self):
        first = fixture_nomination(5001)
        self.publish(self.store, first, terminal=True)
        fresh = fixture_nomination(5002)  # a new comment on the same issue once the job is terminal
        self.assertEqual(self.admit(self.store, fresh), ADMITTED)
        self.assertEqual(self.admit(self.store, first), IGNORED_DUPLICATE)  # the old comment id is not
        self.assertEqual(len(self.store.entries()), 2)

    def test_scenario_audit_retention_limit(self):
        for number in range(8):
            self.store.audit(AUDIT_CATEGORIES[number])
        self.assertEqual([record["seq"] for record in self.store.audit_records()], list(range(1, 9)))
        self.store.audit(AUDIT_CATEGORIES[8])  # the ninth drops the oldest
        records = self.store.audit_records()
        self.assertEqual([record["seq"] for record in records], list(range(2, 10)))
        restarted = self.reopen()
        self.assertEqual(restarted.audit_records(), records)  # count preserved across a restart
        provider = FakeProvider()
        provider.seed(7000, body="hello " + FABRICATED_SECRET, author=7003)
        with self.assertRaises(Rejected) as caught:
            validate_event(created_event(7000, actor=7003), provider, FakePermissionReader("write"),
                           fixture_allowlist_check, {"repository_id": REPOSITORY_ID})
        restarted.audit(caught.exception.category)
        text = (restarted.directory / "audit.json").read_text()
        for forbidden in (FABRICATED_SECRET, "hello", "fixture-actor", "7003", "/factory run"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(len(restarted.audit_records()), 8)
        with self.assertRaises(ValueError):
            restarted.audit("free text is never allowed")

    def test_review_b3_reconcile_for_an_action_settles_only_the_record_bound_to_it(self):
        first, second = fixture_nomination(5001), fixture_nomination(5002, issue=302)
        actions = ("a" * 32, "b" * 32)

        def admit(nomination, action):
            return self.locked(self.store, "admit", nomination, active_jobs=lambda issue: [],
                               capacity=lambda: False, action=action)

        for nomination, action in zip((first, second), actions):
            self.assertEqual(admit(nomination, action), ADMITTED)

        def dispositions():
            return [self.store.read_record(n.key)["disposition"] for n in (first, second)]

        before = tree_digest(self.store.directory)
        for issue, action in ((301, "c" * 32), (302, actions[0])):  # an unknown action, then another issue
            self.locked(self.store, "reconcile", issue=issue, action=action)
            self.assertEqual(tree_digest(self.store.directory), before)
        third = fixture_nomination(5003, issue=303)
        for value in ("", "A" * 32, "a" * 31, 7):
            with self.subTest(value=value), self.assertRaises(NominationStoreError):
                admit(third, value)
        self.assertEqual(tree_digest(self.store.directory), before)
        self.locked(self.store, "reconcile", issue=301, action=actions[0])
        self.assertEqual(dispositions(), [CLOSED_UNPUBLISHED, ADMITTED_UNPUBLISHED])

    # ---- the accepted consequence of P-01 and P-06 -----------------------------

    def test_ceiling_full_of_queued(self):
        fill_store(self.store, self.lock_path, 4, full=True)
        self.assertEqual({record["disposition"] for record in self.store.entries().values()}, {QUEUED})
        self.clock.advance(5000)  # no queue-age cap: QUEUED is never expired or pruned by retention
        self.locked(self.store, "maintain")
        self.assertEqual(len(self.store.entries()), 4)
        self.assertEqual(self.refused(self.store, self.now_nomination(5600, 900), full=True), "tombstone ceiling")
        self.assertEqual(self.audit_categories(), ["tombstone ceiling"])
        self.assertEqual(self.locked(self.store, "admit_resume", self.now_nomination(5601, 901)), RESUME)
        self.assertEqual(len(self.store.entries()), 5)

    # ---- every declared limit at, beyond and across a restart ----------------------

    def test_limits_at_beyond_across_restart_retention(self):
        nomination = fixture_nomination()
        self.publish(self.store, nomination, terminal=True)
        for now, tombstone in ((FIXTURE_EPOCH + 300, False), (FIXTURE_EPOCH + 301, True),
                               (FIXTURE_EPOCH + 301, True)):
            self.clock.now = now
            restarted = self.reopen()  # a restart before every observation
            self.locked(restarted, "maintain")
            self.assertEqual(restarted.read_record(nomination.key)["tombstone"], tombstone)

    def test_limits_at_beyond_across_restart_window(self):
        for index, (age, accepted) in enumerate(((900, True), (901, False), (901, False), (900, True))):
            store = self.reopen()  # a restart before every attempt
            nomination = fixture_nomination(5700 + index, issue=950 + index, created_at=FIXTURE_EPOCH - age)
            if accepted:
                self.assertEqual(self.admit(store, nomination), ADMITTED)
            else:
                self.assertEqual(self.refused(store, nomination), "stale")
                self.assertIsNone(store.read_record(nomination.key))

    def test_limits_at_beyond_across_restart_margin(self):
        for index, (ahead, accepted) in enumerate(((60, True), (61, False), (61, False), (60, True))):
            store = self.reopen()
            nomination = fixture_nomination(5800 + index, issue=960 + index, created_at=FIXTURE_EPOCH + ahead)
            if accepted:
                self.assertEqual(self.admit(store, nomination), ADMITTED)
            else:
                self.assertEqual(self.refused(store, nomination), "stale")
        # The margin is also part of the prune horizon (window + margin), here with a margin of 10.
        directory = Path(tempfile.mkdtemp(dir=self.directory))
        small = make_store(directory, self.clock, self.lock_path, self.jobs, skew_margin_seconds=10)
        nomination = fixture_nomination(5900, issue=970)
        self.admit(small, nomination)
        self.locked(small, "bind_job", nomination.key, "003-margin")
        self.locked(small, "mark_published", nomination.key)
        self.locked(small, "mark_terminal", nomination.key)
        for now, kept in ((FIXTURE_EPOCH + 910, True), (FIXTURE_EPOCH + 911, False)):
            self.clock.now = now
            restarted = make_store(directory, self.clock, self.lock_path, self.jobs, skew_margin_seconds=10)
            self.locked(restarted, "maintain")
            self.assertEqual(bool(restarted.entries()), kept)

    def test_limits_at_beyond_across_restart_ceiling_with_headroom(self):
        small = {"tombstone_ceiling": 3, "resume_headroom": 1}
        store = self.reopen(**small)
        fill_store(store, self.lock_path, 2)  # new work is refused at ceiling minus headroom
        store = self.reopen(**small)
        self.assertEqual(self.refused(store, self.now_nomination(6100, 1000)), "tombstone ceiling")
        self.assertEqual(self.locked(store, "admit_resume", self.now_nomination(6101, 1001)), RESUME)
        store = self.reopen(**small)
        self.assertEqual(len(store.entries()), 3)
        self.assertEqual(self.refused(store, self.now_nomination(6102, 1002), "resume"), "tombstone ceiling")
        self.assertEqual(len(self.reopen(**small).entries()), 3)

    def test_limits_at_beyond_across_restart_audit_retention(self):
        small = {"audit_retention": 3}
        store = self.reopen(**small)
        for number in range(3):
            store.audit(AUDIT_CATEGORIES[number])
        self.assertEqual([r["seq"] for r in self.reopen(**small).audit_records()], [1, 2, 3])  # at the limit
        self.reopen(**small).audit(AUDIT_CATEGORIES[3])  # beyond: the oldest is dropped
        restarted = self.reopen(**small)
        self.assertEqual([r["seq"] for r in restarted.audit_records()], [2, 3, 4])
        restarted.audit(AUDIT_CATEGORIES[4])  # the sequence continues across the restart
    # ---- Phase 08.1: retention for a finished job ----------------------------------

    def test_gap_o02_mark_job_terminal_marks_every_record_of_the_job(self):
        first, other = fixture_nomination(5001), fixture_nomination(5002, issue=302)
        self.publish(self.store, first)
        self.publish(self.store, other, "002-other-job")
        resume = fixture_nomination(5003)
        self.locked(self.store, "record_resume", resume, TARGET)
        pending = fixture_nomination(5004, issue=303)  # non-final, even though it names the same job
        self.assertEqual(self.admit(self.store, pending), ADMITTED)
        self.locked(self.store, "bind_job", pending.key, TARGET)

        def terminal_times():
            return [self.store.read_record(n.key)["terminal_at"] for n in (first, resume, other, pending)]

        self.clock.advance(5)
        self.assertEqual(self.locked(self.store, "mark_job_terminal", TARGET), 2)
        marked = [FIXTURE_EPOCH + 5, FIXTURE_EPOCH + 5, None, None]
        self.assertEqual(terminal_times(), marked)
        self.clock.advance(5)
        self.assertEqual(self.locked(self.store, "mark_job_terminal", TARGET), 0)
        self.assertEqual(terminal_times(), marked)
        with self.assertRaises(NominationStoreError):
            self.locked(self.store, "mark_job_terminal", "../escape")

    def test_gap_o02_the_sweep_marks_late_and_never_early(self):
        """A later admission (or queue promotion) marks a record whose job.json is finished and consistent;
        anything else is left unmarked, and never refuses the admission."""
        self.assertEqual(set(TERMINAL_STAGES), runpy.run_path(str(ROOT / "factory" / "bin" / "job"))["TERMINAL"])

        def world(*, published=True):
            root = Path(tempfile.mkdtemp(dir=self.directory))
            self.jobs, self.lock_path = root / "jobs", root / ".creation.lock"
            self.jobs.mkdir()
            store = make_store(root, self.clock, self.lock_path, self.jobs)
            nomination = fixture_nomination(5001)
            self.assertEqual(self.admit(store, nomination), ADMITTED)
            self.locked(store, "bind_job", nomination.key, TARGET)
            if published:
                self.locked(store, "mark_published", nomination.key)
            return store, nomination

        def job_for(record, **changes):
            return {"id": TARGET, "issue": record.issue, "stage": "merged",
                    "nomination": {"key": record.key, "digest": record.digest}, **changes}

        def write(content, job_id=TARGET):
            folder = self.jobs / job_id
            folder.mkdir(exist_ok=True)
            (folder / "job.json").write_text(content if isinstance(content, str) else json.dumps(content))
            return folder

        def swept(store, nomination):
            """Admit another issue; return the first record's terminal time."""
            self.clock.advance(1)
            self.assertEqual(self.admit(store, fixture_nomination(5900, issue=900)), ADMITTED)
            return store.read_record(nomination.key)["terminal_at"]

        def symlinked_file(job):
            real = self.jobs.parent / "real-job.json"
            real.write_text(json.dumps(job))
            (self.jobs / TARGET).mkdir()
            (self.jobs / TARGET / "job.json").symlink_to(real)

        def symlinked_folder(job):
            real = self.jobs.parent / "real-folder"
            real.mkdir()
            (real / "job.json").write_text(json.dumps(job))
            (self.jobs / TARGET).symlink_to(real, target_is_directory=True)

        with self.subTest("positive control: a finished, consistent job is marked"):
            store, nomination = world()
            write(job_for(nomination))
            self.assertEqual(swept(store, nomination), self.clock.now)
        marker = {"key": "9001:301:5001", "digest": "f" * 64}
        never = {
            "stage not terminal": lambda n: write(job_for(n, stage="approve")),
            "another issue": lambda n: write(job_for(n, issue=999)),
            "another job id": lambda n: write(job_for(n, id="002-other-job")),
            "wrong marker": lambda n: write(job_for(n, nomination=marker)),
            "extra marker key": lambda n: write(job_for(n, nomination={
                "key": n.key, "digest": n.digest, "extra": 1})),
            "no marker": lambda n: write({key: value for key, value in job_for(n).items() if key != "nomination"}),
            "unreadable job.json": lambda n: write("{not json"),
            "job.json is not an object": lambda n: write("[]"),
            "oversized job.json": lambda n: write(job_for(n, padding="x" * _nomination_store.MAX_JOB_BYTES)),
            "symlinked job.json": lambda n: symlinked_file(job_for(n)),
            "symlinked job folder": lambda n: symlinked_folder(job_for(n)),
            "missing job.json": lambda n: (self.jobs / TARGET).mkdir(),
            "missing job folder": lambda n: None,
            "cancelled without an acknowledged cancellation": lambda n: write(job_for(n, stage="cancelled")),
        }
        for label, prepare in never.items():
            with self.subTest(label):
                store, nomination = world()
                prepare(nomination)
                self.assertIsNone(swept(store, nomination))
        with self.subTest("an admitted-unpublished record"):
            store, nomination = world(published=False)
            write(job_for(nomination))
            self.assertIsNone(swept(store, nomination))
        with self.subTest("a resume record of the finished job is marked with it"):
            store, nomination = world()
            resume = fixture_nomination(5002)
            self.locked(store, "record_resume", resume, TARGET)
            write(job_for(nomination))
            self.assertEqual(swept(store, nomination), self.clock.now)
            self.assertEqual(store.read_record(resume.key)["terminal_at"], self.clock.now)
        with self.subTest("a resume record whose job names another job's record"):
            store, nomination = world()
            elsewhere = fixture_nomination(5003, issue=303)
            self.assertEqual(self.admit(store, elsewhere), ADMITTED)
            self.locked(store, "bind_job", elsewhere.key, "003-elsewhere")
            resume = fixture_nomination(5002)
            self.locked(store, "record_resume", resume, TARGET)
            write(job_for(nomination, nomination={"key": elsewhere.key, "digest": elsewhere.digest}))
            self.assertIsNone(swept(store, nomination))
            self.assertIsNone(store.read_record(resume.key)["terminal_at"])
        with self.subTest("a queue promotion sweeps too"):
            store, nomination = world()
            queued = fixture_nomination(5004, issue=304)
            self.assertEqual(self.admit(store, queued, full=True), QUEUED)
            write(job_for(nomination))
            promotion = PassNomination(**{f.name: getattr(queued, f.name) for f in dataclasses.fields(Nomination)},
                                       pass_token=_PassToken("a" * 32, queued.key))
            _nomination_store.register_pass_nonce("a" * 32)
            self.addCleanup(_nomination_store.clear_pass_nonce)
            self.clock.advance(1)
            self.assertEqual(self.locked(store, "promote_queued", promotion, active_jobs=lambda issue: [],
                                         capacity=lambda: False), ADMITTED)
            self.assertEqual(store.read_record(nomination.key)["terminal_at"], self.clock.now)

    def test_review_b1_the_sweep_needs_the_job_file_and_its_directory_to_sync(self):
        """A visible terminal job.json is not finished while a sync of the file or of its directory fails."""
        nomination = fixture_nomination(5001)
        self.publish(self.store, nomination)
        folder = self.jobs / TARGET
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps(
            {"id": TARGET, "issue": nomination.issue, "stage": "merged",
             "nomination": {"key": nomination.key, "digest": nomination.digest}}))
        sync = os.fsync

        def terminal_after_another_admission(comment, issue):
            self.clock.advance(1)
            self.assertEqual(self.admit(self.store, fixture_nomination(comment, issue=issue)), ADMITTED)
            return self.store.read_record(nomination.key)["terminal_at"]

        for label, path, comment in (("the job file", folder / "job.json", 5901), ("its directory", folder, 5902)):
            with self.subTest(label):
                broken = path.stat()

                def failing(fd):
                    metadata = os.fstat(fd)
                    if (metadata.st_dev, metadata.st_ino) == (broken.st_dev, broken.st_ino):
                        raise OSError("simulated sync failure")
                    sync(fd)

                with patch.object(os, "fsync", side_effect=failing):
                    self.assertIsNone(terminal_after_another_admission(comment, comment - 5000))
        self.assertEqual(terminal_after_another_admission(5903, 903), self.clock.now)  # positive control


if __name__ == "__main__":
    unittest.main()
