"""The single active nomination authority of a nomination-bound job (DR-03, AC-303, AC-317).

A job that carries the plan 08-01 marker has exactly one active nomination
authority, kept in its own owner-only file. Every write names the revision it
expects, so a stale writer is refused and changes nothing. The active
nomination is re-fetched and its exact body and edit marker compared before a
start, a resume and every effect; an edit, a deletion, an unavailable or an
ambiguous re-fetch invalidates it and pauses the authority.

Replacing the authority is one atomic, auditable transition: a write-ahead
intent, then idempotent apply steps (the RESUME entry, the authority file, the
audit entry), then the intent is removed. A crash at any point rolls forward on
recovery, or leaves the job paused; never two active authorities and never none.

A job with no marker is inactive here: nothing is read. A job whose marker is
present but whose authority record is unreadable is refused (fail closed).

A witness outside `authority/` (`<state root>/witness/a-<job>`) records that a
job's authority was initialized or read, so deleting the record with its marker,
or the whole directory, is a refusal and never a new authority. The other
modules use the same directory for their counters and attempt registry. Deleting
`witness/` together with what it witnesses is not detected by this. After
genesis loss no authority record is initialized or changed, except to pause it.

Contract only (fake executor); real cmd_publish re-entry not changed (P8-D2).
Phase 8 delivers this against fakes: no network, no environment, no model call.
The provider, reader and allowlist are injected. Real deletion semantics and
the edit marker's reliability are live-only and UNKNOWN (U-06, U-10).
"""

import copy
import fcntl
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path

from _nomination_provenance import Nomination, Rejected, bound_digest, validate_event
from _nomination_store import (BOUND_KEYS, JOB_ID, KEY, MAX_BYTES, SHA256, NominationConsumed, NominationLockError,
                               NominationRefused, NominationStoreError, nomination_binding)
from _validation_state import GENESIS_ID, ValidationError, open_directory, read_regular, write_private

EFFECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
NOT_STARTED, STARTED, CONFIRMED, REFUSED, UNKNOWN = "not-started", "started", "confirmed", "refused", "unknown"
EFFECT_STATES = (NOT_STARTED, STARTED, CONFIRMED, REFUSED, UNKNOWN)
PAUSE_REASONS = ("nomination edited", "nomination deleted", "re-fetch unavailable", "re-fetch ambiguous",
                 "eligibility lost", "transition conflict", "effect unconfirmed", "shared safety pause",
                 "factory code changed")
# Fixed categories an AuthorityError can carry (nothing else, never free text).
CATEGORIES = ("inactive", "authority unreadable", "authority mismatch", "transition pending", "stale revision",
              "paused", "not paused", "in-flight unconfirmed", "invalid resume nomination", "consumed identity",
              "effect already begun", "effect not started", "effect not refusable", "transition conflict",
              "invalid effect") + PAUSE_REASONS
STATE_KEYS = frozenset({"version", "job_id", "revision", "active", "history", "paused", "pause_reason", "ledger"})
# Optional genesis header (plan 08-06): present only when the store had a genesis header at the time the
# record was created. A record without it is the legacy shape; STATE_KEYS itself is unchanged.
STATE_OPTIONAL_KEYS = frozenset({"genesis_id"})
ACTIVE_KEYS = frozenset({"key", "digest", "repository_id", "issue", "comment_id", "author_id", "body",
                         "created_at"})
HISTORY_KEYS = frozenset({"key", "digest", "comment_id", "author_id", "reason", "superseded_by"})
INTENT_KEYS = frozenset({"version", "job_id", "expected_revision", "old", "new", "reason"})
OLD_KEYS = frozenset({"key", "digest", "comment_id", "author_id"})
NEW_KEYS = frozenset(BOUND_KEYS) | {"key", "digest"}


class AuthorityError(Exception):
    """The authority refused or cannot be trusted; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "authority unreadable"
        super().__init__(category)
        self.category = category


class _Conflict(Exception):
    pass


def _int(value):
    return type(value) is int and value > 0


def _encode(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


WITNESS_DIRECTORY = "witness"


def witness_present(state_root, name):
    """True when `name` was witnessed in this state root. Any entry at that name counts; only a missing entry
    (or a missing witness directory) means absent. Every other error is raised."""
    try:
        with open_directory(Path(state_root) / WITNESS_DIRECTORY) as handle:
            os.stat(name, dir_fd=handle, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def record_witness(state_root, name):
    """Make the witness `name` durable: an owner-only empty file; an existing one is fine. The witness directory
    and then the state root are synced on EVERY call, so a sync that failed earlier is retried and both the
    witness and the `witness/` name are durable on return. A failed sync raises."""
    directory = Path(state_root) / WITNESS_DIRECTORY
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open_directory(directory) as handle:
        metadata = os.fstat(handle)
        if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise OSError("witness directory is not owner-only")
        try:
            os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=handle))
        except FileExistsError:
            pass
        os.fsync(handle)
    with open_directory(state_root) as handle:
        os.fsync(handle)


def _valid_active(active):
    return (isinstance(active, dict) and set(active) == ACTIVE_KEYS
            and all(_int(active[k]) for k in ("repository_id", "issue", "comment_id", "author_id", "created_at"))
            and isinstance(active["body"], str) and isinstance(active["key"], str)
            and active["key"] == "{}:{}:{}".format(active["repository_id"], active["issue"], active["comment_id"])
            and isinstance(active["digest"], str) and SHA256.fullmatch(active["digest"]) is not None)


def _valid_state(data, job_id):
    if not (isinstance(data, dict) and set(data) in (STATE_KEYS, STATE_KEYS | STATE_OPTIONAL_KEYS)
            and data["version"] == 1
            and data["job_id"] == job_id and _int(data["revision"]) and _valid_active(data["active"])):
        return False
    if "genesis_id" in data and not (isinstance(data["genesis_id"], str)
                                     and GENESIS_ID.fullmatch(data["genesis_id"])):
        return False
    if not (isinstance(data["history"], list) and all(
            isinstance(item, dict) and set(item) == HISTORY_KEYS and isinstance(item["key"], str)
            and KEY.fullmatch(item["key"]) and isinstance(item["digest"], str) and SHA256.fullmatch(item["digest"])
            and _int(item["comment_id"]) and _int(item["author_id"]) and item["reason"] in PAUSE_REASONS
            and isinstance(item["superseded_by"], str) and KEY.fullmatch(item["superseded_by"])
            for item in data["history"])):
        return False
    if type(data["paused"]) is not bool or (data["pause_reason"] in PAUSE_REASONS) != data["paused"] \
            or (not data["paused"] and data["pause_reason"] is not None):
        return False
    return isinstance(data["ledger"], dict) and all(
        isinstance(name, str) and EFFECT.fullmatch(name) and state in EFFECT_STATES
        for name, state in data["ledger"].items())


def _valid_intent(data, job_id):
    if not (isinstance(data, dict) and set(data) == INTENT_KEYS and data["version"] == 1
            and data["job_id"] == job_id and _int(data["expected_revision"]) and data["reason"] in PAUSE_REASONS
            and isinstance(data["old"], dict) and set(data["old"]) == OLD_KEYS
            and isinstance(data["new"], dict) and set(data["new"]) == NEW_KEYS):
        return False
    new = data["new"]
    bound = {name: new[name] for name in BOUND_KEYS}
    return (isinstance(new["key"], str) and KEY.fullmatch(new["key"]) is not None
            and isinstance(new["digest"], str) and bound_digest(bound) == new["digest"]
            and all(_int(new[k]) for k in ("repository_id", "issue", "comment_id", "author_id", "created_at"))
            and new["key"] == "{}:{}:{}".format(new["repository_id"], new["issue"], new["comment_id"])
            and isinstance(new["eligibility"], list)
            and isinstance(data["old"]["key"], str) and KEY.fullmatch(data["old"]["key"]) is not None
            and _int(data["old"]["author_id"]) and _int(data["old"]["comment_id"]))


def _nomination_from(new):
    return Nomination(repository_id=new["repository_id"], issue=new["issue"], comment_id=new["comment_id"],
                      author_id=new["author_id"], body=new["body"], event_type=new["event_type"],
                      created_at=new["created_at"], eligibility=tuple(tuple(item) for item in new["eligibility"]))


class NominationAuthority:
    """Per-job authority, effect ledger, revalidation and the supersede-and-install transition."""

    def __init__(self, store, provider, reader, allowlist_check):
        self.store = store
        self.provider = provider
        self.reader = reader
        self.allowlist_check = allowlist_check
        self.directory = Path(store.directory).parent / "authority"

    # ---- files ---------------------------------------------------------------

    @contextmanager
    def _open(self, job_id=None):
        try:
            if job_id is not None and not self.directory.is_dir() \
                    and witness_present(self.directory.parent, f"a-{job_id}"):
                raise AuthorityError("authority unreadable")  # the directory was lost: never recreated
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open_directory(self.directory) as handle:
                metadata = os.fstat(handle)
                if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                    raise AuthorityError("authority unreadable")
                yield handle
        except (OSError, ValidationError) as exc:
            raise AuthorityError("authority unreadable") from exc

    @staticmethod
    def _job_id(job):
        job_id = job.get("id") if isinstance(job, dict) else None
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
            raise AuthorityError("authority mismatch")
        return job_id

    @staticmethod
    def _names(job_id):
        return (f"a-{job_id}.json", f".a-{job_id}.lock", f"t-{job_id}.json", f"t-{job_id}.conflict.json")

    def _intent_exists(self, handle, job_id):
        try:
            os.stat(self._names(job_id)[2], dir_fd=handle, follow_symlinks=False)
        except FileNotFoundError:
            return False
        return True

    def _read_raw(self, handle, job_id):
        try:
            data = json.loads(read_regular(handle, self._names(job_id)[0], MAX_BYTES, private=True))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, ValidationError):
            raise AuthorityError("authority unreadable") from None
        if not _valid_state(data, job_id):
            raise AuthorityError("authority unreadable")
        # The record's genesis header must equal the store's (both absent is the legacy shape). A record
        # for another genesis, or a headerless record beside a stamped store, is refused, never selected.
        if data.get("genesis_id") != self._store_genesis():
            raise AuthorityError("authority mismatch")
        return data

    def _store_genesis(self):
        try:
            return self.store.genesis_id()
        except NominationStoreError:
            raise AuthorityError("authority unreadable") from None

    def genesis_reading(self):
        """Read-only family reading for the consistency check: one record per authority file with its
        genesis header (None when headerless or unreadable); creates and repairs nothing."""
        if not self.directory.is_dir():
            return {"present": False, "records": []}
        records = []
        with self._open() as handle:
            for name in sorted(os.listdir(handle)):
                match = re.fullmatch(r"a-([0-9]{3,}-[a-z0-9-]+)\.json", name)
                if match is None:
                    continue
                job_id = match.group(1)
                try:
                    data = json.loads(read_regular(handle, name, MAX_BYTES, private=True))
                    found = data.get("genesis_id") if _valid_state(data, job_id) else None
                except (OSError, ValueError, ValidationError):
                    found = None
                records.append({"job": job_id, "genesis_id": found, "compare": True})
        return {"present": True, "records": records}

    def _read(self, handle, job_id):
        """Read the authority; a pending transition intent blocks every ordinary use."""
        if self._intent_exists(handle, job_id):
            raise AuthorityError("transition pending")
        return self._read_raw(handle, job_id)

    @staticmethod
    def _marker_name(job_id):
        return f"m-{job_id}.json"

    def _read_marker(self, handle, job_id):
        """The initialisation marker of a job's authority: None when absent, else the parsed record. Invalid
        or for another job or another genesis is refused (fail closed), never trusted."""
        try:
            data = json.loads(read_regular(handle, self._marker_name(job_id), MAX_BYTES, private=True))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, ValidationError):
            raise AuthorityError("authority unreadable") from None
        if not (isinstance(data, dict) and set(data) <= {"version", "job_id", "genesis_id"}
                and {"version", "job_id"} <= set(data) and data["version"] == 1 and data["job_id"] == job_id):
            raise AuthorityError("authority unreadable")
        if data.get("genesis_id") != self._store_genesis():
            raise AuthorityError("authority mismatch")
        return data

    def _write_marker(self, handle, job_id):
        marker = {"version": 1, "job_id": job_id}
        header = self._store_genesis()
        if header is not None:
            marker["genesis_id"] = header
        try:
            write_private(handle, self._marker_name(job_id), _encode(marker), replace=False)
        except FileExistsError:
            pass
        except (OSError, ValidationError):
            raise AuthorityError("authority unreadable") from None

    def _require_genesis(self):
        """No authority record is initialized or changed (except to pause it) without the verified genesis."""
        try:
            self.store.verified_genesis_id()
        except NominationStoreError:
            raise AuthorityError("authority unreadable") from None

    def _initialise(self, handle, job_id, binding):
        self._require_genesis()
        try:
            record = self.store.read_record(binding["key"])
            # A RESUME entry attached to this job proves a transition happened; a missing
            # authority file then cannot be re-created from the original nomination.
            replaced = any(entry["job_id"] == job_id and entry["disposition"] == "RESUME"
                           for entry in self.store.entries().values())
        except NominationStoreError:
            raise AuthorityError("authority unreadable") from None
        if record is None or record["tombstone"] or replaced:
            raise AuthorityError("authority unreadable")
        bound = record["nomination"]
        active = {name: bound[name] for name in ACTIVE_KEYS - {"key", "digest"}}
        active.update(key=record["key"], digest=record["digest"])
        state = {"version": 1, "job_id": job_id, "revision": 1, "active": active, "history": [],
                 "paused": False, "pause_reason": None, "ledger": {}}
        header = self._store_genesis()
        if header is not None:
            state["genesis_id"] = header
        if not _valid_state(state, job_id):
            raise AuthorityError("authority unreadable")
        try:
            write_private(handle, self._names(job_id)[0], _encode(state), replace=False)
        except FileExistsError:
            return self._read(handle, job_id)  # another creator won; use theirs
        except (OSError, ValidationError):
            raise AuthorityError("authority unreadable") from None
        self._write_marker(handle, job_id)  # authority first, so a crash between never wedges a new job
        return state

    @staticmethod
    def _require_bound(state, binding):
        keys = {state["active"]["key"]} | {item["key"] for item in state["history"]}
        if binding["key"] not in keys:
            raise AuthorityError("authority mismatch")
        if state["active"]["key"] == binding["key"] and state["active"]["digest"] != binding["digest"]:
            raise AuthorityError("authority mismatch")

    # ---- load and revision-checked commit -------------------------------------

    def load(self, job):
        """The authority state, or None for a job with no marker (zero reads).

        A marker that does not match its store record raises NominationBindingError;
        an unreadable authority record raises AuthorityError (fail closed)."""
        binding = nomination_binding(job)
        if binding is None:
            return None
        job_id = self._job_id(job)
        with self._open(job_id) as handle:
            state = self._read(handle, job_id)
            marker = self._read_marker(handle, job_id)
            if state is None:
                if marker is not None or witness_present(self.directory.parent, f"a-{job_id}"):
                    # Initialised before and the authority file is gone: replay history may be lost. Never
                    # recreate it empty and unpaused (remediation A, F3); the marker and the witness outside
                    # this directory keep this refusal durable.
                    raise AuthorityError("authority unreadable")
                state = self._initialise(handle, job_id, binding)
            elif marker is None:
                self._write_marker(handle, job_id)  # an authority written before markers existed
            self._require_bound(state, binding)
            # On every load, so a failed sync is retried. No effect is recorded before load has returned.
            record_witness(self.directory.parent, f"a-{job_id}")
            return state

    def _active_state(self, job):
        state = self.load(job)
        if state is None:
            raise AuthorityError("inactive")
        return state

    def _commit(self, job_id, revision, mutate):
        if type(revision) is not int:
            raise AuthorityError("stale revision")
        names = self._names(job_id)
        with self._open(job_id) as handle:
            lock = os.open(names[1], os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                state = self._read(handle, job_id)
                if state is None:
                    raise AuthorityError("authority unreadable")
                if state["revision"] != revision:
                    raise AuthorityError("stale revision")
                new = mutate(copy.deepcopy(state))
                new["revision"] = state["revision"] + 1
                write_private(handle, names[0], _encode(new), replace=True)
                return new
            finally:
                os.close(lock)

    # ---- pause, revalidation and the effect ledger -----------------------------

    def pause(self, job, reason, *, revision):
        if reason not in PAUSE_REASONS:
            raise AuthorityError("authority unreadable")
        state = self._active_state(job)
        if state["revision"] != revision:
            raise AuthorityError("stale revision")

        def mutate(new):
            if not new["paused"]:
                new["paused"], new["pause_reason"] = True, reason
            return new

        return self._commit(state["job_id"], revision, mutate)

    @staticmethod
    def _compare(active, comment):
        """None when the re-fetched comment is exactly the recorded nomination, else the pause reason."""
        if not isinstance(comment, dict):
            return "re-fetch unavailable"
        if (comment.get("id") != active["comment_id"] or comment.get("repository_id") != active["repository_id"]
                or comment.get("issue_number") != active["issue"] or comment.get("author_id") != active["author_id"]
                or not isinstance(comment.get("body"), str) or not _int(comment.get("updated_at"))
                or not _int(comment.get("created_at"))):
            return "re-fetch ambiguous"
        if comment["body"] != active["body"] or comment["updated_at"] != active["created_at"] \
                or comment["created_at"] != active["created_at"]:
            return "nomination edited"
        return None

    def revalidate(self, job, *, revision):
        """Re-fetch the ACTIVE nomination only and compare its exact body and edit
        marker. Valid: return the state. Invalid: pause and raise the fixed reason."""
        state = self._active_state(job)
        if state["revision"] != revision:
            raise AuthorityError("stale revision")
        if state["paused"]:
            raise AuthorityError("paused")
        active = state["active"]
        try:
            comment = self.provider.get_comment(active["repository_id"], active["comment_id"])
        except LookupError:
            problem = "nomination deleted"
        except Exception:
            problem = "re-fetch unavailable"
        else:
            problem = self._compare(active, comment)
        if problem is not None:
            self.pause(job, problem, revision=revision)
            raise AuthorityError(problem)
        return state

    @staticmethod
    def _effect(effect):
        if not (isinstance(effect, str) and EFFECT.fullmatch(effect)):
            raise AuthorityError("invalid effect")
        return effect

    def begin_effect(self, job, effect, *, revision):
        """Revalidate, then record the effect as started. An effect that is started,
        confirmed or unknown is never begun again (no replay)."""
        effect = self._effect(effect)
        state = self.revalidate(job, revision=revision)
        self._require_genesis()
        if state["ledger"].get(effect, NOT_STARTED) in (STARTED, CONFIRMED, UNKNOWN):
            raise AuthorityError("effect already begun")

        def mutate(new):
            new["ledger"][effect] = STARTED
            return new

        return self._commit(state["job_id"], revision, mutate)

    def _settle(self, job, effect, revision, allowed, target, category):
        effect = self._effect(effect)
        state = self._active_state(job)
        self._require_genesis()
        if state["revision"] != revision:
            raise AuthorityError("stale revision")
        if state["ledger"].get(effect, NOT_STARTED) not in allowed:
            raise AuthorityError(category)

        def mutate(new):
            new["ledger"][effect] = target
            return new

        return self._commit(state["job_id"], revision, mutate)

    # Outcomes of an already started effect stay recordable while the authority is paused.
    def confirm_effect(self, job, effect, *, revision):
        return self._settle(job, effect, revision, (STARTED,), CONFIRMED, "effect not started")

    def mark_unknown(self, job, effect, *, revision):
        return self._settle(job, effect, revision, (STARTED,), UNKNOWN, "effect not started")

    def refuse_effect(self, job, effect, *, revision):
        return self._settle(job, effect, revision, (NOT_STARTED, REFUSED), REFUSED, "effect not refusable")

    def reconcile_effect(self, job, effect, outcome, *, revision):
        """The ledger hook of plan 08-05's read-back reconciliation (see _effect_fence.reconcile).

        Only an effect that is STARTED or UNKNOWN can be reconciled. confirmed and refused settle it;
        unknown keeps it UNKNOWN (an UNKNOWN effect stays exactly as it is, with no revision change).
        Nothing is replayed, cancelled or begun here, and no timeout or restart reaches this method."""
        targets = {"confirmed": CONFIRMED, "refused": REFUSED, "unknown": UNKNOWN}
        if outcome not in targets:
            raise AuthorityError("invalid effect")
        effect = self._effect(effect)
        state = self._active_state(job)
        if state["revision"] != revision:
            raise AuthorityError("stale revision")
        if outcome == "unknown" and state["ledger"].get(effect, NOT_STARTED) == UNKNOWN:
            return state
        return self._settle(job, effect, revision, (STARTED, UNKNOWN), targets[outcome], "effect not started")

    # ---- the atomic authority transition ----------------------------------------

    def supersede_and_install(self, job, event, *, revision, creation_lock, in_flight_confirmed):
        """Replace the active authority with a distinct fresh eligible nomination.

        Contract only (fake executor); real cmd_publish re-entry not changed.
        Requires a paused authority, the expected revision, a confirmed-in-flight
        predicate that returns exactly True, full validation of the new
        nomination for its own author, and an identity that is not consumed. Then
        one write-ahead intent and idempotent apply steps (see module docstring)."""
        state = self._active_state(job)
        if state["revision"] != revision:
            raise AuthorityError("stale revision")
        if not state["paused"]:
            raise AuthorityError("not paused")
        try:
            confirmed = in_flight_confirmed()
        except Exception:
            confirmed = False
        if confirmed is not True:
            raise AuthorityError("in-flight unconfirmed")
        self._require_genesis()  # before anything is audited or the intent is written
        active = state["active"]
        target = {"repository_id": active["repository_id"], "issue_number": active["issue"]}
        try:
            nomination = validate_event(event, self.provider, self.reader, self.allowlist_check, target)
        except Rejected as rejected:
            self.store.audit(rejected.category)
            raise AuthorityError("invalid resume nomination") from None
        if nomination.key == active["key"] or any(item["key"] == nomination.key for item in state["history"]):
            raise AuthorityError("consumed identity")
        try:
            self.store.check_resume(nomination, creation_lock=creation_lock)
        except NominationConsumed:
            raise AuthorityError("consumed identity") from None
        except NominationRefused:
            raise AuthorityError("invalid resume nomination") from None
        intent = {"version": 1, "job_id": state["job_id"], "expected_revision": revision,
                  "old": {"key": active["key"], "digest": active["digest"], "comment_id": active["comment_id"],
                          "author_id": active["author_id"]},
                  "new": {**nomination.bound(), "key": nomination.key, "digest": nomination.digest},
                  "reason": state["pause_reason"]}
        with self._open(state["job_id"]) as handle:
            try:
                write_private(handle, self._names(state["job_id"])[2], _encode(intent), replace=False)
            except FileExistsError:
                raise AuthorityError("transition pending") from None
            except (OSError, ValidationError):
                raise AuthorityError("authority unreadable") from None
            self._apply(handle, state["job_id"], intent, creation_lock)
        return self._active_state(job)

    def recover(self, job, *, creation_lock):
        """Run on open: complete a recorded intent (roll forward) or leave the job paused."""
        binding = nomination_binding(job)
        if binding is None:
            return None
        job_id = self._job_id(job)
        with self._open(job_id) as handle:
            if self._intent_exists(handle, job_id):
                intent = self._read_intent(handle, job_id)
                if intent is None:
                    self._conflict(handle, job_id, None)
                self._apply(handle, job_id, intent, creation_lock)
        return self.load(job)

    def _read_intent(self, handle, job_id):
        try:
            data = json.loads(read_regular(handle, self._names(job_id)[2], MAX_BYTES, private=True))
        except (OSError, ValueError, ValidationError):
            return None
        return data if _valid_intent(data, job_id) else None

    def _apply(self, handle, job_id, intent, creation_lock):
        names = self._names(job_id)
        old, new = intent["old"], intent["new"]
        lock = os.open(names[1], os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            # Outside the conflict handler below: genesis loss changes nothing and keeps the intent.
            self._require_genesis()
            try:
                # The revision is rechecked under the authority lock BEFORE the resume record is consumed
                # (remediation B, W-A): a stale transition must not spend the fresh nomination's identity and
                # only then discover its conflict. Pending: not yet applied. Applied: a roll-forward after a crash.
                state = self._read_raw(handle, job_id)
                if state is None:
                    raise _Conflict
                pending = state["revision"] == intent["expected_revision"] and state["active"]["key"] == old["key"]
                applied = (not pending and state["revision"] == intent["expected_revision"] + 1
                           and state["active"]["key"] == new["key"]
                           and any(item["key"] == old["key"] for item in state["history"]))
                if not (pending or applied):
                    raise _Conflict
                self.store.record_resume(_nomination_from(new), job_id, creation_lock=creation_lock)
                if pending:
                    updated = copy.deepcopy(state)
                    updated["history"].append({"key": old["key"], "digest": old["digest"],
                                               "comment_id": old["comment_id"], "author_id": old["author_id"],
                                               "reason": intent["reason"], "superseded_by": new["key"]})
                    updated["active"] = {name: new[name] for name in ACTIVE_KEYS}
                    updated["paused"], updated["pause_reason"] = False, None
                    updated["revision"] = state["revision"] + 1
                    write_private(handle, names[0], _encode(updated), replace=True)
                self.store.audit_transition(old["key"], old["author_id"], new["key"], new["author_id"])
            except NominationLockError:
                raise
            except (NominationStoreError, NominationRefused, AuthorityError, _Conflict):
                self._conflict(handle, job_id, intent)
            os.unlink(names[2], dir_fd=handle)
            os.fsync(handle)
        finally:
            os.close(lock)

    def _conflict(self, handle, job_id, intent):
        """The on-disk state contradicts the intent: leave the job paused (fail closed)."""
        names = self._names(job_id)
        try:
            state = self._read_raw(handle, job_id)
            if state is not None and state["pause_reason"] != "transition conflict":
                paused = copy.deepcopy(state)
                paused["paused"], paused["pause_reason"] = True, "transition conflict"
                paused["revision"] = state["revision"] + 1
                write_private(handle, names[0], _encode(paused), replace=True)
        except (AuthorityError, OSError, ValidationError):
            pass
        try:
            os.replace(names[2], names[3], src_dir_fd=handle, dst_dir_fd=handle)
        except FileNotFoundError:
            pass
        raise AuthorityError("transition conflict")
