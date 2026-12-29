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
import hashlib
import json
import os
import select
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import test_nominated_integration as base  # a module import: discovery must not run its TestCase twice
from _dashboard_proof import _chromium, _DevTools, _observe, find_browser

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
TITLE, BODY = "Add a number", "An offline fixture."
REPO_ENDPOINT = f"repos/{REPOSITORY}"
COMMENT_ENDPOINT = f"{REPO_ENDPOINT}/issues/comments/{COMMENT_ID}"
ISSUE_ENDPOINT = f"{REPO_ENDPOINT}/issues/{ISSUE}"
PERMISSION_ENDPOINT = f"{REPO_ENDPOINT}/collaborators/{LOGIN}/permission"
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
                            ("dashboard.html", "validation.json", "report.md", f"jobs/{job}/job.json"))
        deadline = time.monotonic() + 30
        with _chromium(browser, "/".join(url.split("/")[:3])) as (out, stream):
            cdp = _DevTools(out, stream, allowed)
            session, _ = _observe(cdp, url, deadline)
            answer = cdp.call("Runtime.evaluate", {
                "expression": "[...document.querySelectorAll('article.card .nominator')].map(node => "
                              "({text: node.innerText, hrefs: [...node.querySelectorAll('a')].map(a => a.href)}))",
                "returnByValue": True}, deadline, session)
        return answer["result"]["value"]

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

        view = subprocess.Popen([sys.executable, "-B", "tests/nominated_validation.py", "view", "--state", str(state)],
                                cwd=self.root, env=self.tool_env, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
        try:
            self.assertTrue(select.select([view.stdout], [], [], 60)[0], "the view printed no URL")
            url = json.loads(view.stdout.readline())["dashboard_url"]
            rendered = self.render_nominator(url, JOB)
        finally:
            view.terminate()
            view.wait(timeout=10)
            view.stdout.close()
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


if __name__ == "__main__":
    unittest.main()
