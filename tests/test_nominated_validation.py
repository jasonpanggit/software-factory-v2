"""Offline tests for nominated-validation factory operation definitions."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_validation import (check_dispatch_parity, checkout_context, child_approval,
                                    controller_names, current_job, factory_operation, next_operation)
from _proof_cli import TOKEN_NAMES
from _validation_state import ValidationError, new_run


class NominatedValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / "factory" / "jobs" / "001-test"
        self.folder.mkdir(parents=True)
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.run.update(scenario="failing-check", cursor=8)
        self.run["scenarios"]["failing-check"]["job"] = "001-test"
        self.job = {
            "id": "001-test", "pipeline": "nominated", "issue": 7,
            "issue_url": "https://github.com/example/sandbox/issues/7",
            "branch": "factory/001-test", "pr": 9,
            "candidate": {"head": "a" * 40}, "worktree": str(self.root / ".worktrees" / "001-test"),
        }
        self.write_job()

    def write_job(self):
        (self.folder / "job.json").write_text(json.dumps(self.job))

    def test_runner_skips_only_a_ready_builder(self):
        report = self.folder / "build.md"
        report.write_text("STATUS: READY\n")
        self.assertEqual(next_operation(self.root, self.run), "skip-runner-check")
        report.write_text("STATUS: BLOCKED\n")
        self.assertEqual(next_operation(self.root, self.run), "runner-before")
        report.write_text("STATUS: UNKNOWN\n")
        with self.assertRaises(ValidationError):
            next_operation(self.root, self.run)

    def test_role_needs_its_specific_write_permission(self):
        invoke = Mock()
        with self.assertRaisesRegex(ValidationError, "model invocation"):
            factory_operation(self.root, self.run, "builder", {"build_write": True}, invoke)
        with self.assertRaisesRegex(ValidationError, "build_write"):
            factory_operation(self.root, self.run, "builder",
                              {"model_calls": True, "intake_write": True}, invoke)
        invoke.assert_not_called()
        child = child_approval(self.run, self.job, "builder",
                               {"model_calls": True, "build_write": True})
        self.assertEqual((child["model"], child["model_calls"], child["build_write"]),
                         ("gpt-6-luna", True, True))
        self.assertNotIn("intake_write", child)

    def test_role_refuses_dispatch_without_shell_and_mcp_secret_protection(self):
        approval = {"model_calls": True, "build_write": True}
        invoke = Mock(return_value=(0, json.dumps(["copilot", "--model", "gpt-6-luna"])))
        with self.assertRaisesRegex(ValidationError, "protect"):
            factory_operation(self.root, self.run, "builder", approval, invoke)
        self.assertEqual(invoke.call_count, 1)

    def test_role_passes_only_its_explicit_approval_to_protected_dispatch(self):
        approval = {"model_calls": True, "build_write": True}
        calls = []

        def fake(root, args):
            calls.append(args)
            if "--print" in args:
                return 0, json.dumps([f"--secret-env-vars={','.join(TOKEN_NAMES)}"])
            self.assertEqual(args[-2], "--authorization")
            child = json.loads(Path(args[-1]).read_text())
            self.assertTrue(child["model_calls"] and child["build_write"])
            self.assertNotIn("spec_write", child)
            return 0, ""

        factory_operation(self.root, self.run, "builder", approval, fake)
        self.assertEqual(len(calls), 2)

    def test_runner_requires_explicit_attestation_and_exact_inputs(self):
        with self.assertRaisesRegex(ValidationError, "checks-only"):
            child_approval(self.run, self.job, "runner-before",
                           {"action_id": "1" * 32, "runner_checks": True}, {"head": "abc"})
        child = child_approval(self.run, self.job, "runner-before",
                               {"action_id": "1" * 32, "runner_checks": True,
                                "blocked_checks_only": True}, {"head": "abc"})
        self.assertEqual(child["inputs"], {"head": "abc"})
        self.assertEqual(child["authorization_id"], "1" * 32)

    def test_runner_refuses_inputs_changed_after_pending_action(self):
        approval = {"action_id": "1" * 32, "runner_checks": True, "blocked_checks_only": True}
        self.run["active"] = {"context": {"runner_inputs": {"head": "old"}}}
        invoke = Mock(return_value=(0, json.dumps({"head": "new"})))
        with self.assertRaisesRegex(ValidationError, "changed after approval"):
            factory_operation(self.root, self.run, "runner-before", approval, invoke)
        self.assertEqual(invoke.call_count, 1)

    def test_marker_publication_and_merge_need_separate_flags(self):
        for operation, approval in (("inject-marker", {}), ("publish", {}), ("merge", {"merge": True})):
            with self.subTest(operation=operation), self.assertRaises(ValidationError):
                child_approval(self.run, self.job, operation, approval)
        merge = child_approval(self.run, self.job, "merge", {"merge": True, "ready": True})
        self.assertEqual((merge["pr"], merge["head"]), (9, "a" * 40))

    def test_first_remote_failure_must_be_freshly_recorded(self):
        self.job["remote_gate"] = "FAIL"
        self.write_job()
        invoke = Mock(return_value=(1, ""))
        with self.assertRaisesRegex(ValidationError, "prior failed check"):
            factory_operation(self.root, self.run, "remote-check", {}, invoke)
        invoke.assert_not_called()

    def test_invalid_operation_cannot_invoke_a_command(self):
        invoke = Mock()
        with self.assertRaisesRegex(ValidationError, "unsupported"):
            factory_operation(self.root, self.run, "arbitrary", {}, invoke)
        invoke.assert_not_called()

    def test_job_record_symlink_is_refused(self):
        record = self.folder / "job.json"
        target = self.root / "other.json"
        record.rename(target)
        record.symlink_to(target)
        with self.assertRaisesRegex(ValidationError, "symlink"):
            current_job(self.root, self.run)

    def test_checkout_identity_and_locally_recorded_base_are_bound(self):
        def result(value):
            return subprocess.CompletedProcess([], 0, stdout=value)

        with patch("_nominated_validation.subprocess.run", side_effect=[
                result(str(self.root)), result("https://github.com/example/sandbox.git"),
                result("b" * 40)]):
            recorded = checkout_context(self.root, self.run)
        self.assertEqual((recorded["repository"], recorded["tracked_base"]),
                         ("example/sandbox", "b" * 40))
        with patch("_nominated_validation.subprocess.run", side_effect=[
                result(str(self.root)), result("https://github.com/example/other.git")]):
            with self.assertRaisesRegex(ValidationError, "origin"):
                checkout_context(self.root, self.run)

    def test_dispatch_parity_covers_all_controller_inputs(self):
        run = {**self.run, "version": 3, "grant": {"hook_mode": "local-risk"}}
        controller = self.root / "controller"
        target = self.root / "checkout"
        source_bin = controller / "factory" / "bin"
        target_bin = target / "factory" / "bin"
        for directory in (source_bin, target_bin, controller / "tests", target / "tests"):
            directory.mkdir(parents=True)
        paths = [(Path("factory/bin") / name) for name in controller_names(run)]
        paths += [Path("tests/nominated_validation.py"), Path("factory/dashboard.html")]
        for relative in paths:
            (controller / relative).write_text(f"fixture {relative}")
            (target / relative).write_text(f"fixture {relative}")
        with patch("_nominated_validation.__file__", str(source_bin / "_nominated_validation.py")):
            check_dispatch_parity(target, run)
            for relative in paths:
                path = target / relative
                original = path.read_text()
                with self.subTest(path=str(relative)):
                    path.write_text("changed")
                    with self.assertRaisesRegex(ValidationError, "do not match"):
                        check_dispatch_parity(target, run)
                    path.unlink()
                    with self.assertRaisesRegex(ValidationError, "unavailable"):
                        check_dispatch_parity(target, run)
                    path.write_text(original)
            path = target / "factory" / "bin" / "_nominated_runner.py"
            original = path.read_bytes()
            source = controller / "factory" / "bin" / "_nominated_runner.py"
            source.write_bytes(b"fixture\n")
            path.write_bytes(b"fixture\r\n")
            with self.assertRaisesRegex(ValidationError, "do not match"):
                check_dispatch_parity(target, run)
            source.write_bytes(original)
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(ValidationError, "do not match"):
                check_dispatch_parity(target, run)
            path.unlink()
            path.symlink_to(controller / "factory" / "bin" / "_nominated_runner.py")
            with self.assertRaisesRegex(ValidationError, "unavailable"):
                check_dispatch_parity(target, run)
            path.unlink()
            path.write_bytes(original)
            entry = target / "tests" / "nominated_validation.py"
            entry.unlink()
            (target / "tests").rmdir()
            (target / "tests").symlink_to(controller / "tests", target_is_directory=True)
            with self.assertRaisesRegex(ValidationError, "unavailable"):
                check_dispatch_parity(target, run)


if __name__ == "__main__":
    unittest.main()
