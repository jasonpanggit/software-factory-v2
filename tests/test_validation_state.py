"""Offline tests for nominated-validation approval and recovery state."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _validation_state import ValidationError, begin, finish, locked_run, new_run, propose, save_run
from _config import nominated_policy


class ValidationStateTests(unittest.TestCase):
    def setUp(self):
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.context = {"job": "001-example", "head": "a" * 40}
        self.pending = propose(self.run, "publish", "failing-check", self.context)
        self.approval = {"approved": True, "action_id": self.pending["id"],
                         "digest": self.pending["digest"]}

    def test_requires_matching_approval_and_unchanged_inputs(self):
        for change in ({"approved": False}, {"action_id": "other"}, {"digest": "other"}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                begin(self.run, {**self.approval, **change}, self.context)
        with self.assertRaisesRegex(ValidationError, "inputs changed"):
            begin(self.run, self.approval, {**self.context, "head": "b" * 40})
        self.assertEqual(self.run["pending"], self.pending)

    def test_interrupted_action_is_not_replayed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.json"
            save_run(path, self.run)
            with locked_run(path) as run:
                begin(run, self.approval, self.context)
                save_run(path, run)
            with locked_run(path) as run:
                self.assertEqual(run["status"], "RUNNING")
                with self.assertRaisesRegex(ValidationError, "interrupted"):
                    begin(run, self.approval, self.context)
                with self.assertRaisesRegex(ValidationError, "interrupted"):
                    propose(run, "publish", "failing-check", self.context)

    def test_completed_action_cannot_be_reused(self):
        begin(self.run, self.approval, self.context)
        finish(self.run, "confirmed")
        with self.assertRaises(ValidationError):
            begin(self.run, self.approval, self.context)
        next_action = propose(self.run, "publish", "failing-check", self.context)
        self.assertNotEqual(next_action["id"], self.pending["id"])
        with self.assertRaises(ValidationError):
            begin(self.run, self.approval, self.context)

    def test_tampered_pending_action_is_rejected(self):
        self.run["pending"] = copy.deepcopy(self.pending)
        self.run["pending"]["context"]["head"] = "b" * 40
        with self.assertRaisesRegex(ValidationError, "modified"):
            begin(self.run, self.approval, self.run["pending"]["context"])

    def test_run_identity_cannot_change_after_authorization(self):
        for field, changed in (("model", "different"), ("base", "other"),
                               ("issue", 8), ("scenario", "success"),
                               ("check", {"name": "other", "app_id": 42})):
            altered = copy.deepcopy(self.run)
            altered[field] = changed
            with self.subTest(field=field), self.assertRaisesRegex(ValidationError, "identity changed"):
                begin(altered, self.approval, self.context)

    def test_pending_action_preserves_original_context(self):
        self.context["head"] = "b" * 40
        self.assertEqual(self.pending["context"]["head"], "a" * 40)
        with self.assertRaisesRegex(ValidationError, "inputs changed"):
            begin(self.run, self.approval, self.context)

    def test_role_policy_change_invalidates_a_pending_role_approval(self):
        policy = nominated_policy({"single_issue_model": "fake-base"})
        policy["roles"]["builder"] = "fake-builder"
        run = new_run("example/sandbox", "operator", 7, policy, "main",
                      {"name": "required", "app_id": 42})
        pending = propose(run, "builder", "success", self.context)
        approval = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}
        run["scenario"] = "success"
        changed = copy.deepcopy(run)
        changed["model_policy"]["roles"]["reviewer-code"] = "fake-different-reviewer"
        with self.assertRaisesRegex(ValidationError, "identity changed"):
            begin(changed, approval, self.context)
        self.assertEqual(begin(run, approval, self.context)["model_policy"], policy)

    def test_uncertain_operation_remains_blocked(self):
        begin(self.run, self.approval, self.context)
        finish(self.run, "uncertain", blocker="inspect remote state")
        self.assertEqual((self.run["status"], self.run["blocker"]),
                         ("BLOCKED", "inspect remote state"))
        self.assertEqual(self.run["history"][0]["outcome"], "uncertain")
        with self.assertRaisesRegex(ValidationError, "blocked"):
            propose(self.run, "publish", "failing-check", self.context)

    def test_refuses_symlink_run_record(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target.json"
            target.write_text(json.dumps(self.run))
            link = Path(directory) / "run.json"
            link.symlink_to(target)
            with self.assertRaises(ValidationError):
                save_run(link, self.run)
            with self.assertRaises(ValidationError), locked_run(link):
                pass

    def test_refuses_world_readable_run_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.json"
            save_run(path, self.run)
            path.chmod(0o644)
            with self.assertRaisesRegex(ValidationError, "owner-only"), locked_run(path):
                pass


if __name__ == "__main__":
    unittest.main()
