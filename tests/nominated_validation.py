#!/usr/bin/env python3
"""Nominated real-code validation; every effect requires matching authority.

The state file must be outside the nominated checkout. `prepare` prints the
next action and `resume` consumes a matching operator-provided JSON response.
With an exact Gate B receipt, `drive` continues only within its one-run grant.
An interrupted or uncertain action stops for manual inspection.
"""

import argparse
import json
import os
import stat
import sys
import threading
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "factory" / "bin"
sys.path.insert(0, str(BIN))
from _config import load_config, nominated_policy
from _dashboard_proof import serve_snapshot
from _intake_admission import staged_run
from _nominated_executor import perform
from _nominated_grant import PROTECTED, attach_scope, claim_scope
from _nominated_runner import cancel_admission, drive, execute, prepare, recover_admission
from _nominated_usage import report_usage
from _nominated_validation import ORDINARY_APPROVALS, ROLES, WRITE_FLAG
from _validation_report import checkpoint_action, checkpoints_for, refresh_report, report_status, verdicts
from _validation_state import ACCEPTED_HOOKS, ORDINARY, ValidationError, new_run, read_run, require, save_run

REPORT_WRITE_ERROR = "Report write failed; use local prepare to repair without replay."


def create(path, checkout, repository, operator, issue, *, report_error=None,
           grant_path=None, receipt_path=None, risk_path=None, mode=None):
    try:
        checkout = checkout.resolve(strict=True)
    except OSError as exc:
        raise ValidationError("validation checkout is unavailable") from exc
    require(checkout.is_dir(), "validation checkout is not a directory")
    require(path.parent.is_dir() and not path.parent.is_symlink(),
            "state directory must already exist and not be a symlink")
    require(not path.resolve().is_relative_to(checkout), "state file must be outside the checkout")
    try:
        config = load_config(checkout / "factory")
        policy = nominated_policy(config) if "nominated_models" in config else config.get("single_issue_model")
    except (OSError, ValueError) as exc:
        raise ValidationError("factory configuration is unavailable or invalid") from exc
    require(mode != ORDINARY or (grant_path is not None and receipt_path is not None),
            "ordinary validation requires a grant and a Gate B receipt")
    mode_arg = {} if mode is None else {"mode": mode}
    run = new_run(repository, operator, issue, policy,
                  config.get("base_branch"), config.get("single_issue_check"), **mode_arg)
    run["checkout"] = str(checkout)
    require((grant_path is None) == (receipt_path is None), "grant and Gate B receipt are both required")
    if grant_path is not None:
        attach_scope(path, run, grant_path, receipt_path, risk_path)
        require(mode != ORDINARY or staged_run(run),
                "new ordinary runs require an exact maintainer intake grant; older runs are read-only")
        claim_scope(path, run)
    else:
        require(risk_path is None, "local-risk receipt requires a scoped grant")
    try:
        save_run(path, run, replace=False)
    except OSError as exc:
        raise ValidationError("state could not be created; inspect before retrying") from exc
    try:
        refresh_report(path, run)
    except (OSError, ValidationError) as exc:
        if report_error is None:
            raise ValidationError(REPORT_WRITE_ERROR) from exc
        report_error()
    return run


def required_fields(operation):
    if operation in ROLES:
        return ["model_calls", WRITE_FLAG[operation]]
    return {
        "runner-before": ["runner_checks", "blocked_checks_only"],
        "runner-after": ["runner_checks", "blocked_checks_only"],
        "candidate": ["candidate"], "inject-marker": ["fixture_failure"],
        "publish": ["publish"], "retry": ["retry"], "merge": ["ready", "merge"],
    }.get(operation, [])


def envelope(root, run, *, path=None, report_failed=False):
    pending = run.get("pending")
    _, dashboard, overall = verdicts(run)
    state, report = report_status(path, run) if path is not None else ("missing", None)
    if report_failed and state != "current":
        state = "write-error"
    ordinary = run.get("mode") == ORDINARY
    if ordinary:
        outcome = run["scenarios"][ORDINARY]["result"]
        summary = (f"Operation: {run['status']}; ordinary: {outcome}; "
                   f"dashboard: {dashboard}; overall: {overall}.")
    else:
        first = run["scenarios"]["failing-check"]["result"]
        retry = run["scenarios"]["success"]["result"]
        summary = (f"Operation: {run['status']}; failing check: {first}; "
                   f"retry: {retry}; dashboard: {dashboard}; overall: {overall}.")
    if pending and (pending.get("context") or {}).get("first_checkpoint", {}).get("diagnostic_only"):
        summary += " First browser proof is UNKNOWN; retry is diagnostic only."
    if state == "write-error":
        summary += " " + REPORT_WRITE_ERROR
    local_risk = ordinary and (run.get("grant") or {}).get("hook_mode") == "local-risk"
    if local_risk:
        summary += (" Conditional entry allows no other operation until preflight is confirmed;"
                    " afterward existing per-action approvals still apply."
                    " Each displayed role approval covers its ACP session and model-role launch."
                    " Hook effects are uncontained: credentials and data may be accessed or transmitted, "
                    "and commands may run. Separate review is not proven uninfluenced by hooks. "
                    "Observed input pins and worktree checks do not constrain hook effects.")
    if ordinary and (run.get("grant") or {}).get("hook_mode") == ACCEPTED_HOOKS:
        summary += (" Each displayed role approval covers its ACP session and model-role launch."
                    " Hook effects are uncontained: credentials and data may be accessed or transmitted, "
                    "and commands may run. Separate review is not proven uninfluenced by hooks. "
                    "Observed input pins and worktree checks do not constrain hook effects.")
    protected = ORDINARY_APPROVALS if ordinary else PROTECTED
    awaiting_human = (pending and (run["version"] != 3 or
                      (run["status"] == "PAUSED" and (pending["operation"] in protected
                       or (local_risk and pending["operation"] == "preflight")))))
    preflight = bool(awaiting_human and local_risk and pending["operation"] == "preflight")
    fields = (["run_id", "grant_sha256", "risk_sha256"] if preflight else
              ["decisions"] if ordinary else required_fields(pending["operation"])) if awaiting_human else []
    active = run.get("active")
    if ordinary:
        def display(action):
            if action is None:
                return None
            return {**action, "context": {key: value for key, value in action["context"].items()
                                         if key in {"job", "branch", "head", "merge_pr", "runner_inputs",
                                                    "target_check_scope", "worktree", "risk_digest",
                                                    "launches"}}}

        pending, active = display(pending), display(active)
    return {
        "run_id": run["id"], "status": run["status"], "active": active,
        "pending": pending,
        "approval_fields": ["approved", "action_id", "digest", *fields] if awaiting_human else [],
        **({"decision_fields": list(ORDINARY_APPROVALS[pending["operation"]])
             if awaiting_human and not preflight else []}
           if ordinary else {}),
        "scenarios": run["scenarios"], "dashboard": dashboard,
        "overall": overall, "summary": summary, "report_path": report, "report_state": state,
        "usage": report_usage(root, run), "blocker": run.get("blocker"),
        "recovery": ("An action was started but not confirmed; inspect before recovery."
                     if run.get("active") else None),
    }


def view(run, *, seconds=120):
    require(run["version"] in (2, 3), "legacy runs do not have a validation view")
    checkpoints = run["presentation"]["checkpoints"]
    record = next((checkpoints[which] for which in reversed(checkpoints_for(run))
                   if checkpoint_action(run, which, checkpoints.get(which))
                   and checkpoints[which].get("ui_snapshot")), None)
    with serve_snapshot(run, record) as (url, _):
        print(json.dumps({"run_id": run["id"], "dashboard_url": url,
                          "expires_in_seconds": seconds}), flush=True)
        try:
            threading.Event().wait(seconds)
        except KeyboardInterrupt:
            return


def read_approval(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid()
                    and metadata.st_mode & 0o077 == 0,
                    "approval must be an owner-only regular file")
            require(metadata.st_size <= 65536, "approval file is too large")
            content = stream.read(65537)
            require(len(content) <= 65536, "approval file is too large")
            value = json.loads(content)
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValidationError("approval file is unavailable or invalid") from exc
    require(isinstance(value, dict), "approval must be an object")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--state", type=Path, required=True)
    init.add_argument("--checkout", type=Path, required=True)
    init.add_argument("--repository", required=True)
    init.add_argument("--operator", required=True)
    init.add_argument("--issue", type=int, required=True)
    init.add_argument("--grant", type=Path)
    init.add_argument("--gate-b", type=Path)
    init.add_argument("--local-risk", "--hook-acceptance", dest="local_risk", type=Path)
    init.add_argument("--mode", choices=(ORDINARY,))
    for name in ("status", "prepare", "resume", "drive", "view", "recover-admission", "cancel-admission"):
        command = sub.add_parser(name)
        command.add_argument("--state", type=Path, required=True)
        if name in {"resume", "cancel-admission"}:
            command.add_argument("--approval", type=Path, required=True)
    args = parser.parse_args(argv)
    report_failed = False

    def report_error():
        nonlocal report_failed
        report_failed = True

    try:
        if args.command == "init":
            run = create(args.state, args.checkout, args.repository, args.operator, args.issue,
                         report_error=report_error, grant_path=args.grant, receipt_path=args.gate_b,
                         risk_path=args.local_risk, mode=args.mode)
            root = Path(run["checkout"])
        else:
            run = read_run(args.state)
            if args.command == "view":
                view(run)
                return 0
            root = Path(run["checkout"])
            if args.command != "status":
                require(run["version"] in (2, 3), "legacy runs are read-only; use a fresh validation record")
                require(run.get("mode") != ORDINARY or staged_run(run),
                        "older ordinary runs are read-only; do not replay")
            if args.command == "prepare":
                prepare(args.state, root, report_error=report_error)
            elif args.command == "resume":
                execute(args.state, root, read_approval(args.approval), perform,
                        report_error=report_error)
            elif args.command == "drive":
                drive(args.state, root, perform, report_error=report_error)
            elif args.command == "recover-admission":
                recover_admission(args.state, root, report_error=report_error)
            elif args.command == "cancel-admission":
                cancel_admission(args.state, root, read_approval(args.approval), report_error=report_error)
            if args.command != "status":
                run = read_run(args.state)
        output = envelope(root, run, path=args.state, report_failed=report_failed)
        print(json.dumps(output, indent=2))
        return 0
    except (ValidationError, OSError, ValueError, KeyError) as exc:
        output = {"status": "ERROR", "error": str(exc)}
        if report_failed:
            output.update(report_state="write-error", report_warning=REPORT_WRITE_ERROR)
        print(json.dumps(output), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
