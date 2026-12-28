"""Transfer authorization contract and ambiguous-effect reconciliation (AC-307, AC-308, D-07, DR-06, DR-07; plan 08-05).

THIS IS A LOCAL FENCE CONTRACT AGAINST FAKES, NOT A FENCE. DR-06 stays UNRESOLVED: no
fence mechanism, publisher, second-host mechanism or shared-state substrate is selected
or built here, and no cross-host guarantee exists. What is implemented is the rule that
a real mechanism would have to satisfy, exercised against fake observations:

- A state revision or compare-and-swap, a timeout, lease age and heartbeat loss grant NO
  authority and NO takeover. Every authority transfer, including a restart or a
  same-host replacement of the same controller, needs EXCLUSION evidence: an
  observation that the old path can no longer act. Only the kinds `fence` and
  `same-host-exclusion` can carry it, and only when they say `excluded` is exactly True.
  A description that says not excluded or unknown blocks the transfer.
- The evidence names the epoch of the old holder it speaks about; evidence for another
  epoch is stale and grants nothing.
- The claim (plan 08-04) takes this module's authorizer as an ARGUMENT. The claim does
  not import this module, and nothing here changes how the claim acquires.
- An ambiguous effect (started or unknown) is never replayed or cancelled. `reconcile`
  maps an authoritative read-back to a ledger outcome: completed -> confirmed, a
  recorded definitive refusal -> refused, absent -> UNKNOWN (an observation at one
  instant, never terminal) and an unavailable read-back -> UNKNOWN. No timeout and no
  restart converts UNKNOWN into success or failure. Reconcile issues no attempt identity.

The same-host exclusion evidence is a placeholder SHAPE (kind, epoch, excluded). Plan
08-07 defines what real same-host exclusion evidence contains; until then it is only as
good as the injected value. The positive cross-host fence and late writes across a real
transfer are NOT provable offline and stay UNKNOWN (U-02, U-05).

No network, environment, subprocess or wall clock: the clock is injected.
"""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from _controller_claim import ClaimError, require_held
from _nomination_authority import STARTED, UNKNOWN, AuthorityError
from _nomination_store import JOB_ID, NominationBindingError, NominationStoreError
from _validation_state import ValidationError, open_directory, read_regular, write_private

EVIDENCE_KINDS = ("revision", "timeout", "lease", "heartbeat", "fence", "same-host-exclusion")
# Only these kinds can ever carry exclusion evidence. Revision, timeout, lease and heartbeat
# cannot, however large the revision or the age.
EXCLUSION_KINDS = ("fence", "same-host-exclusion")
AGE_KINDS = ("timeout", "lease", "heartbeat")
DENIAL_CATEGORIES = ("invalid evidence", "stale evidence", "not exclusion evidence", "old path not excluded",
                     "exclusion unknown")
READ_BACKS = ("completed", "refused", "absent")
OBSERVED = READ_BACKS + ("unavailable",)
OUTCOME_FOR = {"completed": "confirmed", "refused": "refused", "absent": "unknown", "unavailable": "unknown"}
# Fixed categories a FenceError can carry (nothing else, never free text).
CATEGORIES = ("invalid argument", "claim not held", "authority unreadable", "nothing to reconcile",
              "observation unreadable")
FENCE_DIRECTORY = "fence"
MAX_BYTES = 65536
MAX_OBSERVATIONS = 64
EFFECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class FenceError(Exception):
    """The fence module refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "authority unreadable"
        super().__init__(f"effect fence refused: {category}")
        self.category = category


def _int(value):
    return type(value) is int and value > 0


@dataclass(frozen=True)
class FenceDescription:
    """What a fence says about the old path at one instant: excluded True, False or unknown (None).

    A description is a fake observation here; no real fence exists (DR-06 UNRESOLVED)."""

    epoch: int
    excluded: object = None


@dataclass(frozen=True)
class TransferEvidence:
    """Evidence offered for taking over from the old holder of `epoch`.

    `excluded` means something only for the exclusion kinds; for every other kind it is
    a computed hint that authorize_transfer never uses."""

    kind: str
    epoch: int
    excluded: object = None


@dataclass(frozen=True)
class Decision:
    granted: bool
    category: object = None


def fence_evidence(description):
    """Turn a fence description into transfer evidence of kind `fence`."""
    if not isinstance(description, FenceDescription):
        raise FenceError("invalid argument")
    return TransferEvidence("fence", description.epoch, description.excluded)


def same_host_evidence(epoch, excluded):
    """Placeholder same-host exclusion evidence (plan 08-07 defines the real one)."""
    return TransferEvidence("same-host-exclusion", epoch, excluded)


def revision_evidence(previous, old_revision, new_revision):
    """A state revision or CAS change. `excluded` is just 'the revision moved': never authority."""
    if not (isinstance(previous, dict) and type(old_revision) is int and type(new_revision) is int):
        raise FenceError("invalid argument")
    return TransferEvidence("revision", previous.get("epoch"), new_revision > old_revision)


def age_evidence(kind, previous, clock, limit_seconds):
    """A timeout, a lease age or a missing heartbeat. `excluded` is just 'older than the limit':
    time says nothing about whether the old path can still act, so it is never authority."""
    if kind not in AGE_KINDS or not isinstance(previous, dict) or not callable(clock) \
            or not _int(limit_seconds) or not _int(previous.get("acquired_at")):
        raise FenceError("invalid argument")
    return TransferEvidence(kind, previous.get("epoch"), clock() - previous["acquired_at"] > limit_seconds)


def authorize_transfer(evidence, previous):
    """Decide whether the evidence authorizes taking over from `previous` (the old claim record).

    Granted ONLY for a fence or same-host exclusion evidence whose `excluded` is exactly True and
    whose epoch is the old record's epoch. Every other kind, a False or unknown exclusion, stale or
    malformed evidence is denied with a fixed category; nothing is read, written or changed."""
    if not (isinstance(evidence, TransferEvidence) and evidence.kind in EVIDENCE_KINDS
            and type(evidence.epoch) is int and isinstance(previous, dict) and type(previous.get("epoch")) is int):
        return Decision(False, "invalid evidence")
    if evidence.epoch != previous["epoch"]:
        return Decision(False, "stale evidence")
    if evidence.kind not in EXCLUSION_KINDS:
        return Decision(False, "not exclusion evidence")
    if evidence.excluded is True:
        return Decision(True, None)
    if evidence.excluded is False:
        return Decision(False, "old path not excluded")
    return Decision(False, "exclusion unknown")


def transfer_authorizer(evidence):
    """The authorizer the CALLER hands to the claim's acquire (the claim does not import this
    module): `authorizer(previous_record, controller_id)` is exactly True only on a grant."""

    def authorizer(previous, controller_id):
        return authorize_transfer(evidence, previous).granted is True

    return authorizer


# ---- reconciliation of an ambiguous effect by read-back -----------------------


@contextmanager
def _directory(state_root, create=True):
    path = Path(os.path.abspath(state_root)) / FENCE_DIRECTORY
    try:
        if create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open_directory(path) as handle:
            metadata = os.fstat(handle)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise FenceError("observation unreadable")
            yield handle
    except (OSError, ValidationError) as exc:
        raise FenceError("observation unreadable") from exc


def _valid_observations(data):
    return (isinstance(data, dict) and set(data) == {"version", "observations"} and data["version"] == 1
            and isinstance(data["observations"], list) and len(data["observations"]) <= MAX_OBSERVATIONS
            and all(isinstance(item, dict) and set(item) == {"effect", "observed", "at"}
                    and isinstance(item["effect"], str) and EFFECT.fullmatch(item["effect"])
                    and item["observed"] in OBSERVED and _int(item["at"]) for item in data["observations"]))


def observations(state_root, job_id):
    """The recorded read-back observations of one job, oldest first (empty when none)."""
    if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
        raise FenceError("invalid argument")
    if not (Path(os.path.abspath(state_root)) / FENCE_DIRECTORY).is_dir():
        return []
    with _directory(state_root, create=False) as handle:
        try:
            data = json.loads(read_regular(handle, f"o-{job_id}.json", MAX_BYTES, private=True))
        except FileNotFoundError:
            return []
        except (OSError, ValueError, ValidationError):
            raise FenceError("observation unreadable") from None
    if not _valid_observations(data):
        raise FenceError("observation unreadable")
    return data["observations"]


def _record_observation(state_root, job_id, effect, observed, at):
    """Append one observation (bounded: the oldest are dropped beyond MAX_OBSERVATIONS)."""
    name = f"o-{job_id}.json"
    with _directory(state_root) as handle:
        lock = os.open(f".o-{job_id}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                data = json.loads(read_regular(handle, name, MAX_BYTES, private=True))
            except FileNotFoundError:
                data = {"version": 1, "observations": []}
            except (OSError, ValueError, ValidationError):
                raise FenceError("observation unreadable") from None
            if not _valid_observations(data):
                raise FenceError("observation unreadable")
            data["observations"] = (data["observations"] + [{"effect": effect, "observed": observed, "at": at}]
                                    )[-MAX_OBSERVATIONS:]
            try:
                write_private(handle, name, (json.dumps(data, sort_keys=True) + "\n").encode(), replace=True)
            except (OSError, ValidationError):
                raise FenceError("observation unreadable") from None
        finally:
            os.close(lock)


def _read_back(read_back, effect):
    """The read-back result, or 'unavailable' for anything that is not one of the three
    declared answers (an exception, None, an unknown string, a wrong type)."""
    try:
        observed = read_back(effect)
    except Exception:
        return "unavailable"
    return observed if isinstance(observed, str) and observed in READ_BACKS else "unavailable"


def reconcile(authority, job, effect, read_back, *, clock):
    """Reconcile ONE started or unknown effect of a nomination-bound job by authoritative read-back.

    completed -> confirmed; a recorded definitive refusal -> refused; absent -> UNKNOWN (the
    observation is recorded and is NOT terminal: an effect absent at one instant may still land);
    unavailable (or any other answer) -> UNKNOWN. Nothing is replayed or cancelled, no attempt
    identity is issued, and an effect that is neither started nor unknown is refused. The claim
    must be held (this writes the ledger). The observation is recorded first, so a failure to
    record it changes no ledger entry. Returns {effect, observed, status}."""
    try:
        require_held()
    except ClaimError:
        raise FenceError("claim not held") from None
    if not (isinstance(effect, str) and EFFECT.fullmatch(effect) and callable(read_back) and callable(clock)):
        raise FenceError("invalid argument")
    now = clock()
    if not _int(now):
        raise FenceError("invalid argument")
    try:
        state = authority.load(job)
    except (AuthorityError, NominationBindingError, NominationStoreError):
        raise FenceError("authority unreadable") from None
    if state is None:
        raise FenceError("invalid argument")  # a job with no marker has no ledger
    if state["ledger"].get(effect) not in (STARTED, UNKNOWN):
        raise FenceError("nothing to reconcile")
    observed = _read_back(read_back, effect)
    _record_observation(authority.directory.parent, state["job_id"], effect, observed, now)
    try:
        settled = authority.reconcile_effect(job, effect, OUTCOME_FOR[observed], revision=state["revision"])
    except (AuthorityError, NominationBindingError, NominationStoreError):
        raise FenceError("authority unreadable") from None
    return {"effect": effect, "observed": observed, "status": settled["ledger"][effect]}
