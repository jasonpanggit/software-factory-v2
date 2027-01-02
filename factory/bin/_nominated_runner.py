"""Persistence boundary for a supervised nominated-validation action."""

import functools
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack, contextmanager, nullcontext, suppress
from datetime import datetime, timezone
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from _config import non_model_config
from _dashboard_proof import capture_ui_snapshot, dashboard_asset, observe_checkpoint
from _effect_checkpoint import (CheckpointRefused, bind_digest, configure as configure_checkpoint, effect_checkpoint,
                                effect_name, reset as reset_checkpoint)
from _intake_admission import (REVISION, accepted_intake, active_action, check_action, identity as intake_identity,
                               staged_run)
from _nominated_comment import Source
from _nominated_evidence import ConfirmedMismatch
from _nominated_git_guard import action_binding, provider_environment, scope as git_guard_scope
from _nominated_grant import (NOMINATION_REFERENCE, PROTECTED, STEPS, capabilities, check_candidate, check_context,
                              check_role_budget, check_preflight, check_slot, checks_only, covers,
                              fresh_create_scope, nomination_provenance, pinned_inputs, provider_context, read_scope,
                              reject_spent_create_attempt, _nomination_block, _private_object,
                              _selected_source_paths)
from _nominated_remote import read_interrupted_merge, sample_pending_check
from _nominated_usage import report_usage
from _nominated_validation import (ORDINARY_APPROVALS, ORDINARY_LOCAL, ORDINARY_READBACK,
                                   ROLES, child_approval, context, current_job, execute_command, next_operation, ordinary_steps,
                                   ordinary_decisions, validate_authorization)
from _proof import evidence_digest
from _proof_cli import TOKEN_NAMES
from _validation_report import (checkpoint_action, checkpoint_verdict, checkpoints_for, expected_cards,
                                persist_screenshot, refresh_report, verdicts)
from _validation_state import (ACCEPTED_HOOKS, DECISION_REF, HOOK_MODES, MAX_RUN_BYTES, ORDINARY, RUN_ID,
                               PreDispatchRefused, ValidationError, begin, finish,
                               locked_run, matching_model_binding, new_run, open_directory, protected_checkout,
                               propose, read_run, read_regular, require, require_unprotected_run, save_run,
                               write_private)
from _worktree import WorktreeError, git, names, text

PROOF_ERRORS = (OSError, ValueError, ValidationError, subprocess.TimeoutExpired, HTTPException)
# The operations that change nothing a nomination could authorize (classified in plan 08.2-02). Every
# other operation, including any added later, re-checks the nomination first. Listed literally so that a
# later addition to ORDINARY_READBACK does not become exempt by itself.
NOMINATION_READ_ONLY = frozenset({"preflight", "advance-gate", "remote-check", "advance-approve",
                                  "verify-ordinary"})
# Fields the operator does not write in a draft; bind_nomination adds them and never overwrites one.
NOMINATION_COMPUTED = ("nomination", "inputs", "provider", "issue_digest")


def needs_nomination_check(operation):
    return operation not in NOMINATION_READ_ONLY


def _validate_nomination(source, repository_id, issue, comment_id, actor_id, allowlist, checkout):
    """Run the existing provenance validation over GET-only reads and the allowlist."""
    from _nominated_comment import allowlisted
    from _nomination_provenance import validate_event

    event = {"event": "issue_comment", "action": "created", "comment_id": comment_id,
             "repository_id": repository_id, "issue_number": issue, "actor_id": actor_id}
    return validate_event(event, source, source,
                          lambda author: allowlisted(allowlist, checkout, author),
                          {"repository_id": repository_id, "issue_number": issue})


def bind_nomination(grant_path, comment_id, allowlist):
    """Validate one /factory run comment and bind it into the operator's draft grant.

    Adds nomination, inputs, provider and issue_digest and rewrites the draft once. A refusal writes
    nothing. It creates no run, state, job, receipt or approval."""
    from _safety_state import activation_state

    require(activation_state() == "inactive", "grant runner is disabled after activation")  # D-15
    category = "provenance unestablished"
    try:
        from _nominated_comment import Source
        from _nomination_provenance import Rejected

        try:
            root = Path(__file__).resolve().parents[2]
            path = Path(os.path.abspath(grant_path))
            draft, _ = _private_object(path, unique=True)
            require(type(comment_id) is int and comment_id > 0
                    and draft.get("checkout") == str(root) and not path.resolve().is_relative_to(root)
                    and draft.get("mode") == ORDINARY
                    and type(draft.get("version")) is int and draft["version"] == REVISION
                    and type(draft.get("issue")) is int and draft["issue"] > 0
                    and not any(key in draft for key in (*NOMINATION_COMPUTED, "hook_mode"))
                    and accepted_intake(draft)["reference"] == f"{NOMINATION_REFERENCE}{comment_id}",
                    "draft grant is invalid")
            source = Source(draft.get("repository"))
            try:
                repository_id = source.repository_id()
                author = source.get_comment(repository_id, comment_id)["author_id"]
            except Exception:
                raise Rejected("re-fetch unavailable") from None
            # There is no delivery payload, so the claimed actor is the fetched author.
            found = _validate_nomination(source, repository_id, draft["issue"], comment_id, author,
                                         allowlist, root)
            block = {"repository_id": found.repository_id, "issue": found.issue, "comment_id": found.comment_id,
                     "author_id": found.author_id, "author_login": source.login, "created_at": found.created_at,
                     "allowlist": allowlist}
            title, body = source.issue["title"], source.issue["body"]
            require(all(isinstance(value, str) and value.strip() for value in (title, body)),
                    "nominated issue text is unavailable")
            provider = provider_context(root, [])
            run = new_run(draft.get("repository"), draft.get("operator"), draft["issue"],
                          draft["model_policy"] if "model_policy" in draft else draft.get("model"),
                          draft.get("base"), draft.get("check"), mode=ORDINARY)
            run.update(checkout=str(root), version=3,
                       grant={"admission_revision": REVISION, "nomination": dict(block)})
            bound = {**draft, "nomination": block, "inputs": pinned_inputs(context(root, run, "preflight")),
                     "provider": provider, "issue_digest": evidence_digest({"title": title, "body": body})}
            _nomination_block(bound, True)
            content = (json.dumps(bound, indent=2) + "\n").encode()
            require(len(content) <= 65536, "bound grant is too large")
            with open_directory(path.parent) as directory:
                write_private(directory, path.name, content)
        except Rejected as exc:
            category = exc.category
            raise
    except Exception:
        raise ValidationError(f"nomination refused: {category}") from None
    return {"nomination": block, "issue_digest": bound["issue_digest"],
            "grant_sha256": hashlib.sha256(content).hexdigest()}


def require_nomination(root, run, grant):
    """Re-fetch a bound nomination and refuse unless it still matches the grant and the job record."""
    if grant is None or "nomination" not in grant:
        return
    category = "provenance unestablished"
    try:
        from _nominated_comment import Source
        from _nomination_provenance import Rejected

        try:
            block = grant["nomination"]
            found = _validate_nomination(Source(run["repository"]), block["repository_id"], block["issue"],
                                         block["comment_id"], block["author_id"], block["allowlist"], root)
            if ((found.repository_id, found.issue, found.comment_id, found.author_id, found.created_at)
                    != tuple(block[key] for key in
                             ("repository_id", "issue", "comment_id", "author_id", "created_at"))):
                raise Rejected("comment mismatch")
            job = current_job(root, run)
            if job is not None and (json.dumps(job["intake"].get("provenance"), sort_keys=True)
                                    != json.dumps(nomination_provenance(block), sort_keys=True)):
                raise Rejected("provenance unestablished")
        except Rejected as exc:
            category = exc.category
            raise
    except Exception:
        raise PreDispatchRefused(f"nomination check refused: {category}; transition not dispatched") from None
    # After the provenance checks, so that their refusals keep precedence.
    from _safety_state import StateError, require_newer, require_state
    from _state_genesis import verify

    try:
        require_newer(require_state(root, block["repository_id"], verify_genesis=verify), block["created_at"])
    except StateError as exc:
        # create goes on to claim(), which runs the same check and refuses a ledger problem before publishing.
        if exc.category == "ledger unavailable" and (run.get("active") or {}).get("operation") == "create":
            return
        raise PreDispatchRefused(f"nomination check refused: {exc}; transition not dispatched") from None


# ---- the controller check (D-01, D-05, D-06) ----

CONTROLLER_TOKEN = "FACTORY_CONTROLLER"
CONTROLLER_NONCE = "FACTORY_CONTROLLER_COMMAND"
# The ways out of a shared pause (D-07); every other command is refused while one is recorded.
PAUSE_EXEMPT = frozenset({"reconcile", "clear-pause", "abandon", "controller-release", "record-verified-merge"})
# What an unmarked nominated job stays open to on an activated account, besides abandon (D-17).
UNMARKED_COMMANDS = frozenset({"reconcile", "record-verified-merge", "runner-inputs"})
_REFUSAL_TEXT = {"not holder": "not the controller", "contended": "controller busy"}
# The session of the running command, kept here while the token and nonce are out of os.environ.
_CONTROLLER = None


class ControllerRefused(ValidationError):
    """The controller check refused; only fixed text is carried."""

    def __init__(self, text):
        super().__init__(f"controller check refused: {text}")


def _refusal(error):
    """A ClaimError or StateError as a refusal."""
    return ControllerRefused(_REFUSAL_TEXT.get(error.category, str(error)))


def _kept_session():
    """The session of a checked command already running in this process, or None."""
    return _CONTROLLER if _CONTROLLER is not None and _CONTROLLER["pid"] == os.getpid() else None


def _absolute_home(environment):
    home = environment.get("HOME")
    if not (home and os.path.isabs(home)):
        raise ControllerRefused("home not set")
    return home


def _controller_session(environment):
    """Who is asking: the kept values of a command already running in this process, else the adopted session,
    else the environment. Reads nothing under HOME."""
    from _controller_claim import ClaimError, adopted_session, session_digest

    token = environment.get(CONTROLLER_TOKEN) or None
    digest = None
    if token is not None:
        try:
            digest = session_digest(token)
        except ClaimError:
            raise ControllerRefused("no controller session") from None
    kept = _kept_session()
    known = kept or adopted_session()
    if known is not None and digest not in (None, known["digest"]):
        raise ControllerRefused(_REFUSAL_TEXT["not holder"])
    if kept is not None:
        return kept
    adopted = known
    if adopted is None and digest is None:
        raise ControllerRefused("no controller session")
    return {"pid": os.getpid(), "token": token, "nonce": environment.get(CONTROLLER_NONCE) or None,
            "adopted": adopted, "digest": adopted["digest"] if adopted else digest,
            "home": adopted["home"] if adopted else _absolute_home(environment)}


def require_state_origin(checkout, repository):
    """Refuse unless `origin` of `checkout` reads and writes only the state repository (D-06, proposal Q8).
    A rewrite to a local path is accepted: it keeps a write on this machine. No URL is reported."""
    github = re.compile(r"(?:https://(?:[A-Za-z0-9._-]+(?::[A-Za-z0-9._-]+)?@)?github\.com/|ssh://git@github\.com/"
                        rf"|git@github\.com:){re.escape(repository)}(?:\.git)?/?", re.IGNORECASE)

    def read(*args, allowed=(0,)):
        try:
            result = git(checkout, *args, allowed=allowed)
            return result.returncode, [line for line in result.stdout.decode("utf-8").split("\n") if line]
        except (OSError, UnicodeError, WorktreeError):
            raise ControllerRefused("origin is missing or unreadable") from None
        except ValidationError as error:  # the Git guard; its text is fixed
            raise ControllerRefused(f"origin not read: {error}") from None

    _, raw = read("config", "--get", "remote.origin.url")
    if not (len(raw) == 1 and github.fullmatch(raw[0])):
        raise ControllerRefused("origin is not the state repository on GitHub")
    if read("config", "--get", "remote.origin.pushurl", allowed=(0, 1))[0] != 1:
        raise ControllerRefused("origin has a configured push URL")
    for direction in ((), ("--push",)):
        _, urls = read("remote", "get-url", *direction, "--all", "origin")
        if not urls or not all(github.fullmatch(url) or url.startswith(("/", "file:///")) for url in urls):
            raise ControllerRefused("origin is rewritten to another remote host or repository")


class _ControllerLease:
    """What a checked command holds. `record` is the safety existence record, `claim` the session claim."""

    def __init__(self, home, state_root, record, claim, verify_origin):
        self.home, self.state_root, self.record, self.claim = home, state_root, record, claim
        self.verify_origin = verify_origin

    def require_job(self, job, *, command, role=None):
        """Refuse a job this command (and role) may not act on."""
        from _controller_claim import started_before

        abandon = command == "abandon"  # D-06: old and foreign jobs can still be abandoned
        repository = self.record["repository"]
        if "issue_url" in job and not abandon:
            url = job["issue_url"]
            if not (isinstance(url, str) and re.fullmatch(
                    rf"https://github\.com/{re.escape(repository)}/issues/[0-9]+", url, re.IGNORECASE)):
                raise ControllerRefused("job is not an issue of the state repository")
        if not abandon and started_before(job, self.record["created_at"]):
            raise ControllerRefused("job is older than the safety state; it can only be abandoned")
        if not abandon and job.get("stage") == "abandoned":
            raise ControllerRefused("job is abandoned")
        if not abandon:
            self._require_not_retired(job)
            self._require_not_restricted(job)
        if role == "builder" and "resume_check" in job:
            raise ControllerRefused("builder is refused while the job has an open resume check")
        if self.verify_origin and not abandon and "worktree" in job:
            self._require_worktree_origin(job["worktree"], repository)
        if not abandon and self.record.get("version") == 2:  # activated (D-15)
            # D-17: a nominated job the intake did not admit gets no further launch or change, and no marker.
            if job.get("pipeline") == "nominated" and "nomination" not in job and command not in UNMARKED_COMMANDS:
                raise ControllerRefused("job was not admitted through the nomination intake; "
                                        "only abandon and reading back its outcomes are left")
            self._require_unpaused(job, command)

    def _require_unpaused(self, job, command):
        """A job whose state the sweep could not read is open to abandon only. A marked job whose authority is
        paused or whose enforcing files changed is open only to the commands that settle or resume it, and before
        a command that acts on its candidate the comment is read again (INTAKE-06, SAFE-02)."""
        from _nomination_authority import AuthorityError
        from _nomination_store import NominationBindingError, NominationStoreError

        unreadable = "the state of this job cannot be read or a transition is pending; it can only be abandoned"
        context = active_context()
        if context is not None and job.get("id") in context.unreadable:
            raise ControllerRefused(unreadable)
        if "nomination" not in job or command in PAUSED_COMMANDS:
            return
        if context is None:
            raise ControllerRefused("nomination state is not connected")
        try:
            state = context.authority.load(job)
            if resume_unrecorded(job, state["active"]):
                raise ControllerRefused(UNRECORDED_RESUME)
            if state["paused"]:  # named for the two causes a sweep finds; else only that it is paused
                raise CheckpointRefused({"effect unconfirmed": "unconfirmed effect",
                                         "factory code changed": "factory code changed"}.get(
                                             state["pause_reason"], "paused"))
            if not versions_match(context.root, context.state_root, job["id"]):
                context.authority.pause(job, "factory code changed", revision=state["revision"])
                raise CheckpointRefused("factory code changed")
        except (AuthorityError, NominationBindingError, NominationStoreError):
            raise ControllerRefused(unreadable) from None
        if command in COMMENT_CHECKED_COMMANDS:
            _check_comment(context, job)

    def _require_not_restricted(self, job):
        """A job that could not be read at a takeover kept the earlier claim's attempt identities unspent, so only
        abandon is left, also once it reads again. Either record of that is enough."""
        if "abandon_only" in job or os.path.lexists(self.state_root / "intake" / f"x-{job.get('id')}.json"):
            raise ControllerRefused("job could not be read at a takeover; it can only be abandoned")

    def _require_not_retired(self, job):
        """An interrupted abandon has retired the job before its record says so; only abandon goes on."""
        from _controller_claim import ClaimError, retired_record

        try:
            retired = retired_record(self.state_root, job.get("id"))
        except ClaimError as error:
            raise _refusal(error) from None
        if retired is not None and retired["issue"] == job.get("issue"):
            raise ControllerRefused("job is retired; run job abandon to finish it")

    def _require_worktree_origin(self, worktree, repository):
        """Merge and publish push from the job worktree, which per-worktree configuration or `includeIf` can
        give its own URL. Git resolves the repository it would really use, also without `<worktree>/.git`."""
        if not (isinstance(worktree, str) and os.path.isabs(worktree)):
            raise ControllerRefused("job worktree is invalid")
        if not os.path.isdir(worktree):
            return
        try:
            found = git(worktree, "rev-parse", "--git-dir", allowed=(0, 128)).returncode == 0
        except (OSError, WorktreeError):
            raise ControllerRefused("job worktree repository cannot be read") from None
        except ValidationError as error:
            raise ControllerRefused(f"origin not read: {error}") from None
        if found:
            require_state_origin(worktree, repository)


def _restore_environment(name, value):
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def _enter_controller(held, session, checkout, command, verify_origin, ledger_later, verifying):
    """The checks, in their fixed order. Everything taken here is released through `held`."""
    from _controller_claim import (ClaimError, active_command_state, code_digest, command_lock, command_nonce,
                                   convert_barrier, require_session, session_record, set_command_state,
                                   shared_pause_state)
    from _safety_state import StateError, locked, read_record, require_state, state_directory
    from _state_genesis import verify

    home = session["home"]
    # Safety state, under the shared state lock that setup and reset take exclusively.
    read_record(home=home)  # creates nothing, so a HOME without state gets no lock file
    held.enter_context(locked(exclusive=False, home=home))
    record = read_record(home=home)
    try:
        require_state(checkout, record["repository_id"], verify_genesis=verify, home=home)
    except StateError as error:
        if not (ledger_later and error.category == "ledger unavailable"):
            raise
    state_root = state_directory(home=home)
    target = {"repository_id": record["repository_id"], "repository": record["repository"]}
    adopted = session["adopted"]
    if adopted is not None and (os.path.realpath(adopted["state_root"]), adopted["target"]) != (str(state_root),
                                                                                                target):
        raise ClaimError("target mismatch")
    if command in PAUSE_EXEMPT:
        convert_barrier(state_root)  # a mode-0 barrier keeps blocking, as a marker the holder can get past
    # The command lock, then the holder.
    held.enter_context(command_lock(state_root, target, nonce=session["nonce"]))
    session["nonce"] = command_nonce()
    claim = session_record(state_root, target)
    release = command == "controller-release"  # changed code can still release; otherwise takeover re-pins
    require_session(claim, session["digest"],
                    checkout=claim.get("checkout") if verifying else Path(checkout).resolve(),
                    pins=None if verifying or release else code_digest(Path(__file__).resolve().parent))
    if command not in PAUSE_EXEMPT and not verifying and shared_pause_state(state_root) is not None:
        raise ClaimError("shared pause")
    if verify_origin:
        require_state_origin(checkout, record["repository"])
    held.callback(_restore_environment, "GH_REPO", os.environ.get("GH_REPO"))
    os.environ["GH_REPO"] = f"github.com/{record['repository']}"
    previous = active_command_state() or {"state_root": None, "record": None}
    held.callback(set_command_state, previous["state_root"], previous["record"])
    set_command_state(state_root, record)
    return _ControllerLease(Path(home), state_root, record, claim, verify_origin)


@contextmanager
def _checked(checkout, *, command, environment, verify_origin, ledger_later, verifying):
    global _CONTROLLER
    from _controller_claim import ClaimError
    from _safety_state import StateError

    session = _controller_session(environment)
    # Hooks, gh, checks, probes and role processes started during the command get neither value.
    removed = {name: os.environ.pop(name) for name in (CONTROLLER_TOKEN, CONTROLLER_NONCE) if name in os.environ}
    previous, _CONTROLLER = _CONTROLLER, session
    try:
        with ExitStack() as held:
            try:
                lease = _enter_controller(held, session, checkout, command, verify_origin, ledger_later, verifying)
            except (ClaimError, StateError) as error:
                raise _refusal(error) from None
            yield lease
    finally:
        _CONTROLLER = previous
        os.environ.update(removed)


def controller_child_environment(argv, root, environment):
    """The environment for starting `argv`. A factory command under `root/factory/bin` that a command holding
    the lock starts also gets the session token and the command nonce (D-01); every other start keeps
    `environment`. An adopted session holds only the token's digest, so without a given token there is nothing
    to pass on and the child is refused."""
    from _controller_claim import command_nonce

    nonce, session = command_nonce(), _kept_session()
    if nonce is None or session is None or session["token"] is None:
        return environment
    program, *arguments = [str(item) for item in argv]
    if program == sys.executable and arguments:
        program, *arguments = arguments
    if not os.path.isabs(program) or Path(program).resolve().parent != Path(root).resolve() / "factory" / "bin":
        return environment
    # `runner-inputs` runs no check, so the values would stay for its git calls in the job worktree.
    if Path(program).name == "job" and arguments[:1] == ["runner-inputs"]:
        return environment
    return {**(os.environ if environment is None else environment),
            CONTROLLER_TOKEN: session["token"], CONTROLLER_NONCE: nonce}


@contextmanager
def controller_command(checkout, *, command, environment, verify_origin=False, ledger_later=False):
    """The one check of a state-changing command, held for its whole run. In order: the session; the safety
    state under the shared state lock; the command lock; the holder, checkout and code; the shared pause; the
    origin. It writes only the command nonce. There is no queue: a second caller is refused.

    `ledger_later` passes over "ledger unavailable" alone, for the runner, whose creation claim refuses it."""
    with _checked(checkout, command=command, environment=environment, verify_origin=verify_origin,
                  ledger_later=ledger_later, verifying=False) as lease:
        yield lease


class _RunLease:
    """The runner's lease. `command` is None when it yielded without a command lock."""

    def __init__(self, command, check):
        self.command = command
        self._check = check

    def confirm(self, *, ledger_later=False):
        """Run the whole check again, immediately before a transition."""
        try:
            with self._check(ledger_later=ledger_later, verifying=False):
                pass
        except ControllerRefused as error:
            raise PreDispatchRefused(f"{error}; transition not dispatched") from None


@contextmanager
def controller_run_lease(root, repository, environment, *, verifying=False):
    """The runner's hold on the target for one `drive` or `execute`.

    It establishes the same command state as a job command. Without readable safety state, or before any claim
    record was created, it yields without a command lock (still under the shared state lock when the existence
    record or the account lock file is there). `verifying` is for `verify-*` steps, which only record work
    already done: a pause, another checkout and changed code do not refuse them. `repository` None is not
    compared."""
    from _controller_claim import adopted_session, claim_recorded
    from _safety_state import (LOCK_NAME, RECORD_NAME, StateError, locked, read_record, require_state,
                               state_directory)
    from _state_genesis import verify

    known = _kept_session() or adopted_session()
    home = known["home"] if known else _absolute_home(environment)

    @contextmanager
    def check(*, ledger_later, verifying):
        with _checked(root, command="run", environment=environment, verify_origin=False,
                      ledger_later=ledger_later, verifying=verifying) as lease:
            if repository is not None and repository != lease.record["repository"]:
                raise ControllerRefused("target mismatch")
            yield lease

    with ExitStack() as held:
        command = None
        if any(os.path.lexists(os.path.join(home, name)) for name in (RECORD_NAME, LOCK_NAME)):
            try:
                held.enter_context(locked(exclusive=False, home=home))
            except StateError as error:
                raise _refusal(error) from None
            try:
                record = read_record(home=home)
                require_state(root, record["repository_id"], verify_genesis=verify, home=home)
                readable = True
            except StateError as error:
                readable = error.category == "ledger unavailable"
            if readable and claim_recorded(state_directory(home=home)):
                command = held.enter_context(check(ledger_later=True, verifying=verifying))
        if command is None:  # no check ran, so nothing has taken the session values out of the environment
            held.enter_context(_session_values_kept_back(environment))
        yield _RunLease(command, check)


@contextmanager
def _session_values_kept_back(environment):
    """Keep the token and nonce from this process's subprocesses. The session stays in memory, so a later
    check in this process still knows who is asking."""
    global _CONTROLLER
    previous = _CONTROLLER
    if environment.get(CONTROLLER_TOKEN):
        with suppress(ControllerRefused):  # a malformed token is nobody's session
            _CONTROLLER = _controller_session(environment)
    removed = {name: os.environ.pop(name) for name in (CONTROLLER_TOKEN, CONTROLLER_NONCE) if name in os.environ}
    try:
        yield
    finally:
        _CONTROLLER = previous
        os.environ.update(removed)


# ---- connected nomination intake, on activated accounts only (D-15) ----

# The declared store limits; concurrency comes from the config. window_seconds: a comment older than 7 days at
# first receipt is refused (D-06). skew_margin_seconds: tolerated clock difference. retention_seconds: at least
# window plus skew, so a pruned record cannot lose a cutoff. Every admission reads all records, hence the
# ceiling; a tenth is kept for resumes (P-01). audit.json is unreadable above 65536 bytes.
INTAKE_LIMITS = dict(window_seconds=604800, skew_margin_seconds=300, retention_seconds=2592000,
                     tombstone_ceiling=1000, resume_headroom=100, audit_retention=200)
PASS_LIMITS = dict(pass_size=20, scan_deadline_seconds=60, long_wait_seconds=86400)  # PassConfig(**PASS_LIMITS)
RECOVERY_ATTEMPTS = 3
NOTE_BYTES = 65536  # one note in <state>/intake/
VERSION_BYTES = 1024 * 1024  # all version records of one job: a full file list each
# What a paused marked job stays open to, besides abandon.
PAUSED_COMMANDS = frozenset({"reconcile", "record-verified-merge", "runner-inputs", "resume"})
# Commands that act on a marked job without a per-effect checkpoint of their own: on its candidate, and `advance`,
# which fetches, creates the worktree and moves the stage.
COMMENT_CHECKED_COMMANDS = frozenset({"advance", "candidate", "runner-check", "gate", "inject-sandbox-failure"})
_INTAKE = None
# Of the open `intake_context`: the category of its last refusal and whether its last allowlist read failed.
_CAUSE = None
_ALLOWLIST_FAILED = False


UNRECORDED_RESUME = "a resume of this job was interrupted before it was recorded; it can only be abandoned"


def resume_unrecorded(job, active):
    """Whether the job's authority runs under a comment that the job's own record does not name, neither as its
    admission nor as its last resume: a resume that ended between the authority transition and its record."""
    resumes = job.get("resumes", [])
    if not isinstance(resumes, list):
        return True
    named = [item["comment_id"] for item in resumes if isinstance(item, dict) and "comment_id" in item]
    return named[-1] != active["comment_id"] if named else active["key"] != job["nomination"]["key"]


def active_context():
    """What the open `intake_context` yields, or None: on an account that is not activated there is none."""
    return _INTAKE


class RecordedSource(Source):
    """The source of an activated account. The per-effect checkpoint asks an author's permission before it
    re-fetches the comment, and that read goes by login, so the login is the one last fetched in this command or
    else the one recorded at receipt. `permission` still requires the answer to name the same numeric id, so a
    renamed or reused login fails closed."""

    def __init__(self, repository, state_root):
        super().__init__(repository)
        self.state_root = Path(state_root)
        self.logins = {}

    def get_comment(self, repository_id, comment_id):
        comment = super().get_comment(repository_id, comment_id)
        if type(comment["author_id"]) is int:
            self.logins[comment["author_id"]] = self.login
        return comment

    def permission(self, repository_id, actor_id):
        self.login = self.logins.get(actor_id) or _recorded_login(self.state_root, actor_id)
        return super().permission(repository_id, actor_id)


def _recorded_login(state_root, author_id):
    """The login in the newest readable receipt note of this author, or None."""
    try:
        names = os.listdir(Path(state_root) / "intake")
    except OSError:
        return None
    found = []
    for name in names:
        if name.startswith("c-") and name.endswith(".json"):
            note = read_intake_note(state_root, name)
            if note is not None and note.get("author_id") == author_id and type(note.get("received_at")) is int:
                found.append((note["received_at"], name, note.get("login")))
    return max(found)[2] if found else None


LAUNCH_STAGES = ("before-acp", "after-acp", "before-role", "after-role")

# D-09: the six labels a pause shows. "transition conflict" is not one of them.
PAUSE_LABELS = {
    "nomination edited": "comment edited or deleted",
    "nomination deleted": "comment edited or deleted",
    "eligibility lost": "author no longer permitted or allowlisted",
    "re-fetch unavailable": "GitHub check unavailable or unclear",
    "re-fetch ambiguous": "GitHub check unavailable or unclear",
    "effect unconfirmed": "an effect's outcome unconfirmed",
    "shared safety pause": "shared safety pause",
    "factory code changed": "factory code changed",
}


def noted_cause(state_root, job_id):
    """The cause in a job's pause note, for `pause_label`; None without a note. A note that is there and cannot be
    read, or whose cause is no text, says that the cause was not recorded."""
    name = f"p-{job_id}.json"
    note = read_intake_note(state_root, name)
    if note is None:
        return CAUSE_NOT_RECORDED if os.path.lexists(Path(state_root) / "intake" / name) else None
    cause = note.get("cause")
    return cause if cause is None or isinstance(cause, str) else CAUSE_NOT_RECORDED


def pause_label(reason, cause=None):
    """The label of a paused authority's reason; UNKNOWN for anything else. `cause` is the refusal category that
    led to the pause: the authority says "eligibility lost" also when the permission was uncertain, when the
    allowlist could not be read and when nobody recorded why. The lost eligibility is shown only for a cause that
    says so; a missing, unreadable or unrecognised one shows UNKNOWN (D-14)."""
    if reason == "eligibility lost":
        if cause == "permission uncertain":
            return "GitHub check unavailable or unclear"
        if cause != "eligibility lost":
            return "UNKNOWN"
    return PAUSE_LABELS.get(reason, "UNKNOWN")


def _enforcing_files(root):
    """Relative path -> sha256 of every file that enforces a marked job's rules: the files directly in
    factory/bin, the checks, the nominated profiles, the factory skill and the config without its model ids.
    A directory in factory/bin, which an import would prefer to a module of its name, is listed as such.
    A symlink or a file that cannot be read refuses. The interpreter, git, gh, copilot and modules already
    imported are not covered."""
    root = Path(root)
    config = root / "factory" / "config.json"
    try:
        paths, directories = [], []
        for path in (root / "factory" / "bin").iterdir():
            if path.name.startswith(".") or path.name == "__pycache__":  # a dot name is never imported or run
                continue
            (directories if stat.S_ISDIR(os.lstat(path).st_mode) else paths).append(path)
        paths += (root / ".github" / "agents").glob("factory-nominated-*.agent.md")
        paths += [root / "factory" / "checks.sh", root / ".github" / "skills" / "factory" / "SKILL.md", config]
        files = {f"{path.relative_to(root).as_posix()}/": "directory" for path in directories}
        for path in paths:
            with open_directory(path.parent) as directory:
                content = read_regular(directory, path.name, MAX_RUN_BYTES)
            files[path.relative_to(root).as_posix()] = (
                evidence_digest(non_model_config(json.loads(content))) if path == config
                else hashlib.sha256(content).hexdigest())
    except (OSError, ValueError) as exc:
        raise ValidationError("a file that enforces the job's rules cannot be read") from exc
    return files


def _version_entries(state_root, job_id):
    """The version records of one job, oldest first; [] when there is none."""
    try:
        with open_directory(Path(state_root) / "intake") as directory:
            value = json.loads(read_regular(directory, f"v-{job_id}.json", VERSION_BYTES, private=True))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise ValidationError("the version record of the job cannot be read") from exc
    entries = value.get("entries") if isinstance(value, dict) else None
    require(isinstance(entries, list) and type(value.get("version")) is int and value["version"] == 1
            and all(isinstance(entry, dict) and isinstance(entry.get("files"), dict) for entry in entries),
            "the version record of the job is invalid")
    return entries


def record_versions(root, state_root, job_id, reason):
    """Append what the job runs under from now on to `intake/v-<job>.json`; `reason` is "admission" or "resume"
    (D-12: earlier records stay). The git HEAD is information only."""
    require(reason in ("admission", "resume"), "unknown version record reason")
    entries, files = _version_entries(state_root, job_id), _enforcing_files(root)
    require("directory" not in files.values(),
            "factory/bin holds a directory, which could replace an enforcing module; remove it")
    try:
        head = text(git(root, "rev-parse", "HEAD"))
    except (OSError, ValueError, WorktreeError, ValidationError):
        head = None
    entries.append({"recorded_at": int(time.time()), "reason": reason, "head": head, "files": files})
    write_intake_note(state_root, f"v-{job_id}.json", {"version": 1, "entries": entries})


def versions_match(root, state_root, job_id):
    """Whether the enforcing files are those of the job's last version record. A missing record is a mismatch; a
    record or a file that cannot be read raises."""
    entries = _version_entries(state_root, job_id)
    return bool(entries) and entries[-1]["files"] == _enforcing_files(root)


ALLOWLIST_UNREADABLE, CAUSE_NOT_RECORDED = "allowlist unreadable", "cause not recorded"


def note_refusal(category):
    """The category of a CheckpointRefused of this command: the cause written with a pause it made."""
    global _CAUSE
    _CAUSE = category


def _keep_pause_note(state_root, job_id, state, new):
    """`intake/p-<job>.json` says when the current pause of a job was first seen and why. It is written once per
    pause and removed when the job is not paused. A pause lasts until a resume replaces the active nomination, so
    a note naming another one belongs to an earlier pause."""
    path = Path(state_root) / "intake" / f"p-{job_id}.json"
    if not state["paused"]:
        path.unlink(missing_ok=True)
        return
    active = state["active"]["key"]
    note = read_intake_note(state_root, path.name)
    if (not new and note is not None and type(note.get("paused_at")) is int and note["paused_at"] > 0
            and note.get("active", active) == active):
        return
    cause = _CAUSE
    if state["pause_reason"] == "eligibility lost":
        if _ALLOWLIST_FAILED:
            cause = ALLOWLIST_UNREADABLE
        elif cause not in ("eligibility lost", "permission uncertain"):
            cause = CAUSE_NOT_RECORDED
    try:
        write_intake_note(state_root, path.name, {"version": 1, "paused_at": int(time.time()), "cause": cause,
                                                  "active": active})
    except (OSError, ValidationError):
        with suppress(OSError):  # no note counts as paused now; an older one would not
            path.unlink(missing_ok=True)
        raise


def _sweep_job(root, context, job):
    """Sweep one unfinished marked job; True when this paused it."""
    from _nomination_authority import STARTED, UNKNOWN

    authority = context.authority
    state = authority.load(job)
    matched = versions_match(root, context.state_root, job["id"])  # raises before anything is changed
    for name, status in list(state["ledger"].items()):
        if status == STARTED:  # nothing else is running, so it was left behind
            state = authority.mark_unknown(job, name, revision=state["revision"])
    reason = ("effect unconfirmed" if UNKNOWN in state["ledger"].values() else
              None if matched else "factory code changed")
    new = reason is not None and not state["paused"]
    if new:
        state = authority.pause(job, reason, revision=state["revision"])
    _keep_pause_note(context.state_root, job["id"], state, new)
    if new:
        print(f"factory: {job['id']} was paused: {pause_label(state['pause_reason'], _CAUSE)}", file=sys.stderr)
    return new


def sweep_marked(root, context):
    """Pause, before anything acts on it, each unfinished marked job of this checkout that has an effect of
    unknown outcome or changed code, and keep its pause note. Only for the owner of the command lock. Returns the
    ids it newly paused. A job it cannot read or settle goes into `context.unreadable` and does not stop the
    others."""
    from _nomination_store import JOB_ID, TERMINAL_STAGES

    jobs = Path(root) / "factory" / "jobs"
    try:
        names = sorted(os.listdir(jobs))
    except FileNotFoundError:
        return []
    except OSError:
        raise ControllerRefused("job state cannot be listed") from None
    paused = []
    for name in names:
        if not JOB_ID.fullmatch(name):
            continue
        try:
            with open_directory(jobs / name) as directory:
                job = json.loads(read_regular(directory, "job.json", MAX_RUN_BYTES))
            require(isinstance(job, dict) and job.get("id") == name, "job record is invalid")
            if "nomination" in job and job.get("stage") not in TERMINAL_STAGES and _sweep_job(root, context, job):
                paused.append(name)
        except Exception:  # not BaseException: an interrupt is never contained
            context.unreadable.add(name)
    return paused


def check_marked_launch(root, job, role, stage, *, session_id):
    """The launch check of a nomination-bound job, with or without the Git guard (INTAKE-06, O-13).

    Around the model probe the active comment and its author's eligibility are read again; no effect is
    recorded. Around the role run the shared per-effect checkpoint records the launch, bound to this session id,
    so another launch of the same round is a new effect. A loss pauses the job and nothing more is sent."""
    require(stage in LAUNCH_STAGES, "unknown launch boundary")
    context = active_context()
    if context is None:
        raise CheckpointRefused("unconfigured")
    if not session_id:
        raise CheckpointRefused("unbound effect")
    if stage.endswith("-role"):
        digest = bind_digest("launch", job["id"], {
            "role": role, "round": job["round"], "session": session_id,
            "head": (job.get("candidate") or {}).get("head")})
        effect_checkpoint(job, "launch", digest, stage.removesuffix("-role"))
        return
    _check_comment(context, job)


def _check_comment(context, job):
    """Read the active comment and its author's eligibility again; a loss pauses the job and refuses. No effect
    is recorded."""
    from _nomination_authority import AuthorityError
    from _nomination_provenance import Rejected, _eligibility
    from _nomination_store import NominationBindingError, NominationStoreError

    try:
        state = context.authority.load(job)
        context.authority.revalidate(job, revision=state["revision"])  # pauses on a loss
        try:
            _eligibility(context.source, context.allowlist_check, state["active"]["repository_id"],
                         state["active"]["author_id"])
        except Rejected as rejected:
            context.authority.pause(job, "eligibility lost", revision=state["revision"])
            raise CheckpointRefused("permission uncertain" if rejected.category == "permission uncertain"
                                    else "eligibility lost") from None
    except (AuthorityError, NominationBindingError, NominationStoreError) as error:
        raise CheckpointRefused(getattr(error, "category", "authority unreadable")) from None


# ---- the builder without a shell, and the per-job form (D-03, D-04) ----

# The file view and edit tools Copilot names for its models. Every other name, a shell above all, refuses.
BUILDER_TOOLS = ("view", "grep", "glob", "create", "edit", "str_replace_editor", "apply_patch")
PROBE_SECONDS = 60
PROBE_BYTES = 16 * 1024 * 1024  # one request of the inventory run


def _tool_name(tool):
    """The name of one advertised tool, in any of the provider formats, or None."""
    if isinstance(tool, dict):
        for holder in (tool.get("function"), tool.get("custom"), tool):
            if isinstance(holder, dict) and isinstance(holder.get("name"), str):
                return holder["name"]
    return None


def require_no_shell(argv, root):
    """D-04: show, before a marked builder is launched, which tools Copilot advertises for this profile, model and
    flags. The launch's own arguments run with a fixed prompt, a new session and a temporary usage file against a
    provider in this process that notes each request's tool names and answers 400, so no model and no GitHub is
    asked and nothing is executed. Only at least one tool, with every name in BUILDER_TOOLS, passes. That a
    session routed through GitHub advertises the same tools is assumed, not shown."""
    seen = []  # the names of all requests; None for what could not be read

    class Provider(BaseHTTPRequestHandler):
        timeout = 30

        def do_POST(self):
            try:
                length = int(self.headers["Content-Length"])
                require(0 <= length <= PROBE_BYTES, "inventory request is too large")
                tools = json.loads(self.rfile.read(length)).get("tools", [])
                require(isinstance(tools, list), "inventory request is invalid")
                seen.extend(_tool_name(tool) for tool in tools)
            except Exception:  # what cannot be read may name anything
                seen.append(None)
            self.send_response(400)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    environment = {key: value for key, value in provider_environment(os.environ).items()
                   if key not in TOKEN_NAMES and not key.startswith("COPILOT_PROVIDER")}
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        server.block_on_close = False  # a connection left open never holds the launch
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory(prefix="factory-inventory-") as scratch:
                probe = ["copilot", *argv[1:]]
                for flag, value in (("--session-id", str(uuid.uuid4())),
                                    ("--usage-output-file", str(Path(scratch) / "usage.json")), ("-p", "Reply OK.")):
                    probe[probe.index(flag) + 1] = value
                environment.update(COPILOT_OFFLINE="true",
                                   COPILOT_PROVIDER_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1")
                process = subprocess.Popen(probe, cwd=root, env=environment, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           start_new_session=True)
                try:
                    process.wait(timeout=PROBE_SECONDS)  # it fails: the provider refuses every request
                finally:
                    if process.poll() is None:  # with whatever it started
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
        finally:
            server.shutdown()
            server.server_close()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ValidationError("builder shell control not shown") from None
    require(seen and all(name in BUILDER_TOOLS for name in seen), "builder shell control not shown")


def active_form(job):
    """D-03: the per-job form under which a marked job acts now, as admission noted it for the authority's active
    comment: its reference and whether it authorizes the merge. Anything missing or unreadable refuses."""
    from _nomination_authority import AuthorityError
    from _nomination_store import NominationBindingError, NominationStoreError

    context = active_context()
    require(context is not None, "nomination state is not connected")
    try:
        active = context.authority.load(job)["active"]
    except (AuthorityError, NominationBindingError, NominationStoreError):
        raise ValidationError("the per-job form of the job cannot be read") from None
    note = read_intake_note(context.state_root, f"c-{active['comment_id']}.json")
    require(note is not None and type(note.get("version")) is int and note["version"] == 1
            and note.get("key") == active["key"]
            and isinstance(note.get("form_reference"), str) and DECISION_REF.fullmatch(note["form_reference"])
            and type(note.get("merge_authorized")) is bool,
            "no per-job form is recorded for the job's active comment")
    return {key: note[key] for key in ("form_reference", "merge_authorized")}


def require_form(job, approval):
    """Refuse an approval of a marked job that does not carry the reference of its per-job form."""
    require(approval.get("form_reference") == active_form(job)["form_reference"],
            "approval does not carry the reference of the job's per-job form")


def require_checks_left(job, limit):
    """D-04: the factory's checks of a marked job may fail `limit` times in one round. After that neither the
    builder nor the checks run again; only a human moves the job on."""
    failed = sum(1 for item in job.get("runner_check_attempts") or []
                 if item["inputs"]["round"] == job["round"] and item["status"] != "PASS")
    require(failed < limit, f"the factory's checks failed {failed} times in round {job['round']}; "
                            f"run job advance {job['id']} needs-human")


# ---- the way back of a paused job: what GitHub can still show (INTAKE-07) ----


def candidate_effects(job, repository, base, method):
    """Ledger name -> effect class for the effects of the job's current candidate, bound exactly as `publish` and
    `merge-nominated` bind them. A launch, or an entry of an earlier candidate, is none of these."""
    head = (job.get("candidate") or {}).get("head")
    if not isinstance(head, str):
        return {}
    publication = {"head": head, "branch": job["branch"], "repository": repository}
    bound = {"push": publication, "pr_create": {**publication, "base": base}}
    if job.get("pr"):
        request = {"pr": job["pr"], "head": head, "repository": repository}
        bound.update(pr_ready=request, merge={**request, "method": method})
    return {effect_name(kind, bind_digest(kind, job["id"], values)): kind for kind, values in bound.items()}


def recorded_pr_open(job, pr, base):
    """Whether `pr`, read by the number the job recorded, is still the open pull request of this candidate."""
    return (pr["state"] == "OPEN" and pr["headRefOid"] == job["candidate"]["head"]
            and pr["headRefName"] == job["branch"] and pr["baseRefName"] == base and pr["isCrossRepository"] is False)


def marked_read_back(job, effects, base, *, origin_head, view_pr, merge_seen):
    """The read-back of a marked job, for `resume` and `reconcile`: "completed" only on positive evidence that the
    state exists, otherwise "absent", which stays UNKNOWN. It confirms the state, not who produced it. So a merge
    is never completed (a person could have merged) and a pull request nobody recorded is never adopted.
    `origin_head`, `view_pr` (by the recorded number) and `merge_seen` read GitHub and note it; none sends."""
    def read_back(name):
        kind = effects.get(name)
        done = False
        if kind == "push":
            done = origin_head() == job["candidate"]["head"]
        elif kind == "pr_create":
            done = bool(job.get("pr")) and recorded_pr_open(job, view_pr(), base)
        elif kind == "pr_ready":
            pr = view_pr()
            done = pr["isDraft"] is False and pr["headRefOid"] == job["candidate"]["head"]
        elif kind == "merge":
            merge_seen(view_pr())
        return "completed" if done else "absent"

    return read_back


def reconcile_marked(context, job, read_back, clock):
    """Read back every started or unknown entry of a marked job's ledger and record the outcome. A launch has no
    read-back and is left alone."""
    from _effect_fence import reconcile
    from _nomination_authority import STARTED, UNKNOWN, AuthorityError
    from _nomination_store import NominationBindingError, NominationStoreError

    try:
        ledger = context.authority.load(job)["ledger"]
    except (AuthorityError, NominationBindingError, NominationStoreError):
        raise ValidationError("the effect ledger of the job cannot be read") from None
    for name, status in sorted(ledger.items()):
        if status in (STARTED, UNKNOWN) and not name.startswith("launch-"):
            reconcile(context.authority, job, name, read_back, clock=clock)


def activate_intake(root, home, *, allowlist, now):
    """D-15: switch connected intake on for the account, as of `now`: the witness, then the store's genesis
    header, then the version 2 record. Until the record is written the account reads "partial" and refuses, and
    running this again completes it; it also replaces the witness a state reset left behind. The caller
    (`job activate`) holds the state lock exclusively and has made every check."""
    from _config import load_config
    from _nomination_store import Limits, NominationStore
    from _safety_state import read_record_for_activation, state_directory, upgrade_record, write_witness

    root, record = Path(root), read_record_for_activation(home=home)
    write_witness(home, {**{key: record[key] for key in ("genesis_id", "repository_id", "repository")},
                         "activated_at": now, "allowlist": allowlist})
    limits = Limits(**INTAKE_LIMITS, concurrency=load_config(root / "factory")["concurrency"])
    NominationStore(state_directory(home=home) / "nominations", limits, lambda: now,
                    root / "factory" / ".creation.lock", root / "factory" / "jobs").stamp_genesis(
        record["genesis_id"])
    upgrade_record(home, now)
    mark_intake_active(root)


@contextmanager
def intake_context(root, lease, claim=True):
    """Connect the Phase 8 store and the per-effect checkpoint to one checked command of an activated account.

    Only `lease.record` and `lease.state_root` are read. With `claim`, the command that owns the command lock
    also holds the controller claim until it ends and sweeps the marked jobs before and after its body; a factory
    child never does either."""
    global _INTAKE, _CAUSE, _ALLOWLIST_FAILED
    from _config import load_config
    from _controller_claim import ClaimError, command_claim, owns_command_lock, require_held
    from _nominated_comment import allowlisted
    from _nomination_authority import NominationAuthority
    from _nomination_store import Limits, NominationStore, NominationStoreError, configure_gate, reset_gate
    from _safety_state import StateError, read_witness
    from _state_genesis import verify

    root, state_root, record = Path(root), Path(lease.state_root), lease.record
    target = {"repository_id": record["repository_id"], "repository": record["repository"]}
    previous = _INTAKE
    try:
        with ExitStack() as held:
            try:
                concurrency = load_config(root / "factory")["concurrency"]
                allowlist = read_witness(home=state_root.parent)["allowlist"]
                store = NominationStore(
                    state_root / "nominations", Limits(**INTAKE_LIMITS, concurrency=concurrency),
                    lambda: int(time.time()), root / "factory" / ".creation.lock", root / "factory" / "jobs",
                    claim_check=require_held, configured_concurrency=concurrency,
                    genesis_check=lambda: verify(state_root, target)["genesis_id"], claim_target=target,
                    owner_jobs=functools.partial(owner_jobs, state_root), queue_behind_waiting=True)
                if claim and owns_command_lock(state_root):
                    held.enter_context(command_claim(state_root, target))
            except (ClaimError, StateError) as error:
                raise _refusal(error) from None
            except NominationStoreError:
                raise ControllerRefused("nomination state is unavailable") from None
            source = RecordedSource(record["repository"], state_root)

            def allowlist_check(user_id):
                global _ALLOWLIST_FAILED
                try:
                    listed = allowlisted(allowlist, root, user_id)
                except Exception:
                    _ALLOWLIST_FAILED = True
                    raise
                _ALLOWLIST_FAILED = False
                return listed

            configure_gate(store)
            held.callback(reset_gate)
            configure_checkpoint(store, source, source, allowlist_check,
                                 pin_check=lambda job: versions_match(root, state_root, job["id"]))
            held.callback(reset_checkpoint)
            _CAUSE, _ALLOWLIST_FAILED = None, False
            context = _INTAKE = SimpleNamespace(
                store=store, source=source, allowlist_check=allowlist_check, state_root=state_root,
                authority=NominationAuthority(store, source, source, allowlist_check), record=record, root=root,
                unreadable=set(), newly_paused=set())
            # No other command can be running beside the lock owner, so what is started now was left behind.
            sweeping = claim and owns_command_lock(state_root)
            if sweeping:
                context.newly_paused.update(sweep_marked(root, context))
            try:
                yield context
            finally:
                if sweeping:
                    try:
                        sweep_marked(root, context)
                    except Exception:  # the command's own result stands
                        print("factory: warning: the exit sweep did not finish; the next command sweeps again",
                              file=sys.stderr)
                    write_intake_status(root, context)
    finally:
        _INTAKE = previous


# ---- the status view of an activated account (D-13, D-14, DASH-04) ----

STATUS_NAME = "intake-status.json"  # in factory/jobs, read by the dashboard page only
ACTIVE_NAME = ".intake-active.json"  # beside it: the page's sign of activation when there is no status view
STATUS_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
WORKING_STAGES = ("intake", "spec", "build", "gate", "review", "approve", "merging")
WAITING_STAGES = ("needs-human", "needs-info")
HELD_REASONS = {"merge-decision": "merge decision", "escalated": "approver escalated"}


def mark_intake_active(root):
    """Leave in this checkout that the account is activated, apart from the status view: without either the page
    would read it as never activated. Only the page reads it. A failure warns and changes nothing else."""
    jobs = Path(root) / "factory" / "jobs"
    try:
        jobs.mkdir(exist_ok=True)
        if not os.path.lexists(jobs / ACTIVE_NAME):
            with open_directory(jobs) as directory:
                write_private(directory, ACTIVE_NAME, b'{"version": 1}\n')
    except (OSError, ValidationError):
        print("factory: warning: the page's activation marker was not written", file=sys.stderr)


def write_intake_status(root, context):
    """Replace `factory/jobs/intake-status.json` with what waits and why, as of now. It is a view: no command reads
    it. A failure warns once, leaves an unreadable view in place of the older one where it can (the page then shows
    UNKNOWN) and changes nothing else."""
    jobs = Path(root) / "factory" / "jobs"
    mark_intake_active(root)
    try:
        value = {"version": 1, "as_of": _status_time(int(time.time())),
                 "repository": context.record["repository"], "entries": _status_entries(jobs, context)}
        jobs.mkdir(exist_ok=True)
        with open_directory(jobs) as directory:
            write_private(directory, STATUS_NAME, (json.dumps(value, indent=1) + "\n").encode())
    except Exception:  # the command's own result stands
        try:  # the page shows a view it cannot read as UNKNOWN, and a missing one as no view at all
            with open_directory(jobs) as directory:
                write_private(directory, STATUS_NAME, b"{}\n")
        except Exception:
            with suppress(OSError):
                (jobs / STATUS_NAME).unlink()
        print("factory: warning: the intake status view was not written", file=sys.stderr)


def _status_time(value):
    """The page's time form of an epoch second or of a job record's time; None for anything else."""
    if type(value) is int:
        try:
            return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (OverflowError, OSError, ValueError):
            return None
    return value if isinstance(value, str) and STATUS_TIME.fullmatch(value) else None


def _status_entry(state, *, issue=None, comment_id=None, repository=None, requester_id=None, requester_login=None,
                  job=None, position=None, reason=None, since=None):
    """One entry. A value of the wrong type is None, which the page shows as UNKNOWN."""
    def number(value):
        return value if type(value) is int and value > 0 else None

    issue, comment_id = number(issue), number(comment_id)
    url = (f"https://github.com/{repository}/issues/{issue}#issuecomment-{comment_id}"
           if repository and issue and comment_id else None)
    return {"issue": issue, "comment_url": url, "requester_id": number(requester_id),
            "requester_login": requester_login if isinstance(requester_login, str) and requester_login else None,
            "state": state, "job": job, "position": position, "reason": reason, "since": _status_time(since)}


def _status_entries(jobs, context):
    """The queued nominations, oldest first, then each nominated job of this checkout that is not finished."""
    from _controller_claim import shared_pause_state
    from _nomination_store import JOB_ID

    shared = PAUSE_LABELS["shared safety pause"] if shared_pause_state(context.state_root) is not None else None
    entries = []
    try:
        queued = context.store.queued()
    except Exception:  # an unreadable queue is not an empty one
        entries.append(_status_entry("UNKNOWN", reason="the queue cannot be read"))
        queued = []
    for position, record in enumerate(queued, 1):
        note = read_intake_note(context.state_root, f"c-{record['comment_id']}.json") or {}
        entries.append(_status_entry(
            "queued", issue=record["issue"], comment_id=record["comment_id"],
            repository=context.record["repository"], requester_id=record["nomination"]["author_id"],
            requester_login=note.get("login") if note.get("key") == record["key"] else None,
            position=position, reason=shared, since=record["recorded_at"]))
    try:
        names = sorted(os.listdir(jobs))
    except FileNotFoundError:
        names = []
    for name in names:
        if JOB_ID.fullmatch(name):
            try:
                entry = _job_status(jobs, name, context, shared)
            except Exception:  # not BaseException: an interrupt is never contained
                entry = _status_entry("UNKNOWN", job=name)
            if entry is not None:
                entries.append(entry)
    return entries


def _job_status(jobs, name, context, shared):
    """The entry of one job, or None for a finished job and for one that is no nominated job."""
    from _controller_claim import retired_record
    from _nomination_store import TERMINAL_STAGES

    try:
        with open_directory(jobs / name) as directory:
            job = json.loads(read_regular(directory, "job.json", MAX_RUN_BYTES))
        require(isinstance(job, dict) and job.get("id") == name, "job record is invalid")
    except (OSError, ValueError, ValidationError):
        # A retired job was abandoned; any other job that cannot be read is UNKNOWN.
        return None if retired_record(context.state_root, name) is not None else _status_entry("UNKNOWN", job=name)
    stage = job.get("stage")
    if stage in TERMINAL_STAGES or not ("nomination" in job or job.get("pipeline") == "nominated"):
        return None
    known = {"job": name, "issue": job.get("issue"), "repository": context.record["repository"]}
    if "nomination" not in job:  # D-17: it gets no further work
        return _status_entry("UNKNOWN", reason="no nomination marker", **known)
    state = context.authority.load(job)
    active = state["active"]
    login = (read_intake_note(context.state_root, f"c-{active['comment_id']}.json") or {}).get("login")
    known.update(comment_id=active["comment_id"], requester_id=active["author_id"], requester_login=login)
    if name in context.unreadable:
        return _status_entry("UNKNOWN", reason="the job state cannot be read", **known)
    if resume_unrecorded(job, active):
        return _status_entry("UNKNOWN", reason="the job can only be abandoned", **known)
    if state["paused"]:
        note = read_intake_note(context.state_root, f"p-{name}.json") or {}
        if note.get("active", active["key"]) != active["key"]:  # of an earlier pause
            note, cause = {}, None
        else:
            cause = noted_cause(context.state_root, name)
        return _status_entry("paused", reason=pause_label(state["pause_reason"], cause),
                             since=note.get("paused_at"), **known)
    if "abandon_only" in job or os.path.lexists(context.state_root / "intake" / f"x-{name}.json"):
        return _status_entry("UNKNOWN", reason="the job can only be abandoned", **known)
    if retired_record(context.state_root, name) is not None:
        return _status_entry("UNKNOWN", reason="an abandon is not finished", **known)
    candidate, writes = job.get("candidate"), job.get("writes", [])
    if (candidate is not None and not (candidate.get("publication") in ("not-started", "confirmed")
                                       and candidate.get("merge") in (None, "confirmed"))
            or not all(entry.get("state") in ("not-sent", "confirmed") for entry in writes)):
        return _status_entry("UNKNOWN", reason=PAUSE_LABELS["effect unconfirmed"], **known)
    if stage in WAITING_STAGES:
        return _status_entry("waiting", since=job.get("updated"), **known)
    if stage not in WORKING_STAGES:
        return _status_entry("UNKNOWN", **known)
    if shared:
        return _status_entry("paused", reason=shared, **known)
    if stage == "approve" and "hold" in job:
        return _status_entry("held", reason=HELD_REASONS[job["hold"]["reason"]], since=job["hold"].get("at"),
                             **known)
    return _status_entry("running", since=job.get("started"), **known)


def held_slots(context, jobs, *, admitting=None):
    """Job ids that hold a concurrency slot although their stage does not show it (P-05, D-18). Of `jobs`, this
    checkout's: each unfinished marked job that is paused, has an unrecorded resume or whose authority cannot be
    read. Of the account: each job the store still holds that is none of these checkout's jobs, as after a claim
    override, unless its own checkout's record shows it finished or never made, or it is of the issue
    `admitting`."""
    from _nomination_authority import AuthorityError
    from _nomination_store import (ADMITTED, ADMITTED_UNPUBLISHED, TERMINAL_STAGES, NominationBindingError,
                                   NominationStoreError)

    held, own = [], []
    for job in jobs:
        if "nomination" not in job:
            continue
        own.append((job["id"], job["nomination"]))
        if job["stage"] in TERMINAL_STAGES:
            continue
        try:
            state = context.authority.load(job)
            if state["paused"] or resume_unrecorded(job, state["active"]):
                held.append(job["id"])
        except (AuthorityError, NominationBindingError, NominationStoreError):
            held.append(job["id"])  # what cannot be read keeps its slot
    try:
        records = context.store.entries().values()
    except NominationStoreError as exc:
        raise ValidationError(f"nomination state is unavailable: {exc}") from None
    for record in records:
        if (record["tombstone"] or record["job_id"] is None or record["terminal_at"] is not None
                or record["disposition"] not in (ADMITTED, ADMITTED_UNPUBLISHED) or record["issue"] == admitting
                or (record["job_id"], {"key": record["key"], "digest": record["digest"]}) in own):
            continue
        folder = owner_jobs(context.state_root, record)
        if folder is not None:
            if record["disposition"] == ADMITTED_UNPUBLISHED and not os.path.lexists(folder / record["job_id"]):
                continue  # its own checkout made no job; `reconcile` closes it
            try:
                with open_directory(folder / record["job_id"]) as directory:
                    other = json.loads(read_regular(directory, "job.json", MAX_RUN_BYTES))
                # Only the record's own job: its issue and its nomination marker, not the id alone.
                if (other["id"] == record["job_id"] and other["issue"] == record["issue"]
                        and other["nomination"] == {"key": record["key"], "digest": record["digest"]}
                        and other["stage"] in TERMINAL_STAGES):
                    continue
            except (OSError, ValueError, KeyError, TypeError, ValidationError):
                pass
        held.append(record["job_id"])
    return held


def read_intake_note(state_root, name):
    """The object in one owner-only note of `<state>/intake/`, or None when there is no readable one."""
    try:
        with open_directory(Path(state_root) / "intake") as handle:
            value = json.loads(read_regular(handle, name, NOTE_BYTES, private=True))
    except (OSError, ValueError, ValidationError):
        return None
    return value if isinstance(value, dict) else None


def reserved_job_ids(context):
    """Job ids that an admission of any checkout of this account has used: the j-note names and the job ids of
    the store's records. A new job never takes one of their numbers."""
    try:
        names = os.listdir(Path(context.state_root) / "intake")
    except FileNotFoundError:
        names = []
    noted = {name[2:-5] for name in names if name.startswith("j-") and name.endswith(".json")}
    return noted | {entry["job_id"] for entry in context.store.entries().values() if entry["job_id"]}


def owner_jobs(state_root, record):
    """The jobs directory of the checkout that admitted `record`'s job, or None when that is unknown: no
    readable owner note of this record, or no checkout there with a `job` command and a jobs directory. Only
    that directory can say the job was never published (INTAKE-03)."""
    note = read_intake_note(state_root, f"j-{record['job_id']}.json")
    if not (note is not None and note.get("version") == 1 and note.get("job") == record["job_id"]
            and note.get("key") == record["key"] and note.get("issue") == record["issue"]
            and isinstance(note.get("checkout"), str) and os.path.isabs(note["checkout"])):
        return None
    factory = Path(note["checkout"]) / "factory"
    try:
        if stat.S_ISREG(os.stat(factory / "bin" / "job").st_mode) and stat.S_ISDIR(os.lstat(factory / "jobs").st_mode):
            return factory / "jobs"
    except (OSError, ValueError):
        pass
    return None


def write_intake_note(state_root, name, value):
    """One owner-only note in `<state>/intake/`, replaced whole and durably."""
    directory = Path(state_root) / "intake"
    directory.mkdir(mode=0o700, exist_ok=True)
    with open_directory(directory) as handle:
        write_private(handle, name, (json.dumps(value, sort_keys=True) + "\n").encode())


def _cutoff_note(state_root, issue):
    """The times of `intake/i-<issue>.json`; {} when there is none. One that cannot be read, or that holds
    anything else than a whole well-formed note, refuses: an unknown cutoff lets no comment through."""
    name = f"i-{issue}.json"
    note = read_intake_note(state_root, name)
    if note is None:
        require(not os.path.lexists(Path(state_root) / "intake" / name), "an intake cutoff note cannot be read")
        return {}
    times = {key: value for key, value in note.items() if key != "version"}
    require(type(note.get("version")) is int and note["version"] == 1 and times
            and set(times) <= {"ended_at", "rejected_at"}
            and all(type(value) is int and value > 0 for value in times.values()),
            "an intake cutoff note is invalid")
    return times


def cutoff_note_broken(state_root, issue):
    try:
        _cutoff_note(state_root, issue)
    except ValidationError:
        return True
    return False


def replace_cutoff_note(state_root, issue, at):
    """Write a cutoff of `at` over a note that cannot be used, for the approved `reset-cutoff`. It replaces in one
    step whatever is at the name, a link or a file open to others too, so there is never a moment without a note."""
    temporary = f"i-{issue}.json.new"
    directory = Path(state_root) / "intake"
    directory.mkdir(mode=0o700, exist_ok=True)
    content = (json.dumps({"version": 1, "ended_at": at, "rejected_at": at}, sort_keys=True) + "\n").encode()
    with open_directory(directory) as handle:
        try:
            os.unlink(temporary, dir_fd=handle)
        except FileNotFoundError:
            pass
        write_private(handle, temporary, content, replace=False)
        os.replace(temporary, f"i-{issue}.json", src_dir_fd=handle, dst_dir_fd=handle)
        os.fsync(handle)


def note_cutoff(state_root, issue, **times):
    """Keep the latest `ended_at` and `rejected_at` of one issue."""
    found = _cutoff_note(state_root, issue)
    for key, value in times.items():
        found[key] = max(value, found.get(key, value))
    write_intake_note(state_root, f"i-{issue}.json", {"version": 1, **found})


def _end_time(job):
    try:
        return int(datetime.strptime(job["ended"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (KeyError, TypeError, ValueError):
        return None


def issue_cutoff(state_root, store, jobs, issue, job_id=None):
    """The time a comment must be newer than, by more than the skew margin, to start or resume work on `issue`
    (D-16): the latest confirmed end, abandonment or rejected form and, for the paused job `job_id`, its pause.
    0 when there is none. `jobs` are the readable jobs of this checkout.

    The end of a finished job read here stands for its store records: their `terminal_at` can be set much later,
    by the sweep of another admission."""
    from _nomination_store import ABANDONED_UNKNOWN, ADMITTED, INVALID, RESUME, TERMINAL_STAGES

    ended = {job["id"]: _end_time(job) for job in jobs
             if job.get("issue") == issue and job.get("stage") in TERMINAL_STAGES}
    ended = {name: at for name, at in ended.items() if at is not None}
    times = [0, *ended.values(), *_cutoff_note(state_root, issue).values()]
    for record in store.entries().values():
        if record["issue"] != issue or record["terminal_at"] is None:
            continue
        if record["disposition"] in (INVALID, ABANDONED_UNKNOWN) or (
                record["disposition"] in (ADMITTED, RESUME) and record["job_id"] is not None
                and record["job_id"] not in ended):
            times.append(record["terminal_at"])
    if job_id is not None:
        paused = read_intake_note(state_root, f"p-{job_id}.json")
        at = None if paused is None else paused.get("paused_at")
        # No note, or one without a real time: paused now, never resumed.
        times.append(at if type(at) is int and at > 0 else int(time.time()))
    return max(times)


class UncertainAction(ValidationError):
    """The uncertain outcome was saved and published."""


class LaunchAlreadyReserved(ValidationError):
    """A prior reservation may represent a launch with unknown effects."""


def _publish(path, root, run, report_error):
    observed_changed = False
    if run.get("mode") == ORDINARY:
        row = run["scenarios"][ORDINARY]
        job = current_job(root, run) or {}
        candidate = job.get("candidate") or {}
        state = candidate.get("publication", "absent")
        require(state in {"absent", "not-started", "push-started", "pr-started", "confirmed"},
                "ordinary publication state is invalid")
        observed = {"job": job.get("id"), "head": candidate.get("head"), "base": candidate.get("base"),
                    "pr": job.get("pr"), "check": run["check"], "publication_state": state,
                    "publication": ("confirmed" if state == "confirmed" else
                                    "uncertain" if state in {"push-started", "pr-started"} else "not-started"),
                    "merge_state": candidate.get("merge")}
        if staged_run(run):
            observed["intake"] = {
                "source": "maintainer" if job else None,
                "state": (job.get("admission") or {}).get("effect"),
                "recovery": (run.get("intake_recovery") or {}).get("result"),
            }
        if job.get("remote_gate") == "PASS" and any(
                item.get("operation") == "remote-check" and item.get("outcome") == "confirmed"
                and (item.get("context") or {}).get("head") == candidate.get("head")
                for item in run["history"]):
            observed["remote_check"] = "PASS"
        observed_changed = row.get("observed") != observed
        row["observed"] = observed
    try:
        usage = report_usage(root, run)
    except (OSError, ValidationError):
        usage = None
    try:
        if observed_changed or usage != run["presentation"]["usage"]:
            run["presentation"]["usage"] = usage
            save_run(path, run)
        refresh_report(path, run)
    except (OSError, ValidationError):
        if report_error is not None:
            report_error()
        else:
            raise ValidationError("report write failed; use local prepare to repair") from None


def _record_observation(path, run, record, result):
    require(result.get("result") in ("PASS", "FAIL", "UNKNOWN"), "invalid browser proof result")
    for key in ("result", "observed", "reason", "warning"):
        if key in result:
            record[key] = result[key]
    if "png" in result:
        try:
            record["screenshot"] = persist_screenshot(path, run, record, result["png"])
        except (OSError, ValidationError):
            record["warning"] = "screenshot-unavailable"
    record["state"] = "recorded"
    record["observed_at"] = datetime.now(timezone.utc).isoformat()
    _, run["dashboard"], _ = verdicts(run)
    save_run(path, run)


def settle_checkpoint(path, root, run, which, observer):
    record = run["presentation"]["checkpoints"].get(which)
    if not checkpoint_action(run, which, record) or record["state"] == "recorded":
        return False
    if (len(run["history"]) != record["sequence"] or run.get("active")
            or run.get("pending") or record["observation_attempts"] >= 2):
        _record_observation(path, run, record, {"result": "UNKNOWN",
                                              "reason": "observation-interrupted"})
        return True

    if record["state"] == "pending":
        try:
            record["expected"] = expected_cards(run, which)
            record["ui_snapshot"] = capture_ui_snapshot(root, run, which)
            record["dashboard_digest"] = hashlib.sha256(dashboard_asset()).hexdigest()
        except PROOF_ERRORS:
            _record_observation(path, run, record, {"result": "UNKNOWN",
                                                  "reason": "dashboard-input-unavailable"})
            return True
    else:
        try:
            current = hashlib.sha256(dashboard_asset()).hexdigest()
        except PROOF_ERRORS:
            current = None
        if not current or current != record.get("dashboard_digest") or not record.get("ui_snapshot"):
            _record_observation(path, run, record, {"result": "UNKNOWN",
                                                  "reason": "dashboard-snapshot-stale"})
            return True
    record["state"] = "attempting"
    record["observation_attempts"] += 1
    save_run(path, run)
    try:
        result = observer(run, record)
    except PROOF_ERRORS:
        result = {"result": "UNKNOWN", "reason": "dashboard-observation-unavailable"}
    _record_observation(path, run, record, result)
    return True


def _retry_binding(run):
    record = run["presentation"]["checkpoints"].get("first")
    require(run["scenarios"]["failing-check"]["result"] == "PASS"
            and checkpoint_action(run, "first", record)
            and record.get("state") == "recorded"
            and record["sequence"] == len(run["history"]),
            "a confirmed first attempt and its pre-retry dashboard disposition are required")
    result = checkpoint_verdict(run, "first")
    require(record.get("result") == result and result in ("PASS", "UNKNOWN"),
            "the first dashboard disposition failed or no longer matches its evidence")
    return {"action_id": record["action_id"], "result": result,
            "digest": evidence_digest(record), "diagnostic_only": result == "UNKNOWN"}


def _context(reader, root, run, operation):
    first = _retry_binding(run) if operation == "retry" else None
    current = reader(root, run, operation)
    if first is not None:
        current = {**current, "first_checkpoint": first}
    return current


def _check_path(run, root):
    require(run["version"] in (2, 3), "legacy runs are read-only; use a fresh validation record")
    if run.get("checkout") is not None:
        require(Path(run["checkout"]).resolve() == Path(root).resolve(), "validation checkout changed")


def _verifying_step(run):
    """Whether the step at the run's cursor only records work already done; False when that cannot be told."""
    try:
        steps = ordinary_steps(run) if run.get("mode") == ORDINARY else STEPS[run["scenario"]]
        cursor = run["cursor"]
        return type(cursor) is int and cursor >= 0 and steps[cursor].startswith("verify-")
    except (KeyError, IndexError, TypeError, AttributeError, ValidationError):
        return False


@contextmanager
def _held_run(root, run):
    """The refusals of a run, then the controller lease for the whole `drive` or `execute` (D-05), so that
    nothing of the run is saved or published for anybody but the holder."""
    _check_path(run, root)
    require_unprotected_run(root, run)
    with controller_run_lease(root, run.get("repository"), os.environ, verifying=_verifying_step(run)):
        yield


@contextmanager
def _admission_command(root, run, command):
    """The controller command of an admission recovery or cancellation (D-05, D-06)."""
    with controller_command(root, command=command, environment=os.environ) as lease:
        if run.get("repository") != lease.record["repository"]:
            raise ControllerRefused("target mismatch")
        yield


def _record_skip(path, root, run):
    steps = ordinary_steps(run) if run.get("mode") == ORDINARY else STEPS[run["scenario"]]
    operation = steps[run["cursor"]]
    require(operation in {"runner-before", "runner-after"}, "invalid derived skip slot")
    check_slot(run, operation)
    job = current_job(root, run)
    folder = root / "factory" / "jobs" / job["id"]
    with open_directory(folder) as directory:
        report = read_regular(directory, "build.md", 1024 * 1024)
    require(report.splitlines()[:1] == [b"STATUS: READY"], "builder report changed before skip")
    run["history"].append({"operation": "skip-runner-check", "outcome": "skipped",
                           "scenario": run["scenario"], "cursor": run["cursor"],
                           "report_digest": hashlib.sha256(report).hexdigest()})
    run["cursor"] += 1
    save_run(path, run)


def _prepare(path, root, run, read_context, observer, report_error):
    if not run.get("active"):
        for which in checkpoints_for(run):
            if settle_checkpoint(path, root, run, which, observer):
                _publish(path, root, run, report_error)
    if run["active"] is not None or run["status"] != "PAUSED":
        _publish(path, root, run, report_error)
        return None
    if run["pending"] is not None:
        if run["pending"].get("operation") == "retry":
            _retry_binding(run)
        _publish(path, root, run, report_error)
        return run["pending"]
    while (operation := next_operation(root, run)) == "skip-runner-check":
        if run["version"] == 3:
            _record_skip(path, root, run)
        else:
            run["cursor"] += 1
    pending = propose(run, operation, run["scenario"], _context(read_context, root, run, operation))
    save_run(path, run)
    _publish(path, root, run, report_error)
    return pending


def prepare(path, root, *, observer=observe_checkpoint, report_error=None):
    """Repair supervised presentation evidence and show the next action."""
    if protected_checkout(root):
        require_unprotected_run(root, read_run(path))
    with locked_run(path) as run:
        _check_path(run, root)
        require_unprotected_run(root, run)
        require(run["version"] == 2, "scoped runs prepare through drive")
        return _prepare(path, root, run, context, observer, report_error)


def _require_no_git_hooks(root):
    try:
        monitor = git(root, "config", "--get", "core.fsmonitor", allowed=(0, 1))
        require(monitor.returncode == 1 or text(monitor).lower() in {"false", "no", "off", "0"},
                "ordinary validation cannot authorize a configured Git filesystem monitor")
        hooks = Path(text(git(root, "rev-parse", "--path-format=absolute", "--git-path", "hooks")))
        require(hooks.is_absolute() and not hooks.is_symlink(),
                "ordinary Git hooks directory is not verified")
        if hooks.exists():
            require(hooks.is_dir() and not any(
                not entry.name.endswith(".sample") and (entry.is_symlink() or entry.stat().st_mode & 0o111)
                for entry in hooks.iterdir()), "ordinary validation cannot authorize active Git hooks")
    except (OSError, ValueError, WorktreeError) as exc:
        raise ValidationError("could not verify ordinary Git hook scope") from exc


def _scoped_reader(grant, reader, read_provider):
    def capture(root, run, operation):
        provider = read_provider(root, grant["provider"]["hook_files"])
        if run.get("mode") == ORDINARY:
            if grant.get("hook_mode") not in HOOK_MODES:
                require(not provider.get("manifests") and not provider.get("hook_files"),
                        "ordinary validation cannot authorize configured Copilot hooks")
            _require_no_git_hooks(root)
            job = current_job(root, run)
            if job is not None:
                worktree = root / ".worktrees" / job["id"]
                if worktree.exists():
                    require(worktree.resolve() == worktree, "ordinary worktree changed")
                    _require_no_git_hooks(worktree)
        current = reader(root, run, operation)
        current["provider"] = provider
        if grant.get("hook_mode") == "local-risk":
            current["risk_digest"] = run["grant"]["risk_digest"]
            if operation == "preflight":
                current["launches"] = ["acp-session-new"]
            elif operation in ROLES:
                current["launches"] = ["acp-session-new", "model-role"]
        elif grant.get("hook_mode") == ACCEPTED_HOOKS:
            current["risk_digest"] = run["grant"]["risk_digest"]
            if operation in ROLES:
                current["launches"] = ["acp-session-new", "model-role"]
        check_context(run, grant, current)
        if run.get("mode") == ORDINARY and operation == "publish":
            current["target_check_scope"] = {
                "check": run["check"], "base": run["base"], "base_sha": grant["base_sha"],
                "poll": grant["poll"],
            }
        return current
    return capture


def _local_risk_worktree(root, run, grant, *, must_exist=False):
    """Observe the assigned worktree only; this does not contain hook effects."""
    job = current_job(root, run)
    if job is None:
        require(not must_exist, "assigned worktree is missing")
        return "absent"
    worktree = root / ".worktrees" / job["id"]
    require(Path(job["worktree"]) == worktree, "assigned worktree changed")
    if not worktree.exists():
        require(not must_exist, "assigned worktree is missing")
        return "absent"
    require(not (root / ".worktrees").is_symlink() and not worktree.is_symlink()
            and worktree.resolve(strict=True) == worktree, "assigned worktree changed")
    _require_no_git_hooks(root)
    _require_no_git_hooks(worktree)
    if job.get("candidate"):
        check_candidate(root, run, grant, "committed-gate")
    else:
        try:
            require(Path(text(git(worktree, "rev-parse", "--show-toplevel"))).resolve() == worktree
                    and text(git(worktree, "branch", "--show-current")) == job["branch"]
                    and text(git(worktree, "rev-parse", "HEAD")) == grant["base_sha"],
                    "assigned worktree branch or head changed")
            changed = names(git(worktree, "diff", "--no-renames", "--name-only", "-z", "HEAD", "--"))
            changed |= names(git(worktree, "ls-files", "--others", "--exclude-standard", "-z"))
            selected, _ = _selected_source_paths(grant)
            require(changed <= selected, "assigned worktree contains unexpected paths")
        except (OSError, ValueError, WorktreeError) as exc:
            raise ValidationError("cannot verify assigned worktree") from exc
    return "checked"


def _launch_claim(run, action_id, digest, operation, launch):
    require(isinstance(action_id, str) and RUN_ID.fullmatch(action_id)
            and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
            and operation in ROLES | {"preflight"} and launch in {"acp", "role"}
            and (operation != "preflight" or launch == "acp"), "invalid launch reservation")
    name = f"validation-{run['id']}-{action_id}-{launch}.claim"
    value = {"run_id": run["id"], "action_id": action_id, "action_digest": digest,
             "operation": operation, "launch": launch}
    return name, value


def reserve_launch(operation, launch):
    """Durably reserve a single hook-capable start without authorizing it."""
    state, action_id, digest = action_binding()
    run = read_run(state)
    if staged_run(run):
        active_action(Path(run["checkout"]), {operation})
    action = run.get("active") or {}
    require(run.get("status") == "RUNNING" and action.get("id") == action_id
            and action.get("digest") == digest and action.get("operation") == operation,
            "launch reservation does not match the active action")
    name, value = _launch_claim(run, action_id, digest, operation, launch)
    try:
        with open_directory(state.parent) as directory:
            write_private(directory, name, json.dumps(value, sort_keys=True).encode(), replace=False)
    except FileExistsError as exc:
        raise LaunchAlreadyReserved("launch was already reserved; do not retry") from exc


def _require_launch_claim(state, run, action_id, digest, operation, launch):
    name, expected = _launch_claim(run, action_id, digest, operation, launch)
    try:
        with open_directory(state.parent) as directory:
            observed = json.loads(read_regular(directory, name, 65536, private=True))
    except (OSError, ValueError) as exc:
        raise ValidationError("launch reservation is unavailable") from exc
    require(observed == expected, "launch reservation changed")


def check_launch_boundary(root, operation, stage, *, job_id=None, approval=None, local_writes=None):
    """Revalidate the persisted action and observed inputs around one hook-capable launch."""
    require(stage in {"before-acp", "after-acp", "before-role", "after-role"},
            "unknown launch boundary")
    state, action_id, digest = action_binding()
    root = Path(root)
    require(state.is_absolute() and not state.resolve().is_relative_to(root),
            "launch state must be outside the checkout")
    run = read_run(state)
    action = run.get("active")
    admitted = staged_run(run)
    if admitted:
        active_action(root, {operation} & ROLES)
    require(run.get("status") == "RUNNING" and run.get("pending") is None
            and run.get("mode") == ORDINARY
            and (admitted or (run.get("grant") or {}).get("hook_mode") == "local-risk")
            and Path(run["checkout"]) == root and isinstance(action, dict)
            and action.get("id") == action_id and action.get("digest") == digest
            and action.get("operation") == operation and action.get("run") == run["id"]
            and action.get("scenario") == ORDINARY and action.get("cursor") == run["cursor"]
            and action.get("mode") == ORDINARY and action.get("grant_digest") == run["grant"]["digest"]
            and action.get("authority") == {"human": action_id}
            and all(action.get(key) == run.get(key) for key in
                    ("repository", "operator", "issue", "base", "check", "checkout"))
            and matching_model_binding(run, action),
            "active launch authority does not match the run")
    details = {key: value for key, value in action.items() if key not in {"digest", "authority", "decisions"}}
    require(evidence_digest(details) == digest
            and not any(item.get("id") == action_id for item in run["history"]),
            "active launch action changed or was already consumed")
    grant = read_scope(state, run)
    require(admitted or grant.get("hook_mode") == "local-risk", "local-risk acceptance is unavailable")
    check_slot(run, operation)
    if stage in {"after-acp", "before-role", "after-role"}:
        _require_launch_claim(state, run, action_id, digest, operation, "acp")
    if stage == "after-role":
        _require_launch_claim(state, run, action_id, digest, operation, "role")
    if operation in ROLES:
        decisions = action.get("decisions")
        flags = ORDINARY_APPROVALS[operation]
        require(isinstance(decisions, dict) and set(decisions) == set(flags)
                and all(isinstance(value, str) and DECISION_REF.fullmatch(value)
                        for value in decisions.values())
                and len(set(decisions.values())) == len(flags)
                and grant["read_only_decision"] not in decisions.values(),
                "role launch decisions are unavailable")
        used = {value for item in run["history"] for value in (item.get("decisions") or {}).values()}
        require(used.isdisjoint(decisions.values()), "role launch decisions were already used")
        require(isinstance(approval, dict) and approval.get("action_id") == action_id
                and approval.get("action_digest") == digest and approval.get("decisions") == decisions,
                "role child approval is not bound to the active action")
        job = current_job(root, run)
        require(job is not None and job.get("id") == job_id
                and (action.get("context") or {}).get("job") == job_id,
                "role launch job does not match the active action")
        check_preflight(run, grant)
    else:
        require(operation == "preflight" and job_id is None and approval is None
                and stage in {"before-acp", "after-acp"}, "invalid preflight launch boundary")
    current = _scoped_reader(grant, context, provider_context)(root, run, operation)
    if stage in {"before-acp", "after-acp"}:
        require(current == action["context"], "launch inputs changed")
    elif stage == "before-role":
        require(isinstance(local_writes, dict), "role launch local evidence is unavailable")
        prefix = f"round-{job['round']}"
        usage_pattern = re.compile(rf"usage/[0-9]+-{re.escape(operation)}-round-{job['round']}\.meta\.json")
        usage = [name for name in local_writes if isinstance(name, str) and usage_pattern.fullmatch(name)]
        review = f"{prefix}/review-input.json"
        require(len(usage) == 1 and set(local_writes) == (
                    {usage[0], review} if operation == "reviewer-code" else {usage[0]})
                and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)
                        for value in local_writes.values()),
                "role launch local evidence is invalid")
        expected = dict(action["context"])
        records = dict(expected.get("job_evidence") or {})
        require(records.keys().isdisjoint(local_writes), "role launch local evidence was already present")
        records.update(local_writes)
        expected["job_evidence"] = records
        require(current == expected, "role launch inputs changed")
    elif stage == "after-role":
        require(all(current.get(key) == action["context"].get(key)
                    for key in ("job", "branch", "head", "git_head", "git_branch", "git_base")),
                "role launch changed the assigned branch or head")
    if operation in ROLES and stage in {"before-role", "after-role"}:
        # Per-effect checkpoint around the role launch (AC-305). A no-op for a job without the
        # nomination marker; for a bound job it refuses before the launch, and after the launch
        # records the launch UNKNOWN (never gated) when the nomination was lost during it.
        effect_checkpoint(job, "launch", digest, "before" if stage == "before-role" else "after")
    return _local_risk_worktree(root, run, grant, must_exist=operation in
                                {"spec-writer", "builder", "reviewer-code", "approver"})


def _ordinary_authority(root, run, grant, operation, approval, current):
    if operation == "preflight" and grant.get("hook_mode") == "local-risk":
        pending = run["pending"]
        require(isinstance(approval, dict) and approval.get("approved") is True
                and approval.get("run_id") == run["id"]
                and approval.get("grant_sha256") == run["grant"]["digest"]
                and approval.get("risk_sha256") == run["grant"]["risk_digest"]
                and approval.get("action_id") == pending["id"]
                and approval.get("digest") == pending["digest"],
                "separate action-bound preflight approval is required")
        return approval, None, None
    if operation in ORDINARY_APPROVALS:
        decisions = ordinary_decisions(run, operation, approval)
        require(grant["read_only_decision"] not in decisions.values(),
                "read-only scope does not authorize an ordinary operation")
        if staged_run(run):
            require(accepted_intake(grant)["reference"] not in decisions.values(),
                    "nomination acceptance does not authorize a later operation")
        if operation in ROLES:
            check_role_budget(root, run, grant)
        if operation == "runner-before":
            require(checks_only(current), "ordinary runner check requires the checks-only handoff")
        if operation in {"runner-before", "candidate", "committed-gate", "publish", "merge"}:
            check_candidate(root, run, grant, operation)
        if operation == "committed-gate":
            require(current.get("head") and current.get("worktree")
                    and current["factory_files"].get("factory/checks.sh"),
                    "committed gate inputs are missing")
        if operation == "publish":
            gates = [item for item in run["history"] if item.get("operation") == "committed-gate"
                     and item.get("outcome") == "confirmed"
                     and (item.get("context") or {}).get("job") == current.get("job")
                     and item["context"].get("head") == current.get("head")]
            require(len(gates) == 1, "the ordinary committed gate is not confirmed for this head")
        flags = dict.fromkeys(decisions, True)
        if operation == "merge":
            flags.update(ready=True, merge=True)
        return {**approval, **flags}, None, decisions
    require(approval is None, "ordinary resume cannot execute this operation")
    if operation == "preflight" or operation in ORDINARY_LOCAL:
        return None, {"derived": grant["read_only_decision"], "operation": operation}, None
    require(operation in ORDINARY_READBACK, "ordinary operation has no authority")
    job = current_job(root, run)
    publishes = [item for item in run["history"] if item.get("operation") == "publish"
                 and item.get("outcome") == "confirmed"]
    require(job is not None and len(publishes) == 1, "ordinary publication is not confirmed")
    publish = publishes[0]
    candidate = job.get("candidate") or {}
    scope = publish["context"]
    details = {key: value for key, value in publish.items()
               if key not in {"digest", "authority", "outcome", "decisions", "published_pr"}}
    require(evidence_digest(details) == publish["digest"]
            and publish["run"] == run["id"] and publish.get("mode") == ORDINARY
            and publish.get("grant_digest") == run["grant"]["digest"]
            and publish["authority"] == {"human": publish["id"]}
            and publish["decisions"].get("target_check")
            and scope.get("job") == current.get("job") == job["id"]
            and scope.get("head") == current.get("head") == candidate.get("head")
            and scope.get("branch") == current.get("branch") == job["branch"]
            and scope.get("target_check_scope") == {"check": run["check"], "base": run["base"],
                                                   "base_sha": grant["base_sha"], "poll": grant["poll"]}
            and candidate.get("publication") == "confirmed" and candidate.get("base") == grant["base_sha"]
            and type(job.get("pr")) is int and job["pr"] > 0 and job["pr"] == publish.get("published_pr"),
            "ordinary readback no longer matches the approved published candidate")
    return None, {"derived": publish["decisions"]["target_check"], "publication": publish["id"]}, None


def _require_confirmed_preflight(run, grant):
    check_preflight(run, grant)
    require(any(item.get("operation") == "preflight" and item.get("outcome") == "confirmed"
                for item in run["history"]), "confirmed preflight is required")


def _run_action(path, root, run, approval, operation_executor, read_context, observer, report_error,
                *, grant=None, granted=False):
    require_unprotected_run(root, run)
    pending = run.get("pending")
    require(isinstance(pending, dict), "no action is pending")
    expected = next_operation(root, run)
    require(pending["operation"] == expected, "pending action no longer matches the cursor")
    from _safety_state import activation_state

    if not expected.startswith("verify-"):  # those only record work already done
        # D-15: also grants bound before activation. The preflight probes a model, so nothing else comes first.
        # A partial or unreadable state is refused by the lease's `confirm` below, as a recorded step and also
        # before the executor.
        require(activation_state() != "active", "grant runner is disabled after activation")
    # The command is reentrant; entering again refuses a pause, another checkout or changed code before `begin`.
    with controller_run_lease(root, run.get("repository"), os.environ,
                              verifying=expected.startswith("verify-")) as lease:
        if not expected.startswith("verify-"):  # again, now that the lease holds the state lock
            require(activation_state() != "active", "grant runner is disabled after activation")
        _perform_action(lease, path, root, run, approval, operation_executor, read_context, observer, report_error,
                        grant=grant, granted=granted)


def _perform_action(lease, path, root, run, approval, operation_executor, read_context, observer, report_error,
                    *, grant, granted):
    """`_run_action` for a pending action that matches the cursor, inside its controller lease."""
    pending = run["pending"]
    expected = pending["operation"]
    if grant is not None and grant.get("hook_mode") == "local-risk":
        if expected != "preflight":
            _require_confirmed_preflight(run, grant)
        require(read_scope(path, run) == grant, "local-risk authority changed")
        _local_risk_worktree(root, run, grant, must_exist=expected not in
                             {"preflight", "create", "intake", "route", "advance-spec"})
    elif grant is not None and grant.get("hook_mode") == ACCEPTED_HOOKS:
        require(read_scope(path, run) == grant, "hook acceptance changed")
    if staged_run(run) and expected != "preflight":
        _require_confirmed_preflight(run, grant)
    current = _context(read_context, root, run, expected)
    grant_digest = None
    derived = decisions = None
    if grant is not None:
        check_slot(run, expected)
        if run.get("mode") == ORDINARY:
            require(not granted, "ordinary actions cannot use grant-derived capabilities")
            if grant.get("hook_mode") in HOOK_MODES:
                require(read_scope(path, run) == grant, "hook authority changed")
            approval, derived, decisions = _ordinary_authority(root, run, grant, expected, approval, current)
        elif granted:
            approval = capabilities(root, run, grant, expected, current)
            grant_digest = run["grant"]["digest"]
        else:
            require(expected in PROTECTED, "scoped routine actions must use drive")
        if run.get("mode") != ORDINARY and expected in ("candidate", "publish", "merge"):
            check_candidate(root, run, grant, expected)
    validate_authorization(root, run, expected, approval, current)
    action = begin(run, approval, current, grant_digest=grant_digest, derived=derived)
    if decisions is not None:
        action["decisions"] = dict(decisions)
    save_run(path, run)
    executor_returned = False
    try:
        if (expected == "create" and run.get("mode") == ORDINARY and grant is not None
                and grant.get("hook_mode") == "local-risk"):
            try:
                fresh_create_scope(path, run, grant)
            except ValidationError as exc:
                reject_spent_create_attempt(path, run)
                raise PreDispatchRefused("create authority durability guard refused") from exc
        if needs_nomination_check(expected):
            require_nomination(root, run, grant)
        if not expected.startswith("verify-"):  # those only record work already done
            # Lost state refuses here, as a recorded step. A nomination run's preflight and create go on with a
            # lost ledger alone: creation's own claim refuses it before anything is published.
            lease.confirm(ledger_later=expected in ("preflight", "create")
                          and grant is not None and "nomination" in grant)
        operation_executor(root, run, expected, approval)
        executor_returned = True
        if grant is not None and expected == "preflight":
            check_preflight(run, grant)
        if grant is not None and ((grant.get("hook_mode") == "local-risk" and expected in ROLES | {"preflight"})
                                  or (grant.get("hook_mode") == ACCEPTED_HOOKS and expected in ROLES)):
            require(read_scope(path, run) == grant, "hook authority changed after launch")
            after = _context(read_context, root, run, expected)
            if expected in ROLES:
                require(all(after.get(key) == current.get(key)
                            for key in ("job", "branch", "head", "git_head", "git_branch", "git_base")),
                        "role launch changed the assigned branch or head")
            observation = _local_risk_worktree(
                root, run, grant, must_exist=expected in {"spec-writer", "builder", "reviewer-code", "approver"})
            run.setdefault("launch_observations", {})[action["id"]] = {
                "action_digest": action["digest"], "worktree": observation}
        if run.get("mode") == ORDINARY:
            if expected == "candidate":
                check_candidate(root, run, grant, "committed-gate")
            if expected == "publish":
                job = current_job(root, run)
                require(job.get("candidate", {}).get("publication") == "confirmed"
                        and type(job.get("pr")) is int and job["pr"] > 0
                        and job["candidate"].get("head") == current["head"],
                        "ordinary publication was not confirmed for the approved head and PR")
                action["published_pr"] = job["pr"]
        if expected in {"verify-failure", "verify-success", "verify-ordinary"}:
            require(run["scenarios"][run["scenario"]]["result"] == "PASS",
                    "scenario evidence is incomplete")
    except BaseException as exc:
        if run.get("mode") == ORDINARY and isinstance(exc, ConfirmedMismatch):
            row = run["scenarios"][ORDINARY]
            row.update(result="FAIL", evidence={**(row.get("evidence") or {}),
                                                **{key: current.get(key) for key in ("job", "head")},
                                                "check": run["check"], **exc.evidence})
            run["presentation"]["blocker_code"] = "verified-contradiction"
        contradicted = (expected in ("verify-failure", "verify-success", "verify-ordinary", "remote-check")
                        and run["scenarios"][run["scenario"]]["result"] == "FAIL"
                        and run["presentation"].get("blocker_code") == "verified-contradiction")
        contradicted |= run.get("mode") == ORDINARY and isinstance(exc, ConfirmedMismatch)
        detail = ("local-risk action was not confirmed" if grant is not None
                  and grant.get("hook_mode") == "local-risk" else
                  str(exc) if isinstance(exc, ValidationError) else type(exc).__name__)
        refused = isinstance(exc, PreDispatchRefused) and not executor_returned
        if refused:
            run["presentation"]["blocker_code"] = "pre-dispatch-refused"
            blocker = f"{expected} did not start: {detail}"
        elif contradicted:
            blocker = "Verified evidence contradicted the intended outcome."
        else:
            blocker = f"{expected} was not confirmed; inspect before recovery: {detail}"
        outcome = "refused" if refused or contradicted else "uncertain"
        finish(run, outcome, blocker=blocker)
        save_run(path, run)
        try:
            _publish(path, root, run, report_error)
        except ValidationError as report_exc:
            raise ValidationError(f"{run['blocker']} Also: {report_exc}") from exc
        # Preserve process-control exceptions after the uncertain result is
        # durable and reported; they must not silently become normal failures.
        if not isinstance(exc, Exception):
            raise
        error = UncertainAction if outcome == "uncertain" else ValidationError
        raise error(run["blocker"]) from exc
    finish(run, "confirmed")
    which = None
    if expected == "verify-failure":
        which = "first"
        run["scenario"], run["cursor"] = "success", 0
    elif expected in {"verify-success", "verify-ordinary"}:
        which = "final"
        run["status"] = "COMPLETE"
    else:
        run["cursor"] += 1
    if which:
        run["presentation"]["checkpoints"][which] = {
            "checkpoint": which, "action_id": pending["id"], "run_id": run["id"],
            "sequence": len(run["history"]), "state": "pending", "observation_attempts": 0,
            "result": "UNKNOWN",
        }
    save_run(path, run)
    _publish(path, root, run, report_error)
    if which and settle_checkpoint(path, root, run, which, observer):
        _publish(path, root, run, report_error)


def execute(path, root, approval, operation_executor, context_reader=context, *,
            observer=observe_checkpoint, report_error=None, read_provider=provider_context):
    """Consume one exact human receipt; drive handles grant-covered steps by default."""
    if protected_checkout(root):
        require_unprotected_run(root, read_run(path))
    with locked_run(path) as run, (git_guard_scope(root, path, run)
                                   if staged_run(run) or (run.get("grant") or {}).get("hook_mode") == "local-risk"
                                   else nullcontext()), _held_run(root, run):
        grant = read_scope(path, run) if run["version"] == 3 else None
        if run.get("mode") == ORDINARY:
            operation = next_operation(root, run)
            require(operation in ORDINARY_APPROVALS or
                    (grant.get("hook_mode") == "local-risk" and operation == "preflight"),
                    "ordinary resume requires a protected operation")
            if isinstance(approval, dict) and approval.get("approved") is False:
                pending = run.get("pending")
                require(run["status"] == "PAUSED" and isinstance(pending, dict)
                        and approval.get("action_id") == pending["id"]
                        and approval.get("digest") == pending["digest"],
                        "declined receipt does not match the ordinary action")
                run["status"], run["blocker"] = "BLOCKED", "Operator declined the pending ordinary action."
                save_run(path, run)
                _publish(path, root, run, report_error)
                return run
        reader = (_scoped_reader(grant, context_reader, read_provider) if grant is not None
                  else context_reader)
        _run_action(path, root, run, approval, operation_executor, reader, observer, report_error,
                    grant=grant)
        return run


def _intake_create_action(run, grant):
    in_flight = run.get("active")
    actions = [action for action in run["history"] if action.get("operation") == "create"]
    if isinstance(in_flight, dict) and in_flight.get("operation") == "create":
        actions.append(in_flight)
    require(len(actions) == 1, "the exact consumed creation action is unavailable")
    action = actions[0]
    check_action(run, action, grant, "create")
    expected = intake_identity(run, action)
    require(action["context"].get("target_job") == expected["job"] == grant["target_job"]
            and expected["issue_digest"] == grant["issue_digest"],
            "intake action does not match the maintainer acceptance")
    return action, expected


def recover_admission(path, root, *, report_error=None):
    """Confirm exact interrupted local publication, or permanently close it as unpublished."""
    from _nominated_executor import with_job_intake

    with locked_run(path, nonblocking=True) as run, ExitStack() as held:
        _check_path(run, root)
        require_unprotected_run(root, run)
        require(staged_run(run), "historical intake jobs cannot use local admission recovery")
        grant = read_scope(path, run)
        action, expected = _intake_create_action(run, grant)
        held.enter_context(_admission_command(root, run, "recover-admission"))
        prior = run.get("intake_recovery")
        if prior is not None:
            require(prior["action_digest"] == action["digest"], "intake recovery binding changed")
            _publish(path, root, run, report_error)
            return run
        observed_job = run["scenarios"][ORDINARY]["job"]
        require(run.get("status") in {"RUNNING", "BLOCKED"} and not run.get("pending")
                and run["cursor"] == action["cursor"] and observed_job in (None, expected["job"])
                and (run.get("active") == action if run["status"] == "RUNNING"
                     else run["history"][-1] == action and action.get("outcome") == "uncertain"),
                "only an interrupted local creation can be recovered")
        _require_confirmed_preflight(run, grant)
        confirmed = with_job_intake(root, grant, "recover_intake", expected)
        require(confirmed or observed_job is None, "creation record contradicts unpublished intake")
        outcome = action.get("outcome", "interrupted")
        if run.get("active") is not None:
            finish(run, "uncertain", blocker="Creation acknowledgement was interrupted.")
        run["intake_recovery"] = {"action_digest": expected["action_digest"],
                                  "prior_outcome": outcome,
                                  "result": "published" if confirmed else "unpublished"}
        if confirmed:
            run["history"][-1]["outcome"] = "confirmed"
            run["scenarios"][ORDINARY]["job"] = expected["job"]
            run.update(status="PAUSED", blocker=None, cursor=run["cursor"] + 1)
            run["presentation"]["blocker_code"] = None
        else:
            run.update(status="BLOCKED", blocker="Intake was not published. A fresh nomination is required.")
            run["presentation"]["blocker_code"] = "intake-unpublished"
        save_run(path, run)
        _publish(path, root, run, report_error)
        return run


def cancel_admission(path, root, approval, *, report_error=None):
    """Consume an exact local cancellation while later effects are still provably absent."""
    from _nominated_executor import with_job_intake

    with locked_run(path, nonblocking=True) as run, ExitStack() as held:
        _check_path(run, root)
        require_unprotected_run(root, run)
        require(staged_run(run), "historical intake jobs cannot use local admission cancellation")
        grant = read_scope(path, run)
        action, expected = _intake_create_action(run, grant)
        require(isinstance(approval, dict) and set(approval) == {
            "approved", "run_id", "job", "action_id", "action_digest", "reason"}
            and approval["approved"] is True and approval["run_id"] == expected["run"]
            and all(approval[key] == expected[bound] for key, bound in (
                ("job", "job"), ("action_id", "action"), ("action_digest", "action_digest"))),
            "cancellation must authorize the exact accepted intake")
        active = run.get("active")
        if active is not None:
            require(run["status"] == "RUNNING" and not run.get("pending")
                    and active.get("operation") in {"route", "advance-spec"}
                    and active.get("cursor") == run["cursor"],
                    "later work may have started; do not cancel or release this job")
            check_action(run, active, grant, active["operation"])
        require(run["status"] in {"PAUSED", "BLOCKED", "CANCELLED", "RUNNING"}
                and action.get("outcome") == "confirmed"
                and run["scenarios"][ORDINARY]["job"] == expected["job"]
                and all(item["operation"] in {"preflight", "create", "route"}
                        or (item["operation"] == "advance-spec" and item["outcome"] != "confirmed")
                        for item in run["history"]),
                "later work may have started; do not cancel or release this job")
        held.enter_context(_admission_command(root, run, "cancel-admission"))
        with_job_intake(root, grant, "cancel_intake", expected, approval["reason"])
        if active is not None:
            finish(run, "uncertain", blocker="An interrupted controller action was closed by cancellation.")
        run.update(status="CANCELLED", pending=None, blocker="Intake cancelled before later work began.")
        run["presentation"]["blocker_code"] = "intake-cancelled"
        save_run(path, run)
        _publish(path, root, run, report_error)
        return run


def _await_remote_check(path, root, run, grant, sample, clock, sleep, report_error):
    policy = grant["poll"]
    pending = run["pending"]
    poll = run["polling"].setdefault(
        run["scenario"], {"action_id": pending["id"], "reads": 0,
                          "deadline": clock() + policy["seconds"]})
    require(poll["action_id"] == pending["id"], "poll allowance is bound to a different action")
    expected = "FAIL" if run["scenario"] == "failing-check" else "PASS"
    try:
        while poll["reads"] < policy["reads"] and clock() < poll["deadline"]:
            poll["reads"] += 1
            save_run(path, run)
            remaining = poll["deadline"] - clock()
            if remaining <= 0:
                break
            result = sample(root, run, remaining)
            if clock() >= poll["deadline"]:
                break
            if result == expected:
                return True
            if result in ("FAIL", "PASS"):
                run["scenarios"][run["scenario"]]["result"] = "FAIL"
                run["presentation"]["blocker_code"] = "verified-contradiction"
                raise ValidationError("required check completed with the opposite result")
            require(result == "PENDING", "required check sample was invalid")
            if poll["reads"] < policy["reads"]:
                sleep(min(policy["interval"], max(0, poll["deadline"] - clock())))
        blocker = "required check was not confirmed within the granted poll allowance"
    except (ValidationError, OSError) as exc:
        blocker = f"required check polling stopped: {exc}"
    run.update(status="BLOCKED", blocker=blocker)
    save_run(path, run)
    _publish(path, root, run, report_error)
    return False


def _ordinary_check(path, root, run, grant, sample, clock, sleep):
    policy = grant["poll"]
    require(ORDINARY not in run["polling"], "ordinary check wait must not be replayed")
    poll = {"action_id": run["active"]["id"], "reads": 0, "deadline": clock() + policy["seconds"],
            "max_reads": policy["reads"], "interval": policy["interval"], "state": "reserved"}
    run["polling"][ORDINARY] = poll
    save_run(path, run)
    while poll["reads"] < policy["reads"] and clock() < poll["deadline"]:
        poll["reads"] += 1
        poll["state"] = "started"
        save_run(path, run)
        remaining = poll["deadline"] - clock()
        if remaining <= 0:
            break
        result = sample(root, run, remaining)
        if clock() >= poll["deadline"]:
            break
        require(result in ("PASS", "FAIL", "PENDING"), "invalid ordinary check observation")
        poll["state"] = result
        save_run(path, run)
        if result == "PASS":
            return
        if result == "FAIL":
            run["scenarios"][ORDINARY].update(result="FAIL", evidence={
                "remote_check": "FAIL", "check": run["check"], "head": run["active"]["context"]["head"],
                "pr": current_job(root, run)["pr"], "pr_state": "OPEN"})
            run["presentation"]["blocker_code"] = "verified-contradiction"
            raise ConfirmedMismatch("the ordinary check completed with a failure", {})
        if poll["reads"] < policy["reads"]:
            sleep(min(policy["interval"], max(0, poll["deadline"] - clock())))
    raise PreDispatchRefused("required check was not confirmed within the approved wait")


def _interrupted_merge(run):
    if run["scenario"] != "success" or run["cursor"] != STEPS["success"].index("merge"):
        return None
    if run["status"] == "RUNNING":
        action = run["active"]
    elif run["status"] == "BLOCKED" and not run["active"] and run["history"]:
        action = run["history"][-1]
        if action.get("outcome") != "uncertain":
            return None
    else:
        return None
    return (action if action and action.get("operation") == "merge"
            and "grant" in action.get("authority", {}) else None)


def _observe_interrupted_merge(intent, read_merge):
    if read_merge is None:
        return "merge-acknowledgement-unavailable", None
    if intent["method"] != "merge":
        return "merge-observation-method-unsupported", None
    try:
        observed = read_merge(dict(intent))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, ValidationError, HTTPException):
        return "merge-observation-unavailable", None
    if not isinstance(observed, dict):
        return "merge-effect-unconfirmed", None
    commit = observed.get("commit")
    if (any(observed.get(key) != value for key, value in intent.items())
            or type(observed.get("pr")) is not int or observed.get("state") != "MERGED"
            or not isinstance(commit, str) or re.fullmatch(r"[a-f0-9]{40}", commit) is None
            or commit in {intent["base_sha"], intent["head"]}
            or observed.get("parents") != [intent["base_sha"], intent["head"]]
            or observed.get("on_base") is not True):
        return "merge-effect-unconfirmed", None
    return "merge-effect-observed-cause-unproven", commit


def _record_verified_merge(root, receipt):
    with tempfile.TemporaryDirectory(prefix="factory-merge-readback-") as directory:
        path = Path(directory) / "receipt.json"
        path.write_text(json.dumps(receipt))
        code, _ = execute_command(root, [sys.executable, str(root / "factory" / "bin" / "job"),
                                        "record-verified-merge", receipt["job"], str(path)])
    require(code == 0, "could not save the verified merge; do not replay")


def _reconcile_interrupted_merge(path, root, run, grant, reader, read_merge, record_merge, report_error):
    action = _interrupted_merge(run)
    if action is None:
        return False
    prior = run.get("merge_recovery")
    if prior:
        require(prior.get("action_id") == action["id"] and prior.get("action_digest") == action["digest"],
                "interrupted merge recovery record changed")
    details = {key: value for key, value in action.items()
               if key not in {"digest", "authority", "outcome"}}
    require(evidence_digest(details) == action["digest"]
            and action["run"] == run["id"] and action["cursor"] == run["cursor"]
            and all(action.get(key) == run.get(key) for key in
                    ("repository", "operator", "issue", "base", "scenario", "checkout", "check"))
            and matching_model_binding(run, action)
            and not run["pending"]
            and action.get("authority") == {"grant": run["grant"]["digest"]}
            and "merge" in grant["steps"]["success"], "interrupted merge authority changed")
    recorded = action["context"]
    # Older runs never recorded an action-bound acknowledgement.
    if "merge_pr" not in recorded:
        return False
    current = _context(reader, root, run, "merge")
    check_candidate(root, run, grant, "merge")
    require(all(recorded[key] == current[key] for key in ("job", "branch", "head", "merge_pr", "merge_method"))
            and recorded.get("first_attempt") == current.get("first_attempt")
            and {key: value for key, value in recorded["job_evidence"].items() if key != "job.json"}
            == {key: value for key, value in current["job_evidence"].items() if key != "job.json"},
            "interrupted merge inputs changed")
    job = current_job(root, run)
    candidate = job["candidate"]
    approval = child_approval({**run, "active": action}, job, "merge", {"ready": True, "merge": True})
    digest = evidence_digest(approval)
    acknowledged = (job.get("stage") == "merged" and candidate.get("merge") == "confirmed"
                    and candidate.get("merge_acknowledgement") == digest)
    reason = "merge-acknowledged" if acknowledged else "merge-acknowledgement-unavailable"
    intent = {"repository": run["repository"], "pr": recorded["merge_pr"], "head": recorded["head"],
              "base": run["base"], "base_sha": grant["base_sha"], "branch": recorded["branch"],
              "operator": run["operator"], "method": recorded["merge_method"]}
    verified = None
    if not acknowledged and grant.get("merge_readback") is True and intent["method"] != "merge":
        reason = "merge-observation-method-unsupported"
    elif not acknowledged and grant.get("merge_readback") is True:
        saved = run.get("merge_readback")
        if saved is not None:
            require(saved.get("action") == action["digest"], "merge read-back reservation changed")
            verified = saved.get("receipt")
            if verified is not None:
                require(saved.get("digest") == evidence_digest(verified)
                        and all(verified.get(key) == value for key, value in intent.items())
                        and verified.get("job") == job["id"] and verified.get("intent") == digest,
                        "saved merge read-back changed")
            reason = saved.get("result", "merge-readback-interrupted")
        elif candidate.get("merge") == "started" and candidate.get("merge_intent") == digest:
            run["merge_readback"] = saved = {"action": action["digest"]}
            save_run(path, run)
            source = read_merge or (lambda expected: read_interrupted_merge(root, expected, run=run))
            reason, commit = _observe_interrupted_merge(intent, source)
            if commit:
                verified = {**intent, "commit": commit, "job": job["id"], "intent": digest,
                            "state": "MERGED", "parents": [intent["base_sha"], intent["head"]],
                            "on_base": True, "request_attribution": "unknown"}
                reason = "merge-verified-on-github"
                saved.update(receipt=verified, digest=evidence_digest(verified))
            saved["result"] = reason
            save_run(path, run)
        else:
            reason = "merge-intent-unconfirmed"
        if verified is not None:
            record_merge(root, verified)
    if acknowledged or verified is not None:
        if run["active"]:
            finish(run, "confirmed")
        else:
            action.update(outcome="confirmed", initial_outcome="uncertain")
            run.update(status="PAUSED", blocker=None)
        if verified is not None:
            run["history"][-1].update(initial_outcome="uncertain", request_attribution="unknown")
        run["cursor"] += 1
    else:
        if prior and reason == prior["result"]:
            return False
        if not grant.get("merge_readback"):
            if prior:
                return False
            reason, _ = _observe_interrupted_merge(intent, read_merge)
        if run["active"]:
            finish(run, "uncertain", blocker=reason)
        else:
            run["blocker"] = reason
    run["merge_recovery"] = {"action_id": action["id"], "action_digest": action["digest"], "result": reason}
    if acknowledged:
        run["merge_recovery"]["acknowledgement"] = digest
    if prior and (acknowledged or verified is not None):
        run["merge_recovery"]["initial_result"] = prior["result"]
    save_run(path, run)
    _publish(path, root, run, report_error)
    _record_merge_ledger(job, run["repository"], recorded, acknowledged or verified is not None)
    return acknowledged or verified is not None


def _record_merge_ledger(job, repository, recorded, confirmed):
    """Nomination-bound jobs only (plan 08-07): record the interrupted-merge read-back result in the
    effect ledger through the reconcile of the effect fence. A job without the marker is a no-op and
    never imports a Phase 8 module. Runs after the run record is saved, so a failure here leaves the
    run state as it was and refuses with an instruction not to replay."""
    if not isinstance(job, dict) or "nomination" not in job:
        return
    from _effect_fence import FenceError
    from _recovery_gate import record_merge_read_back

    try:
        record_merge_read_back(job, repository, recorded, "completed" if confirmed else "unavailable",
                               clock=lambda: int(time.time()))
    except FenceError as error:
        raise ValidationError(f"could not record the merge read-back in the effect ledger ({error.category}); "
                              "do not replay") from None


def drive(path, root, operation_executor, context_reader=context, *, observer=observe_checkpoint,
          report_error=None, read_provider=provider_context, sample=sample_pending_check,
          clock=time.time, sleep=time.sleep, read_merge=None, record_merge=_record_verified_merge):
    """Continue a scoped run until an ungranted protected step, blocker, or completion."""
    if protected_checkout(root):
        require_unprotected_run(root, read_run(path))
    with locked_run(path) as run, (git_guard_scope(root, path, run)
                                   if staged_run(run) or (run.get("grant") or {}).get("hook_mode") == "local-risk"
                                   else nullcontext()), _held_run(root, run):
        require(run["version"] == 3, "drive requires a scoped run and Gate B receipt")
        while True:
            grant = read_scope(path, run)
            reader = _scoped_reader(grant, context_reader, read_provider)
            ordinary = run.get("mode") == ORDINARY
            if (ordinary and grant.get("hook_mode") == "local-risk"
                    and run["status"] == "PAUSED" and run["cursor"] != 0):
                _require_confirmed_preflight(run, grant)
            if not ordinary and _reconcile_interrupted_merge(path, root, run, grant, reader, read_merge, record_merge,
                                            report_error):
                continue
            pending = _prepare(path, root, run, reader, observer, report_error)
            if pending is None:
                return run
            operation = next_operation(root, run)
            require(operation == pending["operation"], "pending action no longer matches the cursor")
            check_slot(run, operation)
            if ordinary:
                if operation in ORDINARY_APPROVALS or (grant.get("hook_mode") == "local-risk"
                                                        and operation == "preflight"):
                    return run

                def ordinary_executor(where, record, step, approval):
                    if step == "remote-check":
                        def check_inputs():
                            latest = read_scope(path, record)
                            require(latest == grant and _context(reader, where, record, step) == pending["context"],
                                    "ordinary review inputs changed while waiting for the required check")

                        def exact_sample(checkout, state, seconds):
                            check_inputs()
                            return sample(checkout, state, seconds)

                        _ordinary_check(path, where, record, grant, exact_sample, clock, sleep)
                        check_inputs()
                    operation_executor(where, record, step, approval)

                _run_action(path, root, run, None, ordinary_executor, reader, observer, report_error,
                            grant=grant)
                continue
            if not covers(run, grant, operation, pending["context"]):
                require(operation in PROTECTED, "operation is not in the grant")
                return run
            if operation == "remote-check":
                require(_context(reader, root, run, operation) == pending["context"],
                        "pending action inputs changed before polling")
                if not _await_remote_check(path, root, run, grant, sample, clock, sleep, report_error):
                    return run
            grant = read_scope(path, run)
            try:
                _run_action(path, root, run, None, operation_executor, reader, observer, report_error,
                            grant=grant, granted=True)
            except UncertainAction as exc:
                # Unexpected failures previously stopped here without starting
                # merge reconciliation. Preserve that boundary while recording
                # the uncertain result before returning the error.
                if (not isinstance(exc.__cause__, (ValidationError, OSError, ValueError, KeyError, TypeError))
                        or operation != "merge" or grant.get("merge_readback") is not True
                        or not _reconcile_interrupted_merge(path, root, run, read_scope(path, run),
                                                            reader, read_merge, record_merge, report_error)):
                    raise
