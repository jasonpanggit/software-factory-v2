"""Recheck ordinary Git hook and monitor policy at controller Git boundaries.

The child marker only propagates a guard; it never grants authority or accepts
hook risk. It is installed only for an already authorized controller action.
"""

import os
import re
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from _intake_admission import LOCK_FD, staged_run
from _validation_state import RUN_ID, ValidationError, require, require_current_run_lock

_ROOT = ContextVar("nominated_git_guard_root", default=None)
_STATE = ContextVar("nominated_git_guard_state", default=None)
_RUN = ContextVar("nominated_git_guard_run", default=None)
_CHILD_ROOT = "FACTORY_NOMINATED_GIT_GUARD_ROOT"
_CHILD_STATE = "FACTORY_NOMINATED_ACTION_STATE"
_CHILD_ACTION = "FACTORY_NOMINATED_ACTION_ID"
_CHILD_DIGEST = "FACTORY_NOMINATED_ACTION_DIGEST"


def active():
    return _ROOT.get() is not None or _CHILD_ROOT in os.environ


def _inspect(directory):
    try:
        monitor = subprocess.run(["git", "config", "--get", "core.fsmonitor"], cwd=directory,
                                 capture_output=True, check=False)
        require(monitor.returncode == 1 or
                (monitor.returncode == 0 and
                 monitor.stdout.decode("utf-8").strip().lower() in {"false", "no", "off", "0"}),
                "ordinary validation cannot authorize a configured Git filesystem monitor")
        result = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-path", "hooks"],
                                cwd=directory, capture_output=True, check=False)
        require(result.returncode == 0, "could not verify ordinary Git hook scope")
        hooks = Path(result.stdout.decode("utf-8").strip())
        require(hooks.is_absolute() and not hooks.is_symlink(),
                "ordinary Git hooks directory is not verified")
        if hooks.exists():
            require(hooks.is_dir() and not any(
                not entry.name.endswith(".sample") and (entry.is_symlink() or entry.stat().st_mode & 0o111)
                for entry in hooks.iterdir()), "ordinary validation cannot authorize active Git hooks")
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValidationError("could not verify ordinary Git hook scope") from exc


@contextmanager
def scope(root, state_path=None, run=None):
    try:
        root = Path(root)
        require(root.is_absolute() and root.resolve(strict=True) == root, "guard checkout is not canonical")
    except (OSError, ValueError) as exc:
        raise ValidationError("guard checkout is unavailable") from exc
    token = _ROOT.set(root)
    state_token = _STATE.set(Path(state_path).absolute() if state_path is not None else None)
    run_token = _RUN.set(run)
    try:
        yield
    finally:
        _RUN.reset(run_token)
        _STATE.reset(state_token)
        _ROOT.reset(token)


def check(directory):
    """Apply the guard when running under a scoped parent or guarded child."""
    try:
        root = _ROOT.get()
        if root is None:
            value = os.environ.get(_CHILD_ROOT)
            if value is None:
                return
            root = Path(value)
            require(root.is_absolute() and root.resolve(strict=True) == root, "guard checkout is not canonical")
        directory = Path(directory)
        require(directory.is_absolute() and directory.resolve(strict=True) == directory,
                "guard action directory is not canonical")
    except (OSError, ValueError) as exc:
        raise ValidationError("guard action directory is unavailable") from exc
    _inspect(root)
    if directory != root:
        require(directory.is_relative_to(root), "guard action directory is outside the checkout")
        _inspect(directory)


def child_environment(environment=None):
    """Propagate only the guard to controller children, not to unrelated callers."""
    root = _ROOT.get()
    if root is None:
        return environment
    values = dict(os.environ if environment is None else environment)
    state, run = _STATE.get(), _RUN.get()
    values[_CHILD_ROOT] = str(root)
    values.pop(LOCK_FD, None)
    if state is not None and run is not None:
        action = run.get("active")
        if isinstance(action, dict):
            values.update({_CHILD_STATE: str(state), _CHILD_ACTION: action["id"],
                           _CHILD_DIGEST: action["digest"]})
            if staged_run(run):
                values[LOCK_FD] = str(require_current_run_lock(state))
    return values


def action_binding():
    """Return a scoped state/action reference; the reference is not authority."""
    state, run = _STATE.get(), _RUN.get()
    if state is not None and run is not None:
        action = run.get("active") or {}
        require(run.get("status") == "RUNNING" and run.get("pending") is None,
                "guarded action is not active")
        values = (str(state), action.get("id"), action.get("digest"))
    else:
        values = (os.environ.get(_CHILD_STATE), os.environ.get(_CHILD_ACTION), os.environ.get(_CHILD_DIGEST))
    require(all(isinstance(value, str) and value for value in values)
            and Path(values[0]).is_absolute() and RUN_ID.fullmatch(values[1])
            and re.fullmatch(r"[a-f0-9]{64}", values[2]),
            "guarded child action binding is unavailable")
    return Path(values[0]), values[1], values[2]


def provider_environment(environment):
    """Keep internal action references, and the controller session, out of hook-capable provider processes."""
    values = dict(environment)
    for key in (_CHILD_ROOT, _CHILD_STATE, _CHILD_ACTION, _CHILD_DIGEST, LOCK_FD,
                "FACTORY_CONTROLLER", "FACTORY_CONTROLLER_COMMAND"):
        values.pop(key, None)
    return values
