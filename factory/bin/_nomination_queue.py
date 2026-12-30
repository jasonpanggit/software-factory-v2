"""Durable queued nominations: the wake-up entry, the bounded claim-holder pass and arrival
classification (AC-314, AC-316, AC-317; DR-01, DR-05, DR-08, DR-13, D-08; plan 08-08).

Phase 8 delivers the nomination contract against fakes. It is NOT a usable production nomination
path (P8-D1): no production admitter exists, the admitter is INJECTED and fixture-only, and a production
comment-to-acceptance mapping is a separate future maintainer decision. Nothing here is a scheduler,
daemon, timer or network trigger: `wake_up` is a plain callable, and how a real deployment would call it
(and how GitHub duplicates or loses events, U-07) is not selected or claimed. Complete INTAKE-01 stays
unmet; only the local slice is evidenced on offline fixtures.

A durable nomination is a wake-up HINT only. `wake_up` takes no argument that confers authority:
without the controller claim it returns a fixed no-claim result having read nothing, written nothing and
dispatched nothing, so a duplicated or lost wake-up is harmless. The claim is the real
_controller_claim.require_held and cannot be injected. With the claim held, ONE bounded pass:

- reads at most `pass_size` QUEUED nominations, oldest first by durable sequence then comment id;
- stops when the scan deadline (injected-clock seconds) is reached;
- re-validates each one (a fresh re-fetch compared with the recorded nomination, the edit check and the
  eligibility of the recorded author): a nomination that is edited, deleted or no longer eligible becomes
  INVALID and consumed (only a fresh comment can ask again); a re-fetch or permission read that cannot be
  decided leaves it queued and stops the pass (fail closed, nothing skipped);
- admits a valid one exactly once through the INJECTED admitter, which reaches the same creation gate
  cmd_create uses with a pass-token nomination; the store accepts the promotion only against the nonce
  this module registers for the duration of one pass;
- stops at the first capacity refusal: a nomination that cannot be admitted stays QUEUED and unconsumed
  and a newer one never takes capacity ahead of an older one (inside the pass).

The admission window applies at receipt (the store), not to queue time. There is no queue-age cap (P-06
choice a): a valid nomination can wait indefinitely; a wait of `long_wait_seconds` or more writes one
bounded audit record (fixed category and the nomination key, no body).

Arrival classification (`receive`): a fresh eligible comment on the issue of a PAUSED job is classified
RESUME at arrival and handed to the injected resume callable; it never enters the queue, never asks for
capacity and is never ordered behind an older queued nomination. Resume is exercised only against a fake
executor: contract only (fake executor); real cmd_publish re-entry not changed (P8-D2). Any other arrival
(no job, or an active job) goes to the injected admit callable, the existing plan 08-01 path.

No network, environment, subprocess or wall clock: every collaborator, including the store's clock, is
injected.
"""

import secrets
from dataclasses import dataclass

from _controller_claim import ClaimError, require_held
from _nomination_authority import NominationAuthority
from _nomination_provenance import KNOWN_ROLES, WRITE_ROLES, Nomination, Rejected, validate_event
from _nomination_store import IGNORED_DUPLICATE, QUEUED, NominationStoreError, clear_pass_nonce, register_pass_nonce
from _validation_state import ValidationError

# The three answers to "what job does this issue have" (arrival classification).
NO_JOB, ACTIVE_JOB, PAUSED_JOB = "no job", "active job", "paused job"
JOB_STATES = (NO_JOB, ACTIVE_JOB, PAUSED_JOB)
NEW, RESUME, REJECTED = "NEW", "RESUME", "REJECTED"
CONTRACT_LABEL = "contract only (fake executor); real cmd_publish re-entry not changed"
NO_CLAIM_REASON = "controller claim not held"
PAUSED_REASON = "shared pause active"
# Why a pass stopped before the end of its slice (None means it handled every nomination it read).
STOPS = ("capacity", "scan deadline", "revalidation unavailable", "admitter failed", "no outcome")


class QueueError(Exception):
    """A caller error (bad argument); never a decision about a nomination."""


@dataclass(frozen=True)
class PassConfig:
    """The declared pass limits. No defaults: every value comes from the caller."""

    pass_size: int
    scan_deadline_seconds: int
    long_wait_seconds: int

    def __post_init__(self):
        for name in ("pass_size", "scan_deadline_seconds", "long_wait_seconds"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise QueueError(f"pass limit {name} must be a positive integer")


@dataclass(frozen=True)
class PassResult:
    """What one wake-up did. Keys only: never a body, a login or a credential."""

    ran: bool
    reason: object
    read: int
    admitted: tuple
    invalid: tuple
    duplicate: tuple
    long_waits: tuple


NO_CLAIM = PassResult(False, NO_CLAIM_REASON, 0, (), (), (), ())


class _PassToken:
    """Carried on a PassNomination. Only this module builds one; the store accepts it only against the
    nonce registered for the running pass. It never prints its nonce."""

    __slots__ = ("nonce", "key")

    def __init__(self, nonce, key):
        self.nonce = nonce
        self.key = key

    def __repr__(self):
        return "<pass token>"


@dataclass(frozen=True)
class PassNomination(Nomination):
    """A Nomination rebuilt from a QUEUED record, plus the pass token. The digest still covers exactly
    the bound fields, so it equals the stored digest."""

    pass_token: object = None


def _pass_nomination(record, nonce):
    bound = record["nomination"]
    return PassNomination(
        repository_id=bound["repository_id"], issue=bound["issue"], comment_id=bound["comment_id"],
        author_id=bound["author_id"], body=bound["body"], event_type=bound["event_type"],
        created_at=bound["created_at"], eligibility=tuple(tuple(item) for item in bound["eligibility"]),
        pass_token=_PassToken(nonce, record["key"]))


def _eligibility(reader, allowlist_check, repository_id, author_id):
    """'ok', 'ineligible' (denied) or 'uncertain' (cannot be decided): write, maintain or admin AND
    allowlist membership, like the nomination validator."""
    try:
        role = reader.permission(repository_id, author_id)
    except Exception:
        return "uncertain"
    if not isinstance(role, str) or role not in KNOWN_ROLES:
        return "uncertain"
    if role not in WRITE_ROLES:
        return "ineligible"
    # Only an answer of exactly True or False decides (remediation B, W-C): a check that raises or answers
    # anything else is UNCERTAIN (the nomination stays queued), never a reason to consume it.
    try:
        listed = allowlist_check(author_id)
    except Exception:
        return "uncertain"
    if listed is True:
        return "ok"
    return "ineligible" if listed is False else "uncertain"


def revalidate(record, provider, reader, allowlist_check):
    """Re-validate a QUEUED record: 'valid', 'invalid' or 'unavailable'. A fresh re-fetch must still be
    exactly the recorded comment (the same comparison the active-authority revalidation uses), never edited
    (the edit marker still equals the creation time), positively an ISSUE comment (as at initial validation:
    a pull-request answer is invalid, a missing or ambiguous answer is unavailable and the nomination stays
    queued), and its author must still be eligible."""
    bound = record["nomination"]
    try:
        comment = provider.get_comment(bound["repository_id"], bound["comment_id"])
    except LookupError:
        return "invalid"  # deleted
    except Exception:
        return "unavailable"
    if isinstance(comment, dict):
        if comment.get("is_pull_request") is True:
            return "invalid"  # definitively not an issue
        if comment.get("is_pull_request") is not False:
            return "unavailable"  # the issue type is not established: never promoted on a guess
    problem = NominationAuthority._compare(bound, comment)
    if problem == "re-fetch unavailable":
        return "unavailable"
    if problem is not None:
        return "invalid"  # edited, or the re-fetch does not match the record
    answer = _eligibility(reader, allowlist_check, bound["repository_id"], bound["author_id"])
    return {"ok": "valid", "ineligible": "invalid"}.get(answer, "unavailable")


def wake_up(store, admitter, *, provider, reader, allowlist_check, creation_lock, config):
    """One wake-up. Without the controller claim it does nothing at all (a fixed result). With the claim it
    runs ONE bounded pass over the queued nominations. It takes no token, claim, nomination or any other
    value that could confer authority: the claim is the real require_held.

    `creation_lock` is a callable returning a context manager that yields the held creation-lock handle;
    the pass takes it only briefly to mark a nomination INVALID and NEVER while the admitter runs (the
    admitter reaches cmd_create, which takes the lock itself)."""
    if not (callable(admitter) and callable(creation_lock) and isinstance(config, PassConfig)):
        raise QueueError("invalid argument")
    try:
        claim = require_held()
    except ClaimError:
        return NO_CLAIM
    if getattr(claim, "shared_pause", "unverified") is not None:
        # Remediation C, C1: a shared pause is a barrier at queue promotion. Nothing is read, revalidated,
        # consumed or promoted; the nominations stay queued until the pause is cleared.
        return PassResult(False, PAUSED_REASON, 0, (), (), (), ())
    nonce = secrets.token_hex(16)
    register_pass_nonce(nonce)
    try:
        return _pass(store, admitter, provider, reader, allowlist_check, creation_lock, config, nonce)
    finally:
        clear_pass_nonce()


def _pass(store, admitter, provider, reader, allowlist_check, creation_lock, config, nonce):
    started = store.now()
    read, admitted, invalid, duplicate, waits = 0, [], [], [], []
    stopped = None
    for record in store.queued()[:config.pass_size]:
        if store.now() - started >= config.scan_deadline_seconds:
            stopped = "scan deadline"
            break
        read += 1
        key = record["key"]
        if store.now() - record["recorded_at"] >= config.long_wait_seconds and store.audit_long_wait(key):
            waits.append(key)
        verdict = revalidate(record, provider, reader, allowlist_check)
        if verdict == "unavailable":
            stopped = "revalidation unavailable"
            break
        if verdict == "invalid":
            with creation_lock() as handle:
                store.mark_invalid(key, creation_lock=handle)
            invalid.append(key)
            continue
        try:
            outcome = admitter(_pass_nomination(record, nonce))
        except (NominationStoreError, ValidationError):
            stopped = "admitter failed"
            break
        if outcome == QUEUED:
            stopped = "capacity"  # it stays queued and unconsumed; nothing newer is considered
            break
        if outcome == IGNORED_DUPLICATE:
            duplicate.append(key)
        elif isinstance(outcome, str) and outcome:
            admitted.append(key)
        else:
            stopped = "no outcome"
            break
    return PassResult(True, stopped, read, tuple(admitted), tuple(invalid), tuple(duplicate), tuple(waits))


@dataclass(frozen=True)
class Arrival:
    """The outcome of one arrival: NEW (handed to the admit path), RESUME (handed to resume) or REJECTED."""

    kind: str
    category: object
    result: object


def receive(event, *, provider, reader, allowlist_check, target, store, job_state, resume, admit):
    """Classify and route ONE untrusted created-comment event at arrival.

    The event is validated against a re-fetch (a rejection is audited with its fixed category only).
    `job_state(issue)` answers (NO_JOB | ACTIVE_JOB | PAUSED_JOB, job). A fresh comment on a PAUSED job's
    issue is RESUME: `resume(job, event)` is called and the queue, the store's admit and the capacity
    consult are never touched, so it consumes no slot and no older queued nomination is ahead of it. Any
    other arrival is `admit(nomination)`, the existing admission path."""
    if not (callable(job_state) and callable(resume) and callable(admit)):
        raise QueueError("invalid argument")
    try:
        nomination = validate_event(event, provider, reader, allowlist_check, target)
    except Rejected as rejected:
        store.audit(rejected.category)
        return Arrival(REJECTED, rejected.category, None)
    state, job = job_state(nomination.issue)
    if state == PAUSED_JOB:
        return Arrival(RESUME, None, resume(job, event))
    if state not in (NO_JOB, ACTIVE_JOB):
        raise QueueError("job state is not one of the three answers")
    return Arrival(NEW, None, admit(nomination))
