"""Offline fixtures for the Phase 12 intake tests. Fakes and fabricated values only.

A temporary checkout whose origin is rewritten to a local bare repository, a temporary HOME held by a session
(`controller_fixtures.hold_controller`), an owner-only allowlist outside the checkout and a fake `gh` that serves
reads from one JSON file. Every command under test is the checkout's real `job`, run as a subprocess.

`activate` writes the activation witness, the store header and the version 2 existence record. It is the only way
to activate until plan 12-11 adds the production writer; no product code writes these.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import controller_fixtures  # first: it puts factory/bin on sys.path
from _nomination_store import Limits, NominationStore

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "factory" / "bin"
REPOSITORY = "example/project"
REPOSITORY_ID = 9001
ISSUE = 7
AUTHOR_ID = 7001
LOGIN = "maintainer"
STATE_DIRECTORY = ".factory-safety-state"
RECORD_NAME = ".software-factory-record.json"
WITNESS_NAME = ".software-factory-activation.json"
LIMITS = {"window_seconds": 604800, "skew_margin_seconds": 300, "retention_seconds": 2592000,
          "tombstone_ceiling": 1000, "resume_headroom": 100, "audit_retention": 200, "concurrency": 1}

# Serves GET reads of one JSON state file. Anything else is logged to writes.log and fails. `mutations` change the
# state after a request whose endpoint ends with `after` has been answered.
FAKE_GH = r"""#!@PYTHON@
import json, re, subprocess, sys
from pathlib import Path
HERE = Path(@TOOLS@)
args = sys.argv[1:]
path = HERE / "gh.json"
state = json.loads(path.read_text())
with (HERE / "gh.log").open("a") as log:
    log.write(json.dumps(args) + "\n")


def fail(text="gh: Not Found (HTTP 404)"):
    sys.stderr.write(text + "\n")
    sys.exit(1)


if args[:2] == ["issue", "list"]:  # the queue listing of a case that puts "listed" into the state
    print(json.dumps(state.get("listed", [])))
    sys.exit(0)
# A case with "prs" in the state can also view, ready and merge a listed pull request (plan 12-07). "fail_ready"
# makes `pr ready` fail and "on_ready" replaces keys of the state once it was ready. A required check is listed for
# the head when the state has "check", its conclusion.
if state.get("prs") and args[:2] in (["pr", "view"], ["pr", "ready"], ["pr", "merge"]):
    [pr] = [item for item in state["prs"] if str(item["number"]) == args[2]]
    if args[1] == "view":
        print(json.dumps({name: pr.get(name, "OPEN") for name in args[args.index("--json") + 1].split(",")}))
    elif args[1] == "ready":
        if state.get("fail_ready"):
            sys.exit(1)
        pr["isDraft"] = False
        state.update(state.pop("on_ready", {}))
    elif args[args.index("--match-head-commit") + 1] != pr["headRefOid"] or pr["isDraft"]:
        sys.exit(1)
    else:
        pr["state"] = "MERGED"
    path.write_text(json.dumps(state))
    sys.exit(0)
if "check" in state and args[:5] == ["api", "--hostname", "github.com", "--paginate", "--slurp"]:
    head = args[5].split("/commits/")[1].split("/")[0]
    print(json.dumps([{"total_count": 1, "check_runs": [
        {"name": "factory-required-check", "app": {"id": 15368}, "head_sha": head, "status": "completed",
         "conclusion": state["check"]}]}]))
    sys.exit(0)
if args == ["pr", "view", "1", "--json", "state"]:  # the one pull request `finish` records
    print(json.dumps({"state": "MERGED"}))
    sys.exit(0)
if args[:2] == ["issue", "view"] and args[2] in state["issues"]:
    number, issue = args[2], state["issues"][args[2]]
    print(json.dumps({"number": int(number), "title": issue["title"], "body": issue["body"],
                      "author": {"login": "reporter"}, "comments": [],
                      "labels": [{"name": name} for name in issue.get("labels", [])],
                      "state": issue.get("state", "OPEN"),
                      "url": "https://github.com/" + state["repository"] + "/issues/" + number}))
    sys.exit(0)
if args in (["api", "user", "--jq", ".login"], ["api", "--hostname", "github.com", "user", "--jq", ".login"]):
    print("factory-operator")
    sys.exit(0)
# Pull requests can be listed and created only for a case that puts "prs" into the state (plan 12-06). The head is
# what the local bare origin holds.
if "prs" in state and args[:2] in (["pr", "list"], ["pr", "create"]):
    branch = args[args.index("--head") + 1]
    if args[1] == "create":
        head = subprocess.run(["git", "-C", str(HERE / "origin.git"), "rev-parse", "refs/heads/" + branch],
                              capture_output=True, text=True, check=True).stdout.strip()
        url = "https://github.com/" + state["repository"] + "/pull/1"
        state["prs"].append({"number": 1, "url": url, "headRefOid": head, "headRefName": branch,
                             "baseRefName": args[args.index("--base") + 1], "isCrossRepository": False,
                             "isDraft": "--draft" in args})
        path.write_text(json.dumps(state))
        print(url)
    else:
        print(json.dumps([pr for pr in state["prs"] if pr["headRefName"] == branch]))
    sys.exit(0)
if args[:5] != ["api", "--hostname", "github.com", "--method", "GET"] or len(args) != 6:
    with (HERE / "writes.log").open("a") as log:
        log.write(json.dumps(args) + "\n")
    fail("unexpected gh call")
endpoint = args[5]
prefix = "repos/" + state["repository"]
if state.get("hidden"):  # a repository the token cannot read answers 404 for everything in it
    fail()


def answer(value):
    print(json.dumps(value))


def issue_url(number):
    return "https://api.github.com/" + prefix + "/issues/" + number


if endpoint == prefix:
    answer({"id": state["repository_id"], "full_name": state["repository"]})
elif match := re.fullmatch(prefix + r"/issues/comments/([0-9]+)", endpoint):
    wanted = int(match[1])
    found = [(number, item) for number, items in state["comments"].items() for item in items
             if item.get("id") == wanted]
    if not found or wanted in state["gone"]:
        fail()
    answer({**found[0][1], "issue_url": issue_url(found[0][0])})
elif match := re.fullmatch(prefix + r"/issues/([0-9]+)", endpoint):
    number = match[1]
    answer({**state["issues"][number], "number": int(number),
            "comments": state["counts"].get(number, len(state["comments"].get(number, [])))})
elif match := re.fullmatch(prefix + r"/issues/([0-9]+)/comments\?per_page=50&page=([0-9]+)", endpoint):
    items, page = state["comments"].get(match[1], []), int(match[2])
    answer(state["page_answer"] if "page_answer" in state else items[(page - 1) * 50:page * 50])
elif match := re.fullmatch(prefix + r"/collaborators/([^/]+)/permission", endpoint):
    person = state["people"].get(match[1])
    if person is None or person["role"] is None:
        fail("gh: Server Error (HTTP 500)")
    answer({"user": {"id": person["id"], "login": match[1]}, "role_name": person["role"]})
else:
    fail()
for mutation in list(state["mutations"]):
    if endpoint.endswith(mutation["after"]):
        if "write" in mutation:  # a file that appears while the command runs
            Path(mutation["write"]).write_text("{}")
            Path(mutation["write"]).chmod(0o600)
        else:
            items = state["comments"][mutation["issue"]]
            items[:] = [item for item in items if item["id"] not in mutation["delete"]] + mutation["append"]
        state["mutations"].remove(mutation)
        path.write_text(json.dumps(state))
"""


# A `copilot` for launch cases: it answers the ACP model probe and runs a role, writing the role's output and the
# session events `dispatch` verifies. It answers the offline inventory run (prompt "Reply OK.") by posting the tool
# list of `copilot.json` "tools" to the given provider: None posts nothing and "hang" does not return in time.
# For a builder, "report" is its build.md and "files" are written into its worktree (None deletes one). "review"
# and "decision" are what the code reviewer and the approver write; "{head}" is the worktree's head.
# `copilot.json` may hold one action for the next "inventory", "probe" or "role": replace keys of the fake GitHub
# state, append to a file, or kill the dispatch that started it.
FAKE_COPILOT = r"""#!@PYTHON@
import json, os, re, signal, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path
HERE = Path(@TOOLS@)
args = sys.argv[1:]
with (HERE / "copilot.log").open("a") as log:
    log.write(json.dumps(args) + "\n")
plan = json.loads((HERE / "copilot.json").read_text())


def act(when):
    action = plan.pop(when, None)
    if action is None:
        return
    (HERE / "copilot.json").write_text(json.dumps(plan))
    if action.get("kill"):
        os.kill(os.getppid(), signal.SIGKILL)
    elif "write" in action:  # a file of the checkout that changes during the launch
        with open(action["write"], "a") as handle:
            handle.write("\n# changed during the launch\n")
    else:
        path = HERE / "gh.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **action["gh"]}))


if "--acp" in args:
    for line in sys.stdin:
        request = json.loads(line)
        result = {}
        if request["method"] == "session/new":
            act("probe")
            result = {"models": {"availableModels": [{"modelId": model} for model in plan["models"]]}}
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
    sys.exit(0)
prompt = args[args.index("-p") + 1]
if prompt == "Reply OK.":
    provider = os.environ.get("COPILOT_PROVIDER_BASE_URL", "")
    # Names only, and only of the variables the inventory run must not get: never a value.
    withheld = ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "FACTORY_COPILOT_TOKEN", "FACTORY_CONTROLLER",
                "FACTORY_CONTROLLER_COMMAND", "COPILOT_PROVIDER_API_KEY", "COPILOT_PROVIDER_TYPE")
    with (HERE / "inventory.log").open("a") as log:
        log.write(json.dumps({"offline": os.environ.get("COPILOT_OFFLINE") == "true",
                              "loopback": provider.startswith("http://127.0.0.1:"), "cwd": os.getcwd(),
                              "given": [name for name in withheld if name in os.environ]}) + "\n")
    act("inventory")
    tools = plan.get("tools", ["view", "create", "edit"])
    if tools == "hang":
        time.sleep(20)
    elif tools is not None:
        listed = [name if isinstance(name, dict) else
                  {"type": "custom", "custom": {"name": name}} if name == "apply_patch" else
                  {"type": "function", "function": {"name": name}} for name in tools]
        request = urllib.request.Request(provider + "/chat/completions", json.dumps({"tools": listed}).encode(),
                                         {"Content-Type": "application/json"})
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10)
        except urllib.error.HTTPError:
            pass
    sys.exit(1)
role = args[args.index("--agent") + 1].removeprefix("factory-nominated-")
events = Path(os.environ["COPILOT_HOME"]) / "session-state" / args[args.index("--session-id") + 1]
events.mkdir(parents=True)
(events / "events.jsonl").write_text(json.dumps(
    {"type": "assistant.message", "data": {"model": args[args.index("--model") + 1]}}) + "\n")
folder = Path(re.search(r"Job folder: (.+?)/\. Main checkout", prompt)[1])
report = "STATUS: READY\n"
if role == "builder":
    worktree = Path(re.search(r"Worktree: (.+?)\. Branch:", prompt)[1])
    for name, content in plan.get("files", {}).items():
        if content is None:
            (worktree / name).unlink()
        else:
            (worktree / name).write_text(content)
    report = plan.get("report", report)
name = {"spec-writer": "spec.md", "builder": "build.md", "reviewer-code": "review-code.md",
        "approver": "decision.md"}[role]
if role in ("reviewer-code", "approver"):
    worktree = Path(re.search(r"Worktree: (.+?)\. Branch:", prompt)[1])
    head = subprocess.run(["git", "-C", str(worktree), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    if role == "reviewer-code":
        folder = folder / ("round-" + re.search(r"Round: ([0-9]+)\.", prompt)[1])
        report = plan.get("review", "VERDICT: PASS\nCOMMIT: {head}\n\nNo findings.\n")
    else:
        report = plan.get("decision", "APPROVE\nCOMMIT: {head}\n\n## Why\nIt does what the issue asks.\n")
    report = report.replace("{head}", head)
(folder / name).write_text(report)
act("role")
"""


DROP = object()  # an approval key to leave out

# Runs the checkout's real `job` with its clock moved by `offset` seconds, so that the times it stores are those of
# a command run then.
AT = r"""
import os, runpy, sys, time
from datetime import datetime, timezone
script, offset = sys.argv[1], int(sys.argv[2])
sys.path.insert(0, os.path.dirname(script))
real = time.time
time.time = lambda: real() + offset
values = runpy.run_path(script)["main"].__globals__
values["now"] = lambda: datetime.fromtimestamp(time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
values["epoch_seconds"] = lambda: int(time.time())
values["main"](sys.argv[3:])
"""

# The same, with the nomination marker lifted while `advance` runs (see `IntakeCase.finish`).
FINISH = AT.replace('values["main"](sys.argv[3:])', r'''real_advance = values["advance"]


def advance(job, stage, **options):
    marker = job.pop("nomination", None)
    job = real_advance(job, stage, **options)
    if marker is not None:
        job["nomination"] = marker
    return job


values["advance"] = advance
values["main"](sys.argv[3:])''')


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def comment(comment_id, *, created, body="/factory run", updated=None, author_id=AUTHOR_ID, login=LOGIN):
    """One issue comment as the fake GitHub holds it."""
    return {"id": comment_id, "user": {"id": author_id, "login": login}, "body": body,
            "created_at": timestamp(created), "updated_at": timestamp(created if updated is None else updated)}


def signed(body):
    """`body` with the digest of the existence record and of the activation witness."""
    return {**body, "digest": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}


def write_owner(path, value):
    """Write `value` (JSON, or text as it is) to an owner-only file."""
    path = Path(path)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(value if isinstance(value, str) else json.dumps(value, sort_keys=True) + "\n")
    path.chmod(0o600)


def store_for(home, checkout, *, now=None):
    """A store over the account's nominations directory, for reading and for fixture records."""
    return NominationStore(Path(home) / STATE_DIRECTORY / "nominations", Limits(**LIMITS),
                           lambda: int(time.time()) if now is None else now,
                           Path(checkout) / "factory" / ".creation.lock", Path(checkout) / "factory" / "jobs")


def activate(home, *, checkout, repository, repository_id, allowlist, now):
    """Activate the safety state already set up in the temporary `home`, as of `now`."""
    home = Path(home).resolve()
    if not home.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise AssertionError("a test never activates a HOME outside the temporary directory")
    record = json.loads((home / RECORD_NAME).read_text())
    store_for(home, checkout, now=now).stamp_genesis(record["genesis_id"])
    write_owner(home / WITNESS_NAME, signed({
        "version": 1, "genesis_id": record["genesis_id"], "repository_id": repository_id,
        "repository": repository, "activated_at": now, "allowlist": str(allowlist)}))
    body = {key: value for key, value in record.items() if key != "digest"}
    write_owner(home / RECORD_NAME, signed({**body, "version": 2, "activated_at": now}))


# Every activation state other than inactive (D-15).
NOT_INACTIVE = ("active", "witness only", "witness missing", "unreadable record", "unreadable witness")


def leave_state(home, name, activate_account):
    """Put the inactive account of the temporary `home` into the state `name`; `activate_account()` activates
    it."""
    record = Path(home) / RECORD_NAME
    before = record.read_text()
    activate_account()
    if name == "witness only":  # activated, then the version 1 record is back
        write_owner(record, before)
    elif name == "witness missing":
        (Path(home) / WITNESS_NAME).unlink()
    elif name == "unreadable record":
        write_owner(record, "not a record\n")
    elif name == "unreadable witness":
        write_owner(Path(home) / WITNESS_NAME, "not a witness\n")
    else:
        assert name == "active", name


class IntakeCase(unittest.TestCase):
    """A temporary checkout and HOME whose session holds the target. Nothing is activated until `activate`."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="factory-intake-")
        self.addCleanup(temporary.cleanup)
        self.tools = Path(temporary.name).resolve()
        self.home, self.root, self.bare = self.tools / "home", self.tools / "checkout", self.tools / "origin.git"
        self.home.mkdir()
        fakes = self.tools / "fakes"
        fakes.mkdir()
        (fakes / "gh").write_text(FAKE_GH.replace("@PYTHON@", sys.executable)
                                  .replace("@TOOLS@", repr(str(self.tools))))
        # No intake command launches a model: a launch would be recorded and would fail.
        (fakes / "copilot").write_text(f'#!/bin/sh\necho "$*" >> "{self.tools}/writes.log"\nexit 1\n')
        for name in ("gh", "copilot"):
            (fakes / name).chmod(0o700)
        environment = patch.dict(os.environ, {
            "HOME": str(self.home), "PATH": f"{fakes}{os.pathsep}{os.environ['PATH']}",
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
            "COPILOT_HOME": str(self.tools / "copilot-home"), "TMPDIR": tempfile.gettempdir()}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.now = int(time.time())
        self.activated_at = self.now - 3600
        self.allowlist = self.tools / "allowlist.json"
        write_owner(self.allowlist, {"version": 1, "users": [AUTHOR_ID]})
        self.put_gh({"repository": REPOSITORY, "repository_id": REPOSITORY_ID,
                     "issues": {str(ISSUE): {"title": "Add a number", "body": "An offline fixture."}},
                     "comments": {str(ISSUE): []}, "counts": {}, "gone": [], "mutations": [],
                     "people": {LOGIN: {"id": AUTHOR_ID, "role": "write"}}})
        self.make_checkout()
        self.jobs = self.root / "factory" / "jobs"
        self.state = self.home / STATE_DIRECTORY
        controller_fixtures.hold_controller(self, checkout=self.root, repository=REPOSITORY,
                                            repository_id=REPOSITORY_ID, home=self.home)

    def make_checkout(self):
        shutil.copytree(BIN, self.root / "factory" / "bin", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("config.json", "checks.sh", "dashboard.html"):
            shutil.copy2(ROOT / "factory" / name, self.root / "factory" / name)
        for name in ("agents", "skills"):
            shutil.copytree(ROOT / ".github" / name, self.root / ".github" / name)
        (self.root / ".gitignore").write_text(
            "/factory/jobs/\n/factory/.creation.lock\n/.worktrees/\n__pycache__/\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Factory Test")
        self.git("config", "user.email", "factory-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("add", ".")
        self.git("commit", "-qm", "Baseline")
        self.git("init", "-q", "--bare", "-b", "main", str(self.bare))
        controller_fixtures.github_origin(self.root, REPOSITORY, push_url=self.bare)
        self.git("push", "-qu", "origin", "main")

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=False)
        if result.returncode:
            raise AssertionError(f"git {args[0]} failed: {result.stderr}")
        return result.stdout.strip()

    def activate(self, now=None):
        self.activated_at = self.activated_at if now is None else now
        activate(self.home, checkout=self.root, repository=REPOSITORY, repository_id=REPOSITORY_ID,
                 allowlist=self.allowlist, now=self.activated_at)

    def deactivate(self):
        """The account's activation is gone, so that no command opens an intake context."""
        (self.home / WITNESS_NAME).unlink()
        record = json.loads((self.home / RECORD_NAME).read_text())
        write_owner(self.home / RECORD_NAME, signed(
            {**{key: value for key, value in record.items() if key not in ("digest", "activated_at")},
             "version": 1}))

    # ---- the fake GitHub ----------------------------------------------------

    def put_gh(self, state):
        (self.tools / "gh.json").write_text(json.dumps(state))

    def gh_state(self):
        return json.loads((self.tools / "gh.json").read_text())

    def set_gh(self, **values):
        self.put_gh({**self.gh_state(), **values})

    def comments(self, *items):
        """Replace the comments of the issue."""
        self.set_gh(comments={str(ISSUE): list(items)})

    def comment(self, comment_id, *, age=60, **fields):
        return comment(comment_id, created=fields.pop("created", self.now - age), **fields)

    def gh_calls(self):
        log = self.tools / "gh.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def assert_no_write(self):
        log = self.tools / "writes.log"
        self.assertEqual(log.read_text() if log.exists() else "", "")

    # ---- running the checkout's real job ------------------------------------

    def job(self, *args, root=None):
        root = self.root if root is None else root
        return subprocess.run([sys.executable, "-B", str(root / "factory" / "bin" / "job"), *map(str, args)],
                              cwd=root, capture_output=True, text=True, check=False, timeout=120,
                              stdin=subprocess.DEVNULL)

    def ok(self, *args, root=None):
        result = self.job(*args, root=root)
        self.assertEqual(result.returncode, 0, f"{args}: {result.stdout}{result.stderr}")
        return result.stdout

    def refused(self, text, *args, root=None):
        result = self.job(*args, root=root)
        self.assertNotEqual(result.returncode, 0, f"{args}: {result.stdout}")
        self.assertIn(text, result.stderr, args)
        self.assertNotIn("Traceback", result.stderr, args)
        return result.stderr

    def job_at(self, offset, *args, root=None, script=AT):
        """`job` as if run `offset` seconds from now."""
        root = self.root if root is None else root
        result = subprocess.run(
            [sys.executable, "-B", "-c", script, str(root / "factory" / "bin" / "job"), str(offset), *map(str, args)],
            cwd=root, capture_output=True, text=True, check=False, timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, f"{args}: {result.stdout}{result.stderr}")
        return result.stdout

    def finish(self, job_id, *, ago=0, root=None):
        """The job's pull request was merged: `job advance <job> merged`, `ago` seconds ago. Since 12-07 that
        refuses a marked job (only merge-nominated records its merge), so the fixture lifts the marker around the
        transition alone; the durable save that follows settles the store record as a merge does."""
        path = (root or self.root) / "factory" / "jobs" / job_id / "job.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "pr": 1}))
        self.job_at(-ago, "advance", job_id, "merged", root=root, script=FINISH)

    def operator_approval(self, action, **values):
        """An owner-only approval of one operator action, outside the checkout."""
        directory = self.tools / "approvals"
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / f"{action}-{len(list(directory.iterdir()))}.json"
        write_owner(path, {"approved": True, "action": action, "repository_id": REPOSITORY_ID,
                           "repository": REPOSITORY, "reason": "An offline operator action.", **values})
        return path

    # ---- the per-job approval ------------------------------------------------

    def approval(self, offer, **changes):
        """An owner-only `admit` approval outside the checkout, answering `intake-next`'s `offer`. A change of
        DROP leaves that key out."""
        value = {
            "approved": True, "action": "admit", "repository_id": REPOSITORY_ID, "repository": REPOSITORY,
            "reason": "Admit the offline nomination.", "issue": offer["issue"], "comment_id": offer["comment_id"],
            "target_job": offer["target_job"], "issue_digest": offer["issue_digest"],
            "model_policy": offer["model_policy"],
            "intake_acceptance": {"decision": "ACCEPT", "reference": "form-admit-1", "risk": "low",
                                  "surfaces": []},
            "reopen_job": None, "merge_authorized": False, **changes}
        directory = self.tools / "approvals"
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / f"admit-{len(list(directory.iterdir()))}.json"
        write_owner(path, {key: item for key, item in value.items() if item is not DROP})
        return path

    def offer(self, *, root=None):
        return json.loads(self.ok("intake-next", root=root))

    # ---- what the account holds ---------------------------------------------

    def record(self, comment_id):
        [found] = [item for item in self.store().entries().values() if item["comment_id"] == comment_id]
        return found

    def note(self, name):
        return json.loads((self.state / "intake" / name).read_text())

    def job_json(self, job_id, *, root=None):
        return json.loads(((root or self.root) / "factory" / "jobs" / job_id / "job.json").read_text())

    def job_folders(self):
        """The job folders of the checkout; staging folders and the status view are not jobs."""
        return sorted(path.name for path in self.jobs.iterdir()
                      if not path.name.startswith(".") and path.name != "intake-status.json") \
            if self.jobs.is_dir() else []

    def store(self):
        return store_for(self.home, self.root)

    def records(self):
        """comment id -> disposition of every stored entry."""
        if not (self.state / "nominations").is_dir():
            return {}
        return {record["comment_id"]: record["disposition"] for record in self.store().entries().values()}

    def audit(self):
        """The categories of the audit records, oldest first."""
        path = self.state / "nominations" / "audit.json"
        return [item["category"] for item in json.loads(path.read_text())["records"]] if path.exists() else []


class LaunchCase(IntakeCase):
    """An activated account with one admitted, routed job, launched by the checkout's real `dispatch`."""

    COMMENT = 500

    def setUp(self):
        super().setUp()
        copilot = self.tools / "fakes" / "copilot"
        copilot.write_text(FAKE_COPILOT.replace("@PYTHON@", sys.executable)
                           .replace("@TOOLS@", repr(str(self.tools))))
        self.activate()
        self.comments(self.comment(self.COMMENT))
        self.ok("intake", ISSUE)
        self.ok("admit", self.approval(self.offer()))
        [self.job_id] = self.job_folders()
        self.policy = self.job_json(self.job_id)["model_policy"]
        self.on_copilot()

    def command(self, name, *args):
        return subprocess.run([sys.executable, "-B", str(self.root / "factory" / "bin" / name), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, check=False, timeout=120,
                              stdin=subprocess.DEVNULL)

    def to_spec(self):
        """Route the job and give it its worktree."""
        result = self.command("route", self.job_id)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.ok("advance", self.job_id, "spec")

    def on_copilot(self, **actions):
        """What the fake copilot does during the next probe or role run."""
        (self.tools / "copilot.json").write_text(json.dumps(
            {"models": sorted(set(self.policy["roles"].values())), **actions}))

    def edited(self, **changes):
        """The fake GitHub state with the job's comment edited."""
        return {"comments": {str(ISSUE): [self.comment(self.COMMENT, updated=self.now, **changes)]}}

    def dispatch(self, role, **changes):
        """The real `dispatch` with the authorization of the per-job form; a change of DROP leaves a key out."""
        path = self.tools / f"authorization-{role}.json"
        value = {"model_calls": True, "job": self.job_id, "issue": ISSUE, "operator": LOGIN,
                 "repository": REPOSITORY, "role": role, "model": self.policy["roles"][role],
                 "model_policy": self.policy, "form_reference": "form-admit-1", **changes}
        write_owner(path, {key: item for key, item in value.items() if item is not DROP})
        return self.command("dispatch", self.job_id, role, "--authorization", path)

    def launched(self, role):
        result = self.dispatch(role)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def not_launched(self, text, role):
        result = self.dispatch(role)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def copilot_calls(self):
        log = self.tools / "copilot.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def role_calls(self):
        return [args for args in self.copilot_calls() if "--acp" not in args and "Reply OK." not in args]

    def authority(self):
        return json.loads((self.state / "authority" / f"a-{self.job_id}.json").read_text())
