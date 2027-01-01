"""Deterministic state and evidence for the single-issue proof."""

import fcntl
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path


MODEL = "gpt-6.2-sol"
CHECK = "factory-required-check"
CHECK_APP = 15368
SHA = re.compile(r"[0-9a-f]{40}")
ALERT_AT = 10


class Blocked(Exception):
    def __init__(self, reason, *, nano_credits=None):
        super().__init__(reason)
        self.nano_credits = nano_credits


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def evidence_digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def usage_summary(invocations):
    known = [r["nano_credits"] for r in invocations
             if type(r.get("nano_credits")) is int and r["nano_credits"] >= 0]
    return {
        "status": ("unavailable" if not known else
                   "complete" if len(known) == len(invocations) and
                   all(r["status"] == "complete" for r in invocations) else "partial"),
        "nano_credits": sum(known) if known else None,
    }


def check_status(runs, head, name=CHECK, app_id=CHECK_APP):
    candidates = [r for r in runs if r.get("name") == name and
                  r.get("head_sha") == head and (r.get("app") or {}).get("id") == app_id]
    if len(candidates) != 1 or candidates[0].get("status") != "completed":
        return "UNKNOWN"
    return {"success": "PASS", "failure": "FAIL"}.get(candidates[0].get("conclusion"), "UNKNOWN")


def run_proof(jobs, remote, roles, issue_number, scenario, explicit_retry=False):
    from _safety_state import StateError, activation_held_off

    try:
        # First: the model probe and the roles launch models long before publish or merge could refuse. The
        # harness runs no controller command, so `job activate` is kept out until the attempt ends.
        with activation_held_off() as state:
            require(state == "inactive", "the proof harness is disabled after activation")
            return _attempt(jobs, remote, roles, issue_number, scenario, explicit_retry)
    except StateError as exc:
        raise Blocked(str(exc)) from None


def _attempt(jobs, remote, roles, issue_number, scenario, explicit_retry):
    require(type(issue_number) is int and issue_number > 0, "supply one positive issue number")
    require(scenario in {"failing-check", "success"} and explicit_retry == (scenario == "success"),
            "start with failing-check; success requires explicit retry")
    jobs = Path(jobs)
    jobs.mkdir(parents=True, exist_ok=True)
    with (jobs / ".single-issue.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Blocked("another single-issue proof is running") from exc
        return _run(jobs, remote, roles, issue_number, scenario, explicit_retry)


def _run(jobs, remote, roles, issue_number, scenario, retry):
    first = jobs / f"proof-{issue_number}-1" / "job.json"
    directory = jobs / f"proof-{issue_number}-{2 if retry else 1}"
    require(not directory.exists(), "attempt already started; no automatic reruns")
    previous = None
    if retry:
        require(first.is_file(), "explicit retry requires the recorded first attempt")
        previous = json.loads(first.read_text())
        require(previous["repository"] == remote.repository and previous["scenario"] == "failing-check"
                and previous["gate"] == "FAIL" and previous["result"] == "PASS",
                "first attempt must have a failed check and remain open and unmerged")
        first_pr = remote.pr(previous["pr"])
        require(first_pr["state"] == "open" and not first_pr["merged"]
                and first_pr["head"]["sha"] == previous["head"],
                "first PR is no longer open and unmerged at its verified failing head")

    issue = remote.issue(issue_number)
    require(issue["number"] == issue_number and issue["state"] == "open" and
            not issue.get("pull_request") and bool(issue.get("title", "").strip()) and
            bool((issue.get("body") or "").strip()), "supplied issue is not eligible")
    roles.preflight()

    directory.mkdir()
    prior_count = len(previous["invocations"]) if previous else 0
    job = {
        "id": directory.name, "pipeline": "single-issue", "repository": remote.repository,
        "title": issue["title"], "issue": issue_number, "issue_url": issue["html_url"],
        "pr": None, "pr_url": None, "head": None, "scenario": scenario, "round": 0,
        "gate": None, "reviews": {}, "merge": "not attempted", "blocker": None,
        "started": timestamp(), "ended": None, "invocations": [], "result": "UNKNOWN",
    }

    def persist(stage=None):
        if stage:
            job["stage"] = stage
        job["updated"] = timestamp()
        job["usage"] = usage_summary(job["invocations"])
        job["invocation_count"] = prior_count + len(job["invocations"])
        job["usage_advisory"] = job["invocation_count"] >= ALERT_AT
        write_json(directory / "job.json", job)

    def role(name, inputs):
        invocation = {"id": str(uuid.uuid4()), "role": name, "model": MODEL, "status": "started"}
        job["invocations"].append(invocation)
        if prior_count + len(job["invocations"]) == ALERT_AT:
            print(f"Advisory: {ALERT_AT} factory invocations started (not a spend cap).")
        persist()
        try:
            output, usage = roles.invoke(name, invocation["id"], inputs, directory)
            invocation["nano_credits"] = usage
            invocation["status"] = "complete"
            return output
        except Blocked as exc:
            invocation["nano_credits"] = exc.nano_credits
            invocation["status"] = "failed"
            raise
        except (OSError, KeyError, ValueError):
            invocation["status"] = "failed"
            raise
        finally:
            persist()

    def block(reason, result="UNKNOWN"):
        job.update(blocker=reason, ended=timestamp(), result=result)
        persist("needs-human")
        return job

    def current_pr():
        pr = remote.pr(job["pr"])
        require(pr["head"]["sha"] == job["head"], "PR head changed; check and review evidence are stale")
        require(pr["state"] == "open" and not pr["merged"], "PR is not open and unmerged")
        require(pr["base"]["ref"] == "main" and pr["base"]["repo"]["full_name"] == remote.repository
                and pr["head"]["repo"]["full_name"] == remote.repository and not pr["draft"],
                "PR is no longer ready against the approved repository and base")
        return pr

    issue_input = {"number": issue_number, "title": issue["title"], "body": issue["body"]}
    persist("spec")
    try:
        spec = role("spec", {"issue": issue_input})
        require(bool(spec.strip()), "empty specification")
        (directory / "spec.md").write_text(spec.strip() + "\n")
        persist("build")
        build = role("build", {"spec": spec})
        require(bool(build.strip()) and len(build.encode()) <= 8192, "invalid synthetic build output")
        (directory / "build.md").write_text("STATUS: READY\n\n" + build.strip() + "\n")

        pr, head, diff = remote.publish(directory.name, issue_number, build, fail=not retry)
        require(SHA.fullmatch(head), "invalid pushed head SHA")
        job.update(pr=pr["number"], pr_url=pr["html_url"], head=head, round=1,
                   agents={"reviewers": {"code": MODEL}})
        persist("gate")
        require(not previous or previous["pr"] != job["pr"] and previous["head"] != head,
                "explicit retry did not get a fresh PR and head")
        current_pr()
        round_dir = directory / "round-1"
        round_dir.mkdir()
        status = check_status(remote.checks(head), head)
        job["gate"] = status
        (round_dir / "checks.md").write_text(f"GATE: {status}\nCOMMIT: {head}\n")
        persist()
        if status != "PASS":
            current_pr()
            return block(f"{CHECK} {'failed' if status == 'FAIL' else 'was not verified'}",
                         "PASS" if status == "FAIL" and not retry else status)
        require(retry, "first attempt unexpectedly passed; merge is blocked")

        persist("review")
        inputs = {"issue": issue_input, "spec": spec,
                  "build": (directory / "build.md").read_text(), "head": head, "diff": diff}
        verdict = role("review", inputs).strip()
        invocation = job["invocations"][-1]
        require(verdict in {"PASS", "CHANGES"}, "invalid independent review verdict")
        review = {"id": invocation["id"], "head": head, "inputs": sorted(inputs), "verdict": verdict}
        write_json(round_dir / "review.json", review)
        (round_dir / "review-code.md").write_text(f"VERDICT: {verdict}\nCOMMIT: {head}\n")
        job["reviews"] = {"code": verdict}
        persist()
        require(verdict == "PASS", "independent review requested changes")
        require(check_status(remote.checks(head), head) == "PASS", "required check is no longer passing")
        first_pr = remote.pr(previous["pr"])
        require(first_pr["state"] == "open" and not first_pr["merged"]
                and first_pr["head"]["sha"] == previous["head"],
                "first PR is no longer open and unmerged at its verified failing head")
        remote.require_merge_policy()
        current_pr()
        persist("merging")
        job["merge"] = "unconfirmed"
        persist()
        remote.merge(job["pr"], head)
        result = remote.pr(job["pr"])
        require(result["merged"] is True and result["head"]["sha"] == head
                and result["base"]["ref"] == "main"
                and result["base"]["repo"]["full_name"] == remote.repository,
                "GitHub did not confirm the intended merge")
        job["merge"] = "confirmed"
        persist()
        require(remote.pr(previous["pr"])["merged"] is False, "first PR was also merged")
        job.update(result="PASS", ended=timestamp())
        persist("merged")
        return job
    except Blocked as exc:
        return block(str(exc), "FAIL" if job["gate"] == "PASS" and
                     (not retry or job["reviews"].get("code") == "CHANGES") else "UNKNOWN")
    except (OSError, KeyError, ValueError) as exc:
        return block(f"proof cannot verify the current stage: {exc}")
