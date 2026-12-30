"""What a factory child of a running command receives (HOST-03, D-01; plan 11-05).

Offline. Every test sets HOME to a temporary directory; the lock cases use real safety state, real locks and real
child processes. The token is synthetic, and only the presence of the two variables is ever printed. No running
command is refused by anything here.
"""

import json
import os
import runpy
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _controller_claim
import _nominated_executor
import _nominated_validation
import test_controller_session as session  # a module import: its TestCases must not be collected here
from _config import worker_policy

CODE = ROOT / "factory" / "bin"
SESSION = ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND")
NO_LOCK = {"capture_output": True, "text": True, "check": False}

# Prints which of the two variables this process was given; never a value.
PRESENCE = ("import json, os; print(json.dumps([n for n in ('FACTORY_CONTROLLER', 'FACTORY_CONTROLLER_COMMAND') "
            "if n in os.environ]))")
# A factory command that runs the real check, as the given command, for the given checkout.
CHECKED = """#!{python}
import json, os, sys
sys.path.insert(0, {code!r})
from _nominated_runner import controller_command
had = [n for n in ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND") if n in os.environ]
name = sys.argv[1] if sys.argv[1:] and sys.argv[1].isalpha() else "sync"
try:
    with controller_command({root!r}, command=name, environment=os.environ):
        result = "passed"
except Exception as error:
    result = str(error)
line = json.dumps({{"command": name, "result": result, "had": had}})
with open({log!r}, "a") as log:
    log.write(line + "\\n")
print(line)
"""


class FactoryChildTests(session.SessionTestCase):
    def setUp(self):
        super().setUp()
        self.claim_session()
        for name in SESSION:
            os.environ.pop(name, None)  # restored by the patch.dict of the base setUp
        self.binary = self.root / "factory" / "bin"  # a copy of this repository's commands
        self.log = self.tools / "checked.log"

    def checked_script(self, name, directory=None):
        path = (directory or self.binary) / name
        path.write_text(CHECKED.format(python=sys.executable, code=str(CODE), root=str(self.root),
                                       log=str(self.log)))
        path.chmod(0o700)
        return path

    def logged(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def spy(self):
        return patch.object(subprocess, "run", wraps=subprocess.run)

    def test_a_factory_child_of_a_running_command_passes_the_check(self):
        probe = self.checked_script("probe")
        for function, argv in ((_nominated_executor.command, [sys.executable, str(probe)]),
                               (_nominated_executor.command, [probe]),
                               (_nominated_validation.execute_command, [sys.executable, str(probe)])):
            with self.subTest(function=function.__module__, argv=len(argv)):
                with self.check(), self.spy() as spy:
                    code, output = function(self.root, argv)
                    nonce = _controller_claim.command_nonce()
                self.assertEqual((code, json.loads(output)),
                                 (0, {"command": "sync", "result": "passed", "had": list(SESSION)}))
                options = spy.call_args.kwargs
                self.assertNotIn("pass_fds", options)
                self.assertEqual([options["env"][name] for name in SESSION], [session.TOKEN_A, nonce])
                self.assertNotIn("FACTORY_CONTROLLER", os.environ)  # only the child's copy has them

    def test_nothing_else_gets_them(self):
        probe = self.checked_script("probe")
        outside = self.checked_script("probe", self.root)
        shutil.copy2(probe, self.binary / "job")
        cases = {
            "another program": [sys.executable, "-c", PRESENCE],
            "a factory path as a later argument": [sys.executable, "-c", PRESENCE, str(probe)],
            "a script outside factory/bin": [sys.executable, str(outside)],
            "a job command that runs no check": [sys.executable, str(self.binary / "job"), "runner-inputs"],
        }
        for label, argv in cases.items():
            for function in (_nominated_executor.command, _nominated_validation.execute_command):
                with self.subTest(label, function=function.__module__), self.check(), self.spy() as spy:
                    code, output = function(self.root, argv)
                    self.assertEqual(code, 0)
                    had = json.loads(output)
                    self.assertEqual(had["had"] if isinstance(had, dict) else had, [])
                    self.assertIsNone(spy.call_args.kwargs["env"])

    def test_the_real_route_child_passes_both_job_calls(self):
        self.checked_script("job")  # stands in for `job`, which does not run the check until 11-08
        config = json.loads((CODE.parent / "config.json").read_text())
        folder = self.root / "factory" / "jobs" / "001-job"
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({
            "id": "001-job", "issue": 1, "intake": {"risk": "low", "surfaces": []},
            "model_policy": worker_policy(config, False)}))
        with self.check():
            code, output = _nominated_executor.command(
                self.root, [sys.executable, str(self.binary / "route"), "001-job"])
        self.assertEqual(code, 0, output)
        self.assertEqual([(line["command"], line["result"]) for line in self.logged()],
                         [("sync", "passed"), ("agents", "passed")])

    def test_the_merge_gate_child_passes_the_check(self):
        self.checked_script("gate").write_text(
            CHECKED.format(python=sys.executable, code=str(CODE), root=str(self.root), log=str(self.log))
            + "sys.exit(1)\n")
        namespace, job = self.merge_namespace()
        with self.check(), self.spy() as spy:
            namespace["cmd_merge"](job)
        self.assertEqual([line["result"] for line in self.logged()], ["passed"])
        self.assertNotIn("pass_fds", spy.call_args.kwargs)

    def merge_namespace(self):
        """The real cmd_merge up to its gate call, in a temporary checkout; everything remote is stubbed."""
        namespace = runpy.run_path(str(CODE / "job"))["cmd_merge"].__globals__
        namespace.update(
            REPO=self.root, BIN=self.binary, CONFIG={**namespace["CONFIG"], "auto_merge": True},
            sync=lambda job: job, git=Mock(return_value=SimpleNamespace(returncode=0, stdout="")),
            escalate=Mock(), save=Mock(), advance=Mock(side_effect=lambda job, stage: job))
        return namespace, {"id": "001-job", "stage": "merging", "pr": None, "round": 1, "branch": "factory/001-job"}

    def test_without_a_command_lock_every_call_is_built_as_before(self):
        probe = self.checked_script("probe")
        argv = [sys.executable, str(probe)]
        namespace, job = self.merge_namespace()
        done = SimpleNamespace(returncode=1, stdout="", stderr="")
        os.environ["FACTORY_CONTROLLER"] = session.TOKEN_A  # given by the session, but no command is running
        for function in (_nominated_executor.command, _nominated_validation.execute_command):
            with self.subTest(function=function.__module__), \
                    patch.object(subprocess, "run", return_value=done) as run:
                function(self.root, argv)
                self.assertEqual(run.call_args.args, (argv,))
                self.assertEqual(run.call_args.kwargs, {"cwd": self.root, "env": None, **NO_LOCK})
        with patch.object(subprocess, "run", return_value=done) as run:
            namespace["cmd_merge"](job)
        self.assertEqual(run.call_args.args, ([str(self.binary / "gate"), "001-job", "--merge"],))
        self.assertEqual(run.call_args.kwargs, {"capture_output": True, "text": True})

    def test_an_adopted_session_forwards_only_a_token_it_was_given(self):
        probe = self.checked_script("probe")
        _controller_claim.adopt_session(self.state, session.TARGET,
                                        _controller_claim.session_digest(session.TOKEN_A), home=self.home)
        argv = [sys.executable, str(probe)]
        with self.check(), self.spy() as spy:  # adopted, and the token in the environment (the 11-06 setups)
            _, output = _nominated_executor.command(self.root, argv)
        self.assertEqual(json.loads(output)["result"], "passed")
        with self.check(environment={}), self.spy() as spy:  # adopted alone: the digest is all there is
            _, output = _nominated_executor.command(self.root, argv)
        self.assertIsNone(spy.call_args.kwargs["env"])
        self.assertEqual(json.loads(output),
                         {"command": "sync", "result": session.PREFIX + "no controller session", "had": []})


if __name__ == "__main__":
    unittest.main()
