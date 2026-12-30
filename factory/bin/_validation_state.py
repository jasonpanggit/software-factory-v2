"""Durable approval and interruption state for nominated validation."""

import copy
import fcntl
import json
import os
import re
import stat
import sys
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from _config import check_nominated_policy, nominated_policy
from _proof import evidence_digest

MAX_RUN_BYTES = 8 * 1024 * 1024
RUN_ID = re.compile(r"[0-9a-f]{32}")
GENESIS_ID = re.compile(r"[0-9a-f]{32}")
_PINNED_JOB_ID = re.compile(r"[0-9]{3,}-[a-z0-9-]+")
ORDINARY = "ordinary"
ACCEPTED_HOOKS = "accepted-hooks"
HOOK_MODES = ("local-risk", ACCEPTED_HOOKS)
DECISION_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_RUN_LOCK = ContextVar("validation_run_lock", default=None)
_CREATE_DISPATCH = ContextVar("validation_create_dispatch", default=None)

# Reviewed deployments may pin protected identities here as immutable tuples
# (canonical checkout, job id, issue number, run id). A fifth field of
# "retired" removes the capacity hold, not the effect or number protection.
# This source-controlled anchor is independent of mutable disposition records.
# It is not isolation from a same-user process able to change code or files.
PROTECTED_JOB_BINDINGS = ()


class ValidationError(Exception):
    pass


class PreDispatchRefused(ValidationError):
    """A read-only guard stopped the action before a factory command was dispatched."""


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def _pinned_job_number(job_id):
    return int(job_id.split("-", 1)[0])


def _protected_bindings(root):
    try:
        require(isinstance(PROTECTED_JOB_BINDINGS, tuple), "protected binding is invalid")
        if not PROTECTED_JOB_BINDINGS:
            return []
        checkout = os.path.realpath(os.fspath(root))
        require(os.path.isabs(checkout), "protected checkout is invalid")
        selected = []
        numbers, issues, runs = set(), set(), set()
        for binding in PROTECTED_JOB_BINDINGS:
            require(isinstance(binding, tuple) and (len(binding) == 4
                    or len(binding) == 5 and binding[4] == "retired"),
                    "protected binding is invalid")
            anchor, old_job, old_issue, old_run = binding[:4]
            require(isinstance(anchor, str) and os.path.isabs(anchor)
                    and os.path.realpath(anchor) == anchor
                    and isinstance(old_job, str) and _PINNED_JOB_ID.fullmatch(old_job)
                    and type(old_issue) is int and old_issue > 0
                    and isinstance(old_run, str) and RUN_ID.fullmatch(old_run),
                    "protected binding is invalid")
            number_key = (anchor, _pinned_job_number(old_job))
            issue_key = (anchor, old_issue)
            run_key = (anchor, old_run)
            require(number_key not in numbers and issue_key not in issues and run_key not in runs,
                    "protected bindings conflict")
            numbers.add(number_key)
            issues.add(issue_key)
            runs.add(run_key)
            if checkout == anchor:
                disposition = binding[4] if len(binding) == 5 else "held"
                selected.append((anchor, old_job, old_issue, old_run, disposition))
        return selected
    except (OSError, TypeError, ValueError) as exc:
        raise ValidationError("protected effect binding is invalid") from exc


def require_unprotected_effect(root, *, job_id=None, issue=None, run_id=None):
    """Refuse effects for code-pinned identities, without reading a sidecar."""
    bindings = _protected_bindings(root)
    if not bindings:
        return
    require(job_id is not None or issue is not None or run_id is not None,
            "protected effect subject is unavailable")
    require(job_id is None or isinstance(job_id, str) and _PINNED_JOB_ID.fullmatch(job_id),
            "protected job subject is invalid")
    require(issue is None or type(issue) is int and issue > 0,
            "protected issue subject is invalid")
    require(run_id is None or isinstance(run_id, str) and RUN_ID.fullmatch(run_id),
            "protected run subject is invalid")
    number = _pinned_job_number(job_id) if job_id is not None else None
    for _, old_job, old_issue, old_run, disposition in bindings:
        retired_number = disposition == "retired" and number == _pinned_job_number(old_job)
        require(job_id != old_job and not retired_number and issue != old_issue and run_id != old_run,
                "protected job requires separate reconciliation")


def protected_checkout(root):
    """Whether this checkout has an independently code-pinned protected subject."""
    return bool(_protected_bindings(root))


def _retired_bindings(root):
    return [binding for binding in _protected_bindings(root) if binding[4] == "retired"]


def retired_job_numbers(root):
    """Return checkout-local reserved numbers without loading the job store."""
    return {_pinned_job_number(job_id) for _, job_id, _, _, _ in _retired_bindings(root)}


def retired_issue_numbers(root):
    return {issue for _, _, issue, _, _ in _retired_bindings(root)}


def require_unretired_record(root, job):
    """Reject retired issue, retry lineage or run bindings on a loaded record."""
    retired = _retired_bindings(root)
    if not retired:
        return
    issue, retry = job.get("issue"), job.get("retry_of")
    require(type(issue) is int and issue > 0, "protected issue subject is invalid")
    require(retry is None or isinstance(retry, str) and _PINNED_JOB_ID.fullmatch(retry),
            "protected retry subject is invalid")
    retry_number = _pinned_job_number(retry) if retry is not None else None
    run_id = None
    if "admission" in job:
        admission = job["admission"]
        identity = admission.get("identity") if isinstance(admission, dict) else None
        run_id = identity.get("run") if isinstance(identity, dict) else None
        require(isinstance(run_id, str) and RUN_ID.fullmatch(run_id),
                "protected admission run subject is invalid")
    for _, old_job, old_issue, old_run, _ in retired:
        require(issue != old_issue and retry_number != _pinned_job_number(old_job) and run_id != old_run,
                "protected job requires separate reconciliation")


def protected_capacity_subjects(root, jobs):
    """Keep held jobs busy; missing or changed identity never frees a held slot."""
    bindings = _protected_bindings(root)
    if not bindings:
        return []
    require(isinstance(jobs, list) and all(isinstance(job, dict) for job in jobs),
            "protected capacity state is invalid")
    protected = []
    for _, old_job, old_issue, _, disposition in bindings:
        if disposition == "retired":
            continue
        matches = [job for job in jobs if job.get("id") == old_job]
        require(len(matches) == 1 and type(matches[0].get("issue")) is int
                and matches[0]["issue"] == old_issue and matches[0].get("pipeline") == "nominated"
                and isinstance(matches[0].get("stage"), str) and bool(matches[0]["stage"]),
                "protected job capacity evidence is unavailable or changed")
        protected.append(old_job)
    return protected


def require_unprotected_worktree(root, job_id, worktree):
    """Do not let another subject point its effects at a protected worktree."""
    if not _protected_bindings(root):
        return
    require_unprotected_effect(root, job_id=job_id)
    require(isinstance(worktree, str) and os.path.isabs(worktree),
            "protected worktree subject is invalid")
    expected = os.path.join(os.path.realpath(os.fspath(root)), ".worktrees", job_id)
    require(os.path.realpath(worktree) == expected, "protected worktree subject changed")


def require_unprotected_run(root, run):
    """Check all run subject identifiers before initiating controller effects."""
    if not protected_checkout(root):
        return
    require(isinstance(run, dict), "protected run subject is invalid")
    scenario = run.get("scenario")
    scenarios = run.get("scenarios")
    job = None
    if isinstance(scenario, str) and isinstance(scenarios, dict) and isinstance(scenarios.get(scenario), dict):
        job = scenarios[scenario].get("job")
    require_unprotected_effect(root, job_id=job, issue=run.get("issue"), run_id=run.get("id"))
    grant = run.get("grant")
    if grant is not None:
        require(isinstance(grant, dict), "protected run grant is invalid")
        if "target_job" in grant:
            require(isinstance(grant["target_job"], str), "protected job subject is invalid")
            require_unprotected_effect(root, job_id=grant["target_job"])
    if isinstance(scenarios, dict):
        for row in scenarios.values():
            if isinstance(row, dict) and row.get("job") is not None:
                require_unprotected_effect(root, job_id=row["job"])


def run_policy(run):
    try:
        if "model_policy" in run:
            require("model" not in run, "validation binding mixes scalar and role models")
            return check_nominated_policy(run["model_policy"])
        return nominated_policy({"single_issue_model": run.get("model")})
    except ValueError as exc:
        raise ValidationError("validation model policy is missing or invalid") from exc


def model_binding(run):
    run_policy(run)
    return ({"model_policy": copy.deepcopy(run["model_policy"])} if "model_policy" in run
            else {"model": run["model"]})


def matching_model_binding(run, evidence):
    expected = model_binding(run)
    try:
        return model_binding(evidence) == expected
    except ValidationError:
        return False


def new_run(repository, operator, issue, model, base, check, *, mode=None, genesis_id=None):
    require(isinstance(repository, str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository),
            "repository must be owner/name")
    require(isinstance(operator, str) and bool(operator.strip()), "operator is required")
    require(type(issue) is int and issue > 0, "issue must be a positive integer")
    binding = model_binding({"model_policy": model} if isinstance(model, dict) else {"model": model})
    require(isinstance(base, str) and bool(base.strip()), "base branch is required")
    require(isinstance(check, dict) and isinstance(check.get("name"), str)
            and bool(check["name"].strip()) and type(check.get("app_id")) is int
            and check["app_id"] > 0, "required check and app are required")
    require(mode in (None, ORDINARY), "unknown validation mode")
    require(genesis_id is None or (isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id)),
            "state genesis id is invalid")
    run = {
        "version": 2, "id": uuid.uuid4().hex,
        "repository": repository, "operator": operator, "issue": issue,
        **binding, "base": base, "check": check,
        "scenario": "failing-check", "cursor": 0,
        "status": "PAUSED", "pending": None, "active": None, "history": [],
        "scenarios": {"failing-check": {"result": "UNKNOWN", "job": None},
                      "success": {"result": "UNKNOWN", "job": None}},
        "dashboard": "UNKNOWN", "blocker": None,
        "presentation": {"usage": None, "checkpoints": {}, "blocker_code": None},
    }
    if mode == ORDINARY:
        run.update(mode=mode, scenario=mode, scenarios={mode: {"result": "UNKNOWN", "job": None}})
    if genesis_id is not None:
        # Optional run-level binding to the local state genesis (plan 08-06). A run built without it
        # has exactly the keys it always had.
        run["genesis_id"] = genesis_id
    return run


def require_genesis(run, genesis_id):
    """Refuse a run that is not bound to the given, already verified local state genesis id.

    Only a nomination-bound caller asks; legacy runs never call this and are unchanged."""
    require(isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id) is not None,
            "state genesis id is invalid")
    require(isinstance(run, dict) and run.get("genesis_id") == genesis_id,
            "run is not bound to the state genesis")


def require_first_creation(run, operation):
    """Refuse any recorded create, including a pre-dispatch refusal; never replay."""
    if operation != "create":
        return
    history = run.get("history")
    require(isinstance(history, list)
            and all(isinstance(item, dict) and isinstance(item.get("operation"), str)
                    and bool(item["operation"]) for item in history),
            "creation history is unavailable or invalid")
    require(not any(item.get("operation") == "create" for item in history),
            "prior creation requires inspection; do not replay")


def propose(run, operation, scenario, context):
    require(run["active"] is None, "an interrupted action requires inspection")
    require(run["status"] == "PAUSED", "validation is blocked; inspect before recovery")
    require(run["pending"] is None, "an action is already pending")
    require(scenario in run["scenarios"], "unknown validation scenario")
    require(isinstance(operation, str) and bool(operation), "operation is required")
    require(isinstance(context, dict), "action context must be an object")
    require_first_creation(run, operation)
    details = {
        "id": uuid.uuid4().hex, "operation": operation, "scenario": scenario,
        "run": run["id"], "repository": run["repository"], "operator": run["operator"],
        "issue": run["issue"], **model_binding(run), "base": run["base"],
        "check": copy.deepcopy(run["check"]), "checkout": run.get("checkout"),
        "context": copy.deepcopy(context),
    }
    if run["version"] == 3:
        details["cursor"] = run["cursor"]
    if run.get("mode") == ORDINARY:
        details.update(mode=ORDINARY, grant_digest=run["grant"]["digest"])
    run["pending"] = {**details, "digest": evidence_digest(details)}
    run["status"] = "PAUSED"
    return run["pending"]


def begin(run, approval, current_context, *, grant_digest=None, derived=None):
    require(run["active"] is None, "an interrupted action requires inspection")
    require(run["status"] == "PAUSED", "validation is blocked; inspect before recovery")
    pending = run["pending"]
    require(isinstance(pending, dict), "no action is pending")
    require_first_creation(run, pending.get("operation"))
    if derived is not None:
        require(run.get("mode") == ORDINARY and grant_digest is None and approval is None,
                "derived authority is only for ordinary bookkeeping and scoped reads")
    elif grant_digest is None:
        require(isinstance(approval, dict) and approval.get("approved") is True
                and approval.get("action_id") == pending["id"]
                and approval.get("digest") == pending["digest"],
                "approval does not match the pending action")
    else:
        require(run["version"] == 3 and run.get("mode") != ORDINARY
                and run["grant"]["digest"] == grant_digest,
                "grant does not match the pending action")
    details = {key: value for key, value in pending.items() if key != "digest"}
    require(evidence_digest(details) == pending["digest"], "pending action was modified")
    require(all(pending.get(key) == run.get(key) for key in
                ("repository", "operator", "issue", "base", "check", "scenario", "checkout"))
            and matching_model_binding(run, pending)
            and pending["run"] == run["id"], "validation identity changed")
    require(current_context == pending["context"], "pending action inputs changed")
    require(not any(item.get("id") == pending["id"] for item in run["history"]),
            "action was already used")
    if run["version"] == 3:
        require(pending.get("cursor") == run["cursor"], "pending action slot changed")
        if run.get("mode") == ORDINARY:
            require(pending.get("mode") == ORDINARY
                    and pending.get("grant_digest") == run["grant"]["digest"],
                    "ordinary action scope changed")
        pending["authority"] = (derived if derived is not None else
                                {"grant": grant_digest} if grant_digest is not None else
                                {"human": pending["id"]})
    run["active"] = pending
    run["pending"] = None
    run["status"] = "RUNNING"
    run["presentation"]["blocker_code"] = None
    return pending


def finish(run, outcome, *, blocker=None):
    action = run["active"]
    require(isinstance(action, dict), "no action is active")
    require(outcome in {"confirmed", "uncertain", "refused"}, "invalid action outcome")
    require(outcome == "confirmed" or isinstance(blocker, str) and blocker.strip(),
            "failed or uncertain actions require an explicit blocker")
    run["history"].append({**action, "outcome": outcome})
    run["active"] = None
    run["status"] = "PAUSED" if outcome == "confirmed" else "BLOCKED"
    run["blocker"] = blocker if outcome != "confirmed" else None


@contextmanager
def open_directory(path):
    """Open each directory component without following workspace symlinks."""
    path = Path(os.path.abspath(path))
    if sys.platform == "darwin" and len(path.parts) > 1 and path.parts[1] in ("var", "tmp"):
        # macOS itself aliases /var and /tmp to /private.
        alias = Path("/") / path.parts[1]
        if alias.is_symlink() and os.readlink(alias) == f"private/{alias.name}":
            path = Path("/private") / path.relative_to("/")
    fd = os.open("/", DIR_FLAGS)
    try:
        for part in path.parts[1:]:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _owner_only(metadata):
    return metadata.st_uid == os.getuid() and metadata.st_mode & 0o077 == 0


def read_regular(directory, name, limit, *, private=False):
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        require(stat.S_ISREG(metadata.st_mode), "validation input must be a regular file")
        require(not private or _owner_only(metadata), "validation input must be owner-only")
        require(metadata.st_size <= limit, "validation input is too large")
        content = stream.read(limit + 1)
        require(len(content) <= limit, "validation input is too large")
        return content


def write_private(directory, name, content, *, replace=True):
    if replace:
        try:
            metadata = os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            require(stat.S_ISREG(metadata.st_mode) and _owner_only(metadata),
                    "validation output must be an owner-only regular file")
    temporary = f".validation-{uuid.uuid4().hex}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(temporary, flags, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        if replace:
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        else:
            os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory,
                    follow_symlinks=False)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


def _read_run(directory, name):
    try:
        data = json.loads(read_regular(directory, name, MAX_RUN_BYTES, private=True))
    except (OSError, ValueError) as exc:
        raise ValidationError("run record is unavailable or invalid") from exc
    require(isinstance(data, dict) and type(data.get("version")) is int
            and data["version"] in (1, 2, 3) and isinstance(data.get("id"), str)
            and RUN_ID.fullmatch(data["id"]), "invalid validation run")
    if "mode" in data:
        require(data["mode"] == ORDINARY and data["version"] == 3
                and data.get("scenario") == ORDINARY
                and isinstance(data.get("scenarios"), dict) and set(data["scenarios"]) == {ORDINARY},
                "invalid ordinary validation run")
    return data


def read_run(path):
    """Read an atomic snapshot without creating or acquiring a write lock."""
    path = Path(path)
    with open_directory(path.parent) as directory:
        return _read_run(directory, path.name)


@contextmanager
def locked_run(path, *, nonblocking=False, expose_lock=False):
    """Lock a run; an exposed descriptor is coordination, never authorization."""
    path = Path(path)
    require(type(nonblocking) is bool and type(expose_lock) is bool, "invalid run lock options")
    with open_directory(path.parent) as directory:
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(path.name + ".lock", flags, 0o600, dir_fd=directory)
        with os.fdopen(fd, "r+") as lock:
            metadata = os.fstat(lock.fileno())
            require(stat.S_ISREG(metadata.st_mode) and _owner_only(metadata),
                    "run lock must be an owner-only regular file")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
            except BlockingIOError as exc:
                raise ValidationError("validation run is active; inspect before recovery") from exc
            run = _read_run(directory, path.name)
            held = {"path": os.path.abspath(path), "fd": lock.fileno(), "active": True}
            token = _RUN_LOCK.set(held)
            try:
                # Closing this descriptor releases the lock only when no inherited
                # copy remains; explicitly unlocking here would release the child's
                # shared open-file-description lock too.
                yield (run, lock.fileno()) if expose_lock else run
            finally:
                held["active"] = False
                _RUN_LOCK.reset(token)


def require_current_run_lock(path):
    """Require the current in-process lock context, not an environment reference."""
    path = Path(path)
    held = _RUN_LOCK.get()
    require(held is not None and held["active"] is True and held["path"] == os.path.abspath(path),
            "validation run lock is not held by this context")
    try:
        descriptor = os.fstat(held["fd"])
        with open_directory(path.parent) as directory:
            current = os.stat(path.name + ".lock", dir_fd=directory, follow_symlinks=False)
        require(stat.S_ISREG(descriptor.st_mode) and _owner_only(descriptor)
                and (descriptor.st_dev, descriptor.st_ino) == (current.st_dev, current.st_ino)
                and stat.S_ISREG(current.st_mode), "validation run lock changed")
    except OSError as exc:
        raise ValidationError("validation run lock is unavailable") from exc
    return held["fd"]


@contextmanager
def local_risk_create_dispatch(path, run):
    """Scope the controller entry point; this is not same-user isolation."""
    require_current_run_lock(path)
    action = run.get("active")
    require(_CREATE_DISPATCH.get() is None and isinstance(action, dict)
            and run.get("status") == "RUNNING" and action.get("operation") == "create",
            "local-risk create dispatch is unavailable")
    permit = {"path": Path(path), "run": run, "action": action}
    token = _CREATE_DISPATCH.set(permit)
    try:
        yield
    finally:
        _CREATE_DISPATCH.reset(token)


def require_local_risk_create_dispatch(run):
    permit = _CREATE_DISPATCH.get()
    require(isinstance(permit, dict) and permit["run"] is run
            and permit["action"] is run.get("active"),
            "local-risk create requires the locked controller dispatch")
    require_current_run_lock(permit["path"])


def save_run(path, run, *, replace=True):
    path = Path(path)
    data = (json.dumps(run, indent=2) + "\n").encode()
    require(len(data) <= MAX_RUN_BYTES, "validation record is too large")
    with open_directory(path.parent) as directory:
        write_private(directory, path.name, data, replace=replace)
