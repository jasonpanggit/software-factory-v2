"""The O-17 flock probes of scripts/check-lock-semantics.py, on temporary directories only.

The control replaces flock in the probing process with a no-op, so the probes are shown to be able to
fail. SCOPE: one host and the filesystem of the temporary directory; nothing about any other.
"""

import contextlib
import importlib.util
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check-lock-semantics.py"
sys.path.insert(0, str(ROOT / "factory" / "bin"))
import _safety_state  # noqa: E402

PROBES = ("second-descriptor-refused", "holder-rerequest-stays-exclusive", "non-holder-refused",
          "other-close-keeps-lock", "inherited-descriptor-keeps-lock", "killed-holder-releases",
          "shared-locks-coexist", "exclusive-refused-under-shared", "shared-refused-under-exclusive")
# Every line the command may print. No field can hold a path.
LINE = re.compile(r"operating system: [\w.+-]+ [\w.+-]+|python: \d+\.\d+\.[\w+]+|filesystem: [\w.-]+"
                  r"|[a-z-]+: (PASS|FAIL)|state device: (DIFFERENT|UNKNOWN)")


class LockSemanticsProbeTests(unittest.TestCase):
    def load(self):
        self.assertTrue(SCRIPT.is_file(), "the lock probe command is missing")
        spec = importlib.util.spec_from_file_location("check_lock_semantics", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def directory(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return temporary.name

    def run_probes(self, module, *arguments):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = module.main(list(arguments))
        return status, output.getvalue().splitlines(), errors.getvalue()

    @staticmethod
    def results(lines):
        return dict(line.split(": ") for line in lines if line.endswith(("PASS", "FAIL")))

    def assert_fixed_fields(self, lines):
        for line in lines:
            self.assertRegex(line, LINE)
            self.assertIsNotNone(LINE.fullmatch(line), line)

    def test_every_probe_passes_and_only_fixed_fields_are_printed(self):
        module = self.load()
        directory = self.directory()
        for name in module.STATE_NAMES:  # existing state on the same device does not stop the probes
            (Path(directory) / name).mkdir()
        status, lines, errors = self.run_probes(module, directory)
        self.assertEqual(self.results(lines), dict.fromkeys(PROBES, "PASS"))
        self.assertEqual((status, errors), (0, ""))
        self.assertEqual([line.split(":")[0] for line in lines[:3]], ["operating system", "python", "filesystem"])
        self.assert_fixed_fields(lines)
        self.assertEqual(sorted(os.listdir(directory)), sorted(module.STATE_NAMES))

    def test_control_a_flock_that_does_not_exclude_is_reported_as_fail(self):
        module = self.load()
        directory = self.directory()
        with mock.patch.object(module.fcntl, "flock", lambda *_arguments: None):
            status, lines, _errors = self.run_probes(module, directory)
        expected = dict.fromkeys(PROBES, "FAIL")
        expected["shared-locks-coexist"] = "PASS"  # the one probe that asks for no exclusion
        self.assertEqual(self.results(lines), expected)
        self.assertEqual(status, 1)
        self.assertEqual(os.listdir(directory), [])

    def test_a_probe_that_raises_is_fail_and_the_directory_is_still_removed(self):
        module = self.load()
        directory = self.directory()

        def broken(*_arguments):
            raise OSError(5, "fabricated failure", "/fabricated/path")

        with mock.patch.object(module.fcntl, "flock", broken):
            status, lines, errors = self.run_probes(module, directory)
        self.assertEqual(self.results(lines), dict.fromkeys(PROBES, "FAIL"))
        self.assertEqual((status, errors), (1, ""))
        self.assert_fixed_fields(lines)
        self.assertEqual(os.listdir(directory), [])

    def test_state_on_another_device_is_never_reported_as_probed(self):
        module = self.load()
        real = os.lstat
        for name in module.STATE_NAMES:
            with self.subTest(name):
                directory = self.directory()
                (Path(directory) / name).mkdir()

                def elsewhere(path, *arguments, **options):
                    found = real(path, *arguments, **options)
                    if os.path.basename(path) == name:
                        return SimpleNamespace(st_dev=found.st_dev + 1)
                    return found

                with mock.patch.object(module.os, "lstat", elsewhere):
                    status, lines, _errors = self.run_probes(module, directory)
                self.assertEqual(status, 1)
                self.assertEqual(lines[-1], "state device: DIFFERENT")
                self.assertEqual(self.results(lines), {})
                self.assertEqual(os.listdir(directory), [name])

    def test_an_unusable_argument_is_refused_without_repeating_it(self):
        module = self.load()
        missing = os.path.join(self.directory(), "missing")
        for arguments in ((), (missing,), (missing, missing)):
            with self.subTest(len(arguments)):
                status, lines, errors = self.run_probes(module, *arguments)
                self.assertEqual((status, lines), (2, []))
                self.assertTrue(errors.startswith(("check-lock-semantics:", "usage:")))
                self.assertNotIn(missing, errors)
        self.assertFalse(os.path.exists(missing))

    def test_the_state_names_are_the_ones_the_safety_state_uses(self):
        self.assertEqual(self.load().STATE_NAMES, (_safety_state.STATE_DIRECTORY, _safety_state.LEDGER))


if __name__ == "__main__":
    unittest.main()
