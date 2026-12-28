"""The deferred legacy report row cannot dispatch work in Phase 05."""

import subprocess
import unittest
from unittest.mock import patch

import _report


class Phase05BoundaryTests(unittest.TestCase):
    def test_legacy_isolation_is_fixed_unknown_without_launching(self):
        with patch.object(subprocess, "Popen") as launch, patch.object(
            _report, "resolve_selector"
        ) as resolve:
            for supplied in (None, (), ({"approved": True},), ("fake.selector",)):
                with self.subTest(supplied=supplied):
                    self.assertEqual(_report._row_for_case(_report.LEGACY_NAME, supplied), {
                        "name": "v0.1 regression isolation",
                        "verdict": "UNKNOWN",
                        "reason": "LEGACY_SCOPE_UNCONFIRMED",
                    })
            launch.assert_not_called()
            resolve.assert_not_called()

    def test_unrelated_exception_is_not_reclassified(self):
        with patch.object(_report, "_legacy_outcome", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                _report._row_for_case(_report.LEGACY_NAME, None)
