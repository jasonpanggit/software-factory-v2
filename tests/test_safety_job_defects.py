"""Offline proofs for O-23 (capacity) and O-25 (interrupted-intake recovery) in factory/bin/job.

The live entry point is loaded with runpy and pointed at a temporary directory; every failure is injected.
Fabricated values only.
"""

import json
import os
import runpy
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _intake_admission import REVISION, STAGE_PREFIX, acknowledge_cancel, publish

JOB = "001-marked"
MARKER = {"key": "1:2:3", "digest": "a" * 64}
REPOSITORY = "example/fabricated"
EXPECTED = {"job": JOB, "action": "c" * 32, "issue": 2}


class Box(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.jobs = self.root / "jobs"
        self.jobs.mkdir()
        home = patch.dict(os.environ, {"HOME": str(self.root)})
        home.start()
        self.addCleanup(home.stop)
        self.ns = runpy.run_path(str(ROOT / "factory" / "bin" / "job"))["main"].__globals__
        self.ns.update(FACTORY=self.root, JOBS=self.jobs, REPO=self.root, CONCURRENCY=1)
        self.addCleanup(self.ns["close_intake_locks"])

    def write_job(self, stage="merged", *, folder=JOB, job_id=JOB, marked=True):
        job = {"id": job_id, "issue": 2, "stage": stage, "pipeline": "nominated"}
        if marked:
            job["nomination"] = dict(MARKER)
        (self.jobs / folder).mkdir()
        (self.jobs / folder / "job.json").write_text(json.dumps(job) + "\n")
        return job

    def busy(self):
        return [job["id"] for job in self.ns["running"](self.ns["all_jobs"]())]


class CapacityTests(Box):
    def test_a_marked_terminal_job_whose_file_sync_fails_still_holds_its_slot(self):
        for stage in ("merged", "rejected"):
            with self.subTest(stage):
                self.write_job(stage, folder=f"00{len(stage)}-{stage}", job_id=f"00{len(stage)}-{stage}")
        unsynced = {(self.jobs / name / "job.json").stat().st_ino for name in os.listdir(self.jobs)}
        sync, failed = os.fsync, []

        def failing(fd):
            metadata = os.fstat(fd)
            if stat.S_ISREG(metadata.st_mode) and metadata.st_ino in unsynced:
                failed.append(metadata.st_ino)
                raise OSError("simulated file sync failure")
            sync(fd)  # the directory sync succeeds

        with patch.object(os, "fsync", failing):
            self.assertEqual(self.busy(), ["006-merged", "008-rejected"])
            with self.assertRaisesRegex(self.ns["Refused"], "concurrency 1 reached; running: 006-merged"):
                self.ns["require_slot"](None)
        self.assertEqual(set(failed), unsynced)

    def test_a_marked_job_with_a_durable_terminal_state_holds_no_slot(self):
        self.write_job("merged")
        self.assertEqual(self.busy(), [])
        self.ns["require_slot"](None)

    def admitted_cancelled_job(self):
        """A published nomination intake whose job.json says cancelled; the intent does not yet."""
        identity = {"revision": REVISION, "run": "b" * 32, "grant": "1" * 64, "action": EXPECTED["action"],
                    "action_digest": "2" * 64, "job": JOB, "issue": 2, "issue_digest": "3" * 64,
                    "repository": REPOSITORY, "operator": "fabricated", "checkout": str(self.root)}
        job = {"id": JOB, "issue": 2, "issue_url": f"https://github.com/{REPOSITORY}/issues/2", "title": "New",
               "pipeline": "nominated", "branch": f"factory/{JOB}",
               "worktree": str(self.root / ".worktrees" / JOB), "model_policy": {"fake": "policy"},
               "started": "fabricated-time", "intake": None, "stage": "accepted", "round": 0, "pr": None,
               "ended": None, "nomination": dict(MARKER),
               "admission": {"identity": identity, "effect": "not-started", "reason": None, "started_by": None}}
        publish(self.jobs, identity, {"job.json": json.dumps(job).encode(), "issue.md": b"issue\n",
                                      "intake.md": b"intake\n"})
        job.update(stage="cancelled", ended="fabricated-time")
        job["admission"].update(effect="cancelled", reason="Withdrawn.")
        (self.jobs / JOB / "job.json").write_text(json.dumps(job))
        return job

    def test_a_marked_cancelled_job_without_an_acknowledged_cancellation_is_busy(self):
        job = self.admitted_cancelled_job()
        self.assertEqual(self.busy(), [JOB])
        with self.assertRaisesRegex(self.ns["Refused"], "concurrency 1 reached"):
            self.ns["require_slot"](None)
        acknowledge_cancel(self.jobs, job)
        self.assertEqual(self.busy(), [])  # control: the acknowledged cancellation frees the slot
        self.ns["require_slot"](None)

    def test_an_unmarked_terminal_job_holds_no_slot_and_nothing_is_read(self):
        for number, stage in enumerate(sorted(self.ns["TERMINAL"]), 1):
            self.write_job(stage, folder=f"00{number}-old", job_id=f"00{number}-old", marked=False)
        jobs = [json.loads(path.read_text()) for path in sorted(self.jobs.glob("*/job.json"))]
        with patch("_nomination_store.read_durable_job") as read:
            self.assertEqual(self.ns["running"](jobs), [])
        read.assert_not_called()

    def test_an_unexpected_durability_error_keeps_the_slot(self):
        self.write_job("merged")
        with patch("_nomination_store.read_durable_job", side_effect=RuntimeError("simulated")):
            self.assertEqual(self.busy(), [JOB])
            with self.assertRaisesRegex(self.ns["Refused"], "concurrency 1 reached"):
                self.ns["require_slot"](None)


class RecoveryTests(Box):
    def reconcile(self, **gate):
        """Run the recovery step against a fake store; return the fake gate_store."""
        fake = Mock(**gate)
        with patch("_nomination_store.gate_store", fake):
            self.assertIsNone(self.ns["reconcile_interrupted_nomination"](dict(EXPECTED)))
        return fake

    def failing_stores(self):
        yield "reconcile", {"return_value.reconcile.side_effect": RuntimeError("simulated clock failure")}
        yield "gate_store", {"side_effect": RuntimeError("simulated store failure")}

    def test_an_unexpected_store_error_refuses_for_a_marked_job(self):
        for folder in (JOB, STAGE_PREFIX + EXPECTED["action"]):
            self.write_job("accepted", folder=folder)
            for label, gate in self.failing_stores():
                with self.subTest(folder=folder, fault=label), \
                        self.assertRaisesRegex(self.ns["Refused"], "nomination record cannot be reconciled"):
                    self.reconcile(**gate)
            (self.jobs / folder / "job.json").unlink()
            (self.jobs / folder).rmdir()

    def test_an_unexpected_store_error_is_quiet_when_no_job_record_is_readable(self):
        for label, gate in self.failing_stores():
            with self.subTest(label):
                self.reconcile(**gate).assert_called_once_with()

    def test_a_job_without_the_marker_never_reaches_the_store(self):
        self.write_job("accepted", marked=False)
        self.reconcile(side_effect=RuntimeError("simulated store failure")).assert_not_called()

    def test_an_interrupt_is_not_contained(self):
        with self.assertRaises(KeyboardInterrupt):
            self.reconcile(**{"return_value.reconcile.side_effect": KeyboardInterrupt()})


if __name__ == "__main__":
    unittest.main()
