"""Durable local admission for maintainer-accepted ordinary nominations."""

import ctypes
import fcntl
import hashlib
import json
import os
import re
import stat
import sys

from _proof import evidence_digest
from _validation_state import (DECISION_REF, MAX_RUN_BYTES, ORDINARY, RUN_ID, ValidationError,
                               matching_model_binding, open_directory, read_regular, read_run,
                               require, require_current_run_lock, write_private)

REVISION = 3
JOB_ID = re.compile(r"[0-9]{3,}-[a-z0-9-]+")
SHA256 = re.compile(r"[a-f0-9]{64}")
INTENT_PREFIX = ".intake-intent-"
STAGE_PREFIX = ".intake-stage-"
FILES = ("job.json", "issue.md", "intake.md")
LOCK_FD = "FACTORY_NOMINATED_RUN_LOCK_FD"


def accepted_intake(grant):
    value = grant.get("intake_acceptance")
    require(isinstance(value, dict) and set(value) == {"decision", "reference", "risk", "surfaces"}
            and value["decision"] == "ACCEPT"
            and isinstance(value["reference"], str) and DECISION_REF.fullmatch(value["reference"])
            and value["reference"] != grant.get("read_only_decision")
            and value["risk"] in ("low", "medium", "high")
            and isinstance(value["surfaces"], list)
            and all(surface in ("ui", "security") for surface in value["surfaces"])
            and value["surfaces"] == sorted(set(value["surfaces"]))
            and isinstance(grant.get("target_job"), str) and JOB_ID.fullmatch(grant["target_job"]),
            "a valid, exact maintainer intake acceptance is required")
    return value


def staged_run(run):
    return (run.get("grant") or {}).get("admission_revision") == REVISION


def identity(run, action):
    return {"revision": REVISION, "run": run["id"], "grant": run["grant"]["digest"],
            "action": action["id"], "action_digest": action["digest"],
            "job": run["grant"]["target_job"], "issue": run["issue"],
            "issue_digest": run["preflight"]["issue_digest"], "repository": run["repository"],
            "operator": run["operator"], "checkout": run["checkout"]}


def _valid_identity(value):
    return (isinstance(value, dict)
            and set(value) == {"revision", "run", "grant", "action", "action_digest", "job",
                               "issue", "issue_digest", "repository", "operator", "checkout"}
            and value["revision"] == REVISION
            and type(value["issue"]) is int and value["issue"] > 0
            and all(isinstance(value[key], str) and value[key]
                    for key in ("repository", "operator", "checkout"))
            and os.path.isabs(value["checkout"])
            and all(isinstance(value[key], str) and pattern.fullmatch(value[key])
                    for key, pattern in (("run", RUN_ID), ("grant", SHA256), ("action", RUN_ID),
                                         ("action_digest", SHA256), ("job", JOB_ID),
                                         ("issue_digest", SHA256))))


def _intent_name(expected):
    require(_valid_identity(expected), "invalid intake admission identity")
    return INTENT_PREFIX + expected["action"] + ".json"


def _encode(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def _read_intent(directory, name):
    record = json.loads(read_regular(directory, name, 65536, private=True))
    require(isinstance(record, dict)
            and set(record) == ({"identity", "files", "status", "initial", "cancel_digest"}
                                if record.get("status") == "cancelled"
                                else {"identity", "files", "status", "initial"})
            and _intent_name(record["identity"]) == name
            and record["status"] in ("pending", "published", "unpublished", "cancelled", "abandoned")
            and (record["status"] != "cancelled" or isinstance(record["cancel_digest"], str)
                 and SHA256.fullmatch(record["cancel_digest"]))
            and isinstance(record["files"], dict) and set(record["files"]) == set(FILES)
            and all(isinstance(value, str) and SHA256.fullmatch(value)
                    for value in record["files"].values())
            and isinstance(record["initial"], dict) and set(record["initial"]) == set(_JOB_BINDING),
            "invalid intake admission intent")
    return record


_CLOSED = ("unpublished", "abandoned")  # intent states that hold nothing
_JOB_BINDING = ("id", "issue", "issue_url", "title", "pipeline", "branch", "worktree",
                "model_policy", "started", "intake")


def _verify_folder(folder, record):
    with open_directory(folder) as directory:
        for name, digest in record["files"].items():
            raw = read_regular(directory, name, MAX_RUN_BYTES, private=True)
            require(hashlib.sha256(raw).hexdigest() == digest, "intake admission files changed")
        os.fsync(directory)


def _publish_exclusive(directory, source, target):
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename, flag = getattr(libc, "renameatx_np", None), 0x4  # RENAME_EXCL
    else:
        rename, flag = getattr(libc, "renameat2", None), 1  # RENAME_NOREPLACE
    require(rename is not None, "atomic no-overwrite publication is unavailable on this host")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(directory, os.fsencode(source), directory, os.fsencode(target), flag) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def publish(jobs, expected, documents):
    """Called only after validation and while the caller owns the creation lock."""
    name = _intent_name(expected)
    pending = jobs / (STAGE_PREFIX + expected["action"])
    target = jobs / expected["job"]
    require(set(documents) == set(FILES), "intake admission files are incomplete")
    initial = json.loads(documents["job.json"])
    require(_lifecycle(initial, expected)["effect"] == "not-started",
            "a new intake job must not have started later work")
    record = {"identity": expected, "status": "pending",
              "initial": {key: initial[key] for key in _JOB_BINDING},
              "files": {key: hashlib.sha256(raw).hexdigest() for key, raw in documents.items()}}
    with open_directory(jobs) as directory:
        require(not os.path.lexists(target) and not os.path.lexists(jobs / name),
                "intake admission already exists; do not replay")
        pending.mkdir(mode=0o700)
        with open_directory(pending) as staging:
            for filename, raw in documents.items():
                write_private(staging, filename, raw, replace=False)
        os.fsync(directory)
        write_private(directory, name, _encode(record), replace=False)
        _publish_exclusive(directory, pending.name, target.name)
        os.fsync(directory)
        write_private(directory, name, _encode({**record, "status": "published"}))


def recover(jobs, expected):
    """Only confirm or close the exact consumed local intent; never publish."""
    name = _intent_name(expected)
    with open_directory(jobs) as directory:
        try:
            record = _read_intent(directory, name)
        except FileNotFoundError as exc:
            raise ValidationError("intake admission intent is missing; publication cannot be confirmed") from exc
        require(record["identity"] == expected, "intake admission intent does not match the action")
        if record["status"] == "unpublished":
            _verify_folder(jobs / (STAGE_PREFIX + expected["action"]), record)
            os.fsync(directory)
            return False
        require(record["status"] != "abandoned", "intake job was abandoned; this admission cannot be recovered")
        target = jobs / expected["job"]
        if os.path.lexists(target):
            require(not os.path.lexists(jobs / (STAGE_PREFIX + expected["action"])),
                    "conflicting intake publication and staging")
            _verify_folder(target, record)
            os.fsync(directory)
            if record["status"] == "pending":
                write_private(directory, name, _encode({**record, "status": "published"}))
            return True
        require(record["status"] == "pending", "published intake job is missing")
        _verify_folder(jobs / (STAGE_PREFIX + expected["action"]), record)
        write_private(directory, name, _encode({**record, "status": "unpublished"}))
        return False


def _lifecycle(job, expected):
    data = job.get("admission")
    url = job.get("issue_url")
    require(isinstance(data, dict) and set(data) == {"identity", "effect", "reason", "started_by"}
            and data["identity"] == expected and _valid_identity(expected)
            and expected["job"] == job.get("id") and expected["issue"] == job.get("issue")
            and job.get("pipeline") == "nominated"
            and isinstance(url, str) and url.lower()
            == f"https://github.com/{expected['repository']}/issues/{expected['issue']}".lower()
            and job.get("worktree") == os.path.join(expected["checkout"], ".worktrees", expected["job"]),
            "invalid intake admission job state")
    effect, reason, started_by = data["effect"], data["reason"], data["started_by"]
    stage = job.get("stage")
    if effect == "started":
        require(reason is None and isinstance(started_by, str) and SHA256.fullmatch(started_by)
                and stage in {"accepted", "spec", "build", "gate", "review", "approve", "merging", "merged"},
                "invalid started intake effect")
        if stage == "merged":
            candidate = job.get("candidate")
            require(isinstance(candidate, dict) and candidate.get("publication") == "confirmed"
                    and candidate.get("merge") == "confirmed" and type(job.get("pr")) is int and job["pr"] > 0,
                    "terminal intake job has no confirmed merge")
    else:
        require(started_by is None and job.get("round") == 0 and job.get("pr") is None
                and job.get("candidate") is None
                and ((effect == "not-started" and reason is None and stage == "accepted"
                      and job.get("ended") is None)
                     or (effect == "cancelled" and isinstance(reason, str) and 0 < len(reason.strip()) <= 500
                         and stage == "cancelled" and isinstance(job.get("ended"), str))),
                "invalid not-started or cancelled intake effect")
    return data


def _verify_publication(jobs, job, record):
    data = _lifecycle(job, record["identity"])
    require(not os.path.lexists(jobs / (STAGE_PREFIX + record["identity"]["action"])),
            "conflicting intake publication and staging")
    require(all(job.get(key) == value for key, value in record["initial"].items()),
            "intake publication binding changed")
    if record["status"] == "cancelled":
        require(record["cancel_digest"] == evidence_digest(job), "cancelled intake job record changed")
    with open_directory(jobs / job["id"]) as folder:
        raw = read_regular(folder, "job.json", MAX_RUN_BYTES, private=True)
        require(json.loads(raw) == job, "intake job changed while checking publication")
        for name in ("intake.md", "issue.md"):
            raw = read_regular(folder, name, MAX_RUN_BYTES, private=True)
            require(hashlib.sha256(raw).hexdigest() == record["files"][name], "intake evidence changed")
        os.fsync(folder)
    return data


def publication(jobs, job, *, settling_cancel=False):
    data = job.get("admission")
    require(isinstance(data, dict), "intake admission job state is missing")
    expected = data.get("identity")
    with open_directory(jobs) as directory:
        record = _read_intent(directory, _intent_name(expected))
        require(record["identity"] == expected and record["status"] in {"published", "cancelled"},
                "intake publication is unconfirmed; reconcile the exact run")
        result = _verify_publication(jobs, job, record)
        require((record["status"] == "cancelled") == (result["effect"] == "cancelled")
                or settling_cancel and result["effect"] == "cancelled",
                "intake cancellation is unconfirmed; settle the exact cancellation")
        os.fsync(directory)
    return result


def acknowledge_cancel(jobs, job):
    data = publication(jobs, job, settling_cancel=True)
    require(data["effect"] == "cancelled", "cancellation was not persisted")
    name = _intent_name(data["identity"])
    with open_directory(jobs) as directory:
        record = _read_intent(directory, name)
        if record["status"] == "published":
            write_private(directory, name, _encode(
                {**record, "status": "cancelled", "cancel_digest": evidence_digest(job)}))


def _require_action_lock(state):
    inherited = os.environ.get(LOCK_FD)
    if inherited is None:
        require_current_run_lock(state)
        return
    require(inherited.isascii() and inherited.isdecimal() and 0 < len(inherited) < 8,
            "active controller lock reference is invalid")
    try:
        fd = int(inherited)
        held = os.fstat(fd)
        with open_directory(state.parent) as directory:
            local = os.open(state.name + ".lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            try:
                current = os.fstat(local)
                require(stat.S_ISREG(held.st_mode) and held.st_uid == os.getuid() and held.st_mode & 0o077 == 0
                        and (held.st_dev, held.st_ino) == (current.st_dev, current.st_ino),
                        "active controller lock changed")
                try:
                    fcntl.flock(local, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass
                else:
                    raise ValidationError("controller no longer holds the run lock")
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(local)
    except OSError as exc:
        raise ValidationError("active controller lock is unavailable") from exc


def check_action(run, action, grant, operation):
    from _nominated_validation import ORDINARY_APPROVALS, ordinary_steps

    require(isinstance(action, dict) and run.get("mode") == ORDINARY and staged_run(run)
            and isinstance(action.get("id"), str) and RUN_ID.fullmatch(action["id"]),
            "ordinary action identity is unavailable")
    details = {key: value for key, value in action.items()
               if key not in {"digest", "authority", "decisions", "outcome", "published_pr"}}
    cursor = action.get("cursor")
    steps = ordinary_steps(run)
    require(type(cursor) is int and 0 <= cursor < len(steps) and steps[cursor] == operation
            and action.get("operation") == operation and action.get("run") == run["id"]
            and action.get("mode") == ORDINARY and action.get("grant_digest") == run["grant"]["digest"]
            and all(action.get(key) == run.get(key) for key in
                    ("repository", "operator", "issue", "base", "check", "scenario", "checkout"))
            and matching_model_binding(run, action) and evidence_digest(details) == action.get("digest"),
            "ordinary action no longer matches its bound inputs")
    if operation in ORDINARY_APPROVALS:
        decisions = action.get("decisions")
        require(action.get("authority") == {"human": action["id"]} and isinstance(decisions, dict)
                and set(decisions) == set(ORDINARY_APPROVALS[operation])
                and all(isinstance(value, str) and DECISION_REF.fullmatch(value) for value in decisions.values())
                and len(set(decisions.values())) == len(decisions)
                and grant["read_only_decision"] not in decisions.values()
                and accepted_intake(grant)["reference"] not in decisions.values(),
                "ordinary action lacks distinct human authority")
    elif operation in {"route", "advance-build"}:
        require(action.get("authority") == {"derived": grant["read_only_decision"], "operation": operation},
                "ordinary metadata action lacks authority")
    elif operation in {"advance-gate", "remote-check", "advance-approve", "verify-ordinary"}:
        publishes = [step for step in run["history"]
                     if step.get("operation") == "publish" and step.get("outcome") == "confirmed"]
        require(len(publishes) == 1, "ordinary readback requires confirmed publication")
        published = publishes[0]
        check_action(run, published, grant, "publish")
        require(action.get("authority") == {"publication": published["id"],
                                            "derived": published["decisions"]["target_check"]}
                and all(action["context"].get(key) == published["context"].get(key)
                        for key in ("job", "head", "branch")),
                "ordinary readback lacks exact publication authority")


def active_action(root, allowed):
    from _nominated_git_guard import action_binding
    from _nominated_grant import read_scope

    state, action_id, digest = action_binding()
    require(state.resolve() == state and not state.is_relative_to(root),
            "controller state must be outside the checkout")
    _require_action_lock(state)
    run = read_run(state)
    action = run.get("active") or {}
    operation = action.get("operation")
    require(run.get("status") == "RUNNING" and run.get("pending") is None
            and run.get("checkout") == str(root) and operation in allowed
            and action.get("id") == action_id and action.get("digest") == digest
            and action.get("cursor") == run.get("cursor")
            and all(item.get("id") != action_id for item in run["history"]),
            "maintainer-admitted job requires its active ordinary controller action")
    grant = read_scope(state, run)
    check_action(run, action, grant, operation)
    return run, action, grant


def controller_operation(root, job, allowed):
    """Bind a supported effect to the active ordinary action, not to a CLI flag."""
    run, active, grant = active_action(root, allowed)
    expected = job["admission"]["identity"]
    creates = [item for item in run["history"] if item.get("operation") == "create"]
    require(len(creates) == 1 and creates[0].get("outcome") == "confirmed"
            and identity(run, creates[0]) == expected
            and run["scenarios"]["ordinary"].get("job") == job.get("id")
            and active["context"].get("job") == job.get("id"),
            "maintainer-admitted job requires its active ordinary controller action")
    check_action(run, creates[0], grant, "create")
    if active["operation"] not in {"route", "advance-spec"}:
        starts = [action for action in run["history"] if action.get("operation") == "advance-spec"]
        require(len(starts) == 1 and starts[0].get("outcome") == "confirmed"
                and starts[0].get("digest") == job["admission"]["started_by"],
                "first admitted job effect is not confirmed for the current action")
        check_action(run, starts[0], grant, "advance-spec")
    return active


def require_worker(root, jobs, job, operations):
    if not is_admitted(jobs, job):
        return
    data = publication(jobs, job)
    require(data["effect"] == "started", "maintainer-admitted job has no authorized effect")
    controller_operation(root, job, operations)


def _live_intents(directory):
    by_job = {}
    for name in sorted(os.listdir(directory)):
        if name.startswith(INTENT_PREFIX):
            record = _read_intent(directory, name)
            job_id = record["identity"]["job"]
            if record["status"] not in _CLOSED:
                require(job_id not in by_job, "conflicting intake intents hold capacity")
                by_job[job_id] = record
    return by_job


def _job_intents(directory, job_id):
    """(name, record) of each intent of `job_id` that still holds. Unlike `_live_intents` it accepts two of
    them: abandoning the job is the way out of that conflict."""
    for name in sorted(os.listdir(directory)):
        if name.startswith(INTENT_PREFIX):
            record = _read_intent(directory, name)
            if record["identity"]["job"] == job_id and record["status"] not in _CLOSED:
                yield name, record


def live_intent(jobs, job_id):
    """The intent that still holds for `job_id`, or None. Read only."""
    if not jobs.exists():
        return None
    with open_directory(jobs) as directory:
        return next((record for _, record in _job_intents(directory, job_id)), None)


def close_intents(jobs, job_id):
    """Durably close each live intent of an abandoned job. Staging and job folders stay."""
    if not jobs.exists():
        return
    with open_directory(jobs) as directory:
        for name, record in list(_job_intents(directory, job_id)):
            record.pop("cancel_digest", None)
            write_private(directory, name, _encode({**record, "status": "abandoned"}))
        os.fsync(directory)


def is_admitted(jobs, job):
    if "admission" in job or job.get("stage") in {"accepted", "cancelled"}:
        return True
    if not jobs.exists():
        return False
    with open_directory(jobs) as directory:
        return job.get("id") in _live_intents(directory)


def holds(jobs, records):
    if not jobs.exists():
        return []
    with open_directory(jobs) as directory:
        held = []
        live = _live_intents(directory)
        for job_id, record in live.items():
            if record["status"] == "pending":
                held.append(record["identity"])
            else:
                require(job_id in records, "published intake job is missing; resolve before admitting another job")
                data = _verify_publication(jobs, records[job_id], record)
                require(record["status"] != "cancelled" or data["effect"] == "cancelled",
                        "confirmed cancellation has invalid job state")
                if record["status"] == "published" and data["effect"] == "cancelled":
                    held.append(record["identity"])
        for job_id, job in records.items():
            if job.get("stage") != "abandoned" and ("admission" in job
                                                    or job.get("stage") in {"accepted", "cancelled"}):
                require(job_id in live, "intake intent is missing; reconcile before admitting another job")
        os.fsync(directory)
        return held
