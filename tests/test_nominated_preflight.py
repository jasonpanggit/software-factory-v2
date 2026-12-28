"""Mocked preflight checks; no authentication or network is performed."""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_preflight import preflight
from _config import nominated_policy
from _validation_state import ValidationError, new_run


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.repo = "jasonpanggit/software-factory-v2-sandbox"
        self.run = new_run(self.repo, "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.sha = "a" * 40
        self.issue = {"number": 7, "state": "open", "title": "Feature", "body": "Details",
                      "html_url": f"https://github.com/{self.repo}/issues/7"}
        self.policy = {"required_status_checks": {"checks": [{"context": "required", "app_id": 42}]},
                       "enforce_admins": {"enabled": True}}
        self.config = {"single_issue_model": "gpt-6-luna", "base_branch": "main",
                       "single_issue_check": self.run["check"]}

    def perform(self, issue=None, policy=None, sha=None):
        issue = self.issue if issue is None else issue
        policy = self.policy if policy is None else policy
        sha = self.sha if sha is None else sha
        replies = iter([("issue", json.dumps(issue)), ("protection", json.dumps(policy)),
                        ("base", f"{sha}\trefs/heads/main")])

        def invoke(root, label, args):
            expected, reply = next(replies)
            self.assertEqual(label, expected)
            self.assertIn("--heads" if label == "base" else "GET", args)
            return reply

        with patch("_nominated_preflight.checkout_context", return_value={"tracked_base": self.sha}), \
                patch("_nominated_preflight.load_config", return_value=self.config):
            preflight(ROOT, self.run, invoke)

    def test_records_eligible_issue_and_exact_baseline(self):
        self.perform()
        self.assertEqual(self.run["preflight"]["base"], self.sha)
        self.assertEqual(self.run["preflight"]["check"]["app_id"], 42)

    def test_new_mapping_applies_before_job_creation_but_not_after(self):
        policy = nominated_policy(self.config)
        policy["roles"]["builder"] = "fake-builder"
        self.config["nominated_models"] = dict(policy["roles"])
        self.run = new_run(self.repo, "operator", 7, policy, "main", self.config["single_issue_check"])
        self.perform()
        original = self.run["preflight"]
        self.config["nominated_models"]["builder"] = "fake-future-builder"
        with self.assertRaisesRegex(ValidationError, "model policy changed"):
            self.perform()
        self.run["scenarios"]["failing-check"]["job"] = "001-fake-job"
        self.perform()
        self.assertEqual(self.run["preflight"], original)

    def test_closed_issue_stale_base_and_wrong_policy_are_rejected(self):
        for issue in ({**self.issue, "state": "closed"}, {**self.issue, "body": ""},
                      {**self.issue, "pull_request": {"url": "x"}}):
            with self.subTest(issue=issue), self.assertRaises(ValidationError):
                self.perform(issue=issue)
        with self.assertRaisesRegex(ValidationError, "base"):
            self.perform(sha="b" * 40)
        policy = copy.deepcopy(self.policy)
        policy["required_status_checks"]["checks"][0]["app_id"] = 43
        with self.assertRaisesRegex(ValidationError, "required check"):
            self.perform(policy=policy)


if __name__ == "__main__":
    unittest.main()
