"""Offline tests for conservative nominated invocation usage accounting."""

import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_usage import report_usage
from _validation_state import ValidationError, new_run


class NominatedUsageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.run["scenarios"]["failing-check"]["job"] = "001-test"
        self.run["scenarios"]["success"]["job"] = "002-test"
        for job in ("001-test", "002-test"):
            (self.root / "factory" / "jobs" / job).mkdir(parents=True)

    def record(self, job, number, status, value, invocation_id=None):
        directory = self.root / "factory" / "jobs" / job / "usage"
        directory.mkdir(parents=True, exist_ok=True)
        metadata = {"id": invocation_id or str(uuid.uuid4()), "model": self.run["model"],
                    "role": "builder", "status": status}
        (directory / f"{number}.meta.json").write_text(json.dumps(metadata))
        if value is not None:
            data = {"currentModel": self.run["model"], "totalNanoAiu": value,
                    "modelMetrics": {self.run["model"]: {"totalNanoAiu": value}}}
            (directory / f"{number}.json").write_text(json.dumps(data))
        return metadata["id"]

    def test_partial_usage_includes_failed_and_unmeasured_invocations(self):
        self.record("001-test", "1", "complete", 100)
        self.record("002-test", "2", "failed", None)
        report = report_usage(self.root, self.run)
        self.assertEqual((report["status"], report["nano_credits"], report["invocation_count"]),
                         ("partial", 100, 2))
        self.assertIn("not an invoice", report["units"])

    def test_duplicate_invocations_are_rejected_not_double_counted(self):
        identifier = self.record("001-test", "1", "complete", 100)
        self.record("002-test", "2", "complete", 200, invocation_id=identifier)
        with self.assertRaisesRegex(ValidationError, "duplicate"):
            report_usage(self.root, self.run)

    def test_running_model_action_has_partial_invocation_count(self):
        self.run["active"] = {"operation": "builder"}
        report = report_usage(self.root, self.run)
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["invocation_count_status"], "partial")

    def test_uncertain_model_action_keeps_known_usage_as_a_lower_bound(self):
        self.record("001-test", "1", "complete", 100)
        self.run["history"].append({"operation": "builder", "outcome": "uncertain"})
        report = report_usage(self.root, self.run)
        self.assertEqual((report["status"], report["invocation_count_status"]), ("partial", "partial"))
        self.assertEqual((report["nano_credits"], report["invocation_count"]), (100, 1))


if __name__ == "__main__":
    unittest.main()
