"""What a factory child of a running command receives (HOST-03, D-01; plan 11-05).

Offline. Every test sets HOME to a temporary directory; the lock cases use real safety state, real locks and real
child processes. The token is synthetic, and only the presence of the two variables is ever printed. The launch
cases run the real controller check of `dispatch` (plan 11-08).
"""

import ast
import contextlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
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
import controller_fixtures
import test_controller_session as session  # a module import: its TestCases must not be collected here
from _config import check_environment, nominated_policy, worker_policy
from _nominated_git_guard import provider_environment
from _nominated_validation import (CONTROLLER_FILES, NOMINATION_CONTROLLER_FILES, NOMINATION_FACTORY_FILES,
                                   context, controller_names)
from _proof_cli import acp_has_model

CODE = ROOT / "factory" / "bin"
SESSION = ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND")
GIVEN = {"FACTORY_CONTROLLER": "f" * 64, "FACTORY_CONTROLLER_COMMAND": "e" * 32}  # synthetic
NO_LOCK = {"capture_output": True, "text": True, "check": False}
MODEL = "gpt-6.2-sol"
# The modules this phase connects to the running commands (O-11 note).
CONNECTED = ("_controller_claim.py", "_recovery_gate.py", "_retry_budget.py", "_effect_fence.py",
             "_effect_checkpoint.py", "_nomination_authority.py", "_nomination_store.py")
# Stands in for Copilot, as the model probe (--acp) and as a role; logs the presence of the variables only.
FAKE_COPILOT = """#!{python}
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
had = [n for n in ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND") if n in os.environ]
with open({log!r}, "a") as log:
    log.write(json.dumps(["probe" if "--acp" in args else "role", had]) + "\\n")
if "--acp" in args:
    for line in iter(sys.stdin.readline, ""):
        result = {{"models": {{"availableModels": [{{"modelId": {model!r}}}]}}}}
        print(json.dumps({{"jsonrpc": "2.0", "id": json.loads(line)["id"], "result": result}}), flush=True)
else:
    events = Path(os.environ["COPILOT_HOME"]) / "session-state" / args[args.index("--session-id") + 1]
    events.mkdir(parents=True)
    message = {{"type": "assistant.message", "data": {{"model": args[args.index("--model") + 1]}}}}
    (events / "events.jsonl").write_text(json.dumps(message) + "\\n")
    Path({output!r}).write_text("risk: low\\n")
"""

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
        self.checked_script("job")  # stands in for `job`, so that only the check of each call is logged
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


class LaunchEnvironmentTests(unittest.TestCase):
    """The real `dispatch.main` and model probe in a temporary checkout, with a fake copilot on PATH. `dispatch`
    runs the real controller check, so the test holds a real session; a factory child's nonce comes from a real
    process that holds the command, as the runner does around `dispatch`."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        tools = Path(temp.name).resolve()
        self.root, self.factory = tools / "checkout", tools / "checkout" / "factory"
        self.folder = self.factory / "jobs" / "001-job"
        self.folder.mkdir(parents=True)
        agents = self.root / ".github" / "agents"
        agents.mkdir(parents=True)
        (agents / "factory-nominated-intake.agent.md").write_text(
            "---\nname: factory-nominated-intake\ndescription: Test role\ntools: [read]\n---\n")
        self.config = json.loads((CODE.parent / "config.json").read_text())
        self.config["single_issue_model"] = MODEL
        (self.factory / "config.json").write_text(json.dumps(self.config))
        self.log = tools / "copilot.log"
        binary = tools / "bin"
        binary.mkdir()
        fake = binary / "copilot"
        fake.write_text(FAKE_COPILOT.format(python=sys.executable, log=str(self.log), model=MODEL,
                                            output=str(self.folder / "intake.md")))
        fake.chmod(0o700)
        self.authorization = tools / "authorization.json"
        self.authorization.write_text(json.dumps({
            "model_calls": True, "job": "001-job", "issue": 1, "repository": "example/project",
            "operator": "operator", "model": MODEL}))
        environment = patch.dict(os.environ, {
            "HOME": str(tools / "home"), "COPILOT_HOME": str(tools / "copilot"),
            "PATH": f"{binary}{os.pathsep}{os.environ['PATH']}", **GIVEN})
        environment.start()
        self.addCleanup(environment.stop)
        self.token = controller_fixtures.hold_controller(self, checkout=self.root, repository="example/project")
        self.tools = tools
        self.dispatch = runpy.run_path(str(CODE / "dispatch"))["main"].__globals__
        self.dispatch.update(REPO=self.root, FACTORY=self.factory)

    @contextlib.contextmanager
    def running_command(self):
        """Another process holds this session's command for the length of the block; yields its nonce."""
        ready, go = self.tools / "ready", self.tools / "go"
        environment = {key: value for key, value in os.environ.items() if key != "FACTORY_CONTROLLER_COMMAND"}
        environment["FACTORY_CONTROLLER"] = self.token
        process = subprocess.Popen([sys.executable, "-B", "-c", session.CHILD, str(CODE), str(self.root), "hold",
                                    str(ready), str(go)], env=environment, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        try:
            end = time.monotonic() + 60
            while not ready.exists():
                self.assertIsNone(process.poll(), "the holder ended early")
                self.assertLess(time.monotonic(), end)
                time.sleep(0.01)
            yield json.loads(ready.read_text())["nonce"]
        finally:
            go.touch()
            process.communicate(timeout=60)
            ready.unlink(missing_ok=True)
            go.unlink()

    def launch(self, *, nominated, guard=False, code=0):
        """Run dispatch for the intake role; returns the call that started the role and the environment the role
        got: the given one, else what it inherited from os.environ at the call."""
        model_policy = nominated_policy(self.config) if nominated else worker_policy(self.config, False)
        (self.folder / "job.json").write_text(json.dumps({
            "id": "001-job", "issue": 1, "stage": "intake", "round": 0, "pr": None, "branch": "factory/001-job",
            "worktree": str(self.root / ".worktrees" / "001-job"), "model_policy": model_policy,
            "issue_url": "https://github.com/example/project/issues/1",
            **({"pipeline": "nominated"} if nominated else {})}))
        argv = ["dispatch", "001-job", "intake"]
        if nominated:
            argv += ["--authorization", str(self.authorization)]
        overrides = {}
        if guard:  # the guard's own checks need a running controller action; only its launch path is wanted
            overrides = {name: (lambda *_, **__: None) for name in
                         ("guard_role_git", "role_launch_boundary", "reserve_role_launch")}
            overrides["git_guard_active"] = lambda: True
        (self.folder / "intake.md").unlink(missing_ok=True)
        self.log.unlink(missing_ok=True)
        real, received = subprocess.run, []

        def record(*args, **kwargs):
            environment = kwargs.get("env")
            received.append(dict(os.environ if environment is None else environment))
            return real(*args, **kwargs)

        with patch.dict(self.dispatch, overrides), patch.object(sys, "argv", argv), \
                patch.object(subprocess, "run", side_effect=record) as run, \
                self.assertRaises(SystemExit) as ended:
            self.dispatch["main"]()
        if code != 0:
            self.assertIn(code, str(ended.exception.code))
            return run.call_args, None
        self.assertEqual(ended.exception.code, 0)
        return run.call_args, received[-1]

    def started(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    PATHS = (("ordinary", {"nominated": False}, [["role", []]], {"cwd", "env"}),
             ("nominated, guard active", {"nominated": True, "guard": True}, [["probe", []], ["role", []]],
              {"cwd", "env"}),
             ("nominated, guard inactive", {"nominated": True}, [["probe", []], ["role", []]], {"cwd"}))

    def test_no_role_or_probe_gets_the_session_on_any_launch_path(self):
        for label, options, expected, keywords in self.PATHS:
            for given in (SESSION, SESSION[:1], SESSION[1:]):
                with self.subTest(label, given=given), patch.dict(os.environ):
                    for name in set(SESSION) - set(given):
                        del os.environ[name]
                    nested = "FACTORY_CONTROLLER_COMMAND" in given
                    with (self.running_command() if nested else contextlib.nullcontext()) as nonce:
                        if nested:
                            os.environ["FACTORY_CONTROLLER_COMMAND"] = nonce
                        call, received = self.launch(**options)
                    self.assertEqual(self.started(), expected)
                    self.assertEqual(set(call.kwargs), keywords)
                    self.assertEqual(set(SESSION) & set(received), set())
                    self.assertEqual(received["PATH"], os.environ["PATH"])
                    self.assertEqual(received["GH_REPO"], "github.com/example/project")
                    self.assertEqual({name for name in SESSION if name in os.environ}, set(given))

    def test_the_launch_sites_drop_a_session_that_reappears_during_the_command(self):
        """The command takes both values out of os.environ (11-08); each launch still drops them itself."""
        which, reappeared = shutil.which, []

        def reappear(*args, **kwargs):  # `dispatch` looks up copilot after the check and before any launch
            reappeared.append(True)
            os.environ.update(GIVEN)
            return which(*args, **kwargs)

        del os.environ["FACTORY_CONTROLLER_COMMAND"]
        for label, options, expected, _ in self.PATHS:
            with self.subTest(label), patch.dict(os.environ), patch.object(shutil, "which", side_effect=reappear):
                reappeared.clear()
                call, received = self.launch(**options)
                self.assertTrue(reappeared)
                self.assertEqual(self.started(), expected)
                self.assertEqual(set(call.kwargs), {"cwd", "env"})
                self.assertEqual(set(SESSION) & set(call.kwargs["env"]), set())
                self.assertEqual(set(SESSION) & set(received), set())

    def test_without_the_session_the_launches_are_built_as_before(self):
        for name in SESSION:
            del os.environ[name]  # restored by the patch.dict of setUp; the adopted session is still this one's
        bound = {**os.environ, "GH_REPO": "github.com/example/project"}
        for options, expected in (({"nominated": False}, {"cwd": self.root, "env": None}),
                                  ({"nominated": True}, {"cwd": self.root}),
                                  ({"nominated": True, "guard": True},
                                   {"cwd": self.root, "env": provider_environment(bound)})):
            call, received = self.launch(**options)
            self.assertEqual(call.kwargs, expected)
            self.assertEqual(set(SESSION) & set(received), set())

    def test_without_a_session_of_its_own_nothing_is_launched(self):
        del os.environ["FACTORY_CONTROLLER"]
        _controller_claim.forget_session()
        for name in SESSION[1:], ():
            for label, options, _, _ in self.PATHS:
                with self.subTest(label, given=name), patch.dict(os.environ):
                    if not name:
                        del os.environ["FACTORY_CONTROLLER_COMMAND"]
                    self.launch(**options, code="controller check refused: no controller session")
                    self.assertFalse(self.log.exists())

    def test_the_probe_provider_and_checks_environments_drop_the_session(self):
        for label, environment in (("a given environment", dict(os.environ)), ("an inherited one", None)):
            with self.subTest(label):
                self.log.unlink(missing_ok=True)
                self.assertTrue(acp_has_model(self.root.parent, environment, model=MODEL))
                self.assertEqual(self.started(), [["probe", []]])
        self.assertEqual(set(SESSION) & set(provider_environment(os.environ)), set())
        self.assertEqual(set(SESSION) & set(check_environment()), set())


class PinTests(unittest.TestCase):
    def run_binding(self, **grant):
        return {"version": 3, "mode": "ordinary", "scenario": "ordinary", "issue": 1, "base": "main",
                "repository": "example/project", "scenarios": {"ordinary": {"job": None}}, "grant": grant}

    def pins(self, run):
        with patch.object(_nominated_validation, "checkout_context", return_value={}):
            return set(context(ROOT, run, "preflight")["factory_files"])

    def test_only_a_grant_with_a_nomination_pins_the_connected_modules(self):
        connected = {f"factory/bin/{name}" for name in CONNECTED}
        bound, unbound = self.run_binding(nomination={"comment_id": 1}), self.run_binding()
        self.assertLessEqual(set(CONNECTED), set(controller_names(bound)))
        self.assertLessEqual(connected, self.pins(bound))
        self.assertEqual(set(CONNECTED) & set(controller_names(unbound)), set())
        self.assertEqual(connected & self.pins(unbound), set())
        self.assertEqual(set(CONNECTED) & set(CONTROLLER_FILES), set())

    def test_every_module_a_factory_command_imports_is_pinned(self):
        sources = {path.stem: path for path in CODE.glob("*.py")}
        commands = ("job", "dispatch", "route", "gate", "nominate")
        sources.update({name: CODE / name for name in commands})
        reached, waiting = set(), [*commands, "_nominated_runner"]
        while waiting:
            name = waiting.pop()
            if name in reached:
                continue
            reached.add(name)
            for node in ast.walk(ast.parse(sources[name].read_text())):
                if isinstance(node, ast.Import):
                    waiting += [alias.name for alias in node.names if alias.name in sources]
                elif isinstance(node, ast.ImportFrom) and node.module in sources:
                    waiting.append(node.module)
        pinned = {name.removesuffix(".py") for name in (
            *CONTROLLER_FILES, *NOMINATION_CONTROLLER_FILES, *NOMINATION_FACTORY_FILES, *commands,
            "_nominated_git_guard.py", "_nominated_grant.py", "_intake_admission.py")}
        self.assertEqual(sorted(reached - pinned), [])


if __name__ == "__main__":
    unittest.main()
