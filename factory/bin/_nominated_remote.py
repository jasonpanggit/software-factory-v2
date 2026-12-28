"""Read-only remote evidence collection for nominated validation."""

import copy
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from _nominated_evidence import (ConfirmedMismatch, ordinary_pull_evidence, sample_check_pages,
                                 verify_failed_attempt, verify_merge_artifacts, verify_ordinary_check,
                                 verify_ordinary_issue, verify_successful_attempt)
from _nominated_git_guard import check as guard_git
from _nominated_validation import checkout_context, child_approval, context, current_job
from _proof import evidence_digest
from _validation_state import (ORDINARY, ValidationError, open_directory, read_regular, require,
                               require_unprotected_effect, require_unprotected_run)


def command(root, args):
    if args and args[0] == "git":
        guard_git(root)
    try:
        result = subprocess.run(args, cwd=root, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise ValidationError("remote evidence command could not start") from exc
    require(result.returncode == 0, "remote evidence command failed")
    return result.stdout.strip()


def read_interrupted_merge(root, intent, invoke=None, *, run=None):
    """Verify the exact merge effect, without attributing it to a request."""
    if run is None:
        require_unprotected_effect(root)
    else:
        require_unprotected_run(root, run)
    deadline = time.monotonic() + 30

    def get(endpoint):
        argv = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
        if invoke is not None:
            return object_response(invoke(root, argv))
        remaining = deadline - time.monotonic()
        require(remaining > 0, "merge read-back timed out")
        try:
            result = subprocess.run(argv, cwd=root, capture_output=True, text=True,
                                    check=False, timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            raise ValidationError("merge read-back timed out") from exc
        require(result.returncode == 0, "merge read-back failed")
        return object_response(result.stdout)

    def object_response(output):
        data = json.loads(output)
        require(isinstance(data, dict), "GitHub merge read-back response is not an object")
        return data

    repository, number = intent["repository"], intent["pr"]
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
            and type(number) is int and number > 0, "invalid merge read-back target")
    prefix = f"repos/{repository}"
    pull_path = f"{prefix}/pulls/{number}"
    base_path = f"{prefix}/git/ref/heads/{quote(intent['base'], safe='')}"

    def sha(value):
        return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value) is not None

    def pull_commit():
        pull = get(pull_path)
        head, base = pull["head"], pull["base"]
        require(type(pull.get("number")) is int and pull["number"] == number
                and pull.get("state") == "closed" and pull.get("merged") is True
                and pull.get("draft") is False
                and head["repo"]["full_name"] == base["repo"]["full_name"] == repository
                and head["ref"] == intent["branch"] and head["sha"] == intent["head"]
                and base["ref"] == intent["base"] and sha(pull.get("merge_commit_sha")),
                "GitHub did not verify the exact merged PR")
        return pull["merge_commit_sha"]

    def base_tip():
        ref = get(base_path)
        require(ref["ref"] == f"refs/heads/{intent['base']}" and ref["object"]["type"] == "commit"
                and sha(ref["object"].get("sha")), "GitHub base reference could not be verified")
        return ref["object"]["sha"]

    require(get("user")["login"] == intent["operator"], "merge read-back reader account changed")
    commit, tip = pull_commit(), base_tip()
    obj = get(f"{prefix}/git/commits/{commit}")
    parents = [parent["sha"] for parent in obj["parents"]]
    require(obj["sha"] == commit and parents == [intent["base_sha"], intent["head"]],
            "merge commit parents differ from the approved base and head")
    if commit != tip:
        comparison = get(f"{prefix}/compare/{commit}...{tip}")
        require(comparison["merge_base_commit"]["sha"] == commit
                and comparison["status"] == "ahead" and type(comparison["behind_by"]) is int
                and comparison["behind_by"] == 0, "merge commit is not on the target branch")
    require(pull_commit() == commit and base_tip() == tip, "merge read-back changed between reads")
    return {**intent, "commit": commit, "state": "MERGED", "parents": parents, "on_base": True}


def _read_pull(root, run, job, invoke):
    return json.loads(invoke(root, ["gh", "pr", "view", str(job["pr"]), "--repo",
                                    run["repository"], "--json",
                                    "number,state,headRefOid,headRefName,baseRefName,isCrossRepository,mergeCommit"]))


def remote_snapshot(root, run, job, invoke=command, *, validate_pull=None):
    require_unprotected_run(root, run)
    require_unprotected_effect(root, job_id=job.get("id"), issue=job.get("issue"))
    if job.get("retry_of") is not None:
        require_unprotected_effect(root, job_id=job["retry_of"])
    candidate = job.get("candidate") or {}
    head = candidate.get("head")
    require(isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}", head)
            and type(job.get("pr")) is int and job["pr"] > 0
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", run["repository"]),
            "candidate or PR identity is missing")
    try:
        pull = _read_pull(root, run, job, invoke)
        if validate_pull is not None:
            validate_pull(pull)
        query = urlencode({"check_name": run["check"]["name"], "per_page": 100, "filter": "all"})
        pages = json.loads(invoke(root, ["gh", "api", "--hostname", "github.com", "--paginate",
                                         "--slurp", f"repos/{run['repository']}/commits/{head}/check-runs?{query}"]))
    except (ValueError, TypeError) as exc:
        raise ValidationError("GitHub evidence is invalid") from exc
    return pull, pages


def sample_pending_check(root, run, seconds):
    """One bounded, read-only sample; the actual transition rechecks independently."""
    require_unprotected_run(root, run)
    job = current_job(root, run)
    require(job is not None, "nominated job is missing")
    candidate = job.get("candidate") or {}
    require(candidate.get("publication") == "confirmed"
            and candidate.get("base") == run["preflight"]["base"],
            "checked candidate does not match the pinned base")
    deadline = time.monotonic() + seconds

    def invoke(where, args):
        timeout = deadline - time.monotonic()
        require(timeout > 0, "required-check sample timed out")
        if args and args[0] == "git":
            guard_git(where)
        try:
            result = subprocess.run(args, cwd=where, capture_output=True, text=True,
                                    check=False, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise ValidationError("required-check sample timed out") from exc
        require(result.returncode == 0, "required-check read failed")
        return result.stdout.strip()

    account = invoke(root, ["gh", "api", "--hostname", "github.com", "user", "--jq", ".login"])
    require(account.lower() == run["operator"].lower(), "required-check reader account changed")
    ref = f"refs/heads/{run['base']}"
    fields = invoke(root, ["git", "ls-remote", "--heads", "origin", ref]).split()
    require(fields == [candidate["base"], ref], "remote base changed during check polling")
    def validate_pull(pull):
        require(isinstance(pull, dict) and type(pull.get("number")) is int
                and pull["number"] == job["pr"]
                and pull.get("state") == "OPEN" and pull.get("headRefOid") == candidate["head"]
                and pull.get("headRefName") == job["branch"] and pull.get("baseRefName") == run["base"]
                and pull.get("isCrossRepository") is False, "PR identity changed during check polling")

    _, pages = remote_snapshot(root, run, job, invoke, validate_pull=validate_pull)
    return sample_check_pages(pages, candidate["head"], run["check"])


def first_local_gate(root, run, job):
    candidate = job.get("candidate") or {}
    head, number = candidate.get("head"), job.get("round")
    if type(number) is not int or number <= 0:
        return None
    folder = Path(root) / "factory" / "jobs" / job["id"] / f"round-{number}"
    verified = (run.get("active") or {}).get("context") or {}
    name = f"round-{number}/checks.md"
    digest = (verified.get("job_evidence") or {}).get(name)
    if (not digest or verified.get("job") != job["id"] or verified.get("head") != head
            or not any(item.get("scenario") == "failing-check"
                       and item.get("operation") == "committed-gate"
                       and item.get("outcome") == "confirmed"
                       and (item.get("context") or {}).get("job") == job["id"]
                       and (item.get("context") or {}).get("head") == head
                       for item in run["history"])):
        return None
    try:
        with open_directory(folder) as fd:
            content = read_regular(fd, "checks.md", 1024 * 1024)
        if hashlib.sha256(content).hexdigest() != digest:
            return None
        lines = content.decode().splitlines()
    except (OSError, UnicodeError, ValidationError):
        return None
    if lines and lines[0].strip() == "GATE: PASS":
        commits = []
        for line in lines[1:]:
            if not line.strip():
                break
            key, _, value = line.partition(":")
            if key.strip().upper() == "COMMIT":
                commits.append(value.strip())
        if commits == [head]:
            return "PASS"
    return None


def _contradiction(run, which, exc):
    row = run["scenarios"][which]
    if row.get("result") not in ("FAIL", "SKIP"):
        row.update(result="FAIL", contradiction=exc.evidence)
        if which == "failing-check":
            row["evidence"] = exc.evidence
    run["presentation"]["blocker_code"] = "verified-contradiction"


def verify_failure(root, run, invoke=command):
    require_unprotected_run(root, run)
    job = current_job(root, run)
    require(job is not None, "first attempt is missing")
    pull, pages = remote_snapshot(root, run, job, invoke)
    output = invoke(root, ["git", "ls-remote", "--heads", "origin", f"refs/heads/{run['base']}"])
    fields = output.split()
    require(len(fields) == 2 and fields[1] == f"refs/heads/{run['base']}",
            "remote base evidence is unavailable")
    try:
        evidence = verify_failed_attempt(run, job, pull, pages, fields[0])
    except ConfirmedMismatch as exc:
        _contradiction(run, "failing-check", exc)
        raise
    local = first_local_gate(root, run, job)
    run["scenarios"]["failing-check"].update(result="PASS", evidence=evidence,
                                           verified={"local_gate": local, "merge": "not attempted"})


def verify_success(root, run, invoke=command):
    require_unprotected_run(root, run)
    job = current_job(root, run)
    first_run = copy.deepcopy(run)
    first_run["scenario"] = "failing-check"
    first = current_job(root, first_run)
    require(job is not None and first is not None, "retry or first attempt is missing")
    pull, pages = remote_snapshot(root, run, job, invoke)
    first_pull, first_pages = remote_snapshot(root, run, first, invoke)
    job_context = context(root, run, "verify-success")
    folder = Path(root) / "factory" / "jobs" / job["id"]
    number = job.get("round")
    require(type(number) is int and number > 0, "retry round is invalid")
    names = ("decision.md", f"round-{number}/checks.md", f"round-{number}/review-code.md")
    try:
        reports = {name: (folder / name).read_text() for name in names}
    except OSError as exc:
        raise ValidationError("retry reports are unavailable") from exc
    try:
        evidence = verify_successful_attempt(run, job, pull, pages, first, first_pull, first_pages,
                                             job_context["job_evidence"], reports)
    except ConfirmedMismatch as exc:
        _contradiction(run, "success", exc)
        raise
    run["scenarios"]["success"].update(
        result="PASS", evidence=evidence,
        verified={"local_gate": "PASS", "review": "PASS", "decision": "APPROVE", "merge": "confirmed",
                  "first_unchanged": copy.deepcopy(run["scenarios"]["failing-check"]["evidence"])})


def verify_ordinary(root, run, invoke=None):
    require_unprotected_run(root, run)
    require(run.get("mode") == ORDINARY, "ordinary verification requires ordinary scope")
    checkout_context(root, run)
    job = current_job(root, run)
    candidate = (job or {}).get("candidate") or {}
    head = candidate.get("head")
    require(job is not None and job.get("round") == 1 and job.get("stage") == "merged"
            and job.get("remote_gate") == "PASS" and candidate.get("publication") == "confirmed"
            and candidate.get("merge") == "confirmed" and isinstance(head, str)
            and re.fullmatch(r"[a-f0-9]{40}", head)
            and candidate.get("base") == run["preflight"]["base"]
            and run["preflight"]["check"] == run["check"] and type(job.get("pr")) is int and job["pr"] > 0
            and job.get("pr_url") == f"https://github.com/{run['repository']}/pull/{job['pr']}",
            "ordinary candidate, PR and merge evidence is missing")

    def confirmed(operation):
        steps = [item for item in run["history"] if item.get("scenario") == ORDINARY
                 and item.get("operation") == operation and item.get("outcome") == "confirmed"
                 and (item.get("context") or {}).get("job") == job["id"]
                 and item["context"].get("head") == head]
        require(len(steps) == 1, f"ordinary exact-head {operation} evidence is missing")
        return steps[0]

    gate = confirmed("committed-gate")
    confirmed("remote-check")
    merge = confirmed("merge")
    require(gate.get("authority") == {"human": gate.get("id")}
            and gate.get("decisions", {}).get("committed_gate")
            and merge.get("authority") == {"human": merge.get("id")}
            and merge.get("decisions", {}).get("ready_merge")
            and merge["context"].get("merge_pr") == job["pr"] and merge["context"].get("merge_method") == "merge",
            "ordinary gate and merge lack exact operator decisions")
    merge_approval = child_approval({**run, "active": merge}, job, "merge", {"ready": True, "merge": True})
    require(candidate.get("merge_acknowledgement") == evidence_digest(merge_approval),
            "ordinary merge acknowledgement does not match its action")
    state = context(root, run, "verify-ordinary")
    reports = {}
    directory = root / "factory" / "jobs" / job["id"]
    for folder, name in ((directory, "decision.md"), (directory / "round-1", "checks.md"),
                         (directory / "round-1", "review-code.md")):
        with open_directory(folder) as fd:
            reports[str((folder / name).relative_to(directory))] = read_regular(fd, name, 1024 * 1024).decode()
    verify_merge_artifacts(run, job, merge, state["job_evidence"], reports)

    if invoke is None:
        deadline = time.monotonic() + 30

        def invoke(where, argv):
            remaining = deadline - time.monotonic()
            require(remaining > 0, "ordinary final observation exhausted its deadline")
            try:
                result = subprocess.run(argv, cwd=where, capture_output=True, text=True,
                                        check=False, timeout=remaining)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ValidationError("ordinary final observation unavailable") from exc
            require(result.returncode == 0, "ordinary final observation failed")
            return result.stdout.strip()

    try:
        def verify_pull(pull):
            return ordinary_pull_evidence(run, job, pull)

        pull, pages = remote_snapshot(root, run, job, invoke, validate_pull=verify_pull)
        evidence = verify_pull(pull)
        verify_ordinary_check(run, evidence, pages)
        require(verify_pull(_read_pull(root, run, job, invoke)) == evidence,
                "ordinary PR evidence changed during check readback")
        issue = json.loads(invoke(root, ["gh", "issue", "view", str(run["issue"]), "--repo",
                                        run["repository"], "--json", "number,state,url"]))
        evidence = verify_ordinary_issue(run, job, evidence, issue)
    except ConfirmedMismatch as exc:
        _contradiction(run, ORDINARY, exc)
        raise
    row = run["scenarios"][ORDINARY]
    row.update(evidence=evidence, verified={"local_gate": "PASS", "review": "PASS",
                                            "decision": "APPROVE", "merge": "confirmed"})
    require(evidence["issue_state"] == "CLOSED", "the nominated issue is not confirmed closed")
    row["result"] = "PASS"
