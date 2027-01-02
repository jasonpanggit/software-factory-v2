"""Operation definitions for the supervised nominated-code validation."""

import copy
import json
import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from _config import NOMINATED_ROLES, job_policy, load_config, pinned_check_config
from _intake_admission import publication, staged_run
from _nominated_git_guard import check as guard_git, child_environment
from _proof import evidence_digest
from _validation_state import (DECISION_REF, ORDINARY, ValidationError, require,
                               require_local_risk_create_dispatch, require_unprotected_run, run_policy)
from _worktree import WorktreeError, worktree_contents


FIRST = (
    "preflight", "create", "intake", "route", "advance-spec", "spec-writer",
    "advance-build", "builder", "runner-before", "inject-marker", "runner-after",
    "candidate", "publish", "advance-gate", "committed-gate", "remote-check",
    "park", "verify-failure",
)
RETRY = (
    "retry", "intake", "route", "advance-spec", "spec-writer", "advance-build",
    "builder", "runner-before", "candidate", "publish", "advance-gate",
    "committed-gate", "remote-check", "reviewer-code", "advance-approve",
    "approver", "merge", "verify-success",
)
ORDINARY_STEPS = (
    "preflight", "create", "intake", "route", "advance-spec", "spec-writer",
    "advance-build", "builder", "runner-before", "candidate", "committed-gate",
    "publish", "advance-gate", "remote-check", "reviewer-code", "advance-approve",
    "approver", "merge", "verify-ordinary",
)
ACCEPTED_STEPS = tuple(step for step in ORDINARY_STEPS if step != "intake")


def ordinary_steps(run):
    return ACCEPTED_STEPS if staged_run(run) else ORDINARY_STEPS


ROLES = NOMINATED_ROLES
WRITE_FLAG = {"intake": "intake_write", "spec-writer": "spec_write",
              "builder": "build_write", "reviewer-code": "review_write",
              "approver": "approve_write"}
ORDINARY_APPROVALS = {
    **{role: ("model_calls", flag) for role, flag in WRITE_FLAG.items()},
    "create": ("create_job",), "advance-spec": ("prepare_worktree",),
    "runner-before": ("runner_checks", "blocked_checks_only"),
    "candidate": ("candidate",), "committed-gate": ("committed_gate",),
    "publish": ("publish", "target_check"), "merge": ("ready_merge",),
}
ORDINARY_LOCAL = frozenset(("route", "advance-build"))
ORDINARY_READBACK = frozenset(("advance-gate", "remote-check", "advance-approve", "verify-ordinary"))
CONTROLLER_FILES = (
    "_nominated_validation.py", "_nominated_runner.py", "_nominated_evidence.py",
    "_nominated_remote.py", "_nominated_auth.py", "_nominated_preflight.py",
    "_nominated_executor.py", "_nominated_usage.py", "_validation_state.py",
    "_proof.py", "_proof_cli.py", "_worktree.py", "_config.py",
    "_dashboard_proof.py", "_validation_report.py",
)
# Added only for a run whose grant binds a nomination; a run without one pins exactly what it did.
_NOMINATION_CONNECTED = ("_controller_claim.py", "_recovery_gate.py", "_retry_budget.py", "_effect_fence.py",
                         "_effect_checkpoint.py", "_nomination_authority.py", "_nomination_store.py",
                         "_nomination_queue.py")
NOMINATION_CONTROLLER_FILES = ("_nominated_comment.py", "_nomination_provenance.py", "_nominated_ledger.py",
                               "_safety_state.py", "_state_genesis.py", *_NOMINATION_CONNECTED)
NOMINATION_FACTORY_FILES = ("nominate", "_nominated_comment.py", "_nomination_provenance.py",
                            "_nominated_ledger.py", "_nominated_runner.py", "_nominated_grant.py",
                            "_nominated_validation.py", "_safety_state.py", "_state_genesis.py",
                            *_NOMINATION_CONNECTED)


def current_job(root, run):
    scenario = run["scenario"]
    job_id = run["scenarios"][scenario]["job"]
    if job_id is None:
        return None
    require(isinstance(job_id, str) and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", job_id),
            "invalid job identifier")
    folder = root / "factory" / "jobs" / job_id
    require(not folder.is_symlink() and not folder.parent.is_symlink(),
            "factory job directory must not be a symlink")
    path = folder / "job.json"
    require(not path.is_symlink(), "factory job record must not be a symlink")
    try:
        job = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ValidationError("factory job record is unavailable or invalid") from exc
    require(isinstance(job, dict) and isinstance(job.get("issue_url"), str)
            and job.get("id") == job_id and job.get("pipeline") == "nominated"
            and job.get("issue") == run["issue"]
            and job.get("issue_url", "").lower()
            == f"https://github.com/{run['repository']}/issues/{run['issue']}".lower(),
            "factory job does not match the validation run")
    if run.get("mode") == ORDINARY:
        match = re.fullmatch(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/([1-9][0-9]*)",
                             job["issue_url"])
        require(match is not None and type(job["issue"]) is int
                and match[1].lower() == run["repository"].lower() and match[2] == str(run["issue"])
                and not job.get("retry_of") and not job.get("fixture_injection")
                and type(job.get("round")) is int and job["round"] in (0, 1)
                and not (job.get("candidate") or {}).get("previous_head"),
                "ordinary validation requires a canonical issue URL and one marker-free build round")
    if "model_policy" in job or "model_policy" in run:
        try:
            require(job_policy(job) == run_policy(run), "job model policy does not match the validation run")
        except ValueError as exc:
            raise ValidationError("job has no trustworthy pinned model policy") from exc
    if staged_run(run):
        admission = publication(root / "factory" / "jobs", job)
        require(admission["identity"]["run"] == run["id"]
                and admission["identity"]["grant"] == run["grant"]["digest"]
                and admission["identity"]["checkout"] == str(root),
                "intake publication belongs to another validation run")
    return job


def file_evidence(path):
    if not path.exists() and not path.is_symlink():
        return None
    require(path.is_file() and not path.is_symlink(), "evidence file is not a regular file")
    return evidence_digest(path.read_text())


def controller_names(run):
    names = list(CONTROLLER_FILES)
    if run["version"] == 3:
        names.append("_nominated_grant.py")
        if (run.get("grant") or {}).get("hook_mode") == "local-risk" or staged_run(run):
            names.append("_nominated_git_guard.py")
        if staged_run(run):
            names.append("_intake_admission.py")
        if (run.get("grant") or {}).get("nomination"):
            names.extend(NOMINATION_CONTROLLER_FILES)
    return names


def check_dispatch_parity(root, run):
    """Refuse before child dispatch if its controller inputs differ."""
    root = Path(root)
    controller = Path(__file__).resolve().parent
    source = controller.parent.parent
    paths = [Path("factory") / "bin" / name for name in controller_names(run)]
    paths += [Path("tests") / "nominated_validation.py", Path("factory") / "dashboard.html"]

    def read_input(base, relative):
        require(not base.is_symlink(), "dispatch controller inputs are unavailable")
        path = base
        for component in relative.parts:
            path = path / component
            require(not path.is_symlink(), "dispatch controller inputs are unavailable")
        require(path.is_file(), "dispatch controller inputs are unavailable")
        return path.read_bytes()

    try:
        for path in paths:
            require(read_input(source, path) == read_input(root, path),
                    "dispatch controller inputs do not match")
    except OSError as exc:
        raise ValidationError("dispatch controller inputs are unavailable") from exc


def checkout_context(root, run):
    """Bind actions to a local checkout, its origin and locally recorded base."""
    require_unprotected_run(root, run)
    try:
        root = root.resolve(strict=True)
    except OSError as exc:
        raise ValidationError("validation checkout is unavailable") from exc

    def git(*args):
        guard_git(root)
        try:
            result = subprocess.run(["git", *args], cwd=root, capture_output=True,
                                    text=True, check=False)
        except OSError as exc:
            raise ValidationError("cannot inspect validation checkout") from exc
        require(result.returncode == 0, "cannot inspect validation checkout")
        return result.stdout.strip()

    require(Path(git("rev-parse", "--show-toplevel")).resolve() == root,
            "validation path must be the checkout root")
    origin = git("remote", "get-url", "origin")
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)"
                         r"([^/]+/[^/]+?)(?:\.git)?", origin)
    require(match is not None and match.group(1).lower() == run["repository"].lower(),
            "checkout origin does not match the validation repository")
    base = git("rev-parse", "--verify", f"refs/remotes/origin/{run['base']}^{{commit}}")
    require(re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", base),
            "locally recorded base commit is invalid")
    return {"checkout": str(root), "repository": match.group(1), "tracked_base": base}


def context(root, run, operation):
    """Capture inputs that must remain unchanged between presentation and use."""
    require_unprotected_run(root, run)
    factory = root / "factory"
    job = current_job(root, run)
    paths = [factory / "config.json", factory / "checks.sh"]
    paths += [factory / "bin" / name for name in
              ("job", "dispatch", "route", "gate", "_worktree.py", "_config.py",
               "_proof.py", "_proof_cli.py")]
    if run["version"] == 3:
        roles = ROLES - {"intake"} if staged_run(run) else ROLES
        paths.extend(root / ".github" / "agents" / f"factory-nominated-{role}.agent.md"
                     for role in sorted(roles))
        paths.extend(factory / "bin" / name for name in ("_nominated_evidence.py", "_validation_state.py"))
        if (run.get("grant") or {}).get("hook_mode") == "local-risk":
            paths.extend(factory / "bin" / name for name in (
                "_nominated_git_guard.py", "_nominated_runner.py", "_nominated_grant.py",
                "_nominated_validation.py", "_nominated_remote.py", "_nominated_usage.py",
                "_nominated_preflight.py", "_nominated_auth.py", "_nominated_executor.py",
                "_dashboard_proof.py", "_validation_report.py"))
    elif operation in ROLES:
        paths.append(root / ".github" / "agents" / f"factory-nominated-{operation}.agent.md")
    result = {"scenario": run["scenario"], "operation": operation,
              "factory_files": {str(path.relative_to(root)): file_evidence(path) for path in paths},
              "preflight": copy.deepcopy(run.get("preflight"))}
    if staged_run(run):
        result["factory_files"]["factory/bin/_intake_admission.py"] = file_evidence(
            factory / "bin" / "_intake_admission.py")
        result["factory_files"]["factory/bin/_nominated_git_guard.py"] = file_evidence(
            factory / "bin" / "_nominated_git_guard.py")
    if (run.get("grant") or {}).get("nomination"):
        for name in NOMINATION_FACTORY_FILES:
            result["factory_files"][f"factory/bin/{name}"] = file_evidence(factory / "bin" / name)
    if (operation == "create" and run.get("mode") == ORDINARY
            and (staged_run(run) or (run.get("grant") or {}).get("hook_mode") == "local-risk")):
        target = run["grant"].get("target_job")
        require(isinstance(target, str) and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", target),
                "local-risk creation requires a reviewed target job identity")
        result["target_job"] = target
    if "model_policy" in run:
        try:
            binding = pinned_check_config((factory / "config.json").read_text(), run_policy(run))
        except (OSError, ValueError) as exc:
            raise ValidationError("factory configuration is unavailable or invalid") from exc
        result["factory_files"]["factory/config.json"] = evidence_digest(binding)
    result["checkout"] = checkout_context(root, run)
    require(all(value is not None for value in result["factory_files"].values()),
            "required factory or agent profile file is missing")
    controller = Path(__file__).resolve().parent
    result["controller_files"] = {name: file_evidence(controller / name) for name in controller_names(run)}
    require(all(value is not None for value in result["controller_files"].values()),
            "required validation controller file is missing")
    entry = controller.parent.parent / "tests" / "nominated_validation.py"
    result["entry_point"] = file_evidence(entry)
    require(result["entry_point"] is not None, "validation entry point is missing")
    result["dashboard_asset"] = file_evidence(controller.parent / "dashboard.html")
    require(result["dashboard_asset"] is not None, "validation dashboard asset is missing")
    if run["scenario"] == "success" and operation in {"retry", "merge", "verify-success"}:
        first = copy.deepcopy(run)
        first["scenario"] = "failing-check"
        result["first_attempt"] = context(root, first, "first-attempt-evidence")
    if job is not None:
        folder = factory / "jobs" / job["id"]
        records = {}
        for path in sorted(folder.rglob("*")):
            require(not path.is_symlink(), "job evidence contains a symlink")
            if path.is_file() and path.name != ".lock":
                digest = hashlib.sha256()
                with path.open("rb") as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(chunk)
                records[str(path.relative_to(folder))] = digest.hexdigest()
        result["job"] = job["id"]
        result["job_evidence"] = records
        result["branch"] = job["branch"]
        result["head"] = (job.get("candidate") or {}).get("head")
        if operation == "merge":
            result["merge_pr"] = job.get("pr")
            result["merge_method"] = load_config(factory)["merge_method"]
            if run.get("mode") == ORDINARY:
                require(result["merge_method"] == "merge", "ordinary proof requires the reviewed merge method")
        worktree = Path(job["worktree"])
        if staged_run(run) and job["admission"]["effect"] == "not-started":
            require(not worktree.exists() and not worktree.is_symlink(),
                    "unstarted intake must not already have a worktree")
        if run.get("mode") == ORDINARY and operation not in {"intake", "route", "advance-spec"}:
            require(worktree == root / ".worktrees" / job["id"] and worktree.is_dir(),
                    "ordinary action requires the assigned worktree")
        if worktree.exists():
            require(not (root / ".worktrees").is_symlink() and not worktree.is_symlink()
                    and worktree.resolve() == (root / ".worktrees" / job["id"]).resolve(),
                    "job worktree does not match its assigned path")
            try:
                result["worktree"] = worktree_contents(worktree.resolve())
            except WorktreeError as exc:
                raise ValidationError(f"cannot fingerprint worktree: {exc}") from exc
            for name, args in {
                "git_head": ["rev-parse", "HEAD"],
                "git_branch": ["branch", "--show-current"],
                "git_index_status": ["status", "--porcelain", "--untracked-files=all"],
                "git_base": ["rev-parse", f"origin/{run['base']}"],
            }.items():
                guard_git(worktree)
                command = subprocess.run(["git", *args], cwd=worktree, capture_output=True,
                                         text=True, check=False)
                require(command.returncode == 0, f"cannot read {name}")
                result[name] = command.stdout.strip()
        if operation in {"runner-before", "runner-after"}:
            report_path = folder / "build.md"
            require(report_path.is_file() and not report_path.is_symlink(),
                    "builder report is unavailable or invalid")
            result["builder_report"] = report_path.read_text()
            code, output = execute_command(root, [
                sys.executable, str(factory / "bin" / "job"), "runner-inputs", job["id"],
            ])
            require(code == 0, "could not read exact runner-check inputs")
            try:
                result["runner_inputs"] = json.loads(output)
            except ValueError as exc:
                raise ValidationError("runner-check inputs are invalid") from exc
    return result


def next_operation(root, run):
    by_scenario = {"failing-check": FIRST, "success": RETRY, ORDINARY: ordinary_steps(run)}
    require(run["scenario"] in by_scenario
            and (run["scenario"] == ORDINARY) == (run.get("mode") == ORDINARY),
            "unknown or mismatched validation scenario")
    steps = by_scenario[run["scenario"]]
    cursor = run["cursor"]
    require(type(cursor) is int and 0 <= cursor < len(steps), "validation cursor is invalid")
    operation = steps[cursor]
    if operation in {"runner-before", "runner-after"}:
        job = current_job(root, run)
        require(job is not None, "validation job is missing")
        report = root / "factory" / "jobs" / job["id"] / "build.md"
        try:
            line = report.read_text().splitlines()[:1]
        except OSError as exc:
            raise ValidationError("builder report is unavailable or invalid") from exc
        require(line in (["STATUS: READY"], ["STATUS: BLOCKED"]), "builder report is unavailable or invalid")
        if line == ["STATUS: READY"]:
            return "skip-runner-check"
    return operation


def child_approval(run, job, operation, approval, runner_inputs=None):
    identity = {"job": job["id"], "issue": run["issue"], "repository": run["repository"],
                "operator": run["operator"]}
    if operation in ROLES:
        flag = WRITE_FLAG[operation]
        require(approval.get("model_calls") is True, "separate model invocation permission is required")
        require(approval.get(flag) is True, f"separate {flag} permission is required")
        policy = run_policy(run)
        bindings = {"role": operation, "model_policy": policy} if "model_policy" in run else {}
        result = {**identity, **bindings, "model": policy["roles"][operation], "model_calls": True, flag: True}
        active = run.get("active")
        if ((run.get("grant") or {}).get("hook_mode") == "local-risk" or staged_run(run)) and active is not None:
            require(active.get("operation") == operation, "role approval does not match the active action")
            result.update(action_id=active["id"], action_digest=active["digest"],
                          decisions=copy.deepcopy(active.get("decisions")))
        return result
    if operation in {"runner-before", "runner-after"}:
        require(approval.get("blocked_checks_only") is True
                and approval.get("runner_checks") is True,
                "runner checks require explicit checks-only attestation")
        require(isinstance(runner_inputs, dict), "runner inputs are unavailable")
        return {**identity, "runner_checks": True, "blocked_checks_only": True,
                "authorization_id": approval["action_id"], "inputs": runner_inputs}
    if operation == "inject-marker":
        require(approval.get("fixture_failure") is True, "failure marker requires explicit authorization")
        return {**identity, "fixture_failure": True, "scenario": "failing-check"}
    if operation == "publish":
        require(approval.get("publish") is True, "publication requires explicit authorization")
        return {**identity, "publish": True, "branch": job["branch"], "head": job["candidate"]["head"]}
    if operation == "merge":
        require(approval.get("ready") is True and approval.get("merge") is True,
                "ready and merge each require explicit authorization")
        result = {**identity, "ready": True, "merge": True, "pr": job["pr"],
                  "branch": job["branch"], "head": job["candidate"]["head"]}
        active = run.get("active")
        if run["version"] == 3 and active and active["operation"] == "merge":
            result["action_id"] = active["id"]
            result["action_digest"] = active["digest"]
        return result
    return None


def validate_authorization(root, run, operation, approval, action_context):
    """Reject missing operation-specific permissions before recording a start."""
    for action in ("candidate", "retry"):
        if operation == action:
            require(approval.get(action) is True, f"separate {action} permission is required")
    if operation in ROLES | {"runner-before", "runner-after", "inject-marker", "publish", "merge"}:
        job = current_job(root, run)
        require(job is not None, "validation job is missing")
        child_approval(run, job, operation, approval, action_context.get("runner_inputs"))


def ordinary_decisions(run, operation, approval):
    flags = ORDINARY_APPROVALS[operation]
    decisions = approval.get("decisions") if isinstance(approval, dict) else None
    require(isinstance(decisions, dict) and set(decisions) == set(flags)
            and all(isinstance(ref, str) and DECISION_REF.fullmatch(ref)
                    for ref in decisions.values())
            and len(set(decisions.values())) == len(flags),
            "separate ordinary operation decisions are required")
    used = {ref for item in run["history"] for ref in (item.get("decisions") or {}).values()}
    require(used.isdisjoint(decisions.values()), "ordinary operation decision was already used")
    return decisions


def execute_command(root, argv):
    from _nominated_runner import controller_child_environment

    guard_git(root)
    try:
        environment = controller_child_environment(argv, root, child_environment())
        result = subprocess.run(argv, cwd=root, env=environment, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise ValidationError(f"could not start {Path(argv[0]).name}: {type(exc).__name__}") from exc
    return result.returncode, result.stdout


def factory_operation(root, run, operation, approval, invoke=execute_command):
    require_unprotected_run(root, run)
    """Invoke only fixed factory commands; all errors require inspection."""
    if operation in {"verify-failure", "verify-success", "verify-ordinary"}:
        from _nominated_remote import verify_failure, verify_ordinary, verify_success
        {"verify-failure": verify_failure, "verify-success": verify_success,
         "verify-ordinary": verify_ordinary}[operation](root, run)
        return
    factory = root / "factory"
    binary = factory / "bin"
    job = current_job(root, run)
    if operation == "skip-runner-check":
        return
    if operation == "create":
        require(not staged_run(run), "maintainer intake must use atomic controller admission")
        command = [sys.executable, str(binary / "job"), "create", "--nominated", str(run["issue"])]
        if "model_policy" in run:
            command += ["--expect-model-policy", json.dumps(run_policy(run))]
        if run.get("mode") == ORDINARY and (run.get("grant") or {}).get("hook_mode") == "local-risk":
            require_local_risk_create_dispatch(run)
            digest = (run.get("preflight") or {}).get("issue_digest")
            require(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest),
                    "nominated issue binding is unavailable")
            target = ((run.get("active") or {}).get("context") or {}).get("target_job")
            require(isinstance(target, str) and target == run["grant"].get("target_job")
                    and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", target),
                    "nominated target job binding is unavailable")
            command += ["--expect-issue-digest", digest, "--expect-job-id", target]
    elif operation == "retry":
        previous = run["scenarios"]["failing-check"]["job"]
        require(isinstance(previous, str) and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", previous),
                "first-attempt job is missing")
        command = [sys.executable, str(binary / "job"), "retry", previous]
    else:
        require(job is not None, "validation job is missing")
        if operation == "remote-check" and run["scenario"] == "failing-check":
            require(job.get("remote_gate") != "FAIL",
                    "a prior failed check requires inspection, not automatic replay")
        commands = {
            "route": [binary / "route", job["id"]],
            "advance-spec": [binary / "job", "advance", job["id"], "spec"],
            "advance-build": [binary / "job", "advance", job["id"], "build"],
            "candidate": [binary / "job", "candidate", job["id"]],
            "advance-gate": [binary / "job", "advance", job["id"], "gate"],
            "committed-gate": [binary / "gate", job["id"]],
            "remote-check": [binary / "job", "advance", job["id"], "review"],
            "park": [binary / "job", "park-check", job["id"]],
            "advance-approve": [binary / "job", "advance", job["id"], "approve"],
        }
        if operation in ROLES:
            command = [binary / "dispatch", job["id"], operation]
        elif operation in {"runner-before", "runner-after"}:
            command = [binary / "job", "runner-check", job["id"]]
        elif operation == "inject-marker":
            command = [binary / "job", "inject-sandbox-failure", job["id"]]
        elif operation == "publish":
            command = [binary / "job", "publish", job["id"]]
        elif operation == "merge":
            command = [binary / "job", "merge-nominated", job["id"]]
        else:
            require(operation in commands, "unsupported factory operation")
            command = commands[operation]
        if operation == "remote-check" and run["version"] == 3 and run.get("mode") != ORDINARY:
            command += ["--expect-check", "FAIL" if run["scenario"] == "failing-check" else "PASS"]
        command = [sys.executable, *(str(value) for value in command)]

    runner_inputs = None
    child = child_approval(run, job, operation, approval) if job and operation in ROLES else None
    if operation in ROLES:
        from _proof_cli import TOKEN_NAMES
        code, output = invoke(root, [sys.executable, str(binary / "dispatch"), job["id"],
                                     operation, "--print"])
        try:
            argv = json.loads(output)
        except ValueError as exc:
            raise ValidationError("cannot verify dispatch credential protection") from exc
        protected = [item.partition("=")[2].split(",") for item in argv
                     if isinstance(item, str) and item.startswith("--secret-env-vars=")] if isinstance(argv, list) else []
        require(code == 0 and len(protected) == 1 and set(TOKEN_NAMES) <= set(protected[0]),
                "dispatch does not protect the Copilot credential from shell and MCP")
    if operation in {"runner-before", "runner-after"}:
        code, output = invoke(root, [sys.executable, str(binary / "job"), "runner-inputs", job["id"]])
        require(code == 0, "could not read exact runner-check inputs")
        try:
            runner_inputs = json.loads(output)
        except ValueError as exc:
            raise ValidationError("runner-check inputs are invalid") from exc
        expected = (run.get("active") or {}).get("context", {}).get("runner_inputs")
        require(runner_inputs == expected, "runner-check inputs changed after approval")
    if child is None and job:
        child = child_approval(run, job, operation, approval, runner_inputs)
    if child is None:
        code, output = invoke(root, command)
    else:
        with tempfile.TemporaryDirectory(prefix="factory-validation-approval-") as directory:
            path = Path(directory) / "approval.json"
            path.write_text(json.dumps(child))
            if operation in ROLES:
                command += ["--authorization", str(path)]
            else:
                command.append(str(path))
            code, output = invoke(root, command)
    if operation in {"create", "retry"}:
        require(code == 0 and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", output.strip()),
                "factory job creation was not confirmed")
        if operation == "create" and run.get("mode") == ORDINARY \
                and (run.get("grant") or {}).get("hook_mode") == "local-risk":
            require(output.strip() == run["grant"].get("target_job"),
                    "factory job identity was not confirmed")
        run["scenarios"][run["scenario"]]["job"] = output.strip()
        return
    if operation == "remote-check" and run["scenario"] == "failing-check" and code != 0:
        job = current_job(root, run)
        require(job.get("remote_gate") == "FAIL", "expected exact-head failure was not confirmed")
        return
    if code == 1 and run.get("mode") == ORDINARY and operation in {"committed-gate", "remote-check"}:
        from _nominated_evidence import ConfirmedMismatch, report_at_head
        candidate = job["candidate"]
        if operation == "committed-gate":
            gate = factory / "jobs" / job["id"] / "round-1" / "checks.md"
            failed = report_at_head(gate.read_text(), "GATE: FAIL", candidate["head"])
            evidence = {"local_gate": "FAIL"}
        else:
            failed = current_job(root, run).get("remote_gate") == "FAIL"
            evidence = {"remote_check": "FAIL"}
        if failed:
            raise ConfirmedMismatch("a required ordinary check failed", evidence)
    require(code == 0, f"{operation} did not complete successfully; inspect before recovery")
