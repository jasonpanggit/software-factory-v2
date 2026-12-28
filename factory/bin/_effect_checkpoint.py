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

from _nomination_authority import (CATEGORIES as AUTHORITY_CATEGORIES, PAUSE_REASONS, STARTED, UNKNOWN,
                                   AuthorityError, NominationAuthority)
from _nomination_provenance import Rejected, _eligibility
from _nomination_store import NominationBindingError, NominationStoreError
from _validation_state import ValidationError

EFFECT_CLASSES = ("launch", "push", "pr_create", "pr_ready", "check_status", "merge")
PHASES = ("before", "confirm", "after")
SHA256 = re.compile(r"[a-f0-9]{64}")
# Fixed categories a CheckpointRefused can carry (nothing else, never free text).
CATEGORIES = tuple(dict.fromkeys(AUTHORITY_CATEGORIES + (
    "unconfigured", "unbound effect", "permission uncertain", "unconfirmed effect")))

# The call-site registry: "<file under factory/bin>:<function>" -> entry. Filled by
# plan 08-03 task 2 (tests/test_effect_callsites.py reads it); empty here.
CALL_SITES = {}


class CheckpointRefused(ValidationError):
    """A protected effect was refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "authority unreadable"
        super().__init__(category)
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


class _Context:
    def __init__(self, store, provider, reader, allowlist_check):
        self.reader = reader
        self.allowlist_check = allowlist_check
        self.authority = NominationAuthority(store, provider, reader, allowlist_check)


_CONTEXT = None


def configure(store, provider, reader, allowlist_check):
    """Inject the collaborators. Held in this module, which persists in sys.modules."""
    global _CONTEXT
    _CONTEXT = _Context(store, provider, reader, allowlist_check)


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
    if effect_class not in EFFECT_CLASSES or phase not in PHASES:
        raise CheckpointRefused("invalid effect")
    if not (isinstance(action_digest, str) and SHA256.fullmatch(action_digest)):
        raise CheckpointRefused("unbound effect")
    if _CONTEXT is None:
        raise CheckpointRefused("unconfigured")
    authority = _CONTEXT.authority
    name = effect_name(effect_class, action_digest)
    try:
        state = authority.load(job)
        if phase == "confirm":
            authority.confirm_effect(job, name, revision=state["revision"])
            return None
        if phase == "after":
            return _after(authority, job, name, state)
        return _before(authority, job, effect_class, action_digest, name, state)
    except (AuthorityError, NominationBindingError, NominationStoreError) as error:
        _refuse(error)


def _before(authority, job, effect_class, action_digest, name, state):
    # An effect left started or unknown has an outcome nobody knows: refuse the next
    # effect, record the unknown honestly, and leave any pause as it is.
    stuck = [item for item, status in state["ledger"].items() if status in (STARTED, UNKNOWN)]
    if stuck:
        for item in stuck:
            if state["ledger"][item] == STARTED:
                state = authority.mark_unknown(job, item, revision=state["revision"])
        raise CheckpointRefused("unconfirmed effect")
    if state["paused"]:
        raise CheckpointRefused("paused")
    active = state["active"]
    try:
        snapshot = _eligibility(_CONTEXT.reader, _CONTEXT.allowlist_check, active["repository_id"],
                                active["author_id"])
    except Rejected as rejected:
        authority.pause(job, "eligibility lost", revision=state["revision"])
        raise CheckpointRefused("permission uncertain" if rejected.category == "permission uncertain"
                                else "eligibility lost") from None
    # begin_effect re-fetches and compares the active nomination (pausing on a loss),
    # then records the effect as started; a replay of the same effect is refused there.
    begun = authority.begin_effect(job, name, revision=state["revision"])
    return EffectEvidence(job_id=begun["job_id"], effect_class=effect_class, action_digest=action_digest,
                          effect=name, revision=begun["revision"], nomination_key=active["key"],
                          author_id=active["author_id"], eligibility=snapshot)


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
    current = authority.load(job)
    if lost is None:
        authority.confirm_effect(job, name, revision=current["revision"])
        return None
    if current["ledger"].get(name) == STARTED:
        authority.mark_unknown(job, name, revision=current["revision"])
    raise CheckpointRefused(lost)
