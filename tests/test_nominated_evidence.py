"""Offline evidence-predicate tests; no GitHub requests are made."""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_evidence import (ConfirmedMismatch, sample_check_pages, verify_failed_attempt,
                                 verify_successful_attempt)
from _nominated_remote import verify_failure, verify_success
from _validation_state import ValidationError, new_run


class FirstAttemptEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.head, self.base = "a" * 40, "b" * 40
        self.job = {"id": "001-test", "pr": 9, "branch": "factory/001-test",
                    "candidate": {"head": self.head, "base": self.base, "publication": "confirmed"}}
        self.pr = {"number": 9, "state": "OPEN", "headRefOid": self.head,
                   "headRefName": "factory/001-test", "baseRefName": "main",
                   "isCrossRepository": False}
        self.pages = [{"total_count": 1, "check_runs": [
            {"name": "required", "head_sha": self.head, "app": {"id": 42},
             "status": "completed", "conclusion": "failure"}]}]

    def verify(self, job=None, pull=None, pages=None, base=None):
        return verify_failed_attempt(self.run, job or self.job, pull or self.pr,
                                     self.pages if pages is None else pages,
                                     self.base if base is None else base)

    def test_exact_failing_head(self):
        self.assertEqual(self.verify()["remote_check"], "FAIL")

    def test_poll_only_waits_for_absent_or_exact_nonterminal_check(self):
        item = self.pages[0]["check_runs"][0]

        def sample(*runs):
            return sample_check_pages([{"total_count": len(runs), "check_runs": list(runs)}],
                                      self.head, self.run["check"])

        self.assertEqual(sample(), "PENDING")
        self.assertEqual(sample({**item, "status": "queued", "conclusion": None}), "PENDING")
        self.assertEqual(sample(item), "FAIL")
        self.assertEqual(sample({**item, "conclusion": "success"}), "PASS")
        for runs in ((item, item), ({**item, "name": None},), ({**item, "head_sha": "f" * 40},),
                     ({**item, "app": {"id": 43}},), ({**item, "conclusion": "cancelled"},)):
            with self.subTest(runs=runs), self.assertRaises(ValidationError):
                sample(*runs)

    def verify_remote_failure(self, root):
        outputs = iter((json.dumps(self.pr), json.dumps(self.pages),
                        f"{self.base}\trefs/heads/main"))
        with patch("_nominated_remote.current_job", return_value=self.job):
            verify_failure(root, self.run, lambda *_: next(outputs))
        return self.run["scenarios"]["failing-check"]

    def test_only_complete_bound_opposite_evidence_is_contradictory(self):
        check = self.pages[0]["check_runs"][0]
        check.update(status="in_progress", conclusion="success")
        with self.assertRaises(ValidationError) as error:
            self.verify_remote_failure(ROOT)
        self.assertNotIsInstance(error.exception, ConfirmedMismatch)
        row = self.run["scenarios"]["failing-check"]
        self.assertEqual(row["result"], "UNKNOWN")
        check["status"] = "completed"
        with self.assertRaises(ConfirmedMismatch):
            self.verify_remote_failure(ROOT)
        self.assertEqual((row["result"], row["contradiction"]["remote_check"]), ("FAIL", "PASS"))
        self.assertEqual(self.run["presentation"]["blocker_code"], "verified-contradiction")

    def test_local_gate_projection_requires_exact_header_and_committed_history(self):
        self.job["round"] = 1
        context = {"job": self.job["id"], "head": self.head}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "factory" / "jobs" / self.job["id"] / "round-1"
            folder.mkdir(parents=True)
            checks = folder / "checks.md"
            content = f"GATE: PASS\nCOMMIT: {self.head}\n"
            checks.write_text(content)
            self.run["active"] = {"context": {**context, "job_evidence": {
                "round-1/checks.md": hashlib.sha256(content.encode()).hexdigest()}}}
            row = self.verify_remote_failure(root)
            self.assertIsNone(row["verified"]["local_gate"])
            self.run["history"].append({"scenario": "failing-check", "operation": "committed-gate",
                                        "outcome": "confirmed", "context": context})
            self.assertEqual(self.verify_remote_failure(root)["verified"]["local_gate"], "PASS")
            checks.write_text(f"GATE: PASS\nCOMMIT: {'c' * 40}\n")
            self.assertIsNone(self.verify_remote_failure(root)["verified"]["local_gate"])
            self.assertEqual(row["evidence"], self.verify())

    def test_changed_heads_base_or_pr_state_cannot_pass(self):
        for field, value in (("headRefOid", "c" * 40), ("headRefName", "other"),
                             ("baseRefName", "other"), ("state", "MERGED"),
                             ("isCrossRepository", True), ("number", 10)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.verify(pull={**self.pr, field: value})
        with self.assertRaisesRegex(ValidationError, "base changed"):
            self.verify(base="c" * 40)

    def test_wrong_pending_missing_or_duplicated_checks_cannot_pass(self):
        for field, value in (("name", "other"), ("head_sha", "c" * 40),
                             ("app", {"id": 43}), ("status", "in_progress"),
                             ("conclusion", "success"), ("app", "invalid")):
            pages = copy.deepcopy(self.pages)
            pages[0]["check_runs"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                self.verify(pages=pages)
        with self.assertRaises(ValidationError):
            self.verify(pages=[])
        pages = copy.deepcopy(self.pages)
        pages[0]["total_count"] = 2
        with self.assertRaisesRegex(ValidationError, "incomplete"):
            self.verify(pages=pages)
        pages[0]["check_runs"].append(copy.deepcopy(pages[0]["check_runs"][0]))
        with self.assertRaises(ValidationError):
            self.verify(pages=pages)

    def test_retry_requires_unchanged_review_and_confirmed_exact_head_merge(self):
        first = self.verify()
        self.run["scenarios"]["failing-check"]["evidence"] = first
        head = "c" * 40
        retry = {"id": "002-test", "retry_of": self.job["id"], "pr": 10,
                 "branch": "factory/002-test", "round": 1, "stage": "merged",
                 "remote_gate": "PASS", "candidate": {
                     "head": head, "base": self.base, "publication": "confirmed",
                     "merge": "confirmed"}}
        pr = {**self.pr, "number": 10, "state": "MERGED", "headRefOid": head,
              "headRefName": retry["branch"]}
        pages = copy.deepcopy(self.pages)
        pages[0]["check_runs"][0].update(head_sha=head, conclusion="success")
        reports = {"decision.md": f"APPROVE\nCOMMIT: {head}\n",
                   "round-1/checks.md": f"GATE: PASS\nCOMMIT: {head}\n",
                   "round-1/review-code.md": f"VERDICT: PASS\nCOMMIT: {head}\n"}
        files = {path: hashlib.sha256(text.encode()).hexdigest() for path, text in reports.items()}
        context = {"job": retry["id"], "head": head, "git_head": head,
                   "git_base": self.base, "job_evidence": files}
        self.run["history"] = [
            {"id": role, "scenario": "success", "operation": role, "outcome": "confirmed",
             "model": self.run["model"], "context": context}
            for role in ("builder", "reviewer-code", "approver", "merge")
        ]

        def verify():
            return verify_successful_attempt(self.run, retry, pr, pages, self.job,
                                             self.pr, self.pages, files, reports)

        self.assertEqual(verify()["pr_state"], "MERGED")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "factory" / "jobs" / retry["id"]
            (folder / "round-1").mkdir(parents=True)
            for name, content in reports.items():
                (folder / name).write_text(content)
            self.run["scenario"] = "success"
            outputs = iter(map(json.dumps, (pr, pages, self.pr, self.pages)))
            with patch("_nominated_remote.current_job", side_effect=(retry, self.job)), \
                 patch("_nominated_remote.context", return_value=context):
                verify_success(root, self.run, lambda *_: next(outputs))
        self.assertEqual(self.run["scenarios"]["success"]["verified"],
                         {"local_gate": "PASS", "review": "PASS", "decision": "APPROVE",
                          "merge": "confirmed", "first_unchanged": first})
        self.assertEqual(self.run["scenarios"]["failing-check"]["evidence"], first)
        self.pr["state"] = "MERGED"
        with self.assertRaises(ConfirmedMismatch):
            verify()
        self.pr["state"] = "OPEN"
        reports["decision.md"] = f"ESCALATE\nCOMMIT: {head}\n"
        with self.assertRaises(ValidationError):
            verify()
        reports["decision.md"] = f"APPROVE\nCOMMIT: {head}\n"
        self.run["history"] = [item for item in self.run["history"]
                               if item["operation"] != "reviewer-code"]
        with self.assertRaisesRegex(ValidationError, "reviewer-code"):
            verify()


if __name__ == "__main__":
    unittest.main()
