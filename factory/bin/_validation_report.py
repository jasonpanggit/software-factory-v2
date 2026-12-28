"""Private report projection and verdicts for a nominated validation run."""

import os
import re
from contextlib import contextmanager
from pathlib import Path

from _nominated_usage import role_incomplete
from _nominated_validation import FIRST, ORDINARY_STEPS, RETRY
from _proof import evidence_digest
from _validation_state import (DIR_FLAGS, HOOK_MODES, ORDINARY, RUN_ID, ValidationError, open_directory,
                               read_regular, require, write_private)

JOB_ID = re.compile(r"[0-9]{3,}-[a-z0-9-]{1,160}")
HEAD = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")
CHECK_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9 _./:()-]{0,127}")
SCENARIOS = ("failing-check", "success")
CHECKPOINTS = {"first": ("failing-check", "verify-failure"),
               "final": ("success", "verify-success")}
VERDICTS = ("FAIL", "SKIP", "UNKNOWN", "PASS")
PARKED = "The required GitHub check failed; explicit retry is required."
OPS = frozenset((*FIRST, *RETRY, *ORDINARY_STEPS))
MAX_REPORT_BYTES = 32768
MAX_SCREENSHOT_BYTES = 2 * 1024 * 1024


def matches(pattern, value):
    return isinstance(value, str) and len(value) <= 256 and bool(pattern.fullmatch(value))


def positive(value):
    return type(value) is int and 0 < value <= 2**53 - 1


def _verdict(value):
    return value if value in VERDICTS else "UNKNOWN"


def rollup_verdict(*values):
    values = [_verdict(value) for value in values]
    return next((state for state in VERDICTS if state in values), "UNKNOWN")


def scenarios_for(run):
    return (ORDINARY,) if run.get("mode") == ORDINARY else SCENARIOS


def checkpoints_for(run):
    return {"final": (ORDINARY, "verify-ordinary")} if run.get("mode") == ORDINARY else CHECKPOINTS


def expected_cards(run, which):
    """Bind visible values to verified scenario facts, not to the UI input."""
    if not matches(REPO, run.get("repository")) or not positive(run.get("issue")):
        return None
    names = scenarios_for(run)
    if which != "final":
        names = names[:1]
    cards = []
    for name in names:
        scenario = run["scenarios"][name]
        proof = scenario.get("evidence") or {}
        extra = scenario.get("verified") or {}
        job, pr, head = proof.get("job"), proof.get("pr"), proof.get("head")
        first = name == "failing-check"
        if (scenario.get("result") != "PASS" or job != scenario.get("job")
                or not matches(JOB_ID, job) or not positive(pr) or not matches(HEAD, head)
                or proof.get("check") != run["check"]
                or proof.get("remote_check") != ("FAIL" if first else "PASS")
                or proof.get("pr_state") != ("OPEN" if first else "MERGED")
                or extra.get("local_gate") != "PASS"):
            return None
        if not first and (extra.get("review") != "PASS" or extra.get("decision") != "APPROVE"
                          or extra.get("merge") != "confirmed"):
            return None
        if name == "success" and (
                extra.get("first_unchanged") != run["scenarios"]["failing-check"]["evidence"]
                or job == cards[0]["job"] or pr == cards[0]["pr"] or head == cards[0]["head"]):
            return None
        if name == ORDINARY and proof.get("issue_state") != "CLOSED":
            return None
        repo_url = f"https://github.com/{run['repository']}"
        cards.append({
            "job": job, "pr": pr, "head": head,
            "issue_url": f"{repo_url}/issues/{run['issue']}",
            "pr_url": f"{repo_url}/pull/{pr}",
            "column": "Needs human" if first else "Done",
            "stage": "needs-human" if first else "merged",
            "check": "PASS", "github": proof["remote_check"],
            "review": "pending" if first else "PASS",
            "merge": "not attempted" if first else "confirmed",
            "publication": "confirmed", "blocker": PARKED if first else "",
            **({"issue_state": proof["issue_state"]} if name == ORDINARY else {}),
        })
    return cards


def checkpoint_action(run, which, record):
    if not isinstance(record, dict) or (record.get("run_id"), record.get("checkpoint")) != (
            run["id"], which):
        return None
    sequence = record.get("sequence")
    history = run["history"]
    if not positive(sequence) or sequence > len(history):
        return None
    item = history[sequence - 1]
    checkpoint = checkpoints_for(run).get(which)
    if checkpoint is None:
        return None
    scenario, operation = checkpoint
    if (item.get("id"), item.get("run"), item.get("operation"), item.get("scenario"),
            item.get("outcome")) != (record.get("action_id"), run["id"], operation, scenario,
                                     "confirmed") or not matches(RUN_ID, record.get("action_id")):
        return None
    if any(item.get(key) != run.get(key) for key in ("repository", "issue", "check")):
        return None
    return item


def checkpoint_verdict(run, which):
    if run["version"] not in (2, 3):
        return "UNKNOWN"
    record = run["presentation"]["checkpoints"].get(which)
    if not checkpoint_action(run, which, record) or record.get("state") != "recorded":
        return "UNKNOWN"
    if which == "first":
        steps = (*run["history"], run.get("active") or {}, run.get("pending") or {})
        for step in steps:
            if step.get("operation") == "retry":
                bound = (step.get("context") or {}).get("first_checkpoint") or {}
                if bound.get("digest") != evidence_digest(record):
                    return "UNKNOWN"
    elif run.get("mode") != ORDINARY:
        first = run["presentation"]["checkpoints"].get("first")
        if not checkpoint_action(run, "first", first) or first.get("state") != "recorded":
            return "UNKNOWN"
        retries = [item for item in run["history"][first["sequence"]:record["sequence"] - 1]
                   if item.get("operation") == "retry" and item.get("outcome") == "confirmed"]
        if len(retries) != 1 or (retries[0].get("context") or {}).get(
                "first_checkpoint", {}).get("digest") != evidence_digest(first):
            return "UNKNOWN"
    result = _verdict(record.get("result"))
    if result == "PASS":
        expected = expected_cards(run, which)
        observed = {"report": True, "cards": expected}
        if run.get("mode") == ORDINARY and (run.get("grant") or {}).get("hook_mode") in HOOK_MODES:
            observed["local_risk_disclosure"] = True
        if (not expected or record.get("expected") != expected
                or not matches(re.compile(r"[0-9a-f]{64}"), record.get("dashboard_digest"))
                or record.get("observed") != observed
                or ("local_risk_disclosure" in observed
                    and ((record.get("observed") or {}).get("local_risk_disclosure") is not True
                         or (record.get("observed") or {}).get("report") is not True))):
            return "UNKNOWN"
    if result == "FAIL" and (not expected_cards(run, which)
                             or record.get("expected") != expected_cards(run, which)
                             or not isinstance(record.get("observed"), dict)):
        return "UNKNOWN"
    return result


def verdicts(run):
    checkpoints = {which: checkpoint_verdict(run, which) for which in checkpoints_for(run)}
    dashboard = rollup_verdict(*checkpoints.values())
    overall = rollup_verdict(*(run["scenarios"][name].get("result") for name in scenarios_for(run)),
                             dashboard)
    return checkpoints, dashboard, overall


def _field(value, allowed, default="unverified"):
    return value if value in allowed else default


def render_report(run):
    """Use only bounded, allowlisted facts from the private run and fixed text."""
    require(matches(RUN_ID, run.get("id")), "invalid validation report identity")
    checkpoints, dashboard, overall = verdicts(run)
    status = _field(run.get("status"), ("PAUSED", "RUNNING", "BLOCKED", "COMPLETE", "CANCELLED"),
                    "unavailable")
    lines = [f"# Validation run {run['id']}", "",
             f"Operation status: **{status}** | Overall verdict: **{overall}**", ""]
    action = run.get("active") or run.get("pending") or {}
    if action.get("operation") in OPS:
        lines.append(f"Current operation: `{action['operation']}`")
    if status in {"BLOCKED", "CANCELLED"} or run.get("blocker"):
        summaries = {
            "verified-contradiction": "Verified evidence contradicted the intended outcome.",
            "pre-dispatch-refused": "The action did not start; inspect the private run for the reason.",
            "intake-unpublished": "Intake was not published. A fresh nomination is required.",
            "intake-cancelled": "Intake was cancelled before later work began.",
        }
        code = str((run.get("presentation") or {}).get("blocker_code"))
        lines.append("Blocker: " + summaries.get(code, "Operation blocked; inspect the private run for the reason."))
    if (run.get("merge_recovery") or {}).get("result") == "merge-verified-on-github":
        lines.append("Merge verified on GitHub after interruption; request attribution is unknown.")
    ordinary = run.get("mode") == ORDINARY
    if ordinary and (run.get("grant") or {}).get("hook_mode") in HOOK_MODES:
        lines.extend(["", "## Local-risk limitations", "",
                      "- Each role approval covers its separately reserved ACP session and model-role launch.",
                      "- Hook and local-process effects are uncontained: credentials and data may be accessed "
                      "or transmitted and commands may run.",
                      "- The separate reviewer is not proven uninfluenced by hook context.",
                      "- Input pins cover observed files only. Worktree checks do not constrain hooks, "
                      "ignored files, concurrent changes, or effects elsewhere."])
    titles = {ORDINARY: "Ordinary nominated attempt", "failing-check": "Intentional failing check",
              "success": "Fresh retry"}
    for name in scenarios_for(run):
        row = run["scenarios"][name]
        proof, extra = row.get("evidence") or {}, row.get("verified") or {}
        if name == ORDINARY:
            proof = {**(row.get("observed") or {}), **proof}
            if proof.get("local_gate") == "FAIL":
                extra = {**extra, "local_gate": "FAIL"}
        job_id = proof.get("job", row.get("job"))
        job = job_id if matches(JOB_ID, job_id) else "unverified"
        pr = proof["pr"] if positive(proof.get("pr")) else "unverified"
        repo = run["repository"] if matches(REPO, run.get("repository")) else "repository unverified"
        head = proof["head"] if matches(HEAD, proof.get("head")) else "unverified"
        base = proof["base"] if matches(HEAD, proof.get("base")) else "unverified"
        remote = _field(proof.get("remote_check"), ("PASS", "FAIL"))
        state = _field(proof.get("pr_state"), ("OPEN", "MERGED", "CLOSED"))
        check = proof.get("check") or {}
        check_name = check["name"] if matches(CHECK_NAME, check.get("name")) else "unverified"
        app = check["app_id"] if positive(check.get("app_id")) else "unverified"
        lines.extend(["", f"## {titles[name]}: {_verdict(row.get('result'))}", "",
                      f"- Job `{job}`; {repo} PR `{pr}` ({state})",
                      f"- Head `{head}`; base `{base}`",
                      f"- Required check `{check_name}` (app `{app}`): {remote}",
                      f"- Local check: {_field(extra.get('local_gate'), ('PASS', 'FAIL'))}; "
                      f"review: {_field(extra.get('review'), ('PASS', 'CHANGES'))}; "
                      f"decision: {_field(extra.get('decision'), ('APPROVE', 'ESCALATE'))}; "
                      f"merge: {_field(extra.get('merge'), ('confirmed', 'not attempted'))}"])
        if name == ORDINARY:
            intake = proof.get("intake") or {}
            if intake.get("source") == "maintainer":
                lines.append("- Intake: maintainer acceptance at nomination (no model intake). "
                             f"Later effect: {_field(intake.get('state'), ('not-started', 'started', 'cancelled'))}.")
            if intake.get("recovery") in ("published", "unpublished"):
                lines.append(f"- Local intake recovery: {intake['recovery']}; no replay.")
            lines.append(f"- Issue `{run['issue'] if positive(run.get('issue')) else 'unverified'}`: "
                         f"{_field(proof.get('issue_state'), ('OPEN', 'CLOSED'))}; "
                         f"publication: {_field(proof.get('publication'), ('not-started', 'uncertain', 'confirmed'))}; "
                         f"local publication state: {_field(proof.get('publication_state'), ('absent', 'not-started', 'push-started', 'pr-started', 'confirmed'))}.")
            if proof.get("merge_state") in ("ready-started", "started"):
                lines.append("- Merge outcome: UNKNOWN (operation started without confirmation).")
        if name == "failing-check" and (remote, state) == ("FAIL", "OPEN"):
            lines.append(f"- Blocker: {PARKED} The first PR is unmerged.")
        if name == "success" and extra.get("first_unchanged") == run["scenarios"]["failing-check"].get(
                "evidence") and extra.get("first_unchanged"):
            lines.append("- First PR rechecked: still open and unmerged at the same failing head.")
        contrary = row.get("contradiction") or {}
        if contrary and positive(contrary.get("pr")) and matches(HEAD, contrary.get("head")):
            check_state = _field(contrary.get("remote_check"), ("PASS", "FAIL"))
            pull_state = _field(contrary.get("pr_state"), ("OPEN", "CLOSED", "MERGED"))
            lines.append(f"- Contrary evidence: PR `{contrary['pr']}` at `{contrary['head']}`; "
                         f"PR state {pull_state}, required check {check_state}.")

    presentation = run.get("presentation") or {}
    lines.extend(["", f"## Dashboard: {dashboard}", ""])
    for which, result in checkpoints.items():
        record = presentation.get("checkpoints", {}).get(which) or {}
        heading = "Ordinary outcome" if ordinary else "Before retry" if which == "first" else "After retry"
        warning = (" (screenshot unavailable)" if record.get("warning") == "screenshot-unavailable"
                   else "")
        lines.append(f"- {heading}: {result}{warning}")

    usage = presentation.get("usage") or {}
    credits, count = usage.get("nano_credits"), usage.get("invocation_count")
    availability = _field(usage.get("status"), ("complete", "partial", "unavailable"),
                          "unavailable")
    count_partial = role_incomplete(run) or usage.get("invocation_count_status") != "complete"
    if type(credits) is not int or credits < 0:
        availability, credits = "unavailable", "unavailable"
    elif count_partial and availability == "complete":
        availability = "partial"
    if availability == "unavailable":
        credits = "unavailable"
    starts = ("unavailable" if type(count) is not int or count < 0 else
              f"{count} (partial lower bound)" if count_partial else str(count))
    lines.extend(["", "## Usage (last recorded)", "",
                  f"- Invocation starts: {starts}",
                  f"- CLI-reported nano-credits, not an invoice: {credits} ({availability})"])
    if run["version"] == 3:
        authority = [item.get("authority") or {} for item in
                     (*run["history"], run.get("active") or {})]
        limit = 5 if ordinary else 8
        lines.extend([f"- At most {limit} role starts; a single invocation can exceed the usage threshold.",
                      "", "## Scoped authority", "",
                      f"- Grant slots consumed: {sum('grant' in item for item in authority)}",
                      f"- Human receipts consumed: {sum('human' in item for item in authority)}",
                      f"- Derived skips: {sum(item.get('outcome') == 'skipped' for item in run['history'])}"])
    else:
        lines.append("- 10 starts is an advisory, not a spend cap.")
    return "\n".join(lines) + "\n"


@contextmanager
def _artifact_directory(path, run, *, create):
    require(run["version"] in (2, 3) and matches(RUN_ID, run.get("id")),
            "legacy or invalid validation artifact identity")
    name = f"validation-{run['id']}"
    with open_directory(Path(path).parent) as parent:
        if create:
            try:
                os.mkdir(name, mode=0o700, dir_fd=parent)
            except FileExistsError:
                pass
            else:
                os.fsync(parent)
        fd = os.open(name, DIR_FLAGS, dir_fd=parent)
        try:
            metadata = os.fstat(fd)
            require(metadata.st_uid == os.getuid() and metadata.st_mode & 0o077 == 0,
                    "validation artifact directory must be owner-only")
            yield fd, Path(path).absolute().parent / name
        finally:
            os.close(fd)


def refresh_report(path, run):
    content = render_report(run).encode()
    require(len(content) <= MAX_REPORT_BYTES, "validation report is too large")
    with _artifact_directory(path, run, create=True) as (fd, folder):
        write_private(fd, "report.md", content)
        return folder / "report.md"


def report_status(path, run):
    if run["version"] == 1:
        return "legacy", None
    try:
        with _artifact_directory(path, run, create=False) as (fd, folder):
            stored = read_regular(fd, "report.md", MAX_REPORT_BYTES, private=True)
            if stored == render_report(run).encode():
                return "current", str(folder / "report.md")
    except FileNotFoundError:
        return "missing", None
    except (OSError, ValidationError):
        return "stale", None
    return "stale", None


def persist_screenshot(path, run, checkpoint, png):
    count, action = checkpoint.get("observation_attempts"), checkpoint.get("action_id")
    which = checkpoint.get("checkpoint")
    require(which in CHECKPOINTS and matches(RUN_ID, action) and type(count) is int
            and count in (1, 2), "invalid screenshot identity")
    require(isinstance(png, bytes) and png.startswith(b"\x89PNG\r\n\x1a\n")
            and len(png) <= MAX_SCREENSHOT_BYTES, "invalid browser screenshot")
    name = f"{which}-{action}-{count}.png"
    with _artifact_directory(path, run, create=True) as (fd, _):
        write_private(fd, name, png, replace=False)
    return name
