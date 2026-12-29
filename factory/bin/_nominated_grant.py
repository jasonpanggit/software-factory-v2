"""Closed run-scoped authority for the bounded nominated sandbox pilot."""

import copy
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import uuid
from collections import Counter
from contextlib import ExitStack
from contextvars import ContextVar
from pathlib import Path, PurePosixPath

from _config import load_config
from _intake_admission import REVISION, accepted_intake, staged_run
from _nominated_preflight import SANDBOX
from _nominated_usage import report_usage
from _nominated_validation import ACCEPTED_STEPS, FIRST, ORDINARY_STEPS, RETRY, ROLES, WRITE_FLAG, current_job, ordinary_steps
from _proof import evidence_digest
from _validation_state import (ACCEPTED_HOOKS, DECISION_REF, MAX_RUN_BYTES, ORDINARY, RUN_ID, PreDispatchRefused,
                               ValidationError,
                               matching_model_binding, open_directory, read_regular, require,
                               read_run, require_current_run_lock, require_first_creation, run_policy, write_private)
from _worktree import FAILURE_MARKER, FAILURE_MARKER_CONTENT, WorktreeError, git, inspect_worktree, names, text

GRANTED = {
    "failing-check": frozenset((
        "preflight", "create", "intake", "route", "advance-spec", "spec-writer", "advance-build",
        "builder", "inject-marker", "candidate", "advance-gate", "committed-gate", "remote-check",
        "publish", "park", "verify-failure",
    )),
    "success": frozenset((
        "retry", "intake", "route", "advance-spec", "spec-writer", "advance-build", "builder",
        "candidate", "advance-gate", "committed-gate", "remote-check", "reviewer-code",
        "advance-approve", "approver", "publish", "merge", "verify-success",
    )),
}
RUNNER_CHECKS = frozenset(("runner-before", "runner-after"))
PROTECTED = RUNNER_CHECKS | {"publish", "retry", "merge"}
CHECKS_HANDOFF = "HANDOFF: checks-only/v1"
STEPS = {"failing-check": FIRST, "success": RETRY}
ROLE_FLAGS = {role: ["model_calls", WRITE_FLAG[role]] for role in sorted(ROLES)}
INPUT_KEYS = ("factory_files", "controller_files", "entry_point", "dashboard_asset")
IDENTITY = ("repository", "operator", "issue", "base", "check", "checkout")
SOURCE_PATHS = {"fixture/arithmetic.py", "fixture/test_arithmetic.py"}
SOURCE_PATHS_FIELD = "source_paths"
SHA256 = re.compile(r"[0-9a-f]{64}")
SHA = re.compile(r"[0-9a-f]{40}")
LOCAL_RISK_LAUNCHES = ("preflight", "intake", "spec-writer", "builder", "reviewer-code", "approver")
LOCAL_RISK_EFFECTS = ("credential-access", "command-execution", "data-write-or-transmission",
                      "role-and-reviewer-influence", "uncontained-effects")
# One-run operator acceptance of configured Copilot hooks for maintainer-accepted
# intake. It is bound to this issue and the four admitted roles only.
ACCEPTED_HOOK_ISSUE = 31
ACCEPTED_HOOK_LAUNCHES = ("spec-writer", "builder", "reviewer-code", "approver")
# A nomination bound by factory/bin/nominate: the exact block keys, the values copied to the job
# record (all but the allowlist path) and the acceptance reference that ties the operator's decision
# to the comment.
NOMINATION_KEYS = ("repository_id", "issue", "comment_id", "author_id", "author_login", "created_at",
                   "allowlist")
NOMINATION_PROVENANCE = NOMINATION_KEYS[:-1]
NOMINATION_REFERENCE = "nomination-comment-"
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}")
_CREATE_ATTEMPT = ContextVar("nominated_create_attempt", default=None)


def pinned_inputs(context):
    return {key: context[key] for key in INPUT_KEYS}


def nomination_provenance(block):
    return {key: block[key] for key in NOMINATION_PROVENANCE}


def _nomination_block(grant, admission):
    """A strictly validated copy of grant["nomination"], or None for a grant that has none.

    An admission grant whose reference names a nomination comment must carry the block, so removing
    the block on its own is refused."""
    if "nomination" not in grant:
        require(not admission or not accepted_intake(grant)["reference"].startswith(NOMINATION_REFERENCE),
                "nomination binding is missing or altered")
        return None
    block = grant["nomination"]
    require(admission and isinstance(block, dict) and set(block) == set(NOMINATION_KEYS)
            and all(type(block[key]) is int and block[key] > 0
                    for key in ("repository_id", "issue", "comment_id", "author_id", "created_at"))
            and isinstance(block["author_login"], str) and LOGIN.fullmatch(block["author_login"])
            and isinstance(block["allowlist"], str) and os.path.isabs(block["allowlist"])
            and block["issue"] == grant.get("issue")
            and accepted_intake(grant)["reference"] == f"{NOMINATION_REFERENCE}{block['comment_id']}",
            "nomination binding is missing or altered")
    return dict(block)


def _file_hash(path):
    require(path.is_file() and not path.is_symlink(), "attested provider input is not a regular file")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def provider_context(root, attested_files):
    """Check launch inputs without running the CLI or any hook."""
    executable = shutil.which("copilot")
    require(executable is not None, "Copilot CLI is unavailable")
    cli = Path(executable).resolve(strict=True)
    home = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot").resolve(strict=True)
    manifests = set()
    for directory in (home / "hooks", root / ".github" / "hooks"):
        require(not directory.is_symlink(), "hook directory is a symlink")
        manifests.update(str(path) for path in directory.glob("*.json"))
    files = sorted(manifests | set(attested_files))
    require(all(Path(name).is_absolute() and Path(name).resolve(strict=True) == Path(name)
                for name in files), "hook inputs must be canonical files")
    return {"name": "github-copilot", "cli": str(cli),
            "cli_sha256": _file_hash(cli), "home": str(home), "manifests": sorted(manifests),
            "hook_files": {name: _file_hash(Path(name)) for name in files}}


def _no_duplicate_keys(pairs):
    require(len({key for key, _ in pairs}) == len(pairs), "receipt contains duplicate keys")
    return dict(pairs)


def _private_object(path, *, unique=False):
    try:
        with open_directory(path.parent) as directory:
            raw = read_regular(directory, path.name, 65536, private=True)
        value = json.loads(raw, object_pairs_hook=_no_duplicate_keys) if unique else json.loads(raw)
    except (OSError, ValueError) as exc:
        raise ValidationError("gate receipt or run grant is unavailable or invalid") from exc
    require(isinstance(value, dict), "gate receipt and run grant must be objects")
    return value, hashlib.sha256(raw).hexdigest()


def _digest(value, pattern=SHA256):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _bounded(value, maximum):
    return type(value) is int and 0 < value <= maximum


def _selected_source_paths(grant):
    """Return the exact configured paths and whether the grant supplied them."""
    if SOURCE_PATHS_FIELD not in grant:
        return set(SOURCE_PATHS), False

    paths = grant[SOURCE_PATHS_FIELD]
    require(type(paths) is list and bool(paths)
            and all(type(path) is str for path in paths),
            "grant source paths must be a nonempty list of strings")
    require(len(set(paths)) == len(paths), "grant source paths must be unique")
    for path in paths:
        pure = PurePosixPath(path)
        require(path != FAILURE_MARKER and not pure.is_absolute()
                and str(pure) == path
                and all(part not in ("", ".", "..") for part in path.split("/"))
                and "\\" not in path and "\x00" not in path
                and "\n" not in path and "\r" not in path,
                "grant source path is not a canonical POSIX repository-relative path")
    return set(paths), True


def _check_selected_files(worktree, paths):
    """Reject symlinked, non-regular, missing, or escaping selected paths."""
    for name in paths:
        selected = worktree.joinpath(*name.split("/"))
        current = worktree
        parts = name.split("/")
        for index, part in enumerate(parts):
            current = current / part
            metadata = current.lstat()
            require(not stat.S_ISLNK(metadata.st_mode),
                    "selected candidate path contains a symlink")
            if index < len(parts) - 1:
                require(stat.S_ISDIR(metadata.st_mode),
                        "selected candidate parent is not a directory")

        resolved = selected.resolve(strict=True)
        try:
            resolved.relative_to(worktree)
        except ValueError as exc:
            raise ValidationError("selected candidate path resolves outside the assigned worktree") from exc
        require(stat.S_ISREG(metadata.st_mode),
                "selected candidate path must be a regular file")


def _marker_exception_slot(run, operation):
    """Return whether this is one of the exact first-attempt marker guard slots."""
    scenario = "failing-check"
    sequence = STEPS[scenario]
    eligible = ("runner-after", "candidate", "publish")
    if run.get("scenario") != scenario or operation not in eligible:
        return False
    if (sequence.count("inject-marker") != 1
            or any(sequence.count(item) != 1 for item in eligible)):
        return False
    cursor = sequence.index(operation)
    return (type(run.get("cursor")) is int and run["cursor"] == cursor
            and sequence.index("inject-marker") < cursor)


def _require_confirmed_marker(run, job, worktree, *, committed_head=None):
    """Require the one grant-bound confirmed injection and its exact marker bytes."""
    sequence = STEPS["failing-check"]
    injection_cursor = sequence.index("inject-marker")
    history = run.get("history")
    require(type(history) is list, "first-attempt marker history is unavailable")
    events = [item for item in history if isinstance(item, dict)
              if item.get("operation") == "inject-marker"]
    require(len(events) == 1, "first-attempt marker requires exactly one injection history entry")
    event = events[0]
    binding = run.get("grant")
    grant_digest = binding.get("digest") if isinstance(binding, dict) else None
    require(event.get("run") == run.get("id")
            and event.get("scenario") == "failing-check"
            and event.get("cursor") == injection_cursor,
            "first-attempt marker injection history identity does not match this run")
    require(event.get("outcome") == "confirmed",
            "first-attempt marker injection history outcome is not confirmed")
    require(isinstance(grant_digest, str)
            and event.get("authority") == {"grant": grant_digest},
            "first-attempt marker injection history grant authority does not match")
    require((job.get("fixture_injection") or {}).get("status") == "confirmed",
            "first-attempt marker injection is not confirmed")

    marker_path = Path(FAILURE_MARKER)
    with open_directory(worktree / marker_path.parent) as marker_directory:
        marker_content = read_regular(
            marker_directory, marker_path.name, len(FAILURE_MARKER_CONTENT.encode()))
    require(marker_content == FAILURE_MARKER_CONTENT.encode(),
            "first-attempt marker content is unauthorized or altered")

    if committed_head is not None:
        listing = git(worktree, "ls-tree", "-z", committed_head, "--", FAILURE_MARKER).stdout
        entries = [entry for entry in listing.split(b"\0") if entry]
        require(len(entries) == 1 and b"\t" in entries[0],
                "committed first-attempt marker is missing or ambiguous")
        metadata, path = entries[0].split(b"\t", 1)
        fields = metadata.split()
        require(path == FAILURE_MARKER.encode() and len(fields) == 3
                and fields[0] == b"100644" and fields[1] == b"blob",
                "committed first-attempt marker must be a 100644 regular-file blob")
        require(git(worktree, "show", f"{committed_head}:{FAILURE_MARKER}").stdout
                == FAILURE_MARKER_CONTENT.encode(),
                "committed first-attempt marker content is unauthorized or altered")


def load_scope(path, run, grant_path, receipt_path, risk_path=None):
    root = Path(run["checkout"])
    paths = [Path(item).absolute() for item in (path, grant_path, receipt_path)]
    canonical = [item.resolve() for item in paths]
    require(len(set(canonical)) == 3 and all(not item.is_relative_to(root) for item in canonical),
            "grant, receipt and state must be distinct and outside the checkout")
    grant, digest = _private_object(paths[1])
    _, explicit_paths = _selected_source_paths(grant)
    receipt, receipt_digest = _private_object(paths[2])
    ordinary = run.get("mode") == ORDINARY
    require("hook_mode" not in grant or (ordinary and grant["hook_mode"] in ("local-risk", ACCEPTED_HOOKS)),
            "hook mode is only available to ordinary validation")
    require(grant.get("mode") == run.get("mode")
            and (ordinary or "mode" not in grant), "grant mode does not match the validation")
    require(receipt.get("gate") == "B" and receipt.get("approved") is True
            and receipt.get("operator") == run["operator"]
            and receipt.get("run_id") == grant.get("run_id")
            and receipt.get("grant_sha256") == digest,
            "Gate B does not authorize this exact run grant")
    admission = ordinary and grant.get("version") == REVISION
    require(type(grant.get("version")) is int and (admission or grant["version"] == (2 if "model_policy" in run else 1))
            and grant.get("host") == "github.com"
            and run["repository"] == SANDBOX and _digest(grant.get("run_id"), RUN_ID)
            and all(type(grant.get(key)) is type(run[key]) and grant.get(key) == run[key]
                    for key in IDENTITY)
            and matching_model_binding(run, grant)
            and grant.get("state") == str(canonical[0])
            and _digest(grant.get("base_sha"), SHA) and _digest(grant.get("issue_digest")),
            "run identity does not match the sandbox grant")
    step_options = [
        {scenario: [op for op in sequence if op in GRANTED[scenario] | optional]
         for scenario, sequence in STEPS.items()}
        for optional in (frozenset(), RUNNER_CHECKS)
    ]
    if ordinary:
        require(explicit_paths, "ordinary validation requires explicit grant source paths")
        read_only = grant.get("read_only_decision")
        require(_digest(read_only, DECISION_REF) and receipt.get("read_only_decision") == read_only,
                "ordinary validation requires a separately approved read-only scope")
        step_options = [{ORDINARY: list(ACCEPTED_STEPS if admission else ORDINARY_STEPS)}]
        role_limits = {ORDINARY: 4 if admission else 5}
        if admission:
            accepted_intake(grant)
            if grant.get("hook_mode") == ACCEPTED_HOOKS:
                require(run["issue"] == ACCEPTED_HOOK_ISSUE and risk_path is not None,
                        "accepted-hooks grant is limited to the approved issue and needs its receipt")
            else:
                require("hook_mode" not in grant and risk_path is None,
                        "maintainer intake does not allow the shared-hook grant")
        else:
            require(grant.get("hook_mode") != ACCEPTED_HOOKS,
                    "accepted-hooks is only available to maintainer-accepted intake")
            require("intake_acceptance" not in grant, "maintainer intake requires the new grant revision")
        require(grant.get("merge_readback", False) is False,
                "ordinary validation does not permit interrupted merge recovery")
        if grant.get("hook_mode") == "local-risk":
            # Conditional entry permits only the separately approved preflight
            # until confirmation; afterward the existing action decisions apply.
            require(receipt.get("conditional_preflight_only") is True,
                    "local-risk requires explicit conditional Gate B entry")
            require(run["issue"] == 30, "local-risk grant is limited to the approved issue")
            require(set(grant["source_paths"]) == SOURCE_PATHS,
                    "local-risk grant must use the exact approved fixture paths")
            require(_bounded(grant.get("usage_nano_credits"), 70_000_000_000),
                    "local-risk usage threshold exceeds the approved limit")
            require(len(set(run_policy(run)["roles"].values())) == 1,
                    "local-risk preflight requires one exact model")
            require(risk_path is not None, "local-risk acceptance is required")
            risk_file = Path(risk_path).absolute()
            risk_canonical = risk_file.resolve()
            require(risk_canonical not in canonical and not risk_canonical.is_relative_to(root),
                    "local-risk receipt must be distinct and outside the checkout")
            risk, risk_digest = _private_object(risk_file)
            require(risk.get("approved") is True and risk == {
                "approved": True, "run_id": grant["run_id"], "grant_sha256": digest,
                "operator": run["operator"], "checkout": run["checkout"], "issue": run["issue"],
                "source_paths": grant["source_paths"], "launches": list(LOCAL_RISK_LAUNCHES),
                "accepted_effects": list(LOCAL_RISK_EFFECTS),
            }, "local-risk acceptance is missing, denied or mismatched")
        elif grant.get("hook_mode") == ACCEPTED_HOOKS:
            risk_file = Path(risk_path).absolute()
            risk_canonical = risk_file.resolve()
            require(risk_canonical not in canonical and not risk_canonical.is_relative_to(root),
                    "hook acceptance receipt must be distinct and outside the checkout")
            risk, risk_digest = _private_object(risk_file, unique=True)
            require(risk.get("approved") is True and risk == {
                "approved": True, "hook_mode": ACCEPTED_HOOKS, "run_id": grant["run_id"],
                "grant_sha256": digest, "operator": run["operator"], "checkout": run["checkout"],
                "issue": run["issue"], "source_paths": grant["source_paths"],
                "launches": list(ACCEPTED_HOOK_LAUNCHES), "accepted_effects": list(LOCAL_RISK_EFFECTS),
            }, "hook acceptance is missing, denied or mismatched")
        else:
            require(risk_path is None, "local-risk receipt requires an opt-in grant")
    else:
        require(risk_path is None, "pilot validation cannot use local-risk acceptance")
        role_limits = {"failing-check": 3, "success": 5}
    flags = {role: value for role, value in ROLE_FLAGS.items() if not admission or role != "intake"}
    require(grant.get("steps") in step_options and grant.get("role_flags") == flags
            and grant.get("role_limits") == role_limits
            and all(type(value) is int for value in grant["role_limits"].values()),
            "grant steps, role limits or role write flags differ from the selected mode")
    require(type(grant.get("merge_readback", False)) is bool,
            "merge read-back policy must be explicit")
    polls = grant.get("poll") or {}
    require(isinstance(polls, dict) and set(polls) == {"reads", "seconds", "interval"}
            and _bounded(polls["reads"], 60) and _bounded(polls["seconds"], 600)
            and _bounded(polls["interval"], polls["seconds"])
            and _bounded(grant.get("usage_nano_credits"), 2**53 - 1),
            "the grant must bound poll reads, time, interval and usage")
    inputs = grant.get("inputs")
    provider = grant.get("provider")
    require(isinstance(inputs, dict) and set(inputs) == set(INPUT_KEYS)
            and isinstance(provider, dict) and provider.get("name") == "github-copilot"
            and isinstance(provider.get("hook_files"), dict),
            "trusted input or provider pins are missing")
    nomination = _nomination_block(grant, admission)
    binding = {"path": str(paths[1]), "receipt": str(paths[2]), "digest": digest,
               "receipt_digest": receipt_digest}
    if admission:
        binding.update(admission_revision=REVISION, target_job=grant["target_job"])
    if nomination is not None:
        binding["nomination"] = nomination
    if admission and grant.get("hook_mode") == ACCEPTED_HOOKS:
        binding.update(hook_mode=ACCEPTED_HOOKS, risk_receipt=str(risk_file), risk_digest=risk_digest)
    if ordinary and grant.get("hook_mode") == "local-risk":
        binding.update(hook_mode="local-risk", risk_receipt=str(risk_file), risk_digest=risk_digest)
        if "target_job" in grant:
            require(isinstance(grant["target_job"], str)
                    and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", grant["target_job"]),
                    "local-risk target job identity is invalid")
            binding["target_job"] = grant["target_job"]
    if run["version"] == 3:
        require(run.get("grant") == binding and run["id"] == grant["run_id"],
                "run grant or Gate B receipt changed")
    return grant, binding


def attach_scope(path, run, grant_path, receipt_path, risk_path=None):
    grant, binding = load_scope(path, run, grant_path, receipt_path, risk_path)
    run.update(version=3, id=grant["run_id"], grant=binding, polling={})


def _claim(path, run):
    return {"run_id": run["id"], "state": str(path.resolve()), "grant_sha256": run["grant"]["digest"]}


def claim_scope(path, run):
    """Reserve this one-run grant even if the main state file is later lost."""
    require(not os.path.lexists(path), "validation state already exists")
    name = f"validation-{run['id']}.claim"
    try:
        with open_directory(path.parent) as directory:
            write_private(directory, name, json.dumps(_claim(path, run)).encode(), replace=False)
    except FileExistsError as exc:
        raise ValidationError("run grant was already claimed; do not recreate lost state") from exc
    except (OSError, NotImplementedError, TypeError) as exc:
        # A link or its directory sync may already have succeeded.  Do not
        # infer absence from the exception or automatically retry the claim.
        raise ValidationError("run claim may be present; inspect before recovery; do not retry") from exc


def read_scope(path, run):
    binding = run["grant"]
    grant, _ = load_scope(path, run, binding["path"], binding["receipt"], binding.get("risk_receipt"))
    claim, _ = _private_object(path.with_name(f"validation-{run['id']}.claim"))
    require(claim == _claim(path, run), "run claim does not match the grant and state")
    return grant


def _durable_private_snapshot(stack, path, limit, *, private=True):
    """Keep the opened file and parent pinned through the caller's validation."""
    path = Path(path)
    directory = stack.enter_context(open_directory(path.parent))
    fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
    stack.callback(os.close, fd)

    def metadata(value):
        return (value.st_dev, value.st_ino, value.st_mode, value.st_uid, value.st_size,
                value.st_mtime_ns, value.st_ctime_ns)

    before = os.fstat(fd)
    require(stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid()
            and before.st_mode & (0o077 if private else 0o022) == 0 and before.st_size <= limit,
            "create authority file is invalid")
    data = bytearray()
    while True:
        part = os.read(fd, min(65536, limit + 1 - len(data)))
        if not part:
            break
        data.extend(part)
        require(len(data) <= limit, "create authority file is invalid")
    os.fsync(fd)
    os.fsync(directory)
    parent_identity = os.fstat(directory)

    def recheck():
        after = os.fstat(fd)
        current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        require(metadata(before) == metadata(after) == metadata(current),
                "create authority file changed")
        with open_directory(path.parent) as reopened:
            parent_now = os.fstat(reopened)
            require((parent_identity.st_dev, parent_identity.st_ino)
                    == (parent_now.st_dev, parent_now.st_ino),
                    "create authority parent changed")

    recheck()
    return bytes(data), recheck


def _strict_object(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    result = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(result, dict), "create authority file is invalid")
    return result


def fresh_create_scope(path, run, expected_grant):
    """Revalidate and sync one active local-risk create; caller holds its run lock.

    This is not same-user isolation: uncooperative processes can change inputs
    after the last check and before or during the child action.
    """
    try:
        require_current_run_lock(path)
        require(type(run.get("version")) is int and run["version"] == 3
                and isinstance(expected_grant, dict) and run.get("mode") == ORDINARY
                and run.get("scenario") == ORDINARY and run.get("status") == "RUNNING"
                and run.get("pending") is None, "create authority state is invalid")
        binding = run["grant"]
        require(binding.get("hook_mode") == "local-risk"
                and isinstance(binding.get("risk_receipt"), str),
                "create authority scope is invalid")
        require_first_creation(run, "create")
        action = run["active"]
        require(isinstance(action, dict) and action.get("operation") == "create"
                and action.get("run") == run["id"] and action.get("scenario") == ORDINARY
                and action.get("mode") == ORDINARY and type(action.get("cursor")) is int
                and action["cursor"] == run["cursor"]
                and action.get("grant_digest") == binding.get("digest")
                and action.get("authority") == {"human": action.get("id")}
                and isinstance(action.get("id"), str) and RUN_ID.fullmatch(action["id"])
                and all(type(action.get(key)) is type(run.get(key)) and action.get(key) == run.get(key)
                        for key in
                        ("repository", "operator", "issue", "base", "check", "checkout"))
                and matching_model_binding(run, action),
                "create action identity is invalid")
        decisions = action.get("decisions")
        require(all(item.get("decisions") is None or isinstance(item["decisions"], dict)
                    for item in run["history"]), "create decision history is invalid")
        require(isinstance(decisions, dict) and set(decisions) == {"create_job"}
                and isinstance(decisions["create_job"], str)
                and DECISION_REF.fullmatch(decisions["create_job"])
                and decisions["create_job"] != expected_grant.get("read_only_decision")
                and not any(decisions["create_job"] in (item.get("decisions") or {}).values()
                            for item in run["history"] if isinstance(item.get("decisions") or {}, dict)),
                "create decision is invalid")
        details = {key: value for key, value in action.items()
                   if key not in {"digest", "authority", "decisions"}}
        require(isinstance(run.get("preflight"), dict)
                and evidence_digest(details) == action.get("digest")
                and run["scenarios"][ORDINARY]["job"] is None
                and run["preflight"].get("issue_digest") == expected_grant.get("issue_digest"),
                "create action inputs are invalid")
        target = binding.get("target_job")
        require(isinstance(target, str) and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", target)
                and expected_grant.get("target_job") == target
                and isinstance(action.get("context"), dict)
                and action["context"].get("target_job") == target,
                "create target identity is invalid")
        check_preflight(run, expected_grant)
        require(any(item.get("operation") == "preflight" and item.get("outcome") == "confirmed"
                    for item in run["history"]), "create preflight is not confirmed")
        check_slot(run, "create")
        state = Path(path)
        claim = state.with_name(f"validation-{run['id']}.claim")
        paths = {"state": (state, MAX_RUN_BYTES), "claim": (claim, 65536),
                 "grant": (Path(binding["path"]), 65536),
                 "receipt": (Path(binding["receipt"]), 65536),
                 "risk": (Path(binding["risk_receipt"]), 65536)}
        with ExitStack() as stack:
            snapshots = {name: _durable_private_snapshot(stack, file, limit)
                         for name, (file, limit) in paths.items()}
            raw = {name: value[0] for name, value in snapshots.items()}
            require(_strict_object(raw["state"]) == run and _strict_object(raw["claim"]) == _claim(state, run)
                    and hashlib.sha256(raw["grant"]).hexdigest() == binding["digest"]
                    and hashlib.sha256(raw["receipt"]).hexdigest() == binding["receipt_digest"]
                    and hashlib.sha256(raw["risk"]).hexdigest() == binding["risk_digest"],
                    "create authority binding changed")
            grant = read_scope(state, run)
            require(grant == expected_grant and _strict_object(raw["grant"]) == grant,
                    "create grant changed")
            for _, recheck in snapshots.values():
                recheck()
        return grant
    except (OSError, NotImplementedError, ValueError, TypeError, KeyError, AttributeError,
            OverflowError, ValidationError) as exc:
        raise ValidationError("create authority durability check failed") from exc


class _CreateAttempt:
    __slots__ = ("state", "marker", "record", "grant", "active")

    def __init__(self, state, marker, record, grant):
        self.state, self.marker, self.record, self.grant = state, marker, record, grant
        self.active = True


def _create_marker_path(path, run):
    return Path(path).with_name(f"validation-{run['id']}-create-attempt.json")


def _create_ack_path(path, run):
    return Path(path).with_name(f"validation-{run['id']}-create-ack.json")


def reject_spent_create_attempt(path, run):
    """Treat visible attempt evidence as uncertain before further dispatch checks."""
    try:
        require_current_run_lock(path)
        require(isinstance(run.get("id"), str) and RUN_ID.fullmatch(run["id"]),
                "create attempt identity is invalid")
        marker = _create_marker_path(path, run)
        with open_directory(marker.parent) as directory:
            try:
                os.stat(marker.name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                return
        raise ValidationError("create attempt may be spent")
    except (OSError, NotImplementedError, ValueError, TypeError, KeyError, AttributeError, ValidationError) as exc:
        raise ValidationError("create attempt may be spent; inspect and do not retry") from exc


def _create_record(path, run, attempt):
    action = run["active"]
    return {"version": 1, "attempt": attempt, "run": run["id"],
            "claim": _claim(Path(path), run), "action": action["id"],
            "action_digest": action["digest"], "decision": action["decisions"]["create_job"],
            "issue": run["issue"], "issue_digest": run["preflight"]["issue_digest"],
            "target_job": run["grant"]["target_job"]}


def _write_exclusive_durable(path, value):
    """Create once and never unlink, including on partial or failed writes."""
    data = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with open_directory(path.parent) as directory:
        fd = os.open(path.name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=directory)
        try:
            remaining = memoryview(data)
            while remaining:
                written = os.write(fd, remaining)
                if written <= 0:
                    raise OSError("short exclusive record write")
                remaining = remaining[written:]
            os.fsync(fd)
            os.fsync(directory)
            opened = os.fstat(fd)
            current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            require(stat.S_ISREG(opened.st_mode) and opened.st_uid == os.getuid()
                    and opened.st_mode & 0o077 == 0 and opened.st_size == len(data)
                    and (opened.st_dev, opened.st_ino) == (current.st_dev, current.st_ino),
                    "exclusive record changed")
            os.lseek(fd, 0, os.SEEK_SET)
            require(os.read(fd, len(data) + 1) == data, "exclusive record changed")
            with open_directory(path.parent) as reopened:
                expected, actual = os.fstat(directory), os.fstat(reopened)
                require((expected.st_dev, expected.st_ino) == (actual.st_dev, actual.st_ino),
                        "exclusive record parent changed")
        finally:
            os.close(fd)


def reserve_create_attempt(path, run, grant):
    """Permanently spend this run's create attempt before starting its child."""
    if _CREATE_ATTEMPT.get() is not None:
        raise ValidationError("create attempt may be spent; inspect and do not retry")
    try:
        reject_spent_create_attempt(path, run)
        fresh_create_scope(path, run, grant)
        path = Path(path)
        marker = _create_marker_path(path, run)
        record = _create_record(path, run, uuid.uuid4().hex)
    except (OSError, NotImplementedError, ValueError, TypeError, KeyError, AttributeError, ValidationError) as exc:
        # A failed check is clean only if the held lock and marker absence can
        # still be verified. An existing or unreadable marker stays uncertain.
        reject_spent_create_attempt(path, run)
        raise PreDispatchRefused("create authority durability guard refused") from exc
    try:
        # Once the exclusive creation call is entered it may have left a file,
        # even if it reports an error; never retry or call that a clean refusal.
        _write_exclusive_durable(marker, record)
        fresh_create_scope(path, run, grant)
        with ExitStack() as stack:
            raw, recheck = _durable_private_snapshot(stack, marker, 65536)
            require(_strict_object(raw) == record, "create attempt changed")
            recheck()
        attempt = _CreateAttempt(path, marker, record, grant)
        _CREATE_ATTEMPT.set(attempt)
        return attempt
    except (OSError, NotImplementedError, ValueError, TypeError, KeyError, AttributeError, ValidationError) as exc:
        raise ValidationError("create attempt may be spent; inspect and do not retry") from exc


def abandon_create_attempt(attempt):
    """Consume only the in-process token; never remove persistent evidence."""
    if attempt is not None and _CREATE_ATTEMPT.get() is attempt:
        attempt.active = False
        _CREATE_ATTEMPT.set(None)


def _target_create_evidence(stack, root, run, target):
    root = Path(root)
    require(root.is_absolute() and str(root) == run["checkout"],
            "create target checkout changed")
    folder = root / "factory" / "jobs" / target
    job_raw, job_check = _durable_private_snapshot(stack, folder / "job.json", MAX_RUN_BYTES, private=False)
    issue_raw, issue_check = _durable_private_snapshot(stack, folder / "issue.md", MAX_RUN_BYTES, private=False)
    job = _strict_object(job_raw)
    identity = {"id": target, "issue": run["issue"], "pipeline": "nominated",
                "branch": f"factory/{target}", "worktree": str(root / ".worktrees" / target),
                "issue_url": f"https://github.com/{run['repository']}/issues/{run['issue']}"}
    require(all(type(job.get(key)) is type(value) and job.get(key) == value
                for key, value in identity.items())
            and isinstance(job.get("title"), str) and bool(job["title"].strip()),
            "created job identity changed")
    issue_text = issue_raw.decode("utf-8")
    require(issue_text.startswith(f"# Issue #{run['issue']}: {job['title']}\n")
            and "\n## Body\n\n> " in issue_text, "created issue evidence is invalid")
    identity["title"] = job["title"]
    directory_checks = []
    for folder_path in (folder.parent, folder.parent.parent):
        directory = stack.enter_context(open_directory(folder_path))
        before = os.fstat(directory)
        os.fsync(directory)
        def recheck_directory(directory=directory, before=before, folder_path=folder_path):
            with open_directory(folder_path) as reopened:
                after = os.fstat(reopened)
                require((before.st_dev, before.st_ino) == (after.st_dev, after.st_ino)
                        == (os.fstat(directory).st_dev, os.fstat(directory).st_ino),
                        "created job parent changed")
        directory_checks.append(recheck_directory)
    return {"job_identity": evidence_digest(identity), "issue_sha256": hashlib.sha256(issue_raw).hexdigest()}, \
        (job_check, issue_check, *directory_checks)


def acknowledge_create_attempt(attempt, root, run):
    """Acknowledge only this invocation's intact target, never authorize replay."""
    require(isinstance(attempt, _CreateAttempt) and _CREATE_ATTEMPT.get() is attempt and attempt.active,
            "create attempt token is unavailable")
    attempt.active = False
    _CREATE_ATTEMPT.set(None)
    try:
        persisted = read_run(attempt.state)
        fresh_create_scope(attempt.state, persisted, attempt.grant)
        target = attempt.record["target_job"]
        expected = copy.deepcopy(persisted)
        expected["scenarios"][ORDINARY]["job"] = target
        require(run == expected and _create_record(attempt.state, persisted, attempt.record["attempt"])
                == attempt.record, "create attempt state changed")
        with ExitStack() as stack:
            marker_raw, marker_check = _durable_private_snapshot(stack, attempt.marker, 65536)
            require(_strict_object(marker_raw) == attempt.record, "create attempt changed")
            evidence, checks = _target_create_evidence(stack, root, run, target)
            acknowledgement = {"version": 1, "marker_sha256": hashlib.sha256(marker_raw).hexdigest(),
                               "run": run["id"], "action": attempt.record["action"],
                               "target_job": target, "issue": run["issue"], **evidence}
            _write_exclusive_durable(_create_ack_path(attempt.state, run), acknowledgement)
            marker_check()
            for check in checks:
                check()
        return acknowledgement
    except (OSError, NotImplementedError, ValueError, TypeError, KeyError, AttributeError,
            UnicodeError, ValidationError) as exc:
        raise ValidationError("create acknowledgement is uncertain; inspect and do not retry") from exc


def read_acknowledged_create(path, root, run):
    """Verify target evidence with a fresh barrier; never authorize creation or capacity."""
    try:
        path = Path(path)
        require_current_run_lock(path)
        require(run.get("version") == 3 and run.get("mode") == ORDINARY
                and run.get("scenario") == ORDINARY and (run.get("grant") or {}).get("hook_mode") == "local-risk"
                and isinstance(run.get("history"), list), "create acknowledgement state is invalid")
        binding = run["grant"]
        grant = read_scope(path, run)
        target = binding.get("target_job")
        require(isinstance(target, str) and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", target)
                and grant.get("target_job") == target
                and run["scenarios"][ORDINARY]["job"] in (None, target),
                "create acknowledgement target changed")
        check_preflight(run, grant)
        history = run["history"]
        require(all(isinstance(item, dict)
                    and (item.get("decisions") is None or isinstance(item["decisions"], dict))
                    for item in history)
                and any(item.get("operation") == "preflight" and item.get("outcome") == "confirmed"
                        for item in history), "create acknowledgement history is invalid")
        actions = [item for item in history if item.get("operation") == "create"]
        if isinstance(run.get("active"), dict) and run["active"].get("operation") == "create":
            actions.append(run["active"])
        require(len(actions) == 1, "create acknowledgement action is invalid")
        action = actions[0]
        details = {key: value for key, value in action.items()
                   if key not in {"digest", "authority", "decisions", "outcome"}}
        decisions = action.get("decisions")
        active_action = action is run.get("active")
        require(action.get("operation") == "create" and action.get("run") == run["id"]
                and action.get("mode") == ORDINARY and action.get("scenario") == ORDINARY
                and type(action.get("cursor")) is int
                and action["cursor"] == ORDINARY_STEPS.index("create")
                and action.get("grant_digest") == binding.get("digest")
                and action.get("authority") == {"human": action.get("id")}
                and isinstance(action.get("id"), str) and RUN_ID.fullmatch(action["id"])
                and evidence_digest(details) == action.get("digest")
                and all(type(action.get(key)) is type(run.get(key)) and action.get(key) == run.get(key)
                        for key in ("repository", "operator", "issue", "base", "check", "checkout"))
                and matching_model_binding(run, action)
                and isinstance(action.get("context"), dict) and action["context"].get("target_job") == target
                and isinstance(decisions, dict) and set(decisions) == {"create_job"}
                and isinstance(decisions["create_job"], str) and DECISION_REF.fullmatch(decisions["create_job"])
                and decisions["create_job"] != grant.get("read_only_decision")
                and not any(decisions["create_job"] in (item.get("decisions") or {}).values()
                            for item in history if item is not action
                            and isinstance(item.get("decisions") or {}, dict))
                and ((active_action and run.get("status") == "RUNNING"
                      and run.get("pending") is None and run.get("cursor") == action["cursor"])
                     or (not active_action and action.get("outcome") in {"confirmed", "uncertain"})),
                "create acknowledgement action changed")
        paths = {
            "state": (path, MAX_RUN_BYTES),
            "claim": (path.with_name(f"validation-{run['id']}.claim"), 65536),
            "grant": (Path(binding["path"]), 65536), "receipt": (Path(binding["receipt"]), 65536),
            "risk": (Path(binding["risk_receipt"]), 65536),
            "marker": (_create_marker_path(path, run), 65536), "ack": (_create_ack_path(path, run), 65536),
        }
        with ExitStack() as stack:
            snapshots = {name: _durable_private_snapshot(stack, file, limit)
                         for name, (file, limit) in paths.items()}
            raw = {name: snapshot[0] for name, snapshot in snapshots.items()}
            marker = _strict_object(raw["marker"])
            attempt_id = marker.get("attempt")
            reconstructed = {**run, "active": action}
            require(isinstance(attempt_id, str) and RUN_ID.fullmatch(attempt_id)
                    and marker == _create_record(path, reconstructed, attempt_id)
                    and _strict_object(raw["state"]) == run
                    and _strict_object(raw["claim"]) == _claim(path, run)
                    and _strict_object(raw["grant"]) == grant
                    and hashlib.sha256(raw["grant"]).hexdigest() == binding["digest"]
                    and hashlib.sha256(raw["receipt"]).hexdigest() == binding["receipt_digest"]
                    and hashlib.sha256(raw["risk"]).hexdigest() == binding["risk_digest"],
                    "create acknowledgement binding changed")
            evidence, checks = _target_create_evidence(stack, root, run, target)
            expected = {"version": 1, "marker_sha256": hashlib.sha256(raw["marker"]).hexdigest(),
                        "run": run["id"], "action": action["id"], "target_job": target,
                        "issue": run["issue"], **evidence}
            require(_strict_object(raw["ack"]) == expected, "create acknowledgement changed")
            for _, recheck in snapshots.values():
                recheck()
            for recheck in checks:
                recheck()
            require_current_run_lock(path)
        return target
    except (OSError, NotImplementedError, ValueError, TypeError, KeyError, AttributeError,
            UnicodeError, ValidationError) as exc:
        raise ValidationError("create acknowledgement is unavailable; inspect and do not retry") from exc


def check_context(run, grant, current):
    if not (run.get("mode") == ORDINARY and current.get("operation") == "verify-ordinary"):
        require(current["checkout"]["tracked_base"] == grant["base_sha"],
                "locally tracked base differs from the grant")
    require(pinned_inputs(current) == grant["inputs"]
            and current["provider"] == grant["provider"],
            "trusted factory, profile or provider inputs differ from the grant")
    if run.get("preflight") is not None:
        check_preflight(run, grant)


def check_preflight(run, grant):
    preflight = run.get("preflight") or {}
    require(preflight.get("base") == grant["base_sha"]
            and preflight.get("issue_digest") == grant["issue_digest"],
            "remote base or reviewed issue differs from the grant")


def check_slot(run, operation):
    scenario, cursor = run["scenario"], run["cursor"]
    steps = ordinary_steps(run) if run.get("mode") == ORDINARY else STEPS[scenario]
    require(type(cursor) is int and 0 <= cursor < len(steps) and steps[cursor] == operation
            and not any((item.get("scenario"), item.get("cursor")) == (scenario, cursor)
                        for item in run["history"]),
            "grant slot does not match the cursor or has already been consumed")


def covers(run, grant, operation, context):
    if run.get("mode") == ORDINARY:
        return False
    if operation not in grant["steps"][run["scenario"]]:
        return False
    if operation not in RUNNER_CHECKS:
        return True
    return checks_only(context)


def checks_only(context):
    report = context.get("builder_report")
    inputs = context.get("runner_inputs")
    if not isinstance(report, str) or not isinstance(inputs, dict):
        return False
    lines = report.splitlines()
    return (lines[:2] == ["STATUS: BLOCKED", CHECKS_HANDOFF]
            and sum(line.lstrip().casefold().startswith("handoff:") for line in lines) == 1
            and inputs.get("report_digest") == evidence_digest(report))


def check_role_budget(root, run, grant):
    prior = [(item["scenario"], item["operation"]) for item in run["history"]
             if item["operation"] in ROLES]
    limits = grant["role_limits"]
    require(Counter(scenario for scenario, _ in prior)[run["scenario"]] < limits[run["scenario"]]
            and len(prior) < sum(limits.values()), "role launch limit exhausted")
    if prior or run.get("mode") == ORDINARY:
        usage = report_usage(root, run, expected_roles=prior)
        if prior:
            require(usage["status"] == "complete"
                    and usage["nano_credits"] < grant["usage_nano_credits"],
                    "prior role usage is incomplete or the usage threshold was reached")


def capabilities(root, run, grant, operation, context):
    require(covers(run, grant, operation, context),
            "operation is not in the grant")
    if operation in RUNNER_CHECKS:
        check_candidate(root, run, grant, operation)
        return {"runner_checks": True, "blocked_checks_only": True,
                "action_id": run["pending"]["id"]}
    if operation in ROLES:
        check_role_budget(root, run, grant)
        return dict.fromkeys(grant["role_flags"][operation], True)
    if operation == "candidate":
        return {"candidate": True}
    if operation == "inject-marker":
        return {"fixture_failure": True}
    if operation == "publish":
        return {"publish": True}
    if operation == "retry":
        return {"retry": True}
    if operation == "merge":
        return {"ready": True, "merge": True}
    return {}


def check_candidate(root, run, grant, operation):
    """Check positive path scope against the exact worktree or candidate."""
    job = current_job(root, run)
    require(job is not None, "candidate worktree is missing")
    worktree = Path(job["worktree"])
    base = grant["base_sha"]
    uncommitted = operation == "candidate" or operation in RUNNER_CHECKS
    try:
        require(worktree == root / ".worktrees" / job["id"]
                and worktree.resolve(strict=True) == worktree,
                "worktree is not the assigned checkout")
        selected, _ = _selected_source_paths(grant)
        if run.get("mode") == ORDINARY:
            patterns = load_config(root / "factory")["protected_paths"]
            require(not any(fnmatch.fnmatch(path, pattern) for path in selected for pattern in patterns),
                    "ordinary grant includes a protected candidate path")
        include_marker = _marker_exception_slot(run, operation)
        marker = worktree / FAILURE_MARKER
        if not include_marker:
            require(not os.path.lexists(marker), "unexpected first-attempt marker")
        if uncommitted:
            _, changed = inspect_worktree(worktree, job["branch"], base, ())
        else:
            candidate = job.get("candidate") or {}
            head = text(git(worktree, "rev-parse", "HEAD"))
            require(candidate.get("head") == head and candidate.get("base") == base
                    and (run.get("mode") != ORDINARY
                         or Path(text(git(worktree, "rev-parse", "--show-toplevel"))).resolve() == worktree)
                    and text(git(worktree, "branch", "--show-current")) == job["branch"]
                    and not git(worktree, "status", "--porcelain", "-z", "--untracked-files=all").stdout,
                    "candidate head, base or cleanliness changed")
            changed = names(git(worktree, "diff", "--no-renames", "--name-only", "-z", base, head, "--"))
        if include_marker:
            _require_confirmed_marker(run, job, worktree,
                                      committed_head=None if uncommitted else head)
        expected = selected | ({FAILURE_MARKER} if include_marker else set())
        require(changed == expected,
                "candidate paths differ from the approved fixture")
        _check_selected_files(worktree, selected)
    except (OSError, ValueError, WorktreeError) as exc:
        raise ValidationError(f"cannot verify candidate scope: {exc}") from exc
