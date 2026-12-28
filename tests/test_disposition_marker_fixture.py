"""Offline tests of exclusive markers; no product integration or authority."""

import base64
import ast
import fcntl
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "disposition_marker_fixture", ROOT / "offline_fixtures" / "disposition_marker.py"
)
marker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(marker)

CAPACITY_SPEC = importlib.util.spec_from_file_location(
    "capacity_safety_fixture", ROOT / "tests" / "test_capacity_safety.py"
)
capacity = importlib.util.module_from_spec(CAPACITY_SPEC)
CAPACITY_SPEC.loader.exec_module(capacity)
JOB_AST = ast.parse((ROOT / "factory" / "bin" / "job").read_text())
TRANSITIONS = ast.literal_eval(next(
    node.value for node in JOB_AST.body if isinstance(node, ast.Assign)
    and any(isinstance(target, ast.Name) and target.id == "TRANSITIONS" for target in node.targets)
))


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


class FixtureMarkerTests(unittest.TestCase):
    def test_preview_uses_production_transition_table(self):
        self.assertEqual(marker._job_constant("TRANSITIONS"), TRANSITIONS)
        self.assertIn("intake", TRANSITIONS["needs-info"])
        self.assertIn("build", TRANSITIONS["needs-human"])
        self.assertNotIn("build", TRANSITIONS["needs-info"])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / ".fixture.lock").touch(mode=0o600)
        (self.root / ".factory-create.lock").touch(mode=0o600)
        (self.root / "jobs").mkdir()
        (self.root / "jobs" / "001-old").mkdir()
        self.old_job = encoded({"id": "001-old", "issue": 1, "stage": "intake"})
        self.old_run = encoded({
            "id": "old-run", "status": "BLOCKED",
            "history": [{"id": "old-action", "digest": "a" * 64, "outcome": "uncertain"}],
        })
        self.issue = encoded({"number": 2, "title": "New", "body": "Fabricated distinct task"})
        self.target_job = encoded({"id": "002-new", "issue": 2, "run": "new-run"})
        self.archive = encoded({
            "old_job": base64.b64encode(self.old_job).decode(),
            "old_run": base64.b64encode(self.old_run).decode(),
        })
        self.decision = {
            "checkout": "/fabricated/checkout",
            "operator": "fabricated-operator",
            "repository": "fabricated/repository",
            "decision_id": "fabricated-decision",
            "old": {"job": "001-old", "run": "old-run", "action": "old-action",
                    "action_sha": "a" * 64, "issue": 1,
                    "job_sha": digest(self.old_job), "run_sha": digest(self.old_run)},
            "target": {"job": "002-new", "run": "new-run", "issue": 2,
                       "issue_sha": digest(self.issue)},
            "archive_sha": digest(self.archive),
            "accept_overlap": True,
            "accept_unknown_usage": True,
            "concurrency": marker._configured_concurrency(),
        }
        self.expected = digest(encoded(self.decision))
        for name, data in (("decision.json", encoded(self.decision)), ("archive.json", self.archive),
                           ("old-job.json", self.old_job), ("old-run.json", self.old_run),
                           ("new-issue.json", self.issue)):
            self.write_private(name, data)

    def write_private(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        path.chmod(0o600)

    def session(self, *, fault=None):
        return marker.FixtureMarker(self.root, self.expected, fault=fault)

    def test_marker_precedes_target_and_remains_unchanged_after_ack(self):
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            reserved = (self.root / "reservation.json").read_bytes()
            self.assertFalse((self.root / "jobs" / "002-new").exists())
            created = session.create_fake_target(token, job=self.target_job, issue=self.issue)
            self.assertTrue(session.acknowledge(created))
            self.assertEqual((self.root / "reservation.json").read_bytes(), reserved)
        self.assertTrue((self.root / "acknowledgement.json").is_file())
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")
        with self.session() as later:
            self.assertTrue(later.validate_target(job_id="002-new", run_id="new-run",
                                                  issue_number=2))

    def test_child_capability_is_private_and_durable_claim_prevents_process_replay(self):
        with self.session() as parent:
            token = parent.reserve(predicted_job="002-new")
            reserved = json.loads((self.root / "reservation.json").read_bytes())
            self.assertEqual(len(token), 32)
            self.assertEqual(reserved["handoff_sha256"], digest(token))
            self.assertNotIn(token, (self.root / "reservation.json").read_bytes())
            self.assertNotIn(token.hex().encode(), (self.root / "reservation.json").read_bytes())

        child_code = """
import base64, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from disposition_marker import FixtureMarker, Refused
root = Path(sys.argv[2])
token = base64.b64decode(sys.stdin.buffer.read(), validate=True)
try:
    with FixtureMarker(root, sys.argv[3]) as child:
        attempt = child.create_fake_target(
            token, job=(root / "target-job.json").read_bytes(),
            issue=(root / "new-issue.json").read_bytes())
    print(json.dumps({"attempt": attempt}))
except Refused:
    sys.exit(23)
"""
        (self.root / "target-job.json").write_bytes(self.target_job)
        encoded_token = base64.b64encode(token)
        child_args = [sys.executable, "-B", "-c", child_code,
                      str(ROOT / "offline_fixtures"), str(self.root), self.expected]
        child = subprocess.run(child_args, input=encoded_token, capture_output=True,
                               timeout=10, check=False)
        self.assertEqual(child.returncode, 0)
        attempt = json.loads(child.stdout)["attempt"]
        self.assertTrue((self.root / "child-claim.json").is_file())
        self.assertTrue((self.root / "capacity-consumed.json").is_file())
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                contents = path.read_bytes()
                self.assertNotIn(token, contents)
                self.assertNotIn(encoded_token, contents)
                self.assertNotIn(token.hex().encode(), contents)
        for output in (child.stdout, child.stderr):
            self.assertNotIn(token, output)
            self.assertNotIn(encoded_token, output)
            self.assertNotIn(token.hex().encode(), output)
        self.assertFalse(any(token.hex() in arg for arg in child_args))

        with self.session() as parent:
            self.assertTrue(parent.acknowledge(attempt))

        replay = subprocess.run(child_args, input=encoded_token, capture_output=True,
                                timeout=10, check=False)
        self.assertEqual(replay.returncode, 23)
        self.assertEqual(sorted(path.name for path in (self.root / "jobs").iterdir()),
                         ["001-old", "002-new"])

    def test_capacity_exception_excludes_only_old_subject_and_spends_attempt(self):
        (self.root / "jobs" / "000-other").mkdir()
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            with self.assertRaises(marker.CapacityRefused):
                session.create_fake_target(token, job=self.target_job, issue=self.issue)
        self.assertTrue((self.root / "child-claim.json").is_file())
        consumed = json.loads((self.root / "capacity-consumed.json").read_bytes())
        self.assertEqual((consumed["excluded_job"], consumed["target"], consumed["concurrency"]),
                         ("001-old", "002-new", 1))
        self.assertFalse((self.root / "jobs" / "002-new").exists())
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "000-other", "issue": 3, "stage": "review"}]
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        self.assertEqual(busy_ids(jobs, subject="002-new"), ["001-old", "000-other"])
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.create_fake_target(token, job=self.target_job, issue=self.issue)

    def test_decision_must_match_validated_factory_concurrency(self):
        self.assertEqual(marker._configured_concurrency(), 1)
        self.decision["concurrency"] += 1
        self.expected = digest(encoded(self.decision))
        self.write_private("decision.json", encoded(self.decision))
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_decision_file_must_use_canonical_json_bytes(self):
        pretty = json.dumps(self.decision, sort_keys=True, indent=2).encode()
        self.expected = digest(pretty)
        self.write_private("decision.json", pretty)
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_configuration_loader_failure_is_refused(self):
        with patch.object(marker.runpy, "run_path", side_effect=ImportError):
            with self.assertRaises(marker.Refused):
                marker._configured_concurrency()

    def test_terminal_jobs_do_not_consume_creation_capacity(self):
        completed = self.root / "jobs" / "000-done"
        completed.mkdir()
        (completed / "job.json").write_bytes(
            encoded({"id": "000-done", "issue": 9, "stage": "merged"}))
        (completed / "job.json").chmod(0o600)
        target_job = encoded({"id": "002-new", "issue": 2, "run": "new-run",
                              "stage": "build"})
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            created = session.create_fake_target(token, job=target_job, issue=self.issue)
            self.assertTrue(session.acknowledge(created))

        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "000-done", "issue": 9, "stage": "merged"},
                {"id": "002-new", "issue": 2, "stage": "build"}]
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        with self.session() as later:
            jobs_fd = later._jobs()
            try:
                self.assertEqual(set(later._existing_job_ids(jobs_fd)),
                                 set(busy_ids(jobs, subject=None)))
            finally:
                os.close(jobs_fd)
            self.assertEqual(later.preview_target_capacity(
                jobs, subject="002-new", run_id="new-run", issue_number=2,
                busy_ids=busy_ids, **self.transition_args()), [])

    def test_decision_replacement_during_parent_barrier_refuses_reservation(self):
        replaced = False
        def replace_at_barrier(label):
            nonlocal replaced
            if label == "read-dir" and not replaced:
                replaced = True
                replacement = self.root / "replacement.json"
                replacement.write_bytes((self.root / "decision.json").read_bytes())
                replacement.chmod(0o600)
                replacement.replace(self.root / "decision.json")
        with self.session(fault=replace_at_barrier) as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertTrue(replaced)
        self.assertFalse((self.root / "reservation.json").exists())
        self.assertFalse((self.root / "jobs" / "002-new").exists())

    def test_reservation_without_target_is_permanently_spent(self):
        with self.session() as first:
            first.reserve(predicted_job="002-new")
            reserved = (self.root / "reservation.json").read_bytes()
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")
        self.assertEqual((self.root / "reservation.json").read_bytes(), reserved)
        self.assertFalse((self.root / "jobs" / "002-new").exists())

    def test_current_fixture_refuses_real_format_job_without_run_field(self):
        # Production job creation does not persist a run field.  The fixture
        # acknowledgement cannot be reused as product authority as-is.
        production_shape = encoded({"id": "002-new", "issue": 2, "pipeline": "nominated",
                                    "stage": "intake", "branch": "factory/002-new"})
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            with self.assertRaises(marker.Refused):
                session.create_fake_target(token, job=production_shape, issue=self.issue)
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")
        self.assertTrue((self.root / "reservation.json").exists())
        self.assertFalse((self.root / "jobs" / "002-new").exists())

    def test_existing_malformed_marker_refuses_creation(self):
        self.write_private("reservation.json", b"{")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertEqual((self.root / "reservation.json").read_bytes(), b"{")
        self.assertFalse((self.root / "jobs" / "002-new").exists())

    def test_existing_symlink_marker_refuses_without_reading_target(self):
        (self.root / "reservation.json").symlink_to(self.root / "archive.json")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertEqual((self.root / "archive.json").read_bytes(), self.archive)

    def test_existing_fifo_marker_refuses_without_blocking(self):
        os.mkfifo(self.root / "reservation.json")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")

    def test_reservation_file_sync_failure_leaves_marker_and_no_target(self):
        def fail(label):
            if label == "reservation-file":
                raise OSError("fabricated")

        with self.session(fault=fail) as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertTrue((self.root / "reservation.json").exists())
        self.assertFalse((self.root / "jobs" / "002-new").exists())
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")

    def test_interruption_after_exclusive_open_preserves_empty_marker(self):
        def fail(label):
            if label == "reservation-write":
                raise OSError("fabricated")

        with self.session(fault=fail) as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertEqual((self.root / "reservation.json").read_bytes(), b"")
        self.assertFalse((self.root / "jobs" / "002-new").exists())
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")

    def test_reservation_parent_sync_failure_leaves_marker_and_no_target(self):
        def fail(label):
            if label == "reservation-dir":
                raise OSError("fabricated")

        with self.session(fault=fail) as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertTrue((self.root / "reservation.json").exists())
        self.assertFalse((self.root / "jobs" / "002-new").exists())
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")

    def test_existing_target_refuses_even_if_marker_is_absent(self):
        (self.root / "jobs" / "002-new").mkdir()
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_existing_ack_refuses_even_if_reservation_marker_is_absent(self):
        self.write_private("acknowledgement.json", b"{")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())
        self.assertFalse((self.root / "jobs" / "002-new").exists())

    def test_conflicting_target_number_refuses(self):
        (self.root / "jobs" / "002-other").mkdir()
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_conflicting_target_slug_refuses(self):
        (self.root / "jobs" / "003-new").mkdir()
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_partial_target_after_failure_is_preserved_and_cannot_replay(self):
        def fail(label):
            if label == "job-file":
                raise OSError("fabricated")

        with self.session(fault=fail) as session:
            token = session.reserve(predicted_job="002-new")
            with self.assertRaises(marker.Refused):
                session.create_fake_target(token, job=self.target_job, issue=self.issue)
        self.assertTrue((self.root / "reservation.json").exists())
        self.assertTrue((self.root / "jobs" / "002-new").is_dir())
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")

    def test_stale_identity_and_forged_token_refuse(self):
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="003-other")
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            with self.assertRaises(marker.Refused):
                session.create_fake_target(object(), job=self.target_job, issue=self.issue)
        self.assertFalse((self.root / "jobs" / "002-new").exists())
        self.assertFalse((self.root / "child-claim.json").exists())
        with self.session() as child:
            created = child.create_fake_target(token, job=self.target_job, issue=self.issue)
            self.assertTrue(child.acknowledge(created))
        self.assertTrue((self.root / "jobs" / "002-new").is_dir())

    def test_valid_handoff_with_bad_target_payload_is_spent(self):
        with self.session() as parent:
            token = parent.reserve(predicted_job="002-new")
        wrong_job = encoded({"id": "002-new", "issue": 3, "run": "new-run"})
        with self.session() as child:
            with self.assertRaises(marker.Refused):
                child.create_fake_target(token, job=wrong_job, issue=self.issue)
        self.assertTrue((self.root / "child-claim.json").exists())
        self.assertFalse((self.root / "capacity-consumed.json").exists())
        with self.session() as replay:
            with self.assertRaises(marker.Refused):
                replay.create_fake_target(token, job=self.target_job, issue=self.issue)
        self.assertFalse((self.root / "jobs" / "002-new").exists())

    def test_changed_old_evidence_refuses(self):
        self.write_private("old-job.json", self.old_job + b" ")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_changed_archive_refuses(self):
        self.write_private("archive.json", self.archive + b" ")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_changed_issue_snapshot_refuses(self):
        self.write_private("new-issue.json", self.issue + b" ")
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_same_issue_refuses_even_when_decision_digest_matches(self):
        self.decision["target"]["issue"] = 1
        self.expected = digest(encoded(self.decision))
        self.write_private("decision.json", encoded(self.decision))
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_duplicate_uncertain_action_refuses_even_with_matching_digests(self):
        run = json.loads(self.old_run)
        run["history"].append(dict(run["history"][0]))
        self.old_run = encoded(run)
        self.archive = encoded({
            "old_job": base64.b64encode(self.old_job).decode(),
            "old_run": base64.b64encode(self.old_run).decode(),
        })
        self.decision["old"]["run_sha"] = digest(self.old_run)
        self.decision["archive_sha"] = digest(self.archive)
        self.expected = digest(encoded(self.decision))
        self.write_private("old-run.json", self.old_run)
        self.write_private("archive.json", self.archive)
        self.write_private("decision.json", encoded(self.decision))
        with self.session() as session:
            with self.assertRaises(marker.Refused):
                session.reserve(predicted_job="002-new")
        self.assertFalse((self.root / "reservation.json").exists())

    def test_fixture_lock_contention_refuses(self):
        with (self.root / ".fixture.lock").open("r+") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(marker.Refused):
                with self.session():
                    pass
        self.assertFalse((self.root / "reservation.json").exists())

    def test_target_tamper_before_ack_refuses(self):
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            created = session.create_fake_target(token, job=self.target_job, issue=self.issue)
            (self.root / "jobs" / "002-new" / "issue.json").write_bytes(b"changed")
            with self.assertRaises(marker.Refused):
                session.acknowledge(created)
        self.assertTrue((self.root / "reservation.json").exists())
        self.assertFalse((self.root / "acknowledgement.json").exists())

    def test_ack_performs_fresh_file_and_directory_barriers(self):
        labels = []
        with self.session(fault=labels.append) as session:
            token = session.reserve(predicted_job="002-new")
            created = session.create_fake_target(token, job=self.target_job, issue=self.issue)
            labels.clear()
            self.assertTrue(session.acknowledge(created))
        self.assertGreaterEqual(labels.count("read-file"), 9)
        self.assertGreaterEqual(labels.count("read-dir"), 9)
        self.assertIn("validate-jobs-dir", labels)
        self.assertIn("ack-file", labels)
        self.assertIn("ack-dir", labels)

    def test_failed_ack_sync_visible_reader_can_validate_but_never_recreate(self):
        def fail(label):
            if label == "ack-dir":
                raise OSError("fabricated")

        with self.session(fault=fail) as session:
            token = session.reserve(predicted_job="002-new")
            created = session.create_fake_target(token, job=self.target_job, issue=self.issue)
            with self.assertRaises(marker.Refused):
                session.acknowledge(created)
        self.assertTrue((self.root / "acknowledgement.json").exists())
        with self.session() as later:
            self.assertTrue(later.validate_target(job_id="002-new", run_id="new-run",
                                                  issue_number=2))
            with self.assertRaises(marker.Refused):
                later.acknowledge(object())
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")

    def complete_target(self):
        with self.session() as session:
            token = session.reserve(predicted_job="002-new")
            created = session.create_fake_target(token, job=self.target_job, issue=self.issue)
            self.assertTrue(session.acknowledge(created))

    def transition_args(self, source="build", destination="gate"):
        transition = {"job": "002-new", "run": "new-run", "issue": 2,
                      "from": source, "to": destination, "action_id": "fabricated-action"}
        return {"transition": transition,
                "approval": {"approved": True, "action_id": transition["action_id"],
                             "transition_sha": digest(encoded(transition))}}

    def set_target_stage(self, stage):
        (self.root / "jobs" / "002-new" / "job.json").write_bytes(
            encoded({"id": "002-new", "issue": 2, "run": "new-run", "stage": stage}))

    def test_reader_requires_exact_subject(self):
        self.complete_target()
        for job, run, issue in (("001-old", "new-run", 2), ("002-new", "other-run", 2),
                                ("002-new", "new-run", 1), ("002-new", "new-run", True)):
            with self.subTest(subject=(job, run, issue)):
                with self.session() as later:
                    with self.assertRaises(marker.Refused):
                        later.validate_target(job_id=job, run_id=run, issue_number=issue)

    def test_reader_accepts_mutable_job_fields_but_not_changed_identity(self):
        self.complete_target()
        path = self.root / "jobs" / "002-new" / "job.json"
        path.write_bytes(encoded({"id": "002-new", "issue": 2, "run": "new-run",
                                  "stage": "review"}))
        with self.session() as later:
            self.assertTrue(later.validate_target(job_id="002-new", run_id="new-run",
                                                  issue_number=2))
        path.write_bytes(encoded({"id": "002-new", "issue": 3, "run": "new-run"}))
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)

    def test_reader_refuses_missing_ack_with_reservation_intact(self):
        self.complete_target()
        reserved = (self.root / "reservation.json").read_bytes()
        (self.root / "acknowledgement.json").unlink()
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)
        self.assertEqual((self.root / "reservation.json").read_bytes(), reserved)
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.reserve(predicted_job="002-new")

    def test_reader_refuses_missing_marker_even_when_ack_and_target_exist(self):
        self.complete_target()
        (self.root / "reservation.json").unlink()
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)
        self.assertTrue((self.root / "acknowledgement.json").exists())
        self.assertTrue((self.root / "jobs" / "002-new").is_dir())

    def test_reader_refuses_rolled_back_or_mismatched_ack(self):
        self.complete_target()
        reservation = (self.root / "reservation.json").read_bytes()
        ack = json.loads((self.root / "acknowledgement.json").read_bytes())
        original_attempt = ack["attempt"]
        ack["attempt"] = "0" * 32 if original_attempt != "0" * 32 else "1" * 32
        self.write_private("acknowledgement.json", encoded(ack))
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)
        self.assertEqual((self.root / "reservation.json").read_bytes(), reservation)

    def test_reader_refuses_malformed_ack_and_changed_issue(self):
        self.complete_target()
        ack = (self.root / "acknowledgement.json").read_bytes()
        self.write_private("acknowledgement.json", b"{")
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)
        self.write_private("acknowledgement.json", ack)
        (self.root / "jobs" / "002-new" / "issue.json").write_bytes(b"changed")
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)

    def test_reader_requires_its_own_fresh_barriers(self):
        self.complete_target()
        labels = []
        with self.session(fault=labels.append) as later:
            self.assertTrue(later.validate_target(job_id="002-new", run_id="new-run",
                                                  issue_number=2))
        self.assertGreaterEqual(labels.count("read-file"), 9)
        self.assertGreaterEqual(labels.count("read-dir"), 9)
        self.assertIn("validate-jobs-dir", labels)
        for failure in ("read-file", "read-dir", "validate-jobs-dir"):
            def fault(label):
                if label == failure:
                    raise OSError("fabricated")
            with self.subTest(failure=failure), self.session(fault=fault) as later:
                with self.assertRaises(marker.Refused):
                    later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)

    def test_reader_refuses_failure_at_ack_file_or_parent_barrier(self):
        self.complete_target()
        for expected in ("read-file", "read-dir"):
            count = 0
            def fault(label):
                nonlocal count
                if label == expected:
                    count += 1
                    if count == 9:
                        raise OSError("fabricated")
            with self.subTest(barrier=expected), self.session(fault=fault) as later:
                with self.assertRaises(marker.Refused):
                    later.validate_target(job_id="002-new", run_id="new-run", issue_number=2)
            self.assertEqual(count, 9)

    def test_capacity_preview_excludes_old_only_for_bound_target(self):
        self.complete_target()
        self.set_target_stage("build")
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "002-new", "issue": 2, "stage": "build"},
                {"id": "003-other", "issue": 3, "stage": "review"}]
        with self.session() as later:
            self.assertEqual(later.preview_target_capacity(
                jobs, subject="002-new", run_id="new-run", issue_number=2, busy_ids=busy_ids,
                **self.transition_args()),
                ["003-other"])
        for subject in (None, "003-other"):
            with self.subTest(subject=subject), self.session() as later:
                result = later.preview_target_capacity(
                    jobs, subject=subject, run_id="new-run", issue_number=2, busy_ids=busy_ids,
                    **self.transition_args())
                self.assertIn("001-old", result)

    def test_capacity_preview_keeps_old_counted_after_target_terminal(self):
        self.complete_target()
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "002-new", "issue": 2, "stage": "merged"}]
        with self.session() as later:
            self.assertEqual(later.preview_target_capacity(
                jobs, subject=None, run_id=None, issue_number=None, busy_ids=busy_ids,
                **self.transition_args()),
                ["001-old"])
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.preview_target_capacity(jobs, subject="002-new", run_id="new-run",
                                              issue_number=2, busy_ids=busy_ids,
                                              **self.transition_args("merged", "build"))

    def test_capacity_preview_requires_valid_subject_and_ack(self):
        self.complete_target()
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "002-new", "issue": 2, "stage": "build"}]
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.preview_target_capacity(jobs, subject="002-new", run_id="other",
                                              issue_number=2, busy_ids=busy_ids,
                                              **self.transition_args())
        (self.root / "acknowledgement.json").unlink()
        with self.session() as later:
            with self.assertRaises(marker.Refused):
                later.preview_target_capacity(jobs, subject="002-new", run_id="new-run",
                                              issue_number=2, busy_ids=busy_ids,
                                              **self.transition_args())

    def test_waiting_target_preview_requires_matching_approval_shaped_input(self):
        self.complete_target()
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        for source, destination in (("needs-info", "intake"), ("needs-human", "build")):
            self.set_target_stage(source)
            jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                    {"id": "002-new", "issue": 2, "stage": source}]
            with self.subTest(source=source), self.session() as later:
                self.assertEqual(later.preview_target_capacity(
                    jobs, subject="002-new", run_id="new-run", issue_number=2,
                    busy_ids=busy_ids, **self.transition_args(source, destination)), [])

    def test_transition_mismatch_and_unknown_stage_refuse(self):
        self.complete_target()
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        for source, destination in (("future-stage", "build"), ("needs-info", "build"),
                                    ("merged", "build"), ("needs-info", "rejected")):
            self.set_target_stage(source)
            jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                    {"id": "002-new", "issue": 2, "stage": source}]
            with self.subTest(source=source, destination=destination), self.session() as later:
                with self.assertRaises(marker.Refused):
                    later.preview_target_capacity(
                        jobs, subject="002-new", run_id="new-run", issue_number=2,
                        busy_ids=busy_ids, **self.transition_args(source, destination))

    def test_transition_receipt_or_stage_drift_refuses(self):
        self.complete_target()
        self.set_target_stage("needs-info")
        busy_ids = capacity.capacity_namespace()["capacity_busy"]
        jobs = [{"id": "001-old", "issue": 1, "stage": "intake"},
                {"id": "002-new", "issue": 2, "stage": "needs-info"}]
        for changed in ("approval", "numeric-approval", "transition", "snapshot"):
            args = self.transition_args("needs-info", "intake")
            current_jobs = [dict(job) for job in jobs]
            if changed == "approval":
                args["approval"]["approved"] = False
            elif changed == "numeric-approval":
                args["approval"]["approved"] = 1
            elif changed == "transition":
                args["transition"]["to"] = "build"
            else:
                current_jobs[1]["stage"] = "needs-human"
            with self.subTest(changed=changed), self.session() as later:
                with self.assertRaises(marker.Refused):
                    later.preview_target_capacity(
                        current_jobs, subject="002-new", run_id="new-run", issue_number=2,
                        busy_ids=busy_ids, **args)


if __name__ == "__main__":
    unittest.main()
