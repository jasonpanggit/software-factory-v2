"""Account-binding tests using synthetic credentials and no live services."""

import subprocess
import tempfile
import unittest
import sys
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_auth import bound_environment
from _proof import Blocked
from _validation_state import ValidationError, new_run


class AccountBindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = {"COPILOT_HOME": self.temp.name, "PATH": "/bin"}
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})

    def test_account_probe_timeout_does_not_retry_or_expose_captured_output(self):
        stalled = subprocess.TimeoutExpired(["gh"], 15, output="synthetic-secret")
        with patch("_nominated_auth.subprocess.run", side_effect=stalled) as call:
            with self.assertRaises(ValidationError) as error:
                bound_environment(self.run, source=self.source)
        self.assertEqual(str(error.exception), "GitHub CLI authentication check timed out")
        call.assert_called_once()
        self.assertEqual(call.call_args.kwargs["timeout"], 15)

    def test_existing_gh_credential_binds_both_contexts_without_cli_arguments(self):
        calls = []

        def fake(args, environment):
            calls.append((args, dict(environment)))
            return "example-token" if args[1] == "auth" else "operator"

        probe = Mock(return_value=True)
        environment = bound_environment(self.run, source=self.source, invoke=fake,
                                        model_probe=probe, root=ROOT, check_model=True)
        self.assertEqual(environment["GH_TOKEN"], "example-token")
        self.assertEqual(environment["COPILOT_GITHUB_TOKEN"], "example-token")
        self.assertNotIn("GITHUB_TOKEN", environment)
        self.assertTrue(all("example-token" not in args for args, _ in calls))
        probe.assert_called_once_with(ROOT, environment, model="gpt-6-luna")

    def test_wrong_account_and_unavailable_model_fail_closed(self):
        def wrong_account(args, environment):
            return "example-token" if args[1] == "auth" else "other"

        with self.assertRaisesRegex(ValidationError, "account"):
            bound_environment(self.run, source=self.source, invoke=wrong_account)
        def correct_account(args, environment):
            return "example-token" if args[1] == "auth" else "operator"

        with self.assertRaisesRegex(ValidationError, "model"):
            bound_environment(self.run, source=self.source, invoke=correct_account,
                              model_probe=lambda *args, **kwargs: False, root=ROOT, check_model=True)

    def test_custom_provider_is_refused_before_reading_a_token(self):
        invoke = Mock()
        with self.assertRaisesRegex(ValidationError, "provider"):
            bound_environment(self.run, source={**self.source, "COPILOT_PROVIDER_BASE_URL": "local"},
                              invoke=invoke)
        invoke.assert_not_called()
        (Path(self.temp.name) / "providers.json").touch()
        with self.assertRaisesRegex(ValidationError, "providers"):
            bound_environment(self.run, source=self.source, invoke=invoke)
        invoke.assert_not_called()

    def test_default_github_account_must_match_bound_account(self):
        outputs = iter(["example-token", "operator", "other"])
        with self.assertRaisesRegex(ValidationError, "execution account"):
            bound_environment(self.run, source=self.source, invoke=lambda *_: next(outputs))

    def test_explicit_gh_token_takes_precedence_without_retrieval(self):
        invoke = Mock(return_value="operator")
        source = {**self.source, "GH_TOKEN": "synthetic-gh", "GITHUB_TOKEN": "other"}
        environment = bound_environment(self.run, source=source, invoke=invoke)
        self.assertEqual(environment["COPILOT_GITHUB_TOKEN"], "synthetic-gh")
        self.assertEqual(invoke.call_count, 2)
        self.assertTrue(all(call.args[0][1] == "api" for call in invoke.call_args_list))

    def test_unavailable_model_probe_is_not_treated_as_confirmation(self):
        outputs = iter(["example-token", "operator", "operator"])
        def unavailable(*args, **kwargs):
            raise Blocked("unknown")
        with self.assertRaisesRegex(ValidationError, "preflight"):
            bound_environment(self.run, source=self.source, invoke=lambda *_: next(outputs),
                              model_probe=unavailable, root=ROOT, check_model=True)


if __name__ == "__main__":
    unittest.main()
