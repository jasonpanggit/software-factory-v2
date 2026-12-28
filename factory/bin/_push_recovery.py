"""Synthetic first-push recovery; no live transport or CLI entry point."""

import re

from _draft_recovery import _job, _save_job
from _proof import evidence_digest
from _validation_state import begin, finish, locked_run, require, save_run


def _inputs(run, action, job):
    require(run.get("push_recovery") is True and action["operation"] == "first-push"
            and action["cursor"] == run["cursor"], "push recovery is not enabled for this slot")
    require(all(action[key] == run[key] for key in ("repository", "operator", "issue", "base",
                                                     "scenario"))
            and action["run"] == run["id"]
            and evidence_digest({key: value for key, value in action.items()
                                 if key not in {"digest", "authority", "push_confirmation", "outcome"}})
            == action["digest"], "push intent changed")
    context = action["context"]
    projected = job.get("push_action") == action["id"] and job["publication"] == "push-confirmed"
    original = job
    if projected:
        original = {**job, "publication": "not-started"}
        del original["push_action"]
    require(original["id"] == run["scenarios"][run["scenario"]]["job"]
            and evidence_digest(original) == context["job_digest"]
            and original["publication"] == "not-started" and original["pr"] is None
            and "push_action" not in original and context["previous_head"] is None,
            "approved push inputs changed")
    branch = original["branch"]
    head, base_sha = original["head"], context["base_sha"]
    require(isinstance(branch, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", branch)
            and branch != run["base"] and isinstance(head, str)
            and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", head)
            and isinstance(base_sha, str) and len(base_sha) == len(head)
            and re.fullmatch(r"[a-f0-9]+", base_sha), "invalid push fixture refs")
    return {"repository": run["repository"], "ref": f"refs/heads/{branch}", "head": head,
            "base_ref": f"refs/heads/{run['base']}", "base_sha": base_sha}, projected


def _block(path, run, reason):
    run["status"], run["blocker"] = "BLOCKED", reason
    save_run(path, run)
    return reason


def _observe(expected, read_remote, head):
    target = {**expected, "head": head}
    try:
        observed = read_remote(expected["repository"], expected["ref"], expected["base_ref"])
    except OSError:
        return "push-evidence-unavailable"
    if not isinstance(observed, dict) or "head" not in observed or observed != target:
        return "push-ref-unconfirmed"
    return None


def _confirmation_digest(action, expected):
    return evidence_digest({"action": action["id"], "observed": expected})


def _confirmed(receipt, digest):
    return (isinstance(receipt, dict) and receipt.get("digest") == digest
            and receipt.get("provenance") in ("direct", "reconciled"))


def verify_draft_handoff(run, job):
    """Require the immediately preceding first push to match this projection."""
    previous = [item for item in run["history"] if item.get("cursor") == run["cursor"] - 1]
    require(len(previous) == 1 and previous[0].get("operation") == "first-push"
            and previous[0].get("outcome") == "confirmed", "no confirmed first-push handoff")
    action = previous[0]
    expected, projected = _inputs({**run, "cursor": action["cursor"]}, action, job)
    require(projected and _confirmed(action.get("push_confirmation"),
                                     _confirmation_digest(action, expected)),
            "push projection changed")


def _settle(path, run, read_remote, provenance):
    action, job = run["active"], _job(path)
    expected, projected = _inputs(run, action, job)
    receipt = action.get("push_confirmation")
    digest = _confirmation_digest(action, expected)
    require((not projected or receipt is not None)
            and (receipt is None or _confirmed(receipt, digest)),
            "push confirmation changed")
    reason = _observe(expected, read_remote, expected["head"])
    if reason:
        return _block(path, run, reason)
    if receipt is None:
        action["push_confirmation"] = {"digest": digest, "provenance": provenance}
        save_run(path, run)
    if not projected:
        _save_job(path, {**job, "publication": "push-confirmed", "push_action": action["id"]})
    finish(run, "confirmed")
    run["cursor"] += 1
    save_run(path, run)
    return "push-ref-confirmed"


def first_push(path, approval, push_remote, read_remote):
    """Dispatch once after exact approval and observation of prior absence."""
    with locked_run(path) as run:
        action = run["pending"]
        require(isinstance(action, dict), "no first push is pending")
        expected, projected = _inputs(run, action, _job(path))
        require(not projected, "push was already projected")
        begin(run, approval, action["context"])
        reason = _observe(expected, read_remote, None)
        if reason:
            finish(run, "refused", blocker=reason)
            save_run(path, run)
            return reason
        save_run(path, run)
        try:
            push_remote(expected, expected_previous=None, attempt=action["id"])
        except OSError:
            return _block(path, run, "push-dispatch-unconfirmed")
        return _settle(path, run, read_remote, "direct")


def reconcile_push(path, read_remote):
    """Resolve an active intent by read-back; never acquires a write capability."""
    with locked_run(path) as run:
        require(run.get("push_recovery") is True, "push recovery is not enabled")
        if isinstance(run["active"], dict):
            return _settle(path, run, read_remote, "reconciled")
        action = run["history"][-1] if run["history"] else {}
        require(run["pending"] is None and action.get("operation") == "first-push"
                and action.get("outcome") == "confirmed"
                and run["cursor"] == action["cursor"] + 1, "no interrupted first push")
        expected, projected = _inputs({**run, "cursor": action["cursor"]}, action, _job(path))
        require(projected and _confirmed(action.get("push_confirmation"),
                                         _confirmation_digest(action, expected)),
                "push projection changed")
        return "push-ref-confirmed"
