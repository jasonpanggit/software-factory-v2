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

- Attempt identities (Task 2): each attempt gets a unique stable identity bound to the controller
  epoch; a spent identity is refused; reconcile issues none. A result carrying a spent or unknown
  identity, an identity of a previous epoch, or arriving after a pause or without the claim is
  QUARANTINED: retained in this module's own file, never advancing any authoritative state.

The same-host exclusion evidence is a placeholder SHAPE (kind, epoch, excluded). Plan
08-07 defines what real same-host exclusion evidence contains; until then it is only as
good as the injected value. The positive cross-host fence and late writes across a real
transfer are NOT provable offline and stay UNKNOWN (U-02, U-05).

No network, environment, subprocess or wall clock: the clock is injected.
"""

import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from _controller_claim import ClaimError, may_progress, require_held
from _nomination_authority import STARTED, UNKNOWN, AuthorityError, record_witness, witness_present
from _nomination_store import (CLAIM_NOT_BOUND, JOB_ID, NominationBindingError, NominationStoreError,
                               nomination_binding)
from _validation_state import GENESIS_ID, ValidationError, open_directory, read_regular, write_private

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
              "observation unreadable", "registry unreadable", "registry full", "quarantine full",
              "unknown identity", "spent identity", CLAIM_NOT_BOUND)
QUARANTINE_REASONS = ("unknown identity", "spent identity", "claim not held", "previous epoch", "after pause")
IDENTITY = re.compile(r"[a-f0-9]{64}")
SHA256 = IDENTITY
MAX_IDENTITIES = 128
MAX_QUARANTINE = 256
MAX_PAYLOAD = 4096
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
def _directory(state_root, create=True, category="observation unreadable"):
    path = Path(os.path.abspath(state_root)) / FENCE_DIRECTORY
    try:
        if create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open_directory(path) as handle:
            metadata = os.fstat(handle)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise FenceError(category)
            yield handle
    except (OSError, ValidationError) as exc:
        raise FenceError(category) from exc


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
    must be held (this writes the ledger) and must be for the authority store's state root and
    target (O-16). The observation is recorded first, so a failure to
    record it changes no ledger entry. Returns {effect, observed, status}."""
    try:
        claim = require_held()
    except ClaimError:
        raise FenceError("claim not held") from None
    try:
        authority.store.verify_claim_binding(claim)
    except NominationStoreError:
        raise FenceError(CLAIM_NOT_BOUND) from None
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


# ---- attempt identities, spent-identity refusal and quarantine (AC-313, DR-10) -------------


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), default=repr)


def _sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _payload_text(payload):
    try:
        return _canonical(payload)
    except (TypeError, ValueError, RecursionError):
        return _canonical(f"<unserializable {type(payload).__name__}>")


def _identity_for(key_digest, action, attempt, epoch, nonce):
    """One attempt identity: nomination key digest, action id, persisted attempt number, controller
    epoch and a random component, hashed together."""
    return _sha256(_canonical({"key_digest": key_digest, "action": action, "attempt": attempt,
                               "epoch": epoch, "nonce": nonce}))


REGISTRY_KEYS = frozenset({"version", "counter", "identities"})
# Optional genesis header (plan 08-06). REGISTRY_KEYS is unchanged: a registry written without the header
# has exactly its 08-05 shape. Whether a headerless or headered file is READABLE depends on the genesis id
# the AttemptRegistry was given: the two must be equal (both absent, or the same id), never silently accepted.
REGISTRY_OPTIONAL_KEYS = frozenset({"genesis_id"})
IDENTITY_KEYS = frozenset({"key_digest", "action", "attempt", "epoch", "spent", "result"})
QUARANTINE_KEYS = frozenset({"version", "records"})
RECORD_KEYS = frozenset({"seq", "reason", "at", "identity", "identity_digest", "payload_digest", "payload"})


def _valid_registry(data):
    if not (isinstance(data, dict) and set(data) in (REGISTRY_KEYS, REGISTRY_KEYS | REGISTRY_OPTIONAL_KEYS)
            and data["version"] == 1
            and type(data["counter"]) is int and data["counter"] >= 0 and isinstance(data["identities"], dict)
            and len(data["identities"]) <= MAX_IDENTITIES):
        return False
    if "genesis_id" in data and not (isinstance(data["genesis_id"], str)
                                     and GENESIS_ID.fullmatch(data["genesis_id"])):
        return False
    return all(IDENTITY.fullmatch(name) and isinstance(item, dict) and set(item) == IDENTITY_KEYS
               and isinstance(item["key_digest"], str) and SHA256.fullmatch(item["key_digest"])
               and isinstance(item["action"], str) and EFFECT.fullmatch(item["action"])
               and _int(item["attempt"]) and item["attempt"] <= data["counter"] and _int(item["epoch"])
               and type(item["spent"]) is bool
               and (item["result"] is None or (isinstance(item["result"], str) and SHA256.fullmatch(item["result"])))
               for name, item in data["identities"].items())


def _valid_quarantine(data):
    if not (isinstance(data, dict) and set(data) == QUARANTINE_KEYS and data["version"] == 1
            and isinstance(data["records"], list) and len(data["records"]) <= MAX_QUARANTINE):
        return False
    return all(isinstance(item, dict) and set(item) == RECORD_KEYS and _int(item["seq"])
               and item["reason"] in QUARANTINE_REASONS and _int(item["at"])
               and (item["identity"] is None or (isinstance(item["identity"], str)
                                                 and IDENTITY.fullmatch(item["identity"])))
               and isinstance(item["identity_digest"], str) and SHA256.fullmatch(item["identity_digest"])
               and isinstance(item["payload_digest"], str) and SHA256.fullmatch(item["payload_digest"])
               and (item["payload"] is None or isinstance(item["payload"], str)) for item in data["records"])


class AttemptRegistry:
    """Attempt identities of the effects of nomination-bound jobs, in this module's OWN files
    (`<state root>/fence/i-<job>.json`, quarantine `q-<job>.json`), never in a digest-bound action
    or run dict. An identity is issued under the held claim and carries its controller epoch.
    issue is the only way an identity comes to exist; reconcile never calls it.

    issue and submit_result use a claim's epoch only when the claim is for this registry's state
    root and, when `claim_binding` is given (the store's verify_claim_binding), for that store's
    target (O-16). A registry built WITHOUT a binding checks the root only.

    A registry built with a `genesis_id` records a witness when it issues, so its lost file or
    directory is refused, never read as empty. A headerless registry has no witness."""

    def __init__(self, state_root, random_source=None, genesis_id=None, claim_binding=None):
        if genesis_id is not None and not (isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id)):
            raise FenceError("invalid argument")
        self.state_root = Path(os.path.abspath(state_root))
        self.random_source = random_source or (lambda: os.urandom(16).hex())
        # The local state genesis id this registry belongs to (plan 08-06), or None for the legacy
        # shape. New registry files carry it; an existing file must carry exactly the same value.
        self.genesis_id = genesis_id
        self.claim_binding = claim_binding

    # ---- plumbing --------------------------------------------------------------

    @staticmethod
    def _bound(job):
        try:
            binding = nomination_binding(job)
        except NominationBindingError:
            raise FenceError("invalid argument") from None
        job_id = job.get("id") if isinstance(job, dict) else None
        if binding is None or not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
            raise FenceError("invalid argument")
        return job_id, _sha256(binding["key"])

    def _require_root(self, claim):
        root = getattr(claim, "state_root", None)
        if not (isinstance(root, str) and root and os.path.realpath(root) == os.path.realpath(self.state_root)):
            raise FenceError(CLAIM_NOT_BOUND)

    def _require_binding(self, claim):
        if self.claim_binding is None:
            return
        try:
            self.claim_binding(claim)
        except NominationStoreError:
            raise FenceError(CLAIM_NOT_BOUND) from None

    def _epoch(self):
        try:
            claim = require_held()
        except ClaimError:
            raise FenceError("claim not held") from None
        self._require_root(claim)
        self._require_binding(claim)
        return claim["epoch"]

    def _witnessed(self, job_id):
        """True when this stamped registry has issued an identity for the job before."""
        if self.genesis_id is None:
            return False
        try:
            return witness_present(self.state_root, f"i-{job_id}")
        except OSError:
            raise FenceError("registry unreadable") from None

    @contextmanager
    def _locked(self, job_id):
        if not (self.state_root / FENCE_DIRECTORY).is_dir() and self._witnessed(job_id):
            raise FenceError("registry unreadable")  # lost with its directory: never recreated
        with _directory(self.state_root, category="registry unreadable") as handle:
            lock = os.open(f".i-{job_id}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                yield handle
            finally:
                os.close(lock)

    @staticmethod
    def _load(handle, name, valid, empty):
        try:
            data = json.loads(read_regular(handle, name, MAX_BYTES, private=True))
        except FileNotFoundError:
            return empty
        except (OSError, ValueError, ValidationError):
            raise FenceError("registry unreadable") from None
        if not valid(data):
            raise FenceError("registry unreadable")
        return data

    @staticmethod
    def _store(handle, name, data):
        try:
            write_private(handle, name, (json.dumps(data, sort_keys=True) + "\n").encode(), replace=True)
        except (OSError, ValidationError):
            raise FenceError("registry unreadable") from None

    def _empty(self):
        data = {"version": 1, "counter": 0, "identities": {}}
        if self.genesis_id is not None:
            data["genesis_id"] = self.genesis_id
        return data

    def _registry(self, handle, job_id):
        data = self._load(handle, f"i-{job_id}.json", _valid_registry, None)
        if data is None:
            if self._witnessed(job_id):
                raise FenceError("registry unreadable")  # written before and lost: never read as empty
            data = self._empty()
        if data.get("genesis_id") != self.genesis_id:
            raise FenceError("registry unreadable")  # another genesis, or a header this registry lacks
        return data

    def genesis_reading(self):
        """Read-only family reading for the consistency check (plan 08-06): one record per attempt
        registry file with its genesis header (None when headerless or unreadable), and a reference-only
        record (never compared) per observation or quarantine file, whose closed shapes carry no header.
        Creates and repairs nothing."""
        if not (self.state_root / FENCE_DIRECTORY).is_dir():
            return {"present": False, "records": []}
        records = []
        with _directory(self.state_root, create=False, category="registry unreadable") as handle:
            for name in sorted(os.listdir(handle)):
                match = re.fullmatch(r"([ioq])-([0-9]{3,}-[a-z0-9-]+)\.json", name)
                if match is None:
                    continue
                if match.group(1) != "i":
                    records.append({"job": match.group(2), "genesis_id": None, "compare": False})
                    continue
                try:
                    data = json.loads(read_regular(handle, name, MAX_BYTES, private=True))
                    found = data.get("genesis_id") if _valid_registry(data) else None
                except (OSError, ValueError, ValidationError):
                    found = None
                records.append({"job": match.group(2), "genesis_id": found, "compare": True})
        return {"present": True, "records": records}

    def _peek(self, job):
        """The registry of a job without creating anything (a missing directory is an empty registry)."""
        job_id, _ = self._bound(job)
        if not (self.state_root / FENCE_DIRECTORY).is_dir():
            if self._witnessed(job_id):
                raise FenceError("registry unreadable")
            return self._empty()
        with _directory(self.state_root, create=False, category="registry unreadable") as handle:
            return self._registry(handle, job_id)

    # ---- the registry ------------------------------------------------------------

    def issue(self, job, action_id):
        """A new unique identity for one attempt of `action_id`, bound to the held claim's epoch."""
        job_id, key_digest = self._bound(job)
        nonce = self.random_source()
        if not (isinstance(action_id, str) and EFFECT.fullmatch(action_id) and isinstance(nonce, str) and nonce):
            raise FenceError("invalid argument")
        epoch = self._epoch()
        with self._locked(job_id) as handle:
            data = self._registry(handle, job_id)
            if len(data["identities"]) >= MAX_IDENTITIES:
                raise FenceError("registry full")
            attempt = data["counter"] + 1
            identity = _identity_for(key_digest, action_id, attempt, epoch, nonce)
            if identity in data["identities"]:
                raise FenceError("registry unreadable")
            data["counter"] = attempt
            data["identities"][identity] = {"key_digest": key_digest, "action": action_id, "attempt": attempt,
                                            "epoch": epoch, "spent": False, "result": None}
            self._store(handle, f"i-{job_id}.json", data)
            if self.genesis_id is not None:
                # Before the identity is returned: a failed witness (refused by _locked) returns none.
                record_witness(self.state_root, f"i-{job_id}")
        return identity

    def spend(self, job, identity):
        """Spend an issued identity. An unknown identity and an already spent one are refused."""
        job_id, _ = self._bound(job)
        with self._locked(job_id) as handle:
            data = self._registry(handle, job_id)
            item = data["identities"].get(identity) if isinstance(identity, str) else None
            if item is None:
                raise FenceError("unknown identity")
            if item["spent"]:
                raise FenceError("spent identity")
            item["spent"] = True
            self._store(handle, f"i-{job_id}.json", data)

    def spend_epoch(self, job, epoch):
        """Spend every unspent identity of one epoch (a transfer ends that epoch's attempts).
        Returns how many were spent."""
        job_id, _ = self._bound(job)
        if not _int(epoch):
            raise FenceError("invalid argument")
        with self._locked(job_id) as handle:
            data = self._registry(handle, job_id)
            count = 0
            for item in data["identities"].values():
                if item["epoch"] == epoch and not item["spent"]:
                    item["spent"], count = True, count + 1
            if count:
                self._store(handle, f"i-{job_id}.json", data)
        return count

    def status(self, job, identity):
        """'issued', 'spent' or 'unissued' (anything that was never issued, whatever its type)."""
        item = self._peek(job)["identities"].get(identity) if isinstance(identity, str) else None
        return "unissued" if item is None else ("spent" if item["spent"] else "issued")

    def is_spent(self, job, identity):
        return self.status(job, identity) == "spent"

    def attempt_counter(self, job):
        """The persisted monotonic attempt number (the number of identities ever issued for the job)."""
        return self._peek(job)["counter"]

    # ---- results and the quarantine ---------------------------------------------------

    def submit_result(self, job, identity, payload, *, authority, clock):
        """Accept a result for the ACTIVE identity of the CURRENT epoch exactly once; quarantine any
        other. Quarantined means: retained in this module's quarantine file, and nothing else is
        written. Reasons: unknown identity, spent identity, claim not held, previous epoch, after pause.
        An accepted result spends the identity; advancing any authoritative state is the caller's act.
        A claim for another state root or target counts as no claim (the reason set stays closed)."""
        job_id, _ = self._bound(job)
        if not callable(clock) or not _int(clock()):
            raise FenceError("invalid argument")
        now = clock()
        try:
            claim = require_held()
            self._require_root(claim)
            self._require_binding(claim)
            epoch = claim["epoch"]
        except (ClaimError, FenceError):
            epoch = None
        with self._locked(job_id) as handle:
            data = self._registry(handle, job_id)
            item = data["identities"].get(identity) if isinstance(identity, str) else None
            if item is None:
                reason = "unknown identity"
            elif item["spent"]:
                reason = "spent identity"
            elif epoch is None:
                reason = "claim not held"
            elif item["epoch"] != epoch:
                reason = "previous epoch"
            elif not may_progress(self.state_root, job, authority=authority):
                reason = "after pause"
            else:
                reason = None
            if reason is None:
                item["spent"], item["result"] = True, _sha256(_payload_text(payload))
                self._store(handle, f"i-{job_id}.json", data)
                return {"status": "accepted", "identity": identity}
            self._quarantine(handle, job_id, identity, payload, reason, now)
        return {"status": "quarantined", "reason": reason}

    def _quarantine(self, handle, job_id, identity, payload, reason, now):
        name = f"q-{job_id}.json"
        data = self._load(handle, name, _valid_quarantine, {"version": 1, "records": []})
        if len(data["records"]) >= MAX_QUARANTINE:
            raise FenceError("quarantine full")  # nothing is dropped and nothing is accepted
        text = _payload_text(payload)
        data["records"].append({
            "seq": max((item["seq"] for item in data["records"]), default=0) + 1, "reason": reason, "at": now,
            "identity": identity if isinstance(identity, str) and IDENTITY.fullmatch(identity) else None,
            "identity_digest": _sha256(_canonical(identity)), "payload_digest": _sha256(text),
            "payload": text if len(text.encode()) <= MAX_PAYLOAD else None})
        self._store(handle, name, data)

    def quarantined(self, job):
        """The retained quarantine records of a job, oldest first (empty when none)."""
        job_id, _ = self._bound(job)
        if not (self.state_root / FENCE_DIRECTORY).is_dir():
            return []
        with _directory(self.state_root, create=False, category="registry unreadable") as handle:
            return self._load(handle, f"q-{job_id}.json", _valid_quarantine,
                              {"version": 1, "records": []})["records"]
