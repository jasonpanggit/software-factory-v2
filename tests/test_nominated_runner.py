"""Offline tests for the nominated-validation execution boundary."""

import json
import hashlib
import io
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextvars import Context
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import controller_fixtures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_evidence import ConfirmedMismatch
from _intake_admission import REVISION
from _nominated_grant import (ACCEPTED_HOOK_LAUNCHES, GRANTED, LOCAL_RISK_EFFECTS, LOCAL_RISK_LAUNCHES,
                              ROLE_FLAGS, STEPS,
                              attach_scope, claim_scope, load_scope, read_scope)
from _nominated_git_guard import check as guarded_git, child_environment, scope as git_guard_scope
from _nominated_preflight import SANDBOX
from _nominated_runner import (_local_risk_worktree, _ordinary_check, _require_no_git_hooks,
                               _scoped_reader, check_launch_boundary, drive, execute, reserve_launch,
                               UncertainAction)
from _nominated_validation import ACCEPTED_STEPS, ORDINARY_STEPS, controller_names
from _proof import evidence_digest
from _proof_cli import TOKEN_NAMES
from _validation_report import checkpoint_verdict, render_report, verdicts
from _validation_state import (ACCEPTED_HOOKS, ORDINARY, PreDispatchRefused, ValidationError, model_binding, new_run,
                               begin, propose, read_run, run_policy, save_run)
import nominated_validation as nominated_cli


class ApprovalSourceOfflineTests(unittest.TestCase):
    FIFO_HELPER = """
import sys
from unittest.mock import patch
sys.path[:0] = sys.argv[1:3]
from nominated_validation import read_approval
from _validation_state import ValidationError
with patch("socket.socket.connect", side_effect=AssertionError("network blocked")), \\
     patch("subprocess.Popen", side_effect=AssertionError("process blocked")):
    try:
        read_approval(sys.argv[3])
    except ValidationError as error:
        sys.exit(0 if str(error) == "approval must be an owner-only regular file" else 2)
    sys.exit(1)
"""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def test_fifo_without_writer_is_rejected_without_hanging(self):
        fifo = self.directory / "approval-fifo"
        os.mkfifo(fifo, 0o600)
        result = subprocess.run(
            [sys.executable, "-B", "-c", self.FIFO_HELPER, str(ROOT / "tests"),
             str(ROOT / "factory" / "bin"), str(fifo)],
            capture_output=True, timeout=3, check=False)
        self.assertEqual(result.returncode, 0, "FIFO approval was not rejected")

    def test_private_regular_approval_is_accepted(self):
        approval = self.directory / "approval.json"
        approval.write_text('{"approved": true}')
        approval.chmod(0o600)
        self.assertEqual(nominated_cli.read_approval(approval), {"approved": True})

    def test_group_readable_approval_is_rejected(self):
        approval = self.directory / "approval.json"
        approval.write_text('{"approved": true}')
        approval.chmod(0o640)
        with self.assertRaises(ValidationError):
            nominated_cli.read_approval(approval)

    def test_symlink_approval_is_rejected(self):
        approval = self.directory / "approval.json"
        approval.write_text('{"approved": true}')
        approval.chmod(0o600)
        link = self.directory / "approval-link"
        link.symlink_to(approval)
        with self.assertRaises(ValidationError):
            nominated_cli.read_approval(link)

    def test_existing_symlinked_parent_behavior_is_preserved(self):
        parent = self.directory / "parent"
        parent.mkdir()
        approval = parent / "approval.json"
        approval.write_text('{"approved": true}')
        approval.chmod(0o600)
        link = self.directory / "parent-link"
        link.symlink_to(parent, target_is_directory=True)
        self.assertEqual(nominated_cli.read_approval(link / approval.name), {"approved": True})


class NominatedRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "run.json"
        run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                      {"name": "required", "app_id": 42})
        self.context = {"scenario": "failing-check", "operation": "candidate", "head": "a" * 40}
        pending = propose(run, "candidate", "failing-check", self.context)
        save_run(self.path, run)
        self.approval = {"approved": True, "action_id": pending["id"],
                         "digest": pending["digest"], "candidate": True}
        controller_fixtures.hold_controller(self, checkout=ROOT, repository="example/sandbox")

    def run_action(self, approval, callback, context=None):
        with patch("_nominated_runner.next_operation", return_value="candidate"):
            return execute(self.path, ROOT, approval, callback,
                           context_reader=lambda *_: context or self.context)

    def test_action_is_durably_started_before_callback(self):
        def action(*_):
            saved = json.loads(self.path.read_text())
            self.assertEqual(saved["status"], "RUNNING")
            self.assertEqual(saved["active"]["id"], self.approval["action_id"])
            self.assertIsNone(saved["pending"])

        result = self.run_action(self.approval, action)
        self.assertEqual(result["status"], "PAUSED")
        self.assertEqual(result["cursor"], 1)
        self.assertEqual(result["history"][-1]["outcome"], "confirmed")
        self.assertEqual(json.loads(self.path.read_text()), result)

    def test_rejects_wrong_approval_changed_input_and_missing_permission(self):
        callback = Mock()
        cases = [
            ({**self.approval, "digest": "wrong"}, self.context),
            ({**self.approval, "candidate": False}, self.context),
            (self.approval, {**self.context, "head": "b" * 40}),
        ]
        for approval, current in cases:
            with self.subTest(approval=approval, current=current), self.assertRaises(ValidationError):
                self.run_action(approval, callback, current)
        callback.assert_not_called()
        self.assertEqual(json.loads(self.path.read_text())["status"], "PAUSED")

    def test_failed_or_interrupted_action_cannot_replay(self):
        callback = Mock(side_effect=ValidationError("unconfirmed"))
        with self.assertRaisesRegex(ValidationError, "inspect before recovery"):
            self.run_action(self.approval, callback)
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["status"], "BLOCKED")
        self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_unexpected_exception_records_and_publishes_uncertainty(self):
        error = RuntimeError("fabricated sensitive detail")
        callback = Mock(side_effect=error)
        with patch("_nominated_runner._publish") as publish, \
             self.assertRaises(UncertainAction) as raised:
            self.run_action(self.approval, callback)
        self.assertIs(raised.exception.__cause__, error)
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["status"], "BLOCKED")
        self.assertIsNone(saved["active"])
        self.assertEqual(saved["history"][-1]["id"], self.approval["action_id"])
        self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
        self.assertNotIn("fabricated sensitive detail", saved["blocker"])
        self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
        publish.assert_called_once()
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_process_interruption_records_uncertainty_without_swallowing_signal(self):
        error = KeyboardInterrupt()
        callback = Mock(side_effect=error)
        with patch("_nominated_runner._publish") as publish, \
             self.assertRaises(KeyboardInterrupt) as raised:
            self.run_action(self.approval, callback)
        self.assertIs(raised.exception, error)
        saved = read_run(self.path)
        self.assertEqual(saved["status"], "BLOCKED")
        self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
        self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
        publish.assert_called_once()
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_failure_to_persist_uncertainty_is_not_reported_as_success(self):
        error = RuntimeError("fabricated effect failure")
        callback = Mock(side_effect=error)
        persisted = save_run
        writes = []
        def fail_second_write(path, run):
            writes.append(run["status"])
            if len(writes) == 2:
                raise OSError("fabricated persistence failure")
            return persisted(path, run)
        with patch("_nominated_runner.save_run", side_effect=fail_second_write), \
             patch("_nominated_runner._publish") as publish, \
             self.assertRaises(OSError) as raised:
            self.run_action(self.approval, callback)
        self.assertIs(raised.exception.__context__, error)
        self.assertEqual(writes, ["RUNNING", "BLOCKED"])
        saved = read_run(self.path)
        self.assertEqual(saved["status"], "RUNNING")
        self.assertEqual(saved["active"]["id"], self.approval["action_id"])
        publish.assert_not_called()
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_initial_save_failure_never_dispatches_the_action(self):
        callback = Mock()
        with patch("_nominated_runner.save_run", side_effect=OSError("fabricated persistence failure")), \
             patch("_nominated_runner._publish") as publish, \
             self.assertRaises(OSError):
            self.run_action(self.approval, callback)
        saved = read_run(self.path)
        self.assertEqual(saved["status"], "PAUSED")
        self.assertEqual(saved["pending"]["id"], self.approval["action_id"])
        callback.assert_not_called()
        publish.assert_not_called()

    def test_confirmation_save_failure_leaves_started_action_without_replay(self):
        callback = Mock()
        persisted = save_run
        writes = []
        def fail_second_write(path, run):
            writes.append(run["status"])
            if len(writes) == 2:
                raise OSError("fabricated persistence failure")
            return persisted(path, run)
        with patch("_nominated_runner.save_run", side_effect=fail_second_write), \
             patch("_nominated_runner._publish") as publish, \
             self.assertRaises(OSError):
            self.run_action(self.approval, callback)
        self.assertEqual(writes, ["RUNNING", "PAUSED"])
        saved = read_run(self.path)
        self.assertEqual(saved["status"], "RUNNING")
        self.assertEqual(saved["active"]["id"], self.approval["action_id"])
        publish.assert_not_called()
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_failure_to_publish_uncertainty_is_reported_with_original_cause(self):
        error = RuntimeError("fabricated effect failure")
        callback = Mock(side_effect=error)
        with patch("_nominated_runner._publish", side_effect=ValidationError("fabricated report failure")), \
             self.assertRaises(ValidationError) as raised:
            self.run_action(self.approval, callback)
        self.assertIs(raised.exception.__cause__, error)
        self.assertIn("fabricated report failure", str(raised.exception))
        saved = read_run(self.path)
        self.assertEqual(saved["status"], "BLOCKED")
        self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_report_callback_records_publish_failure_without_masking_uncertainty(self):
        error = RuntimeError("fabricated effect failure")
        callback = Mock(side_effect=error)
        report_error = Mock()
        with patch("_nominated_runner.next_operation", return_value="candidate"), \
             patch("_nominated_runner.report_usage", return_value=None), \
             patch("_nominated_runner.refresh_report", side_effect=OSError("fabricated report failure")), \
             self.assertRaises(UncertainAction) as raised:
            execute(self.path, ROOT, self.approval, callback, context_reader=lambda *_: self.context,
                    report_error=report_error)
        self.assertIs(raised.exception.__cause__, error)
        report_error.assert_called_once()
        saved = read_run(self.path)
        self.assertEqual(saved["status"], "BLOCKED")
        self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
        with self.assertRaises(ValidationError):
            self.run_action(self.approval, callback)
        callback.assert_called_once()

    def test_pilot_merge_reconciliation_preserves_exception_boundary(self):
        for cause, expected_calls in ((RuntimeError("fabricated"), 1),
                                      (ValidationError("fabricated"), 2)):
            with self.subTest(category=type(cause).__name__):
                run = {"version": 3, "mode": "pilot", "status": "PAUSED", "grant": {}}
                grant = {"merge_readback": True}
                error = UncertainAction("fabricated uncertainty")
                error.__cause__ = cause
                with patch("_nominated_runner.locked_run", return_value=nullcontext(run)), \
                     patch("_nominated_runner._check_path"), \
                     patch("_nominated_runner.read_scope", return_value=grant), \
                     patch("_nominated_runner._scoped_reader", return_value=Mock()), \
                     patch("_nominated_runner._reconcile_interrupted_merge", return_value=False) as reconcile, \
                     patch("_nominated_runner._prepare", return_value={"operation": "merge", "context": {}}), \
                     patch("_nominated_runner.next_operation", return_value="merge"), \
                     patch("_nominated_runner.check_slot"), \
                     patch("_nominated_runner.covers", return_value=True), \
                     patch("_nominated_runner._run_action", side_effect=error), \
                     self.assertRaises(UncertainAction) as raised:
                    drive(self.path, ROOT, Mock())
                self.assertIs(raised.exception, error)
                self.assertEqual(reconcile.call_count, expected_calls)

    def test_scenario_transition_requires_confirmed_evidence(self):
        run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                      {"name": "required", "app_id": 42})
        context = {"scenario": "failing-check", "operation": "verify-failure"}
        pending = propose(run, "verify-failure", "failing-check", context)
        save_run(self.path, run)
        approval = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}
        with patch("_nominated_runner.next_operation", return_value="verify-failure"):
            result = execute(self.path, ROOT, approval,
                             lambda root, state, operation, authority:
                             state["scenarios"]["failing-check"].update(result="PASS"),
                             context_reader=lambda *_: context)
        self.assertEqual((result["scenario"], result["cursor"]), ("success", 0))
        self.assertEqual(result["history"][-1]["scenario"], "failing-check")

    def test_ordinary_wait_reserves_only_bounded_samples_and_never_replays(self):
        policy = {"poll": {"reads": 2, "seconds": 3, "interval": 1}}
        for observations, stop, count in (
                (["PENDING", "PASS"], None, 2),
                (["PENDING", "PENDING"], PreDispatchRefused, 2),
                (["FAIL"], ConfirmedMismatch, 1),
                ([ValidationError("wrong head or app")], ValidationError, 1),
                ([KeyboardInterrupt()], KeyboardInterrupt, 1)):
            with self.subTest(observations=observations):
                run = {"active": {"id": "sample-action", "context": {"head": "a" * 40}},
                       "polling": {}, "check": {"name": "required", "app_id": 42},
                       "scenarios": {ORDINARY: {}}, "presentation": {}}
                sample_results = iter(observations)
                calls = []

                def sample(*_):
                    observed = json.loads(self.path.read_text())["polling"][ORDINARY]
                    calls.append(observed["reads"])
                    self.assertEqual(observed["state"], "started")
                    result = next(sample_results)
                    if isinstance(result, BaseException):
                        raise result
                    return result

                def wait():
                    _ordinary_check(self.path, ROOT, run, policy, sample, lambda: 1, lambda _: None)

                with patch("_nominated_runner.current_job", return_value={"pr": 21}):
                    if stop is None:
                        wait()
                    else:
                        with self.assertRaises(stop):
                            wait()
                    self.assertEqual(calls, list(range(1, count + 1)))
                    with self.assertRaisesRegex(ValidationError, "must not be replayed"):
                        wait()
                    self.assertEqual(len(calls), count)

    def test_ordinary_pending_wait_respects_deadline_without_another_read(self):
        run = {"active": {"id": "sample-action"}, "polling": {}}
        now = [0]
        sample = Mock(return_value="PENDING")

        def sleep(seconds):
            now[0] += seconds

        with self.assertRaises(PreDispatchRefused):
            _ordinary_check(self.path, ROOT, run, {"poll": {"reads": 6, "seconds": 2, "interval": 2}},
                            sample, lambda: now[0], sleep)
        sample.assert_called_once()
        self.assertEqual(run["polling"][ORDINARY]["state"], "PENDING")


class LocalRiskOfflineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.root = self.directory / "checkout"
        self.root.mkdir()
        self.state = self.directory / "run.json"
        self.grant_file = self.directory / "grant.json"
        self.gate_file = self.directory / "gate.json"
        self.risk_file = self.directory / "risk.json"
        self.run = new_run(SANDBOX, "fabricated-operator", 30, "fake-model", "main",
                           {"name": "required", "app_id": 42}, mode=ORDINARY)
        self.run["checkout"] = str(self.root)
        self.provider = {"name": "github-copilot", "manifests": ["/fake/hook.json"],
                         "hook_files": {"/fake/hook.json": "c" * 64}}
        self.inputs = {"factory_files": {}, "controller_files": {}, "entry_point": "a",
                       "dashboard_asset": "b"}
        self.grant = {"version": 1, "mode": ORDINARY, "hook_mode": "local-risk",
                      "run_id": self.run["id"], "host": "github.com", "state": str(self.state),
                      **{key: self.run[key] for key in
                         ("repository", "operator", "issue", "base", "check", "checkout")},
                      **model_binding(self.run), "base_sha": "a" * 40, "issue_digest": "b" * 64,
                      "read_only_decision": "readonly", "steps": {ORDINARY: list(ORDINARY_STEPS)},
                      "role_limits": {ORDINARY: 5}, "role_flags": ROLE_FLAGS,
                      "usage_nano_credits": 100, "provider": self.provider, "inputs": self.inputs,
                      "poll": {"reads": 1, "seconds": 1, "interval": 1},
                      "source_paths": ["fixture/arithmetic.py", "fixture/test_arithmetic.py"]}
        self.write_scope()
        controller_fixtures.hold_controller(self, checkout=self.root, repository=SANDBOX)

    @staticmethod
    def write_private(path, value):
        path.write_text(json.dumps(value))
        path.chmod(0o600)

    def write_scope(self):
        self.write_private(self.grant_file, self.grant)
        digest = hashlib.sha256(self.grant_file.read_bytes()).hexdigest()
        self.gate = {"gate": "B", "approved": True, "run_id": self.run["id"],
                     "operator": self.run["operator"], "grant_sha256": digest,
                     "read_only_decision": "readonly", "conditional_preflight_only": True}
        self.risk = {"approved": True, "run_id": self.run["id"], "grant_sha256": digest,
                     "operator": self.run["operator"], "checkout": self.run["checkout"],
                     "issue": self.run["issue"], "source_paths": self.grant["source_paths"],
                     "launches": list(LOCAL_RISK_LAUNCHES), "accepted_effects": list(LOCAL_RISK_EFFECTS)}
        self.write_private(self.gate_file, self.gate)
        self.write_private(self.risk_file, self.risk)

    def attach(self):
        attach_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        claim_scope(self.state, self.run)
        save_run(self.state, self.run)

    def context(self, root, run, operation):
        return {**self.inputs, "operation": operation, "checkout": {"tracked_base": "a" * 40}}

    def options(self):
        return {"context_reader": self.context, "read_provider": lambda *_: self.provider}

    def test_receipt_must_be_private_exact_and_unchanged(self):
        with self.assertRaises(ValidationError):
            load_scope(self.state, self.run, self.grant_file, self.gate_file)
        for field, value in (("approved", False), ("grant_sha256", "d" * 64),
                             ("issue", 31), ("source_paths", ["fixture/arithmetic.py"]),
                             ("launches", ["preflight"]), ("accepted_effects", [])):
            with self.subTest(field=field):
                self.write_private(self.risk_file, {**self.risk, field: value})
                with self.assertRaises(ValidationError):
                    load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        self.write_private(self.risk_file, self.risk)
        self.risk_file.chmod(0o644)
        with self.assertRaises(ValidationError):
            load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        self.risk_file.chmod(0o600)
        self.attach()
        self.write_private(self.risk_file, {**self.risk, "issue": 31})
        with self.assertRaises(ValidationError):
            read_scope(self.state, self.run)

    def test_conditional_entry_requires_the_exact_receipt_flag(self):
        for value in (None, False, 1, "true"):
            with self.subTest(value=value):
                gate = dict(self.gate)
                if value is None:
                    gate.pop("conditional_preflight_only")
                else:
                    gate["conditional_preflight_only"] = value
                self.write_private(self.gate_file, gate)
                with self.assertRaises(ValidationError):
                    load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)

    def test_pilot_cannot_opt_in_to_local_risk(self):
        pilot = new_run(SANDBOX, "fabricated-operator", 30, "fake-model", "main",
                        {"name": "required", "app_id": 42})
        pilot["checkout"] = str(self.root)
        with self.assertRaises(ValidationError):
            load_scope(self.state, pilot, self.grant_file, self.gate_file, self.risk_file)

    def test_local_risk_rejects_even_consistently_bound_nonfixture_paths(self):
        self.grant["source_paths"] = ["fixture/arithmetic.py", "fixture/other.py"]
        self.write_scope()
        with self.assertRaises(ValidationError):
            load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)

    def test_local_risk_rejects_other_issue_even_if_consistently_bound(self):
        self.run["issue"] = self.grant["issue"] = 31
        self.write_scope()
        with self.assertRaises(ValidationError):
            load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)

    def test_local_risk_rejects_usage_threshold_above_approved_limit(self):
        self.grant["usage_nano_credits"] = 70_000_000_001
        self.write_scope()
        with self.assertRaises(ValidationError):
            load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)

    def test_existing_ordinary_and_pilot_grants_keep_their_hook_behavior(self):
        provider = {"name": "github-copilot", "hook_files": {}}
        ordinary = {**self.grant, "provider": provider}
        del ordinary["hook_mode"]
        self.write_private(self.grant_file, ordinary)
        digest = hashlib.sha256(self.grant_file.read_bytes()).hexdigest()
        self.write_private(self.gate_file, {**self.gate, "grant_sha256": digest})
        loaded, _ = load_scope(self.state, self.run, self.grant_file, self.gate_file)
        self.assertNotIn("hook_mode", loaded)
        with patch("_nominated_runner._require_no_git_hooks") as git_guard, \
             patch("_nominated_runner.current_job", return_value=None):
            _scoped_reader(loaded, self.context, lambda *_: provider)(self.root, self.run, "preflight")
            git_guard.assert_called_once()
            with self.assertRaises(ValidationError):
                _scoped_reader(loaded, self.context, lambda *_: self.provider)(
                    self.root, self.run, "preflight")

        pilot = new_run(SANDBOX, "fabricated-operator", 30, "fake-model", "main",
                        {"name": "required", "app_id": 42})
        pilot["checkout"] = str(self.root)
        pilot_grant = {**ordinary, "run_id": pilot["id"], "provider": self.provider,
                       "steps": {scenario: [op for op in steps if op in GRANTED[scenario]]
                                 for scenario, steps in STEPS.items()},
                       "role_limits": {"failing-check": 3, "success": 5}}
        del pilot_grant["mode"]
        self.write_private(self.grant_file, pilot_grant)
        digest = hashlib.sha256(self.grant_file.read_bytes()).hexdigest()
        self.write_private(self.gate_file, {**self.gate, "run_id": pilot["id"], "grant_sha256": digest})
        loaded, _ = load_scope(self.state, pilot, self.grant_file, self.gate_file)
        with patch("_nominated_runner._require_no_git_hooks") as git_guard:
            _scoped_reader(loaded, self.context, lambda *_: self.provider)(self.root, pilot, "preflight")
            git_guard.assert_not_called()

    def test_no_hook_ordinary_unexpected_error_is_uncertain_without_replay(self):
        del self.grant["hook_mode"]
        self.provider = {"name": "github-copilot", "hook_files": {}}
        self.grant["provider"] = self.provider
        self.write_scope()
        attach_scope(self.state, self.run, self.grant_file, self.gate_file)
        claim_scope(self.state, self.run)
        save_run(self.state, self.run)
        error = RuntimeError("fabricated preflight failure")
        callback = Mock(side_effect=error)
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            with self.assertRaises(UncertainAction) as raised:
                drive(self.state, self.root, callback, **self.options())
            self.assertIs(raised.exception.__cause__, error)
            saved = read_run(self.state)
            self.assertEqual(saved["status"], "BLOCKED")
            self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
            self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
            drive(self.state, self.root, callback, **self.options())
        callback.assert_called_once()

    def test_git_guard_refuses_monitors_and_active_hooks(self):
        hooks = self.directory / "hooks"
        hooks.mkdir()
        monitor = [b"false"]
        def fake_git(_root, *args, **_kwargs):
            if args[0] == "config":
                return SimpleNamespace(returncode=0, stdout=monitor[0])
            return SimpleNamespace(returncode=0, stdout=str(hooks).encode())
        with patch("_nominated_runner.git", fake_git):
            _require_no_git_hooks(self.root)
            monitor[0] = b"true"
            with self.assertRaises(ValidationError):
                _require_no_git_hooks(self.root)
            monitor[0] = b"false"
            hook = hooks / "pre-commit"
            hook.write_text("fabricated fixture")
            hook.chmod(0o700)
            with self.assertRaises(ValidationError):
                _require_no_git_hooks(self.root)

    def test_preflight_confirmation_does_not_authorize_job_creation(self):
        self.grant["target_job"] = "030-new"
        self.write_scope()
        original_context = self.context
        self.context = lambda root, run, operation: {
            **original_context(root, run, operation),
            **({"target_job": "030-new"} if operation == "create" else {}),
        }
        self.attach()
        def launch(_root, run, operation, _approval):
            if operation == "preflight":
                run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
            else:
                self.assertEqual(operation, "create")
        callback = Mock(side_effect=launch)
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            done = execute(self.state, self.root, receipt, callback, **self.options())
            self.assertEqual(done["launch_observations"][pending["id"]],
                             {"action_digest": pending["digest"], "worktree": "absent"})
            self.assertNotIn("worktree_observation", done["history"][-1])
            paused = drive(self.state, self.root, callback, **self.options())
            self.assertEqual(paused["pending"]["operation"], "create")
            callback.assert_called_once()
            create = paused["pending"]
            approval = {"approved": True, "action_id": create["id"], "digest": create["digest"]}
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, approval, callback, **self.options())
            callback.assert_called_once()
            approval["decisions"] = {"create_job": "create-decision"}
            done = execute(self.state, self.root, approval, callback, **self.options())
            self.assertEqual(done["history"][-1]["operation"], "create")
            self.assertEqual(done["history"][-1]["outcome"], "confirmed")
            self.assertEqual(done["history"][-1]["decisions"], {"create_job": "create-decision"})
            self.assertEqual(callback.call_count, 2)

    def test_conditional_entry_blocks_later_cursor_without_confirmed_preflight(self):
        self.attach()
        callback = Mock()
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            for operation in ("create", "route", "runner-before"):
                with self.subTest(operation=operation):
                    run = read_run(self.state)
                    run["cursor"] = ORDINARY_STEPS.index(operation)
                    run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
                    save_run(self.state, run)
                    with self.assertRaisesRegex(ValidationError, "confirmed preflight"):
                        drive(self.state, self.root, callback, **self.options())
                    self.assertEqual(read_run(self.state)["history"], [])
        callback.assert_not_called()

    def test_nested_role_boundary_rechecks_receipt_provider_action_and_exact_inputs(self):
        self.attach()
        folder = self.root / "factory" / "jobs" / "001-fake"
        folder.mkdir(parents=True)
        (folder / "job.json").write_text("fabricated job")
        job = {"id": "001-fake", "worktree": str(self.root / ".worktrees" / "001-fake"),
               "branch": "factory/fake", "round": 0}
        self.run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
        self.run["history"].append({"operation": "preflight", "outcome": "confirmed",
                                    "scenario": ORDINARY, "cursor": 0})
        self.run["cursor"] = ORDINARY_STEPS.index("intake")
        def fake_context(_root, _run, operation):
            records = {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in folder.rglob("*") if path.is_file()}
            return {**self.inputs, "operation": operation, "checkout": {"tracked_base": "a" * 40},
                    "job": job["id"], "branch": job["branch"],
                    "head": job.get("candidate", {}).get("head"), "job_evidence": records}
        with patch("_nominated_runner.current_job", return_value=job), \
             patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_runner._local_risk_worktree", return_value="absent"), \
             patch("_nominated_runner.context", side_effect=fake_context), \
             patch("_nominated_runner.provider_context", side_effect=lambda *_: self.provider):
            current = _scoped_reader(self.grant, fake_context, lambda *_: self.provider)(
                self.root, self.run, "intake")
            pending = propose(self.run, "intake", ORDINARY, current)
            human = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}
            action = begin(self.run, human, current)
            action["decisions"] = {"model_calls": "model-decision", "intake_write": "write-decision"}
            save_run(self.state, self.run)
            child = {"action_id": action["id"], "action_digest": action["digest"],
                     "decisions": dict(action["decisions"])}
            def boundary(stage, **kwargs):
                return check_launch_boundary(self.root, "intake", stage, job_id=job["id"],
                                             approval=child, **kwargs)
            with git_guard_scope(self.root, self.state, self.run):
                self.assertEqual(boundary("before-acp"), "absent")
                reserve_launch("intake", "acp")
                self.assertEqual(boundary("after-acp"), "absent")
                with self.assertRaises(ValidationError):
                    reserve_launch("intake", "acp")
                tampered = read_run(self.state)
                tampered["active"]["decisions"]["model_calls"] = "different-decision"
                save_run(self.state, tampered)
                with self.assertRaises(ValidationError):
                    boundary("after-acp")
                save_run(self.state, self.run)
                with patch("_nominated_runner.action_binding", return_value=(
                        self.state, "wrong", action["digest"])), self.assertRaises(ValidationError):
                    boundary("before-acp")
                self.write_private(self.risk_file, {**self.risk, "issue": 31})
                with self.assertRaises(ValidationError):
                    boundary("after-acp")
                self.write_private(self.risk_file, self.risk)
                self.provider = {**self.provider, "hook_files": {"/fake/hook.json": "d" * 64}}
                with self.assertRaises(ValidationError):
                    boundary("after-acp")
                self.provider = self.grant["provider"]
                usage = folder / "usage" / "123-intake-round-0.meta.json"
                usage.parent.mkdir()
                usage.write_text("fabricated controller metadata")
                digest = hashlib.sha256(usage.read_bytes()).hexdigest()
                local_writes = {"usage/123-intake-round-0.meta.json": digest}
                self.assertEqual(boundary("before-role", local_writes=local_writes), "absent")
                reserve_launch("intake", "role")
                (folder / "unexpected.json").write_text("fabricated drift")
                with self.assertRaises(ValidationError):
                    boundary("before-role", local_writes=local_writes)
                self.assertEqual(boundary("after-role"), "absent")
                original_branch = job["branch"]
                job["branch"] = "factory/other"
                with self.assertRaisesRegex(ValidationError, "assigned branch or head"):
                    boundary("after-role")
                job["branch"] = original_branch

    def dispatch_boundary_fixture(self, *, drift=None):
        self.attach()
        factory = self.root / "factory"
        folder = factory / "jobs" / "001-fake"
        folder.mkdir(parents=True)
        job = {"id": "001-fake", "pipeline": "nominated", "round": 0,
               "worktree": str(self.root / ".worktrees" / "001-fake"), "branch": "factory/fake"}
        (folder / "job.json").write_text(json.dumps(job))
        self.run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
        self.run["history"].append({"operation": "preflight", "outcome": "confirmed",
                                    "scenario": ORDINARY, "cursor": 0})
        self.run["cursor"] = ORDINARY_STEPS.index("intake")
        original_provider = self.provider
        worktree_ok = [True]
        def fake_worktree(*_args, **_kwargs):
            if not worktree_ok[0]:
                raise ValidationError("fabricated worktree drift")
            return "absent"
        def fake_context(_root, _run, operation):
            records = {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in folder.rglob("*") if path.is_file()}
            return {**self.inputs, "operation": operation, "checkout": {"tracked_base": "a" * 40},
                    "job": job["id"], "branch": job["branch"],
                    "head": job.get("candidate", {}).get("head"), "job_evidence": records}
        with patch("_nominated_runner.current_job", return_value=job), \
             patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_runner._local_risk_worktree", side_effect=fake_worktree), \
             patch("_nominated_runner.context", side_effect=fake_context), \
             patch("_nominated_runner.provider_context", side_effect=lambda *_: self.provider):
            current = _scoped_reader(self.grant, fake_context, lambda *_: self.provider)(
                self.root, self.run, "intake")
            pending = propose(self.run, "intake", ORDINARY, current)
            action = begin(self.run, {"approved": True, "action_id": pending["id"],
                                      "digest": pending["digest"]}, current)
            action["decisions"] = {"model_calls": "model-decision", "intake_write": "write-decision"}
            save_run(self.state, self.run)
            approval = {"action_id": action["id"], "action_digest": action["digest"],
                        "decisions": dict(action["decisions"])}
            argv = ["copilot", "--model", "fake-model", "--agent", "fake",
                    "--session-id", "fabricated-session", "--usage-output-file",
                    str(folder / "usage" / "123-intake-round-0.json"), "-p", "fabricated"]
            probe_calls = []
            def probe(*args, **_kwargs):
                self.assertNotIn("FACTORY_NOMINATED_ACTION_STATE", args[1])
                probe_calls.append("acp")
                if drift == "acceptance":
                    self.write_private(self.risk_file, {**self.risk, "issue": 31})
                elif drift == "provider":
                    self.provider = {**original_provider, "hook_files": {"/fake/hook.json": "d" * 64}}
                elif drift == "worktree":
                    worktree_ok[0] = False
                return True
            def model(command, **kwargs):
                self.assertNotIn("FACTORY_NOMINATED_ACTION_STATE", kwargs["env"])
                (folder / "intake.md").write_text("fabricated output")
                if drift == "after-role":
                    self.write_private(self.risk_file, {**self.risk, "issue": 31})
                return subprocess.CompletedProcess(command, 0)
            dispatch = runpy.run_path(str(ROOT / "factory" / "bin" / "dispatch"))
            replacements = {"REPO": self.root, "FACTORY": factory, "load_config": lambda *_: {},
                            "command": lambda *_: argv, "authorize_model_call": lambda *_: approval,
                            "check_nominated_profile": lambda *_: None, "acp_has_model": probe,
                            "model_observed": lambda *_: True, "guard_role_git": lambda *_: None}
            with patch.dict(os.environ, {"COPILOT_GITHUB_TOKEN": "fabricated"}, clear=True), \
                 git_guard_scope(self.root, self.state, self.run), \
                 patch.dict(dispatch["main"].__globals__, replacements), \
                 patch("sys.argv", ["dispatch", job["id"], "intake", "--authorization", "fake"]), \
                 patch("shutil.which", return_value="/fabricated/copilot"), \
                 patch("_nominated_runner.check_launch_boundary", wraps=check_launch_boundary) as boundary, \
                 patch("subprocess.run", side_effect=model) as launched:
                with self.assertRaises(SystemExit) as stopped:
                    dispatch["main"]()
                if drift is not None:
                    self.write_private(self.risk_file, self.risk)
                    self.provider = original_provider
                    worktree_ok[0] = True
                    with self.assertRaises(SystemExit):
                        dispatch["main"]()
            stages = [call.args[2] for call in boundary.call_args_list]
            if drift is not None:
                expected = (["before-acp", "after-acp", "before-role", "after-role", "before-acp"]
                            if drift == "after-role" else ["before-acp", "after-acp", "before-acp"])
                self.assertEqual(stages, expected)
                if drift == "after-role":
                    launched.assert_called_once()
                else:
                    launched.assert_not_called()
                self.assertEqual(probe_calls, ["acp"])
                self.assertEqual(read_run(self.state)["status"], "RUNNING")
            else:
                self.assertEqual(stopped.exception.code, 0)
                self.assertEqual(stages, ["before-acp", "after-acp", "before-role", "after-role"])
                launched.assert_called_once()

    def test_nested_role_launch_accepts_one_bound_role_receipt(self):
        self.dispatch_boundary_fixture()

    def test_nested_probe_acceptance_drift_stops_before_role_without_replay(self):
        self.dispatch_boundary_fixture(drift="acceptance")

    def test_nested_probe_provider_drift_stops_before_role_without_replay(self):
        self.dispatch_boundary_fixture(drift="provider")

    def test_nested_probe_worktree_drift_stops_before_role_without_replay(self):
        self.dispatch_boundary_fixture(drift="worktree")

    def test_role_acceptance_drift_is_unconfirmed_and_not_replayed(self):
        self.dispatch_boundary_fixture(drift="after-role")

    def test_scoped_role_runs_fake_dispatch_with_real_action_binding_and_no_replay(self):
        from _nominated_executor import _perform as perform
        self.attach()
        factory = self.root / "factory"
        for relative in ([Path("factory/bin") / name for name in controller_names(self.run)] +
                         [Path("tests/nominated_validation.py"), Path("factory/dashboard.html")]):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / relative).read_bytes())
        folder = factory / "jobs" / "001-fake"
        folder.mkdir(parents=True)
        job = {"id": "001-fake", "pipeline": "nominated", "issue": 30, "round": 0,
               "issue_url": f"https://github.com/{SANDBOX}/issues/30",
               "worktree": str(self.root / ".worktrees" / "001-fake"), "branch": "factory/fake",
               "model_policy": run_policy(self.run)}
        (folder / "job.json").write_text(json.dumps(job))
        self.run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
        self.run["history"].append({"operation": "preflight", "outcome": "confirmed",
                                    "scenario": ORDINARY, "cursor": 0})
        self.run["cursor"] = ORDINARY_STEPS.index("intake")
        save_run(self.state, self.run)
        def fake_context(_root, _run, operation):
            records = {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in folder.rglob("*") if path.is_file()}
            return {**self.inputs, "operation": operation, "checkout": {"tracked_base": "a" * 40},
                    "job": job["id"], "branch": job["branch"],
                    "head": job.get("candidate", {}).get("head"), "job_evidence": records}
        dispatch = runpy.run_path(str(ROOT / "factory" / "bin" / "dispatch"))
        argv = ["copilot", "--model", "fake-model", "--agent", "fake",
                "--session-id", "fabricated-session", "--usage-output-file",
                str(folder / "usage" / "123-intake-round-0.json"), "-p", "fabricated"]
        probes, roles = [], []
        def fake_probe(_root, environment, *, model):
            self.assertNotIn("FACTORY_NOMINATED_ACTION_STATE", environment)
            probes.append(model)
            return True
        def fake_model(command, **kwargs):
            self.assertNotIn("FACTORY_NOMINATED_ACTION_STATE", kwargs["env"])
            roles.append("intake")
            (folder / "intake.md").write_text("fabricated output")
            return subprocess.CompletedProcess(command, 0)
        replacements = {"REPO": self.root, "FACTORY": factory, "load_config": lambda *_: {},
                        "command": lambda *_: list(argv), "check_nominated_profile": lambda *_: None,
                        "acp_has_model": fake_probe, "model_observed": lambda *_: True,
                        "guard_role_git": lambda *_: None}
        def fake_command(_where, arguments, environment=None, **_kwargs):
            if "--print" in arguments:
                return 0, json.dumps([f"--secret-env-vars={','.join(TOKEN_NAMES)}"])
            child_env = child_environment(environment)
            with patch.dict(os.environ, child_env, clear=True), \
                 patch.dict(dispatch["main"].__globals__, replacements), \
                 patch("sys.argv", ["dispatch", job["id"], "intake", "--authorization", arguments[-1]]):
                try:
                    Context().run(dispatch["main"])
                except SystemExit as exc:
                    return (exc.code if type(exc.code) is int else 1), ""
            return 0, ""
        options = {"context_reader": fake_context, "read_provider": lambda *_: self.provider}
        with patch("_nominated_runner.current_job", return_value=job), \
             patch("_nominated_validation.current_job", return_value=job), \
             patch("_nominated_executor.current_job", return_value=job), \
             patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_runner._local_risk_worktree", return_value="absent"), \
             patch("_nominated_runner.check_role_budget"), \
             patch("_nominated_runner.context", side_effect=fake_context), \
             patch("_nominated_runner.provider_context", side_effect=lambda *_: self.provider), \
             patch("_nominated_runner._publish"), \
             patch("_nominated_executor.bound_environment", return_value={"GH_TOKEN": "fabricated"}), \
             patch("_nominated_executor.preflight"), \
             patch("_nominated_executor.command", side_effect=fake_command), \
             patch("shutil.which", return_value="/fabricated/copilot"), \
             patch("subprocess.run", side_effect=fake_model):
            paused = drive(self.state, self.root, perform, **options)
            pending = paused["pending"]
            self.assertEqual(pending["context"]["launches"], ["acp-session-new", "model-role"])
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "decisions": {"model_calls": "model-decision", "intake_write": "write-decision"}}
            result = execute(self.state, self.root, receipt, perform, **options)
            self.assertEqual(result["history"][-1]["outcome"], "confirmed")
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, perform, **options)
        self.assertEqual(probes, ["fake-model"])
        self.assertEqual(roles, ["intake"])

    def test_preflight_has_separate_one_use_receipt_and_durable_unknown(self):
        self.attach()
        callback = Mock(side_effect=ValidationError("fabricated startup failure"))
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            self.assertEqual(pending["operation"], "preflight")
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            for bad in ({**receipt, "risk_sha256": "d" * 64},
                        {**receipt, "action_id": "wrong"}, {**receipt, "approved": False}):
                if bad["approved"] is False:
                    continue
                with self.assertRaises(ValidationError):
                    execute(self.state, self.root, bad, callback, **self.options())
            callback.assert_not_called()
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            saved = read_run(self.state)
            self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            callback.assert_called_once()

    def test_unexpected_preflight_error_is_durable_unknown_without_replay(self):
        self.attach()
        error = RuntimeError("fabricated startup error")
        callback = Mock(side_effect=error)
        with patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_runner._publish") as publish:
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            publish.reset_mock()
            with self.assertRaises(UncertainAction) as raised:
                execute(self.state, self.root, receipt, callback, **self.options())
            self.assertIs(raised.exception.__cause__, error)
            saved = read_run(self.state)
            self.assertEqual(saved["status"], "BLOCKED")
            self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
            self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
            publish.assert_called_once()
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            callback.assert_called_once()

    def test_cli_preflight_approval_source_bindings_and_one_use(self):
        self.attach()
        approval_path = self.directory / "action-approval.json"
        link = self.directory / "action-approval-link"
        seen = []

        def fake_launch(_root, run, operation, _approval):
            saved = read_run(self.state)
            self.assertEqual(operation, "preflight")
            self.assertEqual(saved["status"], "RUNNING")
            self.assertIsNone(saved["pending"])
            self.assertEqual(saved["active"]["id"], receipt["action_id"])
            self.assertEqual(saved["active"]["digest"], receipt["digest"])
            self.assertEqual(saved["active"]["authority"], {"human": receipt["action_id"]})
            self.assertEqual(saved["grant"]["digest"], receipt["grant_sha256"])
            self.assertEqual(saved["grant"]["risk_digest"], receipt["risk_sha256"])
            seen.append(operation)
            run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}

        callback = Mock(side_effect=fake_launch)
        def resume(path=approval_path):
            try:
                execute(self.state, self.root, nominated_cli.read_approval(path), callback, **self.options())
            except ValidationError:
                return 1
            return 0

        with patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            self.write_private(approval_path, receipt)
            approval_path.chmod(0o644)
            self.assertEqual(resume(), 1)
            approval_path.chmod(0o600)
            link.symlink_to(approval_path)
            self.assertEqual(resume(link), 1)
            callback.assert_not_called()

            for field in receipt:
                for missing in (False, True):
                    with self.subTest(field=field, missing=missing):
                        bad = dict(receipt)
                        if missing:
                            del bad[field]
                        else:
                            bad[field] = 1 if field == "approved" else "fabricated mismatch"
                        self.write_private(approval_path, bad)
                        self.assertEqual(resume(), 1)
                        self.assertEqual(read_run(self.state)["status"], "PAUSED")
                        self.assertEqual(read_run(self.state)["history"], [])
                        callback.assert_not_called()
            self.write_private(approval_path, receipt)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(nominated_cli.main(
                    ["resume", "--state", str(self.state), "--approval", str(approval_path)]), 1)
            self.assertIn("older ordinary runs are read-only", errors.getvalue())
            self.assertEqual(resume(), 0)
            saved = read_run(self.state)
            self.assertEqual(saved["history"][-1]["outcome"], "confirmed")
            self.assertEqual(saved["history"][-1]["id"], receipt["action_id"])
            self.assertEqual(resume(), 1)
            callback.assert_called_once()
            self.assertEqual(seen, ["preflight"])

    def test_approval_source_rejects_nonowner_and_nonregular_file(self):
        approval_path = self.directory / "action-approval.json"
        self.write_private(approval_path, {"approved": True})
        actual = os.stat(approval_path)
        other_owner = SimpleNamespace(st_mode=actual.st_mode, st_uid=os.getuid() + 1,
                                      st_size=actual.st_size)
        with patch.object(nominated_cli.os, "fstat", return_value=other_owner), \
             self.assertRaises(ValidationError):
            nominated_cli.read_approval(approval_path)
        with self.assertRaises(ValidationError):
            nominated_cli.read_approval(self.directory)

    def test_explicit_preflight_decline_blocks_without_dispatch(self):
        self.attach()
        callback = Mock()
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            declined = {"approved": False, "action_id": pending["id"], "digest": pending["digest"]}
            result = execute(self.state, self.root, declined, callback, **self.options())
            self.assertEqual(result["status"], "BLOCKED")
            self.assertEqual(result["history"], [])
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, declined, callback, **self.options())
        callback.assert_not_called()

    def preflight_boundary_fixture(self, *, interrupt=False, receipt_drift=False, failure=None):
        from _nominated_executor import _perform as perform
        self.attach()
        probes = []
        def fake_probe(_root, environment, *, model):
            self.assertNotIn("FACTORY_NOMINATED_ACTION_STATE", environment)
            self.assertEqual(model, "fake-model")
            probes.append("acp")
            if interrupt:
                raise ValidationError("fabricated interruption")
            if failure == "probe-refused":
                raise PreDispatchRefused("fabricated post-start refusal")
            if failure == "probe-error":
                raise RuntimeError("fabricated post-start error")
            if failure == "probe-interrupt":
                raise KeyboardInterrupt()
            if receipt_drift:
                self.write_private(self.risk_file, {**self.risk, "issue": 31})
            return True
        def fake_bound(_run, *, root, check_model, model_probe):
            self.assertTrue(check_model)
            if failure == "before-binding":
                raise ValidationError("fabricated pre-start refusal")
            if failure == "prior-reservation":
                reserve_launch("preflight", "acp")
            model_probe(root, {"GH_TOKEN": "fabricated",
                               "FACTORY_NOMINATED_ACTION_STATE": "fabricated"}, model="fake-model")
            return {"GH_TOKEN": "fabricated"}
        def fake_preflight(_root, run, _read):
            if failure == "after-probe":
                raise PreDispatchRefused("fabricated post-start refusal")
            run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
        def fake_boundary(*args, **kwargs):
            stage = args[2]
            if failure == "before-acp" and stage == "before-acp":
                raise ValidationError("fabricated pre-start refusal")
            if failure == "after-acp" and stage == "after-acp":
                raise PreDispatchRefused("fabricated post-start refusal")
            if failure == "after-acp-error" and stage == "after-acp":
                raise RuntimeError("fabricated post-start error")
            return check_launch_boundary(*args, **kwargs)
        with patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_runner._local_risk_worktree", return_value="absent"), \
             patch("_nominated_runner.current_job", return_value=None), \
             patch("_nominated_runner.context", side_effect=self.context), \
             patch("_nominated_runner.provider_context", side_effect=lambda *_: self.provider), \
             patch("_nominated_runner._publish"), \
             patch("_nominated_runner.check_launch_boundary", side_effect=fake_boundary), \
             patch("_nominated_executor.bound_environment", side_effect=fake_bound), \
             patch("_nominated_executor.acp_has_model", side_effect=fake_probe), \
             patch("_nominated_executor.preflight", side_effect=fake_preflight):
            paused = drive(self.state, self.root, perform, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            if failure == "probe-interrupt":
                with self.assertRaises(KeyboardInterrupt):
                    execute(self.state, self.root, receipt, perform, **self.options())
                saved = read_run(self.state)
                self.assertEqual(saved["status"], "BLOCKED")
                self.assertEqual(saved["history"][-1]["id"], pending["id"])
                self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
                self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
                with self.assertRaises(ValidationError):
                    execute(self.state, self.root, receipt, perform, **self.options())
                drive(self.state, self.root, perform, **self.options())
            elif interrupt or receipt_drift or failure:
                with self.assertRaises(ValidationError):
                    execute(self.state, self.root, receipt, perform, **self.options())
                saved = read_run(self.state)
                expected = "refused" if failure in {"before-binding", "before-acp"} else "uncertain"
                self.assertEqual(saved["status"], "BLOCKED")
                self.assertEqual(saved["history"][-1]["outcome"], expected)
                self.assertEqual(saved["history"][-1]["id"], pending["id"])
                self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
                if receipt_drift:
                    self.write_private(self.risk_file, self.risk)
                with self.assertRaises(ValidationError):
                    execute(self.state, self.root, receipt, perform, **self.options())
                drive(self.state, self.root, perform, **self.options())
            else:
                done = execute(self.state, self.root, receipt, perform, **self.options())
                self.assertEqual(done["history"][-1]["outcome"], "confirmed")
                self.assertEqual(done["launch_observations"][done["history"][-1]["id"]]["worktree"], "absent")
            self.assertEqual(probes, [] if failure in
                             {"before-binding", "before-acp", "prior-reservation"} else ["acp"])

    def test_explicit_preflight_is_revalidated_around_the_single_fake_acp(self):
        self.preflight_boundary_fixture()

    def test_interrupted_fake_acp_is_uncertain_and_not_replayed(self):
        self.preflight_boundary_fixture(interrupt=True)

    def test_preflight_receipt_drift_is_uncertain_and_not_replayed(self):
        self.preflight_boundary_fixture(receipt_drift=True)

    def test_preflight_refusals_before_acp_are_durable_and_not_replayed(self):
        for failure in ("before-binding", "before-acp"):
            with self.subTest(failure=failure):
                self.setUp()
                self.preflight_boundary_fixture(failure=failure)

    def test_preflight_refusal_after_acp_begins_is_uncertain_and_not_replayed(self):
        for failure in ("probe-refused", "probe-error", "probe-interrupt", "after-acp",
                        "after-acp-error", "after-probe", "prior-reservation"):
            with self.subTest(failure=failure):
                self.setUp()
                self.preflight_boundary_fixture(failure=failure)

    def post_executor_preflight_failure_fixture(self, error):
        self.attach()
        def fake_launch(_root, run, _operation, _approval):
            run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
        callback = Mock(side_effect=fake_launch)
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            with patch("_nominated_runner.check_preflight", side_effect=error):
                with self.assertRaises(ValidationError):
                    execute(self.state, self.root, receipt, callback, **self.options())
            saved = read_run(self.state)
            self.assertEqual(saved["status"], "BLOCKED")
            self.assertEqual(saved["history"][-1]["outcome"], "uncertain")
            self.assertEqual(verdicts(saved)[-1], "UNKNOWN")
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            callback.assert_called_once()

    def test_failure_during_post_executor_preflight_check_is_uncertain(self):
        for error in (PreDispatchRefused("fabricated refusal"), RuntimeError("fabricated error")):
            with self.subTest(category=type(error).__name__):
                self.setUp()
                self.post_executor_preflight_failure_fixture(error)

    def test_provider_drift_blocks_before_preflight(self):
        self.attach()
        callback = Mock()
        with patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            self.provider = {**self.provider, "hook_files": {"/fake/hook.json": "d" * 64}}
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            callback.assert_not_called()
            saved = read_run(self.state)
            self.assertEqual(saved["status"], "PAUSED")
            self.assertEqual(saved["history"], [])
            self.assertEqual(saved["pending"]["id"], pending["id"])

    def test_postlaunch_guard_stops_before_next_action_on_git_configuration_change(self):
        self.attach()
        configured = [False]
        def guard(_root):
            if configured[0]:
                raise ValidationError("fabricated prohibited Git configuration")
        def launch(_root, run, operation, _approval):
            self.assertEqual(operation, "preflight")
            run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
            configured[0] = True
        callback = Mock(side_effect=launch)
        with patch("_nominated_runner._require_no_git_hooks", side_effect=guard), \
             patch("_nominated_runner._publish"):
            paused = drive(self.state, self.root, callback, **self.options())
            pending = paused["pending"]
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "run_id": paused["id"], "grant_sha256": paused["grant"]["digest"],
                       "risk_sha256": paused["grant"]["risk_digest"]}
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            self.assertEqual(read_run(self.state)["history"][-1]["outcome"], "uncertain")
            drive(self.state, self.root, callback, **self.options())
            callback.assert_called_once()

    def test_report_discloses_uncontained_effects_and_reviewer_influence(self):
        self.attach()
        report = render_report(self.run)
        self.assertIn("effects are uncontained", report)
        self.assertIn("not proven uninfluenced", report)
        self.assertIn("Input pins cover observed files only", report)

    def test_local_risk_dashboard_pass_requires_the_rendered_disclosure(self):
        run = {"version": 3, "mode": ORDINARY, "grant": {"hook_mode": "local-risk"},
               "presentation": {"checkpoints": {"final": {
                   "state": "recorded", "result": "PASS", "expected": ["fabricated-card"],
                   "dashboard_digest": "a" * 64}}}}
        record = run["presentation"]["checkpoints"]["final"]
        with patch("_validation_report.checkpoint_action", return_value={"id": "fake"}), \
             patch("_validation_report.expected_cards", return_value=["fabricated-card"]):
            for value in (None, False, 1, "true"):
                record["observed"] = {"report": True, "cards": ["fabricated-card"]}
                if value is not None:
                    record["observed"]["local_risk_disclosure"] = value
                self.assertEqual(checkpoint_verdict(run, "final"), "UNKNOWN")
            record["observed"]["local_risk_disclosure"] = True
            self.assertEqual(checkpoint_verdict(run, "final"), "PASS")
            record["observed"]["extra"] = True
            self.assertEqual(checkpoint_verdict(run, "final"), "UNKNOWN")
            run["grant"] = {}
            record["observed"] = {"report": True, "cards": ["fabricated-card"]}
            self.assertEqual(checkpoint_verdict(run, "final"), "PASS")
            first = {"state": "recorded", "sequence": 1}
            run.pop("mode")
            run["presentation"]["checkpoints"]["first"] = first
            record["sequence"] = 3
            run["history"] = [{}, {"operation": "retry", "outcome": "confirmed",
                                    "context": {"first_checkpoint": {"digest": evidence_digest(first)}}}, {}]
            self.assertEqual(checkpoint_verdict(run, "final"), "PASS")

    def test_no_worktree_is_not_claimed_as_checked(self):
        with patch("_nominated_runner.current_job", return_value=None):
            self.assertEqual(_local_risk_worktree(self.root, self.run, self.grant), "absent")
            with self.assertRaises(ValidationError):
                _local_risk_worktree(self.root, self.run, self.grant, must_exist=True)

    def test_pre_candidate_worktree_allows_subsets_but_rejects_extra_path_and_head(self):
        worktree = self.root / ".worktrees" / "001-fake"
        worktree.mkdir(parents=True)
        job = {"id": "001-fake", "worktree": str(worktree), "branch": "factory/fake"}
        def fake_git(_root, *args):
            if args[:2] == ("rev-parse", "--show-toplevel"):
                return SimpleNamespace(stdout=str(worktree).encode())
            if args[:2] == ("branch", "--show-current"):
                return SimpleNamespace(stdout=b"factory/fake")
            if args[:2] == ("rev-parse", "HEAD"):
                return SimpleNamespace(stdout=head[0].encode())
            if args[0] == "diff":
                return SimpleNamespace(stdout=changes[0])
            return SimpleNamespace(stdout=b"")
        changes, head = [b"fixture/arithmetic.py\0"], ["a" * 40]
        with patch("_nominated_runner.current_job", return_value=job), \
             patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner.git", fake_git):
            self.assertEqual(_local_risk_worktree(self.root, self.run, self.grant), "checked")
            changes[0] = b"fixture/extra.py\0"
            with self.assertRaises(ValidationError):
                _local_risk_worktree(self.root, self.run, self.grant)
            changes[0], head[0] = b"", "f" * 40
            with self.assertRaises(ValidationError):
                _local_risk_worktree(self.root, self.run, self.grant)

    def role_drift(self, *, changed_path=False):
        self.attach()
        worktree = self.root / ".worktrees" / "001-fake"
        worktree.mkdir(parents=True)
        job = {"id": "001-fake", "worktree": str(worktree), "branch": "factory/fake"}
        head, changes = ["a" * 40], [b""]
        def fake_git(_root, *args):
            if args[:2] == ("rev-parse", "--show-toplevel"):
                return SimpleNamespace(stdout=str(worktree).encode())
            if args[:2] == ("branch", "--show-current"):
                return SimpleNamespace(stdout=b"factory/fake")
            if args[:2] == ("rev-parse", "HEAD"):
                return SimpleNamespace(stdout=head[0].encode())
            if args[0] == "diff":
                return SimpleNamespace(stdout=changes[0])
            return SimpleNamespace(stdout=b"")
        def launch(*_):
            if changed_path:
                changes[0] = b"fixture/unexpected.py\0"
            else:
                head[0] = "f" * 40
        callback = Mock(side_effect=launch)
        self.run["preflight"] = {"base": "a" * 40, "issue_digest": "b" * 64}
        self.run["history"].append({"operation": "preflight", "outcome": "confirmed",
                                    "scenario": ORDINARY, "cursor": 0})
        self.run["cursor"] = ORDINARY_STEPS.index("spec-writer")
        with patch("_nominated_runner.current_job", return_value=job), \
             patch("_nominated_runner._require_no_git_hooks"), patch("_nominated_runner.git", fake_git), \
             patch("_nominated_runner.check_role_budget"), patch("_nominated_runner.validate_authorization"), \
             patch("_nominated_runner.next_operation", return_value="spec-writer"), \
             patch("_nominated_runner._publish"):
            reader = _scoped_reader(self.grant, self.context, lambda *_: self.provider)
            pending = propose(self.run, "spec-writer", ORDINARY,
                              reader(self.root, self.run, "spec-writer"))
            save_run(self.state, self.run)
            receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                       "decisions": {"model_calls": "model-decision", "spec_write": "write-decision"}}
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            self.assertEqual(read_run(self.state)["history"][-1]["outcome"], "uncertain")
            with self.assertRaises(ValidationError):
                execute(self.state, self.root, receipt, callback, **self.options())
            callback.assert_called_once()

    def test_role_hook_unexpected_path_blocks_before_next_action(self):
        self.role_drift(changed_path=True)

    def test_role_hook_head_change_blocks_before_next_action(self):
        self.role_drift()


class AcceptedHooksOfflineTests(unittest.TestCase):
    """One-run hook acceptance for maintainer-accepted intake; no provider is started."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.root = self.directory / "checkout"
        self.root.mkdir()
        self.state = self.directory / "run.json"
        self.grant_file = self.directory / "grant.json"
        self.gate_file = self.directory / "gate.json"
        self.risk_file = self.directory / "risk.json"
        self.run = new_run(SANDBOX, "fabricated-operator", 31, "fake-model", "main",
                           {"name": "required", "app_id": 42}, mode=ORDINARY)
        self.run["checkout"] = str(self.root)
        self.provider = {"name": "github-copilot", "manifests": ["/fake/hook.json"],
                         "hook_files": {"/fake/hook.json": "c" * 64}}
        self.inputs = {"factory_files": {}, "controller_files": {}, "entry_point": "a",
                       "dashboard_asset": "b"}
        self.grant = {"version": REVISION, "mode": ORDINARY, "hook_mode": ACCEPTED_HOOKS,
                      "run_id": self.run["id"], "host": "github.com", "state": str(self.state),
                      **{key: self.run[key] for key in
                         ("repository", "operator", "issue", "base", "check", "checkout")},
                      **model_binding(self.run), "base_sha": "a" * 40, "issue_digest": "b" * 64,
                      "read_only_decision": "readonly", "steps": {ORDINARY: list(ACCEPTED_STEPS)},
                      "role_limits": {ORDINARY: 4},
                      "role_flags": {key: value for key, value in ROLE_FLAGS.items() if key != "intake"},
                      "usage_nano_credits": 100, "provider": self.provider, "inputs": self.inputs,
                      "poll": {"reads": 1, "seconds": 1, "interval": 1},
                      "source_paths": ["fixture/arithmetic.py", "fixture/test_arithmetic.py"],
                      "target_job": "001-add-a-number",
                      "intake_acceptance": {"decision": "ACCEPT", "reference": "maintainer-nomination",
                                            "risk": "low", "surfaces": []}}
        self.write_scope()

    @staticmethod
    def write_private(path, value):
        path.write_text(json.dumps(value))
        path.chmod(0o600)

    def write_scope(self, grant=None):
        grant = self.grant if grant is None else grant
        self.write_private(self.grant_file, grant)
        digest = hashlib.sha256(self.grant_file.read_bytes()).hexdigest()
        self.gate = {"gate": "B", "approved": True, "run_id": self.run["id"],
                     "operator": self.run["operator"], "grant_sha256": digest,
                     "read_only_decision": "readonly"}
        self.risk = {"approved": True, "hook_mode": ACCEPTED_HOOKS, "run_id": self.run["id"],
                     "grant_sha256": digest, "operator": self.run["operator"],
                     "checkout": self.run["checkout"], "issue": self.run["issue"],
                     "source_paths": grant["source_paths"], "launches": list(ACCEPTED_HOOK_LAUNCHES),
                     "accepted_effects": list(LOCAL_RISK_EFFECTS)}
        self.write_private(self.gate_file, self.gate)
        self.write_private(self.risk_file, self.risk)

    def load(self):
        return load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)

    def attach(self):
        attach_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        claim_scope(self.state, self.run)
        save_run(self.state, self.run)

    def context(self, root, run, operation):
        return {**self.inputs, "operation": operation, "checkout": {"tracked_base": "a" * 40}}

    def test_exact_receipt_binds_the_acceptance_to_the_admitted_run(self):
        _, binding = self.load()
        self.assertEqual((binding["hook_mode"], binding["target_job"]),
                         (ACCEPTED_HOOKS, "001-add-a-number"))
        self.assertEqual(binding["risk_digest"], hashlib.sha256(self.risk_file.read_bytes()).hexdigest())

    def test_only_the_approved_issue_is_accepted(self):
        self.run["issue"] = self.grant["issue"] = 32
        self.write_scope()
        with self.assertRaisesRegex(ValidationError, "approved issue"):
            self.load()

    def test_receipt_must_be_present_private_exact_and_unchanged(self):
        with self.assertRaises(ValidationError):
            load_scope(self.state, self.run, self.grant_file, self.gate_file)
        for field, value in (("approved", False), ("hook_mode", "local-risk"), ("grant_sha256", "d" * 64),
                             ("issue", 32), ("source_paths", ["fixture/arithmetic.py"]),
                             ("launches", list(LOCAL_RISK_LAUNCHES)), ("accepted_effects", [])):
            with self.subTest(field=field):
                self.write_private(self.risk_file, {**self.risk, field: value})
                with self.assertRaises(ValidationError):
                    self.load()
        self.write_private(self.risk_file, self.risk)
        self.risk_file.chmod(0o644)
        with self.assertRaises(ValidationError):
            self.load()
        self.risk_file.chmod(0o600)
        self.write_private(self.risk_file, {**self.risk, "approved": 1})
        with self.assertRaises(ValidationError):
            self.load()
        self.risk_file.write_text(json.dumps(self.risk).replace(
            '"issue": 31', '"issue": 32, "issue": 31'))
        with self.assertRaisesRegex(ValidationError, "duplicate keys"):
            self.load()
        self.write_private(self.risk_file, self.risk)
        self.attach()
        self.write_private(self.risk_file, {**self.risk, "issue": 32})
        with self.assertRaises(ValidationError):
            read_scope(self.state, self.run)

    def test_hooks_need_the_acceptance_mode_and_maintainer_intake(self):
        plain = {key: value for key, value in self.grant.items() if key != "hook_mode"}
        self.write_scope(plain)
        with self.assertRaisesRegex(ValidationError, "does not allow the shared-hook grant"):
            self.load()
        older = {**self.grant, "version": 1, "steps": {ORDINARY: list(ORDINARY_STEPS)},
                 "role_limits": {ORDINARY: 5}, "role_flags": ROLE_FLAGS}
        del older["target_job"], older["intake_acceptance"]
        self.write_scope(older)
        with self.assertRaisesRegex(ValidationError, "only available to maintainer-accepted intake"):
            self.load()

    def test_reader_accepts_only_the_pinned_hooks_and_keeps_the_git_hook_ban(self):
        self.attach()
        grant = read_scope(self.state, self.run)
        reader = lambda value, provider: _scoped_reader(value, self.context, lambda *_: provider)
        with patch("_nominated_runner._require_no_git_hooks") as git_guard, \
             patch("_nominated_runner.current_job", return_value=None):
            current = reader(grant, self.provider)(self.root, self.run, "builder")
            git_guard.assert_called_once()
            self.assertEqual(current["launches"], ["acp-session-new", "model-role"])
            self.assertEqual(current["risk_digest"], self.run["grant"]["risk_digest"])
            changed = {**self.provider, "hook_files": {"/fake/hook.json": "d" * 64}}
            with self.assertRaises(ValidationError):
                reader(grant, changed)(self.root, self.run, "builder")
            plain = {key: value for key, value in grant.items() if key != "hook_mode"}
            with self.assertRaisesRegex(ValidationError, "configured Copilot hooks"):
                reader(plain, self.provider)(self.root, self.run, "builder")
        with patch("_nominated_runner._require_no_git_hooks", side_effect=ValidationError("git hook")), \
             patch("_nominated_runner.current_job", return_value=None):
            with self.assertRaises(ValidationError):
                reader(grant, self.provider)(self.root, self.run, "builder")


class GitBoundaryOfflineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.worktree = self.root / "worktree"
        self.worktree.mkdir()
        self.hooks = self.root / "fabricated-hooks"
        self.hooks.mkdir()
        controller_fixtures.hold_controller(self, checkout=self.root, repository=SANDBOX)

    def test_scoped_guard_rechecks_synthetic_monitor_and_hook_drift(self):
        monitor, hook_path, actions = [b"false"], [self.hooks], []

        def fake_git(argv, **_kwargs):
            if argv[1:3] == ["config", "--get"]:
                return subprocess.CompletedProcess(argv, 0, stdout=monitor[0], stderr=b"")
            if argv[1:2] == ["rev-parse"]:
                return subprocess.CompletedProcess(argv, 0, stdout=str(hook_path[0]).encode(), stderr=b"")
            actions.append(argv[1])
            return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")

        from _worktree import git as worktree_git
        with patch.dict(os.environ, {}, clear=True), patch("subprocess.run", side_effect=fake_git):
            with git_guard_scope(self.root):
                worktree_git(self.worktree, "status")
                monitor[0] = b"true"
                with self.assertRaises(ValidationError):
                    worktree_git(self.worktree, "status")
                monitor[0] = b"false"
                hook_path[0] = self.root / "fabricated-active-hooks"
                hook_path[0].mkdir()
                hook = hook_path[0] / "pre-commit"
                hook.write_text("not executable by this test")
                hook.chmod(0o700)
                with self.assertRaises(ValidationError):
                    worktree_git(self.worktree, "status")
        self.assertEqual(actions, ["status"])

    def test_child_marker_propagates_only_the_guard_and_leaves_legacy_unchanged(self):
        with patch.dict(os.environ, {}, clear=True), patch("_nominated_git_guard._inspect") as inspect:
            guarded_git(self.root)
            inspect.assert_not_called()
            with git_guard_scope(self.root):
                environment = child_environment({})
            with patch.dict(os.environ, environment, clear=True):
                guarded_git(self.worktree)
            self.assertEqual(inspect.call_args_list, [unittest.mock.call(self.root),
                                                      unittest.mock.call(self.worktree)])

    def test_job_and_gate_recheck_before_each_fake_git_command(self):
        config = {"labels": {"queue": "a", "needs_info": "b", "needs_human": "c"},
                  "base_branch": "main", "concurrency": 1}
        with patch("_config.load_config", return_value=config):
            job = runpy.run_path(str(ROOT / "factory" / "bin" / "job"))
            gate = runpy.run_path(str(ROOT / "factory" / "bin" / "gate"))
        with patch.dict(os.environ, {}, clear=True), git_guard_scope(self.root):
            environment = child_environment({})
        for module in (job, gate):
            with self.subTest(module=module["__file__"]):
                invocations, monitor = [], [b"false"]
                def invoke(argv, **kwargs):
                    if argv[1:3] == ["config", "--get"]:
                        return subprocess.CompletedProcess(argv, 0, stdout=monitor[0], stderr=b"")
                    if argv[1:2] == ["rev-parse"]:
                        return subprocess.CompletedProcess(argv, 0, stdout=str(self.hooks).encode(), stderr=b"")
                    invocations.append("git")
                    monitor[0] = b"true"
                    return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
                with patch.dict(os.environ, environment, clear=True), patch("subprocess.run", side_effect=invoke):
                    if "run" in module:
                        module["run"](["git", "status"], cwd=self.worktree)
                        with self.assertRaises(ValidationError):
                            module["run"](["git", "status"], cwd=self.worktree)
                    else:
                        module["git"](str(self.worktree), "status")
                        with self.assertRaises(SystemExit):
                            module["git"](str(self.worktree), "status")
                self.assertEqual(invocations, ["git"])

    def test_dispatch_stops_after_probe_if_guard_changes(self):
        dispatch = runpy.run_path(str(ROOT / "factory" / "bin" / "dispatch"))
        factory = self.root / "factory"
        folder = factory / "jobs" / "001-fake"
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({
            "id": "001-fake", "pipeline": "nominated", "worktree": str(self.worktree)}))
        after_probe = [False]
        def fake_probe(*_args, **_kwargs):
            after_probe[0] = True
            return True
        def fake_guard(_job):
            if after_probe[0]:
                raise ValidationError("fabricated guard refusal")
        argv = ["copilot", "--model", "fake", "--agent", "fake", "-p", "fake"]
        replacements = {"REPO": self.root, "FACTORY": factory, "load_config": lambda *_: {},
                        "command": lambda *_: argv, "authorize_model_call": lambda *_: {},
                        "check_nominated_profile": lambda *_: None, "acp_has_model": fake_probe,
                        "guard_role_git": fake_guard}
        with patch.dict(os.environ, {}, clear=True), \
             patch.dict(dispatch["main"].__globals__, replacements), \
             patch("sys.argv", ["dispatch", "001-fake", "intake", "--authorization", "fake"]), \
             patch("shutil.which", return_value="/fabricated/copilot"), \
             patch("subprocess.run") as launch:
            with self.assertRaises(SystemExit):
                dispatch["main"]()
        self.assertTrue(after_probe[0])
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
