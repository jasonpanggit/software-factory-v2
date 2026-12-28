"""Offline tests for account-bound factory action dispatch."""

import subprocess
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_executor import _perform as perform
from _validation_state import PreDispatchRefused, ValidationError, new_run


class NominatedExecutorTests(unittest.TestCase):
    def setUp(self):
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.run["preflight"] = {"base": "a" * 40}

    def test_stale_preflight_blocks_before_factory_action(self):
        action = Mock()
        def changed(root, run, invoke):
            run["preflight"] = {"base": "b" * 40}

        with patch("_nominated_executor.bound_environment", return_value={}), \
                patch("_nominated_executor.preflight", side_effect=changed), \
                patch("_nominated_executor.factory_operation", action):
            with self.assertRaisesRegex(ValidationError, "changed"):
                perform(ROOT, self.run, "builder", {})
        action.assert_not_called()

    def test_missing_local_risk_action_refuses_before_account_or_factory_access(self):
        run = {**self.run, "mode": "ordinary", "grant": {"hook_mode": "local-risk"}}
        with patch("_nominated_executor.bound_environment") as account, \
             patch("_nominated_executor.factory_operation") as factory:
            for operation in ("preflight", "builder", "candidate"):
                with self.subTest(operation=operation), self.assertRaises(PreDispatchRefused):
                    perform(ROOT, run, operation, {})
        account.assert_not_called()
        factory.assert_not_called()

    def test_local_risk_actions_refuse_controller_mismatch_before_child_or_account(self):
        run = {**self.run, "mode": "ordinary", "grant": {"hook_mode": "local-risk"}}
        for operation in ("intake", "create", "route", "candidate"):
            with self.subTest(operation=operation), \
                 patch("_nominated_executor.action_binding"), \
                 patch("_nominated_executor.reject_spent_create_attempt"), \
                 patch("_nominated_executor.check_dispatch_parity",
                       side_effect=ValidationError("fixture mismatch")) as parity, \
                 patch("_nominated_executor.bound_environment") as account, \
                 patch("_nominated_executor.factory_operation") as factory:
                with self.assertRaisesRegex(PreDispatchRefused, "dispatch controller parity"):
                    perform(ROOT, run, operation, {})
                parity.assert_called_once_with(ROOT, run)
                account.assert_not_called()
                factory.assert_not_called()

    def test_other_modes_do_not_require_dispatch_parity(self):
        for run in (self.run, {**self.run, "mode": "ordinary", "grant": {}}):
            with self.subTest(mode=run.get("mode")), \
                 patch("_nominated_executor.check_dispatch_parity") as parity, \
                 patch("_nominated_executor.bound_environment", return_value={}), \
                 patch("_nominated_executor.preflight"), \
                 patch("_nominated_executor.factory_operation") as factory:
                perform(ROOT, run, "intake", {})
                parity.assert_not_called()
                factory.assert_called_once()

    def test_create_rechecks_durable_scope_after_preflight_at_child_boundary(self):
        run = {**self.run, "mode": "ordinary", "grant": {"hook_mode": "local-risk"},
               "active": {"id": "a" * 32, "digest": "b" * 64}}
        binding = ("/fabricated/run.json", "a" * 32, "b" * 64)
        order = []

        def preflight(*_args):
            order.append("preflight")

        def factory(root, _run, _operation, _approval, invoke):
            return invoke(root, ["fabricated-job"])

        def boundary(_root):
            order.append("git-guard")

        def durable(*_args):
            order.append("durable")

        def child(*_args, **_kwargs):
            order.append("child")
            return subprocess.CompletedProcess(["fabricated-job"], 0, "", "")

        def reserve(*_args):
            order.append("reserve")
            return token

        def acknowledge(*_args):
            order.append("acknowledge")

        token = object()
        with patch("_nominated_executor.action_binding", return_value=binding), \
             patch("_nominated_executor.reject_spent_create_attempt"), \
             patch("_nominated_executor.local_risk_create_dispatch", return_value=nullcontext()), \
             patch("_nominated_executor.check_dispatch_parity"), \
             patch("_nominated_executor.bound_environment", return_value={}), \
             patch("_nominated_executor.preflight", side_effect=preflight), \
             patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_executor.current_job", return_value=None), \
             patch("_nominated_executor.guard_git_boundary", side_effect=boundary), \
             patch("_nominated_executor.read_scope", return_value={"fake": "grant"}), \
             patch("_nominated_executor.fresh_create_scope", side_effect=durable), \
             patch("_nominated_executor.reserve_create_attempt", side_effect=reserve), \
             patch("_nominated_executor.acknowledge_create_attempt", side_effect=acknowledge), \
             patch("_nominated_executor.abandon_create_attempt") as abandon, \
             patch("_nominated_executor.factory_operation", side_effect=factory), \
             patch("_nominated_executor.subprocess.run", side_effect=child):
            perform(ROOT, run, "create", {})
        self.assertEqual(order, ["preflight", "git-guard", "durable", "reserve", "child", "acknowledge"])
        abandon.assert_called_once_with(token)

    def test_create_boundary_refusal_does_not_start_child(self):
        run = {**self.run, "mode": "ordinary", "grant": {"hook_mode": "local-risk"},
               "active": {"id": "a" * 32, "digest": "b" * 64}}
        binding = ("/fabricated/run.json", "a" * 32, "b" * 64)
        def factory(root, _run, _operation, _approval, invoke):
            return invoke(root, ["fabricated-job"])
        with patch("_nominated_executor.action_binding", return_value=binding), \
             patch("_nominated_executor.reject_spent_create_attempt"), \
             patch("_nominated_executor.local_risk_create_dispatch", return_value=nullcontext()), \
             patch("_nominated_executor.check_dispatch_parity"), \
             patch("_nominated_executor.bound_environment", return_value={}), \
             patch("_nominated_executor.preflight"), \
             patch("_nominated_runner._require_no_git_hooks"), \
             patch("_nominated_executor.current_job", return_value=None), \
             patch("_nominated_executor.guard_git_boundary"), \
             patch("_nominated_executor.read_scope", return_value={"fake": "grant"}), \
             patch("_nominated_executor.fresh_create_scope", side_effect=ValidationError("fabricated")), \
             patch("_nominated_executor.factory_operation", side_effect=factory), \
             patch("_nominated_executor.subprocess.run") as child:
            with self.assertRaises(PreDispatchRefused):
                perform(ROOT, run, "create", {})
        child.assert_not_called()

    def test_local_risk_pre_acp_refusals_are_pre_dispatch(self):
        run = {**self.run, "mode": "ordinary", "grant": {"hook_mode": "local-risk"}}
        for error in (ValidationError("fabricated refusal"),
                      PreDispatchRefused("fabricated refusal"), OSError("fabricated refusal")):
            with self.subTest(category=type(error).__name__), \
                    patch("_nominated_executor.action_binding"), \
                    patch("_nominated_executor.check_dispatch_parity") as parity, \
                    patch("_nominated_executor.bound_environment", side_effect=error), \
                    patch("_nominated_executor.acp_has_model") as probe:
                with self.assertRaises(PreDispatchRefused):
                    perform(ROOT, run, "preflight", {})
                probe.assert_not_called()
                parity.assert_not_called()

    def test_local_risk_post_acp_refusal_is_not_pre_dispatch(self):
        run = {**self.run, "mode": "ordinary", "grant": {"hook_mode": "local-risk"}}
        def fake_bound(_run, *, root, check_model, model_probe):
            return model_probe(root, {}, model="fake-model")
        for error in (PreDispatchRefused("fabricated refusal"), RuntimeError("fabricated error")):
            with self.subTest(category=type(error).__name__), \
                    patch("_nominated_executor.action_binding"), \
                    patch("_nominated_runner.check_launch_boundary"), \
                    patch("_nominated_runner.reserve_launch"), \
                    patch("_nominated_executor.bound_environment", side_effect=fake_bound), \
                    patch("_nominated_executor.acp_has_model", side_effect=error) as probe:
                with self.assertRaises(ValidationError) as caught:
                    perform(ROOT, run, "preflight", {})
                self.assertNotIsInstance(caught.exception, PreDispatchRefused)
                probe.assert_called_once()

    def test_preflight_retries_only_the_failed_read_and_still_requires_unchanged_evidence(self):
        argv = ["gh", "api", "--method", "GET", "repos/example/sandbox/branches/main/protection"]
        for changed in (False, True):
            with self.subTest(changed=changed):
                reads = [subprocess.TimeoutExpired(argv, 10),
                         subprocess.CompletedProcess(argv, 0, "fresh", "")]

                def verify(root, run, invoke):
                    self.assertEqual(invoke(root, "protection", argv), "fresh")
                    if changed:
                        run["preflight"]["base"] = "b" * 40

                with patch("_nominated_executor.bound_environment", return_value={}), \
                        patch("_nominated_executor.preflight", side_effect=verify), \
                        patch("_nominated_executor.subprocess.run", side_effect=reads) as read, \
                        patch("_nominated_executor.time.sleep") as delay, \
                        patch("_nominated_executor.factory_operation") as action:
                    if changed:
                        with self.assertRaisesRegex(ValidationError, "preflight inputs changed"):
                            perform(ROOT, self.run, "builder", {})
                        action.assert_not_called()
                    else:
                        perform(ROOT, self.run, "builder", {})
                        action.assert_called_once()
                    self.assertEqual([call.args[0] for call in read.call_args_list], [argv, argv])
                    self.assertTrue(all(0 < call.kwargs["timeout"] <= 10 for call in read.call_args_list))
                    delay.assert_called_once()

    def test_terminal_preflight_errors_are_stage_specific_and_do_not_leak_command_output(self):
        argv = ["gh", "api", "--method", "GET", "repos/example/sandbox/issues/7"]
        for stderr, category, attempts in (
                ("gh: synthetic-secret (HTTP 503)\n", "HTTP 503; no more retries", 2),
                ("gh: synthetic-secret (HTTP 403)\n", "HTTP 403", 1),
                ("synthetic-secret", "nonzero exit", 1)):
            with self.subTest(category=category):
                with patch("_nominated_executor.bound_environment", return_value={}), \
                        patch("_nominated_executor.preflight",
                              side_effect=lambda root, run, invoke: invoke(root, "issue", argv)), \
                        patch("_nominated_executor.subprocess.run", return_value=subprocess.CompletedProcess(
                            argv, 1, "synthetic-secret", stderr)) as read, \
                        patch("_nominated_executor.time.sleep"), \
                        patch("_nominated_executor.factory_operation") as action:
                    with self.assertRaises(PreDispatchRefused) as error:
                        perform(ROOT, self.run, "runner-before", {})
                    self.assertEqual(str(error.exception), f"read-only preflight issue failed: {category}")
                    self.assertEqual(read.call_count, attempts)
                    action.assert_not_called()

    def test_only_model_roles_receive_bound_credential_environment(self):
        secret_environment = {"COPILOT_GITHUB_TOKEN": "synthetic-token"}
        observed = []
        def action(root, run, operation, approval, invoke):
            invoke(root, ["dummy"])
        def command(root, args, environment=None):
            observed.append(environment)
            return 0, ""

        with patch("_nominated_executor.bound_environment", return_value=secret_environment), \
                patch("_nominated_executor.preflight"), \
                patch("_nominated_executor.factory_operation", side_effect=action), \
                patch("_nominated_executor.command", side_effect=command):
            perform(ROOT, self.run, "builder", {})
            perform(ROOT, self.run, "candidate", {})
        self.assertEqual(observed, [secret_environment, None])


if __name__ == "__main__":
    unittest.main()
