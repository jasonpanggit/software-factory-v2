"""`job activate`, the one account-wide switch (plan 12-11, D-15). Fakes, fabricated values, temporary HOMEs only.

Every command under test is the checkout's real `job`, run as a subprocess. Nothing here activates through
`intake_fixtures.activate` except to compare what the two write, and in the cases about an account that was
already switched on while something else ran.
"""

import json
import os
import shutil
import sys
import unittest

from intake_fixtures import (ISSUE, RECORD_NAME, REPOSITORY_ID, WITNESS_NAME, IntakeCase, write_owner)
import _safety_state
from _state_genesis import verify


class ActivationCase(IntakeCase):
    def approve(self, **changes):
        """An owner-only `activate` approval outside the checkout, naming the allowlist."""
        return self.operator_approval("activate", **{"allowlist": str(self.allowlist), **changes})

    def state_of(self):
        return _safety_state.activation_state(str(self.home))

    def written(self):
        """What activation writes: the witness, the store header and the existence record."""
        return [json.loads((self.home / WITNESS_NAME).read_text()),
                json.loads((self.state / "nominations" / "header.json").read_text()),
                json.loads((self.home / RECORD_NAME).read_text())]


class ActivationTracerTests(ActivationCase):
    def test_one_approved_command_activates_and_intake_works_in_the_same_session(self):
        before = (self.home / RECORD_NAME).read_text()
        self.assertEqual(self.state_of(), "inactive")
        approval = self.approve()
        self.ok("activate", approval)
        self.assertFalse(approval.exists())
        self.assertEqual(self.state_of(), "active")
        witness, header, record = self.written()
        self.assertEqual((record["version"], witness["allowlist"], witness["activated_at"]),
                         (2, str(self.allowlist), record["activated_at"]))
        self.assertGreaterEqual(record["activated_at"], self.now)
        _safety_state.require_state(self.root, REPOSITORY_ID, verify_genesis=verify, home=str(self.home))
        self.assertEqual(_safety_state.unfinished_actions(str(self.home)), [])

        # A comment newer than the activation by more than the skew margin, read by the same session.
        self.comments(self.comment(500, created=self.now + 600))
        self.assertIn("comment 500: QUEUED", self.job_at(900, "intake", ISSUE))
        self.assertEqual(self.records(), {500: "QUEUED"})
        self.assert_no_write()

        # The same keys as the test fixture's activation of the same account.
        keys = [sorted(value) for value in (witness, header, record)]
        write_owner(self.home / RECORD_NAME, before)
        (self.home / WITNESS_NAME).unlink()
        shutil.rmtree(self.state / "nominations")
        self.activate()
        self.assertEqual([sorted(value) for value in self.written()], keys)


if __name__ == "__main__":
    unittest.main()
