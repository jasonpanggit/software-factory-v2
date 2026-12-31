"""The one setup step existing tests gained in Phase 11 (D-10): safety state in a temporary HOME and a session
claim with its token. It runs the real product code, patches no check, and never calls `acquire` or `reset_claim`.
"""

import contextlib
import io
import os
import runpy
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

BIN = Path(__file__).resolve().parents[1] / "factory" / "bin"
sys.path.insert(0, str(BIN))  # before any product import: some test modules load this helper first

import _controller_claim

STATE_RECORD = ".software-factory-record.json"  # _safety_state.RECORD_NAME


def github_origin(checkout, repository, *, push_url=None):
    """Make `checkout` a git repository whose origin is `repository` on GitHub; with `push_url`, git rewrites
    that URL back to a local repository. Returns the path."""
    checkout = Path(checkout)
    checkout.mkdir(parents=True, exist_ok=True)

    def git(*args, allowed=(0,)):
        result = subprocess.run(["git", *args], cwd=checkout, capture_output=True, text=True, check=False)
        if result.returncode not in allowed:
            raise AssertionError(f"git {args[0]} failed in a test checkout: {result.stderr}")
        return result.returncode

    if not (checkout / ".git").exists():
        git("init", "-q")
    url = f"https://github.com/{repository}.git"
    missing = git("config", "--get", "remote.origin.url", allowed=(0, 1))
    git("remote", "add" if missing else "set-url", "origin", url)
    if push_url is not None:
        git("config", f"url.{push_url}.insteadOf", url)
    return checkout


def _set_environment(case, name, value):
    patcher = patch.dict(os.environ, {name: value})
    patcher.start()
    case.addCleanup(patcher.stop)


def hold_controller(case, *, checkout, repository, repository_id=990001, home=None):
    """Hold `repository` for `checkout` in a temporary HOME, adopt the session in this process and set its token
    in the environment until `case` cleans up. Returns the token. Without `home`, the HOME is new and is patched
    into the environment too; with `home`, the caller's processes must run with that HOME."""
    if home is None:
        temporary = tempfile.TemporaryDirectory()
        case.addCleanup(temporary.cleanup)
        home = Path(temporary.name).resolve()
        _set_environment(case, "HOME", str(home))
    home = Path(home).resolve()
    case.assertTrue(home.is_relative_to(Path(tempfile.gettempdir()).resolve()))  # never the operator's HOME
    target = {"repository_id": repository_id, "repository": repository}
    with patch.dict(os.environ, {"HOME": str(home)}):  # the job functions read HOME from the environment
        job = runpy.run_path(str(BIN / "job"))["main"].__globals__
        if not os.path.lexists(home / STATE_RECORD):
            with tempfile.TemporaryDirectory() as empty, contextlib.redirect_stdout(io.StringIO()), \
                    patch("time.time", return_value=1):  # every dated fixture comment is newer than setup
                job["FACTORY"] = Path(empty)  # no earlier .local-state of the real checkout
                job["cmd_state_setup"](repository_id, repository)
        with job["controller_state"]() as (_, state_root, found, genesis_id):
            case.assertEqual(found, target)
            if not _controller_claim.claim_recorded(state_root):
                _controller_claim.create_session_record(state_root, target, genesis_id=genesis_id)
            token = _controller_claim.new_token()
            digest = _controller_claim.session_digest(token)
            _controller_claim.start_session(
                state_root, target, digest, clock=lambda: int(time.time()),
                checkout=str(Path(checkout).resolve()), pins=_controller_claim.code_digest(BIN),
                may_start=lambda _: True)
    _controller_claim.adopt_session(state_root, target, digest, home=str(home))
    case.addCleanup(_controller_claim.forget_session)
    _set_environment(case, "FACTORY_CONTROLLER", token)
    return token


def claim_after(case, owner, method, checkout_of, *, repository):
    """Patch `owner.method` so that each call is followed by `hold_controller` for `checkout_of(*args)`."""
    original = getattr(owner, method)

    def wrapper(*args, **kwargs):
        result = original(*args, **kwargs)
        hold_controller(case, checkout=checkout_of(*args), repository=repository)
        return result

    patcher = patch.object(owner, method, wrapper)
    patcher.start()
    case.addCleanup(patcher.stop)
