"""Session claim, command lock, composite check, runner lease and session commands (HOST-03, HOST-05; plans 11-01
and 11-02).

Offline. Every test sets HOME to a temporary directory, creates real safety state with `job state-setup` and uses
real child processes for every lock case. Nothing here is connected to a running factory command.
"""

import contextlib
import fcntl
import io
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _controller_claim
import _intake_admission
import _safety_state
import test_safety_state as safety  # a module import: its TestCases must not be collected here
from _controller_claim import ClaimError
from _nominated_runner import ControllerRefused, controller_command, controller_run_lease, require_state_origin
from _safety_state import StateError
from _validation_state import PreDispatchRefused, ValidationError, locked_run

CODE = ROOT / "factory" / "bin"
TARGET = {"repository_id": safety.REPOSITORY_ID, "repository": safety.REPOSITORY}
TOKEN_A, TOKEN_B = "a" * 64, "b" * 64
ORIGIN = f"https://github.com/{safety.REPOSITORY}.git"
PREFIX = "controller check refused: "

# A real process that runs the real check. argv: code directory, checkout, mode, then mode arguments.
CHILD = r"""
import json, os, subprocess, sys, time
from pathlib import Path
code, checkout, mode, *rest = sys.argv[1:]
sys.path.insert(0, code)
import _controller_claim
from _nominated_runner import controller_command
from _validation_state import ValidationError

given = {name: os.environ.get(name) for name in ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND")}


def passed_on():
    values = {name: value for name, value in given.items() if value is not None}
    return {**os.environ, **values}


def wait_for(path):
    end = time.monotonic() + 60
    while not os.path.exists(path):
        if time.monotonic() > end:
            sys.exit("timed out")
        time.sleep(0.01)


def publish(path, value):
    Path(path + ".part").write_text(json.dumps(value))
    os.replace(path + ".part", path)


try:
    command = rest[0] if mode == "check" and rest else "sync"
    with controller_command(checkout, command=command, environment=os.environ):
        if mode == "check":
            print("ok")
        elif mode == "grandchild":
            result = subprocess.run([sys.executable, "-B", "-c", sys.orig_argv[3], code, checkout, "check"],
                                    env=passed_on(), capture_output=True, text=True, timeout=60)
            print(result.stdout.strip())
        elif mode == "hold":
            ready, go = rest
            publish(ready, {"pid": os.getpid(), "nonce": _controller_claim.command_nonce()})
            wait_for(go)
        elif mode == "parent":
            ready, go = rest
            given["FACTORY_CONTROLLER_COMMAND"] = _controller_claim.command_nonce()
            subprocess.run([sys.executable, "-B", "-c", sys.orig_argv[3], code, checkout, "hold", ready, go],
                           env=passed_on(), timeout=120)
except ValidationError as error:
    print(error)
"""


class SessionTestCase(safety.SafetyStateTestCase):
    def setUp(self):
        super().setUp()
        for cleanup in (_controller_claim.forget_session, _controller_claim.reset_claim):
            cleanup()
            self.addCleanup(cleanup)
        os.environ.pop("GH_REPO", None)  # restored by the patch.dict of the base setUp
        self.claim_directory = self.state / "controller"
        self.addCleanup(lambda: self.claim_directory.is_dir() and not self.claim_directory.is_symlink()
                        and os.chmod(self.claim_directory, 0o700))
        self.processes = []
        self.addCleanup(self.reap)
        self.count = 0

    def reap(self):
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=30)

    # ---- state and session ---------------------------------------------------

    def create_record(self):
        self.setup_state()
        genesis_id = json.loads(self.record.read_text())["genesis_id"]
        _controller_claim.create_session_record(self.state, TARGET, genesis_id=genesis_id)

    def start(self, token=TOKEN_A, *, checkout=None, code=CODE, may_start=lambda record: True, at=2000):
        return _controller_claim.start_session(
            self.state, TARGET, _controller_claim.session_digest(token), clock=lambda: at,
            checkout=str(checkout or self.root), pins=_controller_claim.code_digest(code), may_start=may_start)

    def claim_session(self, token=TOKEN_A, **kwargs):
        self.create_record()
        return self.start(token, **kwargs)

    def claim_record(self):
        return json.loads((self.claim_directory / "claim.json").read_text())

    def rewrite_claim(self, **changes):
        path = self.claim_directory / "claim.json"
        path.write_text(json.dumps({**self.claim_record(), **changes}))

    def env(self, token=TOKEN_A, **more):
        return {"HOME": str(self.home), "FACTORY_CONTROLLER": token, **more}

    def check(self, token=TOKEN_A, *, command="sync", environment=None, checkout=None, **kwargs):
        return controller_command(checkout or self.root, command=command,
                                  environment=self.env(token) if environment is None else environment, **kwargs)

    def lease(self, token=TOKEN_A, *, repository=safety.REPOSITORY, environment=None, **kwargs):
        return controller_run_lease(self.root, repository,
                                    self.env(token) if environment is None else environment, **kwargs)

    def assertRefused(self, text, manager=None):
        with self.assertRaises(ControllerRefused) as caught:
            with (manager if manager is not None else self.check()):
                self.fail("the check passed")
        self.assertTrue(str(caught.exception).startswith(PREFIX), str(caught.exception))
        self.assertIn(text, str(caught.exception))

    def assertClaimError(self, category, function, *args, **kwargs):
        with self.assertRaises(ClaimError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.category, category)

    def assertStateBusy(self):
        with self.assertRaises(StateError) as caught:
            with _safety_state.locked(exclusive=True):
                pass
        self.assertEqual(caught.exception.category, "busy")

    def listing(self):
        found = []
        for directory, names, files in os.walk(self.home):
            found += [os.path.relpath(os.path.join(directory, name), self.home) for name in (*names, *files)]
        return sorted(found)

    # ---- real processes ------------------------------------------------------

    def child_env(self, token=TOKEN_A, nonce=None):
        values = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        if token is not None:
            values["FACTORY_CONTROLLER"] = token
        if nonce is not None:
            values["FACTORY_CONTROLLER_COMMAND"] = nonce
        return values

    def argv(self, mode, *rest, code=CODE):
        return [sys.executable, "-B", "-c", CHILD, str(code), str(self.root), mode, *map(str, rest)]

    def child(self, mode="check", *rest, token=TOKEN_A, nonce=None, code=CODE):
        result = subprocess.run(self.argv(mode, *rest, code=code), env=self.child_env(token, nonce),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def wait_for(self, predicate, what):
        end = time.monotonic() + 60
        while not predicate():
            self.assertLess(time.monotonic(), end, what)
            time.sleep(0.01)

    def holder(self, mode="hold", *, token=TOKEN_A, nonce=None):
        """A process inside a checked command. Returns (process, what the holding process published, go file)."""
        self.count += 1
        ready, go = self.tools / f"ready-{self.count}", self.tools / f"go-{self.count}"
        process = subprocess.Popen(self.argv(mode, ready, go), env=self.child_env(token, nonce),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.processes.append(process)
        self.addCleanup(go.touch)
        self.wait_for(lambda: ready.exists() or process.poll() is not None, "holder did not start")
        self.assertTrue(ready.exists(), "holder was refused")
        return process, json.loads(ready.read_text()), go

    def finish(self, process, go):
        go.touch()
        process.communicate(timeout=60)

    def orphan(self, token=TOKEN_A):
        """A factory child that outlives its killed parent. Returns (published, go file)."""
        process, published, go = self.holder("parent", token=token)
        process.kill()
        process.wait(timeout=30)
        return published, go

    def wait_until_gone(self, pid):
        def gone():
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            return False

        self.wait_for(gone, "the orphan did not exit")

    def git(self, *args, cwd=None):
        result = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                                cwd=cwd or self.root, env={"HOME": str(self.home), "PATH": os.environ["PATH"]},
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def git_checkout(self, origin=ORIGIN):
        self.git("init", "-q")
        self.git("remote", "add", "origin", origin)

    def job_record(self, **changes):
        return {"id": "001-job", "issue_url": f"https://github.com/{safety.REPOSITORY}/issues/1",
                "started": "2026-01-02T03:04:05Z", "stage": "build", **changes}


# ---- the claim record --------------------------------------------------------


class SessionRecordTests(SessionTestCase):
    def test_creating_the_record_writes_its_witness_lock_files_and_takeover_run_record(self):
        self.create_record()
        self.assertEqual(sorted(os.listdir(self.claim_directory)),
                         ["children.lock", "claim.json", "claim.lock", "takeover-run.json"])
        self.assertEqual(os.listdir(self.state / "witness"), ["claim"])
        for name in ("children.lock", "claim.json", "claim.lock", "takeover-run.json"):
            self.assertEqual((self.claim_directory / name).stat().st_mode & 0o777, 0o600, name)
        run = json.loads((self.claim_directory / "takeover-run.json").read_text())
        self.assertEqual((set(run), run["version"], len(run["id"])), ({"version", "id"}, 1, 32))
        self.assertEqual(self.claim_record()["epoch"], 0)

    def test_a_lost_record_is_never_created_again(self):
        self.create_record()
        genesis_id = self.claim_record()["genesis_id"]
        self.assertClaimError("already initialized", _controller_claim.create_session_record, self.state, TARGET,
                              genesis_id=genesis_id)
        (self.claim_directory / "claim.json").unlink()
        before = self.listing()
        self.assertClaimError("record unreadable", _controller_claim.create_session_record, self.state, TARGET,
                              genesis_id=genesis_id)
        self.assertEqual(self.listing(), before)

    def test_start_records_the_session_and_does_not_touch_the_held_claim(self):
        record = self.claim_session()
        self.assertEqual(record, self.claim_record())
        self.assertEqual((record["epoch"], record["controller_id"], record["checkout"], record["released_at"],
                          record["acquired_at"], record["pins"]),
                         (1, _controller_claim.session_digest(TOKEN_A), str(self.root), None, 2000,
                          _controller_claim.code_digest(CODE)))
        self.assertNotIn(TOKEN_A, (self.claim_directory / "claim.json").read_text())
        self.assertIsNone(_controller_claim.held_state_root())
        self.assertEqual(_controller_claim.session_record(self.state, TARGET), record)

    def test_only_an_unclaimed_or_released_record_can_be_started(self):
        self.claim_session()
        before = self.claim_record()
        self.assertClaimError("transfer not authorized", self.start, TOKEN_B)
        self.assertEqual(self.claim_record(), before)
        for may_start in (lambda record: False, lambda record: 1, lambda record: 1 / 0):
            self.rewrite_claim(released_at=3000)
            self.assertClaimError("transfer not authorized", self.start, TOKEN_B, may_start=may_start)
            self.assertEqual(self.claim_record(), {**before, "released_at": 3000})
        seen = []
        record = self.start(TOKEN_B, may_start=lambda value: seen.append(value) or True)
        self.assertEqual((record["epoch"], record["released_at"], seen[0]["checkout"]),
                         (2, None, str(self.root)))

    def test_tokens_digests_and_record_shapes(self):
        token = _controller_claim.new_token()
        self.assertRegex(token, r"\A[a-f0-9]{64}\Z")
        self.assertNotEqual(token, _controller_claim.new_token())
        for bad in (None, "", "A" * 64, "a" * 63, "g" * 64, b"a" * 64):
            self.assertClaimError("invalid argument", _controller_claim.session_digest, bad)
        self.claim_session()
        good = self.claim_record()
        for changes in ({"checkout": "relative"}, {"checkout": "/" + "x" * 1024}, {"released_at": 0},
                        {"released_at": True}, {"pins": "1" * 63}, {"extra": 1}):
            with self.subTest(changes=changes):
                (self.claim_directory / "claim.json").write_text(json.dumps({**good, **changes}))
                self.assertClaimError("record unreadable", _controller_claim.session_record, self.state, TARGET)
        (self.claim_directory / "claim.json").write_text(json.dumps({k: v for k, v in good.items() if k != "pins"}))
        self.assertClaimError("record unreadable", _controller_claim.session_record, self.state, TARGET)

    def test_a_record_too_large_to_read_back_is_not_written(self):
        self.create_record()
        before = self.claim_record()
        self.assertClaimError("invalid argument", self.start, checkout="/" + "\u00e9" * 1000)
        self.assertEqual(self.claim_record(), before)

    def test_require_session_reports_in_order(self):
        record = self.claim_session()
        digest, pins = record["controller_id"], record["pins"]
        require = _controller_claim.require_session
        require(record, digest, checkout=str(self.root), pins=pins)
        require(record, digest, checkout=str(self.root), pins=None)
        other = _controller_claim.session_digest(TOKEN_B)
        self.assertClaimError("released", require, {**record, "released_at": 1}, other, checkout="/x", pins="0")
        self.assertClaimError("not holder", require, record, other, checkout="/x", pins="0")
        self.assertClaimError("checkout mismatch", require, record, digest, checkout="/x", pins="0")
        self.assertClaimError("code changed", require, record, digest, checkout=str(self.root), pins="0" * 64)

    def test_the_code_digest_counts_source_files_only(self):
        directory = self.tools / "code"
        directory.mkdir()
        (directory / "_a.py").write_text("a\n")
        (directory / "job").write_text("b\n")
        first = _controller_claim.code_digest(directory)
        (directory / ".DS_Store").write_text("x")
        (directory / ".job.swp").write_text("x")
        (directory / "notes.txt").write_text("x")
        (directory / "__pycache__").mkdir()
        self.assertEqual(_controller_claim.code_digest(directory), first)
        for name in ("_a.py", "job"):
            (directory / name).write_text("changed\n")
            self.assertNotEqual(_controller_claim.code_digest(directory), first)
            (directory / name).write_text("a\n" if name == "_a.py" else "b\n")
        self.assertEqual(_controller_claim.code_digest(directory), first)
        (directory / "new.py").write_text("")
        self.assertNotEqual(_controller_claim.code_digest(directory), first)


# ---- the composite check -----------------------------------------------------


class CheckTests(SessionTestCase):
    def test_one_session_holds_the_target(self):
        self.claim_session()
        with self.check() as lease:
            self.assertEqual((Path(lease.home), lease.state_root), (self.home, self.state))
            self.assertEqual(lease.record["repository"], safety.REPOSITORY)
            self.assertEqual(lease.claim["controller_id"], _controller_claim.session_digest(TOKEN_A))
            self.assertEqual(_controller_claim.active_command_state(),
                             {"state_root": self.state, "record": lease.record})
            self.assertRegex(_controller_claim.command_nonce(), r"\A[a-f0-9]{32}\Z")
            self.assertEqual((self.claim_directory / "command.nonce").read_text(),
                             _controller_claim.command_nonce())
            self.assertEqual((self.claim_directory / "command.nonce").stat().st_mode & 0o777, 0o600)
            self.assertIn("controller busy", self.child())
        self.assertIsNone(_controller_claim.command_nonce())
        self.assertIsNone(_controller_claim.active_command_state())
        before = self.listing()
        self.assertRefused("not the controller", self.check(TOKEN_B))
        self.assertEqual(self.listing(), before)
        self.assertEqual(self.child(), "ok")

    def test_a_command_is_reentrant_in_one_process(self):
        self.claim_session()
        environment = self.env()
        with self.check(environment=environment):
            nonce = _controller_claim.command_nonce()
            with self.check(environment={"HOME": str(self.home)}):
                self.assertEqual(_controller_claim.command_nonce(), nonce)
            self.assertEqual(_controller_claim.command_nonce(), nonce)
            self.assertIsNotNone(_controller_claim.active_command_state())
            self.assertRefused("not the controller", self.check(TOKEN_B))
            self.assertIn("controller busy", self.child())
            (self.claim_directory / "claim.lock").unlink()
            self.assertRefused("claim lost", self.check())

    def test_factory_children_and_grandchildren_pass_while_the_parent_holds_the_lock(self):
        self.claim_session()
        with self.check():
            nonce = _controller_claim.command_nonce()
            self.assertEqual(self.child(nonce=nonce), "ok")
            self.assertEqual(self.child("grandchild", nonce=nonce), "ok")
            self.assertIn("controller busy", self.child(nonce="0" * 32))
            self.assertIn("not the controller", self.child(token=TOKEN_B, nonce=nonce))
        self.assertIn("claim lost", self.child(nonce=nonce))
        with self.check():
            self.assertNotEqual(_controller_claim.command_nonce(), nonce)
            self.assertIn("controller busy", self.child(nonce=nonce))

    def test_a_shared_probe_of_another_child_is_not_the_owner(self):
        self.claim_session()
        with self.check():
            nonce = _controller_claim.command_nonce()
        probe = os.open(self.claim_directory / "claim.lock", os.O_RDONLY)
        self.addCleanup(os.close, probe)
        fcntl.flock(probe, fcntl.LOCK_SH)
        self.assertIn("claim lost", self.child(nonce=nonce))

    def test_the_nonce_is_replaced_while_the_child_lock_is_held_exclusively(self):
        self.claim_session()
        observed, real = [], os.replace

        def replace(source, destination, **kwargs):
            if destination == "command.nonce":
                probe = os.open(self.claim_directory / "children.lock", os.O_RDONLY)
                try:
                    fcntl.flock(probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    observed.append("free")
                except BlockingIOError:
                    observed.append("held")
                finally:
                    os.close(probe)
            return real(source, destination, **kwargs)

        with patch.object(os, "replace", side_effect=replace):
            with self.check():
                pass
        self.assertEqual(observed, ["held"])

    def test_a_child_that_outlives_its_parent_keeps_the_child_lock(self):
        self.claim_session()
        published, go = self.orphan()
        self.assertIn("controller busy", self.child())
        self.assertRefused("controller busy")
        self.assertStateBusy()
        with self.assertRaises(ClaimError) as caught:
            with _controller_claim.no_children(self.state):
                pass
        self.assertEqual(caught.exception.category, "contended")
        go.touch()
        self.wait_until_gone(published["pid"])
        with self.check():
            self.assertNotEqual(_controller_claim.command_nonce(), published["nonce"])
        with _controller_claim.no_children(self.state):
            self.assertRefused("controller busy")

    def test_the_account_state_stays_locked_whatever_the_claim_files_are(self):
        self.claim_session()
        damage = {"claim.lock removed": lambda: (self.claim_directory / "claim.lock").unlink(),
                  "children.lock removed": lambda: (self.claim_directory / "children.lock").unlink(),
                  "claim directory mode 0": lambda: os.chmod(self.claim_directory, 0)}
        for label, harm in damage.items():
            for holder in ("command", "orphan", "lease"):
                with self.subTest(label, holder=holder):
                    if holder == "command":
                        with self.check():
                            harm()
                            self.assertStateBusy()
                    elif holder == "lease":
                        with self.lease():
                            harm()
                            self.assertStateBusy()
                    else:
                        published, go = self.orphan()
                        harm()
                        self.assertStateBusy()
                        go.touch()
                        self.wait_until_gone(published["pid"])
                    os.chmod(self.claim_directory, 0o700)
                    for name in ("claim.lock", "children.lock"):
                        os.close(os.open(self.claim_directory / name, os.O_WRONLY | os.O_CREAT, 0o600))
                    with _safety_state.locked(exclusive=True):
                        pass

    def test_a_held_reset_lock_refuses_commands_and_leases(self):
        self.claim_session()
        with _safety_state.locked(exclusive=True):
            self.assertRefused("busy")
            self.assertRefused("busy", self.lease())

    def test_a_missing_lock_file_is_never_created(self):
        self.claim_session()
        for name in ("claim.lock", "children.lock"):
            with self.subTest(name):
                (self.claim_directory / name).unlink()
                self.assertRefused("record unreadable")
                self.assertFalse((self.claim_directory / name).exists())
                os.close(os.open(self.claim_directory / name, os.O_WRONLY | os.O_CREAT, 0o600))

    def test_a_killed_command_frees_the_lock_and_keeps_the_claim(self):
        self.claim_session()
        process, _, _ = self.holder()
        self.assertRefused("controller busy")
        process.kill()
        process.wait(timeout=30)
        self.assertRefused("not the controller", self.check(TOKEN_B))
        with self.check():
            pass

    def test_gh_is_bound_to_the_state_repository(self):
        self.claim_session()
        for old in (None, "github.com/someone/else"):
            with self.subTest(old=old):
                if old is not None:
                    os.environ["GH_REPO"] = old
                with self.check():
                    self.assertEqual(os.environ["GH_REPO"], f"github.com/{safety.REPOSITORY}")
                self.assertEqual(os.environ.get("GH_REPO"), old)
                with self.assertRaises(KeyError):
                    with self.check():
                        raise KeyError("body")
                self.assertEqual(os.environ.get("GH_REPO"), old)

    def test_the_token_and_nonce_leave_the_environment_for_the_command(self):
        self.claim_session()
        _, published, go = self.holder()
        self.addCleanup(go.touch)
        os.environ.update(FACTORY_CONTROLLER=TOKEN_A, FACTORY_CONTROLLER_COMMAND=published["nonce"])
        with self.check(environment=os.environ):
            self.assertNotIn("FACTORY_CONTROLLER", os.environ)
            self.assertNotIn("FACTORY_CONTROLLER_COMMAND", os.environ)
            with self.check(environment=os.environ):
                self.assertEqual(_controller_claim.command_nonce(), published["nonce"])
        self.assertEqual((os.environ["FACTORY_CONTROLLER"], os.environ["FACTORY_CONTROLLER_COMMAND"]),
                         (TOKEN_A, published["nonce"]))
        del os.environ["FACTORY_CONTROLLER_COMMAND"]
        self.assertRefused("controller busy", self.check(environment=os.environ))
        self.assertEqual(os.environ["FACTORY_CONTROLLER"], TOKEN_A)

    def test_no_token_no_home_or_no_state_refuses_and_writes_nothing(self):
        self.claim_session()
        empty = self.tools / "empty-home"
        empty.mkdir()
        cases = (
            ("no token", {"HOME": str(self.home)}, "no controller session"),
            ("empty token", self.env(""), "no controller session"),
            ("malformed token", self.env("a" * 63), "no controller session"),
            ("no HOME", {"FACTORY_CONTROLLER": TOKEN_A}, "home not set"),
            ("empty HOME", self.env(HOME=""), "home not set"),
            ("relative HOME", self.env(HOME="home"), "home not set"),
            ("HOME without state", self.env(HOME=str(empty)), "safety state refused: not set up"),
        )
        before = self.listing()
        for label, environment, text in cases:
            with self.subTest(label):
                self.assertRefused(text, self.check(environment=environment))
                if label != "HOME without state":
                    self.assertRefused(text, self.lease(environment=environment))
                self.assertEqual((self.listing(), os.listdir(empty)), (before, []))

    def test_nothing_under_home_is_read_before_the_session(self):
        with patch.object(_safety_state, "read_record", side_effect=AssertionError("read")):
            self.assertRefused("no controller session", self.check(environment={"HOME": str(self.home)}))

    def test_an_adopted_session_needs_no_home_in_the_environment(self):
        self.claim_session()
        digest = _controller_claim.session_digest(TOKEN_A)
        _controller_claim.adopt_session(self.state, TARGET, digest, home=str(self.home))
        self.assertEqual(_controller_claim.adopted_session(),
                         {"state_root": self.state, "target": TARGET, "digest": digest, "home": str(self.home)})
        del os.environ["HOME"]  # restored by the patch.dict of setUp
        refuse = AssertionError("the account home was asked for")
        with patch.object(Path, "home", side_effect=refuse), patch.object(pwd, "getpwuid", side_effect=refuse):
            with self.check(environment=os.environ, verify_origin=False):
                pass
            with self.check(environment={}):
                pass
            with self.lease(environment=os.environ) as lease:
                lease.confirm()
            self.assertRefused("not the controller", self.check(environment={"FACTORY_CONTROLLER": TOKEN_B}))
            with self.check(environment={"FACTORY_CONTROLLER": TOKEN_A}):
                pass
        _controller_claim.forget_session()
        self.assertIsNone(_controller_claim.adopted_session())
        self.assertRefused("no controller session", self.check(environment={}))

    def test_an_adopted_session_for_another_target_is_refused(self):
        self.claim_session()
        _controller_claim.adopt_session(self.state, {**TARGET, "repository": safety.OTHER_REPOSITORY},
                                        _controller_claim.session_digest(TOKEN_A), home=str(self.home))
        self.assertRefused("target mismatch", self.check(environment={}))

    def test_the_age_of_a_claim_has_no_effect(self):
        self.claim_session()
        self.rewrite_claim(acquired_at=1)
        self.assertRefused("not the controller", self.check(TOKEN_B))
        with self.check():
            pass

    def test_another_checkout_a_release_and_a_pause_are_refused(self):
        self.claim_session()
        other = self.checkout("other")
        self.assertRefused("checkout mismatch", self.check(checkout=other))
        self.rewrite_claim(released_at=5)
        self.assertRefused("released")
        self.rewrite_claim(released_at=None)
        pause = {"version": 1, "at": 1, "jobs": [], "kinds": ["state divergence"]}
        for content in (json.dumps(pause), "junk"):
            path = self.claim_directory / "shared-pause.json"
            path.touch(mode=0o600)
            path.write_text(content)
            self.assertRefused("shared pause")
            for command in ("reconcile", "clear-pause", "abandon", "controller-release", "record-verified-merge"):
                with self.check(command=command):
                    pass

    def test_a_changed_source_file_is_refused_except_for_release(self):
        code = self.root / "factory" / "bin"
        self.claim_session(code=code)
        self.assertEqual(self.child(code=code), "ok")
        (code / ".DS_Store").write_text("x")
        self.assertEqual(self.child(code=code), "ok")
        with (code / "_worktree.py").open("a") as stream:
            stream.write("# changed\n")
        self.assertEqual(self.child(code=code), PREFIX + "controller claim refused: code changed")
        self.assertEqual(self.child("check", "controller-release", code=code), "ok")

    def test_lost_safety_state_is_refused_with_its_category(self):
        self.claim_session()
        (self.ledger / "state.json").unlink()
        self.assertRefused("nomination ledger is unavailable")
        self.record.unlink()
        self.assertRefused("safety state refused: partial")


# ---- the origin --------------------------------------------------------------


class OriginTests(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.claim_session()
        self.git_checkout()

    def configure(self, *pairs):
        original = (self.root / ".git" / "config").read_text()
        self.addCleanup((self.root / ".git" / "config").write_text, original)
        for key, value in pairs:
            self.git("config", "--add", key, value)
        return original

    def test_the_state_repository_and_local_rewrites_are_accepted(self):
        local = self.tools / "local.git"
        accepted = {
            "https": (),
            "https with a user name": (("remote.origin.url", ORIGIN),),
            "scp form": (("remote.origin.url", f"git@github.com:{safety.REPOSITORY}.git"),),
            "ssh form, other case": (("remote.origin.url", f"ssh://git@github.com/{safety.REPOSITORY.upper()}"),),
            "insteadOf to a local path": ((f"url.{local}.insteadOf", ORIGIN),),
            "insteadOf to a file url": ((f"url.file://{local}.insteadOf", ORIGIN),),
        }
        config = self.root / ".git" / "config"
        original = config.read_text()
        for label, pairs in accepted.items():
            with self.subTest(label):
                config.write_text(original)
                if label == "https with a user name":
                    self.git("remote", "set-url", "origin", f"https://someone@github.com/{safety.REPOSITORY}")
                elif label.startswith(("scp", "ssh")):
                    self.git("remote", "set-url", "origin", pairs[0][1])
                else:
                    for key, value in pairs:
                        self.git("config", key, value)
                with self.check(verify_origin=True):
                    pass

    def test_a_missing_foreign_or_rewritten_origin_is_refused(self):
        refused = {
            "another repository": ("set-url", "https://github.com/example/other-target.git"),
            "another host": ("set-url", "https://gitlab.com/example/target.git"),
            "an SSH host alias": ("set-url", "git@work:example/target.git"),
            "a local raw url": ("set-url", str(self.tools / "local.git")),
            "a host hidden by a fragment": ("set-url", "https://evil.invalid#@github.com/example/target"),
            "insteadOf to another repository": ("url.https://github.com/evil/other.git.insteadOf", ORIGIN),
            "insteadOf to another host": ("url.https://evil.invalid/.insteadOf", "https://github.com/"),
            "pushInsteadOf to another host": ("url.ssh://git@evil.invalid/.pushInsteadOf", "https://github.com/"),
            "a push URL": ("remote.origin.pushurl", ORIGIN),
            "a second URL": ("add", "https://github.com/evil/other.git"),
        }
        config = self.root / ".git" / "config"
        original = config.read_text()
        for label, (key, value) in refused.items():
            with self.subTest(label):
                config.write_text(original)
                if key == "set-url":
                    self.git("remote", "set-url", "origin", value)
                elif key == "add":
                    self.git("config", "--add", "remote.origin.url", value)
                else:
                    self.git("config", key, value)
                with self.assertRaises(ControllerRefused) as caught:
                    require_state_origin(self.root, safety.REPOSITORY)
                self.assertIn("origin", str(caught.exception))
                self.assertNotIn("evil", str(caught.exception))
                self.assertRefused("origin", self.check(verify_origin=True))
                self.assertNotIn("GH_REPO", os.environ)
                with self.check():  # without verify_origin the origin is not read
                    pass
        config.write_text(original)
        self.git("remote", "remove", "origin")
        self.assertRefused("origin", self.check(verify_origin=True))

    def worktree(self):
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        self.git("config", "extensions.worktreeConfig", "true")
        path = self.root / ".worktrees" / "001-job"
        self.git("worktree", "add", "-q", "-b", "factory/001-job", str(path))
        return path

    def test_a_job_worktree_with_its_own_push_url_is_refused(self):
        path = self.worktree()
        self.git("config", "--worktree", "remote.origin.pushurl", "https://github.com/evil/other.git", cwd=path)
        job = self.job_record(worktree=str(path))
        with self.check(verify_origin=True) as lease:
            require_state_origin(self.root, safety.REPOSITORY)
            with self.assertRaises(ControllerRefused) as caught:
                lease.require_job(job, command="merge")
            self.assertIn("origin", str(caught.exception))
            lease.require_job(job, command="abandon")
        with self.check() as lease:  # only a command that checks the origin checks the worktree's
            lease.require_job(job, command="merge")

    def test_a_worktree_without_its_git_file_resolves_to_the_checkout(self):
        path = self.worktree()
        (path / ".git").unlink()
        job = self.job_record(worktree=str(path))
        with self.check(verify_origin=True) as lease:
            lease.require_job(job, command="merge")
            self.git("config", "remote.origin.pushurl", "https://github.com/evil/other.git")
            with self.assertRaises(ControllerRefused):
                lease.require_job(job, command="merge")
            lease.require_job(self.job_record(worktree=str(self.root / ".worktrees" / "gone")), command="merge")
            with self.assertRaises(ControllerRefused):
                lease.require_job(self.job_record(worktree="relative"), command="merge")


# ---- the job check -----------------------------------------------------------


class RequireJobTests(SessionTestCase):
    def assertJobRefused(self, lease, text, job, command="advance", **kwargs):
        with self.assertRaises(ControllerRefused) as caught:
            lease.require_job(job, command=command, **kwargs)
        self.assertIn(text, str(caught.exception))

    def test_issue_age_stage_and_builder_rules(self):
        self.claim_session()
        with self.check() as lease:
            lease.require_job(self.job_record(), command="advance")
            lease.require_job(self.job_record(issue_url=f"https://GitHub.com/{safety.REPOSITORY.upper()}/issues/7"),
                              command="advance")
            absent = self.job_record()
            del absent["started"], absent["issue_url"]
            lease.require_job(absent, command="advance")
            for url in ("https://github.com/example/other-target/issues/1",
                        f"https://github.com/{safety.REPOSITORY}/pull/1", None):
                job = self.job_record(issue_url=url)
                self.assertJobRefused(lease, "not an issue of the state repository", job)
                lease.require_job(job, command="abandon")
            # created_at is safety.SETUP_TIME, 1000 seconds after the epoch.
            lease.require_job(self.job_record(started="1970-01-01T00:16:40Z"), command="advance")
            for started in ("1970-01-01T00:16:39Z", "yesterday", "2026-1-2T03:04:05Z", "2026-13-02T03:04:05Z",
                            None, 5):
                with self.subTest(started=started):
                    job = self.job_record(started=started)
                    self.assertJobRefused(lease, "older than the safety state", job)
                    lease.require_job(job, command="abandon")
            self.assertJobRefused(lease, "abandoned", self.job_record(stage="abandoned"))
            lease.require_job(self.job_record(stage="abandoned"), command="abandon")
            checked = self.job_record(resume_check={"at": 1, "round": 1, "passed": False})
            lease.require_job(checked, command="controller-check", role="reviewer-code")
            lease.require_job(checked, command="advance")
            self.assertJobRefused(lease, "builder", checked, command="controller-check", role="builder")
            lease.require_job(self.job_record(), command="controller-check", role="builder")

    def test_predates_state_is_false_outside_a_command_without_reading_home(self):
        old = self.job_record(started="1970-01-01T00:00:00Z")
        refuse = AssertionError("HOME was read")
        with patch.object(Path, "home", side_effect=refuse), patch.object(pwd, "getpwuid", side_effect=refuse):
            self.assertFalse(_controller_claim.predates_state(old))
        self.claim_session()
        with self.check():
            self.assertTrue(_controller_claim.predates_state(old))
            self.assertFalse(_controller_claim.predates_state(self.job_record()))


# ---- the runner's lease ------------------------------------------------------


class LeaseTests(SessionTestCase):
    def test_the_lease_holds_the_command_state_while_it_runs(self):
        self.claim_session()
        with self.lease() as lease:
            self.assertEqual(_controller_claim.active_command_state()["state_root"], self.state)
            self.assertRegex(_controller_claim.command_nonce(), r"\A[a-f0-9]{32}\Z")
            self.assertEqual(os.environ["GH_REPO"], f"github.com/{safety.REPOSITORY}")
            self.assertStateBusy()
            lease.confirm()
            with self.lease():
                lease.confirm()
            self.assertIn("controller busy", self.child())
        self.assertIsNone(_controller_claim.active_command_state())
        self.assertIsNone(_controller_claim.command_nonce())

    def test_the_lease_checks_the_holder_and_the_repository_before_anything(self):
        self.claim_session()
        for repository in (safety.REPOSITORY, None):
            with self.subTest(repository=repository):
                self.assertRefused("not the controller", self.lease(TOKEN_B, repository=repository))
                with self.lease(repository=repository):
                    pass
        self.assertRefused("target mismatch", self.lease(repository=safety.OTHER_REPOSITORY))
        process, _, go = self.holder()
        self.assertRefused("controller busy", self.lease())
        self.finish(process, go)

    def test_verifying_passes_over_a_pause_another_checkout_and_changed_code_only(self):
        self.claim_session()
        path = self.claim_directory / "shared-pause.json"
        path.touch(mode=0o600)
        path.write_text(json.dumps({"version": 1, "at": 1, "jobs": [], "kinds": ["state divergence"]}))
        for changes, text in (({}, "shared pause"), ({"checkout": "/elsewhere"}, "checkout mismatch"),
                              ({"pins": "0" * 64}, "code changed")):
            with self.subTest(text):
                if changes:
                    path.unlink(missing_ok=True)
                before = self.claim_record()
                self.rewrite_claim(**changes)
                self.assertRefused(text, self.lease())
                with self.lease(verifying=True):
                    pass
                self.assertRefused("not the controller", self.lease(TOKEN_B, verifying=True))
                (self.claim_directory / "claim.json").write_text(json.dumps(before))

    def test_a_lost_ledger_still_checks_the_holder(self):
        self.claim_session()
        (self.ledger / "state.json").unlink()
        self.assertRefused("not the controller", self.lease(TOKEN_B))
        with self.lease() as lease:
            self.assertIsNotNone(_controller_claim.command_nonce())
            with self.assertRaises(PreDispatchRefused) as caught:
                lease.confirm()
            self.assertTrue(str(caught.exception).startswith(PREFIX))
            self.assertIn("ledger is unavailable", str(caught.exception))
            self.assertTrue(str(caught.exception).endswith("; transition not dispatched"))
            lease.confirm(ledger_later=True)

    def test_confirm_runs_the_whole_check_again(self):
        self.claim_session()
        with self.lease() as lease:
            self.rewrite_claim(controller_id=_controller_claim.session_digest(TOKEN_B))
            with self.assertRaises(PreDispatchRefused) as caught:
                lease.confirm()
            self.assertIn("not the controller", str(caught.exception))

    def test_an_unreadable_claim_record_is_refused(self):
        self.claim_session()
        record = self.claim_directory / "claim.json"
        content = record.read_bytes()
        cases = {"corrupt": lambda: record.write_text("junk"), "missing but witnessed": record.unlink,
                 "mode 0": lambda: os.chmod(self.claim_directory, 0)}
        for label, harm in cases.items():
            with self.subTest(label):
                harm()
                self.assertRefused("record unreadable" if label != "missing but witnessed" else "claim refused",
                                   self.lease())
                self.assertRefused("claim refused", self.lease(verifying=True))
                os.chmod(self.claim_directory, 0o700)
                record.touch(mode=0o600)
                record.write_bytes(content)

    def test_a_mode_0_directory_without_a_witness_is_refused(self):
        self.claim_session()
        (self.state / "witness" / "claim").unlink()
        os.chmod(self.claim_directory, 0)
        self.assertRefused("claim refused", self.lease())

    def test_without_state_or_before_any_claim_it_yields_without_a_command_lock(self):
        empty = self.tools / "empty-home"
        empty.mkdir()
        with self.lease(environment={"HOME": str(empty)}) as lease:
            self.assertEqual(os.listdir(empty), [])
            with self.assertRaises(PreDispatchRefused):
                lease.confirm()
        self.assertEqual(os.listdir(empty), [])
        self.setup_state()
        before = self.listing()
        with self.lease() as lease:
            self.assertIsNone(_controller_claim.command_nonce())
            self.assertIsNone(_controller_claim.active_command_state())
            self.assertStateBusy()
            with self.assertRaises(PreDispatchRefused):
                lease.confirm()
        self.assertEqual(self.listing(), before)
        self.record.unlink()  # partial: the safety state cannot be read, the lock file exists
        with self.lease() as lease:
            self.assertStateBusy()
        with _safety_state.locked(exclusive=True):
            self.assertRefused("busy", self.lease())


# ---- release and rebind ------------------------------------------------------


class ReleaseTests(SessionTestCase):
    def release(self, token=TOKEN_A, at=4000):
        return _controller_claim.release_session(self.state, TARGET, _controller_claim.session_digest(token),
                                                 clock=lambda: at)

    def test_release_keeps_the_record_and_lets_a_new_session_start(self):
        started = self.claim_session()
        self.assertClaimError("not held", self.release)
        with self.check(command="controller-release"):
            self.assertClaimError("not holder", self.release, TOKEN_B)
            self.assertEqual(self.claim_record(), started)
            released = self.release()
            self.assertEqual(released, {**started, "released_at": 4000})
            self.assertEqual(self.claim_record(), released)
            self.assertClaimError("released", self.release)
        self.assertRefused("released")
        seen = []
        again = self.start(TOKEN_B, may_start=lambda record: seen.append(record["checkout"]) or True)
        self.assertEqual((seen, again["checkout"], again["released_at"], again["epoch"]),
                         ([str(self.root)], str(self.root), None, 2))

    def test_a_factory_child_cannot_release(self):
        self.claim_session()
        with self.check():
            nonce = _controller_claim.command_nonce()
            code = ("import sys; sys.path.insert(0, sys.argv[1]); import _controller_claim as claim\n"
                    "target = {'repository_id': int(sys.argv[3]), 'repository': sys.argv[4]}\n"
                    "with claim.command_lock(sys.argv[2], target, nonce=sys.argv[5]):\n"
                    "    try:\n"
                    "        claim.release_session(sys.argv[2], target, sys.argv[6], clock=lambda: 1)\n"
                    "    except claim.ClaimError as error:\n"
                    "        print(error.category)\n")
            result = subprocess.run(
                [sys.executable, "-B", "-c", code, str(CODE), str(self.state), str(safety.REPOSITORY_ID),
                 safety.REPOSITORY, nonce, _controller_claim.session_digest(TOKEN_A)],
                env=self.child_env(None), capture_output=True, text=True, timeout=60)
        self.assertEqual((result.stdout.strip(), result.stderr), ("not held", ""))
        self.assertIsNone(self.claim_record()["released_at"])

    def test_bind_session_rewrites_the_checkout_and_pins_of_the_held_claim(self):
        self.claim_session()
        with self.check(command="controller-release"):
            self.release()
        other = self.checkout("other")
        self.assertClaimError("not held", _controller_claim.bind_session, str(other), "1" * 64)
        _controller_claim.acquire(self.state, TARGET, _controller_claim.session_digest(TOKEN_B), clock=lambda: 6000,
                                  authorizer=lambda record, controller: True)
        before = self.claim_record()
        self.assertEqual(before["released_at"], 4000)
        self.assertClaimError("invalid argument", _controller_claim.bind_session, "relative", "1" * 64)
        bound = _controller_claim.bind_session(str(other), "1" * 64)
        self.assertEqual(bound, {**before, "checkout": str(other), "pins": "1" * 64, "released_at": None})
        self.assertEqual(self.claim_record(), bound)


# ---- the barrier -------------------------------------------------------------

# A real reporter. argv: code directory, state root, ready file, go file, and where it stops.
REPORTER = r"""
import os, sys, time
from pathlib import Path
code, state, ready, go, stop = sys.argv[1:]
sys.path.insert(0, code)
import _controller_claim


class Store:
    def active_bound_jobs(self):
        return [{"id": "001-job"}] if stop == "before the first job pause" else []


class Authority:
    def load(self, job):
        Path(ready).write_text("ready")
        end = time.monotonic() + 60
        while not os.path.exists(go) and time.monotonic() < end:
            time.sleep(0.01)
        return {"paused": True, "revision": 1}


_controller_claim.report_failure(state, "state divergence", authority=Authority(), store=Store(), clock=lambda: 5)
print("reported")
"""

# Converts in a real process that exits just before or just after the mode change.
CONVERTER = r"""
import os, sys
code, state, point = sys.argv[1:]
sys.path.insert(0, code)
import _controller_claim
real = os.chmod


def chmod(*args, **kwargs):
    if point == "before":
        os._exit(7)
    real(*args, **kwargs)
    os._exit(7)


os.chmod = chmod
_controller_claim.convert_barrier(state)
"""


class Store:
    def __init__(self, *jobs):
        self.jobs = jobs

    def active_bound_jobs(self):
        return [{"id": job} for job in self.jobs]


class Authority:
    def __init__(self, during=None):
        self.paused, self.during = [], during

    def load(self, job):
        if self.during is not None:
            during, self.during = self.during, None
            during()
        return {"paused": job["id"] in self.paused, "revision": 1}

    def pause(self, job, reason, *, revision):
        self.paused.append(job["id"])


class BarrierTestCase(SessionTestCase):
    MARKER = "controller.barrier"

    @property
    def marker(self):
        return self.state / self.MARKER

    def pause_file(self, content=None):
        path = self.claim_directory / "shared-pause.json"
        path.touch(mode=0o600)
        path.write_text(json.dumps({"version": 1, "at": 1, "jobs": [], "kinds": ["state divergence"]})
                        if content is None else content)
        return path

    def pending_file(self):
        path = self.claim_directory / f"shared-report-{'0' * 32}.pending"
        path.touch(mode=0o600)
        return path

    def left(self):
        """The barrier files that are there, and the claim directory's mode."""
        mode = stat.S_IMODE(os.lstat(self.claim_directory).st_mode)
        os.chmod(self.claim_directory, 0o700)
        names = [name for name in os.listdir(self.claim_directory)
                 if name == "shared-pause.json" or name.endswith(".pending")]
        os.chmod(self.claim_directory, mode)
        names += [self.MARKER] if os.path.lexists(self.marker) else []
        return sorted("pending" if name.endswith(".pending") else name for name in names), mode

    def report(self, *, store=None, authority=None, kind="state divergence", job_id=None):
        return _controller_claim.report_failure(self.state, kind, authority=authority or Authority(),
                                                store=store or Store(), clock=lambda: 5, job_id=job_id)

    def assertReadersFailClosed(self):
        self.assertEqual(_controller_claim.shared_pause_state(self.state), "unreadable")
        self.assertEqual(_controller_claim.shared_pause_record(self.state), "unreadable")
        self.assertFalse(_controller_claim.may_progress(self.state, {"nomination": {}}, authority=Authority()))
        self.assertFalse(_controller_claim.clear_shared_pause(self.state, lambda record: True))

    def clear(self, may_clear=lambda record: True):
        return _controller_claim.clear_barrier(self.state, may_clear)


class ConvertTests(BarrierTestCase):
    def test_a_mode_0_directory_becomes_a_marker_that_every_reader_sees(self):
        self.create_record()
        _controller_claim.acquire(self.state, TARGET, "fixture-c1", clock=lambda: 3000)
        os.chmod(self.claim_directory, 0)
        self.assertTrue(_controller_claim.convert_barrier(self.state))
        self.assertEqual(self.left(), ([self.MARKER], 0o700))
        self.assertEqual(stat.S_IMODE(self.marker.lstat().st_mode), 0o600)
        self.assertReadersFailClosed()
        self.assertEqual(_controller_claim.require_held().shared_pause, "unreadable")
        self.assertEqual(self.left(), ([self.MARKER], 0o700))  # no reader and no older clear removes it
        self.assertFalse(_controller_claim.convert_barrier(self.state))

    def test_an_existing_marker_is_fine_and_any_entry_at_its_name_counts(self):
        self.create_record()
        self.marker.symlink_to(self.tools / "nowhere")
        self.assertReadersFailClosed()
        os.chmod(self.claim_directory, 0)
        self.assertTrue(_controller_claim.convert_barrier(self.state))
        self.assertReadersFailClosed()

    def test_the_mode_is_not_touched_when_the_marker_cannot_be_made_durable(self):
        self.create_record()
        os.chmod(self.claim_directory, 0)
        real_open, real_fsync = os.open, os.fsync

        def opening(path, *args, **kwargs):
            if str(path).endswith(self.MARKER):
                raise OSError("injected")
            return real_open(path, *args, **kwargs)

        def syncing(fd):
            if os.path.samestat(os.fstat(fd), os.stat(self.state)):
                raise OSError("injected")
            return real_fsync(fd)

        for label, fault in (("create", patch.object(os, "open", side_effect=opening)),
                             ("sync", patch.object(os, "fsync", side_effect=syncing))):
            with self.subTest(label):
                with fault:
                    self.assertClaimError("record unreadable", _controller_claim.convert_barrier, self.state)
                self.assertEqual(stat.S_IMODE(os.lstat(self.claim_directory).st_mode), 0)

    def test_a_linked_or_foreign_directory_is_never_changed(self):
        self.create_record()
        os.chmod(self.claim_directory, 0)
        with patch.object(os, "getuid", return_value=os.getuid() + 1):
            self.assertFalse(_controller_claim.convert_barrier(self.state))
        self.assertEqual((stat.S_IMODE(os.lstat(self.claim_directory).st_mode), self.marker.exists()), (0, False))
        os.chmod(self.claim_directory, 0o700)
        moved = self.state / "moved"
        self.claim_directory.rename(moved)
        self.claim_directory.symlink_to(moved)
        self.addCleanup(os.chmod, moved, 0o700)
        os.chmod(moved, 0)
        self.assertFalse(_controller_claim.convert_barrier(self.state))
        self.assertEqual((stat.S_IMODE(os.lstat(moved).st_mode), self.marker.exists()), (0, False))

    def test_a_crash_at_any_step_leaves_every_reader_refusing(self):
        self.create_record()
        for point, mode in (("before", 0), ("after", 0o700)):
            with self.subTest(point):
                self.marker.unlink(missing_ok=True)
                os.chmod(self.claim_directory, 0)
                result = subprocess.run([sys.executable, "-B", "-c", CONVERTER, str(CODE), str(self.state), point],
                                        env=self.child_env(None), capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 7, result.stderr)
                self.assertEqual(self.left(), ([self.MARKER], mode))
                self.assertReadersFailClosed()
                self.assertEqual(_controller_claim.convert_barrier(self.state), mode == 0)
                self.assertEqual(self.left(), ([self.MARKER], 0o700))
                self.assertReadersFailClosed()

    def test_only_a_pause_exempt_command_converts_and_passes(self):
        self.claim_session()
        os.chmod(self.claim_directory, 0)
        for command in ("sync", "create", "merge"):
            self.assertRefused("record unreadable", self.check(command=command))
            self.assertEqual(self.left(), ([], 0))
        with self.check(command="reconcile"):
            pass
        self.assertEqual(self.left(), ([self.MARKER], 0o700))
        for command in ("clear-pause", "abandon", "controller-release", "record-verified-merge"):
            with self.check(command=command):
                pass
        for command in ("sync", "create", "merge"):
            self.assertRefused("shared pause", self.check(command=command))


class ClearBarrierTests(BarrierTestCase):
    def setUp(self):
        super().setUp()
        self.create_record()

    def barrier(self):
        self.pause_file()
        self.pending_file()
        self.marker.touch(mode=0o600)

    def test_everything_goes_only_on_an_exact_yes(self):
        self.barrier()
        everything = ([self.MARKER, "pending", "shared-pause.json"], 0o700)

        def raising(record):
            raise RuntimeError("no")

        for may_clear in (lambda record: False, lambda record: 1, lambda record: None, raising):
            self.assertIs(self.clear(may_clear), False)
            self.assertEqual(self.left(), everything)
        seen = []
        before = self.claim_record()
        self.assertIs(self.clear(lambda record: seen.append(record) or True), True)
        self.assertEqual(seen, [{"version": 1, "at": 1, "jobs": [], "kinds": ["state divergence"]}])
        self.assertEqual(self.left(), ([], 0o700))
        self.assertEqual(self.claim_record(), before)
        self.assertEqual((self.state / "witness" / "claim").exists(), True)
        self.assertIsNone(_controller_claim.shared_pause_state(self.state))

    def test_a_marker_or_a_pending_file_alone_is_asked_about_with_none(self):
        for label, make in (("marker", lambda: self.marker.touch(mode=0o600)), ("pending", self.pending_file),
                            ("nothing left", lambda: None)):
            with self.subTest(label):
                make()
                seen = []
                self.assertIs(self.clear(lambda record: seen.append(record) or True), True)
                self.assertEqual((seen, self.left()), ([None], ([], 0o700)))

    def test_an_unreadable_or_invalid_record_is_never_cleared(self):
        for label, content, mode in (("not JSON", "junk", 0o600), ("invalid", '{"version": 1}', 0o600),
                                     ("not owner-only", None, 0o644)):
            with self.subTest(label):
                self.barrier()
                path = self.pause_file(content)
                path.chmod(mode)
                seen = []
                self.assertIs(self.clear(lambda record: seen.append(record) or True), False)
                self.assertEqual((seen, self.left()), ([], ([self.MARKER, "pending", "shared-pause.json"], 0o700)))
                path.chmod(0o600)

    def test_a_clear_interrupted_after_the_record_keeps_the_marker(self):
        self.barrier()
        real = os.unlink

        def unlink(path, *args, **kwargs):
            if path == self.MARKER:
                raise OSError("injected")
            return real(path, *args, **kwargs)

        with patch.object(os, "unlink", side_effect=unlink):
            self.assertIs(self.clear(), False)
        self.assertEqual(self.left(), ([self.MARKER], 0o700))
        self.assertReadersFailClosed()
        self.assertIs(self.clear(), True)

    def test_a_mode_0_directory_is_not_cleared_before_it_is_converted(self):
        os.chmod(self.claim_directory, 0)
        self.assertClaimError("record unreadable", self.clear)
        self.assertEqual(self.left(), ([], 0))

    def test_while_a_clear_runs_no_reporter_can_take_the_lock(self):
        self.barrier()
        probe = ("import fcntl, os, sys\n"
                 "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
                 "try:\n    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)\n    print('taken')\n"
                 "except BlockingIOError:\n    print('blocked')\n")

        def attempt():
            return subprocess.run([sys.executable, "-B", "-c", probe, str(self.state)], capture_output=True,
                                  text=True, timeout=60).stdout.strip()

        seen = []
        self.assertIs(self.clear(lambda record: seen.append(attempt()) or True), True)
        self.assertEqual((seen, attempt()), (["blocked"], "taken"))

    def reporter(self, stop):
        ready, go = self.tools / "reporter-ready", self.tools / "reporter-go"
        for path in (ready, go):
            path.unlink(missing_ok=True)
        process = subprocess.Popen([sys.executable, "-B", "-c", REPORTER, str(CODE), str(self.state), str(ready),
                                    str(go), stop], env=self.child_env(None), stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        self.processes.append(process)
        return process, ready, go

    def test_a_report_in_progress_refuses_the_clear(self):
        lock = os.open(self.claim_directory / "shared-pause.lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        process, _, _ = self.reporter("at the pause lock")
        self.wait_for(lambda: any(name.endswith(".pending") for name in os.listdir(self.claim_directory)),
                      "no pending file")
        asked = []
        self.assertClaimError("contended", self.clear, lambda record: asked.append(record) or True)
        self.assertEqual((asked, self.left()), ([], (["pending"], 0o700)))
        process.kill()
        process.wait(timeout=30)
        fcntl.flock(lock, fcntl.LOCK_UN)  # the older clear would wait on it
        self.assertReadersFailClosed()
        self.assertIs(self.clear(), True)
        self.assertEqual(self.left(), ([], 0o700))

    def test_a_report_still_pausing_jobs_refuses_the_clear(self):
        process, ready, go = self.reporter("before the first job pause")
        self.addCleanup(go.touch)
        self.wait_for(lambda: ready.exists() or process.poll() is not None, "the reporter did not stop")
        self.assertTrue(ready.exists())
        self.assertEqual(self.left(), (["shared-pause.json"], 0o700))
        self.assertClaimError("contended", self.clear)
        self.assertEqual(self.left(), (["shared-pause.json"], 0o700))
        go.touch()
        output, error = process.communicate(timeout=60)
        self.assertEqual((output.strip(), error), ("reported", ""))
        self.assertIs(self.clear(), True)


class ReporterLockTests(BarrierTestCase):
    """A report that cannot take the lock a clear needs fails closed."""

    def setUp(self):
        super().setUp()
        self.create_record()

    def failing_open(self):
        real = os.open

        def opening(path, *args, **kwargs):
            if str(path) == str(self.state):
                raise OSError("injected")
            return real(path, *args, **kwargs)

        return patch.object(os, "open", side_effect=opening)

    def failing_flock(self, times=None):
        real, failed = fcntl.flock, []

        def flock(fd, operation):
            if operation == fcntl.LOCK_SH and (times is None or len(failed) < times):
                failed.append(fd)
                raise OSError("injected")
            return real(fd, operation)

        return patch.object(fcntl, "flock", side_effect=flock)

    def test_every_report_pauses_what_it_can_and_leaves_the_directory_closed(self):
        for label, fault in (("open", self.failing_open), ("flock", self.failing_flock)):
            for kind, job_id in (("state divergence", None), ("check failed", "001-job")):
                with self.subTest(label, kind=kind):
                    authority = Authority()
                    with fault():
                        self.assertClaimError("record unreadable", self.report, kind=kind, job_id=job_id,
                                              store=Store("001-job"), authority=authority)
                    self.assertEqual(authority.paused, ["001-job"])
                    self.assertEqual(self.left(), ([], 0))
                    self.assertReadersFailClosed()
                    os.chmod(self.claim_directory, 0o700)

    def test_the_barrier_comes_before_the_job_pauses_and_is_restored_after_them(self):
        seen = []

        def clear_meanwhile():
            seen.append(self.left())
            self.assertTrue(_controller_claim.convert_barrier(self.state))
            self.assertIs(self.clear(), True)
            seen.append(self.left())

        with self.failing_flock(times=1):
            self.assertClaimError("record unreadable", self.report, store=Store("001-job"),
                                  authority=Authority(during=clear_meanwhile))
        self.assertEqual(seen, [([], 0), ([], 0o700)])
        self.assertEqual(self.left(), ([], 0))

    def test_an_unknown_job_still_writes_nothing(self):
        with self.failing_open():
            self.assertClaimError("unknown job", self.report, kind="check failed", job_id="002-job",
                                  store=Store("001-job"))
        self.assertEqual(self.left(), ([], 0o700))


# ---- approvals and events ----------------------------------------------------


class ApprovalTests(SessionTestCase):
    def approval(self, path=None, mode=0o600, **changes):
        path = path or self.tools / "approval.json"
        value = {"approved": True, "action": "clear-pause", "repository_id": safety.REPOSITORY_ID,
                 "repository": safety.REPOSITORY, "reason": "checked by hand", "generation": None}
        value.update(changes)
        value = {key: item for key, item in value.items() if item != "absent"}
        path.write_text(json.dumps(value))
        path.chmod(mode)
        return path

    def read(self, path):
        return _safety_state.read_approval(path, self.root, action="clear-pause", extra_keys=("generation",))

    def assertInvalid(self, function, *args):
        with self.assertRaises(StateError) as caught:
            function(*args)
        self.assertEqual(caught.exception.category, "approval invalid")

    def test_a_valid_approval_is_read_and_used_once(self):
        path = self.approval()
        self.assertEqual(self.read(path)["reason"], "checked by hand")
        self.assertTrue(path.exists())
        _safety_state.use_approval(path)
        self.assertFalse(path.exists())
        self.assertInvalid(self.read, path)
        self.assertInvalid(_safety_state.use_approval, path)

    def test_every_other_approval_is_refused(self):
        cases = {
            "inside the checkout": {"path": self.root / "approval.json"},
            "not owner-only": {"mode": 0o644},
            "another action": {"action": "abandon"},
            "approved is not True": {"approved": 1},
            "an extra key": {"extra": 1},
            "a missing extra key": {"generation": "absent"},
            "a missing reason": {"reason": "absent"},
            "an empty reason": {"reason": "  "},
            "a long reason": {"reason": "x" * 501},
            "a repository id that is not a number": {"repository_id": "1"},
            "an empty repository": {"repository": ""},
            "too large": {"generation": "x" * 5000},
        }
        for label, changes in cases.items():
            with self.subTest(label):
                self.assertInvalid(self.read, self.approval(**changes))
        linked = self.tools / "linked.json"
        linked.symlink_to(self.approval())
        self.assertInvalid(self.read, linked)
        self.assertInvalid(self.read, self.tools / "missing.json")


class EventTests(SessionTestCase):
    def start_action(self, action="abandon", subject="001-job", at=50, reason="why"):
        return _safety_state.start_action(str(self.home), action, subject=subject, at=at,
                                          fields={"reason": reason, "approved": True})

    def unfinished(self):
        return [item["name"] for item in _safety_state.unfinished_actions(str(self.home))]

    def events(self):
        return {path.name: json.loads(path.read_text()) for path in (self.state / "events").iterdir()}

    def test_a_started_action_is_durable_and_listed_until_it_finishes(self):
        self.setup_state()
        self.assertEqual(self.unfinished(), [])
        name = self.start_action()
        self.assertRegex(name, r"\Ae-50-[a-f0-9]{32}\.json\Z")
        self.assertEqual((self.state / "events" / name).stat().st_mode & 0o777, 0o600)
        event = self.events()[name]
        self.assertEqual((event["stage"], event["action"], event["subject"], event["reason"], event["fields"]),
                         ("started", "abandon", "001-job", "why", {"reason": "why", "approved": True}))
        [listed] = _safety_state.unfinished_actions(str(self.home))
        self.assertEqual((listed["name"], listed["reason"]), (name, "why"))
        _safety_state.finish_action(str(self.home), name, at=50)
        self.assertEqual(self.unfinished(), [])
        [done] = [item for item in self.events().values() if item.get("stage") == "done"]
        self.assertEqual((done["of"], done["action"], done["subject"]), (name, "abandon", "001-job"))

    def test_a_later_finish_of_the_same_action_and_subject_closes_an_earlier_start(self):
        self.setup_state()
        first = self.start_action()
        other_subject = self.start_action(subject="002-job")
        other_action = self.start_action(action="allow-new")
        second = self.start_action()
        self.assertEqual(self.unfinished(), [first, other_subject, other_action, second])
        _safety_state.finish_action(str(self.home), second, at=50)
        self.assertEqual(self.unfinished(), [other_subject, other_action])
        third = self.start_action()
        self.assertEqual(self.unfinished(), [other_subject, other_action, third])

    def test_an_event_that_cannot_be_written_refuses_the_action(self):
        self.setup_state()
        before = self.listing()
        with patch("_safety_state.write_private", side_effect=OSError("injected")):
            with self.assertRaises(StateError):
                self.start_action()
        with self.assertRaises(StateError):
            self.start_action(reason="")
        with self.assertRaises(StateError):
            self.start_action(reason="x" * 70000)
        self.assertEqual(self.listing(), before)
        (self.state / "events").rename(self.state / "moved")
        with self.assertRaises(StateError):
            self.start_action()
        self.assertFalse((self.state / "events").exists())

    def test_a_damaged_event_is_not_read_as_no_unfinished_action(self):
        self.setup_state()
        name = self.start_action()
        (self.state / "events" / name).write_text("junk")
        with self.assertRaises(StateError):
            self.unfinished()


# ---- the job session commands (plan 11-02) -----------------------------------

TOKEN_LINE = re.compile(r"FACTORY_CONTROLLER=([a-f0-9]{64})")
ROLES = ("intake", "spec-writer", "builder", "reviewer-code", "reviewer-security", "reviewer-ux", "reviewer-ui",
         "approver", "github-write")


class Interrupted(BaseException):
    """A kill: nothing catches it."""


class CommandTestCase(SessionTestCase):
    """Calls the functions of a checkout copy's real job script on real state and real git checkouts."""

    def setUp(self):
        super().setUp()
        self.namespaces = {}
        self.addCleanup(self.close_job_locks)
        self.git_checkout()
        self.printed = ""

    def close_job_locks(self):
        for namespace in self.namespaces.values():
            for handle in namespace["_locks"].values():
                handle.close()

    def ns(self, root=None):
        root = root or self.root
        if root not in self.namespaces:
            self.namespaces[root] = self.job(root)
        return self.namespaces[root]

    def other_checkout(self, name="other", origin=ORIGIN):
        root = self.checkout(name)
        self.git("init", "-q", cwd=root)
        self.git("remote", "add", "origin", origin, cwd=root)
        return root

    def call(self, function, *args, root=None, token=None):
        namespace = self.ns(root)
        output = io.StringIO()
        try:
            with patch.dict(os.environ, {} if token is None else {"FACTORY_CONTROLLER": token}):
                with contextlib.redirect_stdout(output):
                    namespace[function](*args)
        finally:
            self.printed = output.getvalue()
        return self.printed

    def refused(self, text, function, *args, root=None, token=None):
        with self.assertRaises(self.ns(root)["Refused"]) as caught:
            self.call(function, *args, root=root, token=token)
        self.assertIn(text, str(caught.exception))
        self.assertEqual(TOKEN_LINE.findall(self.printed), [])
        return str(caught.exception)

    def token_of(self, output):
        [token] = TOKEN_LINE.findall(output)
        self.assertEqual(output.count(token), 1)
        return token

    def initialized(self):
        self.setup_state()
        self.call("cmd_controller_init")

    def claimed(self, root=None):
        self.initialized()
        return self.token_of(self.call("cmd_controller_claim", root=root))

    def released(self):
        """Claimed and released in the first checkout, which the record keeps."""
        self.call("cmd_controller_release", token=self.claimed())

    def status(self, root=None):
        values = {}
        for line in self.call("cmd_controller_status", root=root).splitlines():
            name, _, value = line.partition(": ")
            try:
                values[name] = json.loads(value)
            except ValueError:
                values[name] = value
        return values

    def approval(self, action="controller-takeover", **changes):
        self.count += 1
        path = self.tools / f"approval-{self.count}.json"
        path.write_text(json.dumps({"approved": True, "action": action, "repository_id": safety.REPOSITORY_ID,
                                    "repository": safety.REPOSITORY, "reason": "the maintainer said so",
                                    **changes}))
        path.chmod(0o600)
        return str(path)

    def events(self):
        found = [json.loads(path.read_text()) for path in (self.state / "events").iterdir()]
        return sorted(found, key=lambda event: (event.get("sequence", 0), event["at"]))

    def actions(self):
        return [(event["action"], event["stage"]) for event in self.events() if "stage" in event]

    def put_job(self, job_id="001-job", *, root=None, **changes):
        folder = (root or self.root) / "factory" / "jobs" / job_id
        folder.mkdir(parents=True, exist_ok=True)
        record = self.job_record(**{"id": job_id, "issue": int(job_id[:3]), "title": "t", "round": 1, **changes})
        (folder / "job.json").write_text(json.dumps(record))
        return folder / "job.json"

    def stored(self, job_id="001-job", *, root=None):
        return json.loads(((root or self.root) / "factory" / "jobs" / job_id / "job.json").read_text())

    def drop_jobs(self, root=None):
        jobs = (root or self.root) / "factory" / "jobs"
        self.close_job_locks()
        for namespace in self.namespaces.values():
            namespace["_locks"].clear()
        if jobs.is_symlink():
            jobs.unlink()
        elif jobs.exists():
            shutil.rmtree(jobs)

    def pending_intake(self, root=None, *, published=False, job_id="002-intake"):
        """A real publication that is interrupted: the intent stays pending. Returns its identity."""
        root = root or self.root
        jobs = root / "factory" / "jobs"
        jobs.mkdir(parents=True, exist_ok=True)
        expected = {"revision": 3, "run": "1" * 32, "grant": "2" * 64, "action": "3" * 32,
                    "action_digest": "4" * 64, "job": job_id, "issue": 2, "issue_digest": "5" * 64,
                    "repository": safety.REPOSITORY, "operator": "operator", "checkout": str(root)}
        job = self.job_record(id=job_id, issue=2, title="t", pipeline="nominated", branch="factory/2",
                              issue_url=f"https://github.com/{safety.REPOSITORY}/issues/2",
                              worktree=str(root / ".worktrees" / job_id), model_policy={}, intake={},
                              stage="accepted", round=0, pr=None, candidate=None,
                              admission={"identity": expected, "effect": "not-started", "reason": None,
                                         "started_by": None})
        documents = {"job.json": json.dumps(job).encode(), "issue.md": b"issue\n", "intake.md": b"intake\n"}
        real = _intake_admission._publish_exclusive

        def interrupted(*args):
            if published:
                real(*args)
            raise OSError("injected")

        with patch.object(_intake_admission, "_publish_exclusive", side_effect=interrupted):
            with self.assertRaises(OSError):
                _intake_admission.publish(jobs, expected, documents)
        return expected

    def files_holding(self, text):
        return [str(path) for path in self.tools.rglob("*")
                if path.is_file() and not path.is_symlink() and text.encode() in path.read_bytes()]


class InitClaimTests(CommandTestCase):
    def test_init_creates_the_record_once_with_an_event(self):
        self.setup_state()
        self.call("cmd_controller_init")
        self.assertEqual((self.claim_record()["epoch"], self.claim_record()["genesis_id"]),
                         (0, json.loads(self.record.read_text())["genesis_id"]))
        self.assertEqual([event["kind"] for event in self.events()].count("controller-init"), 1)
        self.refused("already initialized", "cmd_controller_init")
        (self.claim_directory / "claim.json").unlink()
        self.refused("record unreadable", "cmd_controller_init")
        self.assertFalse((self.claim_directory / "claim.json").exists())
        self.assertEqual([event["kind"] for event in self.events()].count("controller-init"), 1)

    def test_claim_prints_a_token_once_and_stores_it_nowhere(self):
        self.initialized()
        job = self.put_job()
        before = job.read_bytes()
        output = self.call("cmd_controller_claim")
        token = self.token_of(output)
        self.assertEqual(self.files_holding(token), [])
        self.assertEqual(job.read_bytes(), before)
        record = self.claim_record()
        self.assertEqual((record["controller_id"], record["checkout"], record["released_at"], record["epoch"]),
                         (_controller_claim.session_digest(token), str(self.root), None, 1))
        self.assertEqual([event["kind"] for event in self.events()].count("controller-claim"), 1)
        self.call("cmd_controller_check", token=token)
        self.refused("held by another session", "cmd_controller_claim")
        self.assertEqual(self.claim_record(), record)

    def test_claim_refuses_a_wrong_or_non_github_origin(self):
        self.initialized()
        for label, origin in (("another repository", "https://github.com/example/other.git"),
                              ("another host", f"https://gitlab.com/{safety.REPOSITORY}.git"),
                              ("a local path", str(self.tools / "bare"))):
            with self.subTest(label):
                self.git("remote", "set-url", "origin", origin)
                self.refused("origin", "cmd_controller_claim")
                self.assertEqual(self.claim_record()["epoch"], 0)
        self.git("remote", "remove", "origin")
        self.refused("origin", "cmd_controller_claim")
        self.assertEqual(self.claim_record()["epoch"], 0)

    def test_a_claim_that_cannot_be_logged_changes_nothing(self):
        self.initialized()
        before = self.claim_record()
        with patch("_safety_state.write_event", side_effect=StateError("unreadable")):
            self.refused("unreadable", "cmd_controller_claim")
        self.assertEqual(self.claim_record(), before)

    def test_the_account_state_is_locked_while_the_record_is_created_and_claimed(self):
        self.setup_state()
        for function, name in (("cmd_controller_init", "create_session_record"),
                               ("cmd_controller_claim", "start_session")):
            with self.subTest(function):
                real, seen = getattr(_controller_claim, name), []

                def while_running(*args, **kwargs):
                    self.assertStateBusy()
                    seen.append(True)
                    return real(*args, **kwargs)

                with patch.object(_controller_claim, name, side_effect=while_running):
                    self.call(function)
                self.assertEqual(seen, [True])

    def test_a_home_without_state_is_refused_and_left_as_it_is(self):
        before = self.listing()
        for function in ("cmd_controller_init", "cmd_controller_claim", "cmd_controller_status"):
            with self.subTest(function):
                self.refused("not set up", function)
        self.assertEqual(self.listing(), before)

    def test_lost_safety_state_leaves_the_claim_and_the_jobs_alone(self):
        self.released()
        job = self.put_job()
        lost = {"state record": self.record, "genesis": self.state / "genesis", "ledger": self.ledger}
        for label, path in lost.items():
            with self.subTest(label):
                moved = self.tools / "moved"
                path.rename(moved)
                before = (self.claim_record(), job.read_bytes(), self.listing())
                self.refused("safety state refused", "cmd_controller_claim")
                self.assertEqual((self.claim_record(), job.read_bytes(), self.listing()), before)
                moved.rename(path)

    def test_no_home_is_refused(self):
        self.initialized()
        namespace = self.ns()
        with patch.dict(os.environ):
            del os.environ["HOME"]
            for function in ("cmd_controller_init", "cmd_controller_claim", "cmd_controller_status"):
                with self.subTest(function):
                    with self.assertRaises(namespace["Refused"]):
                        namespace[function]()


class PreviousCheckoutTests(CommandTestCase):
    def assertClaimRefusedElsewhere(self, other, text):
        before = self.claim_record()
        self.refused(text, "cmd_controller_claim", root=other)
        self.assertEqual(self.claim_record(), before)

    def test_another_checkout_cannot_claim_past_unfinished_work(self):
        self.released()
        other = self.other_checkout()
        jobs = self.root / "factory" / "jobs"
        cases = {
            "a job holding a slot": lambda: self.put_job(stage="build"),
            "a waiting job": lambda: self.put_job(stage="needs-info"),
            "an unreadable record": lambda: self.put_job().write_text("junk"),
            "a numbered folder without a record": lambda: self.put_job().unlink(),
            "a record naming another job": lambda: self.put_job(stage="merged", id="009-job"),
            "an intended write": lambda: self.put_job(stage="merged", writes=[{"state": "intended"}]),
            "writes that cannot be read": lambda: self.put_job(stage="merged", writes="junk"),
            "an unconfirmed push": lambda: self.put_job(stage="merged", pipeline="nominated",
                                                        candidate={"publication": "push-started"}),
            "an unreadable intake state": lambda: (self.put_job(stage="merged"),
                                                   (jobs / ".intake-intent-junk.json").write_text("junk")),
            "a linked jobs directory": lambda: jobs.symlink_to(self.tools / "nowhere"),
        }
        for label, arrange in cases.items():
            with self.subTest(label):
                self.drop_jobs()
                arrange()
                self.assertClaimRefusedElsewhere(other, "unfinished or unconfirmed")
        self.drop_jobs()

    def test_finished_work_lets_another_checkout_claim(self):
        self.released()
        other = self.other_checkout()
        self.put_job("001-job", stage="merged", writes=[{"state": "confirmed"}])
        self.put_job("002-job", stage="abandoned", writes=[{"state": "intended"}])
        self.put_job("003-job", stage="rejected")
        (self.root / "factory" / "jobs" / "proof-1").mkdir()
        (self.root / "factory" / "jobs" / ".intake-stage-left").mkdir()
        self.call("cmd_controller_claim", root=other)
        self.assertEqual(self.claim_record()["checkout"], str(other))

    def test_the_same_checkout_claims_again_with_unfinished_work(self):
        self.released()
        self.put_job(stage="needs-info")
        self.call("cmd_controller_claim")

    def test_a_pending_intake_attempt_holds_the_claim_and_a_closed_one_does_not(self):
        self.released()
        other = self.other_checkout()
        for published in (False, True):
            with self.subTest(published=published):
                self.drop_jobs()
                self.pending_intake(published=published)
                self.assertClaimRefusedElsewhere(other, "002-intake")
        self.drop_jobs()
        expected = self.pending_intake()
        self.assertFalse(_intake_admission.recover(self.root / "factory" / "jobs", expected))
        self.assertEqual(len(list((self.root / "factory" / "jobs").glob(".intake-stage-*"))), 1)
        self.call("cmd_controller_claim", root=other)

    def test_a_gone_checkout_needs_the_approved_override(self):
        self.released()
        other = self.other_checkout()
        (self.root / "factory" / "bin" / "job").rename(self.tools / "job-moved")
        self.assertClaimRefusedElsewhere(other, "claim-override")
        recorded = str(self.root)
        wrong = {
            "another checkout": {"checkout": str(other)},
            "another repository": {"checkout": recorded, "repository": "example/other"},
            "another repository id": {"checkout": recorded, "repository_id": safety.OTHER_ID},
            "another action": {"checkout": recorded, "action": "controller-takeover"},
        }
        for label, changes in wrong.items():
            with self.subTest(label):
                path = self.approval(**{"action": "claim-override", **changes})
                before = self.claim_record()
                with self.assertRaises(self.ns(other)["Refused"]):
                    self.call("cmd_controller_claim", path, root=other)
                self.assertEqual((self.claim_record(), os.path.exists(path)), (before, True))
        path = self.approval("claim-override", checkout=recorded)
        self.token_of(self.call("cmd_controller_claim", path, root=other))
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.claim_record()["checkout"], str(other))
        self.assertEqual(self.actions()[-2:], [("claim-override", "started"), ("claim-override", "done")])
        [started] = [event for event in self.events() if event.get("action") == "claim-override"
                     and event.get("stage") == "started"]
        self.assertEqual(started["reason"], "the maintainer said so")

    def test_an_override_that_is_not_needed_is_not_used(self):
        self.released()
        other = self.other_checkout()
        path = self.approval("claim-override", checkout=str(self.root))
        self.call("cmd_controller_claim", path, root=other)
        self.assertTrue(os.path.exists(path))
        self.assertNotIn("claim-override", [action for action, _ in self.actions()])


class StatusTests(CommandTestCase):
    def test_status_prints_what_an_approval_needs_and_no_token(self):
        self.setup_state()
        self.assertIn("controller-init", self.status()["claim"])
        self.call("cmd_controller_init")
        values = self.status()
        self.assertEqual((values["repository_id"], values["repository"], values["replaces"], values["checkout"],
                          values["generation"], values["unfinished_actions"]),
                         (safety.REPOSITORY_ID, safety.REPOSITORY, None, None, None, []))
        token = self.token_of(self.call("cmd_controller_claim"))
        before = self.listing()
        values = self.status()
        self.assertEqual((values["replaces"], values["checkout"], values["epoch"]),
                         (_controller_claim.session_digest(token), str(self.root), 1))
        self.assertNotIn(token, self.printed)
        self.assertEqual(self.listing(), before)
        self.call("cmd_controller_release", token=token)
        self.assertEqual((self.status()["replaces"], self.status()["checkout"]), (None, str(self.root)))

    def test_status_lists_interrupted_operator_actions(self):
        self.initialized()
        _safety_state.start_action(str(self.home), "abandon", subject="001-job", at=50,
                                   fields={"reason": "stuck"})
        [listed] = self.status()["unfinished_actions"]
        self.assertEqual((listed["action"], listed["subject"], listed["reason"], listed["at"]),
                         ("abandon", "001-job", "stuck", 50))

    def test_the_generation_is_shown_also_behind_a_barrier_marker(self):
        self.claimed()
        pause = self.claim_directory / "shared-pause.json"
        pause.touch(mode=0o600)
        pause.write_text(json.dumps({"version": 1, "at": 1, "jobs": ["001-job"], "kinds": ["state divergence"],
                                     "generation": "7" * 32}))
        values = self.status()
        self.assertEqual((values["generation"], values["kinds"], values["jobs"]),
                         ("7" * 32, ["state divergence"], ["001-job"]))
        (self.state / "controller.barrier").touch(mode=0o600)
        values = self.status()
        self.assertEqual((values["barrier"], values["generation"]), ("marker", "7" * 32))
        self.assertNotIn("reset", self.printed)

    def test_a_mode_0_directory_is_reported_and_not_changed(self):
        self.claimed()
        os.chmod(self.claim_directory, 0)
        values = self.status()
        self.assertEqual(values["barrier"], "mode 0")
        self.assertIn("job controller-takeover", self.printed)
        self.assertNotIn("replaces", values)
        self.assertEqual(stat.S_IMODE(self.claim_directory.lstat().st_mode), 0)
        self.assertFalse((self.state / "controller.barrier").exists())

    def test_an_unreadable_claim_or_pause_record_needs_the_reset(self):
        self.claimed()
        for name, key in (("shared-pause.json", "pause"), ("claim.json", "claim")):
            with self.subTest(name):
                path = self.claim_directory / name
                path.touch(mode=0o600)
                path.write_text("junk")
                self.assertIn("only the approved state reset", self.status()[key])
        (self.claim_directory / "claim.json").unlink()
        self.assertIn("only the approved state reset", self.status()["claim"])


class ReleaseCommandTests(CommandTestCase):
    def test_release_at_a_clean_finish_is_logged_and_keeps_the_checkout(self):
        token = self.claimed()
        self.put_job("001-job", stage="merged")
        self.put_job("002-job", stage="abandoned", writes=[{"state": "intended"}])
        self.put_job("003-job", stage="abandoned", pipeline="nominated",
                     candidate={"publication": "push-started"})
        self.call("cmd_controller_release", token=token)
        record = self.claim_record()
        self.assertIsNotNone(record["released_at"])
        self.assertEqual(record["checkout"], str(self.root))
        self.assertEqual(self.actions(), [("controller-release", "started"), ("controller-release", "done")])
        self.refused("released", "cmd_controller_check", token=token)

    def test_release_is_refused_while_work_is_open(self):
        token = self.claimed()
        cases = {
            "a job holding a slot": {"stage": "build"},
            "an intended write on a finished job": {"stage": "merged", "writes": [{"state": "intended"}]},
            "an intended write on a waiting job": {"stage": "needs-human", "writes": [{"state": "intended"}]},
            "an unconfirmed push": {"stage": "needs-human", "pipeline": "nominated",
                                    "candidate": {"publication": "push-started"}},
            "a resume check that has not passed": {"stage": "needs-human", "resume_check": {"passed": False}},
        }
        for label, changes in cases.items():
            with self.subTest(label):
                self.drop_jobs()
                self.put_job(**changes)
                self.refused("001-job", "cmd_controller_release", token=token)
                self.assertIsNone(self.claim_record()["released_at"])
        self.drop_jobs()
        self.put_job(stage="needs-info", resume_check={"passed": True})
        self.call("cmd_controller_release", token=token)

    def test_release_waits_for_an_intake_attempt_to_close(self):
        token = self.claimed()
        expected = self.pending_intake()
        self.refused("002-intake", "cmd_controller_release", token=token)
        self.assertFalse(_intake_admission.recover(self.root / "factory" / "jobs", expected))
        self.call("cmd_controller_release", token=token)

    def test_only_the_holder_releases_and_a_pause_does_not_stop_it(self):
        token = self.claimed()
        self.refused("not the controller", "cmd_controller_release", token=TOKEN_B)
        self.refused("no controller session", "cmd_controller_release")
        (self.state / "controller.barrier").touch(mode=0o600)
        self.call("cmd_controller_release", token=token)


class CheckCommandTests(CommandTestCase):
    def test_a_session_is_checked_for_a_job_and_a_role(self):
        token = self.claimed()
        self.put_job()
        self.assertEqual(self.call("cmd_controller_check", token=token), "controller check: ok\n")
        for role in ROLES:
            with self.subTest(role):
                self.assertEqual(self.call("cmd_controller_check", "001-job", role, token=token),
                                 "controller check: ok\n")
        self.call("cmd_controller_check", "1", "builder", token=token)

    def test_a_subject_and_a_listed_role_go_together(self):
        token = self.claimed()
        self.put_job()
        for label, args in (("no role", ("001-job",)), ("no subject", (None, "builder")),
                            ("an agent name", ("001-job", "factory-builder")), ("unlisted", ("001-job", "admin"))):
            with self.subTest(label):
                self.refused(", ".join(ROLES), "cmd_controller_check", *args, token=token)

    def test_unconfirmed_writes_and_an_open_resume_check_are_refused(self):
        token = self.claimed()
        self.put_job("001-job", pipeline="nominated", candidate={"publication": "push-started"})
        self.put_job("002-job", writes=[{"state": "intended"}])
        self.put_job("003-job", resume_check={"at": "x", "round": 1, "passed": True})
        for job_id in ("001-job", "002-job"):
            with self.subTest(job_id):
                self.refused("unconfirmed", "cmd_controller_check", job_id, "approver", token=token)
        self.refused("resume check", "cmd_controller_check", "003-job", "builder", token=token)
        self.call("cmd_controller_check", "003-job", "reviewer-code", token=token)

    def test_the_session_and_the_origin_are_checked(self):
        token = self.claimed()
        self.refused("no controller session", "cmd_controller_check")
        self.refused("not the controller", "cmd_controller_check", token=TOKEN_B)
        self.git("remote", "set-url", "origin", "https://github.com/example/other.git")
        self.refused("origin", "cmd_controller_check", token=token)


# Another process tries to claim. argv: code directory, state root, repository id, repository.
CONTENDER = r"""
import sys
sys.path.insert(0, sys.argv[1])
import _controller_claim
target = {"repository_id": int(sys.argv[3]), "repository": sys.argv[4]}
try:
    _controller_claim.start_session(sys.argv[2], target, "0" * 64, clock=lambda: 9, checkout="/elsewhere",
                                    pins="0" * 64, may_start=lambda record: True)
    print("started")
except _controller_claim.ClaimError as error:
    print(error.category)
"""


class TakeoverCommandTests(CommandTestCase):
    """The held session is TOKEN_A's, claimed in the first checkout."""

    def takeover_approval(self, root=None, **changes):
        status = self.status(root)
        return self.approval(**{"replaces": status["replaces"], "checkout": status["checkout"],
                                "old_session_stopped": True, **changes})

    def takeover(self, *args, root=None):
        return self.call("cmd_controller_takeover", *args, root=root)

    def refused_takeover(self, text, *args, root=None):
        """Refused with no token printed, nothing transferred, the files still there and both locks free."""
        before = self.claim_record()
        self.refused(text, "cmd_controller_takeover", *args, root=root)
        self.assertEqual(self.claim_record(), before)
        for path in filter(None, args):
            self.assertTrue(os.path.exists(path), path)
        self.assertLocksFree()

    def assertLocksFree(self):
        for name in ("claim.lock", "children.lock"):
            with (self.claim_directory / name).open("r+") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.assertIsNone(_controller_claim.held_state_root())

    def holder_digest(self):
        return self.claim_record()["controller_id"]

    def test_takeover_moves_the_session_and_flags_ordinary_builds(self):
        self.claim_session()
        self.put_job("001-job", round=2)
        self.put_job("002-job", stage="gate")
        self.put_job("003-job", stage="needs-human")
        self.put_job("004-job", pipeline="nominated", candidate=None)
        self.put_job("005-job", resume_check={"at": "earlier", "round": 1, "passed": True})
        path = self.takeover_approval()
        output = self.takeover(path)
        token = self.token_of(output)
        self.assertIn(token, output.strip().splitlines()[-1])
        self.assertIn("attested, not verified: the old session and the agents, checks and shells it started are "
                      "stopped", output)
        self.assertEqual(self.files_holding(token), [])
        self.assertFalse(os.path.exists(path))
        record = self.claim_record()
        self.assertEqual((record["epoch"], record["controller_id"], record["checkout"], record["released_at"],
                          record["pins"]),
                         (2, _controller_claim.session_digest(token), str(self.root), None,
                          _controller_claim.code_digest(CODE)))
        flags = {number: self.stored(f"00{number}-job").get("resume_check") for number in range(1, 6)}
        self.assertEqual((flags[1]["round"], flags[1]["passed"], flags[5]["round"], flags[5]["passed"]),
                         (2, False, 1, False))
        self.assertRegex(flags[1]["at"], r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
        self.assertEqual([flags[2], flags[3], flags[4]], [None, None, None])
        self.assertEqual(self.actions(), [("controller-takeover", "started"), ("controller-takeover", "done")])
        self.assertLocksFree()
        self.refused("not the controller", "cmd_controller_check", token=TOKEN_A)
        self.call("cmd_controller_check", "001-job", "reviewer-code", token=token)
        self.refused("resume check", "cmd_controller_check", "001-job", "builder", token=token)

    def test_takeover_is_refused_while_a_command_holds_the_lock(self):
        self.claim_session()
        path = self.takeover_approval()
        process, _, go = self.holder()
        before = self.claim_record()
        self.refused("running", "cmd_controller_takeover", path)
        self.assertEqual((self.claim_record(), os.path.exists(path)), (before, True))
        self.finish(process, go)
        self.token_of(self.takeover(path))

    def test_takeover_is_refused_while_a_factory_child_outlives_its_parent(self):
        self.claim_session()
        path = self.takeover_approval()
        published, go = self.orphan()
        before = self.claim_record()
        self.refused("running", "cmd_controller_takeover", path)
        self.assertEqual((self.claim_record(), os.path.exists(path)), (before, True))
        go.touch()
        self.wait_until_gone(published["pid"])
        self.token_of(self.takeover(path))

    def test_a_wrong_or_reused_approval_is_refused(self):
        self.claim_session()
        cases = {
            "another action": {"action": "claim-override"},
            "another holder": {"replaces": "0" * 64},
            "a released target": {"replaces": None},
            "another checkout": {"checkout": str(self.tools)},
            "another repository": {"repository": "example/other"},
            "another repository id": {"repository_id": safety.OTHER_ID},
            "the old session not stopped": {"old_session_stopped": False},
            "a word instead of True": {"old_session_stopped": "yes"},
            "an extra key": {"extra": 1},
        }
        for label, changes in cases.items():
            with self.subTest(label):
                self.refused_takeover("approval", self.takeover_approval(**changes))
        inside = Path(self.takeover_approval())
        moved = self.root / "approval.json"
        inside.rename(moved)
        self.refused_takeover("approval invalid", str(moved))
        good = self.takeover_approval()
        content = Path(good).read_bytes()
        self.takeover(good)
        self.refused_takeover_again(good, content)

    def refused_takeover_again(self, path, content):
        self.refused("approval invalid", "cmd_controller_takeover", path)
        Path(path).write_bytes(content)  # the same text written again no longer names the holder
        os.chmod(path, 0o600)
        self.refused_takeover("current holder", path)

    def test_a_held_takeover_run_record_refuses_before_the_approval_is_looked_at(self):
        self.claim_session()
        path = self.takeover_approval()
        with locked_run(self.claim_directory / "takeover-run.json", nonblocking=True):
            self.refused_takeover("transfer not authorized", path)
        self.assertEqual(self.actions(), [])

    def test_takeover_waits_for_unfinished_work_in_the_recorded_checkout(self):
        self.claim_session()
        other = self.other_checkout()
        self.put_job()
        path = self.takeover_approval()
        self.refused_takeover("unfinished or unconfirmed", path, root=other)
        self.drop_jobs()
        self.token_of(self.takeover(path, root=other))
        self.assertEqual(self.claim_record()["checkout"], str(other))

    def test_a_gone_checkout_needs_the_override_too(self):
        self.claim_session()
        other = self.other_checkout()
        (self.root / "factory" / "bin" / "job").rename(self.tools / "job-moved")
        path = self.takeover_approval(root=other)
        self.refused_takeover("claim-override", path, root=other)
        wrong = self.approval("claim-override", checkout=str(other))
        self.refused_takeover("another checkout", path, wrong, root=other)
        override = self.approval("claim-override", checkout=str(self.root))
        self.token_of(self.takeover(path, override, root=other))
        self.assertEqual((os.path.exists(path), os.path.exists(override)), (False, False))
        self.assertEqual(self.claim_record()["checkout"], str(other))
        [started] = [event for event in self.events() if event.get("stage") == "started"]
        self.assertEqual((started["action"], started["fields"]["claim_override"]["checkout"]),
                         ("controller-takeover", str(self.root)))

    def test_a_second_approval_for_the_same_holder_is_refused(self):
        self.claim_session()
        first, second = self.takeover_approval(), self.takeover_approval()
        self.takeover(first)
        self.refused_takeover("current holder", second)

    def test_a_takeover_between_reading_and_transfer_refuses_the_second(self):
        self.claim_session()
        first, second = self.takeover_approval(), self.takeover_approval()
        real, fired = _controller_claim.no_children, []

        def first_runs_now(state_root):
            if not fired:
                fired.append(True)
                self.token_of(self.takeover(first))
            return real(state_root)

        with patch.object(_controller_claim, "no_children", side_effect=first_runs_now):
            self.refused("current holder", "cmd_controller_takeover", second)
        self.assertEqual((self.claim_record()["epoch"], os.path.exists(first), os.path.exists(second)),
                         (2, False, True))
        self.assertLocksFree()

    def test_a_claim_between_approval_and_transfer_is_refused(self):
        self.claim_session()
        path = self.takeover_approval()
        real = _controller_claim.no_children

        def another_session_claims(state_root):
            self.call("cmd_controller_release", token=TOKEN_A)
            self.start(TOKEN_B)
            return real(state_root)

        with patch.object(_controller_claim, "no_children", side_effect=another_session_claims):
            self.refused("current holder", "cmd_controller_takeover", path)
        self.assertEqual((self.holder_digest(), os.path.exists(path)),
                         (_controller_claim.session_digest(TOKEN_B), True))
        self.assertLocksFree()

    def test_the_check_runs_under_the_locks(self):
        self.claim_session()
        path = self.takeover_approval()
        functions = self.ns()["cmd_controller_takeover"].__globals__
        real, seen = functions["require_previous_checkout"], []

        def while_checking(*args):
            self.assertStateBusy()
            result = subprocess.run([sys.executable, "-B", "-c", CONTENDER, str(CODE), str(self.state),
                                     str(safety.REPOSITORY_ID), safety.REPOSITORY], env=self.child_env(None),
                                    capture_output=True, text=True, timeout=60)
            seen.append(result.stdout.strip())
            return real(*args)

        with patch.dict(functions, {"require_previous_checkout": while_checking}):
            self.takeover(path)
        self.assertEqual(seen, ["contended"])

    def test_nothing_ever_claimed_is_answered_with_claim(self):
        self.initialized()
        path = self.approval(replaces=None, checkout=None, old_session_stopped=True)
        self.refused_takeover("job controller-claim", path)
        self.assertEqual(self.claim_record()["epoch"], 0)

    def test_a_released_claim_can_be_taken_over(self):
        self.released()
        path = self.takeover_approval()
        self.token_of(self.takeover(path))
        self.assertIsNone(self.claim_record()["released_at"])

    def test_an_interrupted_takeover_is_listed_and_a_new_approval_completes_it(self):
        points = {"after the event, before the transfer": (_safety_state, "use_approval", 1),
                  "after the transfer, before the bind": (_controller_claim, "bind_session", 2)}
        self.claim_session()
        self.put_job()
        for label, (module, name, epoch) in points.items():
            with self.subTest(label):
                before = self.claim_record()["epoch"]
                path = self.takeover_approval()
                with patch.object(module, name, side_effect=Interrupted):
                    with self.assertRaises(Interrupted):
                        self.takeover(path)
                self.assertEqual(TOKEN_LINE.findall(self.printed), [])
                self.assertEqual(self.claim_record()["epoch"], before + epoch - 1)
                self.assertLocksFree()
                listed = self.status()["unfinished_actions"]
                self.assertEqual((listed[-1]["action"], listed[-1]["reason"]),
                                 ("controller-takeover", "the maintainer said so"))
                token = self.token_of(self.takeover(self.takeover_approval()))
                self.assertEqual(self.status()["unfinished_actions"], [])
                self.assertEqual(self.holder_digest(), _controller_claim.session_digest(token))
                self.assertFalse(self.stored()["resume_check"]["passed"])

    def test_a_lost_session_with_a_mode_0_barrier_has_a_way_out(self):
        self.claim_session()
        job = self.put_job()
        record, content = self.claim_record(), job.read_bytes()
        os.chmod(self.claim_directory, 0)
        self.assertEqual(self.status()["barrier"], "mode 0")
        path = self.approval(replaces=record["controller_id"], checkout=record["checkout"],
                             old_session_stopped=True)
        self.refused("mode 0", "cmd_controller_takeover", path)
        self.assertEqual((os.path.exists(path), stat.S_IMODE(self.claim_directory.lstat().st_mode)), (True, 0))
        output = self.takeover()
        self.assertEqual(TOKEN_LINE.findall(output), [])
        self.assertIn("nothing was taken over", output)
        self.assertEqual((self.claim_record(), job.read_bytes()), (record, content))
        self.assertTrue((self.state / "controller.barrier").exists())
        self.assertEqual(self.actions(), [])
        self.token_of(self.takeover(self.takeover_approval()))
        self.assertEqual(_controller_claim.shared_pause_state(self.state), "unreadable")

    def test_a_job_that_cannot_be_read_does_not_strand_the_claim(self):
        self.claim_session()
        self.put_job("001-job").write_text("junk")
        self.put_job("002-job")
        output = self.takeover(self.takeover_approval())
        self.token_of(output)
        self.assertIn("001-job cannot be read", output)
        self.assertFalse(self.stored("002-job")["resume_check"]["passed"])

    def test_a_wrong_origin_refuses_both_forms_and_writes_nothing(self):
        self.claim_session()
        path = self.takeover_approval()
        self.git("remote", "set-url", "origin", "https://github.com/example/other.git")
        before = self.listing()
        self.refused_takeover("origin", path)
        self.refused_takeover("origin")
        self.assertEqual(self.listing(), before)

    def test_lost_safety_state_leaves_the_approval_the_claim_and_the_jobs(self):
        self.claim_session()
        job = self.put_job()
        path = self.takeover_approval()
        lost = {"state record": self.record, "genesis": self.state / "genesis", "ledger": self.ledger}
        for label, part in lost.items():
            with self.subTest(label):
                moved = self.tools / "moved"
                part.rename(moved)
                before = (job.read_bytes(), self.listing())
                self.refused_takeover("safety state refused", path)
                self.refused_takeover("safety state refused")
                self.assertEqual((job.read_bytes(), self.listing()), before)
                moved.rename(part)

    def test_a_home_without_state_is_refused_and_left_as_it_is(self):
        path = self.approval(replaces=None, checkout=None, old_session_stopped=True)
        before = self.listing()
        self.refused("not set up", "cmd_controller_takeover", path)
        self.refused("not set up", "cmd_controller_takeover")
        self.assertEqual((self.listing(), os.path.exists(path)), (before, True))


if __name__ == "__main__":
    unittest.main()
