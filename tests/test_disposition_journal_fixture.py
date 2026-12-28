"""Offline experiments only: this journal is not wired to factory actions."""

import base64
import fcntl
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "disposition_journal_fixture", ROOT / "offline_fixtures" / "disposition_journal.py"
)
journal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(journal)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


class FixtureJournalTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.locks = [self.root / f"lock-{number}" for number in range(4)]
        for path in self.locks:
            path.touch(mode=0o600)
        self.old_job = b'{"id":"001-old","issue":1,"stage":"intake"}'
        self.old_run = b'{"id":"old-run","status":"BLOCKED"}'
        self.issue = b"fabricated issue snapshot"
        self.target_job = b'{"id":"002-new","issue":2,"stage":"intake"}'
        self.archive = encoded({
            "old_job": base64.b64encode(self.old_job).decode(),
            "old_run": base64.b64encode(self.old_run).decode(),
        })
        self.decision = {
            "checkout": "/fabricated/checkout",
            "operator": "fabricated-operator",
            "repository": "fabricated/repository",
            "old": {"job": "001-old", "run": "old-run", "action": "old-action",
                    "action_sha": "a" * 64, "issue": 1,
                    "job_sha": digest(self.old_job), "run_sha": digest(self.old_run)},
            "target": {"job": "002-new", "run": "new-run", "issue": 2,
                       "issue_sha": digest(self.issue)},
            "archive_sha": digest(self.archive),
            "accept_overlap": True,
            "accept_unknown_usage": True,
        }
        self.expected = digest(encoded(self.decision))
        self.record = {"decision": self.decision, "state": "AVAILABLE", "attempt": None, "ack": None}
        self.write_private("archive.json", self.archive)
        self.write_private("record.json", encoded(self.record))

    def write_private(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        path.chmod(0o600)

    def session(self):
        return journal.FixtureJournal(self.root, self.locks, self.expected)

    def reserve(self, session, **overrides):
        values = {"old_job": self.old_job, "old_run": self.old_run,
                  "predicted_job": "002-new", "target_exists": False}
        return session.reserve(**(values | overrides))

    def test_reserved_acknowledgement_is_one_use_and_persisted(self):
        with self.session() as session:
            token = self.reserve(session)
            session.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)
            with self.assertRaises(journal.Refused):
                session.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)
        record = json.loads((self.root / "record.json").read_bytes())
        self.assertEqual(record["state"], "RESERVED")
        self.assertEqual(record["ack"], {"job_sha": digest(self.target_job), "issue_sha": digest(self.issue)})
        with self.session() as later:
            with self.assertRaises(journal.Refused):
                self.reserve(later)

    def test_reserved_without_ack_cannot_be_reserved_again(self):
        with self.session() as first:
            self.reserve(first)
        with self.session() as later:
            with self.assertRaises(journal.Refused):
                self.reserve(later)
        self.assertIsNone(json.loads((self.root / "record.json").read_bytes())["ack"])

    def test_new_invocation_cannot_forge_prior_capability(self):
        with self.session() as first:
            token = self.reserve(first)
        with self.session() as later:
            with self.assertRaises(journal.Refused):
                later.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)

    def test_acknowledged_record_does_not_authorize_later_session(self):
        with self.session() as first:
            token = self.reserve(first)
            first.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)
        with self.session() as later:
            with self.assertRaises(journal.Refused):
                later.fake_action_approval(subject="002-new", run="new-run")

    def test_capacity_model_excludes_old_only_for_fake_approved_target(self):
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "002-new", "issue": 2, "stage": "build"},
                {"id": "003-other", "issue": 3, "stage": "review"}]
        with self.session() as session:
            token = self.reserve(session)
            session.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)
            self.assertEqual(session.model_busy(jobs, subject="002-new", run="new-run"),
                             ["001-old", "003-other"])
            approval = session.fake_action_approval(subject="002-new", run="new-run")
            self.assertEqual(session.model_busy(jobs, subject="002-new", run="new-run", action=approval),
                             ["003-other"])
            self.assertEqual(session.model_busy(jobs, subject="003-other", run="new-run", action=approval),
                             ["001-old", "002-new"])
            with self.assertRaises(journal.Refused):
                session.model_busy(jobs, subject="001-old")

    def test_capacity_model_keeps_old_after_target_terminal(self):
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "002-new", "issue": 2, "stage": "merged"}]
        with self.session() as session:
            token = self.reserve(session)
            session.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)
            approval = session.fake_action_approval(subject="002-new", run="new-run")
            self.assertEqual(session.model_busy(jobs, subject="002-new", run="new-run", action=approval),
                             ["001-old"])
            self.assertEqual(session.model_busy(jobs, subject="003-other", action=approval), ["001-old"])

    def test_wrong_prediction_existing_target_and_old_state_refuse(self):
        for values in ({"predicted_job": "003-other"}, {"target_exists": True},
                       {"old_job": b"changed"}, {"old_run": b"changed"}):
            with self.subTest(case=tuple(values)), self.session() as session:
                with self.assertRaises(journal.Refused):
                    self.reserve(session, **values)
            self.assertEqual(json.loads((self.root / "record.json").read_bytes())["state"], "AVAILABLE")

    def test_wrong_issue_snapshot_or_target_cannot_acknowledge(self):
        with self.session() as session:
            token = self.reserve(session)
            with self.assertRaises(journal.Refused):
                session.acknowledge(token, target_job=self.target_job, issue_snapshot=b"wrong")
        self.assertIsNone(json.loads((self.root / "record.json").read_bytes())["ack"])

    def test_wrong_target_job_cannot_acknowledge(self):
        with self.session() as session:
            token = self.reserve(session)
            wrong = b'{"id":"003-other","issue":2,"stage":"intake"}'
            with self.assertRaises(journal.Refused):
                session.acknowledge(token, target_job=wrong, issue_snapshot=self.issue)
        self.assertIsNone(json.loads((self.root / "record.json").read_bytes())["ack"])

    def test_second_session_refuses_lock_contention(self):
        with self.locks[2].open("r+") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(journal.Refused):
                with self.session():
                    pass
        self.assertEqual(json.loads((self.root / "record.json").read_bytes())["state"], "AVAILABLE")

    def test_binding_and_archive_tampering_refuse(self):
        self.write_private("archive.json", self.archive + b" ")
        with self.session() as session:
            with self.assertRaises(journal.Refused):
                self.reserve(session)

    def test_decision_digest_mismatch_refuses(self):
        self.expected = "b" * 64
        with self.session() as session:
            with self.assertRaises(journal.Refused):
                self.reserve(session)

    def test_nonprivate_and_symlink_records_refuse(self):
        (self.root / "record.json").chmod(0o644)
        with self.session() as session:
            with self.assertRaises(journal.Refused):
                self.reserve(session)
        (self.root / "record.json").unlink()
        (self.root / "record.json").symlink_to(self.root / "archive.json")
        with self.session() as session:
            with self.assertRaises(journal.Refused):
                self.reserve(session)

    def test_duplicate_json_keys_refuse(self):
        self.write_private("record.json", b'{"state":"AVAILABLE","state":"RESERVED"}')
        with self.session() as session:
            with self.assertRaises(journal.Refused):
                self.reserve(session)

    def test_failure_after_replace_does_not_allow_same_invocation_retry(self):
        original_fsync = os.fsync
        calls = 0

        def fail_after_replace(fd):
            nonlocal calls
            calls += 1
            if calls == 6:
                raise OSError("fabricated")
            return original_fsync(fd)

        with self.session() as session:
            with patch.object(journal.os, "fsync", side_effect=fail_after_replace):
                with self.assertRaises(journal.Refused):
                    self.reserve(session)
            with self.assertRaises(journal.Refused):
                self.reserve(session)
        self.assertEqual(json.loads((self.root / "record.json").read_bytes())["state"], "RESERVED")
        with self.session() as later:
            with self.assertRaises(journal.Refused):
                self.reserve(later)

    def test_ack_sync_failure_can_leave_visible_unconfirmed_ack(self):
        original_fsync = os.fsync
        calls = 0

        def fail_after_ack_replace(fd):
            nonlocal calls
            calls += 1
            if calls == 6:
                raise OSError("fabricated")
            return original_fsync(fd)

        with self.session() as session:
            token = self.reserve(session)
            with patch.object(journal.os, "fsync", side_effect=fail_after_ack_replace):
                with self.assertRaises(journal.Refused):
                    session.acknowledge(token, target_job=self.target_job, issue_snapshot=self.issue)
        with self.session() as later:
            record = later._read()
            self.assertIsNotNone(record["ack"])
            with self.assertRaises(journal.Refused):
                later.fake_action_approval(subject="002-new", run="new-run")
        # A fresh barrier cannot prove that the earlier acknowledgement succeeded.

    def test_restoring_old_bytes_defeats_byte_only_rollback_detection(self):
        available = (self.root / "record.json").read_bytes()
        with self.session() as session:
            self.reserve(session)
        self.write_private("record.json", available)
        self.assertEqual((self.root / "record.json").read_bytes(), available)
        # This is a demonstrated fixture limitation, not permission to retry.


if __name__ == "__main__":
    unittest.main()
