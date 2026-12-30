"""Controller enforcement: job creation's own refusal of lost safety state (plan 11-06). Plan 11-08 adds the
two-session matrix over every acting command.

Offline. It borrows the fabricated GitHub admission fixture of test_nomination_run and holds a session through
controller_fixtures. No nomination check and no controller check is patched.
"""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _safety_state
import controller_fixtures
import test_nomination_run as nomination_run  # a module import: its TestCase must not be collected here
from _nominated_executor import perform
from _nominated_runner import controller_command, drive, execute
from _validation_state import ValidationError, read_run


class CreationRefusalTests(unittest.TestCase):
    # Borrowed functions, not inheritance: the nomination tests must not be collected again.
    _borrowed = nomination_run.NominationRunTests
    _set_up_fixture = _borrowed.setUp
    git = _borrowed.git
    install_fakes = _borrowed.install_fakes
    write_private = _borrowed.write_private
    write_allowlist = _borrowed.write_allowlist
    github = _borrowed.github
    serve_github = _borrowed.serve_github
    command = _borrowed.command
    nominate = _borrowed.nominate
    write_receipt = _borrowed.write_receipt
    bind_fixture_grant = _borrowed.bind_fixture_grant
    admission = _borrowed.admission
    approved = _borrowed.approved
    last_step = _borrowed.last_step
    del _borrowed

    def setUp(self):
        self._set_up_fixture()
        # A HOME of this test's own, so that the session does not depend on what the borrowed setUp holds.
        controller_fixtures.hold_controller(self, checkout=self.root, repository=nomination_run.REPOSITORY,
                                            repository_id=nomination_run.REPOSITORY_ID)

    def test_creation_itself_refuses_state_lost_after_the_runner_checks(self):
        record = Path.home() / _safety_state.RECORD_NAME
        self.assertTrue(record.is_file())
        with controller_command(self.root, command="create", environment=os.environ):
            pass  # the session is valid
        state, target, provider, _ = self.admission(name="lost-after-checks")
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "create")

        def lose_state_then_perform(root, run, operation, action_approval):
            if operation == "create":
                record.unlink()
            return perform(root, run, operation, action_approval)

        executor = Mock(wraps=lose_state_then_perform)
        with self.assertRaisesRegex(ValidationError, "safety state refused: partial") as caught:
            execute(state, self.root, approval, executor, read_provider=provider)
        self.assertNotIn("controller check refused", str(caught.exception))
        executor.assert_called_once()  # the runner's own checks let the step through
        self.assertEqual(self.last_step(read_run(state)), ("create", "refused"))
        self.assertFalse((self.root / "factory" / "jobs" / target).exists())
        self.assertEqual(list((self.root / "factory").rglob(".intake-intent-*")), [])
        self.assertFalse(record.exists())


if __name__ == "__main__":
    unittest.main()
