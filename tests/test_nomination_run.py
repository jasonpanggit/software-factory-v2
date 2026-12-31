"""Offline tests for the operator-run nomination path (plan 08.2-01).

Only the tracer (test_comment_to_admitted_job_to_dashboard) proves the operator
commands: every step there is a subprocess of a checkout copy, with no patch of
factory code. The other tests reuse the admission fixture of
test_nominated_integration, which patches new_run, the preflight reads, the
provider and the bound environment.

gh is a fake program over a fabricated state file. copilot and network git are
forbidden stubs that record any use. Nothing here contacts GitHub, a model or
the network.
"""

import contextlib
import copy
import hashlib
import http.client
import io
import json
import os
import re
import select
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit
import controller_fixtures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import test_nominated_integration as base  # a module import: discovery must not run its TestCase twice
from _dashboard_proof import (_chromium, _DevTools, _observe, _route_bytes, capture_ui_snapshot,
                              find_browser, serve_snapshot)
from _nominated_executor import perform
from _nominated_grant import read_scope
from _nominated_runner import (NOMINATION_READ_ONLY, drive, execute, needs_nomination_check,
                               require_nomination)
from _nominated_validation import ACCEPTED_STEPS, controller_names
from _validation_state import (ORDINARY, PreDispatchRefused, ValidationError, read_run, save_run)
from nominated_validation import view

REPOSITORY = "jasonpanggit/software-factory-v2-sandbox"
REPOSITORY_ID = 990001
ISSUE = 30
COMMENT_ID = 4500000001
AUTHOR_ID = 7700001
LOGIN = "maintainer-octo"
CREATED = "2026-12-29T08:00:00Z"
CREATED_EPOCH = int(datetime(2026, 12, 29, 8, tzinfo=timezone.utc).timestamp())
REFERENCE = f"nomination-comment-{COMMENT_ID}"
JOB = "001-add-a-number"
COMMENT_URL = f"https://github.com/{REPOSITORY}/issues/{ISSUE}#issuecomment-{COMMENT_ID}"
MATCHED_LABEL = ("job record matched the nomination recorded at admission "
                 "(as of this snapshot; GitHub not rechecked)")
TITLE, BODY = "Add a number", "An offline fixture."
REPO_ENDPOINT = f"repos/{REPOSITORY}"
COMMENT_ENDPOINT = f"{REPO_ENDPOINT}/issues/comments/{COMMENT_ID}"
ISSUE_ENDPOINT = f"{REPO_ENDPOINT}/issues/{ISSUE}"
PERMISSION_ENDPOINT = f"{REPO_ENDPOINT}/collaborators/{LOGIN}/permission"
NOMINATION_ENDPOINTS = (REPO_ENDPOINT, COMMENT_ENDPOINT, ISSUE_ENDPOINT, PERMISSION_ENDPOINT)
STEPS = ["preflight", "create", "route", "advance-spec", "spec-writer", "advance-build", "builder",
         "runner-before", "candidate", "committed-gate", "publish", "advance-gate", "remote-check",
         "reviewer-code", "advance-approve", "approver", "merge", "verify-ordinary"]
ROLE_WRITE = {"approver": "approve_write", "builder": "build_write", "reviewer-code": "review_write",
              "spec-writer": "spec_write"}
# Local read operations the real flow may run; anything else in the git log fails the tracer.
GIT_READS = {"rev-parse", "remote", "config", "status", "diff", "ls-files"}
GIT_NETWORK = {"fetch", "push", "pull", "clone", "ls-remote"}

FAKE_GH = """#!@PYTHON@
import json, sys, time
args = sys.argv[1:]
with open(@LOG@, "a") as stream:
    stream.write(json.dumps(args) + "\\n")
with open(@STATE@) as stream:
    state = json.load(stream)
if "*" in state["failures"]:
    print("gh: fabricated-gh-stderr-marker (HTTP %s)" % state["failures"]["*"], file=sys.stderr)
    sys.exit(1)
if args == ["auth", "token", "--hostname", "github.com", "--no-refresh"]:
    print("fabricated-offline-token")
    sys.exit(0)
if args == ["api", "--hostname", "github.com", "user", "--jq", ".login"]:
    print(state["user"])
    sys.exit(0)
if args[:5] != ["api", "--hostname", "github.com", "--method", "GET"] or len(args) not in (6, 8):
    sys.exit(1)
endpoint, extra = args[5], args[6:]
failure = state["failures"].get(endpoint)
if failure == "sleep":
    time.sleep(10)
    sys.exit(1)
if failure is not None:
    print("gh: fabricated-gh-stderr-marker (HTTP %s)" % failure, file=sys.stderr)
    sys.exit(1)
if endpoint not in state["responses"]:
    print("gh: fabricated-gh-stderr-marker (HTTP 404)", file=sys.stderr)
    sys.exit(1)
value = state["responses"][endpoint]
if not extra:
    sys.stdout.write(json.dumps(value))
elif extra == ["--jq", ".commit.sha"]:
    print(value["commit"]["sha"])
else:
    sys.exit(1)
"""


@contextlib.contextmanager
def effect_guard(fake_gh):
    """base.offline_effect_guard, except: the fake gh may run, and only loopback may be reached."""
    original_popen = subprocess.Popen
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_create_connection = socket.create_connection

    def reject(*_args, **_kwargs):
        raise AssertionError("offline nomination test attempted a protected external effect")

    def guarded_popen(args, *popen_args, **popen_kwargs):
        argv = shlex.split(args) if isinstance(args, str) else [str(arg) for arg in args]
        if argv:
            executable = Path(argv[0]).name
            if executable == "gh":
                search = (popen_kwargs.get("env") or os.environ).get("PATH")
                if shutil.which("gh") != fake_gh or shutil.which(argv[0], path=search) != fake_gh:
                    reject()
            if executable == "copilot":
                reject()
            if executable == "git" and any(item in {"push", "fetch", "ls-remote"} for item in argv[1:]):
                reject()
        return original_popen(args, *popen_args, **popen_kwargs)

    def loopback(address):
        return isinstance(address, tuple) and address[0] == "127.0.0.1"

    def connect(sock, address):
        if not loopback(address):
            reject()
        return original_connect(sock, address)

    def connect_ex(sock, address):
        if not loopback(address):
            reject()
        return original_connect_ex(sock, address)

    def create_connection(address, *args, **kwargs):
        if not loopback(address):
            reject()
        return original_create_connection(address, *args, **kwargs)

    with patch("subprocess.Popen", new=guarded_popen), \
            patch.object(socket.socket, "connect", new=connect), \
            patch.object(socket.socket, "connect_ex", new=connect_ex), \
            patch.object(socket.socket, "sendto", new=reject), \
            patch("socket.create_connection", new=create_connection):
        yield


class NominationRunTests(unittest.TestCase):
    # Borrowed functions, not inheritance: the legacy tests must not be collected again.
    git = base.NominatedIntegrationTests.git
    configure_admission = base.NominatedIntegrationTests.configure_admission
    approved = base.NominatedIntegrationTests.approved
    ordinary_fixture = base.NominatedIntegrationTests.ordinary_fixture
    fabricated_fetch = base.NominatedIntegrationTests.fabricated_fetch

    def setUp(self):
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        self.tools = Path(tools.name).resolve()
        self.fakes = self.tools / "fakes"
        self.fakes.mkdir()
        self.fake_gh = str(self.fakes / "gh")
        with patch.object(base, "offline_effect_guard", lambda: effect_guard(self.fake_gh)):
            base.NominatedIntegrationTests.setUp(self)
        self.root = self.root.resolve()
        self.directory = self.directory.resolve()
        self.gh_state = self.tools / "gh-state.json"
        self.gh_log, self.git_log, self.copilot_log = (self.tools / name for name in
                                                       ("gh.log", "git.log", "copilot.log"))
        self.install_fakes()
        self.write_allowlist(self.directory / "allowlist.json")
        for name in ("home", "gh-config", "copilot-home"):
            (self.tools / name).mkdir()
        # A sanitized environment built from nothing: no token or provider variable can be present.
        self.tool_env = {
            "PATH": f"{self.fakes}{os.pathsep}/usr/bin{os.pathsep}/bin", "HOME": str(self.tools / "home"),
            "GH_CONFIG_DIR": str(self.tools / "gh-config"), "COPILOT_HOME": str(self.tools / "copilot-home"),
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "TMPDIR": tempfile.gettempdir(),
        }
        environment = patch.dict(os.environ, self.tool_env, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        # Setup refuses comments created before it runs and the fixture comment is dated, so setup runs at epoch 1.
        self.command("-c", "import runpy, sys, time; time.time = lambda: 1; sys.path.insert(0, 'factory/bin'); "
                     f"sys.argv = ['job', 'state-setup', '{REPOSITORY_ID}', '{REPOSITORY}']; "
                     "runpy.run_path('factory/bin/job', run_name='__main__')").check_returncode()
        self.tool_env["FACTORY_CONTROLLER"] = controller_fixtures.hold_controller(
            self, checkout=self.root, repository=REPOSITORY, repository_id=REPOSITORY_ID, home=self.tools / "home")

    def install_fakes(self):
        real_git = shutil.which("git")
        self.assertIsNotNone(real_git)
        gh = FAKE_GH
        for marker, value in (("@PYTHON@", sys.executable), ("@LOG@", repr(str(self.gh_log))),
                              ("@STATE@", repr(str(self.gh_state)))):
            gh = gh.replace(marker, value)
        scripts = {
            "gh": gh,
            "copilot": ("#!/bin/sh\n"
                        f"printf '%s\\n' \"$*\" >> {shlex.quote(str(self.copilot_log))}\nexit 97\n"),
            "git": ("#!/bin/sh\n"
                    f"{{ printf '%s\\037' \"$@\"; printf '\\n'; }} >> {shlex.quote(str(self.git_log))}\n"
                    "for argument in \"$@\"; do\n"
                    "  case \"$argument\" in\n"
                    "    fetch|push|pull|clone|ls-remote) echo refused >&2; exit 97;;\n"
                    "  esac\n"
                    "done\n"
                    f"exec {shlex.quote(real_git)} \"$@\"\n"),
        }
        for name, content in scripts.items():
            (self.fakes / name).write_text(content)
            (self.fakes / name).chmod(0o700)

    def write_private(self, path, value):
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        path.chmod(0o600)

    def write_allowlist(self, path, users=(AUTHOR_ID,)):
        self.write_private(path, {"version": 1, "users": list(users)})

    def github(self):
        """Fabricated GitHub answers for one eligible /factory run comment."""
        config = json.loads((self.root / "factory" / "config.json").read_text())
        return {
            "user": "operator", "failures": {}, "responses": {
                REPO_ENDPOINT: {"id": REPOSITORY_ID, "full_name": REPOSITORY},
                COMMENT_ENDPOINT: {
                    "id": COMMENT_ID, "issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/{ISSUE}",
                    "user": {"login": LOGIN, "id": AUTHOR_ID}, "body": "/factory run",
                    "created_at": CREATED, "updated_at": CREATED},
                ISSUE_ENDPOINT: {
                    "number": ISSUE, "title": TITLE, "body": BODY, "state": "open", "user": {"login": "author"},
                    "html_url": f"https://github.com/{REPOSITORY}/issues/{ISSUE}"},
                PERMISSION_ENDPOINT: {"permission": "admin", "role_name": "maintain",
                                      "user": {"login": LOGIN, "id": AUTHOR_ID}},
                f"{REPO_ENDPOINT}/branches/main/protection": {
                    "required_status_checks": {"checks": [{
                        "context": config["single_issue_check"]["name"],
                        "app_id": config["single_issue_check"]["app_id"]}]},
                    "enforce_admins": {"enabled": True}},
                f"{REPO_ENDPOINT}/branches/main": {"commit": {"sha": self.git("rev-parse", "HEAD")}},
            },
        }

    def serve_github(self, value):
        self.gh_state.write_text(json.dumps(value))

    def log_lines(self, path):
        return path.read_text().splitlines() if path.exists() else []

    def gh_calls(self):
        return [json.loads(line) for line in self.log_lines(self.gh_log)]

    def git_calls(self):
        """Each logged git argv with its leading global options removed."""
        calls = []
        for line in self.log_lines(self.git_log):
            argv = line.split("\x1f")[:-1]
            index = 0
            while index < len(argv) and argv[index].startswith("-"):
                index += 2 if argv[index] in ("-c", "-C") else 1
            calls.append(argv[index:])
        return calls

    def command(self, *argv):
        return subprocess.run([sys.executable, "-B", *argv], cwd=self.root, env=self.tool_env,
                              capture_output=True, text=True, check=False, timeout=180)

    def nominate(self, grant_path, *, comment=COMMENT_ID, allowlist=None):
        return self.command("factory/bin/nominate", "--grant", str(grant_path), "--comment", str(comment),
                            "--allowlist", str(allowlist or self.directory / "allowlist.json"))

    def copy_operator_files(self):
        shutil.copy2(ROOT / "factory" / "dashboard.html", self.root / "factory" / "dashboard.html")
        (self.root / "tests").mkdir(exist_ok=True)
        shutil.copy2(ROOT / "tests" / "nominated_validation.py", self.root / "tests" / "nominated_validation.py")

    def draft(self, state):
        """The operator's hand-written draft: literal constants, the checkout's config and git only."""
        config = json.loads((self.root / "factory" / "config.json").read_text())
        return {
            "version": 3, "mode": "ordinary", "run_id": uuid.uuid4().hex, "host": "github.com",
            "state": str(state), "repository": REPOSITORY, "operator": "operator", "issue": ISSUE,
            "base": config["base_branch"], "check": config["single_issue_check"], "checkout": str(self.root),
            "model": config["single_issue_model"], "base_sha": self.git("rev-parse", "HEAD"),
            "read_only_decision": "readonly", "steps": {"ordinary": list(STEPS)},
            "role_limits": {"ordinary": 4},
            "role_flags": {role: ["model_calls", flag] for role, flag in ROLE_WRITE.items()},
            "usage_nano_credits": 100, "poll": {"reads": 3, "seconds": 10, "interval": 1},
            "source_paths": ["fixture/arithmetic.py"], "target_job": JOB,
            "intake_acceptance": {"decision": "ACCEPT", "reference": REFERENCE, "risk": "low", "surfaces": []},
        }

    def write_receipt(self, receipt_path, grant_path, run_id):
        self.write_private(receipt_path, {
            "gate": "B", "approved": True, "run_id": run_id, "operator": "operator",
            "grant_sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest(),
            "read_only_decision": "readonly",
        })

    def operator_command(self, *argv):
        result = self.command("tests/nominated_validation.py", *argv)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def render_nominator(self, url, job):
        """Load the served view in a real browser and return each card's .nominator text and links."""
        browser = find_browser()
        self.assertIsNotNone(browser, "a browser is required for this test")
        prefix = url.rsplit("/", 1)[0] + "/"
        allowed = frozenset(prefix + path for path in
                            ("dashboard.html", "validation.json", "report.md", f"jobs/{job}/job.json",
                             f"jobs/{job}/round-1/checks.md", f"jobs/{job}/round-1/review-code.md"))
        deadline = time.monotonic() + 30
        with _chromium(browser, "/".join(url.split("/")[:3])) as (out, stream):
            cdp = _DevTools(out, stream, allowed)
            session, _ = _observe(cdp, url, deadline)
            answer = cdp.call("Runtime.evaluate", {
                "expression": "[...document.querySelectorAll('article.card .nominator')].map(node => "
                              "({text: node.innerText, hrefs: [...node.querySelectorAll('a')].map(a => a.href)}))",
                "returnByValue": True}, deadline, session)
        return answer["result"]["value"]

    @contextlib.contextmanager
    def view_command(self, state):
        """The operator's real view command on the checkout copy; yields the URL it prints."""
        process = subprocess.Popen(
            [sys.executable, "-B", "tests/nominated_validation.py", "view", "--state", str(state)],
            cwd=self.root, env=self.tool_env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            self.assertTrue(select.select([process.stdout], [], [], 60)[0], "the view printed no URL")
            yield json.loads(process.stdout.readline())["dashboard_url"]
        finally:
            process.terminate()
            process.wait(timeout=10)
            process.stdout.close()

    def test_comment_to_admitted_job_to_dashboard(self):
        self.copy_operator_files()
        state, grant_path, receipt_path = (self.directory / name for name in
                                           ("run.tracer.json", "grant.json", "gate-b.json"))
        self.serve_github(self.github())
        draft = self.draft(state)
        self.write_private(grant_path, draft)
        self.git_log.write_text("")

        nominated = self.nominate(grant_path)
        self.assertEqual(nominated.returncode, 0, nominated.stdout + nominated.stderr)
        grant = json.loads(grant_path.read_text())
        self.assertEqual(set(grant) - set(draft), {"nomination", "inputs", "provider", "issue_digest"})
        self.assertEqual({key: grant[key] for key in draft}, draft)
        self.assertEqual(grant["nomination"], {
            "repository_id": REPOSITORY_ID, "issue": ISSUE, "comment_id": COMMENT_ID, "author_id": AUTHOR_ID,
            "author_login": LOGIN, "created_at": CREATED_EPOCH,
            "allowlist": str(self.directory / "allowlist.json")})
        self.assertEqual(json.loads(nominated.stdout), {
            "nomination": grant["nomination"], "issue_digest": grant["issue_digest"],
            "grant_sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest()})

        self.write_receipt(receipt_path, grant_path, draft["run_id"])
        self.operator_command("init", "--mode", "ordinary", "--state", str(state), "--checkout", str(self.root),
                              "--repository", REPOSITORY, "--operator", "operator", "--issue", str(ISSUE),
                              "--grant", str(grant_path), "--gate-b", str(receipt_path))
        pending = self.operator_command("drive", "--state", str(state))["pending"]
        self.assertEqual(pending["operation"], "create")
        approval = self.directory / "approval.json"
        self.write_private(approval, {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                                      "decisions": {"create_job": "approve-create_job"}})
        self.operator_command("resume", "--state", str(state), "--approval", str(approval))
        paused = self.operator_command("drive", "--state", str(state))
        self.assertEqual((paused["status"], paused["pending"]["operation"]), ("PAUSED", "advance-spec"))

        job = json.loads((self.root / "factory" / "jobs" / JOB / "job.json").read_text())
        self.assertEqual(job["intake"]["provenance"], {
            "repository_id": REPOSITORY_ID, "issue": ISSUE, "comment_id": COMMENT_ID, "author_id": AUTHOR_ID,
            "author_login": LOGIN, "created_at": CREATED_EPOCH})
        self.assertIn("code", job["agents"]["reviewers"])
        self.assertNotIn("nomination", job)
        self.assertFalse((self.root / "factory" / ".local-state").exists())

        with self.view_command(state) as url:
            rendered = self.render_nominator(url, JOB)
        self.assertEqual(len(rendered), 1)
        text = rendered[0]["text"]
        for expected in (LOGIN, str(AUTHOR_ID), "job record matched the nomination recorded at admission",
                         "pause protection: unavailable"):
            self.assertIn(expected, text)
        self.assertNotIn("verified", text.lower())
        self.assertEqual(rendered[0]["hrefs"],
                         [f"https://github.com/{REPOSITORY}/issues/30#issuecomment-{COMMENT_ID}"])

        calls = self.gh_calls()
        self.assertTrue(calls)
        for argv in calls:
            self.assertTrue(
                argv == ["auth", "token", "--hostname", "github.com", "--no-refresh"]
                or argv == ["api", "--hostname", "github.com", "user", "--jq", ".login"]
                or argv[:5] == ["api", "--hostname", "github.com", "--method", "GET"], argv)
        self.assertEqual(self.log_lines(self.copilot_log), [])
        git = self.git_calls()
        self.assertTrue(git)
        for argv in git:
            self.assertFalse(GIT_NETWORK & set(argv), argv)
            self.assertIn(argv[0], GIT_READS, argv)
            if argv[0] == "remote":
                self.assertEqual(argv[1], "get-url", argv)
            if argv[0] == "config":
                self.assertIn("--get", argv)

    # The tests below use the legacy admission fixture, which patches factory code; see the module
    # docstring.

    def bind_fixture_grant(self, grant_path):
        """Let the real nominate command bind the fixture's grant, then restore its mock provider."""
        draft = json.loads(grant_path.read_text())
        for key in ("inputs", "provider", "issue_digest"):
            del draft[key]
        self.write_private(grant_path, draft)
        self.serve_github(self.github())
        result = self.nominate(grant_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        grant = json.loads(grant_path.read_text())
        grant["provider"] = {"name": "github-copilot", "hook_files": {}}
        return grant

    def admission(self, *, name, mutate=None, bind=True, **options):
        """configure_admission whose grant is bound (and optionally altered) before the real create."""
        real_create = base.create

        def create_nominated(state, checkout, *args, **kwargs):
            grant_path = kwargs["grant_path"]
            grant = self.bind_fixture_grant(grant_path) if bind else json.loads(grant_path.read_text())
            if mutate is not None:
                mutate(grant)
            self.write_private(grant_path, grant)
            self.write_receipt(kwargs["receipt_path"], grant_path, grant["run_id"])
            return real_create(state, checkout, *args, **kwargs)

        acceptance = {"decision": "ACCEPT", "reference": REFERENCE, "risk": "low", "surfaces": []}
        with patch.object(base, "create", create_nominated):
            # The class's function, not self.configure_admission: nominated_fixture replaces the latter.
            return base.NominatedIntegrationTests.configure_admission(
                self, name=name, acceptance=acceptance, **options)

    # The helpers below drive ordinary_fixture. That fixture SUBSTITUTES the real role launches,
    # publish and merge (and patches the preflight reads, the provider and the bound environment), so
    # the tests that use it prove the runner's ordering and refusals, not those commands on a
    # nomination run.

    def nominated_fixture(self):
        """ordinary_fixture(admitted=True) on a grant bound by the real nominate command."""
        with patch.object(self, "configure_admission",
                          lambda **options: self.admission(name="admission", **options)):
            self.ordinary_fixture(admitted=True)

    @contextlib.contextmanager
    def recheck(self, before=lambda operation: None):
        """Pass through require_nomination: before(operation) may change the fabricated GitHub or
        the allowlist, then the real check runs. Yields the operations that were checked."""
        seen = []

        def passthrough(root, run, grant):
            seen.append(run["active"]["operation"])
            before(seen[-1])
            return require_nomination(root, run, grant)

        with patch("_nominated_runner.require_nomination", passthrough):
            yield seen

    @contextlib.contextmanager
    def dispatches(self, after_sample=lambda result: None):
        """Record every operation the fixture's executor is given, and optionally observe each
        required-check sample."""
        calls = []
        real_drive, real_execute = base.drive, base.execute

        def recording(executor):
            def run_operation(root, record, operation, approval):
                calls.append(operation)
                return executor(root, record, operation, approval)
            return run_operation

        def drive_recorded(path, root, executor, *args, **kwargs):
            if "sample" in kwargs:
                sample = kwargs["sample"]

                def observed_sample(*sample_args):
                    result = sample(*sample_args)
                    after_sample(result)
                    return result

                kwargs["sample"] = observed_sample
            return real_drive(path, root, recording(executor), *args, **kwargs)

        def execute_recorded(path, root, approval, executor, *args, **kwargs):
            return real_execute(path, root, approval, recording(executor), *args, **kwargs)

        with patch.object(base, "drive", drive_recorded), patch.object(base, "execute", execute_recorded):
            yield calls

    @contextlib.contextmanager
    def after_confirmed_merge(self, act):
        """Run act() once, just after the run state holding a confirmed merge is saved."""
        done = []

        def save_then_act(path, run, **options):
            save_run(path, run, **options)
            last = (run.get("history") or [{}])[-1]
            if not done and (last.get("operation"), last.get("outcome")) == ("merge", "confirmed"):
                done.append(True)
                act()

        with patch("_nominated_runner.save_run", save_then_act):
            yield

    def comment_reads(self):
        return sum(COMMENT_ENDPOINT in argv for argv in self.gh_calls())

    def job_record(self):
        return json.loads((self.root / "factory" / "jobs" / JOB / "job.json").read_text())

    def last_step(self, run):
        return run["history"][-1]["operation"], run["history"][-1]["outcome"]

    def assert_verified_after(self, withdraw):
        """withdraw() takes effect right after the merge is confirmed; verification still completes."""
        point = {}

        def act():
            withdraw()
            point.update(gh=len(self.gh_calls()), checked=len(checked), dispatched=len(dispatched))

        with self.dispatches() as dispatched, self.recheck() as checked, self.after_confirmed_merge(act):
            self.nominated_fixture()
        self.assertTrue(point, "no confirmed merge was saved")
        state = self.directory / "admission.json"
        run = read_run(state)
        self.assertEqual((run["status"], self.last_step(run)), ("COMPLETE", ("verify-ordinary", "confirmed")))
        self.assertEqual(run["scenarios"][ORDINARY]["result"], "PASS")
        self.assertEqual(dispatched[point["dispatched"]:], ["verify-ordinary"])
        self.assertEqual(checked[point["checked"]:], [])
        self.assertEqual(self.gh_calls()[point["gh"]:], [])
        # Control: the same state does refuse a checked action.
        with self.assertRaises(PreDispatchRefused):
            require_nomination(self.root, run, read_scope(state, run))

    def test_only_effectful_actions_are_rechecked(self):
        read_only = {"preflight", "advance-gate", "remote-check", "advance-approve", "verify-ordinary"}
        effectful = {"create", "route", "advance-spec", "spec-writer", "advance-build", "builder",
                     "runner-before", "candidate", "committed-gate", "publish", "reviewer-code", "approver",
                     "merge"}
        # A step added to the run belongs to neither literal set and fails here.
        self.assertEqual(read_only | effectful, set(ACCEPTED_STEPS))
        self.assertEqual(read_only & effectful, set())
        self.assertEqual(NOMINATION_READ_ONLY, read_only)
        for operation in sorted(effectful | {"skip-runner-check", "an-unlisted-operation"}):
            with self.subTest(operation):
                self.assertTrue(needs_nomination_check(operation))
        for operation in sorted(read_only):
            with self.subTest(operation):
                self.assertFalse(needs_nomination_check(operation))

        checked, reads = [], []

        def counted(root, run, grant):
            before = self.comment_reads()
            checked.append(run["active"]["operation"])
            require_nomination(root, run, grant)
            reads.append(self.comment_reads() - before)

        with patch("_nominated_runner.require_nomination", counted):
            self.nominated_fixture()
        # runner-before is skipped for a READY builder report, so it is never dispatched here.
        self.assertEqual(checked, ["create", "route", "advance-spec", "spec-writer", "advance-build",
                                   "builder", "candidate", "committed-gate", "publish", "reviewer-code",
                                   "approver", "merge"])
        self.assertEqual(reads, [1] * 12)
        # nominate reads the comment twice (for its author, then to validate it).
        self.assertEqual(self.comment_reads(), 2 + 12)

    def test_refusal_blocks_without_dispatch_or_replay(self):
        allowlist = self.directory / "allowlist.json"

        def role(name):
            return lambda value: value["responses"][PERMISSION_ENDPOINT].update(role_name=name)

        cases = (
            ("edited", "edited or edit marker not equal to creation time",
             lambda value: value["responses"][COMMENT_ENDPOINT].update(updated_at="2026-12-29T08:00:01Z")),
            ("deleted", "re-fetch unavailable", lambda value: value["responses"].pop(COMMENT_ENDPOINT)),
            ("gh unavailable", "re-fetch unavailable",
             lambda value: value["failures"].update(dict.fromkeys(NOMINATION_ENDPOINTS, 503))),
            ("permission lowered", "ineligible", role("read")),
            ("permission read failure", "permission uncertain",
             lambda value: value["failures"].update({PERMISSION_ENDPOINT: 403})),
            ("custom role", "permission uncertain", role("release-manager")),
            ("removed from allowlist", "ineligible",
             lambda value: self.write_allowlist(allowlist, users=())),
            ("allowlist mode widened", "ineligible", lambda value: allowlist.chmod(0o644)),
        )
        for index, (label, category, change) in enumerate(cases):
            with self.subTest(label):
                self.serve_github(self.github())
                self.write_allowlist(allowlist)
                state, target, provider, _ = self.admission(name=f"refusal-{index}")
                drive(state, self.root, perform, read_provider=provider)
                approval = self.approved(state, "create")
                self.assertEqual(self.last_step(read_run(state)), ("preflight", "confirmed"))

                def alter(operation, change=change):
                    value = self.github()
                    change(value)
                    self.serve_github(value)

                executor = Mock(wraps=perform)
                message = f"nomination check refused: {category}; transition not dispatched"
                with self.recheck(alter) as checked:
                    with self.assertRaisesRegex(ValidationError, re.escape(message)):
                        execute(state, self.root, approval, executor, read_provider=provider)
                    run = read_run(state)
                    self.assertEqual((run["status"], self.last_step(run)), ("BLOCKED", ("create", "refused")))
                    self.assertIn(message, run["blocker"])
                    calls = self.gh_calls()
                    self.assertEqual(drive(state, self.root, executor, read_provider=provider)["status"],
                                     "BLOCKED")
                    with self.assertRaises(ValidationError):
                        execute(state, self.root, approval, executor, read_provider=provider)
                executor.assert_not_called()
                self.assertEqual(checked, ["create"])
                self.assertEqual(self.gh_calls(), calls)
                self.assertEqual(read_run(state)["history"], run["history"])
                self.assertFalse((self.root / "factory" / "jobs" / target).exists())
                self.assertEqual(list((self.root / "factory").rglob(".intake-intent-*")), [])

    def test_change_during_required_check_wait_stops_the_next_effect(self):
        def edit_after_pending(result):
            if result == "PENDING":
                value = self.github()
                value["responses"][COMMENT_ENDPOINT].update(updated_at="2026-12-29T08:00:01Z")
                self.serve_github(value)

        with self.dispatches(after_sample=edit_after_pending) as dispatched:
            with self.assertRaisesRegex(ValidationError, "nomination check refused: edited or edit marker not "
                                                         "equal to creation time; transition not dispatched"):
                self.nominated_fixture()
        run = read_run(self.directory / "admission.json")
        self.assertEqual([(step["operation"], step["outcome"]) for step in run["history"][-2:]],
                         [("remote-check", "confirmed"), ("reviewer-code", "refused")])
        self.assertEqual(run["status"], "BLOCKED")
        self.assertEqual(dispatched[-1], "remote-check")
        self.assertNotIn("reviewer-code", dispatched)
        poll = run["polling"][ORDINARY]
        self.assertEqual((poll["reads"], poll["state"]), (2, "PASS"))

    def test_refusal_at_merge_does_not_dispatch(self):
        before = {}

        def leave_allowlist(operation):
            if operation == "merge":
                before["main"] = self.git("rev-parse", "refs/remotes/origin/main")
                self.write_allowlist(self.directory / "allowlist.json", users=())

        with self.dispatches() as dispatched, self.recheck(leave_allowlist) as checked:
            with self.assertRaisesRegex(ValidationError,
                                        "nomination check refused: ineligible; transition not dispatched"):
                self.nominated_fixture()
        run = read_run(self.directory / "admission.json")
        self.assertEqual((run["status"], self.last_step(run)), ("BLOCKED", ("merge", "refused")))
        self.assertEqual(checked[-1], "merge")
        self.assertEqual(dispatched[-1], "approver")
        self.assertNotIn("merge", dispatched)
        job = self.job_record()
        self.assertEqual(job["stage"], "approve")
        self.assertNotIn("merge", job["candidate"])
        self.assertNotIn("merge_acknowledgement", job["candidate"])
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main"), before["main"])
        self.assertNotEqual(before["main"], job["candidate"]["head"])

    def test_revocation_after_confirmed_merge_still_verifies(self):
        def revoke():
            self.write_allowlist(self.directory / "allowlist.json", users=())
            value = self.github()
            value["responses"][PERMISSION_ENDPOINT].update(permission="read", role_name="read")
            del value["responses"][COMMENT_ENDPOINT]
            self.serve_github(value)

        self.assert_verified_after(revoke)

    def test_nomination_outage_after_confirmed_merge_still_verifies(self):
        def outage():
            value = self.github()
            value["failures"].update(dict.fromkeys(NOMINATION_ENDPOINTS, 503))
            self.serve_github(value)

        self.assert_verified_after(outage)

    def test_total_outage_after_confirmed_merge_keeps_the_record(self):
        # Existing behaviour, recorded: not a feature. The account binding stays the fixture's mock,
        # so only the verification's own GitHub read fails here.
        class StopFixture(Exception):
            pass

        def stop():
            raise StopFixture

        with self.after_confirmed_merge(stop):
            with self.assertRaises(StopFixture):
                self.nominated_fixture()
        state = self.directory / "admission.json"
        job_file = self.root / "factory" / "jobs" / JOB / "job.json"
        merged = job_file.read_bytes()
        self.assertEqual(self.last_step(read_run(state)), ("merge", "confirmed"))
        value = self.github()
        value["failures"]["*"] = 503
        self.serve_github(value)
        self.gh_log.write_text("")
        executor = Mock(wraps=perform)
        options = {"read_provider": lambda *_: {"name": "github-copilot", "hook_files": {}}}
        with self.assertRaisesRegex(ValidationError, "verify-ordinary was not confirmed"):
            drive(state, self.root, executor, **options)
        run = read_run(state)
        self.assertEqual((run["status"], self.last_step(run)), ("BLOCKED", ("verify-ordinary", "uncertain")))
        self.assertEqual([step["outcome"] for step in run["history"] if step["operation"] == "merge"],
                         ["confirmed"])
        self.assertEqual(job_file.read_bytes(), merged)
        self.assertEqual(self.job_record()["candidate"]["merge"], "confirmed")
        calls = self.gh_calls()
        self.assertEqual([argv[:2] for argv in calls], [["pr", "view"]])  # one read, no write
        self.assertEqual(drive(state, self.root, executor, **options)["status"], "BLOCKED")
        self.assertEqual(executor.call_count, 1)
        self.assertEqual(self.gh_calls(), calls)

    def admitted(self):
        """admission, then the real create: the next action, route, is effectful and automatic."""
        state, _, provider, _ = self.admission(name="admitted")
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        return state, provider

    def edit_json(self, path, change):
        value = json.loads(path.read_text())
        change(value)
        path.write_text(json.dumps(value))

    def alter_grant(self, state, change, *, rewrite_receipt=True):
        grant_path = state.with_suffix(".grant.json")
        self.edit_json(grant_path, change)
        if rewrite_receipt:
            self.write_receipt(state.with_suffix(".gate-b.json"), grant_path,
                               json.loads(grant_path.read_text())["run_id"])

    def alter_provenance(self, job_file):
        self.edit_json(job_file, lambda job: job["intake"]["provenance"].update(author_login="someone-else"))

    def fetch(self, port, path):
        """One GET with the path sent exactly as given: http.client does not normalize it."""
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def tree(self):
        """Every path under the test directory (checkout and state): size, mtime and SHA-256."""
        found = {}
        for path in sorted(self.directory.rglob("*")):
            info = path.lstat()
            digest = hashlib.sha256(path.read_bytes()).hexdigest() if stat.S_ISREG(info.st_mode) else None
            found[str(path.relative_to(self.directory))] = (info.st_size, info.st_mtime_ns, digest)
        return found

    def test_removed_or_altered_binding_refuses(self):
        state, provider = self.admitted()
        job_file = self.root / "factory" / "jobs" / JOB / "job.json"
        [intent] = (self.root / "factory" / "jobs").glob(".intake-intent-*.json")
        files = (state.with_suffix(".grant.json"), state.with_suffix(".gate-b.json"), state, job_file, intent)
        original = {path: path.read_bytes() for path in files}

        def drop_block(grant):
            del grant["nomination"]

        def drop_block_and_reference(grant):
            del grant["nomination"]
            grant["intake_acceptance"]["reference"] = "maintainer-nomination"

        def other_comment(grant):
            grant["nomination"]["comment_id"] = COMMENT_ID + 1
            grant["intake_acceptance"]["reference"] = f"nomination-comment-{COMMENT_ID + 1}"

        def drop_job_provenance():
            self.edit_json(job_file, lambda job: job["intake"].pop("provenance"))

        def drop_job_and_intent_provenance():
            drop_job_provenance()
            self.edit_json(intent, lambda record: record["initial"]["intake"].pop("provenance"))

        changed = "run grant or Gate B receipt changed"
        cases = (
            ("block deleted from the grant", "Gate B does not authorize this exact run grant",
             lambda: self.alter_grant(state, drop_block, rewrite_receipt=False), []),
            ("block deleted, receipt rewritten", "nomination binding is missing or altered",
             lambda: self.alter_grant(state, drop_block), []),
            ("block deleted, plain reference, receipt rewritten", changed,
             lambda: self.alter_grant(state, drop_block_and_reference), []),
            ("comment and reference altered, receipt rewritten", changed,
             lambda: self.alter_grant(state, other_comment), []),
            ("block stripped from the run state", changed,
             lambda: self.edit_json(state, lambda run: run["grant"].pop("nomination")), []),
            ("provenance removed from the job record", "intake publication binding changed",
             drop_job_provenance, []),
            # The publication check now agrees with the job record; only the re-check can refuse.
            ("provenance removed from the job record and the intent",
             "route did not start: nomination check refused: provenance unestablished; "
             "transition not dispatched", drop_job_and_intent_provenance, ["route"]),
        )
        for label, message, tamper, expected_checks in cases:
            with self.subTest(label):
                executor = Mock(wraps=perform)
                tamper()
                try:
                    with self.recheck() as checked:
                        with self.assertRaisesRegex(ValidationError, re.escape(message)):
                            drive(state, self.root, executor, read_provider=provider)
                    executor.assert_not_called()
                    self.assertEqual(checked, expected_checks)
                    self.assertNotIn(("route", "confirmed"), [(step["operation"], step["outcome"])
                                                              for step in read_run(state)["history"]])
                finally:
                    for path, content in original.items():
                        path.write_bytes(content)
        with self.subTest("control: the restored run dispatches route"):
            executor = Mock(wraps=perform)
            run = drive(state, self.root, executor, read_provider=provider)
            self.assertEqual([call.args[2] for call in executor.call_args_list], ["route"])
            self.assertEqual(run["pending"]["operation"], "advance-spec")

    def test_changed_trusted_module_refuses(self):
        state, provider = self.admitted()
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "advance-spec")
        history = read_run(state)["history"]
        executor = Mock()
        for name in ("_nomination_provenance.py", "_nominated_comment.py"):
            with self.subTest(name):
                path = self.root / "factory" / "bin" / name
                content = path.read_bytes()
                path.write_bytes(content + b"\n")
                try:
                    with self.assertRaisesRegex(ValidationError,
                                                "trusted factory, profile or provider inputs differ"):
                        execute(state, self.root, approval, executor, read_provider=provider)
                finally:
                    path.write_bytes(content)
                executor.assert_not_called()
                self.assertEqual(read_run(state)["history"], history)
        with self.subTest("control: the unaltered modules dispatch"):
            execute(state, self.root, approval, executor, read_provider=provider)
            executor.assert_called_once()

    def test_dashboard_reads_without_writing(self):
        state, _ = self.admitted()
        run = read_run(state)
        job_file = self.root / "factory" / "jobs" / JOB / "job.json"
        fixed = {"dashboard.html", "validation.json", "report.md"}

        def serve_and_view(expected):
            with serve_snapshot(run, None) as (url, allowed):
                prefix = url.rsplit("/", 1)[0] + "/"
                self.assertEqual({address.removeprefix(prefix) for address in allowed}, expected)
                for address in sorted(allowed):
                    status, _ = self.fetch(urlsplit(address).port, urlsplit(address).path)
                    self.assertEqual(status, 200, address)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                view(run, seconds=0)
            self.assertIn("dashboard_url", output.getvalue())

        before = self.tree()
        self.assertIn(f"checkout/factory/jobs/{JOB}/job.json", before)
        self.assertIn(state.name, before)
        serve_and_view(fixed | {f"jobs/{JOB}/job.json"})
        self.assertEqual(self.tree(), before)

        job_file.rename(self.tools / "job.json")
        before = self.tree()
        serve_and_view(fixed)
        self.assertEqual(self.tree(), before)
        self.assertFalse(job_file.exists())

    def test_dashboard_serves_only_validated_data(self):
        state, _ = self.admitted()
        run = read_run(state)
        job_file = self.root / "factory" / "jobs" / JOB / "job.json"
        [intent] = (self.root / "factory" / "jobs").glob(".intake-intent-*.json")

        def fabricate(job):
            job["operator_note"] = "fabricated-extra-job-field"
            job["intake"]["note"] = "fabricated-extra-intake-field"
            job["nominator"] = {"admission_record": "verified", "actor_login": "verified-planted"}

        self.edit_json(job_file, fabricate)
        listeners = []

        class Recorded(ThreadingHTTPServer):
            def server_bind(self):
                super().server_bind()
                listeners.append(self.socket.getsockname()[0])

        with patch("_dashboard_proof.ThreadingHTTPServer", Recorded), \
                serve_snapshot(run, None) as (url, allowed):
            self.assertEqual(listeners, ["127.0.0.1"])
            port = urlsplit(url).port
            prefix = urlsplit(url).path.rsplit("/", 1)[0] + "/"
            bodies = {}
            for address in sorted(allowed):
                status, bodies[urlsplit(address).path.removeprefix(prefix)] = self.fetch(
                    port, urlsplit(address).path)
                self.assertEqual(status, 200, address)
            served = b"".join(bodies.values()).decode()
            for absent in ("fabricated-extra", "verified-planted", str(self.directory),
                           str(self.directory / "allowlist.json"), str(state.with_suffix(".grant.json"))):
                self.assertNotIn(absent, served)
            nominator = json.loads(bodies[f"jobs/{JOB}/job.json"])["nominator"]
            self.assertEqual(nominator["admission_record"], "matched")
            self.assertNotIn("verified", json.dumps(nominator).lower())
            [card] = self.render_nominator(url, JOB)
            self.assertIn(MATCHED_LABEL, card["text"])
            self.assertNotIn("verified", card["text"].lower())
            for path in (
                    prefix + "..", prefix + "../dashboard.html",
                    prefix + f"jobs/{JOB}/../../../factory/config.json",
                    prefix + "%2e%2e/%2e%2e/factory/config.json", prefix + f"..%2f..%2f{state.name}",
                    prefix + f"jobs/{JOB}/./job.json", prefix + f"jobs/{JOB}/../{intent.name}",
                    prefix + f"jobs/{intent.name}", prefix + "factory/config.json", prefix + "config.json",
                    "/factory/config.json", prefix + state.name, str(state), prefix + str(state).lstrip("/")):
                with self.subTest(path=path):
                    self.assertEqual(self.fetch(port, path), (404, b""))

        def refused():
            with self.assertRaises(OSError):
                with serve_snapshot(run, None):
                    pass

        with self.subTest("symlinked job record"):
            moved = self.tools / "job.json"
            job_file.rename(moved)
            job_file.symlink_to(moved)
            refused()
            job_file.unlink()
            moved.rename(job_file)
        with self.subTest("symlinked job directory"):
            folder, moved = job_file.parent, self.tools / "job-folder"
            folder.rename(moved)
            folder.symlink_to(moved)
            refused()
            folder.unlink()
            moved.rename(folder)
        with self.subTest("control: the restored job is served"):
            with serve_snapshot(run, None) as (url, allowed):
                self.assertIn(url.replace("dashboard.html", f"jobs/{JOB}/job.json"), allowed)

    def test_dashboard_keeps_publication_and_merge_progress(self):
        state, _ = self.admitted()
        run = read_run(state)
        job_file = self.root / "factory" / "jobs" / JOB / "job.json"
        head = "a" * 40
        for progress in ({"publication": "not-started"}, {"publication": "push-started"},
                         {"publication": "pr-started"},
                         {"publication": "confirmed", "merge": "ready-started"},
                         {"publication": "confirmed", "merge": "started"}):
            with self.subTest(**progress):
                self.edit_json(job_file, lambda job: job.update(candidate={"head": head, **progress}))
                routes, _ = _route_bytes(run, None)
                served = json.loads(routes[f"jobs/{JOB}/job.json"][1])
                self.assertEqual(served["candidate"], {"head": head, **progress})

    def test_a_used_comment_cannot_create_a_second_job(self):
        jobs = self.root / "factory" / "jobs"
        ledger = Path.home() / ".factory-nomination-ledger"
        self.assertTrue(ledger.is_relative_to(self.tools))  # the fixture's HOME, never the operator's
        self.admitted()
        [entry] = ledger.glob("c-*.json")
        self.assertEqual(entry.name, f"c-{REPOSITORY_ID}-{COMMENT_ID}.json")
        self.assertEqual((stat.S_IMODE(ledger.stat().st_mode), stat.S_IMODE(entry.stat().st_mode)),
                         (0o700, 0o600))
        recorded = entry.read_bytes()

        def refused(name, message):
            shutil.rmtree(jobs)  # stands for another, fresh checkout
            state, _, provider, _ = self.admission(name=name)
            drive(state, self.root, perform, read_provider=provider)
            with self.assertRaisesRegex(ValidationError, message):
                execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
            self.assertEqual(self.last_step(read_run(state)), ("create", "refused"))
            self.assertEqual(list(jobs.glob("[0-9]*")), [])

        refused("second", "nomination comment was already used")
        self.assertEqual(entry.read_bytes(), recorded)

        ledger.chmod(0o750)
        entry.unlink()
        refused("shared", "nomination ledger is unavailable")
        self.assertEqual(list(ledger.glob("c-*.json")), [])
        ledger.chmod(0o700)

        real_fsync = os.fsync

        def fail_on_parent(fd):
            if os.path.samestat(os.fstat(fd), os.stat(ledger.parent)):
                raise OSError("simulated sync failure")
            real_fsync(fd)

        with patch("os.fsync", fail_on_parent):
            refused("unsynced", "nomination ledger is unavailable")
        self.assertEqual(list(ledger.glob("c-*.json")), [])

        def fail_on_ledger(fd):
            if os.path.samestat(os.fstat(fd), os.stat(ledger)):
                raise OSError("simulated sync failure after the entry")
            real_fsync(fd)

        with patch("os.fsync", fail_on_ledger):
            refused("linked", "this comment may now be used up")
        refused("after", "nomination comment was already used")

    def test_a_comment_claimed_before_an_interrupted_publication_stays_used(self):
        jobs = self.root / "factory" / "jobs"

        def create(name, message, patcher):
            state, _, provider, _ = self.admission(name=name)
            drive(state, self.root, perform, read_provider=provider)
            with patcher, self.assertRaisesRegex(ValidationError, message):
                execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
            self.assertEqual(list(jobs.glob("[0-9]*")), [])

        create("interrupted", "create was not confirmed",
               patch("_intake_admission.publish", side_effect=OSError("simulated")))
        create("again", "nomination comment was already used", contextlib.nullcontext())

    def test_changed_ledger_module_refuses(self):
        state, provider = self.admitted()
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "advance-spec")
        path = self.root / "factory" / "bin" / "_nominated_ledger.py"
        path.write_bytes(path.read_bytes() + b"\n")
        executor = Mock()
        with self.assertRaisesRegex(ValidationError, "trusted factory, profile or provider inputs differ"):
            execute(state, self.root, approval, executor, read_provider=provider)
        executor.assert_not_called()

    def rendered_card(self, state):
        with self.view_command(state) as url:
            [card] = self.render_nominator(url, JOB)
        return card

    def test_dashboard_label_before_final_checkpoint(self):
        state, provider = self.admitted()
        job_file = self.root / "factory" / "jobs" / JOB / "job.json"
        first = self.rendered_card(state)
        self.assertIn(MATCHED_LABEL, first["text"])
        self.assertIn(f"{LOGIN} (id {AUTHOR_ID})", first["text"])
        self.assertEqual(first["hrefs"], [COMMENT_URL])

        content = job_file.read_bytes()
        self.alter_provenance(job_file)
        altered = self.rendered_card(state)
        self.assertIn("job record does not match the nomination recorded at admission", altered["text"])
        for absent in (LOGIN, "someone-else", str(AUTHOR_ID), str(COMMENT_ID)):
            self.assertNotIn(absent, altered["text"])
        self.assertEqual(altered["hrefs"], [])
        job_file.write_bytes(content)

        self.alter_grant(state, lambda grant: grant["nomination"].update(author_login="someone-else"))
        self.assertEqual(self.rendered_card(state), first)
        executor = Mock(wraps=perform)
        with self.assertRaisesRegex(ValidationError, "run grant or Gate B receipt changed"):
            drive(state, self.root, executor, read_provider=provider)
        executor.assert_not_called()

    def test_dashboard_label_after_final_checkpoint(self):
        self.nominated_fixture()
        state = self.directory / "admission.json"
        run = read_run(state)
        self.assertTrue(run["presentation"]["checkpoints"]["final"].get("ui_snapshot"))
        stored = state.read_bytes()
        self.alter_provenance(self.root / "factory" / "jobs" / JOB / "job.json")
        self.alter_grant(state, lambda grant: grant["nomination"].update(author_login="someone-else"))

        card = self.rendered_card(state)
        self.assertIn(MATCHED_LABEL, card["text"])
        self.assertIn(f"{LOGIN} (id {AUTHOR_ID})", card["text"])
        self.assertEqual(card["hrefs"], [COMMENT_URL])
        self.assertEqual(state.read_bytes(), stored)
        # Control: a capture made now would differ, so the view served the stored one.
        current = capture_ui_snapshot(self.root, run, "final")["jobs"][JOB]["job"]["nominator"]
        self.assertEqual(current["admission_record"], "differs")
        with self.assertRaisesRegex(ValidationError, "run grant or Gate B receipt changed"):
            read_scope(state, run)

    def assert_bind_refused(self, grant_path, state, category, **options):
        """nominate exits 1 with the fixed category, leaves the draft as it was and creates nothing."""
        before = grant_path.read_bytes()
        files = sorted(path.name for path in self.directory.iterdir())
        result = self.nominate(grant_path, **options)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, "", f"nomination refused: {category}\n"))
        self.assertEqual(grant_path.read_bytes(), before)
        self.assertEqual(sorted(path.name for path in self.directory.iterdir()), files)
        self.assertFalse(state.exists())

    def new_draft(self):
        self.copy_operator_files()
        state, grant_path = self.directory / "refused.json", self.directory / "refused.grant.json"
        self.write_private(grant_path, self.draft(state))
        return state, grant_path

    def test_bind_refuses_invalid_nomination(self):
        state, grant_path = self.new_draft()

        def responses(value):
            return value["responses"]

        def comment(value):
            return responses(value)[COMMENT_ENDPOINT]

        def role(name):
            return lambda value: responses(value)[PERMISSION_ENDPOINT].update(role_name=name)

        def other_issue(value):
            comment(value)["issue_url"] = f"https://api.github.com/repos/{REPOSITORY}/issues/31"
            responses(value)[f"{REPO_ENDPOINT}/issues/31"] = {"number": 31, "title": TITLE, "body": BODY}

        cases = (
            ("other body", "body not the exact command",
             lambda value: comment(value).update(body="/factory run now")),
            ("edited", "edited or edit marker not equal to creation time",
             lambda value: comment(value).update(updated_at="2026-12-29T08:00:01Z")),
            ("pull request", "not an issue",
             lambda value: responses(value)[ISSUE_ENDPOINT].update(pull_request={})),
            ("comment on another issue", "comment mismatch", other_issue),
            ("deleted comment", "re-fetch unavailable", lambda value: responses(value).pop(COMMENT_ENDPOINT)),
            ("unreadable comment", "re-fetch unavailable",
             lambda value: value["failures"].update({COMMENT_ENDPOINT: 403})),
            ("role read", "ineligible", role("read")),
            ("role triage", "ineligible", role("triage")),
            ("role none", "ineligible", role("none")),
            ("custom role", "permission uncertain", role("release-manager")),
            ("permission request failure", "permission uncertain",
             lambda value: value["failures"].update({PERMISSION_ENDPOINT: 403})),
        )
        for label, category, change in cases:
            with self.subTest(label):
                value = self.github()
                change(value)
                self.serve_github(value)
                self.assert_bind_refused(grant_path, state, category)
        with self.subTest("unlisted author"):
            self.serve_github(self.github())
            other = self.directory / "other-allowlist.json"
            self.write_allowlist(other, users=(AUTHOR_ID + 1,))
            self.assert_bind_refused(grant_path, state, "ineligible", allowlist=other)
        with self.subTest("control: the unaltered answers bind"):
            self.serve_github(self.github())
            result = self.nominate(grant_path)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_bind_refuses_unsafe_allowlist_or_draft(self):
        state, grant_path = self.new_draft()
        self.serve_github(self.github())
        good = self.directory / "allowlist.json"
        wide = self.directory / "wide.json"
        self.write_allowlist(wide)
        wide.chmod(0o644)
        linked = self.directory / "linked.json"
        linked.symlink_to(good)
        parent = self.directory / "linked-parent"
        real = self.directory / "real-parent"
        real.mkdir()
        self.write_allowlist(real / "allowlist.json")
        parent.symlink_to(real)
        inside = self.root / "allowlist.json"
        self.write_allowlist(inside)
        cases = [("mode 0644", wide), ("symlinked file", linked), ("symlinked parent", parent / "allowlist.json"),
                 ("inside the checkout", inside), ("relative path", "allowlist.json"), ("missing", "/nonexistent")]
        for index, (label, content) in enumerate((
                ("not JSON", "{"), ("extra key", {"version": 1, "users": [AUTHOR_ID], "note": "x"}),
                ("boolean user", {"version": 1, "users": [True, AUTHOR_ID]}),
                ("string user", {"version": 1, "users": [str(AUTHOR_ID), AUTHOR_ID]}),
                ("other version", {"version": 2, "users": [AUTHOR_ID]}),
                ("duplicate key", f'{{"version": 1, "users": [], "users": [{AUTHOR_ID}]}}'))):
            path = self.directory / f"malformed-{index}.json"
            self.write_private(path, content)
            cases.append((f"malformed: {label}", path))
        for label, allowlist in cases:
            with self.subTest(label):
                self.assert_bind_refused(grant_path, state, "ineligible", allowlist=allowlist)

        original = json.loads(grant_path.read_text())
        acceptance = original["intake_acceptance"]
        drafts = (
            ("existing block", {"nomination": {}}),
            ("existing pins", {"inputs": {}}),
            ("existing provider", {"provider": {}}),
            ("existing issue digest", {"issue_digest": "a" * 64}),
            ("hook mode", {"hook_mode": "local-risk"}),
            ("plain reference", {"intake_acceptance": {**acceptance, "reference": "maintainer-nomination"}}),
            ("another comment's reference",
             {"intake_acceptance": {**acceptance, "reference": "nomination-comment-1"}}),
            ("non-admission version", {"version": 2}),
            ("another checkout", {"checkout": str(self.directory)}),
        )
        self.gh_log.write_text("")
        for label, change in drafts:
            with self.subTest(label):
                self.write_private(grant_path, {**original, **change})
                self.assert_bind_refused(grant_path, state, "provenance unestablished")
        with self.subTest("group-readable"):
            self.write_private(grant_path, original)
            grant_path.chmod(0o640)
            self.assert_bind_refused(grant_path, state, "provenance unestablished")
        with self.subTest("an unsafe draft is refused before GitHub is read"):
            self.assertEqual(self.gh_calls(), [])
        with self.subTest("control: the safe draft and allowlist bind"):
            grant_path.chmod(0o600)
            result = self.nominate(grant_path)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_grant_binding_is_strict(self):
        refused = "nomination binding is missing or altered"
        state, _, _, _ = self.admission(name="control")
        self.assertEqual(read_run(state)["grant"]["nomination"]["comment_id"], COMMENT_ID)

        def block(**changes):
            return lambda grant: grant["nomination"].update(changes)

        def reference(value):
            return lambda grant: grant["intake_acceptance"].update(reference=value)

        cases = [
            ("reference prefix without block", lambda grant: grant.pop("nomination")),
            ("plain reference with block", reference("maintainer-nomination")),
            ("another comment's reference", reference("nomination-comment-1")),
            ("extra key", block(note="x")),
            ("block is not an object", lambda grant: grant.update(nomination=[])),
            ("boolean repository id", block(repository_id=True)),
            ("boolean author id", block(author_id=True)),
            ("zero creation time", block(created_at=0)),
            ("text repository id", block(repository_id=str(REPOSITORY_ID))),
            ("fractional comment id", block(comment_id=float(COMMENT_ID))),
            ("issue mismatch", block(issue=31)),
            ("relative allowlist path", block(allowlist="allowlist.json")),
            ("invalid login", block(author_login="../escape")),
        ]
        cases += [(f"missing {key}", lambda grant, key=key: grant["nomination"].pop(key))
                  for key in ("repository_id", "issue", "comment_id", "author_id", "author_login",
                              "created_at", "allowlist")]
        for index, (label, mutate) in enumerate(cases):
            with self.subTest(label):
                with self.assertRaisesRegex(ValidationError, refused):
                    self.admission(name=f"strict-{index}", mutate=mutate)
                self.assertFalse((self.directory / f"strict-{index}.json").exists())

        with self.subTest("block on a non-admission grant"):
            added = copy.deepcopy(read_run(state)["grant"]["nomination"])
            with self.assertRaisesRegex(ValidationError, refused):
                self.admission(name="legacy", revision=2, bind=False,
                               mutate=lambda grant: grant.update(nomination=added))
            self.assertFalse((self.directory / "legacy.json").exists())

    def test_gh_reads_fail_closed(self):
        state, _, _, _ = self.admission(name="bound")
        run = read_run(state)
        grant = read_scope(state, run)
        good = self.github()
        self.gh_log.write_text("")
        require_nomination(self.root, run, grant)
        self.assertEqual({argv[5] for argv in self.gh_calls()},
                         {REPO_ENDPOINT, COMMENT_ENDPOINT, ISSUE_ENDPOINT, PERMISSION_ENDPOINT})
        draft_state, draft_path = self.new_draft()

        def refused(category, value):
            self.serve_github(value)
            with self.assertRaises(PreDispatchRefused) as caught:
                require_nomination(self.root, run, grant)
            self.assertEqual(str(caught.exception),
                             f"nomination check refused: {category}; transition not dispatched")

        def changed(endpoint, **changes):
            value = copy.deepcopy(good)
            value["responses"][endpoint].update(changes)
            return value

        def issue_url(address):
            return changed(COMMENT_ENDPOINT, issue_url=address)

        api = "https://api.github.com/repos"
        with self.subTest("wrong repository id"):
            refused("comment mismatch", changed(REPO_ENDPOINT, id=REPOSITORY_ID + 1))
        with self.subTest("another creation time than the bound one"):
            later = "2026-12-29T09:00:00Z"
            refused("comment mismatch", changed(COMMENT_ENDPOINT, created_at=later, updated_at=later))
        with self.subTest("another author than the bound one"):
            refused("actor mismatch",
                    changed(COMMENT_ENDPOINT, user={"login": LOGIN, "id": AUTHOR_ID + 1}))
        with self.subTest("comment response with another id"):
            refused("re-fetch unavailable", changed(COMMENT_ENDPOINT, id=COMMENT_ID + 1))
        with self.subTest("issue_url naming another issue"):
            value = issue_url(f"{api}/{REPOSITORY}/issues/31")
            value["responses"][f"{REPO_ENDPOINT}/issues/31"] = {"number": 31, "title": TITLE, "body": BODY}
            refused("comment mismatch", value)
        for address in (f"{api}/someone/software-factory-v2-sandbox/issues/30",
                        f"{api}/jasonpanggit/other/issues/30", f"{api}/{REPOSITORY}-x/issues/30",
                        f"{api}/jasonpanggit/software-factory-v2/issues/30",
                        f"https://example.invalid/repos/{REPOSITORY}/issues/30",
                        f"{api}/{REPOSITORY}/issues/30/", f"{api}/{REPOSITORY}/issues/030", None):
            with self.subTest("issue_url", address=address):
                refused("re-fetch unavailable", issue_url(address))
        with self.subTest("issue response number differing"):
            refused("re-fetch unavailable", changed(ISSUE_ENDPOINT, number=31))
        for label, user in (("another user.id", {"id": AUTHOR_ID + 1}), ("missing user.id", {}),
                            ("missing user", None)):
            with self.subTest("permission answer", case=label):
                refused("permission uncertain", changed(PERMISSION_ENDPOINT, user=user))
        with self.subTest("oversized response"):
            refused("re-fetch unavailable", changed(COMMENT_ENDPOINT, padding="x" * (1024 * 1024)))
        with self.subTest("response that is not an object"):
            value = copy.deepcopy(good)
            value["responses"][COMMENT_ENDPOINT] = [value["responses"][COMMENT_ENDPOINT]]
            refused("re-fetch unavailable", value)
        with self.subTest("a login that is not a login never enters a request path"):
            self.gh_log.write_text("")
            refused("permission uncertain",
                    changed(COMMENT_ENDPOINT, user={"login": "../../other", "id": AUTHOR_ID}))
            self.assertEqual([argv[5] for argv in self.gh_calls() if "collaborators" in argv[5]], [])
        for field in ("created_at", "updated_at"):
            for stamp in (None, CREATED_EPOCH, "2026-12-29T08:00:00.000Z", "2026-12-29T08:00:00+00:00",
                          "2026-02-30T08:00:00Z"):
                with self.subTest("timestamp", field=field, stamp=stamp):
                    refused("provenance unestablished", changed(COMMENT_ENDPOINT, **{field: stamp}))
        for endpoint, category in ((REPO_ENDPOINT, "re-fetch unavailable"),
                                   (COMMENT_ENDPOINT, "re-fetch unavailable"),
                                   (ISSUE_ENDPOINT, "re-fetch unavailable"),
                                   (PERMISSION_ENDPOINT, "permission uncertain")):
            for status in (403, 404, 429):
                value = copy.deepcopy(good)
                value["failures"][endpoint] = status
                with self.subTest("re-check", endpoint=endpoint, status=status):
                    refused(category, value)
                with self.subTest("bind", endpoint=endpoint, status=status):
                    self.serve_github(value)
                    self.assert_bind_refused(draft_path, draft_state, category)
            with self.subTest("timeout", endpoint=endpoint), patch("_nominated_comment.TIMEOUT", 2):
                value = copy.deepcopy(good)
                value["failures"][endpoint] = "sleep"
                started = time.monotonic()
                refused(category, value)
                self.assertLess(time.monotonic() - started, 8)

        canonical = "JasonPangGit/Software-Factory-V2-Sandbox"
        value = changed(REPO_ENDPOINT, full_name=canonical)
        value["responses"][COMMENT_ENDPOINT]["issue_url"] = f"{api}/{canonical}/issues/30"
        with self.subTest("canonical casing is accepted"):
            self.serve_github(value)
            require_nomination(self.root, run, grant)
            result = self.nominate(draft_path)
            self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("someone/software-factory-v2-sandbox", "jasonpanggit/other", f"{REPOSITORY}-x",
                     "jasonpanggit/software-factory-v2", None):
            with self.subTest("full_name", name=name):
                refused("re-fetch unavailable", changed(REPO_ENDPOINT, full_name=name))

    def test_runs_without_nomination_read_no_comment(self):
        state, target, provider, _ = self.configure_admission()
        self.gh_log.write_text("")
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        paused = drive(state, self.root, perform, read_provider=provider)
        self.assertEqual(paused["pending"]["operation"], "advance-spec")
        self.assertEqual(self.gh_calls(), [])

        run = read_run(state)
        self.assertNotIn("nomination", run["grant"])
        # The pins of a run without a nomination, written out as they were before this change.
        self.assertEqual(controller_names(run), [
            "_nominated_validation.py", "_nominated_runner.py", "_nominated_evidence.py",
            "_nominated_remote.py", "_nominated_auth.py", "_nominated_preflight.py",
            "_nominated_executor.py", "_nominated_usage.py", "_validation_state.py", "_proof.py",
            "_proof_cli.py", "_worktree.py", "_config.py", "_dashboard_proof.py", "_validation_report.py",
            "_nominated_grant.py", "_nominated_git_guard.py", "_intake_admission.py"])
        self.assertEqual(set(run["pending"]["context"]["factory_files"]), {
            "factory/config.json", "factory/checks.sh",
            *(f"factory/bin/{name}" for name in (
                "job", "dispatch", "route", "gate", "_worktree.py", "_config.py", "_proof.py", "_proof_cli.py",
                "_nominated_evidence.py", "_validation_state.py", "_intake_admission.py",
                "_nominated_git_guard.py")),
            *(f".github/agents/factory-nominated-{role}.agent.md"
              for role in ("approver", "builder", "reviewer-code", "spec-writer"))})

        job = json.loads((self.root / "factory" / "jobs" / target / "job.json").read_text())
        self.assertEqual(set(job["intake"]), {"decision", "risk", "surfaces", "source", "reference"})
        served = capture_ui_snapshot(self.root, run, "none")["jobs"][target]["job"]
        self.assertEqual(served["intake"], {"source": "maintainer"})
        self.assertNotIn("nominator", served)
        routes, _ = _route_bytes(run, None)
        self.assertEqual(set(routes), {"dashboard.html", "validation.json", "report.md"})


if __name__ == "__main__":
    unittest.main()
