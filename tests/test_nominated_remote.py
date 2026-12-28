"""Mocked remote reads for nominated scenario verification."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_remote import verify_failure
from _validation_state import ValidationError, new_run


class RemoteEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.head, self.base = "a" * 40, "b" * 40
        self.job = {"id": "001-test", "pr": 9, "branch": "factory/001-test",
                    "candidate": {"head": self.head, "base": self.base, "publication": "confirmed"}}
        self.pr = {"number": 9, "state": "OPEN", "headRefOid": self.head,
                   "headRefName": self.job["branch"], "baseRefName": "main",
                   "isCrossRepository": False}
        self.pages = [{"total_count": 1, "check_runs": [
            {"name": "required", "head_sha": self.head, "app": {"id": 42},
             "status": "completed", "conclusion": "failure"}]}]

    def test_reads_exact_repo_head_check_and_base(self):
        commands = []

        def fake(root, args):
            commands.append(args)
            if args[:2] == ["gh", "pr"]:
                return json.dumps(self.pr)
            if args[:2] == ["gh", "api"]:
                return json.dumps(self.pages)
            return f"{self.base}\trefs/heads/main\n"

        with patch("_nominated_remote.current_job", return_value=self.job):
            verify_failure(ROOT, self.run, fake)
        self.assertEqual(self.run["scenarios"]["failing-check"]["result"], "PASS")
        self.assertIn("example/sandbox", commands[0])
        self.assertIn(self.head, commands[1][-1])

    def test_base_drift_never_passes(self):
        outputs = iter([json.dumps(self.pr), json.dumps(self.pages), f"{'c' * 40}\trefs/heads/main"])
        with patch("_nominated_remote.current_job", return_value=self.job):
            with self.assertRaisesRegex(ValidationError, "base changed"):
                verify_failure(ROOT, self.run, lambda *_: next(outputs))
        self.assertEqual(self.run["scenarios"]["failing-check"]["result"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
