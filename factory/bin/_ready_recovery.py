"""Offline recovery of an approved draft-to-ready transition."""

import re

from _proof import evidence_digest
from _publication_recovery import verify_ready_predecessor
from _validation_state import begin, finish, locked_run, require, save_run


def _inputs(run, action, cursor):
    require(run.get("ready_recovery") is True and action.get("operation") == "mark-ready"
            and action.get("cursor") == cursor, "ready recovery is not enabled for this slot")
    require(action.get("run") == run["id"] and all(action.get(key) == run.get(key) for key in
            ("repository", "operator", "issue", "base", "scenario", "model", "check", "checkout"))
            and action.get("digest") == evidence_digest({
                key: value for key, value in action.items()
                if key not in ("digest", "authority", "outcome", "ready_confirmation")
            }), "ready intent changed")
    ctx = action.get("context")
    require(isinstance(ctx, dict) and isinstance(ctx.get("job"), str)
            and ctx["job"] == run["scenarios"][run["scenario"]]["job"]
            and isinstance(ctx.get("pr_id"), str) and ctx["pr_id"].strip()
            and isinstance(ctx.get("head"), str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", ctx["head"])
            and ctx.get("actor_type") in ("User", "Bot")
            and type(ctx.get("actor_id")) is int and ctx["actor_id"] > 0
            and type(ctx.get("boundary")) is int and ctx["boundary"] >= 0,
            "invalid exact ready inputs")
    fields = ("pr_id", "head", "actor_type", "actor_id", "boundary")
    if run.get("combined_recovery") is True:
        verify_ready_predecessor(run, action)
        fields += ("pr", "base_sha")
    return {"repository": run["repository"], "base": run["base"],
            **{key: ctx[key] for key in fields}}


def _observe(read_remote, expected, *, draft):
    try:
        snapshot = read_remote(expected["repository"], expected["pr_id"], expected["boundary"])
    except OSError:
        return None, "ready-evidence-unavailable"
    if not isinstance(snapshot, dict) or snapshot.get("complete") is not True:
        return None, "ready-evidence-unavailable"
    identity = {key: expected[key] for key in ("repository", "pr_id", "head", "base")}
    if "pr" in expected:
        identity["pr"] = expected["pr"]
        if snapshot.get("base_sha") != expected["base_sha"]:
            return None, "ready-evidence-unconfirmed"
    pr = snapshot.get("pr")
    if (not isinstance(pr, dict) or pr.get("draft") is not draft
            or pr != {**identity, "state": "OPEN", "draft": draft}
            or type(snapshot.get("boundary")) is not int
            or snapshot["boundary"] != expected["boundary"]):
        return None, "ready-evidence-unconfirmed"
    events = snapshot.get("events")
    if not isinstance(events, list):
        return None, "ready-evidence-unavailable"
    if draft:
        return (None, "ready-evidence-unconfirmed") if events else (None, None)
    if len(events) != 1 or not isinstance(events[0], dict):
        return None, "ready-evidence-unconfirmed"
    event = events[0]
    sequence = event.get("sequence")
    if (type(sequence) is not int or sequence <= expected["boundary"]
            or type(event.get("actor_id")) is not int
            or event != {**identity, "kind": "ready", "sequence": sequence,
                         "actor_type": expected["actor_type"], "actor_id": expected["actor_id"]}):
        return None, "ready-evidence-unconfirmed"
    return sequence, None


def _block(path, run, reason):
    run["status"], run["blocker"] = "BLOCKED", reason
    save_run(path, run)
    return reason


def _settle(path, run, read_remote, provenance):
    action = run["active"]
    expected = _inputs(run, action, run["cursor"])
    sequence, reason = _observe(read_remote, expected, draft=False)
    if reason:
        return _block(path, run, reason)
    action["ready_confirmation"] = {"sequence": sequence, "provenance": provenance,
                                    "digest": evidence_digest([action["digest"], sequence, provenance])}
    finish(run, "confirmed")
    run["cursor"] += 1
    save_run(path, run)
    return "ready-confirmed"


def mark_ready(path, approval, write_remote, read_remote):
    with locked_run(path) as run:
        action = run["pending"]
        require(isinstance(action, dict), "no ready action is pending")
        expected = _inputs(run, action, run["cursor"])
        begin(run, approval, action["context"])
        _, reason = _observe(read_remote, expected, draft=True)
        if reason:
            finish(run, "refused", blocker=reason)
            save_run(path, run)
            return reason
        save_run(path, run)
        try:
            write_remote(expected, attempt=action["id"])
        except OSError:
            return _block(path, run, "ready-dispatch-unconfirmed")
        return _settle(path, run, read_remote, "direct")


def reconcile_ready(path, read_remote):
    """Check remote evidence for an active intent, or verify a completed local receipt."""
    with locked_run(path) as run:
        require(run.get("ready_recovery") is True, "ready recovery is not enabled")
        if run["active"] is not None:
            return _settle(path, run, read_remote, "reconciled")
        action = run["history"][-1] if run["history"] else {}
        require(run["pending"] is None and action.get("outcome") == "confirmed",
                "no interrupted ready action")
        expected = _inputs(run, action, run["cursor"] - 1)
        record = action.get("ready_confirmation")
        require(isinstance(record, dict) and type(record.get("sequence")) is int
                and record["sequence"] > expected["boundary"]
                and record.get("provenance") in ("direct", "reconciled")
                and record.get("digest") == evidence_digest(
                    [action["digest"], record["sequence"], record["provenance"]]),
                "ready confirmation changed")
        return "ready-confirmed"
