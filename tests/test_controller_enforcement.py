"""Controller enforcement on the live boundaries (HOST-03 to HOST-05, D-01, D-05 to D-09; plans 11-06 and 11-08).

Offline. The command cases run the real `job`, `gate`, `dispatch` and `route` of a temporary checkout as
subprocesses, with real safety state in a temporary HOME, a local bare origin behind a GitHub-style URL and fake
`gh` and `copilot`. A `git` wrapper records any git call that was given the session. No check is patched.
The creation case borrows the fabricated GitHub admission fixture of test_nomination_run.
"""

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "factory" / "bin"
sys.path.insert(0, str(BIN))
sys.path.insert(0, str(ROOT / "tests"))
import _controller_claim
import _safety_state
import controller_fixtures
import test_controller_session as session  # a module import: its TestCases must not be collected here
import test_nomination_run as nomination_run  # a module import: its TestCase must not be collected here
from _nominated_executor import perform
from _nominated_grant import STEPS
from _nominated_runner import cancel_admission, controller_command, controller_run_lease, drive, execute, recover_admission
from _validation_state import ORDINARY, ValidationError, locked_run, new_run, propose, read_run, save_run
from nomination_fixtures import tree_digest

REPOSITORY_ID = 990001
REPOSITORY = "example/project"
SESSION = ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND")
OTHER_TOKEN = "b" * 64
REFUSED = "controller check refused: "
TOKEN_LINE = re.compile(r"FACTORY_CONTROLLER=([0-9a-f]{64})")
BRANCH_HEAD = "%(refname) %(objectname)"
WRITES = frozenset({"comment", "edit", "close", "ready", "merge", "create"})

# A stateful GitHub: one JSON file of issues and at most one pull request, a log of every call with the GH_REPO it
# was given and which session variables it got, and one fault for the next matching call.
FAKE_GH = """#!{python}
import json, os, signal, subprocess, sys, time
from pathlib import Path
HERE, BARE = Path({tools!r}), {bare!r}
args = sys.argv[1:]
had = [n for n in ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND") if n in os.environ]
with open(HERE / "gh.log", "a") as log:
    log.write(json.dumps({{"args": args, "repo": os.environ.get("GH_REPO"), "had": had}}) + "\\n")
if (HERE / "block-gh").exists():
    (HERE / "gh-running").touch()
    end = time.monotonic() + 60
    while (HERE / "block-gh").exists() and time.monotonic() < end:
        time.sleep(0.01)
path = HERE / "gh.json"
state = json.loads(path.read_text())
fault = state.get("fault") or {{}}
matched = fault.get("on") == args[:2]
if matched:
    state.pop("fault")
    if fault["how"] == "refuse":
        path.write_text(json.dumps(state))
        sys.exit("injected failure")


def git(*arguments):
    return subprocess.run(["git", "--git-dir", BARE, *arguments], capture_output=True, text=True).stdout.strip()


def option(name):
    return args[args.index(name) + 1]


def show(record):
    print(json.dumps({{name: record[name] for name in option("--json").split(",")}}))


pr = state.get("pr")
if pr:
    pr["headRefOid"] = git("rev-parse", "--verify", "-q", "refs/heads/" + pr["head"]) or pr["headRefOid"]
kind, verb = args[0], args[1]
if kind == "api":
    print("operator")
elif (kind, verb) == ("issue", "view"):
    show(state["issues"][args[2]])
elif (kind, verb) == ("issue", "list"):
    print(json.dumps([{{"number": i["number"], "title": i["title"]}} for i in state["issues"].values()]))
elif (kind, verb) == ("issue", "edit"):
    names = {{label["name"] for label in state["issues"][args[2]]["labels"]}}
    wanted = set(args[4].split(","))
    names = names | wanted if args[3] == "--add-label" else names - wanted
    state["issues"][args[2]]["labels"] = [{{"name": name}} for name in sorted(names)]
elif verb == "comment":
    target = state["issues"][args[2]] if kind == "issue" else pr
    target["comments"].append({{"body": option("--body"), "author": {{"login": "operator"}},
                               "createdAt": "2026-01-01T00:00:00Z"}})
elif (kind, verb) == ("pr", "list"):
    found = [pr] if pr and pr["head"] == option("--head") and pr["state"] == "OPEN" else []
    print(json.dumps([{{name: item[name] for name in option("--json").split(",")}} for item in found]))
elif (kind, verb) == ("pr", "view"):
    show(pr)
elif (kind, verb) == ("pr", "ready"):
    pr["isDraft"] = False
elif (kind, verb) == ("pr", "close"):
    pr["state"] = "CLOSED"
elif (kind, verb) == ("pr", "merge") and state.get("queue"):
    pass  # a merge queue takes the pull request: exit 0 and it stays open
elif (kind, verb) == ("pr", "merge"):
    head = option("--match-head-commit")
    git("update-ref", "refs/heads/main", head)
    pr["state"] = "MERGED"
    if state.get("auto_delete"):
        git("update-ref", "-d", "refs/heads/" + pr["head"])
else:
    sys.exit("unexpected gh call")
path.write_text(json.dumps(state))
if matched and fault["how"] == "kill":  # the effect happened; the command that asked for it dies
    os.kill(os.getppid(), signal.SIGKILL)
"""

FAKE_COPILOT = """#!{python}
import json, os, sys, time
from pathlib import Path
HERE = Path({tools!r})
args = sys.argv[1:]
had = [n for n in ("FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND") if n in os.environ]
with open(HERE / "copilot.log", "a") as log:
    log.write(json.dumps({{"args": args[:2], "had": had, "repo": os.environ.get("GH_REPO")}}) + "\\n")
if (HERE / "block-copilot").exists():
    (HERE / "copilot-running").touch()
    end = time.monotonic() + 60
    while (HERE / "block-copilot").exists() and time.monotonic() < end:
        time.sleep(0.01)
events = Path(os.environ["COPILOT_HOME"]) / "session-state" / args[args.index("--session-id") + 1]
events.mkdir(parents=True)
message = {{"type": "assistant.message", "data": {{"model": args[args.index("--model") + 1]}}}}
(events / "events.jsonl").write_text(json.dumps(message) + "\\n")
"""

# Runs a checkout's real `job` with one function replaced: it waits for a file, or fails.
PATCHED = r"""
import importlib, os, runpy, sys, time
from pathlib import Path
code, module_name, function, ready, go, *argv = sys.argv[1:]
sys.path.insert(0, code)
module = importlib.import_module(module_name)
real = getattr(module, function)


def patched(*args, **kwargs):
    if go == "fail":
        from _safety_state import StateError
        raise StateError("unreadable")
    Path(ready).touch()
    end = time.monotonic() + 60
    while not os.path.exists(go):
        if time.monotonic() > end:
            sys.exit("timed out")
        time.sleep(0.01)
    return real(*args, **kwargs)


setattr(module, function, patched)
sys.argv = [code + "/job", *argv]
runpy.run_path(code + "/job", run_name="__main__")
"""

# Runs a checkout's real `gate` or `dispatch`; the job is abandoned just before the tool takes the controller lock.
RACED = r"""
import json, runpy, sys
from pathlib import Path
code, record, tool, *argv = sys.argv[1:]
sys.path.insert(0, code)
import _nominated_runner
real = _nominated_runner.controller_command


def raced(*args, **kwargs):
    path = Path(record)
    path.write_text(json.dumps({**json.loads(path.read_text()), "stage": "abandoned"}))
    return real(*args, **kwargs)


_nominated_runner.controller_command = raced
sys.argv = [code + "/" + tool, *argv]
runpy.run_path(code + "/" + tool, run_name="__main__")
"""


def issue(number):
    return {"number": number, "title": f"Add thing {number}", "body": "Build it.", "author": {"login": "author"},
            "labels": [{"name": "factory"}], "state": "OPEN", "comments": [],
            "url": f"https://github.com/{REPOSITORY}/issues/{number}"}


class FactoryTestCase(unittest.TestCase):
    """A temporary checkout whose session A holds the target."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="factory-enforcement-")
        self.addCleanup(temp.cleanup)
        self.tools = Path(temp.name).resolve()
        self.home, self.root, self.bare = self.tools / "home", self.tools / "checkout", self.tools / "origin.git"
        self.home.mkdir()
        fakes = self.tools / "fakes"
        fakes.mkdir()
        real_git = shutil.which("git")
        scripts = {
            "gh": FAKE_GH.format(python=sys.executable, tools=str(self.tools), bare=str(self.bare)),
            "copilot": FAKE_COPILOT.format(python=sys.executable, tools=str(self.tools)),
            "git": ('#!/bin/sh\n[ -z "${FACTORY_CONTROLLER+x}${FACTORY_CONTROLLER_COMMAND+x}" ] || '
                    f'echo "$*" >> "{self.tools}/git-with-session.log"\nexec "{real_git}" "$@"\n'),
        }
        for name, text in scripts.items():
            (fakes / name).write_text(text)
            (fakes / name).chmod(0o700)
        environment = patch.dict(os.environ, {
            "HOME": str(self.home), "PATH": f"{fakes}{os.pathsep}{os.environ['PATH']}",
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
            "COPILOT_HOME": str(self.tools / "copilot-home"), "TMPDIR": tempfile.gettempdir()}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.put_gh(issues={"7": issue(7), "8": issue(8)})
        self.make_checkout()
        self.jobs = self.root / "factory" / "jobs"
        self.state = self.home / ".factory-safety-state"
        self.claim_directory = self.state / "controller"
        self.processes = []
        self.addCleanup(self.reap)
        self.count = 0
        self.ok("state-setup", REPOSITORY_ID, REPOSITORY, token=None)
        self.ok("controller-init", token=None)
        [self.token] = TOKEN_LINE.findall(self.ok("controller-claim", token=None))

    def make_checkout(self):
        shutil.copytree(BIN, self.root / "factory" / "bin", ignore=shutil.ignore_patterns("__pycache__"))
        config = json.loads((ROOT / "factory" / "config.json").read_text())
        config["auto_merge"] = True
        (self.root / "factory" / "config.json").write_text(json.dumps(config))
        (self.root / "factory" / "checks.sh").write_text(
            "#!/usr/bin/env bash\nset -euo pipefail\n"
            f'if [ -e "{self.tools}/block-checks" ]; then\n  touch "{self.tools}/checks-running"\n'
            f'  for _ in $(seq 6000); do [ -e "{self.tools}/block-checks" ] || break; sleep 0.01; done\nfi\n')
        (self.root / ".gitignore").write_text("/factory/jobs/\n/.worktrees/\n__pycache__/\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Factory Test")
        self.git("config", "user.email", "factory-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("add", ".")
        self.git("commit", "-qm", "Baseline")
        self.git("init", "-q", "--bare", "-b", "main", str(self.bare))
        controller_fixtures.github_origin(self.root, REPOSITORY, push_url=self.bare)
        self.git("push", "-qu", "origin", "main")

    def reap(self):
        for name in ("block-gh", "block-checks", "block-copilot"):
            (self.tools / name).unlink(missing_ok=True)
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=60)

    # ---- running -------------------------------------------------------------

    def git(self, *args, cwd=None):
        result = subprocess.run(["git", *args], cwd=cwd or self.root, capture_output=True, text=True, check=False)
        if result.returncode:
            raise AssertionError(result.stderr or result.stdout)
        return result.stdout.strip()

    def environment(self, token=None, **more):
        return {**os.environ, **({} if token is None else {"FACTORY_CONTROLLER": token}), **more}

    def run_tool(self, tool, *args, token="", stdin="", **more):
        """The checkout's real command; `token` "" is session A's, None is none."""
        return subprocess.run([sys.executable, "-B", str(self.root / "factory" / "bin" / tool), *map(str, args)],
                              cwd=self.root, env=self.environment(self.token if token == "" else token, **more),
                              input=stdin, capture_output=True, text=True, check=False, timeout=120)

    def job(self, *args, **kwargs):
        return self.run_tool("job", *args, **kwargs)

    def ok(self, *args, tool="job", **kwargs):
        result = self.run_tool(tool, *args, **kwargs)
        self.assertEqual(result.returncode, 0, f"{args}: {result.stdout}{result.stderr}")
        return result.stdout

    def refused(self, text, *args, tool="job", **kwargs):
        result = self.run_tool(tool, *args, **kwargs)
        self.assertNotEqual(result.returncode, 0, f"{args}: {result.stdout}")
        self.assertIn(text, result.stderr, args)
        return result.stderr

    def start(self, argv, token="", **more):
        process = subprocess.Popen(argv, cwd=self.root,
                                   env=self.environment(self.token if token == "" else token, **more),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                   text=True)
        self.processes.append(process)
        return process

    def command_line(self, tool, *args):
        return [sys.executable, "-B", str(self.root / "factory" / "bin" / tool), *map(str, args)]

    def patched(self, module, function, ready, go, *argv):
        return [sys.executable, "-B", "-c", PATCHED, str(self.root / "factory" / "bin"), module, function,
                str(ready), str(go), *map(str, argv)]

    def wait_for(self, path, process=None):
        end = time.monotonic() + 60
        while not Path(path).exists():
            if process is not None and process.poll() is not None:
                self.fail(f"the holder ended early: {process.communicate()}")
            self.assertLess(time.monotonic(), end, f"{path} never appeared")
            time.sleep(0.01)

    # ---- what GitHub and the machine show ------------------------------------

    def put_gh(self, **changes):
        path = self.tools / "gh.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        path.write_text(json.dumps({**state, **changes}))

    def gh_state(self):
        return json.loads((self.tools / "gh.json").read_text())

    def log(self, name):
        path = self.tools / name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def gh_writes(self):
        return [call["args"] for call in self.log("gh.log") if call["args"][1] in WRITES]

    def refs(self):
        return self.git("--git-dir", str(self.bare), "for-each-ref", f"--format={BRANCH_HEAD}")

    def snapshot(self):
        return (tree_digest(self.jobs) if self.jobs.exists() else None, self.gh_writes(), self.refs(),
                self.log("copilot.log"))

    # ---- jobs and state ------------------------------------------------------

    def create(self, number=7):
        return self.ok("create", number).strip()

    def stored(self, job_id):
        return json.loads((self.jobs / job_id / "job.json").read_text())

    def edit_job(self, job_id, **changes):
        (self.jobs / job_id / "job.json").write_text(json.dumps({**self.stored(job_id), **changes}))

    def accept(self, job_id):
        """An intake the fake role accepted, routed and waiting for `advance spec`."""
        (self.jobs / job_id / "intake.md").write_text(
            "DECISION: ACCEPT\nRISK: low\nSURFACES: none\nRESCOPED: no\n\n## Scope\nThe thing.\n")
        self.ok(job_id, tool="route")

    def build(self, job_id):
        """From `spec` to a pushed READY build with one open pull request, in `build`."""
        (self.jobs / job_id / "spec.md").write_text("# Thing\n")
        self.ok("advance", job_id, "build")
        worktree = self.root / ".worktrees" / job_id
        (worktree / "thing.txt").write_text(f"{job_id}\n")
        self.git("add", "thing.txt", cwd=worktree)
        self.git("commit", "-qm", "Add the thing", cwd=worktree)
        self.git("push", "-q", "origin", f"factory/{job_id}", cwd=worktree)
        (self.jobs / job_id / "build.md").write_text("STATUS: READY\n\n## Log\n### Round 1\nBuilt.\n")
        self.put_gh(pr={"number": 9, "url": f"https://github.com/{REPOSITORY}/pull/9", "state": "OPEN",
                        "isDraft": True, "headRefOid": self.git("rev-parse", "HEAD", cwd=worktree),
                        "baseRefName": "main", "isCrossRepository": False, "head": f"factory/{job_id}",
                        "comments": []})
        return worktree

    def approve(self, job_id):
        """From `build` through the gate and the review to an approved `approve`; returns the head."""
        self.ok("advance", job_id, "gate")
        self.ok(job_id, tool="gate")
        self.ok("advance", job_id, "review")
        head = self.git("rev-parse", "HEAD", cwd=self.root / ".worktrees" / job_id)
        (self.jobs / job_id / "round-1" / "review-code.md").write_text(f"VERDICT: PASS\nCOMMIT: {head}\n")
        self.ok("advance", job_id, "approve")
        (self.jobs / job_id / "decision.md").write_text(f"APPROVE\nCOMMIT: {head}\n\n## Why\nFine.\n")
        return head

    def to_approve(self, number=7):
        job_id = self.create(number)
        self.accept(job_id)
        self.ok("advance", job_id, "spec")
        self.build(job_id)
        return job_id, self.approve(job_id)

    def pause(self, *jobs):
        path = self.claim_directory / "shared-pause.json"
        path.write_text(json.dumps({"version": 1, "kinds": ["claim lost"], "at": 1, "jobs": sorted(jobs),
                                    "generation": "0" * 32}))
        path.chmod(0o600)

    def approval(self, action, **changes):
        self.count += 1
        path = self.tools / f"approval-{self.count}.json"
        path.write_text(json.dumps({"approved": True, "action": action, "repository_id": REPOSITORY_ID,
                                    "repository": REPOSITORY, "reason": "the maintainer said so", **changes}))
        path.chmod(0o600)
        return path

    def reset_approval(self):
        try:
            replaces = json.loads((self.home / ".software-factory-record.json").read_text())["genesis_id"]
        except OSError:
            replaces = None
        return self.approval("state-reset", replaces=replaces, no_factory_process_running=True)

    def reset(self, approval=None):
        return self.job("state-setup", REPOSITORY_ID, REPOSITORY, "--reset", approval or self.reset_approval(),
                        token=None)

    def assertReset(self, category=None, approval=None):
        approval = approval or self.reset_approval()
        result = self.reset(approval)
        if category is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(f"safety state refused: {category}", result.stderr)
        return result

    def lose_ledger(self):
        (self.home / ".factory-nomination-ledger" / "state.json").unlink()

    def events(self, directory=None):
        return [json.loads(path.read_text()) for path in ((directory or self.state) / "events").iterdir()]


# Every command that acts on the target, as (tool, arguments). J is a job id, F an approval or receipt file.
ACTING = (("job", "queue"), ("job", "create", "8"), ("job", "advance", "J", "spec"), ("job", "merge", "J"),
          ("job", "candidate", "J"), ("job", "runner-check", "J", "F"),
          ("job", "inject-sandbox-failure", "J", "F"), ("job", "publish", "J", "F"),
          ("job", "merge-nominated", "J", "F"), ("job", "record-verified-merge", "J", "F"),
          ("job", "park-check", "J"), ("job", "retry", "J"), ("job", "feedback", "J"), ("job", "reject", "J"),
          ("job", "agents", "J", "{}"), ("job", "sync", "J"), ("job", "reconcile", "J"),
          ("job", "abandon", "J", "F"), ("job", "allow-new", "J", "F"), ("job", "clear-pause", "F"),
          ("job", "controller-release"), ("gate", "J"), ("gate", "J", "--merge"), ("dispatch", "J", "intake"),
          ("route", "J"))
# The ways out of a shared pause (D-07), by their job command name.
PAUSE_EXEMPT = frozenset({"reconcile", "clear-pause", "abandon", "controller-release", "record-verified-merge"})


class BoundaryTests(FactoryTestCase):
    def acting(self, job_id):
        missing = str(self.tools / "no-such-file.json")
        return [(tool, [job_id if item == "J" else missing if item == "F" else item for item in args])
                for tool, *args in ACTING]

    def assertAllRefused(self, job_id, text, *, token=""):
        before = self.snapshot()
        for tool, args in self.acting(job_id):
            with self.subTest(tool=tool, command=args[0]):
                error = self.refused(text, *args, tool=tool, token=token, stdin="feedback\n")
                self.assertIn("controller check refused", error)
                self.assertEqual(self.snapshot(), before)

    def test_a_job_changed_before_the_lock_is_neither_launched_nor_gated(self):
        for number, tool, args in ((7, "dispatch", ("intake",)), (8, "gate", ())):
            with self.subTest(tool):
                job_id = self.create(number)
                argv = [sys.executable, "-B", "-c", RACED, str(self.root / "factory" / "bin"),
                        str(self.jobs / job_id / "job.json"), tool, job_id, *args]
                result = subprocess.run(argv, cwd=self.root, env=self.environment(self.token), capture_output=True,
                                        text=True, check=False, timeout=120)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"job changed while {tool} was starting", result.stderr)
        self.assertEqual(self.log("copilot.log"), [])

    def test_an_interrupted_abandon_leaves_only_abandon(self):
        job_id = self.create()
        # What an abandon interrupted before saving the job leaves behind.
        _controller_claim.record_retired(self.state, job_id, repository_id=REPOSITORY_ID, issue=7,
                                         branch=f"factory/{job_id}")
        self.assertEqual(self.stored(job_id)["stage"], "intake")
        refusal = "job is retired; run job abandon to finish it"
        before = self.snapshot()
        for tool, args in (("job", ("advance", job_id, "spec")), ("dispatch", (job_id, "intake")),
                           ("gate", (job_id,))):
            with self.subTest(tool):
                self.refused(refusal, *args, tool=tool)
        self.assertEqual(self.snapshot(), before)
        self.refused("is not finished; run job abandon first", "allow-new", job_id,
                     self.approval("allow-new", job=job_id, issue=7))
        self.ok("abandon", job_id, self.approval("abandon", job=job_id, issue=7, processes_stopped=True))
        self.assertEqual(self.stored(job_id)["stage"], "abandoned")
        self.ok("allow-new", job_id, self.approval("allow-new", job=job_id, issue=7))

    def test_queue_leaves_an_unfinished_retired_job_alone_after_an_approval(self):
        job_id = self.create()
        _controller_claim.record_retired(self.state, job_id, repository_id=REPOSITORY_ID, issue=7,
                                         branch=f"factory/{job_id}")
        _controller_claim.allow_retired(self.state, job_id)  # as approved where this job's folder is not
        self.edit_job(job_id, pr=9)
        self.put_gh(pr={"number": 9, "url": f"https://github.com/{REPOSITORY}/pull/9", "state": "MERGED",
                        "isDraft": False, "headRefOid": "a" * 40, "baseRefName": "main",
                        "isCrossRepository": False, "head": f"factory/{job_id}", "comments": []})
        self.assertIn("abandoned", self.ok("queue"))
        self.assertEqual(self.stored(job_id)["stage"], "intake")

    def test_a_second_session_and_no_session_are_refused_everywhere(self):
        job_id = self.create()
        claim = (self.claim_directory / "claim.json").read_bytes()
        self.assertAllRefused(job_id, REFUSED + "not the controller", token=OTHER_TOKEN)
        self.assertAllRefused(job_id, REFUSED + "no controller session", token=None)
        self.assertEqual((self.claim_directory / "claim.json").read_bytes(), claim)

    def test_the_holder_runs_the_ordinary_flow_bound_to_the_state_repository(self):
        os.environ["GH_REPO"] = "github.com/someone/else"  # restored by the patch.dict of setUp
        job_id = self.create()
        self.ok(job_id, "intake", tool="dispatch")
        self.accept(job_id)
        self.ok("advance", job_id, "spec")
        self.ok("sync", job_id)
        self.build(job_id)
        self.ok(job_id, "builder", tool="dispatch")
        self.approve(job_id)
        calls = self.log("gh.log")
        self.assertTrue(calls)
        self.assertEqual({call["repo"] for call in calls}, {f"github.com/{REPOSITORY}"})
        self.assertEqual([call for call in calls if call["had"]], [])
        roles = self.log("copilot.log")
        self.assertEqual(len(roles), 2)
        self.assertEqual([role["had"] for role in roles], [[], []])
        self.assertEqual({role["repo"] for role in roles}, {f"github.com/{REPOSITORY}"})
        self.assertFalse((self.tools / "git-with-session.log").exists())

    def test_read_only_commands_need_no_session_and_hand_none_on(self):
        job_id = self.create()
        self.ok("summary", token=None)
        self.assertIn("repository", self.ok("controller-status", token=None))
        self.assertIn("copilot", self.ok(job_id, "intake", "--print", tool="dispatch", token=None))
        self.edit_job(job_id, pipeline="nominated", stage="build", round=1, worktree=str(self.root))
        for token in (None, self.token):  # also a session that prefixes it hands nothing to git
            with self.subTest(given=token is not None):
                error = self.refused("runner check", "runner-inputs", job_id, token=token,
                                     FACTORY_CONTROLLER_COMMAND="e" * 32)
                self.assertNotIn("controller check refused", error)
                self.ok("summary", token=token)
        self.assertFalse((self.tools / "git-with-session.log").exists())

    def test_lost_state_stops_every_command(self):
        job_id = self.create()
        parts = {"record": self.home / ".software-factory-record.json",
                 "genesis": self.state / "genesis" / "genesis.json",
                 "ledger": self.home / ".factory-nomination-ledger" / "state.json"}
        for name, path in parts.items():
            with self.subTest(removed=name):
                kept = path.read_bytes()
                path.unlink()
                self.assertAllRefused(job_id, "safety state refused")
                path.write_bytes(kept)
                path.chmod(0o600)
        self.ok("sync", job_id)

    def test_a_shared_pause_refuses_everything_but_the_ways_out(self):
        job_id = self.create()
        self.pause(job_id)
        for tool, args in self.acting(job_id):
            with self.subTest(tool=tool, command=args[0]):
                if tool == "job" and args[0] in PAUSE_EXEMPT:
                    result = self.run_tool(tool, *args)
                    self.assertNotIn("shared pause", result.stderr)
                    self.assertNotIn("controller check refused", result.stderr)
                else:
                    self.refused(REFUSED, *args, tool=tool)
                    self.assertIn("shared pause", self.run_tool(tool, *args).stderr)
        shutil.rmtree(self.jobs)
        self.ok("controller-release")
        [token] = TOKEN_LINE.findall(self.ok("controller-claim", token=None))
        takeover = self.approval("controller-takeover", old_session_stopped=True,
                                 replaces=json.loads((self.claim_directory / "claim.json").read_text())
                                 ["controller_id"], checkout=str(self.root))
        [self.token] = TOKEN_LINE.findall(self.ok("controller-takeover", takeover, token=None))
        self.assertNotEqual(self.token, token)

    def test_a_job_waiting_on_a_person_does_not_stop_another(self):
        first = self.create()
        self.edit_job(first, stage="needs-human")
        second = self.create(8)
        self.ok("sync", second)
        self.ok(second, "intake", tool="dispatch")

    def test_dispatch_refuses_a_builder_while_the_resume_check_is_open(self):
        job_id = self.create()
        self.accept(job_id)
        self.ok("advance", job_id, "spec")
        self.build(job_id)
        self.edit_job(job_id, resume_check={"at": "2026-01-01T00:00:00Z", "round": 1, "passed": False})
        self.refused(REFUSED + "builder is refused", job_id, "builder", tool="dispatch")
        self.assertEqual(self.log("copilot.log"), [])
        self.refused(REFUSED + "builder is refused", "controller-check", job_id, "builder")


class ResetTests(FactoryTestCase):
    def test_lost_or_damaged_session_state_counts_as_unhealthy(self):
        self.assertReset("healthy")  # a healthy claim
        record, pause = self.claim_directory / "claim.json", self.claim_directory / "shared-pause.json"

        def bad_pause():
            pause.write_text("{}")
            pause.chmod(0o600)

        for name, damage in (("lost claim record", record.unlink),
                             ("corrupt claim record", lambda: record.write_text("{")),
                             ("invalid pause record", bad_pause)):
            with self.subTest(name):
                damage()
                self.assertReset()
                self.assertReset("healthy")  # the new state has no claim yet, which is healthy
                self.ok("controller-init", token=None)
                self.ok("controller-claim", token=None)

    def test_a_lost_or_damaged_lock_file_can_be_reset_when_nothing_runs(self):
        for name, damage in (("claim.lock removed", lambda path: path.unlink()),
                             ("claim.lock opened up", lambda path: path.chmod(0o644)),
                             ("children.lock removed", lambda path: path.unlink()),
                             ("children.lock opened up", lambda path: path.chmod(0o644))):
            with self.subTest(name):
                damage(self.claim_directory / name.split()[0])
                self.assertReset()
                self.ok("controller-init", token=None)
                self.ok("controller-claim", token=None)

    def test_an_abandoned_issue_stays_held_across_a_reset(self):
        job_id = self.create()
        self.ok("abandon", job_id, self.approval("abandon", job=job_id, issue=7, processes_stopped=True))
        shutil.rmtree(self.jobs)
        self.lose_ledger()
        self.assertReset()
        self.ok("controller-init", token=None)
        [self.token] = TOKEN_LINE.findall(self.ok("controller-claim", token=None))
        rows = [line.split("\t") for line in self.ok("queue").splitlines()]
        self.assertEqual([row[:3] for row in rows if row[1] == "7"], [["skip", "7", job_id]])
        self.refused("allow-new", "create", 7)
        self.ok("allow-new", job_id, self.approval("allow-new", job=job_id, issue=7))
        self.assertTrue(self.create().startswith("002-"))

    def holders(self):
        """(label, start, release): every kind of checked call that keeps a reset out."""
        ready = self.tools / "ready"

        def blocked(name, running, argv):
            def start():
                (self.tools / name).touch()
                process = self.start(argv)
                self.wait_for(self.tools / running, process)
                return process

            def release():
                (self.tools / name).unlink()
                (self.tools / running).unlink()
            return start, release

        def waiting(module, function, *argv):
            def start():
                process = self.start(self.patched(module, function, ready, self.tools / "go", *argv))
                self.wait_for(ready, process)
                return process

            def release():
                (self.tools / "go").touch()

                def clean():
                    ready.unlink()
                    (self.tools / "go").unlink()
                return clean
            return start, release

        job_id = self.create()
        yield ("a job command", *blocked("block-gh", "gh-running", self.command_line("job", "queue")))

        def orphan():
            go = self.tools / "child-go"
            parent = self.start([sys.executable, "-B", "-c", session.CHILD, str(self.root / "factory" / "bin"),
                                 str(self.root), "parent", str(ready), str(go)])
            self.wait_for(ready, parent)
            os.kill(parent.pid, signal.SIGKILL)
            parent.wait(timeout=30)
            return None

        def end_orphan():
            child = json.loads(ready.read_text())["pid"]
            (self.tools / "child-go").touch()
            end = time.monotonic() + 30
            while time.monotonic() < end:
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.01)
            ready.unlink()
            (self.tools / "child-go").unlink()

        yield "a factory child that outlived its parent", orphan, end_orphan
        yield ("a claim", *waiting("_controller_claim", "start_session", "controller-claim"))
        takeover = self.approval("controller-takeover", old_session_stopped=True,
                                 replaces=json.loads((self.claim_directory / "claim.json").read_text())
                                 ["controller_id"], checkout=str(self.root))
        yield ("a takeover", *waiting("_controller_claim", "no_children", "controller-takeover", takeover))
        [self.token] = self.new_session()
        self.accept(job_id)
        self.ok("advance", job_id, "spec")
        self.build(job_id)
        self.ok("advance", job_id, "gate")
        yield ("a gate", *blocked("block-checks", "checks-running", self.command_line("gate", job_id)))
        self.edit_job(job_id, stage="intake")
        yield ("a dispatch", *blocked("block-copilot", "copilot-running",
                                      self.command_line("dispatch", job_id, "intake")))

    def new_session(self):
        takeover = self.approval("controller-takeover", old_session_stopped=True,
                                 replaces=json.loads((self.claim_directory / "claim.json").read_text())
                                 ["controller_id"], checkout=str(self.root))
        return TOKEN_LINE.findall(self.ok("controller-takeover", takeover, token=None))

    def test_reset_is_busy_while_any_checked_call_runs(self):
        lock = self.claim_directory / "claim.lock"
        for label, start, release in self.holders():
            with self.subTest(label):
                process = start()
                approval = self.reset_approval()
                self.assertReset("busy", approval)
                lock.chmod(0o644)
                self.assertReset("busy", approval)
                lock.unlink()
                self.assertReset("busy", approval)
                self.assertTrue(approval.exists())
                lock.touch(mode=0o600)
                clean = release()
                if process is not None:
                    process.communicate(timeout=60)
                if clean:
                    clean()

    def test_a_command_started_while_a_reset_runs_is_refused(self):
        job_id = self.create()
        self.lose_ledger()
        ready, go = self.tools / "ready", self.tools / "go"
        reset = self.start(self.patched("_safety_state", "retire", ready, go, "state-setup", REPOSITORY_ID,
                                        REPOSITORY, "--reset", self.reset_approval()), token=None)
        self.wait_for(ready, reset)
        self.refused(REFUSED + "safety state refused: busy", "sync", job_id)
        self.refused(REFUSED + "safety state refused: busy", job_id, tool="gate")
        go.touch()
        output, error = reset.communicate(timeout=60)
        self.assertEqual(reset.returncode, 0, error)

    def test_lost_state_refuses_claim_and_takeover(self):
        takeover = self.approval("controller-takeover", old_session_stopped=True, replaces=None, checkout=None)
        (self.home / ".software-factory-record.json").unlink()
        self.refused("safety state refused", "controller-claim", token=None)
        self.refused("safety state refused", "controller-takeover", takeover, token=None)
        shutil.rmtree(self.state)
        shutil.rmtree(self.home / ".factory-nomination-ledger")
        (self.home / ".software-factory-state.lock").unlink()
        self.refused("not set up", "controller-claim", token=None)
        self.refused("not set up", "controller-takeover", takeover, token=None)

    def test_an_interrupted_reset_keeps_its_reason_and_a_refused_one_logs_nothing(self):
        before = self.events()
        self.assertReset("healthy")
        self.assertEqual(self.events(), before)
        self.lose_ledger()
        approval = self.reset_approval()
        result = subprocess.run(self.patched("_safety_state", "retire", self.tools / "ready", "fail", "state-setup",
                                             REPOSITORY_ID, REPOSITORY, "--reset", approval),
                                cwd=self.root, env=self.environment(), capture_output=True, text=True,
                                check=False, timeout=60)
        self.assertEqual(result.returncode, 1, result.stdout)
        [started] = [event for event in self.events() if event.get("kind") == "reset-started"]
        self.assertEqual((started["reason"], started["replaces"] is not None), ("the maintainer said so", True))
        self.assertReset()  # the second attempt logs its own, and retires both
        [retired] = self.home.glob(".factory-safety-state.retired-*")
        self.assertEqual([event["kind"] for event in self.events(retired)].count("reset-started"), 2)
        self.assertNotIn("reset-started", [event["kind"] for event in self.events()])

    def test_damaged_state_without_a_writable_events_directory_can_still_be_reset(self):
        self.lose_ledger()
        events = self.state / "events"
        events.chmod(0o500)
        self.addCleanup(lambda: [path.chmod(0o700)
                                 for path in self.home.glob(".factory-safety-state*/events")])
        self.assertReset()
        [retired] = self.home.glob(".factory-safety-state.retired-*")
        self.assertNotIn("reset-started", [event["kind"] for event in self.events(retired)])


class OrdinaryWriteTests(FactoryTestCase):
    """D-08 on the live path: `advance` and `job merge` record each GitHub write before sending it."""

    def comments(self, number="7"):
        return [comment["body"] for comment in self.gh_state()["issues"][number]["comments"]]

    def labels(self, number="7"):
        return {label["name"] for label in self.gh_state()["issues"][number]["labels"]}

    def writes(self, job_id):
        return [(entry["kind"], entry["state"]) for entry in self.stored(job_id).get("writes", [])]

    def intake(self, job_id, decision):
        (self.jobs / job_id / "intake.md").write_text(
            f"DECISION: {decision}\nRISK: low\nSURFACES: none\nRESCOPED: no\n\n## Questions\nWhich?\n")

    def push_main(self):
        """Somebody else moves the base branch."""
        other = self.tools / "elsewhere"
        if not other.exists():
            self.git("clone", "-q", str(self.bare), str(other), cwd=self.tools)
            self.git("config", "user.name", "Elsewhere", cwd=other)
            self.git("config", "user.email", "elsewhere@example.invalid", cwd=other)
        self.git("pull", "-q", cwd=other)
        self.count += 1
        self.git("commit", "-q", "--allow-empty", "-m", f"base moved {self.count}", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)

    def test_successful_writes_are_sent_once_and_leave_nothing_behind(self):
        job_id = self.create()
        self.intake(job_id, "NEEDS-INFO")
        self.ok("advance", job_id, "needs-info")
        [comment] = self.comments()
        self.assertIn("<!-- factory-write: ", comment)
        self.assertIn("factory:needs-info", self.labels())
        self.assertEqual(self.writes(job_id), [])
        self.ok("advance", job_id, "intake")
        self.assertNotIn("factory:needs-info", self.labels())
        self.accept(job_id)
        self.ok("advance", job_id, "spec")
        self.build(job_id)
        self.approve(job_id)
        self.put_gh(auto_delete=True)  # GitHub deletes the branch itself, so the delete command then fails
        self.ok("merge", job_id)
        job = self.stored(job_id)
        self.assertEqual((job["stage"], job.get("writes", [])), ("merged", []))
        self.assertEqual([args[:2] for args in self.gh_writes()][-2:], [["pr", "ready"], ["pr", "merge"]])
        self.assertNotIn(f"factory/{job_id}", self.refs())

    def test_reject_records_its_writes(self):
        job_id = self.create()
        self.intake(job_id, "NEEDS-INFO")
        self.ok("advance", job_id, "needs-info")
        self.ok("reject", job_id, stdin="Not wanted.\n")
        self.assertEqual((self.stored(job_id)["stage"], self.writes(job_id)), ("rejected", []))
        self.assertEqual(len(self.comments()), 2)
        self.assertEqual(self.labels(), set())

    def test_an_interrupted_comment_is_read_back_and_never_sent_again(self):
        job_id = self.create()
        self.accept(job_id)
        self.put_gh(fault={"on": ["issue", "comment"], "how": "kill"})
        result = self.job("advance", job_id, "spec")
        self.assertEqual(result.returncode, -signal.SIGKILL)
        self.assertEqual((self.stored(job_id)["stage"], self.writes(job_id)),
                         ("intake", [("issue-comment", "intended")]))
        self.refused("outcome is unconfirmed", "advance", job_id, "spec")
        self.assertEqual(len(self.comments()), 1)
        self.ok("reconcile", job_id)
        self.ok("advance", job_id, "spec")
        self.assertEqual(len(self.comments()), 1)
        self.assertEqual((self.stored(job_id)["stage"], self.writes(job_id)), ("spec", []))

    def test_an_interrupted_label_removal_of_needs_info_can_be_run_again(self):
        job_id = self.create()
        self.intake(job_id, "NEEDS-INFO")
        self.ok("advance", job_id, "needs-info")
        self.put_gh(fault={"on": ["issue", "edit"], "how": "kill"})
        self.assertEqual(self.job("advance", job_id, "intake").returncode, -signal.SIGKILL)
        self.assertEqual(self.writes(job_id), [("label-remove", "intended")])
        self.ok("reconcile", job_id)
        self.ok("advance", job_id, "intake")
        self.assertEqual((self.stored(job_id)["stage"], self.writes(job_id)), ("intake", []))
        self.assertTrue((self.jobs / job_id / "intake-1.md").exists())
        self.assertEqual(len([args for args in self.gh_writes() if "--remove-label" in args]), 1)

    def test_an_unknown_merge_holds_the_job_whatever_the_base_does(self):
        job_id, head = self.to_approve()
        self.put_gh(fault={"on": ["pr", "merge"], "how": "refuse"})
        self.refused("pr-merge outcome is unconfirmed", "merge", job_id)
        self.assertEqual(self.stored(job_id)["stage"], "merging")  # not needs-human
        self.assertEqual(self.writes(job_id)[-1], ("pr-merge", "intended"))
        self.push_main()
        worktree = self.root / ".worktrees" / job_id
        seen = (self.git("rev-parse", "origin/main", "HEAD", cwd=worktree), self.gh_writes(), self.refs(),
                self.labels(), self.stored(job_id))
        self.refused("pr-merge outcome is unconfirmed", "merge", job_id)
        self.assertEqual((self.git("rev-parse", "origin/main", "HEAD", cwd=worktree), self.gh_writes(), self.refs(),
                          self.labels(), self.stored(job_id)), seen)
        self.refused("still UNKNOWN", "reconcile", job_id)
        self.put_gh(pr={**self.gh_state()["pr"], "state": "MERGED"})  # it happened late
        self.ok("reconcile", job_id)
        self.ok("merge", job_id)
        self.assertEqual(self.stored(job_id)["stage"], "merged")
        self.assertEqual(len([args for args in self.gh_writes() if args[:2] == ["pr", "merge"]]), 1)

    def test_a_queued_merge_stays_unconfirmed_and_keeps_the_branch(self):
        job_id, head = self.to_approve()
        self.put_gh(queue=True)
        self.refused("pr-merge outcome is unconfirmed", "merge", job_id)
        self.assertIn(f"factory/{job_id}", self.refs())
        self.assertEqual((self.stored(job_id)["stage"], self.writes(job_id)[-1]), ("merging", ("pr-merge", "intended")))
        self.pause(job_id)
        self.refused("not confirmed or abandoned", "clear-pause", self.approval("clear-pause", generation="0" * 32))
        self.refused("still UNKNOWN", "reconcile", job_id)
        self.git("--git-dir", str(self.bare), "update-ref", "refs/heads/main", head)
        self.put_gh(pr={**self.gh_state()["pr"], "state": "MERGED"})  # the queue merged it
        self.ok("reconcile", job_id)
        self.ok("clear-pause", self.approval("clear-pause", generation="0" * 32))
        self.ok("merge", job_id)
        self.assertEqual(self.stored(job_id)["stage"], "merged")
        self.assertEqual(len([args for args in self.gh_writes() if args[:2] == ["pr", "merge"]]), 1)

    def test_a_refused_branch_delete_holds_the_merged_job(self):
        job_id, _ = self.to_approve()
        self.git("--git-dir", str(self.bare), "config", "receive.denyDeletes", "true")
        self.refused("branch-delete outcome is unconfirmed", "merge", job_id)
        self.assertEqual((self.stored(job_id)["stage"], self.gh_state()["pr"]["state"]), ("merging", "MERGED"))
        self.assertIn("a write outcome is unconfirmed", self.ok("queue"))
        self.refused("still UNKNOWN", "reconcile", job_id)

    def test_a_gate_refused_by_the_controller_check_is_not_a_failed_gate(self):
        job_id, _ = self.to_approve()
        self.push_main()  # so that the sync merges, and its hook pauses every job just before the gate
        hook = self.root / ".git" / "hooks" / "post-merge"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(
            f"#!{sys.executable}\nimport json, os\n"
            f"path = {str(self.claim_directory / 'shared-pause.json')!r}\n"
            "fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)\n"
            "os.write(fd, json.dumps({'version': 1, 'kinds': ['claim lost'], 'at': 1, 'jobs': [],\n"
            "                         'generation': '0' * 32}).encode())\n")
        hook.chmod(0o700)
        seen = (self.gh_writes(), self.refs(), self.labels(), self.comments())
        self.refused("controller check refused: controller claim refused: shared pause", "merge", job_id)
        self.assertEqual((self.gh_writes(), self.refs(), self.labels(), self.comments()), seen)
        job = self.stored(job_id)
        self.assertEqual((job["stage"], job.get("writes", [])), ("merging", []))
        self.assertFalse((self.jobs / job_id / "round-1" / "merge-checks.md").exists())


class RunnerEnforcementTests(unittest.TestCase):
    """`drive`, `execute`, `recover_admission` and `cancel_admission` on the fabricated admission fixture."""

    # Borrowed functions, not inheritance: the nomination tests must not be collected again.
    _borrowed = nomination_run.NominationRunTests
    setUp = _borrowed.setUp
    git = _borrowed.git
    install_fakes = _borrowed.install_fakes
    write_private = _borrowed.write_private
    write_allowlist = _borrowed.write_allowlist
    github = _borrowed.github
    serve_github = _borrowed.serve_github
    command = _borrowed.command
    nominate = _borrowed.nominate
    write_receipt = _borrowed.write_receipt
    bind_fixture_grant = _borrowed.bind_fixture_grant
    configure_admission = _borrowed.configure_admission
    cancellation = nomination_run.base.NominatedIntegrationTests.cancellation
    admission = _borrowed.admission
    admitted = _borrowed.admitted
    approved = _borrowed.approved
    last_step = _borrowed.last_step
    del _borrowed

    def state_root(self):
        path = Path(os.environ["HOME"]).resolve() / ".factory-safety-state"
        self.assertTrue(path.is_relative_to(self.tools))  # never the operator's HOME
        return path

    @contextlib.contextmanager
    def second_session(self):
        with patch.dict(os.environ, {"FACTORY_CONTROLLER": OTHER_TOKEN}):
            yield

    def refused_unchanged(self, text, state, function, *args, **kwargs):
        before = state.read_bytes()
        with self.assertRaisesRegex(ValidationError, text):
            function(state, self.root, *args, **kwargs)
        self.assertEqual(state.read_bytes(), before)

    def assertLocked(self):
        with self.assertRaisesRegex(_safety_state.StateError, "busy"):
            with _safety_state.locked(exclusive=True):
                pass

    def test_a_second_session_is_refused_before_anything_is_dispatched_or_saved(self):
        for name, build in (("nomination", lambda: self.admission(name="second")),
                            ("ordinary", self.configure_admission)):
            with self.subTest(name):
                state, _, provider, _ = build()
                executor, sample = Mock(), Mock()
                with self.second_session():
                    self.refused_unchanged(REFUSED + "not the controller", state, drive, executor,
                                           read_provider=provider, sample=sample)
                drive(state, self.root, perform, read_provider=provider)
                approval = self.approved(state, "create")
                with self.second_session():
                    self.refused_unchanged(REFUSED + "not the controller", state, drive, executor,
                                           read_provider=provider, sample=sample)
                    self.refused_unchanged(REFUSED + "not the controller", state, execute, approval, executor,
                                           read_provider=provider)
                    self.refused_unchanged(REFUSED + "not the controller", state, execute,
                                           {**approval, "approved": False}, executor, read_provider=provider)
                executor.assert_not_called()
                sample.assert_not_called()
                self.assertEqual(read_run(state)["status"], "PAUSED")
                shutil.rmtree(self.root / "factory" / "jobs", ignore_errors=True)

    def test_a_run_with_no_pending_action_is_refused_too(self):
        state, provider = self.admitted()
        self.assertIsNone(read_run(state)["pending"])
        with self.second_session():
            self.refused_unchanged(REFUSED + "not the controller", state, drive, Mock(), read_provider=provider)

    def test_a_corrupt_claim_record_refuses_before_the_run_changes(self):
        state, _, provider, _ = self.admission(name="corrupt")
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "create")
        (self.state_root() / "controller" / "claim.json").write_text("{")
        executor = Mock()
        unreadable = REFUSED + "controller claim refused: record unreadable"
        self.refused_unchanged(unreadable, state, drive, executor, read_provider=provider)
        self.refused_unchanged(unreadable, state, execute, approval, executor, read_provider=provider)
        executor.assert_not_called()

    def test_the_state_lock_is_held_around_the_executor(self):
        state, _, provider, _ = self.admission(name="locked")
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "create")
        seen = []

        def executor(root, run, operation, authority):
            self.assertLocked()
            (self.state_root() / "controller" / "claim.lock").unlink()
            self.assertLocked()
            seen.append(operation)
            raise ValidationError("stop here")

        with self.assertRaises(ValidationError):
            execute(state, self.root, approval, executor, read_provider=provider)
        self.assertEqual(seen, ["create"])

    def test_a_lost_ledger_stops_a_run_without_a_nomination_at_preflight(self):
        state, _, provider, _ = self.configure_admission()
        (Path(os.environ["HOME"]) / ".factory-nomination-ledger" / "state.json").unlink()
        executor = Mock()
        with self.assertRaisesRegex(ValidationError, "safety state refused: ledger unavailable"):
            drive(state, self.root, executor, read_provider=provider)
        executor.assert_not_called()
        run = read_run(state)
        self.assertEqual((run["status"], self.last_step(run)), ("BLOCKED", ("preflight", "refused")))

    def verify_run(self, name):
        """A saved run whose next step only records work already done."""
        run = new_run(nomination_run.REPOSITORY, "operator", 7, "gpt-6-luna", "main",
                      {"name": "required", "app_id": 42})
        run["cursor"] = STEPS["failing-check"].index("verify-failure")
        context = {"scenario": "failing-check", "operation": "verify-failure"}
        pending = propose(run, "verify-failure", "failing-check", context)
        path = self.directory / f"{name}.json"
        save_run(path, run)
        approval = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}

        def verify(executor):
            return execute(path, self.root, approval, executor, context_reader=lambda *_: context)

        return path, verify

    def passing(self, seen):
        def executor(root, run, operation, authority):
            self.assertLocked()
            seen.append(operation)
            run["scenarios"]["failing-check"].update(result="PASS")
        return executor

    def test_verify_steps_need_the_holder_and_ignore_a_pause(self):
        state_root = self.state_root()
        path, verify = self.verify_run("held")
        executor = Mock()
        with self.second_session(), self.assertRaisesRegex(ValidationError, "not the controller"):
            verify(executor)
        executor.assert_not_called()
        pause = state_root / "controller" / "shared-pause.json"
        pause.write_text(json.dumps({"version": 1, "kinds": ["claim lost"], "at": 1, "jobs": [],
                                     "generation": "0" * 32}))
        pause.chmod(0o600)
        seen = []
        verify(self.passing(seen))
        self.assertEqual(seen, ["verify-failure"])

    def test_verify_steps_complete_without_safety_state_or_a_claim(self):
        claim = self.state_root() / "controller"
        shutil.rmtree(claim)
        shutil.rmtree(self.state_root() / "witness", ignore_errors=True)
        seen = []
        self.verify_run("no-claim")[1](self.passing(seen))
        empty = self.tools / "empty-home"
        empty.mkdir()
        _controller_claim.forget_session()
        with patch.dict(os.environ, {"HOME": str(empty)}):
            del os.environ["FACTORY_CONTROLLER"]
            self.verify_run("no-state")[1](lambda root, run, operation, authority: (
                seen.append(operation), run["scenarios"]["failing-check"].update(result="PASS")))
            self.assertEqual(os.listdir(empty), [])
        self.assertEqual(seen, ["verify-failure", "verify-failure"])

    def test_a_run_without_state_keeps_the_token_from_its_subprocesses(self):
        empty = self.tools / "empty-home"
        empty.mkdir()
        _controller_claim.forget_session()
        with patch.dict(os.environ, {"HOME": str(empty), "FACTORY_CONTROLLER_COMMAND": "e" * 32}):
            token = os.environ["FACTORY_CONTROLLER"]
            with controller_run_lease(self.root, None, os.environ, verifying=True) as lease:
                # A nested lease, as the runner takes one for each step, still knows who is asking.
                with controller_run_lease(self.root, None, os.environ) as inner:
                    for held in (lease, inner):
                        self.assertFalse("FACTORY_CONTROLLER" in os.environ)  # never print the environment
                        self.assertFalse("FACTORY_CONTROLLER_COMMAND" in os.environ)
                        with self.assertRaisesRegex(ValidationError, "safety state refused: not set up"):
                            held.confirm()
            self.assertEqual((os.environ["FACTORY_CONTROLLER"], os.environ["FACTORY_CONTROLLER_COMMAND"]),
                             (token, "e" * 32))
            self.assertEqual(os.listdir(empty), [])

    def test_admission_recovery_and_cancellation_refuse_a_non_holder(self):
        state, provider = self.admitted()
        target = read_run(state)["scenarios"][ORDINARY]["job"]
        approval = self.cancellation(state, target)
        record = self.root / "factory" / "jobs" / target / "job.json"
        before = record.read_bytes()
        calls = (("cancel", cancel_admission, (approval,)), ("recover", recover_admission, ()))
        for name, function, args in calls:
            with self.subTest(name), self.second_session():
                self.refused_unchanged(REFUSED + "not the controller", state, function, *args)
                with locked_run(state), self.assertRaisesRegex(ValidationError, "validation run is active"):
                    function(state, self.root, *args)
        self.assertEqual(record.read_bytes(), before)
        self.assertEqual(cancel_admission(state, self.root, approval)["status"], "CANCELLED")

    def test_admission_recovery_refuses_a_run_of_another_repository(self):
        state, _ = self.admitted()
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {"HOME": str(Path(home).resolve())}):
            controller_fixtures.hold_controller(self, checkout=self.root, repository="example/elsewhere",
                                                home=Path(home))
            _controller_claim.forget_session()
            self.refused_unchanged("(target mismatch|not the controller)", state, recover_admission)

    def test_an_admitted_create_respects_a_retired_issue(self):
        state_root = self.state_root()
        _controller_claim.record_retired(state_root, "001-old", repository_id=nomination_run.REPOSITORY_ID,
                                         issue=nomination_run.ISSUE, branch="factory/001-old")
        jobs = self.root / "factory" / "jobs"
        state, _, provider, _ = self.admission(name="held", target="002-add-a-number")
        drive(state, self.root, perform, read_provider=provider)
        with self.assertRaisesRegex(ValidationError, "has abandoned job 001-old"):
            execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        self.assertEqual(list(jobs.glob("0*")), [])
        _controller_claim.allow_retired(state_root, "001-old")
        state, _, provider, _ = self.admission(name="allowed", target="002-add-a-number")
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        self.assertEqual([path.name for path in jobs.glob("0*")], ["002-add-a-number"])


class CreationRefusalTests(unittest.TestCase):
    # Borrowed functions, not inheritance: the nomination tests must not be collected again.
    _borrowed = nomination_run.NominationRunTests
    _set_up_fixture = _borrowed.setUp
    git = _borrowed.git
    install_fakes = _borrowed.install_fakes
    write_private = _borrowed.write_private
    write_allowlist = _borrowed.write_allowlist
    github = _borrowed.github
    serve_github = _borrowed.serve_github
    command = _borrowed.command
    nominate = _borrowed.nominate
    write_receipt = _borrowed.write_receipt
    bind_fixture_grant = _borrowed.bind_fixture_grant
    admission = _borrowed.admission
    approved = _borrowed.approved
    last_step = _borrowed.last_step
    del _borrowed

    def setUp(self):
        self._set_up_fixture()
        # A HOME of this test's own, so that the session does not depend on what the borrowed setUp holds.
        controller_fixtures.hold_controller(self, checkout=self.root, repository=nomination_run.REPOSITORY,
                                            repository_id=nomination_run.REPOSITORY_ID)

    def test_creation_itself_refuses_state_lost_after_the_runner_checks(self):
        record = Path.home() / _safety_state.RECORD_NAME
        self.assertTrue(record.is_file())
        with controller_command(self.root, command="create", environment=os.environ):
            pass  # the session is valid
        state, target, provider, _ = self.admission(name="lost-after-checks")
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "create")

        def lose_state_then_perform(root, run, operation, action_approval):
            if operation == "create":
                record.unlink()
            return perform(root, run, operation, action_approval)

        executor = Mock(wraps=lose_state_then_perform)
        with self.assertRaisesRegex(ValidationError, "safety state refused: partial") as caught:
            execute(state, self.root, approval, executor, read_provider=provider)
        self.assertNotIn("controller check refused", str(caught.exception))
        executor.assert_called_once()  # the runner's own checks let the step through
        self.assertEqual(self.last_step(read_run(state)), ("create", "refused"))
        self.assertFalse((self.root / "factory" / "jobs" / target).exists())
        self.assertEqual(list((self.root / "factory").rglob(".intake-intent-*")), [])
        self.assertFalse(record.exists())


if __name__ == "__main__":
    unittest.main()
