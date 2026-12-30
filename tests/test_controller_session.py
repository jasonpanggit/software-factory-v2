"""Session claim, command lock, composite check and runner lease (HOST-03, HOST-05; plan 11-01).

Offline. Every test sets HOME to a temporary directory, creates real safety state with `job state-setup` and uses
real child processes for every lock case. Nothing here is connected to a running factory command.
"""

import fcntl
import json
import os
import pwd
import signal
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
import _safety_state
import test_safety_state as safety  # a module import: its TestCases must not be collected here
from _controller_claim import ClaimError
from _nominated_runner import ControllerRefused, controller_command, controller_run_lease, require_state_origin
from _safety_state import StateError
from _validation_state import PreDispatchRefused, ValidationError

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

    def orphan(self):
        """A factory child that outlives its killed parent. Returns (published, go file)."""
        process, published, go = self.holder("parent")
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
                if url is None:
                    lease.require_job(job, command="advance")
                    continue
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
                path.unlink(missing_ok=True) if changes else None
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


if __name__ == "__main__":
    unittest.main()
