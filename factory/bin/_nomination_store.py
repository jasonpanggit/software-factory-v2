"""Durable nomination records, replay protection and a bounded audit store.

One file per nomination key holds the full record AND its disposition, so a
single atomic write puts both on disk before anything is staged (DR-01,
AC-302). Counts are derived from the entries on disk, never from a stored
counter, and temporary files are never entries. Unauthorized and invalid
requests reach only the audit store: they consume no tombstone capacity and
post no comment (AC-304, D-03).

Phase 8 delivers this contract against fakes. The store directory is injected;
no limit has a production default; the module reads no network, environment or
wall clock (the clock is injected).
"""

import fcntl
import hmac
import json
import os
import re
import stat
from pathlib import Path

from _intake_admission import publication
from _nomination_provenance import CATEGORIES, bound_digest
from _validation_state import (GENESIS_ID, RUN_ID, ValidationError, open_directory, read_regular,
                               write_private)

MAX_BYTES = 65536
# A job's job.json is read for its nomination marker only; this bounds that read (remediation B, W-B).
MAX_JOB_BYTES = 1048576# The store's genesis header (plan 08-06): one small file beside the entries. It is not an entry
# (entries come only from RECORD_NAME files) and it is absent in a store that never had a genesis.
HEADER_NAME = "header.json"
HEADER_KEYS = frozenset({"version", "genesis_id"})
SHA256 = re.compile(r"[a-f0-9]{64}")
KEY = re.compile(r"([1-9][0-9]*):([1-9][0-9]*):([1-9][0-9]*)")
RECORD_NAME = re.compile(r"n-([1-9][0-9]*)-([1-9][0-9]*)-([1-9][0-9]*)\.json")
JOB_ID = re.compile(r"[0-9]{3,}-[a-z0-9-]+")
AUDIT_NAME = "audit.json"
AUDIT_LOCK = ".audit.lock"
TEMPORARY_PREFIX = ".validation-"

ADMITTED, QUEUED, RESUME, IGNORED_DUPLICATE = "ADMITTED", "QUEUED", "RESUME", "IGNORED_DUPLICATE"
ADMITTED_UNPUBLISHED, CLOSED_UNPUBLISHED, INVALID = "admitted-unpublished", "closed-unpublished", "INVALID"
# A job abandoned without a readable record of it: what it did stays unknown (OPER-02).
ABANDONED_UNKNOWN = "abandoned-unknown"
DISPOSITIONS = (ADMITTED, QUEUED, RESUME, IGNORED_DUPLICATE, ADMITTED_UNPUBLISHED, CLOSED_UNPUBLISHED, INVALID,
                ABANDONED_UNKNOWN)
NON_FINAL = (QUEUED, ADMITTED_UNPUBLISHED)
# The job stages that are final for a job (the same set as job.TERMINAL; a test asserts they stay equal).
TERMINAL_STAGES = ("merged", "rejected", "cancelled", "abandoned")
TRANSITION = "authority transition"
# A queued nomination that waited at least the long-wait threshold (plan 08-08): a fixed category and
# the nomination key only (stable ids; never a body or a login).
LONG_WAIT = "long wait"
AUDIT_CATEGORIES = CATEGORIES + ("tombstone ceiling", TRANSITION, LONG_WAIT)
LONG_WAIT_KEYS = frozenset({"seq", "at", "category", "key"})
TRANSITION_KEYS = frozenset({"seq", "at", "category", "from_key", "from_author", "to_key", "to_author"})
BOUND_KEYS = ("repository_id", "issue", "comment_id", "author_id", "body", "event_type", "created_at",
              "eligibility")
TOMBSTONE_KEYS = frozenset({"version", "key", "repository_id", "issue", "comment_id", "created_at",
                            "disposition", "job_id", "digest", "seq", "terminal_at", "tombstone"})
FULL_KEYS = TOMBSTONE_KEYS | {"nomination", "recorded_at"}
# The intake action that admitted the record (a full admitted record only), written with the admission so that
# recovery can settle exactly the record of the creation it recovers, even when nothing was staged.
ACTION_KEY = "action"
LIMIT_FIELDS = ("window_seconds", "skew_margin_seconds", "retention_seconds", "tombstone_ceiling",
                "resume_headroom", "audit_retention", "concurrency")


class NominationStoreError(Exception):
    """The store cannot be trusted or used; fail closed with a fixed message."""


class NominationDeferred(NominationStoreError):
    """The controller claim is not held, so the request is deferred: nothing was written."""

    def __init__(self):
        super().__init__("nomination deferred: controller claim not held")


class NominationLockError(NominationStoreError):
    """The caller did not prove it holds the creation lock (a caller error, never a data conflict)."""


class NominationConsumed(NominationStoreError):
    """The nomination identity already holds an entry, so it cannot be used again."""


CLAIM_NOT_BOUND = "claim not bound to this store"


class NominationClaimMismatch(NominationStoreError):
    """The claim check passed, but the claim it proved was not built for THIS store's state root and target
    (remediation B, G5). Nothing was written and nothing was audited; only the fixed category is carried."""

    category = CLAIM_NOT_BOUND

    def __init__(self):
        super().__init__("nomination refused: claim not bound to this store")


SHARED_PAUSE_ACTIVE = "shared pause active"


class NominationPaused(NominationDeferred):
    """A shared pause is active (or its record cannot be read), so no nomination is admitted or promoted
    (remediation C, C1). Deferred like a missing claim: nothing was written and nothing was audited."""

    category = SHARED_PAUSE_ACTIVE

    def __init__(self):
        NominationStoreError.__init__(self, "nomination deferred: shared pause active")


class NominationRefused(Exception):
    """A request was refused and audited; only a fixed category is carried."""

    def __init__(self, category):
        super().__init__(category)
        self.category = category


class NominationBindingError(Exception):
    """A job.json nomination marker is present but not trustworthy."""

    def __init__(self, category):
        super().__init__(category)
        self.category = category


class LimitsError(ValueError):
    pass


class Limits:
    """Finite limits. No defaults: every value is declared by the caller."""

    __slots__ = LIMIT_FIELDS

    def __init__(self, **values):
        if set(values) != set(LIMIT_FIELDS):
            raise LimitsError("limits must declare exactly: " + ", ".join(LIMIT_FIELDS))
        for name in LIMIT_FIELDS:
            value = values[name]
            if type(value) is not int or value <= 0:
                raise LimitsError(f"limit {name} must be a positive integer")
        if values["resume_headroom"] >= values["tombstone_ceiling"]:
            raise LimitsError("resume headroom must be below the tombstone ceiling")
        for name in LIMIT_FIELDS:
            object.__setattr__(self, name, values[name])

    def __setattr__(self, name, value):
        raise AttributeError("limits are immutable")

    def __eq__(self, other):
        return isinstance(other, Limits) and all(getattr(self, n) == getattr(other, n) for n in LIMIT_FIELDS)

    __hash__ = None


def _encode(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def _record_name(repository_id, issue, comment_id):
    return f"n-{repository_id}-{issue}-{comment_id}.json"


def _int(value):
    return type(value) is int and value > 0


def _action_field(action):
    """The record field for an intake action id (none given: no field). An invalid id is refused."""
    if action is None:
        return {}
    if not (isinstance(action, str) and RUN_ID.fullmatch(action)):
        raise NominationStoreError("intake action id is invalid")
    return {ACTION_KEY: action}


def read_durable_job(jobs_dir, job_id):
    """job.json of one job, read only after a sync of the file and of its directory succeeded, with no symlink
    following and a size bound. A save whose directory sync failed after the replace leaves a visible job.json
    that nothing may treat as finished until this succeeds. Raises OSError, ValueError or ValidationError."""
    with open_directory(jobs_dir) as jobs:
        folder = os.open(job_id, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=jobs)
        try:
            fd = os.open("job.json", os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=folder)
            try:
                synced = os.fstat(fd)
                os.fsync(fd)
                os.fsync(folder)
                job = json.loads(read_regular(folder, "job.json", MAX_JOB_BYTES))
                current = os.stat("job.json", dir_fd=folder, follow_symlinks=False)
                if (synced.st_dev, synced.st_ino, synced.st_size, synced.st_mtime_ns) != (
                        current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns):
                    raise OSError("job state changed while it was confirmed")
            finally:
                os.close(fd)
        finally:
            os.close(folder)
    return job


def _valid_record(record, name):
    if not isinstance(record, dict) or record.get("tombstone") not in (True, False):
        return False
    if set(record) != (TOMBSTONE_KEYS if record["tombstone"] else FULL_KEYS):
        if record["tombstone"] or set(record) != FULL_KEYS | {ACTION_KEY}:
            return False
        if not (isinstance(record[ACTION_KEY], str) and RUN_ID.fullmatch(record[ACTION_KEY])):
            return False
    if not (record["version"] == 1 and all(_int(record[k]) for k in
                                           ("repository_id", "issue", "comment_id", "created_at", "seq"))):
        return False
    ids = (record["repository_id"], record["issue"], record["comment_id"])
    if record["key"] != "{}:{}:{}".format(*ids) or name != _record_name(*ids):
        return False
    if record["disposition"] not in DISPOSITIONS:
        return False
    if record["job_id"] is not None and not (isinstance(record["job_id"], str)
                                             and JOB_ID.fullmatch(record["job_id"])):
        return False
    if not (isinstance(record["digest"], str) and SHA256.fullmatch(record["digest"])):
        return False
    if record["terminal_at"] is not None and not _int(record["terminal_at"]):
        return False
    if record["disposition"] in NON_FINAL and record["terminal_at"] is not None:
        return False
    if record["tombstone"] and (record["terminal_at"] is None or record["disposition"] in NON_FINAL):
        return False
    if not record["tombstone"]:
        bound = record["nomination"]
        return (_int(record["recorded_at"]) and isinstance(bound, dict) and set(bound) == set(BOUND_KEYS)
                and all(bound[k] == record[k] for k in ("repository_id", "issue", "comment_id", "created_at"))
                and bound_digest(bound) == record["digest"])
    return True


def _valid_audit_item(item):
    if not (isinstance(item, dict) and _int(item.get("seq")) and _int(item.get("at"))
            and item.get("category") in AUDIT_CATEGORIES):
        return False
    if item["category"] == TRANSITION:
        return (set(item) == TRANSITION_KEYS and all(isinstance(item[k], str) and KEY.fullmatch(item[k])
                                                    for k in ("from_key", "to_key"))
                and _int(item["from_author"]) and _int(item["to_author"]))
    if item["category"] == LONG_WAIT:
        return set(item) == LONG_WAIT_KEYS and isinstance(item["key"], str) and bool(KEY.fullmatch(item["key"]))
    return set(item) == {"seq", "at", "category"}


class NominationStore:
    """The durable nomination, tombstone and audit store for one factory checkout."""

    def __init__(self, directory, limits, clock, lock_path, jobs_dir, *, claim_check=None,
                 configured_concurrency=None, genesis_check=None, claim_target=None, owner_jobs=None,
                 queue_behind_waiting=False):
        if not isinstance(limits, Limits):
            raise NominationStoreError("finite limits are required")
        if not callable(clock):
            raise NominationStoreError("an injected clock is required")
        if claim_target is not None and not (
                isinstance(claim_target, dict) and set(claim_target) == {"repository_id", "repository"}
                and _int(claim_target["repository_id"]) and isinstance(claim_target["repository"], str)
                and claim_target["repository"]):
            raise NominationStoreError("claim target is invalid")
        self.directory = Path(directory)
        self.limits = limits
        self._clock = clock
        # Optional construction-time defaults for admit's two call arguments (plan 08-04). A store
        # built without them defers every admission; the production caller (cmd_create) always passes
        # both explicitly, so these defaults only serve fixtures. The store never imports the claim
        # module (it ranks below it): the check is a callable handed in.
        self._claim_check = claim_check
        self._configured_concurrency = configured_concurrency
        # Remediation B, G5: the target this store's claim must be built for. The claim ROOT is this
        # store's own state root (the directory that holds nominations/ beside controller/). A store
        # without a target accepts only a claim check that proves no claim (a test double); a verified claim
        # it cannot compare with a target is refused (fail closed).
        self._claim_target = None if claim_target is None else dict(claim_target)
        # Optional (plan 08-06): a callable returning the VERIFIED local state genesis id or raising.
        # When given, every nomination-bound write path refuses unless it passes AND this store's
        # header carries the same id. Absent means legacy behaviour, unchanged. The store never
        # imports the genesis module and never creates a genesis or a header on its own.
        self._genesis_check = genesis_check
        # Optional (plan 12-02): a callable(record) returning the jobs directory of the checkout that bound the
        # record's job id, or None when that is unknown. Only `reconcile` reads it. Absent means this
        # checkout's jobs directory, as before.
        self._owner_jobs = owner_jobs
        # Optional (plan 12-03, O-08): with True, `admit` treats capacity as full while any record is QUEUED, so
        # a later arrival never takes a slot ahead of one that waits. Only the queue pass then admits.
        self._queue_behind_waiting = queue_behind_waiting
        self._lock_path = Path(lock_path)
        self.jobs_dir = Path(jobs_dir)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            with open_directory(self.directory) as handle:
                metadata = os.fstat(handle)
                if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                    raise NominationStoreError("nomination state directory must be owner-only")
        except (OSError, ValidationError) as exc:
            raise NominationStoreError("nomination state directory is unavailable") from exc

    # ---- genesis header (plan 08-06) -------------------------------------------

    def stamp_genesis(self, genesis_id):
        """Explicitly record the local state genesis id in this store's header. Exclusive: an existing
        header with the SAME id is left as is (returns False); a different id is refused and nothing
        changes. Never called by any admission path: a store that lost its header stays headerless."""
        if not (isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id)):
            raise NominationStoreError("state genesis id is invalid")
        try:
            with open_directory(self.directory) as directory:
                try:
                    write_private(directory, HEADER_NAME,
                                  _encode({"version": 1, "genesis_id": genesis_id}), replace=False)
                except FileExistsError:
                    if self.genesis_id() != genesis_id:
                        raise NominationStoreError("nomination store header carries another state genesis") from None
                    return False
        except (OSError, ValidationError) as exc:
            raise NominationStoreError("nomination store header is unavailable") from exc
        return True

    def genesis_id(self):
        """The genesis id in the header, or None when the store has no header. A header that is
        present but unreadable or invalid is an error (never read as 'no header')."""
        try:
            with open_directory(self.directory) as directory:
                data = json.loads(read_regular(directory, HEADER_NAME, MAX_BYTES, private=True))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, ValidationError) as exc:
            raise NominationStoreError("nomination store header is unreadable") from exc
        if not (isinstance(data, dict) and set(data) == HEADER_KEYS and data["version"] == 1
                and isinstance(data["genesis_id"], str) and GENESIS_ID.fullmatch(data["genesis_id"])):
            raise NominationStoreError("nomination store header is invalid")
        return data["genesis_id"]

    def _require_genesis(self):
        """A nomination-bound write needs a verified genesis whose id this store's header carries."""
        if self._genesis_check is None:
            return
        try:
            verified = self._genesis_check()
        except Exception:
            raise NominationStoreError("nomination refused: state genesis is absent or unreadable") from None
        if not (isinstance(verified, str) and GENESIS_ID.fullmatch(verified)):
            raise NominationStoreError("nomination refused: state genesis is absent or unreadable")
        if self.genesis_id() != verified:
            raise NominationStoreError("nomination refused: store header does not match the state genesis")

    def verified_genesis_id(self):
        """The genesis id every state file this store's job writes must carry: the header id, after the same
        verification a mutation gets (remediation B, G6). With no genesis check configured it is the header id
        or None (legacy). Read only: it creates nothing."""
        self._require_genesis()
        return self.genesis_id()

    def genesis_reading(self):
        """Read-only family reading for the consistency check: the header only; creates nothing."""
        if not self.directory.is_dir():
            return {"present": False, "records": []}
        return {"present": True, "records": [{"job": None, "genesis_id": self.genesis_id(), "compare": True}]}

    # ---- time and lock proof -------------------------------------------------

    def _now(self):
        value = self._clock()
        if type(value) is not int or value <= 0:
            raise NominationStoreError("the injected clock must return positive integer seconds")
        return value

    def _require_lock(self, handle):
        """Prove the caller holds the creation lock (the same pattern as the controller lock)."""
        try:
            held = os.fstat(handle.fileno())
            current = os.stat(self._lock_path, follow_symlinks=False)
            if not (stat.S_ISREG(held.st_mode) and (held.st_dev, held.st_ino) == (current.st_dev, current.st_ino)):
                raise NominationLockError("creation lock is not held")
            probe = os.open(self._lock_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise NominationLockError("creation lock is not held")
            finally:
                os.close(probe)
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise NominationLockError("creation lock is not held by this caller") from None
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            raise NominationLockError("creation lock is not held") from exc

    # ---- record files --------------------------------------------------------

    def _load(self, directory, name):
        try:
            record = json.loads(read_regular(directory, name, MAX_BYTES, private=True))
        except FileNotFoundError:
            raise
        except (OSError, ValueError, ValidationError) as exc:
            raise NominationStoreError("nomination record is unreadable") from exc
        if not _valid_record(record, name):
            raise NominationStoreError("nomination record is invalid")
        return record

    def _entries(self, directory):
        """Entries come only from record files; temporary files are never entries."""
        entries = {}
        for name in sorted(os.listdir(directory)):
            if RECORD_NAME.fullmatch(name):
                try:
                    record = self._load(directory, name)
                except FileNotFoundError:
                    raise NominationStoreError("nomination record disappeared while counting") from None
                entries[record["key"]] = record
        return entries

    @staticmethod
    def _write(directory, record):
        name = _record_name(record["repository_id"], record["issue"], record["comment_id"])
        write_private(directory, name, _encode(record), replace=True)

    def read_record(self, key):
        match = KEY.fullmatch(key) if isinstance(key, str) else None
        if match is None:
            raise NominationStoreError("nomination key is invalid")
        try:
            with open_directory(self.directory) as directory:
                return self._load(directory, _record_name(*(int(part) for part in match.groups())))
        except FileNotFoundError:
            return None
        except (OSError, ValidationError) as exc:
            raise NominationStoreError("nomination state is unavailable") from exc

    def entries(self):
        with open_directory(self.directory) as directory:
            return self._entries(directory)

    def active_bound_jobs(self):
        """The markers of the active nomination-bound jobs, in job id order: ADMITTED records
        bound to a job whose retention has not started. Each item carries what
        nomination_binding needs (the job id and the original marker). Read only."""
        found = []
        for record in sorted(self.entries().values(), key=lambda item: item["job_id"] or ""):
            if (record["tombstone"] or record["disposition"] != ADMITTED or record["job_id"] is None
                    or record["terminal_at"] is not None):
                continue
            found.append({"id": record["job_id"], "issue": record["issue"],
                          "nomination": {"key": record["key"], "digest": record["digest"]}})
        return found

    # ---- refusal and audit ---------------------------------------------------

    def _refuse(self, category):
        self.audit(category)
        raise NominationRefused(category)

    def _check_window(self, nomination, now):
        created = getattr(nomination, "created_at", None)
        if type(created) is not int or created <= 0 or now - created > self.limits.window_seconds \
                or created - now > self.limits.skew_margin_seconds:
            self._refuse("stale")

    def _write_new(self, directory, entries, nomination, disposition, *, resume=False, job_id=None,
                   action=None):
        limit = self.limits.tombstone_ceiling if resume else (
            self.limits.tombstone_ceiling - self.limits.resume_headroom)
        if len(entries) >= limit:
            self._refuse("tombstone ceiling")
        now = self._now()
        record = {"version": 1, "key": nomination.key, "repository_id": nomination.repository_id,
                  "issue": nomination.issue, "comment_id": nomination.comment_id,
                  "created_at": nomination.created_at, "disposition": disposition, "job_id": job_id,
                  "digest": nomination.digest, "seq": max((e["seq"] for e in entries.values()), default=0) + 1,
                  "terminal_at": now if disposition == IGNORED_DUPLICATE else None, "tombstone": False,
                  "nomination": nomination.bound(), "recorded_at": now, **_action_field(action)}
        self._write(directory, record)
        return record

    def audit(self, category):
        """Record a rejection: a fixed category, a sequence and a time. Nothing else."""
        if category not in AUDIT_CATEGORIES or category in (TRANSITION, LONG_WAIT):
            raise ValueError("audit category is not in the fixed set")
        now = self._now()
        with open_directory(self.directory) as directory:
            lock = os.open(AUDIT_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                data = self._audit_read(directory)
                data["records"].append({"seq": data["next_seq"], "at": now, "category": category})
                data["next_seq"] += 1
                data["records"] = data["records"][-self.limits.audit_retention:]
                write_private(directory, AUDIT_NAME, _encode(data), replace=True)
            finally:
                os.close(lock)

    @staticmethod
    def _audit_read(directory):
        try:
            data = json.loads(read_regular(directory, AUDIT_NAME, MAX_BYTES, private=True))
        except FileNotFoundError:
            return {"version": 1, "next_seq": 1, "records": []}
        except (OSError, ValueError, ValidationError) as exc:
            raise NominationStoreError("nomination audit store is unreadable") from exc
        if not (isinstance(data, dict) and set(data) == {"version", "next_seq", "records"}
                and data["version"] == 1 and _int(data["next_seq"]) and isinstance(data["records"], list)
                and all(_valid_audit_item(item) for item in data["records"])):
            raise NominationStoreError("nomination audit store is invalid")
        return data

    def audit_transition(self, old_key, old_author, new_key, new_author):
        """Record ONE authority transition naming both comments and both authors by
        stable id (no body, no login). Idempotent on the (old, new) pair, so a
        roll-forward after a crash never writes a second entry."""
        self._require_genesis()
        for key in (old_key, new_key):
            if not (isinstance(key, str) and KEY.fullmatch(key)):
                raise ValueError("transition key is invalid")
        for author in (old_author, new_author):
            if not _int(author):
                raise ValueError("transition author is invalid")
        now = self._now()
        with open_directory(self.directory) as directory:
            lock = os.open(AUDIT_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                data = self._audit_read(directory)
                if any(item["category"] == TRANSITION and item["from_key"] == old_key and item["to_key"] == new_key
                       for item in data["records"]):
                    return False
                data["records"].append({"seq": data["next_seq"], "at": now, "category": TRANSITION,
                                        "from_key": old_key, "from_author": old_author,
                                        "to_key": new_key, "to_author": new_author})
                data["next_seq"] += 1
                data["records"] = data["records"][-self.limits.audit_retention:]
                write_private(directory, AUDIT_NAME, _encode(data), replace=True)
                return True
            finally:
                os.close(lock)

    def audit_records(self):
        with open_directory(self.directory) as directory:
            return list(self._audit_read(directory)["records"])

    # ---- admission -----------------------------------------------------------

    def _require_claim(self, claim_check, configured_concurrency):
        """Defer (no write, no audit) unless the controller claim check passes, then refuse a
        concurrency limit that differs from the configured concurrency. A missing check or a
        missing configured concurrency fails closed."""
        check = claim_check if claim_check is not None else self._claim_check
        if not callable(check):
            raise NominationDeferred
        try:
            held = check()
        except Exception:
            raise NominationDeferred from None
        if held is False:
            raise NominationDeferred
        self._require_claim_binding(held)
        # Remediation C, C1: the shared pause is a barrier at ADMISSION and queue promotion. The state comes
        # from the claim check itself (the store imports no claim module). A claim the check returns without
        # a verified pause state cannot prove there is none, so it is treated as paused (fail closed).
        if isinstance(held, dict) or hasattr(held, "state_root"):
            if getattr(held, "shared_pause", "unverified") is not None:
                raise NominationPaused
        configured = (configured_concurrency if configured_concurrency is not None
                      else self._configured_concurrency)
        if type(configured) is not int or configured != self.limits.concurrency:
            raise NominationStoreError("nomination concurrency limit does not match the configured concurrency")

    def verify_claim_binding(self, held):
        """Strict binding check for a caller that holds a claim and is about to act on THIS store (remediation
        C, C4: the effect checkpoint, at every boundary). Raises NominationClaimMismatch unless `held` is a
        verified claim (it carries the state root) built for this store's root and target. Unlike the
        admission check, a result that carries no claim is refused too: an effect is never begun, confirmed or
        closed on the strength of a claim for something else."""
        if not (isinstance(held, dict) and hasattr(held, "state_root")):
            raise NominationClaimMismatch
        self._require_claim_binding(held)

    def _require_claim_binding(self, held):
        """The claim the check proved must be built for THIS store: its state root is this store's root and
        its record names this store's target (remediation B, G5). A result that carries a claim (a record)
        is judged here; a store with no target refuses it (fail closed: it cannot compare). A result that
        carries no claim at all (None, True: the store-level test double, never what `job` passes) is not a
        claim and is left to the caller's check, as before; see the 08-REMEDIATION-B limitation."""
        claimed = isinstance(held, dict) or hasattr(held, "state_root")
        if not claimed:
            return
        if self._claim_target is None:
            raise NominationClaimMismatch  # a verified claim cannot be compared with an unknown target
        root = getattr(held, "state_root", None)
        if not (isinstance(held, dict) and isinstance(root, str) and root
                and os.path.realpath(root) == os.path.realpath(self.directory.parent)
                and held.get("repository_id") == self._claim_target["repository_id"]
                and held.get("repository") == self._claim_target["repository"]):
            raise NominationClaimMismatch

    def admit(self, nomination, *, creation_lock, active_jobs, capacity, claim_check=None,
              configured_concurrency=None, action=None):
        """Decide one authorized request while the caller holds the creation lock.

        First the controller claim (plan 08-04): without a passing claim check the
        request is deferred and nothing is written; a Limits concurrency that differs
        from the configured concurrency is refused. Then the fixed order: window,
        duplicate lookup, active-job check, capacity, ceiling, then one atomic write.
        IGNORED_DUPLICATE for an active job is decided before capacity is consulted,
        so no holds call occurs on it. Returns ADMITTED, QUEUED or IGNORED_DUPLICATE;
        refusals raise NominationRefused after one audit record.

        The claim check runs again immediately before each of the two writes, so a shared
        pause or a lost claim that appeared after the first check writes nothing. This is a
        recheck only: a pause recorded between it and the atomic replace is not seen here
        (the effect checkpoint still refuses effects).

        `action` (the intake action id) is written with an admitted-unpublished record and nowhere else.
        """
        self._require_claim(claim_check, configured_concurrency)
        self._require_genesis()
        self._require_lock(creation_lock)
        _action_field(action)  # an invalid id is refused before anything is written
        now = self._now()
        self._check_window(nomination, now)
        with open_directory(self.directory) as directory:
            entries = self._maintain(directory, self._sweep(directory, self._entries(directory), now), now)
            if nomination.key in entries:
                return IGNORED_DUPLICATE
            same_issue = any(e["repository_id"] == nomination.repository_id and e["issue"] == nomination.issue
                             and e["disposition"] in NON_FINAL for e in entries.values())
            if same_issue or active_jobs(nomination.issue):
                self._require_claim(claim_check, configured_concurrency)
                self._write_new(directory, entries, nomination, IGNORED_DUPLICATE)
                return IGNORED_DUPLICATE
            full = (self._queue_behind_waiting and any(e["disposition"] == QUEUED for e in entries.values())
                    or capacity())
            if type(full) is not bool:
                raise NominationStoreError("capacity answer must be a boolean")
            self._require_claim(claim_check, configured_concurrency)
            self._write_new(directory, entries, nomination, QUEUED if full else ADMITTED_UNPUBLISHED,
                            action=None if full else action)
            return QUEUED if full else ADMITTED

    def bind_job(self, key, job_id, *, creation_lock):
        """Record the job id on the admitted-unpublished record before staging."""
        self._require_genesis()
        self._require_lock(creation_lock)
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
            raise NominationStoreError("job id is invalid")
        with open_directory(self.directory) as directory:
            record = self.read_record(key)
            if record is None or record["disposition"] != ADMITTED_UNPUBLISHED or record["job_id"] is not None:
                raise NominationStoreError("nomination record cannot be bound to a job")
            self._write(directory, {**record, "job_id": job_id})

    def mark_published(self, key, *, creation_lock):
        self._require_genesis()
        self._require_lock(creation_lock)
        with open_directory(self.directory) as directory:
            record = self.read_record(key)
            if record is None or record["disposition"] != ADMITTED_UNPUBLISHED or record["job_id"] is None:
                raise NominationStoreError("nomination record cannot be marked published")
            self._write(directory, {**record, "disposition": ADMITTED})

    def mark_terminal(self, key, *, creation_lock):
        """Start retention: the record's request reached a terminal outcome (for an
        ADMITTED record, its job is terminal). Retention runs from this moment."""
        self._require_genesis()
        self._require_lock(creation_lock)
        with open_directory(self.directory) as directory:
            record = self.read_record(key)
            if (record is None or record["tombstone"] or record["disposition"] in NON_FINAL
                    or record["terminal_at"] is not None):
                raise NominationStoreError("nomination record cannot be marked terminal")
            self._write(directory, {**record, "terminal_at": self._now()})

    def mark_job_terminal(self, job_id, *, creation_lock, issue=None, unknown=False):
        """Start retention for every record of one terminal job (its admitted record and any resume
        records). Non-final and already-marked records are left alone; returns the number marked. The caller
        has confirmed that the job is terminal. With `issue`, only that issue's records: two checkouts can
        reuse a job id.

        With `unknown` the job was abandoned without a readable record of it: its admitted-unpublished and
        admitted records become abandoned-unknown, never closed or published."""
        self._require_genesis()
        self._require_lock(creation_lock)
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
            raise NominationStoreError("job id is invalid")
        now = self._now()
        marked = 0
        wanted = (ADMITTED, RESUME, ADMITTED_UNPUBLISHED) if unknown else (ADMITTED, RESUME)
        with open_directory(self.directory) as directory:
            for record in self._entries(directory).values():
                if (record["job_id"] == job_id and not record["tombstone"] and record["terminal_at"] is None
                        and (issue is None or record["issue"] == issue) and record["disposition"] in wanted):
                    disposition = ABANDONED_UNKNOWN if unknown and record["disposition"] != RESUME \
                        else record["disposition"]
                    self._write(directory, {**record, "disposition": disposition, "terminal_at": now})
                    marked += 1
        return marked

    def admit_resume(self, nomination, *, creation_lock):
        """Record a RESUME entry. Only RESUME kinds may use the reserved headroom."""
        self._require_genesis()
        self._require_lock(creation_lock)
        now = self._now()
        self._check_window(nomination, now)
        with open_directory(self.directory) as directory:
            entries = self._maintain(directory, self._entries(directory), now)
            if nomination.key in entries:
                return IGNORED_DUPLICATE
            self._write_new(directory, entries, nomination, RESUME, resume=True)
            return RESUME

    def now(self):
        return self._now()

    def check_resume(self, nomination, *, creation_lock):
        """Refuse BEFORE a transition intent is written: outside the admission window,
        a consumed identity (any entry already holds this key) or no headroom left.
        Writes nothing except the bounded audit of a refusal."""
        self._require_genesis()
        self._require_lock(creation_lock)
        now = self._now()
        self._check_window(nomination, now)
        with open_directory(self.directory) as directory:
            entries = self._maintain(directory, self._entries(directory), now)
            if nomination.key in entries:
                raise NominationConsumed("nomination identity is already consumed")
            if len(entries) >= self.limits.tombstone_ceiling:
                self._refuse("tombstone ceiling")

    def record_resume(self, nomination, job_id, *, creation_lock):
        """Idempotently record a RESUME entry attached to a paused job (the apply step
        of the authority transition). The window was judged by check_resume when the
        transition began, so a roll-forward after a crash does not re-judge it. An
        existing entry that is not exactly this RESUME entry is a conflict."""
        self._require_genesis()
        self._require_lock(creation_lock)
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
            raise NominationStoreError("job id is invalid")
        with open_directory(self.directory) as directory:
            entries = self._entries(directory)
            existing = entries.get(nomination.key)
            if existing is not None:
                if (existing["disposition"] == RESUME and existing["job_id"] == job_id
                        and existing["digest"] == nomination.digest and not existing["tombstone"]):
                    return existing
                raise NominationStoreError("nomination record conflicts with the transition")
            return self._write_new(directory, entries, nomination, RESUME, resume=True, job_id=job_id)

    # ---- queued nominations: the claim-holder wake-up pass (plan 08-08) ---------

    def queued(self):
        """The QUEUED full records, oldest first by durable sequence, then comment id. Read only: it
        creates nothing and promotes nothing."""
        found = [record for record in self.entries().values()
                 if not record["tombstone"] and record["disposition"] == QUEUED]
        return sorted(found, key=lambda record: (record["seq"], record["comment_id"]))

    def promote_queued(self, nomination, *, creation_lock, active_jobs, capacity, claim_check=None,
                       configured_concurrency=None, action=None):
        """Promote ONE QUEUED record to admitted-unpublished while the caller holds the creation lock.

        Only the claim-holder pass can call this successfully: the nomination must carry a pass token whose
        nonce the queue module registered in this module's persisting context (register_pass_nonce); a
        legacy or direct call carries no token and is refused before anything is read or written. The claim,
        genesis and lock checks are the same as admit's. No admission window applies (the window is judged at
        receipt, not at queue time). Returns ADMITTED (the record is now admitted-unpublished and the caller
        goes on to bind and publish), QUEUED (capacity is still full: the record is unchanged and unconsumed)
        or IGNORED_DUPLICATE (the issue gained an active job meanwhile: the record is consumed).

        As in admit, the claim check runs again immediately before each of the two writes. This is a recheck
        only: a pause recorded between it and the atomic replace is not seen here (the effect checkpoint
        still refuses effects)."""
        if not _pass_token_valid(getattr(nomination, "pass_token", None), getattr(nomination, "key", None)):
            raise NominationStoreError("nomination pass token is not valid")
        self._require_claim(claim_check, configured_concurrency)
        self._require_genesis()
        self._require_lock(creation_lock)
        admitted = _action_field(action)  # written with the promotion (see admit)
        now = self._now()
        with open_directory(self.directory) as directory:
            record = self._sweep(directory, self._entries(directory), now).get(nomination.key)
            if (record is None or record["tombstone"] or record["disposition"] != QUEUED
                    or record["digest"] != nomination.digest):
                raise NominationStoreError("nomination record is not queued")
            if active_jobs(record["issue"]):
                self._require_claim(claim_check, configured_concurrency)
                self._write(directory, {**record, "disposition": IGNORED_DUPLICATE, "terminal_at": now})
                return IGNORED_DUPLICATE
            full = capacity()
            if type(full) is not bool:
                raise NominationStoreError("capacity answer must be a boolean")
            if full:
                return QUEUED
            self._require_claim(claim_check, configured_concurrency)
            self._write(directory, {**record, "disposition": ADMITTED_UNPUBLISHED, **admitted})
            return ADMITTED

    def mark_invalid(self, key, *, creation_lock):
        """A QUEUED record failed re-validation at admission: it becomes INVALID and consumed (its comment
        id is never admitted; only a fresh comment can ask again). Retention starts now."""
        self._require_genesis()
        self._require_lock(creation_lock)
        with open_directory(self.directory) as directory:
            record = self.read_record(key)
            if record is None or record["tombstone"] or record["disposition"] != QUEUED:
                raise NominationStoreError("nomination record cannot be marked invalid")
            self._write(directory, {**record, "disposition": INVALID, "terminal_at": self._now()})

    def audit_long_wait(self, key):
        """Record ONE long-wait entry for a queued nomination: the fixed category and the nomination key
        only. Idempotent while an entry for the key is still inside the bounded audit window (the audit
        store drops its oldest entries beyond the retention, so a later pass may write it again)."""
        self._require_genesis()
        if not (isinstance(key, str) and KEY.fullmatch(key)):
            raise ValueError("long-wait key is invalid")
        now = self._now()
        with open_directory(self.directory) as directory:
            lock = os.open(AUDIT_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                data = self._audit_read(directory)
                if any(item["category"] == LONG_WAIT and item["key"] == key for item in data["records"]):
                    return False
                data["records"].append({"seq": data["next_seq"], "at": now, "category": LONG_WAIT, "key": key})
                data["next_seq"] += 1
                data["records"] = data["records"][-self.limits.audit_retention:]
                write_private(directory, AUDIT_NAME, _encode(data), replace=True)
                return True
            finally:
                os.close(lock)

    # ---- expiry, pruning and reconcile ---------------------------------------

    def _sweep(self, directory, entries, now):
        """Start retention for records whose job is confirmed finished but were never marked (a mark missed by
        `job`). Anything that cannot be read or does not match is skipped: retention starts late, never early."""
        for key, record in list(entries.items()):
            if (record["tombstone"] or record["terminal_at"] is not None or record["job_id"] is None
                    or record["disposition"] not in (ADMITTED, RESUME) or not self._job_finished(record, entries)):
                continue
            entries[key] = {**record, "terminal_at": now}
            self._write(directory, entries[key])
        return entries

    def _job_finished(self, record, entries):
        """True only when job.json (confirmed durable: read_durable_job) has this record's job
        id and issue, a terminal stage and a consistent marker: an ADMITTED record's own key and digest; for a
        RESUME record a marker that names a record of the same job. A cancellation must be acknowledged."""
        try:
            job = read_durable_job(self.jobs_dir, record["job_id"])
            marker = job["nomination"]
            original = record if record["disposition"] == ADMITTED else entries.get(marker["key"])
            if not (job["id"] == record["job_id"] and job["issue"] == record["issue"]
                    and job["stage"] in TERMINAL_STAGES and original is not None
                    and original["job_id"] == record["job_id"]
                    and marker == {"key": original["key"], "digest": original["digest"]}):
                return False
            return job["stage"] != "cancelled" or publication(self.jobs_dir, job)["effect"] == "cancelled"
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            return False

    def _maintain(self, directory, entries, now):
        """Expire terminal full records into minimal tombstones after retention,
        then prune tombstones strictly older than window plus margin (measured
        from comment creation time). Runs before counting and never to make room
        for new work; a non-final entry has no terminal time and is never touched."""
        for key, record in list(entries.items()):
            if record["tombstone"] or record["terminal_at"] is None:
                continue
            if now - record["terminal_at"] > self.limits.retention_seconds:
                tombstone = {name: record[name] for name in TOMBSTONE_KEYS}
                tombstone["tombstone"] = True
                self._write(directory, tombstone)
                entries[key] = tombstone
        horizon = self.limits.window_seconds + self.limits.skew_margin_seconds
        pruned = False
        for key, record in list(entries.items()):
            if record["tombstone"] and now - record["created_at"] > horizon:
                os.unlink(_record_name(record["repository_id"], record["issue"], record["comment_id"]),
                          dir_fd=directory)
                del entries[key]
                pruned = True
        if pruned:
            os.fsync(directory)
        return entries

    def maintain(self, *, creation_lock):
        self._require_genesis()
        self._require_lock(creation_lock)
        with open_directory(self.directory) as directory:
            return self._maintain(directory, self._entries(directory), self._now())

    def _job_marker_matches(self, record, jobs_dir):
        """True when the job directory exists with a matching marker; False when it
        is absent. A present but unreadable or non-matching job fails closed.

        `jobs_dir` is the jobs directory of the checkout that bound the record. The directory and job.json are
        read with NO symlink following, as a regular file, within a size bound
        (remediation B, W-B): a symlinked job directory or job.json, a non-regular file and an oversized file
        are all untrustworthy and refuse (a marker elsewhere cannot publish this record)."""
        job_id = record["job_id"]
        if job_id is None:
            return False
        looked = False
        try:
            with open_directory(jobs_dir) as jobs:
                try:
                    folder = os.open(job_id, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=jobs)
                except FileNotFoundError:
                    return False
                looked = True
                try:
                    content = read_regular(folder, "job.json", MAX_JOB_BYTES)
                finally:
                    os.close(folder)
            job = json.loads(content)
        except (OSError, ValueError, ValidationError) as exc:
            if not looked and isinstance(exc, FileNotFoundError):
                return False  # no jobs directory at all: no job
            raise NominationStoreError("job exists but its nomination marker is unreadable") from exc
        if not (isinstance(job, dict) and job.get("id") == job_id
                and job.get("nomination") == {"key": record["key"], "digest": record["digest"]}):
            raise NominationStoreError("job exists but its nomination marker does not match")
        return True

    def reconcile(self, *, creation_lock, issue=None, action=None):
        """Run on store open under the creation-lock proof. Removes orphan temporary
        files (not done in the constructor, which cannot prove no writer is active),
        then settles admitted-unpublished records (of one issue when `issue` is given): a
        matching job marker means published; no job directory means closed-unpublished
        (consumed). It never publishes and never creates a job.

        With `action` (intake recovery) it settles ONLY the record bound to that intake action and writes
        nothing else: no matching record leaves the store untouched.

        With `owner_jobs` (given at construction) a record that has a job id is judged in the jobs directory of
        the checkout that bound it, and is left unchanged when that directory is unknown: absence here says
        nothing about another checkout. A record with no job id is settled here: binding precedes any job."""
        self._require_genesis()
        self._require_lock(creation_lock)
        with open_directory(self.directory) as directory:
            if action is None:
                for name in os.listdir(directory):
                    if name.startswith(TEMPORARY_PREFIX):
                        try:
                            os.unlink(name, dir_fd=directory)
                        except FileNotFoundError:
                            pass
            entries = self._entries(directory)
            now = self._now()
            for record in list(entries.values()):
                if record["disposition"] != ADMITTED_UNPUBLISHED or issue is not None and record["issue"] != issue \
                        or action is not None and record.get(ACTION_KEY) != action:
                    continue
                jobs_dir = self.jobs_dir
                if self._owner_jobs is not None and record["job_id"] is not None:
                    jobs_dir = self._owner_jobs(record)
                    if jobs_dir is None:
                        continue  # unknown is never closed
                if self._job_marker_matches(record, jobs_dir):
                    updated = {**record, "disposition": ADMITTED}
                else:
                    updated = {**record, "disposition": CLOSED_UNPUBLISHED, "terminal_at": now}
                self._write(directory, updated)
                entries[record["key"]] = updated
            return entries if action is not None else self._maintain(directory, entries, now)


# ---- the pass token context: persists in sys.modules across job re-execution ----
# Only the claim-holder pass (the _nomination_queue module) registers a nonce, for the duration of one
# pass. The store accepts a promotion only from a nomination carrying a token with that nonce.

_PASS_NONCE = None


def register_pass_nonce(nonce):
    global _PASS_NONCE
    if not (isinstance(nonce, str) and len(nonce) >= 32):
        raise NominationStoreError("pass nonce is invalid")
    _PASS_NONCE = nonce


def clear_pass_nonce():
    global _PASS_NONCE
    _PASS_NONCE = None


def _pass_token_valid(token, key):
    nonce = getattr(token, "nonce", None)
    return (_PASS_NONCE is not None and isinstance(nonce, str) and isinstance(key, str)
            and hmac.compare_digest(nonce.encode(), _PASS_NONCE.encode()) and getattr(token, "key", None) == key)


# ---- gate context: persists in sys.modules across job re-execution ----------

_GATE = None


def configure_gate(store):
    global _GATE
    if not isinstance(store, NominationStore):
        raise NominationStoreError("a nomination store is required")
    _GATE = store


def gate_store():
    if _GATE is None:
        raise NominationStoreError("nomination gate is not configured")
    return _GATE


def reset_gate():
    global _GATE
    _GATE = None


# ---- the job.json marker -----------------------------------------------------


def nomination_binding(job):
    """Return None when the job carries no nomination marker (nomination-aware
    paths stay inactive, with zero store reads). A present marker must match its
    store record exactly or this fails closed."""
    if not isinstance(job, dict) or "nomination" not in job:
        return None
    marker = job["nomination"]
    if not (isinstance(marker, dict) and set(marker) == {"key", "digest"}
            and isinstance(marker["key"], str) and KEY.fullmatch(marker["key"])
            and isinstance(marker["digest"], str) and SHA256.fullmatch(marker["digest"])):
        raise NominationBindingError("malformed marker")
    try:
        store = gate_store()
    except NominationStoreError:
        raise NominationBindingError("store unavailable") from None
    try:
        record = store.read_record(marker["key"])
    except NominationStoreError:
        raise NominationBindingError("record unreadable") from None
    if record is None:
        raise NominationBindingError("record unavailable")
    if record["job_id"] != job.get("id"):
        raise NominationBindingError("job mismatch")
    if record["digest"] != marker["digest"]:
        raise NominationBindingError("digest mismatch")
    return {"key": marker["key"], "digest": marker["digest"], "disposition": record["disposition"]}
