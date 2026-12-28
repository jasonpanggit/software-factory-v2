"""Evidence predicates for supervised nominated-code validation."""

import hashlib
import re

from _proof import check_status, evidence_digest
from _validation_state import ORDINARY, ValidationError, matching_model_binding, require


class ConfirmedMismatch(ValidationError):
    def __init__(self, message, evidence):
        super().__init__(message)
        self.evidence = evidence


def _check_runs(pages):
    require(isinstance(pages, list) and pages and all(isinstance(page, dict) for page in pages),
            "required check evidence is unavailable")
    runs = []
    for page in pages:
        require(isinstance(page.get("check_runs"), list), "required check evidence is invalid")
        runs.extend(page["check_runs"])
    require(all(type(page.get("total_count")) is int and page["total_count"] == len(runs)
                for page in pages), "required check evidence is incomplete")
    require(all(isinstance(item, dict) and (item.get("app") is None
                or isinstance(item["app"], dict)) for item in runs),
            "required check evidence is invalid")
    return runs


def sample_check_pages(pages, head, check):
    """Distinguish a delayed exact check from conflicting or unusable evidence."""
    reported = _check_runs(pages)
    require(all(isinstance(item.get("name"), str) and item["name"] for item in reported),
            "required check evidence contains an invalid name")
    runs = [item for item in reported if item["name"] == check["name"]]
    require(len(runs) <= 1, "duplicate required checks")
    if not runs:
        return "PENDING"
    item = runs[0]
    require(item.get("head_sha") == head
            and (item.get("app") or {}).get("id") == check["app_id"],
            "required check has the wrong head or app")
    status, conclusion = item.get("status"), item.get("conclusion")
    if status in ("queued", "in_progress", "requested", "waiting", "pending") and conclusion is None:
        return "PENDING"
    require(status == "completed" and conclusion in ("success", "failure"),
            "required check status or conclusion is not supported")
    return "PASS" if conclusion == "success" else "FAIL"


def check_pages(pages, head, check, expected):
    runs = _check_runs(pages)
    actual = check_status(runs, head, check["name"], check["app_id"])
    if actual in {"PASS", "FAIL"} and actual != expected:
        raise ConfirmedMismatch("the exact-head required check completed with the opposite result",
                                {"remote_check": actual})
    require(actual == expected, f"the exact-head required check is not confirmed {expected.lower()}")


def verify_failed_attempt(run, job, pull, pages, remote_base):
    """Confirm an open first PR and its uniquely identified failing head check."""
    candidate = job.get("candidate") or {}
    head, base = candidate.get("head"), candidate.get("base")
    require(isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}", head)
            and isinstance(base, str) and re.fullmatch(r"[0-9a-f]{40}", base),
            "candidate commit identities are missing")
    require(not job.get("retry_of") and candidate.get("publication") == "confirmed"
            and type(job.get("pr")) is int,
            "first candidate publication is not confirmed")
    require(isinstance(pull, dict) and pull.get("number") == job["pr"]
            and pull.get("headRefOid") == head
            and pull.get("headRefName") == job.get("branch")
            and pull.get("baseRefName") == run["base"]
            and pull.get("isCrossRepository") is False,
            "first PR is not open at the approved head and base")
    require(remote_base == base, "base changed after the first candidate")
    evidence = {"job": job["id"], "pr": job["pr"], "head": head, "base": base,
                "check": dict(run["check"]), "pr_state": pull.get("state")}
    if pull.get("state") in ("CLOSED", "MERGED"):
        raise ConfirmedMismatch("the exact first PR is no longer open and unmerged", evidence)
    require(pull.get("state") == "OPEN", "first PR is not open at the approved head and base")
    try:
        check_pages(pages, head, run["check"], "FAIL")
    except ConfirmedMismatch as exc:
        raise ConfirmedMismatch(str(exc), {**evidence, **exc.evidence}) from exc
    return {**evidence, "remote_check": "FAIL"}


def verify_successful_attempt(run, job, pull, pages, first_job, first_pull, first_pages,
                              current_files, reports):
    """Confirm a merged fresh retry using the guarded merge and unchanged evidence."""
    recorded = run["scenarios"]["failing-check"].get("evidence")
    try:
        first = verify_failed_attempt(run, first_job, first_pull, first_pages,
                                      (first_job.get("candidate") or {}).get("base"))
    except ConfirmedMismatch as exc:
        keys = ("job", "pr", "head", "base", "check")
        require(isinstance(recorded, dict)
                and all(exc.evidence[key] == recorded.get(key) for key in keys),
                "first attempt no longer matches its verified identity")
        raise
    require(first == recorded, "first attempt no longer matches its verified evidence")
    candidate = job.get("candidate") or {}
    head = candidate.get("head")
    require(job.get("retry_of") == first_job["id"] and job.get("id") != first_job["id"]
            and job.get("pr") != first_job["pr"] and job.get("branch") != first_job["branch"]
            and isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}", head)
            and head != first["head"] and candidate.get("publication") == "confirmed"
            and candidate.get("merge") == "confirmed" and job.get("stage") == "merged"
            and job.get("remote_gate") == "PASS",
            "fresh retry merge evidence is missing")
    require(isinstance(pull, dict) and pull.get("number") == job["pr"]
            and pull.get("headRefOid") == head
            and pull.get("headRefName") == job["branch"] and pull.get("baseRefName") == run["base"]
            and pull.get("isCrossRepository") is False,
            "GitHub did not confirm the intended retry merge")
    evidence = {"job": job["id"], "pr": job["pr"], "head": head,
                "base": candidate.get("base"), "check": dict(run["check"]),
                "pr_state": pull.get("state"), "first_pr": first["pr"]}
    if pull.get("state") in ("OPEN", "CLOSED"):
        raise ConfirmedMismatch("the exact retry PR is not merged", evidence)
    require(pull.get("state") == "MERGED", "GitHub did not confirm the intended retry merge")
    try:
        check_pages(pages, head, run["check"], "PASS")
    except ConfirmedMismatch as exc:
        raise ConfirmedMismatch(str(exc), {**evidence, **exc.evidence}) from exc
    merges = [item for item in run["history"] if item.get("scenario") == "success"
              and item.get("operation") == "merge" and item.get("outcome") == "confirmed"]
    require(len(merges) == 1, "confirmed operator-authorized merge history is missing")
    recovery = run.get("merge_recovery")
    if recovery is not None:
        require(recovery.get("action_id") == merges[0]["id"]
                and recovery.get("action_digest") == merges[0]["digest"], "merge recovery action changed")
        if recovery.get("result") == "merge-verified-on-github":
            saved = run.get("merge_readback") or {}
            receipt = saved.get("receipt")
            require(isinstance(receipt, dict) and saved.get("action") == merges[0]["digest"]
                    and receipt.get("request_attribution") == merges[0].get("request_attribution") == "unknown"
                    and saved.get("digest") == candidate.get("merge_readback") == evidence_digest(receipt)
                    and isinstance(pull.get("mergeCommit"), dict)
                    and pull["mergeCommit"].get("oid") == receipt.get("commit"),
                    "merge read-back no longer matches GitHub or the saved job")
            evidence["request_attribution"] = "unknown"
        else:
            require(recovery.get("result") == "merge-acknowledged"
                    and isinstance(recovery.get("acknowledgement"), str)
                    and recovery["acknowledgement"] == candidate.get("merge_acknowledgement"),
                    "merge recovery acknowledgement changed")
    verify_merge_artifacts(run, job, merges[0], current_files, reports)
    return {**evidence, "remote_check": "PASS"}


def verify_merge_artifacts(run, job, merge, current_files, reports):
    head = job["candidate"]["head"]
    ordinary = run.get("mode") == ORDINARY
    label = "ordinary" if ordinary else "retry"
    scenario = ORDINARY if ordinary else "success"
    approved = merge.get("context") or {}
    require(approved.get("job") == job["id"] and approved.get("head") == head
            and approved.get("git_head") == head and approved.get("git_base") == job["candidate"].get("base"),
            f"merge authorization is not bound to the {label} head and base")
    before = approved.get("job_evidence")
    require(isinstance(before, dict) and isinstance(current_files, dict),
            "merge evidence fingerprints are unavailable")
    evidence_before = {key: value for key, value in before.items() if key != "job.json"}
    evidence_now = {key: value for key, value in current_files.items() if key != "job.json"}
    round_number = job.get("round")
    require(type(round_number) is int and round_number > 0
            and all(name in evidence_before for name in
                    ("decision.md", f"round-{round_number}/checks.md",
                     f"round-{round_number}/review-code.md"))
            and evidence_before == evidence_now,
            "gate, review or decision evidence changed after merge approval")
    invocation_ids = []
    for role in ("builder", "reviewer-code", "approver"):
        records = [item for item in run["history"] if item.get("scenario") == scenario
                   and item.get("operation") == role and item.get("outcome") == "confirmed"
                   and matching_model_binding(run, item)
                   and (item.get("context") or {}).get("job") == job["id"]
                   and (not ordinary or item.get("authority") == {"human": item.get("id")})]
        require(len(records) == 1, f"separate {role} invocation evidence is missing")
        require(isinstance(records[0].get("id"), str), f"{role} invocation identity is missing")
        invocation_ids.append(records[0]["id"])
        if role != "builder":
            require(records[0]["context"].get("head") == head,
                    f"{role} invocation was not bound to the {label} head")
    require(len(set(invocation_ids)) == len(invocation_ids),
            "builder, reviewer and approver invocations are not distinct")
    require(isinstance(reports, dict), "exact-head reports are unavailable")
    for name, verdict in (("decision.md", "APPROVE"),
                          (f"round-{round_number}/checks.md", "GATE: PASS"),
                          (f"round-{round_number}/review-code.md", "VERDICT: PASS")):
        content = reports.get(name)
        require(isinstance(content, str), f"{name} is unavailable")
        require(hashlib.sha256(content.encode()).hexdigest() == evidence_now[name]
                and report_at_head(content, verdict, head),
                f"{name} is missing, changed or not for the merged head")


def report_at_head(content, verdict, head):
    lines = content.splitlines()
    if not lines or lines[0].strip() != verdict or not head:
        return False
    commits = []
    for line in lines[1:]:
        if not line.strip():
            break
        key, _, value = line.partition(":")
        if key.strip().upper() == "COMMIT":
            commits.append(value.strip())
    return commits == [head]


def ordinary_pull_evidence(run, job, pull):
    candidate = job["candidate"]
    head = candidate["head"]
    require(isinstance(pull, dict) and type(pull.get("number")) is int
            and pull["number"] == job["pr"] and pull.get("headRefOid") == head
            and pull.get("headRefName") == job["branch"] and pull.get("baseRefName") == run["base"]
            and pull.get("isCrossRepository") is False,
            "GitHub did not confirm the intended ordinary PR")
    evidence = {"job": job["id"], "pr": job["pr"], "head": head, "base": candidate["base"],
                "check": dict(run["check"]), "pr_state": pull.get("state")}
    if pull.get("state") in {"OPEN", "CLOSED"}:
        raise ConfirmedMismatch("the exact ordinary PR is not merged", evidence)
    merge_commit = pull.get("mergeCommit") or {}
    require(pull.get("state") == "MERGED" and isinstance(merge_commit, dict)
            and isinstance(merge_commit.get("oid"), str)
            and re.fullmatch(r"[a-f0-9]{40}", merge_commit["oid"])
            and merge_commit["oid"] not in {head, candidate["base"]},
            "the ordinary merge commit is unconfirmed")
    return {**evidence, "merge_commit": merge_commit["oid"], "publication": "confirmed"}


def verify_ordinary_check(run, evidence, pages):
    check = sample_check_pages(pages, evidence["head"], run["check"])
    if check == "FAIL":
        raise ConfirmedMismatch("the ordinary check completed with a failure",
                                {**evidence, "remote_check": "FAIL"})
    require(check == "PASS", "the ordinary check is not confirmed passing")


def verify_ordinary_issue(run, job, evidence, issue):
    require(isinstance(issue, dict) and type(issue.get("number")) is int
            and issue["number"] == run["issue"] and issue.get("url") == job["issue_url"]
            and issue.get("state") in {"OPEN", "CLOSED"},
            "the ordinary issue outcome is unavailable or mismatched")
    return {**evidence, "remote_check": "PASS", "issue_state": issue["state"]}
