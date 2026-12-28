"""Synthetic merge-commit recovery; no live transport or CLI entry point."""

import re

from _proof import evidence_digest
from _publication_recovery import verify_merge_predecessor
from _validation_state import begin, finish, locked_run, require, save_run


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value)


def _inputs(run, action):
    require(run.get("merge_recovery") is True and action.get("operation") == "merge-ready"
            and action.get("cursor") == run["cursor"], "merge recovery is not enabled for this slot")
    require(all(action.get(key) == run.get(key) for key in (
                "repository", "operator", "issue", "base", "scenario", "model", "check", "checkout"))
            and action["run"] == run["id"]
            and evidence_digest({key: value for key, value in action.items()
                                 if key not in {"digest", "authority", "outcome",
                                                "merge_confirmation"}}) == action["digest"],
            "merge intent changed")
    ctx = action["context"]
    job = run["scenarios"][run["scenario"]]["job"]
    require(isinstance(job, str) and ctx["job"] == job
            and type(ctx["pr"]) is int and ctx["pr"] > 0
            and _sha(ctx["head"]) and _sha(ctx["base_sha"])
            and len(ctx["head"]) == len(ctx["base_sha"]) and ctx["head"] != ctx["base_sha"]
            and ctx["actor_type"] in ("User", "Bot")
            and type(ctx["actor_id"]) is int and ctx["actor_id"] > 0
            and all(isinstance(ctx[key], str) and re.fullmatch(r"[a-f0-9]{64}", ctx[key])
                    for key in ("checks_digest", "review_digest"))
            and ctx["method"] == "merge", "invalid exact merge inputs")
    fields = ("pr", "head", "base_sha", "actor_type", "actor_id",
              "checks_digest", "review_digest", "method")
    if run.get("combined_recovery") is True:
        verify_merge_predecessor(run, action)
        fields += ("pr_id",)
    return {"repository": run["repository"], "base_ref": f"refs/heads/{run['base']}",
            **{key: ctx[key] for key in fields}}


def _read(read_remote, expected):
    try:
        return read_remote(expected["repository"], expected["pr"], expected["base_ref"])
    except OSError:
        return None


def _block(path, run, reason):
    run["status"], run["blocker"] = "BLOCKED", reason
    save_run(path, run)
    return reason


def _receipt(expected, observed, provenance):
    if not isinstance(observed, dict):
        return None
    pr = {key: expected[key] for key in ("repository", "pr", "head", "base_ref")}
    if "pr_id" in expected:
        pr["pr_id"] = expected["pr_id"]
    commit, tip = observed.get("commit"), observed.get("tip")
    observed_pr = observed.get("pr")
    if (not isinstance(observed_pr, dict) or type(observed_pr.get("pr")) is not int
            or observed_pr != {**pr, "state": "MERGED"}
            or not all(_sha(value) and len(value) == len(expected["head"]) for value in (commit, tip))
            or commit in (expected["base_sha"], expected["head"])):
        return None
    events = observed.get("events")
    if not isinstance(events, list) or len(events) != 1 or not isinstance(events[0], dict):
        return None
    event_id = events[0].get("id")
    if (not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", event_id)
            or any(type(events[0].get(key)) is not int for key in ("pr", "actor_id"))
            or events[0] != {**pr, "id": event_id, "commit": commit,
                             "actor_type": expected["actor_type"], "actor_id": expected["actor_id"]}
            or observed.get("parents") != [expected["base_sha"], expected["head"]]):
        return None
    if observed.get("ancestry") != {"repository": expected["repository"],
                                    "ref": expected["base_ref"], "ancestor": commit,
                                    "tip": tip, "contains": True}:
        return None
    if observed["ancestry"]["contains"] is not True:
        return None
    return {"event": event_id, "commit": commit, "tip": tip, "provenance": provenance}


def _settle(path, run, read_remote, provenance):
    expected = _inputs(run, run["active"])
    observed = _read(read_remote, expected)
    receipt = _receipt(expected, observed, provenance)
    if receipt is None:
        return _block(path, run, "merge-evidence-unavailable" if observed is None
                      else "merge-evidence-unconfirmed")
    action = run["active"]
    action["merge_confirmation"] = {**receipt, "digest": evidence_digest([action["digest"], receipt])}
    finish(run, "confirmed")
    run["cursor"] += 1
    save_run(path, run)
    return "merge-confirmed"


def merge_ready(path, approval, merge_remote, read_remote):
    """Start an approved simulated merge once."""
    with locked_run(path) as run:
        action = run["pending"]
        require(isinstance(action, dict), "no merge is pending")
        expected = _inputs(run, action)
        begin(run, approval, action["context"])
        observed = _read(read_remote, expected)
        if (not isinstance(observed, dict) or observed.get("draft") is not False
                or type(observed.get("actor_id")) is not int
                or type(observed.get("pr")) is not int
                or observed != {**expected, "state": "OPEN", "draft": False}):
            finish(run, "refused", blocker="merge-preconditions-unconfirmed")
            save_run(path, run)
            return run["blocker"]
        save_run(path, run)
        try:
            merge_remote(expected, attempt=action["id"])
        except OSError:
            return _block(path, run, "merge-dispatch-unconfirmed")
        return _settle(path, run, read_remote, "direct")


def reconcile_merge(path, read_remote):
    """Reconcile with only a read capability."""
    with locked_run(path) as run:
        require(run.get("merge_recovery") is True, "merge recovery is not enabled")
        if run["active"] is not None:
            return _settle(path, run, read_remote, "reconciled")
        action = run["history"][-1] if run["history"] else {}
        require(run["pending"] is None and action.get("operation") == "merge-ready"
                and action.get("outcome") == "confirmed"
                and run["cursor"] == action["cursor"] + 1, "no interrupted merge")
        _inputs({**run, "cursor": action["cursor"]}, action)
        receipt = action.get("merge_confirmation")
        require(isinstance(receipt, dict) and receipt.get("digest") == evidence_digest(
            [action["digest"], {key: value for key, value in receipt.items() if key != "digest"}]),
            "merge confirmation changed")
        return "merge-confirmed"
