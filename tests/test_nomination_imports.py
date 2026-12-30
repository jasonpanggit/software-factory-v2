"""Structural guards for the Phase 8 modules, each with a positive control.

A guard that cannot fail proves nothing, so every scan is also run over a
synthetic source that violates it and must report the violation. Offline; AST
scans only, nothing is imported or executed from the sources under test.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (MODULE_RANKS, ROOT, FixtureLimits, acceptance_source_violations,
                                 import_direction_violations, offline_violations, phase8_module_names,
                                 scenario_slug)

BIN = ROOT / "factory" / "bin"


def sources():
    """Every module under factory/bin: the extension-less job script and every .py file."""
    found = {path.stem: path for path in BIN.glob("*.py")}
    found["job"] = BIN / "job"
    return found


class NominationImportGuards(unittest.TestCase):
    def test_import_direction(self):
        phase8 = phase8_module_names()
        self.assertIn("_nomination_store", phase8)
        self.assertEqual([name for name in phase8 if name not in MODULE_RANKS], [])  # no unranked module
        violations = []
        for name, path in sorted(sources().items()):
            violations += import_direction_violations(name, path.read_text())
        self.assertEqual(violations, [])
        # Positive controls: a low rank importing a higher one, and an outsider importing a Phase 8 module.
        self.assertEqual(import_direction_violations("_nomination_provenance", "import _nomination_store\n"),
                         ["_nomination_provenance imports _nomination_store"])
        self.assertEqual(import_direction_violations("_nomination_store", "from _nomination_store import X\n"),
                         ["_nomination_store imports _nomination_store"])
        self.assertEqual(import_direction_violations("_validation_state", "def f():\n    import _state_genesis\n"),
                         ["_validation_state imports _state_genesis"])
        self.assertEqual(import_direction_violations("_nominated_executor", "import _nomination_store\n"),
                         ["_nominated_executor imports _nomination_store"])
        self.assertEqual(import_direction_violations("job", "def f():\n    import _nomination_store\n"), [])
        self.assertEqual(import_direction_violations("_nominated_runner", "import _effect_fence\n"), [])
        self.assertEqual(import_direction_violations("_nomination_store", "import _nomination_provenance\n"), [])

    def test_offline_imports_scan(self):
        violations = []
        for name in phase8_module_names():
            violations += [f"{name} {item}" for item in offline_violations((BIN / f"{name}.py").read_text())]
        self.assertEqual(violations, [])
        self.assertEqual(offline_violations("import socket\n"), ["imports socket"])
        self.assertEqual(offline_violations("from urllib.request import urlopen\n"), ["imports urllib"])
        self.assertEqual(offline_violations("import subprocess\n"), ["imports subprocess"])
        self.assertIn("reads environ", offline_violations("import os\nx = os.environ['A']\n"))
        self.assertIn("reads getenv", offline_violations("import os\nx = os.getenv('A')\n"))
        self.assertIn("imports environment access", offline_violations("from os import environ\n"))
        self.assertEqual(offline_violations("import json\nimport os\nx = os.getuid()\n"), [])

    def test_no_production_acceptance_source(self):
        violations = []
        for name, path in sorted(sources().items()):
            if name in phase8_module_names():
                violations += [f"{name} {item}" for item in acceptance_source_violations(path.read_text())]
        self.assertEqual(violations, [])
        # No factory module at all references the fixture supplier.
        for name, path in sorted(sources().items()):
            self.assertNotIn("FixtureAcceptanceSupplier", path.read_text(), name)
        keys = '{"decision": "ACCEPT", "reference": "x", "risk": "low", "surfaces": []}'
        self.assertEqual(acceptance_source_violations(f"def build(nomination):\n    return {keys}\n"),
                         ["builds the acceptance dict"])
        self.assertEqual(acceptance_source_violations("x = {'surfaces': [], 'risk': 'low', 'reference': 'r', "
                                                      "'decision': 'ACCEPT'}\n"), ["builds the acceptance dict"])
        self.assertEqual(acceptance_source_violations("from nomination_fixtures import FixtureAcceptanceSupplier\n"),
                         ["imports FixtureAcceptanceSupplier"])
        self.assertEqual(acceptance_source_violations("y = fixtures.FixtureAcceptanceSupplier()\n"),
                         ["references FixtureAcceptanceSupplier"])
        self.assertEqual(acceptance_source_violations("x = {'decision': 'ACCEPT', 'risk': 'low'}\n"), [])

    def test_slug_rule(self):
        for name, expected in (("Pull-request comment rejection", "pull_request_comment_rejection"),
                               ("Staged-but-unpublished window", "staged_but_unpublished_window"),
                               ("UNKNOWN outcome", "unknown_outcome")):
            with self.subTest(name=name):
                self.assertEqual(scenario_slug(name), expected)

    def test_fixture_limits_match_declared(self):
        declared = {
            "concurrency": 1, "window_seconds": 900, "skew_margin_seconds": 60, "retention_seconds": 300,
            "tombstone_ceiling": 6, "resume_headroom": 2, "audit_retention": 8, "recovery_attempts_per_job": 3,
            "retry_limit": 2, "wake_up_nominations_per_pass": 3, "wake_up_passes": 1,
            "wake_up_scan_deadline_seconds": 30, "long_wait_audit_seconds": 600}
        actual = {name: getattr(FixtureLimits, name) for name in vars(FixtureLimits)
                  if not name.startswith("_") and type(getattr(FixtureLimits, name)) is int}
        self.assertEqual(actual, declared)
        self.assertEqual(FixtureLimits.limits().window_seconds, 900)


if __name__ == "__main__":
    unittest.main()
