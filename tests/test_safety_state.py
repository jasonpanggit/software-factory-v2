"""Account safety state: explicit setup, loss, partial state and the replay claim (HOST-06).

Offline. Every test sets HOME to a temporary directory and checks it before anything runs setup, and works on a
temporary checkout holding a copy of factory/bin and factory/config.json. Setup runs as the real command in a
subprocess; a test that needs a fixed time replaces only time.time.
"""

import ast
import contextlib
import io
import json
import os
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _safety_state
import _state_genesis
from _nominated_ledger import claim
from _safety_state import StateError, require_state
from _validation_state import ValidationError
from nomination_fixtures import offline_violations, tree_digest

REPOSITORY_ID = 990001
REPOSITORY = "example/target"
OTHER_ID = 990002
OTHER_REPOSITORY = "example/other-target"
SETUP_TIME = 1000
UNAVAILABLE = "nomination ledger is unavailable; this comment may now be used up"


def block(comment_id=1, created_at=SETUP_TIME + 1, repository_id=REPOSITORY_ID):
    return {"repository_id": repository_id, "comment_id": comment_id, "issue": 30, "created_at": created_at}


class SafetyStateTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tools = Path(temp.name).resolve()
        self.home = self.tools / "home"
        self.home.mkdir()
        self.root = self.checkout("checkout")
        environment = patch.dict(os.environ, {"HOME": str(self.home)})
        environment.start()
        self.addCleanup(environment.stop)
        self.assertTrue(Path.home().is_relative_to(self.tools))  # never the operator's HOME
        self.state = self.home / ".factory-safety-state"
        self.record = self.home / ".software-factory-record.json"
        self.ledger = self.home / ".factory-nomination-ledger"

    def checkout(self, name):
        root = self.tools / name
        shutil.copytree(ROOT / "factory" / "bin", root / "factory" / "bin",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "factory" / "config.json", root / "factory" / "config.json")
        return root

    def command(self, *args, at=None, root=None):
        """The checkout copy's real job command; `at` replaces time.time and nothing else."""
        self.assertTrue(Path.home().is_relative_to(self.tools))
        argv = ["factory/bin/job", *map(str, args)]
        if at is not None:
            argv = ["-c", f"import runpy, sys, time; time.time = lambda: {at}; sys.path.insert(0, 'factory/bin'); "
                          f"sys.argv = {['job', *map(str, args)]!r}; "
                          "runpy.run_path('factory/bin/job', run_name='__main__')"]
        return subprocess.run([sys.executable, "-B", *argv], cwd=root or self.root,
                              env={"HOME": str(self.home), "PATH": os.environ["PATH"]},
                              capture_output=True, text=True, check=False, timeout=60)

    def setup_state(self, *, at=SETUP_TIME, root=None):
        result = self.command("state-setup", REPOSITORY_ID, REPOSITORY, at=at, root=root)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def job(self, root=None):
        """The job script of a checkout copy, loaded in this process."""
        return runpy.run_path(str((root or self.root) / "factory" / "bin" / "job"))

    def claim(self, comment=None, *, root=None, job_id="001-job"):
        return claim(root or self.root, comment or block(), "ab" * 16, job_id,
                     verify_genesis=_state_genesis.verify)

    def require(self, repository_id=REPOSITORY_ID, *, root=None):
        return require_state(root or self.root, repository_id, verify_genesis=_state_genesis.verify)

    def assertState(self, category, function, *args, **kwargs):
        with self.assertRaises(StateError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.category, category)

    def assertClaimRefused(self, comment=None, **kwargs):
        with self.assertRaises(ValidationError) as caught:
            self.claim(comment, **kwargs)
        self.assertEqual(str(caught.exception), UNAVAILABLE)

    def entries(self):
        return sorted(self.ledger.glob("c-*.json"))


class SetupTests(SafetyStateTestCase):
    def test_setup_creates_owner_only_layout(self):
        self.setup_state()
        self.assertEqual(sorted(os.listdir(self.home)),
                         [".factory-nomination-ledger", ".factory-safety-state",
                          ".software-factory-record.json", ".software-factory-state.lock"])
        self.assertEqual(sorted(os.listdir(self.state)), ["events", "genesis"])
        self.assertEqual(os.listdir(self.ledger), ["state.json"])
        [event] = (self.state / "events").iterdir()
        for path in (self.home, *self.home.rglob("*")):
            if path == self.home:
                continue
            self.assertEqual(stat.S_IMODE(path.lstat().st_mode), 0o700 if path.is_dir() else 0o600, path.name)
        record = json.loads(self.record.read_text())
        genesis = _state_genesis.verify(_safety_state.state_directory(),
                                        {"repository_id": REPOSITORY_ID, "repository": REPOSITORY})
        self.assertEqual(_safety_state.state_directory(), self.state)
        self.assertEqual((record["genesis_id"], record["created_at"], record["comment_cutoff"]),
                         (genesis["genesis_id"], SETUP_TIME, SETUP_TIME))
        self.assertEqual(json.loads((self.ledger / "state.json").read_text()),
                         {"version": 1, "genesis_id": genesis["genesis_id"]})
        self.assertEqual({key: value for key, value in json.loads(event.read_text()).items()
                          if key in ("kind", "at", "repository_id")},
                         {"kind": "setup", "at": SETUP_TIME, "repository_id": REPOSITORY_ID})
        self.assertEqual(self.require(), record)

    def test_second_setup_is_refused_and_changes_nothing(self):
        self.setup_state()
        before = tree_digest(self.home)
        for target in ((REPOSITORY_ID, REPOSITORY), (OTHER_ID, OTHER_REPOSITORY)):
            result = self.command("state-setup", *target)
            self.assertEqual(result.returncode, 1)
            self.assertIn("safety state refused: already set up", result.stderr)
        self.assertEqual(tree_digest(self.home), before)

    def test_bad_arguments_create_nothing(self):
        for args in ((REPOSITORY_ID, REPOSITORY, "--comment-cutoff", 1), (REPOSITORY_ID,), (0, REPOSITORY),
                     (REPOSITORY_ID, "not-a-repository"), ("x", REPOSITORY)):
            with self.subTest(args=args):
                self.assertNotEqual(self.command("state-setup", *args).returncode, 0)
                self.assertEqual(os.listdir(self.home), [])

    def test_earlier_in_checkout_state_refuses_setup(self):
        (self.root / "factory" / ".local-state").mkdir()
        result = self.command("state-setup", REPOSITORY_ID, REPOSITORY)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".local-state", result.stderr)
        self.assertEqual(os.listdir(self.home), [])

    def test_cutoff_is_the_time_of_setup_and_refuses_at_both_places(self):
        before = int(time.time())
        self.assertEqual(self.command("state-setup", REPOSITORY_ID, REPOSITORY).returncode, 0)
        cutoff = json.loads(self.record.read_text())["comment_cutoff"]
        self.assertTrue(before <= cutoff <= int(time.time()))
        namespace = self.job()
        for created_at in (1, cutoff - 1, cutoff):
            with self.subTest(created_at=created_at):
                with self.assertRaisesRegex(namespace["Refused"], "comment too old"):
                    namespace["require_safety_state"](block(created_at=created_at))
                self.assertClaimRefused(block(created_at=created_at))
        self.assertEqual(self.entries(), [])
        namespace["require_safety_state"](block(created_at=cutoff + 1))
        self.claim(block(created_at=cutoff + 1))
        self.assertEqual(len(self.entries()), 1)

    def test_claim_without_state_is_refused_and_writes_nothing(self):
        self.assertClaimRefused()
        self.assertState("not set up", self.require)
        namespace = self.job()
        with self.assertRaisesRegex(namespace["Refused"], "not set up"):
            namespace["require_safety_state"](block())
        self.assertEqual(os.listdir(self.home), [])

    def test_a_ledger_problem_is_left_to_the_claim(self):
        self.setup_state()
        shutil.rmtree(self.ledger)
        self.assertState("ledger unavailable", self.require)
        self.job()["require_safety_state"](block())  # the earlier admission check passes it on
        self.assertClaimRefused()
        self.assertFalse(self.ledger.exists())

    def test_setup_then_claim_writes_one_entry(self):
        self.setup_state()
        self.claim()
        [entry] = self.entries()
        self.assertEqual(entry.name, f"c-{REPOSITORY_ID}-1.json")
        self.assertEqual(stat.S_IMODE(entry.stat().st_mode), 0o600)
        self.assertEqual(json.loads(entry.read_text())["state"], json.loads(self.record.read_text())["genesis_id"])
        with self.assertRaisesRegex(ValidationError, "nomination comment was already used"):
            self.claim(job_id="002-job")

    def test_setup_adopts_an_existing_ledger_unchanged(self):
        self.ledger.mkdir(mode=0o700)
        entry = self.ledger / f"c-{REPOSITORY_ID}-7.json"
        entry.write_bytes(b"an entry from before safety state\n")
        entry.chmod(0o600)
        self.setup_state()
        self.assertEqual(entry.read_bytes(), b"an entry from before safety state\n")
        self.assertEqual(stat.S_IMODE(entry.stat().st_mode), 0o600)
        with self.assertRaisesRegex(ValidationError, "nomination comment was already used"):
            self.claim(block(comment_id=7))

    def test_a_shared_existing_ledger_refuses_setup(self):
        self.ledger.mkdir(mode=0o700)
        self.ledger.chmod(0o750)
        result = self.command("state-setup", REPOSITORY_ID, REPOSITORY)
        self.assertEqual(result.returncode, 1)
        self.assertIn("nomination ledger is unavailable", result.stderr)
        self.assertEqual(os.listdir(self.ledger), [])
        self.assertFalse(self.state.exists())
        self.assertFalse(self.record.exists())

    def test_failed_state_directory_sync_publishes_no_record(self):
        namespace = self.job()
        real_fsync = os.fsync

        def fail_on_state_directory(fd):
            if self.state.exists() and os.path.samestat(os.fstat(fd), os.stat(self.state)):
                raise OSError("simulated sync failure")
            real_fsync(fd)

        with patch("os.fsync", fail_on_state_directory):
            with self.assertRaisesRegex(namespace["Refused"], "unreadable"):
                namespace["cmd_state_setup"](REPOSITORY_ID, REPOSITORY)
        self.assertFalse(self.record.exists())
        self.assertState("partial", self.require)
        self.assertClaimRefused()
        with self.assertRaisesRegex(namespace["Refused"], "partial"):
            namespace["cmd_state_setup"](REPOSITORY_ID, REPOSITORY)

    def test_no_entry_is_written_before_home_is_synced(self):
        namespace = self.job()
        real_fsync = os.fsync
        failing = []

        def fail_on_home(fd):
            if failing and os.path.samestat(os.fstat(fd), os.stat(self.home)):
                raise OSError("simulated sync failure")
            real_fsync(fd)

        def publish_then_fail(directory, name, content, **options):
            if name == _safety_state.RECORD_NAME:
                failing.append(True)  # the sync that would make the record durable fails
            return real_write(directory, name, content, **options)

        real_write = _safety_state.write_private
        with patch("os.fsync", fail_on_home), patch("_safety_state.write_private", publish_then_fail), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(namespace["Refused"], "unreadable"):
                namespace["cmd_state_setup"](REPOSITORY_ID, REPOSITORY)
            self.assertTrue(self.record.exists())  # visible, so the setup counts as done
            later = int(time.time()) + 1
            self.assertClaimRefused(block(created_at=later))
            self.assertEqual(self.entries(), [])
        self.claim(block(created_at=later))
        self.assertEqual(len(self.entries()), 1)


class SourceTests(unittest.TestCase):
    def test_setup_is_the_one_creator_and_stays_local(self):
        tree = ast.parse((ROOT / "factory" / "bin" / "job").read_text())

        def calls(node):
            return [getattr(item.func, "id", getattr(item.func, "attr", None))
                    for item in ast.walk(node) if isinstance(item, ast.Call)]

        [setup] = [node for node in ast.walk(tree)
                   if isinstance(node, ast.FunctionDef) and node.name == "cmd_state_setup"]
        self.assertEqual(calls(tree).count("create_genesis"), 1)
        self.assertEqual(calls(setup).count("create_genesis"), 1)
        self.assertEqual({"gh", "gh_json", "git", "run"} & set(calls(setup)), set())
        self.assertEqual(offline_violations((ROOT / "factory" / "bin" / "_safety_state.py").read_text()), [])


if __name__ == "__main__":
    unittest.main()
