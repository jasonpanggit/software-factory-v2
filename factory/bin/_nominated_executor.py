"""Execute a single approved validation action in an account-bound context."""

import copy
import os
import re
import runpy
import subprocess
import time
from contextlib import nullcontext

from _intake_admission import LOCK_FD, accepted_intake, identity, staged_run
from _nominated_auth import bound_environment
from _nominated_git_guard import action_binding, check as guard_git_boundary, child_environment, provider_environment
from _nominated_grant import (abandon_create_attempt, acknowledge_create_attempt, fresh_create_scope,
                              read_scope, reject_spent_create_attempt, reserve_create_attempt)
from _nominated_preflight import preflight
from _nominated_validation import ROLES, check_dispatch_parity, current_job, factory_operation, file_evidence
from _proof_cli import acp_has_model
from _validation_state import (ORDINARY, PreDispatchRefused, ValidationError,
                               local_risk_create_dispatch, require, require_unprotected_run, run_policy)

PREFLIGHT_BUDGET = 45
PREFLIGHT_TIMEOUT = 10
PREFLIGHT_RETRY_DELAY = 1


def command(root, argv, environment=None, *, timeout=None, before_dispatch=None):
    from _nominated_runner import controller_child_environment

    guard_git_boundary(root)
    if before_dispatch is not None:
        before_dispatch()
    try:
        options = {} if timeout is None else {"timeout": timeout}
        child = child_environment(environment)
        if child is not None and LOCK_FD in child:
            options["pass_fds"] = (int(child[LOCK_FD]),)
        child = controller_child_environment(argv, root, child)
        result = subprocess.run(argv, cwd=root, env=child, capture_output=True,
                                text=True, check=False, **options)
    except subprocess.TimeoutExpired as exc:
        raise ValidationError("factory action timed out without confirmation") from exc
    except OSError as exc:
        raise ValidationError("factory action could not start") from exc
    return result.returncode, result.stdout


def _read_preflight(root, label, argv, deadline, *, attempts=2):
    require(label in {"issue", "protection", "base"}, "unknown read-only preflight step")
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0"} if label == "base" else None
    for attempt in range(attempts):
        remaining = deadline - time.monotonic()
        require(remaining > 0, f"read-only preflight {label} failed: budget exhausted")
        if argv and argv[0] == "git":
            guard_git_boundary(root)
        try:
            result = subprocess.run(argv, cwd=root, env=environment, capture_output=True,
                                    text=True, check=False, timeout=min(remaining, PREFLIGHT_TIMEOUT))
        except subprocess.TimeoutExpired:
            failure = "timeout"
        except OSError:
            raise ValidationError(f"read-only preflight {label} failed: could not start") from None
        else:
            if result.returncode == 0:
                return result.stdout
            http = re.search(r"\(HTTP (\d{3})\)\s*$", result.stderr, re.MULTILINE)
            if label == "base":
                http = re.search(r"requested URL returned error: (\d{3})\s*$", result.stderr, re.MULTILINE)
            if http:
                status = int(http[1])
                require(status in {502, 503, 504}, f"read-only preflight {label} failed: HTTP {status}")
                failure = f"HTTP {status}"
            elif re.search(r"Could not resolve host:|connection reset by peer|"
                           r"connection timed out|i/o timeout", result.stderr, re.IGNORECASE):
                failure = "transport error"
            else:
                raise ValidationError(f"read-only preflight {label} failed: nonzero exit")
        if attempt + 1 == attempts or deadline - time.monotonic() <= PREFLIGHT_RETRY_DELAY:
            raise ValidationError(f"read-only preflight {label} failed: {failure}; no more retries")
        time.sleep(PREFLIGHT_RETRY_DELAY)


def with_job_intake(root, grant, operation, *args, **kwargs):
    script = root / "factory" / "bin" / "job"
    require(file_evidence(script) == grant["inputs"]["factory_files"]["factory/bin/job"]
            and file_evidence(script) is not None, "reviewed intake job command changed")
    try:
        job = runpy.run_path(str(script))
    except SystemExit as exc:
        raise ValidationError("reviewed job command could not load") from exc
    try:
        return job[operation](*args, **kwargs)
    except (SystemExit, job["Refused"]) as exc:
        raise ValidationError("local intake job operation refused; inspect before retrying") from exc
    finally:
        job["close_intake_locks"]()


def perform(root, run, operation, approval):
    require_unprotected_run(root, run)
    require(run.get("mode") != ORDINARY or staged_run(run),
            "older ordinary runs are read-only; do not replay")
    return _perform(root, run, operation, approval)


def _perform(root, run, operation, approval):
    require_unprotected_run(root, run)
    # The role subprocess alone receives the bound credential; factory checks
    # do not receive an additional token from this controller.
    ordinary = run.get("mode") == ORDINARY
    local_risk = ordinary and (run.get("grant") or {}).get("hook_mode") == "local-risk"
    admitted = staged_run(run)
    require(not admitted or operation != "intake", "maintainer-accepted intake cannot launch a role")
    if admitted:
        state, _, _ = action_binding()
        grant = read_scope(state, run)
        check_dispatch_parity(root, run)
        if operation == "route":
            factory_operation(root, run, operation, approval, command)
            return
    acp_launch_begun = False
    binding = None
    attempt = None
    if local_risk:
        try:
            binding = action_binding()
        except ValidationError as exc:
            if operation == "create":
                raise ValidationError("create attempt state is unavailable; inspect before recovery") from exc
            raise PreDispatchRefused("local-risk action binding is unavailable") from exc
        if operation == "create":
            reject_spent_create_attempt(binding[0], run)
        if operation != "preflight":
            try:
                check_dispatch_parity(root, run)
            except ValidationError as exc:
                if operation == "create":
                    reject_spent_create_attempt(binding[0], run)
                raise PreDispatchRefused("dispatch controller parity is unavailable") from exc

    def guard_git():
        if local_risk:
            from _nominated_runner import _require_no_git_hooks
            _require_no_git_hooks(root)
            job = current_job(root, run)
            if job is not None:
                worktree = root / ".worktrees" / job["id"]
                if worktree.exists():
                    _require_no_git_hooks(worktree)

    def read_only(where, label, argv):
        if label == "base":
            guard_git()
        if ordinary:
            return _read_preflight(where, label, argv, deadline, attempts=1)
        return _read_preflight(where, label, argv, deadline)

    def scoped_model_probe(where, environment, *, model):
        nonlocal acp_launch_begun
        from _nominated_runner import LaunchAlreadyReserved, check_launch_boundary, reserve_launch
        check_launch_boundary(where, "preflight", "before-acp")
        environment = provider_environment(environment)
        try:
            reserve_launch("preflight", "acp")
        except LaunchAlreadyReserved:
            # A prior reservation may already have reached the launcher.
            acp_launch_begun = True
            raise
        # From the call boundary onward a process may have started, even if
        # startup or a subsequent check raises before its effects are known.
        acp_launch_begun = True
        try:
            return acp_has_model(where, environment, model=model)
        finally:
            check_launch_boundary(where, "preflight", "after-acp")

    try:
        options = {"model_probe": scoped_model_probe} if local_risk and operation == "preflight" else {}
        environment = bound_environment(run, root=root, check_model=operation == "preflight" and not admitted,
                                        **options)
        deadline = time.monotonic() + PREFLIGHT_BUDGET
        if operation == "preflight":
            preflight(root, run, read_only)
            return
        require(isinstance(run.get("preflight"), dict), "account-bound preflight is missing")
        if operation not in {"verify-success", "verify-ordinary"}:
            latest = copy.deepcopy(run)
            preflight(root, latest, read_only)
            require(latest["preflight"] == run["preflight"],
                    "issue, base, check or preflight inputs changed")
            if admitted:
                require(latest["intake_snapshot"] == run["intake_snapshot"],
                        "accepted intake snapshot changed")
    except ValidationError as exc:
        if local_risk and operation == "preflight" and acp_launch_begun:
            raise ValidationError("local-risk preflight was not confirmed") from exc
        if local_risk and operation == "create":
            reject_spent_create_attempt(binding[0], run)
        raise PreDispatchRefused(str(exc)) from exc
    except OSError:
        if local_risk and operation == "preflight" and acp_launch_begun:
            raise ValidationError("local-risk preflight was not confirmed") from None
        if local_risk and operation == "create":
            reject_spent_create_attempt(binding[0], run)
        raise PreDispatchRefused("could not read pre-dispatch inputs") from None
    except Exception as exc:
        if local_risk and operation == "preflight" and acp_launch_begun:
            raise ValidationError("local-risk preflight was not confirmed") from exc
        raise
    if admitted and operation == "create":
        expected = identity(run, run["active"])
        acceptance = accepted_intake(grant)
        require(expected["job"] == grant["target_job"] == run["active"]["context"]["target_job"]
                and expected["issue_digest"] == grant["issue_digest"],
                "accepted intake disagrees with the approved create action")
        check_dispatch_parity(root, run)
        result = with_job_intake(root, grant, "cmd_create", run["issue"], nominated=True,
                                 issue=run["intake_snapshot"], operator_login=run["operator"],
                                 expected_policy=run_policy(run), expected_issue_digest=expected["issue_digest"],
                                 expected_job_id=expected["job"], admission=(expected, acceptance))
        require(result == expected["job"], "accepted local admission was not confirmed")
        run["scenarios"][run["scenario"]]["job"] = result
        return
    if admitted and operation == "advance-spec":
        with_job_intake(root, grant, "start_intake_effect", run["scenarios"][ORDINARY]["job"])
    if operation in ROLES:
        def invoke(where, argv):
            guard_git()
            return command(where, argv, environment)
    else:
        def invoke(where, argv):
            guard_git()
            if ordinary and operation in {"advance-gate", "remote-check", "advance-approve"}:
                return command(where, argv, timeout=PREFLIGHT_BUDGET)
            if local_risk and operation == "create":
                def verify_create():
                    nonlocal attempt
                    try:
                        state, action_id, digest = binding
                        active = run.get("active") or {}
                        require(active.get("id") == action_id and active.get("digest") == digest,
                                "create action binding changed")
                        grant = read_scope(state, run)
                        fresh_create_scope(state, run, grant)
                    except (ValidationError, OSError, TypeError, ValueError, KeyError) as exc:
                        reject_spent_create_attempt(binding[0], run)
                        raise PreDispatchRefused("create authority durability guard refused") from exc
                    attempt = reserve_create_attempt(state, run, grant)
                return command(where, argv, before_dispatch=verify_create)
            return command(where, argv)
    try:
        guard_git()
        scope = local_risk_create_dispatch(binding[0], run) \
            if local_risk and operation == "create" else nullcontext()
        with scope:
            factory_operation(root, run, operation, approval, invoke)
        if local_risk and operation == "create":
            acknowledge_create_attempt(attempt, root, run)
    finally:
        abandon_create_attempt(attempt)
