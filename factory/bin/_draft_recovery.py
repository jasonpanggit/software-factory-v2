"""Opt-in offline draft-creation tracer; no live transport or CLI entry point."""

import json
import re

from _proof import evidence_digest
from _publication_recovery import approved_predecessor
from _validation_state import (begin, finish, locked_run, open_directory, read_regular,
                               require, save_run, write_private)


def _job(path):
    with open_directory(path.parent) as directory:
        return json.loads(read_regular(directory, path.name + ".fixture-job", 65536,
                                       private=True))


def _save_job(path, job):
    with open_directory(path.parent) as directory:
        write_private(directory, path.name + ".fixture-job", json.dumps(job).encode())


def _expected(run, action, job):
    context = action["context"]
    require(run.get("draft_recovery") is True and action["operation"] == "create-draft"
            and action["cursor"] == run["cursor"], "draft recovery is not enabled for this slot")
    require(action["run"] == run["id"] and action["repository"] == run["repository"]
            and action["operator"] == run["operator"] and action["base"] == run["base"]
            and action["issue"] == run["issue"] and action["scenario"] == run["scenario"]
            and job["id"] == run["scenarios"][run["scenario"]]["job"]
            and evidence_digest(job) == context["job_digest"]
            and job["publication"] == "push-confirmed"
            and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", job["head"])
            and job["pr"] is None and "draft_action" not in job,
            "approved draft inputs changed")
    if run.get("push_recovery") is True:
        from _push_recovery import verify_draft_handoff

        verify_draft_handoff(run, job)
    if run.get("combined_recovery") is True:
        require(run.get("push_recovery") is True, "combined draft requires push recovery")
        push = approved_predecessor(run, action, "first-push", "push_confirmation")
        require(context.get("job") == job["id"] and context.get("head") == job["head"]
                and context.get("base_sha") == push["context"]["base_sha"],
                "draft identity differs from confirmed push")
    return {"repository": run["repository"], "source_repository": run["repository"],
            "branch": job["branch"], "head": job["head"], "base": run["base"],
            "actor": run["operator"], "draft": True, "state": "OPEN",
            "marker": f"<!-- factory-operation:{action['id']} -->",
            **({"base_sha": context["base_sha"]} if run.get("combined_recovery") is True else {})}


def _observe(expected, read_remote):
    try:
        snapshot = read_remote(expected["repository"], expected["branch"])
    except OSError:
        return None, "draft-evidence-unavailable"
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("pulls"), list):
        return None, "draft-evidence-unavailable"
    if snapshot.get("ref") != (f"refs/heads/{expected['branch']}", expected["head"]):
        return None, "draft-ref-unconfirmed"
    if "base_sha" in expected and snapshot.get("base_sha") != expected["base_sha"]:
        return None, "draft-base-unconfirmed"
    pulls = snapshot["pulls"]
    if len(pulls) != 1 or not isinstance(pulls[0], dict):
        return None, "draft-match-not-unique"
    pull = pulls[0]
    number = pull.get("number")
    if (type(number) is not int or number <= 0 or pull.get("draft") is not True
            or any(pull.get(key) != value for key, value in expected.items())):
        return None, "draft-identity-mismatch"
    identity = {"pr_id": pull.get("pr_id")} if "base_sha" in expected else {}
    if identity and (not isinstance(identity["pr_id"], str) or not identity["pr_id"].strip()):
        return None, "draft-identity-mismatch"
    return {"number": number, **identity,
            "digest": evidence_digest({**expected, "number": number, **identity})}, None


def _verify_intent(run, action, job):
    require(evidence_digest({key: value for key, value in action.items()
                             if key not in {"digest", "authority", "draft_confirmation", "outcome"}})
            == action["digest"], "draft intent changed")
    receipt = action.get("draft_confirmation")
    projected = job.get("draft_action") == action["id"] and job["publication"] == "confirmed"
    original = job
    if projected and receipt is not None:
        original = {**job, "pr": None, "publication": "push-confirmed"}
        del original["draft_action"]
    return _expected(run, action, original), projected


def _confirmed_number(receipt, expected):
    number = receipt.get("number")
    require(type(number) is int and number > 0
            and receipt.get("provenance") in {"direct", "reconciled"}
            and receipt.get("digest") == evidence_digest({
                **expected, "number": number,
                **({"pr_id": receipt.get("pr_id")} if "base_sha" in expected else {}),
            }),
            "draft confirmation changed")
    return number


def _settle(path, run, read_remote, provenance):
    action = run["active"]
    job = _job(path)
    expected, projected = _verify_intent(run, action, job)
    receipt = action.get("draft_confirmation")
    if receipt is None:
        evidence, blocker = _observe(expected, read_remote)
        if blocker:
            run["status"], run["blocker"] = "BLOCKED", blocker
            save_run(path, run)
            return blocker
        receipt = {**evidence, "provenance": provenance}
        action["draft_confirmation"] = receipt
        save_run(path, run)
    number = _confirmed_number(receipt, expected)
    projection = {"pr": number, "publication": "confirmed",
                  "draft_action": action["id"]}
    if projected:
        require(job["pr"] == number, "draft job projection changed")
    else:
        _save_job(path, {**job, **projection})
    finish(run, "confirmed")
    run["cursor"] += 1
    save_run(path, run)
    return "draft-confirmed"


def create_draft(path, approval, create_remote, read_remote):
    """Start an approved synthetic create once, after a confirmed push."""
    with locked_run(path) as run:
        require(isinstance(run["pending"], dict), "no draft creation is pending")
        expected = _expected(run, run["pending"], _job(path))
        begin(run, approval, run["pending"]["context"])
        if run.get("combined_recovery") is True:
            try:
                observed = read_remote(expected["repository"], expected["branch"])
            except OSError:
                observed = None
            if observed != {"ref": (f"refs/heads/{expected['branch']}", expected["head"]),
                            "base_sha": expected["base_sha"], "pulls": []}:
                finish(run, "refused", blocker="draft-preconditions-unconfirmed")
                save_run(path, run)
                return run["blocker"]
        save_run(path, run)
        try:
            create_remote(expected)
        except OSError:
            run["status"], run["blocker"] = "BLOCKED", "draft-create-unconfirmed"
            save_run(path, run)
            return run["blocker"]
        return _settle(path, run, read_remote, "direct")


def reconcile_draft(path, read_remote):
    """Resume the interrupted synthetic draft without a write transport."""
    with locked_run(path) as run:
        require(run.get("draft_recovery") is True, "draft recovery is not enabled")
        if run["active"] is None:
            require(run["history"] and run["history"][-1].get("draft_confirmation")
                    and run["history"][-1]["outcome"] == "confirmed"
                    and run["cursor"] == run["history"][-1]["cursor"] + 1
                    and run["pending"] is None, "no interrupted draft creation")
            action = run["history"][-1]
            job = _job(path)
            expected, projected = _verify_intent({**run, "cursor": action["cursor"]}, action, job)
            require(projected and job["pr"] == _confirmed_number(action["draft_confirmation"],
                                                                 expected),
                    "draft job projection changed")
            return "draft-confirmed"
        return _settle(path, run, read_remote, "reconciled")
