"""The parallel test runner is a CI gate: it must not pass when a test fails or does not run."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "run-tests-parallel.py"
PASSING = """import unittest

class Sample(unittest.TestCase):
    def test_one(self):
        pass

    @unittest.skip("not here")
    def test_two(self):
        pass

class SkippedClass(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise unittest.SkipTest("no browser")

    def test_three(self):
        pass
"""


class ParallelRunnerTests(unittest.TestCase):
    def run_over(self, **modules):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "tests").mkdir()
            for name, source in modules.items():
                (Path(directory) / "tests" / f"{name}.py").write_text(source)
            return subprocess.run([sys.executable, "-B", str(RUNNER), "--root", directory, "-j", "2"],
                                  capture_output=True, text=True, timeout=120)

    def test_passing_and_skipped_tests_pass(self):
        result = self.run_over(test_sample=PASSING)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("ran 3 of 3 tests; failed shards 0; skipped 2", result.stdout)

    def test_a_failure_anywhere_fails_the_run(self):
        broken = {
            "a failing test": "import unittest\nclass Bad(unittest.TestCase):\n"
                              "    def test_bad(self):\n        self.fail('no')\n",
            "a module that cannot be imported": "import not_a_module\n",
            "a test that ends its process": "import os, unittest\nclass Gone(unittest.TestCase):\n"
                                            "    def test_gone(self):\n        os._exit(0)\n",
        }
        for name, source in broken.items():
            with self.subTest(name):
                result = self.run_over(test_sample=PASSING, test_broken=source)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("===== FAILED test_broken", result.stdout)

    def test_no_tests_fails_the_run(self):
        self.assertNotEqual(self.run_over().returncode, 0)


if __name__ == "__main__":
    unittest.main()
