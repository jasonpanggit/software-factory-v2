"""One shared checkpoint immediately before each protected remote effect (AC-305, DR-04, D-05, D-06).

A job that carries the plan 08-01 nomination marker passes through this
checkpoint before every protected effect: the active nomination is re-fetched
and compared exactly, the current permission and allowlist for its author are
read, and the effect is recorded as started in the authority effect ledger
(plan 08-02). A loss, an edit, a deletion, an unavailable or ambiguous
re-fetch, uncertain permission, a missing action digest, an unreadable
authority record or an unconfigured context REFUSES the effect with a fixed
category and pauses the authority where a pause reason exists. Nothing is
replayed or rolled back here: an effect that already ran stays recorded.

A job WITHOUT the marker is inactive: every call returns None with zero reads
(v0.1 and v0.2 behavior is unchanged). A job whose marker is present but whose
authority record is unreadable is REFUSED, never skipped (T-08-14).

Phases of one effect:
    before   refuse or record the effect as STARTED and return bound evidence
    confirm  record a verified outcome as CONFIRMED (ledger only, never a re-fetch)
    after    the launch boundary: re-check, then CONFIRM the launch when the
             nomination is intact, or leave the launch UNKNOWN and refuse when it
             was lost during the launch

Effects performed INSIDE a launched role subprocess are gated only before and
after the launch. They are ungated and UNKNOWN (U-12, P-04 accepted by the
maintainer); the permission check-to-effect race, the real permission-query
identity and real delivery authenticity stay UNKNOWN (U-06, U-07, U-10).

Contract only (fake executor); real cmd_publish re-entry not changed (P8-D2).
Phase 8 delivers this against fakes: the provider, reader, allowlist check and
store are injected through configure(); no network, environment or clock here.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from _controller_claim import ClaimError, held_state_root, require_held, shared_pause_state
from _effect_fence import AttemptRegistry, FenceError
from _nomination_authority import (CATEGORIES as AUTHORITY_CATEGORIES, CONFIRMED, PAUSE_REASONS, STARTED, UNKNOWN,
                                   AuthorityError, NominationAuthority)
from _nomination_provenance import Rejected, _eligibility
from _nomination_store import CLAIM_NOT_BOUND, NominationBindingError, NominationStoreError
from _validation_state import ValidationError

EFFECT_CLASSES = ("launch", "push", "pr_create", "pr_ready", "check_status", "merge")
PHASES = ("before", "confirm", "after")
SHA256 = re.compile(r"[a-f0-9]{64}")
# Fixed categories a CheckpointRefused can carry (nothing else, never free text).
CATEGORIES = tuple(dict.fromkeys(AUTHORITY_CATEGORIES + (
    "unconfigured", "unbound effect", "permission uncertain", "unconfirmed effect", "claim not held",
    "attempt registry", "spent identity", CLAIM_NOT_BOUND)))

# The call-site registry (DR-04, T-08-11): "<module under factory/bin, no extension>:<function>" ->
#   {"status": "checkpointed", "gates": [{"effect_class", "checkpoint": call name, "marker": a constant
#     among that call's positional arguments (or a tuple of constants that must all be among them), "effect":
#     (call name, marker), optional "after": (call name, marker or None)}]}  or
#     {"status": "excluded", "reason": written reason}.
# tests/test_effect_callsites.py scans factory/bin with the AST and fails when a function that contains a
# gh write subcommand, a git push or a model-launch argument is neither checkpointed nor excluded here, or
# when a checkpointed site calls its checkpoint after (or without) the effect. Every excluded site is listed
# for maintainer review in the plan 08-03 SUMMARY. The marker "**" means "a call with a ** keyword".
CALL_SITES = {
    "job:cmd_publish": {"status": "checkpointed", "gates": [
        {"effect_class": "push", "checkpoint": "effect_checkpoint", "marker": ("push", "before"),
         "effect": ("git", "push"), "after": ("effect_checkpoint", ("push", "confirm"))},
        {"effect_class": "pr_create", "checkpoint": "effect_checkpoint", "marker": ("pr_create", "before"),
         "effect": ("gh", "create"), "after": ("effect_checkpoint", ("pr_create", "confirm"))}]},
    "job:cmd_merge_nominated": {"status": "checkpointed", "gates": [
        {"effect_class": "pr_ready", "checkpoint": "effect_checkpoint", "marker": ("pr_ready", "before"),
         "effect": ("gh", "ready"), "after": ("effect_checkpoint", ("pr_ready", "confirm"))},
        {"effect_class": "merge", "checkpoint": "effect_checkpoint", "marker": ("merge", "before"),
         "effect": ("gh", "merge"), "after": ("effect_checkpoint", ("merge", "confirm"))}]},
    "dispatch:main": {"status": "checkpointed", "gates": [
        {"effect_class": "launch", "checkpoint": "role_launch_boundary", "marker": "before-role",
         "effect": ("run", "**"), "after": ("role_launch_boundary", "after-role")}]},
    "job:comment": {"status": "excluded", "reason": (
        "helper with no job in scope (kind and number only); its one caller is write_once, which refuses every "
        "nominated job, and a nomination-bound job always has pipeline nominated")},
    "job:label": {"status": "excluded", "reason": (
        "helper with no job in scope (kind and number only); its one caller is write_once, which refuses every "
        "nominated job, and a nomination-bound job always has pipeline nominated")},
    "job:advance": {"status": "excluded", "reason": (
        "its remote writes (issue comments and labels, pr close, pr ready, branch delete) go through write_once "
        "in branches that require or test pipeline != nominated; the nominated branches run local git and reads "
        "only")},
    "job:cmd_merge": {"status": "excluded", "reason": (
        "the v0.1 merge path (push, pr ready, pr merge and branch delete through write_once); it refuses every "
        "nominated job first, and a nomination-bound job always has pipeline nominated")},
    "job:cmd_candidate": {"status": "excluded", "reason": (
        "no remote effect: the merge constant is a candidate state key and every git call is local")},
    "_nominated_executor:invoke": {"status": "excluded", "reason": (
        "runs the local factory command line for an operation; any remote effect happens inside that command "
        "(job publish, job merge-nominated, dispatch), which are checkpointed at their own sites")},
    "_nominated_grant:provider_context": {"status": "excluded", "reason": (
        "resolves the copilot executable path only; it launches nothing")},
    "_nominated_preflight:preflight": {"status": "excluded", "reason": (
        "read-only GitHub requests (method GET); the merge constant is a configuration value check")},
    "_nominated_remote:verify_failure": {"status": "excluded", "reason": (
        "read-only verification of an already recorded outcome; the constants are state names")},
    "_nominated_remote:verify_ordinary": {"status": "excluded", "reason": (
        "read-only verification of an already recorded outcome; the constants are state names")},
    "_nominated_validation:context": {"status": "excluded", "reason": (
        "reads the observed inputs of an operation (local git rev-parse, branch and status reads) and holds "
        "operation-name tables; it dispatches no remote effect")},
    "_nominated_validation:factory_operation": {"status": "excluded", "reason": (
        "builds and runs the local factory command line; remote effects happen inside the job commands, "
        "which are checkpointed at their own sites")},
    "_proof_cli:role_argv": {"status": "excluded", "reason": (
        "validation proof harness argument builder; not job-based and carries no nomination")},
    "_proof_cli:acp_has_model": {"status": "excluded", "reason": (
        "validation proof harness model-availability probe; not job-based and carries no nomination")},
    "_proof_cli:publish": {"status": "excluded", "reason": (
        "validation proof harness sandbox publication (a real push, pull-request creation and merge through "
        "the API); bound by the validation run's own action digest, not by a nomination, and has no job in "
        "scope; MAINTAINER REVIEW: it is a remote write with no per-effect nomination checkpoint")},
    "dispatch:command": {"status": "excluded", "reason": (
        "builds the argument vector of a role launch only; the launch itself is dispatch:main")},
    "_nominated_runner:require_no_shell": {"status": "excluded", "reason": (
        "offline tool inventory of a marked builder launch (D-04): COPILOT_OFFLINE is set and the only provider is "
        "a loopback server in this process that answers 400, so no model is called and nothing is written; "
        "dispatch:main calls it only right after a fresh check of the active comment")},
    "doctor:main": {"status": "excluded", "reason": (
        "environment self-check: copilot --version and gh auth status; no model call and no write")},
}


class CheckpointRefused(ValidationError):
    """A protected effect was refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "authority unreadable"
        super().__init__(f"effect checkpoint refused: {category}")
        self.category = category


@dataclass(frozen=True)
class EffectEvidence:
    """What a passed checkpoint establishes, tied to the action digest it was asked about."""

    job_id: str
    effect_class: str
    action_digest: str
    effect: str
    revision: int
    nomination_key: str
    author_id: int
    eligibility: tuple
    attempt_identity: str = ""  # plan 08-05: the unique identity of this attempt (the registry in _effect_fence)


class _Context:
    def __init__(self, store, provider, reader, allowlist_check, pin_check=None):
        self.reader = reader
        self.allowlist_check = allowlist_check
        self.pin_check = pin_check
        self.store = store
        self.authority = NominationAuthority(store, provider, reader, allowlist_check)
        self._root = Path(store.directory).parent

    def registry(self):
        """The attempt registry for THIS call, carrying the store's verified genesis id (remediation B, G6): a
        registry it creates is stamped like the store, and an existing stamped one is read, not rejected. Built
        per call because the store's header may be stamped after configuration; a lost or mismatching genesis
        raises NominationStoreError, which the checkpoint reports as a refusal."""
        return AttemptRegistry(self._root, genesis_id=self.store.verified_genesis_id(),
                               claim_binding=self.store.verify_claim_binding)


_CONTEXT = None


def configure(store, provider, reader, allowlist_check, pin_check=None):
    """Inject the collaborators. Held in this module, which persists in sys.modules. `pin_check(job)` says
    whether the job's enforcing files are unchanged (SAFE-02); without one nothing is checked."""
    global _CONTEXT
    _CONTEXT = _Context(store, provider, reader, allowlist_check, pin_check)


def _code_changed(job):
    """True unless the pin check, if there is one, confirms the job's recorded files."""
    if _CONTEXT.pin_check is None:
        return False
    try:
        return _CONTEXT.pin_check(job) is not True
    except Exception:  # what cannot be checked is not confirmed
        return True


def reset():
    global _CONTEXT
    _CONTEXT = None


def bind_digest(effect_class, job_id, parameters):
    """The action digest of one intended effect: its class, job and exact parameters."""
    encoded = json.dumps({"effect": effect_class, "job": job_id, "parameters": parameters},
                         sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def effect_name(effect_class, action_digest):
    """The ledger name of one effect (class plus the digest it is bound to)."""
    return f"{effect_class}-{action_digest[:16]}"


def _refuse(error):
    raise CheckpointRefused(error.category if isinstance(error, AuthorityError) else "authority unreadable") from None


def effect_checkpoint(job, effect_class, action_digest, phase="before"):
    """See the module docstring. Returns bound evidence for `before`, else None."""
    if not isinstance(job, dict) or "nomination" not in job:
        return None  # inactive: no store, provider or reader is touched
    try:
        claim = require_held()  # plan 08-04: without the controller claim every effect defers, before any read
    except ClaimError:
        raise CheckpointRefused("claim not held") from None
    if effect_class not in EFFECT_CLASSES or phase not in PHASES:
        raise CheckpointRefused("invalid effect")
    if not (isinstance(action_digest, str) and SHA256.fullmatch(action_digest)):
        raise CheckpointRefused("unbound effect")
    if _CONTEXT is None:
        raise CheckpointRefused("unconfigured")
    # Remediation C, C4: the claim must be the claim for THIS store's state root and target, at EVERY boundary
    # (before, confirm, after): a claim for root A never begins, confirms or closes an effect of an authority
    # configured for root B, and the shared pause consulted below is then the right root's.
    try:
        _CONTEXT.store.verify_claim_binding(claim)
    except NominationStoreError:
        raise CheckpointRefused(CLAIM_NOT_BOUND) from None
    authority = _CONTEXT.authority
    name = effect_name(effect_class, action_digest)
    # The shared pause (DR-08, AC-309) is a barrier at EACH effect boundary, not only at admission (remediation
    # A, F4): while any shared pause record exists (or cannot be read) no effect begins, whichever jobs the
    # record names, consistent with `may_progress`. `confirm` only records an outcome that already happened
    # (ledger only, no dispatch) and stays allowed so a verified effect is never left unrecorded.
    paused_shared = phase != "confirm" and shared_pause_state(held_state_root()) is not None
    if paused_shared and phase == "before":
        raise CheckpointRefused("paused")
    try:
        state = authority.load(job)
        if phase == "confirm":
            authority.confirm_effect(job, name, revision=state["revision"])
            return None
        if phase == "after":
            if paused_shared:
                if state["ledger"].get(name) == STARTED:
                    authority.mark_unknown(job, name, revision=state["revision"])  # never confirmed under a pause
                raise CheckpointRefused("paused")
            return _after(authority, job, name, state)
        return _before(authority, job, effect_class, action_digest, name, state)
    except (AuthorityError, NominationBindingError, NominationStoreError) as error:
        _refuse(error)


def _before(authority, job, effect_class, action_digest, name, state):
    # An effect left started or unknown has an outcome nobody knows: refuse the next
    # effect, record the unknown honestly, and pause so that the job can be resumed.
    # A pause already recorded keeps its reason.
    stuck = [item for item, status in state["ledger"].items() if status in (STARTED, UNKNOWN)]
    if stuck:
        for item in stuck:
            if state["ledger"][item] == STARTED:
                state = authority.mark_unknown(job, item, revision=state["revision"])
        if not state["paused"]:
            authority.pause(job, "effect unconfirmed", revision=state["revision"])
        raise CheckpointRefused("unconfirmed effect")
    if state["paused"]:
        raise CheckpointRefused("paused")
    if _code_changed(job):  # before anything is sent
        authority.pause(job, "factory code changed", revision=state["revision"])
        raise CheckpointRefused("factory code changed")
    active = state["active"]
    try:
        snapshot = _eligibility(_CONTEXT.reader, _CONTEXT.allowlist_check, active["repository_id"],
                                active["author_id"])
    except Rejected as rejected:
        authority.pause(job, "eligibility lost", revision=state["revision"])
        raise CheckpointRefused("permission uncertain" if rejected.category == "permission uncertain"
                                else "eligibility lost") from None
    # An attempt identity is issued only for an effect that can still begin (a confirmed one is refused by
    # begin_effect below and consumes nothing) and only after the eligibility check passed. A begin that is
    # then refused leaves an unspent identity behind: harmless, because its authority is paused.
    identity = ""
    if state["ledger"].get(name) != CONFIRMED:
        try:
            registry = _CONTEXT.registry()
            identity = registry.issue(job, name)
            spent = registry.is_spent(job, identity)
        except FenceError:
            raise CheckpointRefused("attempt registry") from None
        if spent:
            raise CheckpointRefused("spent identity")
    # begin_effect re-fetches and compares the active nomination (pausing on a loss),
    # then records the effect as started; a replay of the same effect is refused there.
    begun = authority.begin_effect(job, name, revision=state["revision"])
    return EffectEvidence(job_id=begun["job_id"], effect_class=effect_class, action_digest=action_digest,
                          effect=name, revision=begun["revision"], nomination_key=active["key"],
                          author_id=active["author_id"], eligibility=snapshot, attempt_identity=identity)


def _after(authority, job, name, state):
    """After a launch: intact -> the launch is CONFIRMED; lost during it -> the pause is
    recorded and the launch (and every effect inside it) stays UNKNOWN, never gated."""
    lost = None
    try:
        state = authority.revalidate(job, revision=state["revision"])
    except AuthorityError as error:
        if error.category != "paused" and error.category not in PAUSE_REASONS:
            raise
        lost = error.category
    if lost is None:
        try:
            _eligibility(_CONTEXT.reader, _CONTEXT.allowlist_check, state["active"]["repository_id"],
                         state["active"]["author_id"])
        except Rejected as rejected:
            authority.pause(job, "eligibility lost", revision=state["revision"])
            lost = "permission uncertain" if rejected.category == "permission uncertain" else "eligibility lost"
    if lost is None and _code_changed(job):  # changed while the launch ran
        authority.pause(job, "factory code changed", revision=state["revision"])
        lost = "factory code changed"
    current = authority.load(job)
    if lost is None:
        authority.confirm_effect(job, name, revision=current["revision"])
        return None
    if current["ledger"].get(name) == STARTED:
        authority.mark_unknown(job, name, revision=current["revision"])
    raise CheckpointRefused(lost)
