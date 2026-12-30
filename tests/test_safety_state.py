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


class ResetTestCase(SafetyStateTestCase):
    def use_home(self, name):
        """Another empty temporary HOME for one case of a loop."""
        self.home = self.tools / name
        self.home.mkdir()
        os.environ["HOME"] = str(self.home)  # restored by the patch.dict of setUp
        self.assertTrue(Path.home().is_relative_to(self.tools))
        self.state = self.home / ".factory-safety-state"
        self.record = self.home / ".software-factory-record.json"
        self.ledger = self.home / ".factory-nomination-ledger"

    def snapshot(self):
        """Contents and modes of everything under HOME."""
        return tree_digest(self.home), sorted((str(path.relative_to(self.home)), path.lstat().st_mode)
                                              for path in self.home.rglob("*"))

    def genesis_id(self):
        return json.loads(self.record.read_text())["genesis_id"]

    def approval(self, repository_id=REPOSITORY_ID, repository=REPOSITORY, **changes):
        """A maintainer approval file for the state as it is now, outside the checkout and HOME."""
        try:
            replaces = _safety_state.read_record()["genesis_id"]
        except StateError:
            replaces = None
        value = {"approved": True, "action": "state-reset", "repository_id": repository_id,
                 "repository": repository, "replaces": replaces, "reason": "state was lost",
                 "no_factory_process_running": True, **changes}
        directory = self.tools / "approvals"
        directory.mkdir(exist_ok=True)
        path = directory / f"reset-{len(list(directory.iterdir()))}.json"
        path.write_text(json.dumps(value))
        path.chmod(0o600)
        return path

    def reset(self, approval, repository_id=REPOSITORY_ID, repository=REPOSITORY, *, at=2 * SETUP_TIME):
        return self.command("state-setup", repository_id, repository, "--reset", approval, at=at)

    def assertReset(self, result, category=None):
        if category is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(f"safety state refused: {category}", result.stderr)


class LossTests(ResetTestCase):
    def damages(self):
        record, genesis, marker = self.record, self.state / "genesis" / "genesis.json", self.ledger / "state.json"

        def symlink_record():
            moved = self.tools / f"moved-record-{self.home.name}"
            record.rename(moved)
            record.symlink_to(moved)

        def recreate_ledger():
            shutil.rmtree(self.ledger)
            self.ledger.mkdir(mode=0o700)

        # name: (damage, category of the state check, category a plain setup gives)
        return {
            "record deleted": (record.unlink, "partial", "partial"),
            "record garbage": (lambda: record.write_text("{"), "unreadable", "already set up"),
            "record altered": (lambda: record.write_text(record.read_text().replace(
                f'"comment_cutoff": {SETUP_TIME}', '"comment_cutoff": 1')), "unreadable", "already set up"),
            "record group-readable": (lambda: record.chmod(0o640), "unreadable", "already set up"),
            "record symlinked": (symlink_record, "unreadable", "already set up"),
            "state directory deleted": (lambda: shutil.rmtree(self.state), "partial", "partial"),
            "genesis record deleted": (genesis.unlink, "partial", "already set up"),
            "genesis record altered": (lambda: genesis.write_text(genesis.read_text().replace(
                str(REPOSITORY_ID), str(OTHER_ID))), "unreadable", "already set up"),
            "ledger deleted": (lambda: shutil.rmtree(self.ledger), "ledger unavailable", "partial"),
            "ledger recreated empty": (recreate_ledger, "ledger unavailable", "partial"),
            "marker altered": (lambda: marker.write_text(json.dumps({"version": 1, "genesis_id": "0" * 32})),
                               "ledger unavailable", "already set up"),
            "ledger shared": (lambda: self.ledger.chmod(0o750), "ledger unavailable", "already set up"),
        }

    def test_each_damage_stops_the_claim_and_setup_and_is_not_repaired(self):
        for index, name in enumerate(list(self.damages())):
            with self.subTest(name):
                self.use_home(f"damage-{index}")
                self.setup_state()
                damage, category, setup_category = self.damages()[name]
                damage()
                before = self.snapshot()
                self.assertState(category, self.require)
                self.assertClaimRefused()
                result = self.command("state-setup", REPOSITORY_ID, REPOSITORY)
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"safety state refused: {setup_category}", result.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_all_records_wiped_together_reads_as_not_set_up(self):
        self.setup_state()
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.assertState("not set up", self.require)
        self.assertClaimRefused()
        self.assertEqual(os.listdir(self.home), [])


class ResetTests(ResetTestCase):
    def test_reset_without_a_valid_approval_changes_nothing(self):
        self.setup_state()
        shutil.rmtree(self.ledger)
        before = self.snapshot()
        cases = {
            "not approved": {"approved": False},
            "a process may be running": {"no_factory_process_running": False},
            "another action": {"action": "state-setup"},
            "another repository id": {"repository_id": OTHER_ID},
            "another repository": {"repository": OTHER_REPOSITORY},
            "replaces not an id": {"replaces": "the old one"},
            "empty reason": {"reason": " "},
            "long reason": {"reason": "x" * 501},
            "extra key": {"note": "x"},
        }
        files = {name: self.approval(**changes) for name, changes in cases.items()}
        missing = self.approval()
        value = json.loads(missing.read_text())
        del value["reason"]
        missing.write_text(json.dumps(value))
        files["missing key"] = missing
        files["not JSON"] = self.approval()
        files["not JSON"].write_text("{")
        files["group-readable"] = self.approval()
        files["group-readable"].chmod(0o640)
        files["symlinked"] = self.tools / "approvals" / "link.json"
        files["symlinked"].symlink_to(self.approval())
        files["inside the checkout"] = self.root / "reset.json"
        shutil.copy2(self.approval(), files["inside the checkout"])
        for name, path in files.items():
            with self.subTest(name):
                self.assertReset(self.reset(path), "approval invalid")
                self.assertTrue(path.exists())
                self.assertEqual(self.snapshot(), before)
        with self.subTest("no file"):
            self.assertReset(self.reset(self.tools / "no-such-approval.json"), "approval invalid")
            self.assertEqual(self.snapshot(), before)
        with self.subTest("no path"):
            self.assertNotEqual(self.command("state-setup", REPOSITORY_ID, REPOSITORY, "--reset").returncode, 0)
            self.assertEqual(self.snapshot(), before)

    def test_a_valid_approval_is_used_at_most_once(self):
        self.setup_state()
        before = self.snapshot()
        healthy = self.approval()
        self.assertReset(self.reset(healthy), "healthy")
        self.assertFalse(healthy.exists())
        for replaces in ("0" * 32, None):
            with self.subTest(replaces=replaces):
                stale = self.approval(OTHER_ID, OTHER_REPOSITORY, replaces=replaces)
                self.assertReset(self.reset(stale, OTHER_ID, OTHER_REPOSITORY), "approval invalid")
                self.assertFalse(stale.exists())
        self.assertEqual(self.snapshot(), before)
        shutil.rmtree(self.ledger)
        used = self.approval()
        copy = self.tools / "approvals" / "copy.json"
        shutil.copy2(used, copy)
        self.assertReset(self.reset(used))
        self.assertFalse(used.exists())
        shutil.rmtree(self.ledger)  # damaged again, so only the replaced id can refuse the copy
        self.assertReset(self.reset(copy), "approval invalid")
        self.assertFalse(copy.exists())

    def test_an_approval_that_cannot_be_deleted_is_not_used(self):
        self.setup_state()
        shutil.rmtree(self.ledger)
        approval = self.approval()
        before = self.snapshot()
        approval.parent.chmod(0o500)
        self.addCleanup(approval.parent.chmod, 0o700)
        self.assertReset(self.reset(approval), "approval invalid")
        self.assertTrue(approval.exists())
        self.assertEqual(self.snapshot(), before)

    def test_a_reset_keeps_the_ledger_and_retires_the_old_state(self):
        self.setup_state()
        self.claim(block(comment_id=1))
        self.claim(block(comment_id=2), job_id="002-job")
        entries = {path.name: path.read_bytes() for path in self.entries()}
        old_id = self.genesis_id()
        old_genesis = (self.state / "genesis" / "genesis.json").read_bytes()
        (self.state / "genesis" / "genesis.json").write_text("{")
        self.assertReset(self.reset(self.approval(reason="genesis record damaged")))
        self.assertEqual({path.name: path.read_bytes() for path in self.entries()}, entries)
        [retired] = self.home.glob(".factory-safety-state.retired-*")
        self.assertEqual((retired / "genesis" / "genesis.json").read_bytes(), b"{")
        self.assertNotEqual(old_genesis, b"{")
        self.assertNotEqual(self.genesis_id(), old_id)
        record = self.require()
        self.assertEqual(record["comment_cutoff"], 2 * SETUP_TIME)
        [event] = [json.loads(path.read_text()) for path in (self.state / "events").iterdir()]
        self.assertEqual((event["kind"], event["at"], event["reason"], event["replaces"], event["retired"]),
                         ("reset", 2 * SETUP_TIME, "genesis record damaged", old_id, retired.name))
        namespace = self.job()
        for created_at in (SETUP_TIME + 1, 2 * SETUP_TIME):
            with self.subTest(created_at=created_at):
                with self.assertRaisesRegex(namespace["Refused"], "comment too old"):
                    namespace["require_safety_state"](block(3, created_at))
                self.assertClaimRefused(block(3, created_at))
        self.claim(block(3, 2 * SETUP_TIME + 1), job_id="003-job")
        with self.assertRaisesRegex(ValidationError, "nomination comment was already used"):
            self.claim(block(1, 2 * SETUP_TIME + 1), job_id="004-job")

    def test_another_repository_needs_a_reset_and_it_is_allowed_on_healthy_state(self):
        self.setup_state()
        self.assertState("target mismatch", self.require, OTHER_ID)
        self.assertReset(self.reset(self.approval(OTHER_ID, OTHER_REPOSITORY), OTHER_ID, OTHER_REPOSITORY))
        self.assertEqual(self.require(OTHER_ID)["repository"], OTHER_REPOSITORY)
        self.assertState("target mismatch", self.require)

    def test_reset_of_a_home_with_no_state(self):
        self.assertReset(self.reset(self.approval()))
        self.assertEqual(self.require()["comment_cutoff"], 2 * SETUP_TIME)
        self.assertTrue((self.home / ".software-factory-reset").exists())
        self.assertEqual(list(self.home.glob(".factory-safety-state.retired-*")), [])

    def test_a_shared_ledger_refuses_reset_and_keeps_its_mode(self):
        self.setup_state()
        self.ledger.chmod(0o750)
        before = self.snapshot()
        self.assertReset(self.reset(self.approval()), "ledger unavailable")
        self.assertEqual(self.snapshot(), before)

    def test_a_held_state_lock_refuses_setup_and_reset(self):
        with _safety_state.locked(exclusive=False):
            result = self.command("state-setup", REPOSITORY_ID, REPOSITORY)
            self.assertIn("safety state refused: busy", result.stderr)
            approval = self.approval()
            self.assertReset(self.reset(approval), "busy")
            self.assertTrue(approval.exists())
        self.assertEqual(os.listdir(self.home), [".software-factory-state.lock"])


class InterruptedResetTests(ResetTestCase):
    def interrupted(self, patcher, repository_id=OTHER_ID, repository=OTHER_REPOSITORY):
        """One approved reset in this process with a failure injected; True when it was refused."""
        namespace = self.job()
        approval = self.approval(repository_id, repository)
        with patcher, contextlib.redirect_stdout(io.StringIO()):
            try:
                namespace["cmd_state_setup"](repository_id, repository, approval=str(approval))
            except namespace["Refused"] as exc:
                self.assertRegex(str(exc), "unreadable|approval invalid")
                return True
        return False

    def check_interrupted_reset(self, comment_id):
        """Plain setup stays refused; claims are refused once the old record is gone; a reset recovers."""
        in_force = self.record.exists()
        before = self.snapshot()
        result = self.command("state-setup", REPOSITORY_ID, REPOSITORY)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.snapshot(), before)
        if in_force:
            self.claim(block(comment_id))
        else:
            self.assertState("partial", self.require)
            self.assertClaimRefused(block(comment_id))
        entries = {path.name: path.read_bytes() for path in self.entries()}
        self.assertReset(self.reset(self.approval(OTHER_ID, OTHER_REPOSITORY), OTHER_ID, OTHER_REPOSITORY))
        self.require(OTHER_ID)
        self.assertEqual({path.name: path.read_bytes() for path in self.entries()}, entries)
        return in_force

    def test_a_failure_after_any_step_leaves_no_fresh_start(self):
        real_sync, real_write = _safety_state._sync, _safety_state.write_private

        def fail_sync(number):
            calls = []

            def sync(path):
                calls.append(path)
                if len(calls) == number:
                    raise OSError("simulated crash")
                real_sync(path)

            return patch("_safety_state._sync", sync)

        def fail_write(matches):
            def write(directory, name, content, **options):
                if matches(name):
                    raise OSError("simulated crash")
                return real_write(directory, name, content, **options)

            return patch("_safety_state.write_private", write)

        def fail_genesis():
            return patch("_state_genesis.create_genesis",
                         side_effect=_state_genesis.GenesisError("unreadable"))

        injections = [("create_genesis", fail_genesis),
                      ("ledger marker", lambda: fail_write(lambda name: name == "state.json")),
                      ("event", lambda: fail_write(lambda name: name.startswith("e-"))),
                      ("record", lambda: fail_write(lambda name: name == _safety_state.RECORD_NAME))]
        outcomes = []

        def case(label, patcher):
            self.use_home(f"crash-{label.replace(' ', '-')}")
            self.setup_state()
            self.claim(block(100))
            if not self.interrupted(patcher):
                return False
            with self.subTest(label):
                # The first sync is the used approval's directory: nothing under HOME has changed yet.
                if label != "sync 1":
                    self.assertTrue((self.home / ".software-factory-reset").exists())
                    outcomes.append((label, self.check_interrupted_reset(101)))
                else:
                    self.require()
            return True

        number = 1
        while case(f"sync {number}", fail_sync(number)):
            number += 1
        self.assertGreaterEqual(number, 8)  # approval, marker, record, rename, new directory, ledger, state
        for label, make in injections:
            self.assertTrue(case(label, make()), label)
        # Only the failure right after the reset marker leaves the old state in force.
        self.assertEqual([label for label, in_force in outcomes if in_force], ["sync 2"])

    def test_lost_ledger_and_interrupted_reset_is_not_a_fresh_home(self):
        self.setup_state()
        shutil.rmtree(self.ledger)
        namespace = self.job()
        approval = self.approval()
        with patch("_safety_state.prepare_state_directory", side_effect=StateError("unreadable")):
            with self.assertRaisesRegex(namespace["Refused"], "unreadable"):
                namespace["cmd_state_setup"](REPOSITORY_ID, REPOSITORY, approval=str(approval))
        for path in (self.record, self.state, self.ledger):
            self.assertFalse(path.exists(), path.name)
        before = self.snapshot()
        result = self.command("state-setup", REPOSITORY_ID, REPOSITORY)
        self.assertIn("safety state refused: partial", result.stderr)
        self.assertEqual(self.snapshot(), before)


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
