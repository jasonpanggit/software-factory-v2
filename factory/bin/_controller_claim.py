"""Target-wide local controller ownership claim (AC-306, DR-05, DR-08; plan 08-04).

One ownership record, keyed on the configured TARGET repository and not on any run
path, decides which single controller on this host may claim work or start
protected effects of nomination-bound jobs. The record lives under
`<state root>/controller/` (the state root is the account's safety-state
directory, `_safety_state.state_directory()`; no production code builds this
module today) beside a lock file that the holder keeps open for the life of the
claim.

A failure that cannot be recorded leaves a BARRIER. A shared report creates its
own `shared-report-<random>.pending` file there before it writes the pause
record and removes it only after that write succeeded; while any such file
exists every reader treats the shared pause as unreadable. When even that file
cannot be made, the directory is made inaccessible (mode 0), which every reader
refuses too. A job-local failure that can neither pause the job nor read it back
as paused leaves the same barrier. No command clears a barrier. Limits: when
neither the file nor the mode change can be made, or there is no claim directory
yet, only the job pauses that succeeded hold; deleting `shared-pause.json` or a
pending file by hand, or restoring the directory's mode by hand, removes that
barrier.

Scope, stated plainly: this is LOCAL SAME-HOST EXCLUSION ONLY. An advisory flock
on a local file excludes another process on this machine that opens the same
file. It says nothing about a second host (U-01), it is not a fence of any
external effect, and no fence or second-host mechanism is selected (DR-06 is
UNRESOLVED). Complete HOST-02 stays unmet in v0.3.

Contract:
- The first record is created only by the explicit `initialize` action. An absent,
  unreadable, corrupt or other-target record is a REFUSAL; no reader, retry or
  `acquire` ever creates it (T-08-17).
- `acquire` takes a non-blocking exclusive lock and durably increments an epoch.
  Acquiring when a prior epoch exists is a TRANSFER and needs an `authorizer`
  argument that returns exactly True (plan 08-05 supplies the real one and plan
  08-07 uses it); otherwise it is refused with a fixed category.
- The held claim lives in this module's state (a normally imported module that
  persists in sys.modules; `with_job_intake` re-executes factory/bin/job on every
  call, so nothing is ever injected into `job`). `require_held()` verifies the
  claim against the record and the lock file every time; a forked child that
  merely inherited the descriptor does NOT hold the claim.

Import direction: this module ranks above the nomination authority and below the
fence module (tests/nomination_fixtures.py MODULE_RANKS). It imports no fence
module. The store ranks below it and cannot import it, so the claim is handed to
the store as a call argument (`claim_check=require_held`).

No network, environment, subprocess or wall clock: the clock is injected.
"""

import fcntl
import json
import os
import re
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path

from _nomination_authority import AuthorityError
from _nomination_store import JOB_ID, NominationBindingError, NominationStoreError
from _validation_state import GENESIS_ID, ValidationError, open_directory, read_regular, write_private

CLAIM_DIRECTORY = "controller"
RECORD_NAME = "claim.json"
LOCK_NAME = "claim.lock"
SHARED_PAUSE_NAME = "shared-pause.json"
SHARED_PAUSE_LOCK = "shared-pause.lock"
# One per report that has not (yet) recorded its pause: shared-report-<random>.pending (the barrier).
PENDING_PREFIX, PENDING_SUFFIX = "shared-report-", ".pending"
MAX_BYTES = 4096
CONTROLLER_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
RECORD_KEYS = frozenset({"version", "repository_id", "repository", "controller_id", "epoch", "acquired_at"})
# Optional genesis header (plan 08-06): written only when initialize is given the genesis id.
RECORD_OPTIONAL_KEYS = frozenset({"genesis_id"})
SHARED_PAUSE_KEYS = frozenset({"version", "kinds", "at", "jobs"})
# Set to a new random value on every report, so a repeated identical report still changes the record and a
# value never comes back after a clear. Optional: a record without it (no production writer exists) still pauses.
SHARED_PAUSE_OPTIONAL_KEYS = frozenset({"generation"})
GENERATION = re.compile(r"[a-f0-9]{32}")

# Failure scopes (DR-08, AC-309). The two sets are closed and disjoint; a kind in neither is refused as
# unclassified rather than guessed.
SHARED_KINDS = ("claim lost", "ownership record unreadable", "genesis lost", "state divergence",
                "repository-safety signal")
JOB_LOCAL_KINDS = ("check failed", "review failed", "build blocked", "action uncertain")
# The plan 08-02 pause-reason set is closed and has no failure-scope reason; this is the closest generic
# fail-closed label ("leave the job paused"). The real failure kind lives in the shared pause record or is
# known to the caller. Flagged in the 08-04 SUMMARY: a dedicated reason would need a change to
# _nomination_authority.py, which this plan does not list.
AUTHORITY_PAUSE_REASON = "transition conflict"

# Fixed categories a ClaimError can carry (nothing else, never free text).
CATEGORIES = ("not initialized", "already initialized", "record unreadable", "target mismatch", "contended",
              "transfer not authorized", "not held", "claim lost", "invalid argument", "unclassified",
              "unknown job", "recovery gate required")


class ClaimError(Exception):
    """The claim was refused or cannot be trusted; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "record unreadable"
        super().__init__(f"controller claim refused: {category}")
        self.category = category


def _int(value):
    return type(value) is int and value > 0


def _encode(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def _target(target):
    if not (isinstance(target, dict) and set(target) == {"repository_id", "repository"}
            and _int(target["repository_id"]) and isinstance(target["repository"], str)
            and target["repository"]):
        raise ClaimError("invalid argument")
    return {"repository_id": target["repository_id"], "repository": target["repository"]}


def _controller_id(controller_id):
    if not (isinstance(controller_id, str) and CONTROLLER_ID.fullmatch(controller_id)):
        raise ClaimError("invalid argument")
    return controller_id


def _valid_record(record):
    if not (isinstance(record, dict) and set(record) in (RECORD_KEYS, RECORD_KEYS | RECORD_OPTIONAL_KEYS)
            and record["version"] == 1
            and _int(record["repository_id"]) and isinstance(record["repository"], str) and record["repository"]
            and type(record["epoch"]) is int and record["epoch"] >= 0):
        return False
    if "genesis_id" in record and not (isinstance(record["genesis_id"], str)
                                       and GENESIS_ID.fullmatch(record["genesis_id"])):
        return False
    if record["epoch"] == 0:
        return record["controller_id"] is None and record["acquired_at"] is None
    return (isinstance(record["controller_id"], str) and CONTROLLER_ID.fullmatch(record["controller_id"])
            is not None and _int(record["acquired_at"]))


def _directory_path(state_root):
    return Path(os.path.abspath(state_root)) / CLAIM_DIRECTORY


def _read_record(directory, target):
    """The validated record for this target. Never creates anything."""
    try:
        record = json.loads(read_regular(directory, RECORD_NAME, MAX_BYTES, private=True))
    except FileNotFoundError:
        raise ClaimError("not initialized") from None
    except (OSError, ValueError, ValidationError):
        raise ClaimError("record unreadable") from None
    if not _valid_record(record):
        raise ClaimError("record unreadable")
    if record["repository_id"] != target["repository_id"] or record["repository"] != target["repository"]:
        raise ClaimError("target mismatch")
    return record


class _Directory:
    """Open the claim directory read-only for one operation (no creation)."""

    def __init__(self, state_root):
        self.state_root = state_root

    def __enter__(self):
        self._manager = open_directory(_directory_path(self.state_root))
        try:
            handle = self._manager.__enter__()
        except FileNotFoundError:
            raise ClaimError("not initialized") from None
        except (OSError, ValidationError):
            raise ClaimError("record unreadable") from None
        try:
            metadata = os.fstat(handle)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise ClaimError("record unreadable")
        except BaseException:
            self._manager.__exit__(None, None, None)
            raise
        return handle

    def __exit__(self, *exc):
        return self._manager.__exit__(*exc)


def genesis_reading(state_root, target):
    """Read-only family reading for the consistency check: the claim record's genesis header (None when
    the record is headerless). A missing claim directory or record is `present: False`; an unreadable or
    other-target record raises ClaimError. Creates and repairs nothing."""
    target = _target(target)
    try:
        with _Directory(state_root) as directory:
            record = _read_record(directory, target)
    except ClaimError as error:
        if error.category == "not initialized":
            return {"present": False, "records": []}
        raise
    return {"present": True, "records": [{"job": None, "genesis_id": record.get("genesis_id"), "compare": True}]}


def initialize(state_root, target, *, genesis_id=None):
    """Create the sole ownership record: epoch 0, no controller. Explicit action only.

    Refuses when a record already exists. Nothing else ever creates the record. A genesis id, when
    given, is carried as an optional header; without it the record has exactly its legacy shape."""
    target = _target(target)
    if genesis_id is not None and not (isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id)):
        raise ClaimError("invalid argument")
    directory_path = _directory_path(state_root)
    try:
        directory_path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        raise ClaimError("record unreadable") from None
    with _Directory(state_root) as directory:
        record = {"version": 1, "repository_id": target["repository_id"], "repository": target["repository"],
                  "controller_id": None, "epoch": 0, "acquired_at": None}
        if genesis_id is not None:
            record["genesis_id"] = genesis_id
        try:
            write_private(directory, RECORD_NAME, _encode(record), replace=False)
        except FileExistsError:
            raise ClaimError("already initialized") from None
        except (OSError, ValidationError):
            raise ClaimError("record unreadable") from None
        try:
            fd = os.open(LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        except OSError:
            raise ClaimError("record unreadable") from None
        os.close(fd)
    return record


# ---- the held claim: module state that survives job re-execution -------------

_HELD = None


def _release():
    global _HELD
    held, _HELD = _HELD, None
    if held is not None:
        try:
            os.close(held["fd"])  # closing the last descriptor releases the lock
        except OSError:
            pass


def reset_claim():
    """Release the held claim (test cleanup and orderly shutdown)."""
    _release()


def held_state_root():
    """The state root this process holds the claim for, or None. For fixtures."""
    held = _HELD
    return held["state_root"] if held is not None and held["pid"] == os.getpid() else None


def acquire(state_root, target, controller_id, *, clock, authorizer=None):
    """Take the claim: non-blocking exclusive lock, then a durable epoch increment.

    Refusals carry a fixed category: not initialized, record unreadable, target
    mismatch, contended (another holder on this host), transfer not authorized.
    Nothing is created or changed on a refusal (the lock is released again)."""
    global _HELD
    target = _target(target)
    controller_id = _controller_id(controller_id)
    if not callable(clock):
        raise ClaimError("invalid argument")
    now = clock()
    if not _int(now):
        raise ClaimError("invalid argument")
    with _Directory(state_root) as directory:
        _read_record(directory, target)  # refuse early on a missing, corrupt or other-target record
        try:
            fd = os.open(LOCK_NAME, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except OSError:
            raise ClaimError("record unreadable") from None  # never created here
        try:
            metadata = os.fstat(fd)
            if not (stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid()
                    and metadata.st_mode & 0o077 == 0):
                raise ClaimError("record unreadable")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ClaimError("contended") from None
            record = _read_record(directory, target)  # re-read under the lock
            if record["epoch"] > 0:
                # A prior epoch exists: this is a transfer and needs an authorizer.
                try:
                    authorized = callable(authorizer) and authorizer(dict(record), controller_id) is True
                except Exception:
                    authorized = False
                if not authorized:
                    raise ClaimError("transfer not authorized")
            new = {**record, "controller_id": controller_id, "epoch": record["epoch"] + 1, "acquired_at": now}
            try:
                write_private(directory, RECORD_NAME, _encode(new), replace=True)
            except (OSError, ValidationError):
                raise ClaimError("record unreadable") from None
        except BaseException:
            os.close(fd)
            raise
    _release()  # a stale claim of this process on another root (never the one just locked)
    # Remediation C, C3: the registration. It names the exact descriptor that took the lock and carries a marker
    # that belongs to its open file description (the file offset, which a lookalike open of the same lock
    # file, or a reused descriptor number, does not share). Nothing else ever reads or writes through this
    # descriptor, so the marker stays put for the life of the claim.
    token = (1 << 20) + secrets.randbits(40)
    try:
        os.lseek(fd, token, os.SEEK_SET)
    except OSError:
        os.close(fd)
        raise ClaimError("record unreadable") from None
    _HELD = {"pid": os.getpid(), "fd": fd, "state_root": os.path.abspath(state_root), "target": dict(target),
             "controller_id": controller_id, "epoch": new["epoch"], "identity": (metadata.st_dev, metadata.st_ino),
             "token": token}
    return dict(new)


def require_held():
    """Return the verified record when THIS process holds the claim, else raise ClaimError.

    Verified every time: the held state belongs to this pid (a forked child that only
    inherited the descriptor does not hold the claim), the ownership record is still
    present, readable, for this target, at the held epoch and controller, and the lock
    file is still the file whose descriptor is held. Anything else fails closed."""
    held = _HELD
    if held is None or held["pid"] != os.getpid():
        raise ClaimError("not held")
    try:
        with _Directory(held["state_root"]) as directory:
            record = _read_record(directory, held["target"])
            try:
                current = os.stat(LOCK_NAME, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                raise ClaimError("claim lost") from None  # the lock file was unlinked under the holder
            _verify_held_descriptor(held, directory, current)
            try:
                pause = None if _read_shared_barrier(directory) is None else "active"
            except ClaimError:
                pause = "unreadable"  # an unreadable pause record, or a pending report, is still a pause
    except FileNotFoundError:
        raise ClaimError("record unreadable") from None
    except OSError:
        raise ClaimError("record unreadable") from None
    if record["epoch"] != held["epoch"] or record["controller_id"] != held["controller_id"]:
        raise ClaimError("claim lost")
    return _VerifiedClaim(record, held["state_root"], pause)


class _VerifiedClaim(dict):
    """The record `require_held` verified, equal to the plain record, plus the state root the claim was
    verified for (remediation B, G5) and the shared-pause state read at verification (remediation C, C1:
    None, 'active' or 'unreadable'). The store compares the root and the record's target with its own
    binding, so a claim for another root or target never admits, and refuses admission and queue promotion
    while `shared_pause` is not None. Verification itself is NOT refused by a shared pause: recording an
    outcome that already happened, and the recovery gate, still need the claim."""

    def __init__(self, record, state_root, shared_pause=None):
        super().__init__(record)
        self.state_root = state_root
        self.shared_pause = shared_pause


def _verify_held_descriptor(held, directory, current):
    """The descriptor this process holds must still BE the claim lock file of this root (remediation B,
    G5): open, a regular file, still linked, the same device and inode as the lock file at the path (and as
    recorded at acquisition), and still carrying the advisory lock. A closed or reused descriptor, a lock
    file that was replaced or unlinked, and a released lock are all a lost claim."""
    try:
        descriptor = os.fstat(held["fd"])
    except OSError:
        raise ClaimError("claim lost") from None
    identity = (descriptor.st_dev, descriptor.st_ino)
    if not (stat.S_ISREG(descriptor.st_mode) and descriptor.st_nlink > 0 and stat.S_ISREG(current.st_mode)
            and identity == (current.st_dev, current.st_ino) == held["identity"]):
        raise ClaimError("claim lost")
    try:
        probe = os.open(LOCK_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except OSError:
        raise ClaimError("claim lost") from None
    try:
        if (os.fstat(probe).st_dev, os.fstat(probe).st_ino) != identity:
            raise ClaimError("claim lost")
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass  # somebody holds the lock; whether it is THIS descriptor is judged below
        except OSError:
            raise ClaimError("claim lost") from None
        else:
            raise ClaimError("claim lost")  # the probe could take it, so the held descriptor no longer holds it
    finally:
        os.close(probe)  # closing the probe also drops a lock it just took
    # Remediation C, C3: a refused probe only proves that SOME descriptor holds the lock (a competing descriptor
    # of the same file would do). Ask the registered descriptor itself: re-requesting the lock it owns changes
    # nothing and succeeds, while a descriptor that let go (or never held it) is refused when another one holds
    # it. The registered open file description must also be the one the claim was taken on.
    try:
        if os.lseek(held["fd"], 0, os.SEEK_CUR) != held["token"]:
            raise ClaimError("claim lost")  # not the descriptor that took the claim (closed and reused number)
        fcntl.flock(held["fd"], fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ClaimError("claim lost") from None
    except OSError:
        raise ClaimError("claim lost") from None


# ---- failure scopes, the shared pause and may_progress (DR-08, AC-309) --------


def classify(kind):
    """'shared' or 'job-local' for a declared failure kind. An unlisted kind is refused as
    unclassified: it is never guessed, pauses nothing and clears nothing."""
    if isinstance(kind, str) and kind in SHARED_KINDS:
        return "shared"
    if isinstance(kind, str) and kind in JOB_LOCAL_KINDS:
        return "job-local"
    raise ClaimError("unclassified")


def _valid_shared_pause(data):
    return (isinstance(data, dict)
            and set(data) in (SHARED_PAUSE_KEYS, SHARED_PAUSE_KEYS | SHARED_PAUSE_OPTIONAL_KEYS)
            and data["version"] == 1
            and ("generation" not in data or isinstance(data["generation"], str)
                 and GENERATION.fullmatch(data["generation"]) is not None)
            and isinstance(data["kinds"], list) and data["kinds"]
            and all(kind in SHARED_KINDS for kind in data["kinds"])
            and data["kinds"] == sorted(set(data["kinds"])) and _int(data["at"])
            and isinstance(data["jobs"], list) and data["jobs"] == sorted(set(data["jobs"]))
            and all(isinstance(job, str) and JOB_ID.fullmatch(job) for job in data["jobs"]))


def _read_shared_pause(directory):
    """The shared pause record, or None when there is none. An unreadable or invalid record is
    an error (the caller treats it as paused)."""
    try:
        data = json.loads(read_regular(directory, SHARED_PAUSE_NAME, MAX_BYTES, private=True))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, ValidationError):
        raise ClaimError("record unreadable") from None
    if not _valid_shared_pause(data):
        raise ClaimError("record unreadable")
    return data


def _read_shared_barrier(directory):
    """What every reader of the shared pause uses: a pending report file means a failure was not recorded, so
    the pause is unreadable; otherwise the pause record."""
    try:
        names = os.listdir(directory)
    except OSError:
        raise ClaimError("record unreadable") from None
    if any(name.startswith(PENDING_PREFIX) and name.endswith(PENDING_SUFFIX) for name in names):
        raise ClaimError("record unreadable")
    return _read_shared_pause(directory)


@contextmanager
def _barrier(state_root):
    """Open the claim directory and durably create this report's own pending file; yields (directory, name).
    The file stays unless the caller removes it. When it cannot be made, the directory is made inaccessible
    instead (a metadata change that works on a full disk; best effort) and ClaimError is raised."""
    opened = False
    try:
        with _Directory(state_root) as directory:
            opened = True
            name = f"{PENDING_PREFIX}{secrets.token_hex(16)}{PENDING_SUFFIX}"
            try:
                os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                                 dir_fd=directory))
                os.fsync(directory)
            except OSError:
                try:
                    os.fchmod(directory, 0)
                    os.fsync(directory)
                except OSError:
                    pass
                raise ClaimError("record unreadable") from None
            yield directory, name
    except (ClaimError, OSError):
        if not opened:  # the directory could not be opened: the same change by path, never through a link
            path = _directory_path(state_root)
            try:
                if stat.S_ISDIR(os.lstat(path).st_mode):
                    os.chmod(path, 0)
            except OSError:
                pass
        raise


def _pause_authority(authority, job):
    """Pause one job's authority (idempotent). Returns True when it is paused afterwards."""
    for _ in range(2):  # one retry when a concurrent writer moved the revision
        try:
            state = authority.load(job)
            if state is None:
                return False
            if not state["paused"]:
                authority.pause(job, AUTHORITY_PAUSE_REASON, revision=state["revision"])
            return True
        except AuthorityError as error:
            if error.category != "stale revision":
                return False
        except (NominationBindingError, NominationStoreError):
            return False
    return False


def _reads_paused(authority, job):
    try:
        state = authority.load(job)
    except (AuthorityError, NominationBindingError, NominationStoreError):
        return False
    return state is not None and state["paused"]


def shared_pause_state(state_root):
    """Read-only: None when no shared pause is recorded, 'active' when one is, 'unreadable' when it cannot be
    read (an unreadable record, or a pending report, is still a pause: fail closed). Used by the effect
    checkpoint (F4)."""
    try:
        with _Directory(state_root) as directory:
            return None if _read_shared_barrier(directory) is None else "active"
    except ClaimError:
        return "unreadable"


def shared_pause_record(state_root):
    """Read-only: the shared pause record as the STRICT reader validates it, None when there is none, or
    'unreadable' when it cannot be read or does not validate, or a report is pending (remediation C, C2: the
    recovery gate reads the record with the same validator as every other reader, never with a looser one of
    its own)."""
    try:
        with _Directory(state_root) as directory:
            return _read_shared_barrier(directory)
    except ClaimError:
        return "unreadable"


def clear_shared_pause(state_root, may_clear):
    """Clear the shared pause record under `shared-pause.lock`, the lock every report holds while it merges
    (remediation C, C2). Under the lock the record is read with the strict validator, `may_clear(record)` is
    asked about THAT fresh record, and only then is it unlinked, so a report that added a kind after the
    caller's own earlier read cannot be erased. A record that is unreadable or does not validate is never
    cleared, and nothing is cleared while a report is pending. A pending file is never removed here.
    Returns True when no record exists afterwards (a missing record counts), False otherwise."""
    try:
        with _Directory(state_root) as directory:
            try:
                lock = os.open(SHARED_PAUSE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            except OSError:
                return False
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    record = _read_shared_barrier(directory)
                except ClaimError:
                    return False  # malformed or a report pending: not clearable (fail closed)
                if record is None:
                    return True
                try:
                    allowed = may_clear(dict(record)) is True
                except Exception:
                    allowed = False
                if not allowed:
                    return False
                try:
                    os.unlink(SHARED_PAUSE_NAME, dir_fd=directory)
                except FileNotFoundError:
                    return True
                os.fsync(directory)
                return True
            except OSError:
                return False
            finally:
                os.close(lock)
    except ClaimError:
        return False


def report_failure(state_root, kind, *, authority, store, clock, job_id=None):
    """Classify a failure and pause by scope.

    job-local: pauses ONLY the named active job's authority. shared: writes the shared pause
    record first (so a crash part-way still fails closed), then pauses the authority of EVERY
    active nomination-bound job (store.active_bound_jobs). A shared failure needs no claim: the
    claim itself may be what was lost. An authority that cannot be paused (unreadable, a
    transition pending) is listed as unreachable; may_progress is already False for it.
    An unlisted kind is refused as unclassified before anything is touched.

    The shared pause record is updated under a lock and MERGED (concurrent reports never overwrite each
    other's kinds), every report gives it a new `generation`, and it is written even when the active jobs cannot
    be enumerated (remediation A, F4): the enumeration failure is reported after the pause exists.

    A report that cannot be recorded leaves a barrier (see the module docstring): a shared report before its
    record is written, a job-local report when the jobs cannot be listed or the named job neither pauses nor
    reads back as paused; both raise 'record unreadable'. An unknown job id writes nothing."""
    scope = classify(kind)
    if not callable(clock) or (scope == "job-local") != (job_id is not None):
        raise ClaimError("invalid argument")
    enumeration_error = None
    try:
        active = {job["id"]: job for job in store.active_bound_jobs()}
    except Exception:
        # Any failure to enumerate (a store error, a filesystem error such as a lost or unreadable state
        # directory, a validation error) is categorized and reported AFTER the pause record is written
        # (remediation C, C1): an uncaught error here would have skipped the record entirely.
        active, enumeration_error = {}, ClaimError("record unreadable")
    if scope == "job-local":
        if enumeration_error is not None:
            with _barrier(state_root):
                pass
            raise enumeration_error
        if not (isinstance(job_id, str) and job_id in active):
            raise ClaimError("unknown job")
        targets = [active[job_id]]
    else:
        targets = [active[name] for name in sorted(active)]
    record_error = None
    if scope == "shared":
        try:
            with _barrier(state_root) as (directory, pending):  # before the lock and the record
                try:
                    lock = os.open(SHARED_PAUSE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600,
                                   dir_fd=directory)
                except OSError:
                    raise ClaimError("record unreadable") from None
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    try:
                        existing = _read_shared_pause(directory)
                    except ClaimError:
                        existing = None  # an invalid record is replaced by a valid one: still paused
                    try:
                        now = clock()  # inside the barrier: a failing clock still leaves it
                    except Exception:
                        now = None
                    if not _int(now):
                        raise ClaimError("record unreadable")
                    record = {"version": 1, "at": existing["at"] if existing else now,
                              "kinds": sorted({*(existing["kinds"] if existing else ()), kind}),
                              "jobs": sorted({*(existing["jobs"] if existing else ()), *active}),
                              "generation": secrets.token_hex(16)}
                    try:
                        write_private(directory, SHARED_PAUSE_NAME, _encode(record), replace=True)
                    except (OSError, ValidationError):
                        raise ClaimError("record unreadable") from None
                    os.unlink(pending, dir_fd=directory)  # recorded: only this report's own file
                    os.fsync(directory)
                finally:
                    os.close(lock)
        except ClaimError as error:
            record_error = error  # still pause every job below, then report the failure
        except OSError:
            record_error = ClaimError("record unreadable")
    paused, unreachable = [], []
    try:
        for job in targets:
            (paused if _pause_authority(authority, job) else unreachable).append(job["id"])
        unconfirmed = scope == "job-local" and unreachable and not _reads_paused(authority, targets[0])
    except Exception:
        if scope != "job-local":
            raise  # the shared record or its pending file already blocks progress
        unconfirmed = True
    if unconfirmed:
        # may_progress being False now is not enough: the same transient fault can block both the pause and
        # the read, and the unpaused job would resume when it clears.
        with _barrier(state_root):
            pass
        raise ClaimError("record unreadable")
    if record_error is not None:
        raise record_error
    if enumeration_error is not None:
        raise enumeration_error
    return {"scope": scope, "kind": kind, "paused": paused, "unreachable": unreachable}


def may_progress(state_root, job, *, authority):
    """May this job progress? A job without the nomination marker is unaffected (True, no reads).
    A nomination-bound job may progress only when no shared pause record exists, its authority is
    readable and it is not paused. Anything unreadable fails closed (False)."""
    if not isinstance(job, dict) or "nomination" not in job:
        return True
    try:
        with _Directory(state_root) as directory:
            if _read_shared_barrier(directory) is not None:
                return False
        state = authority.load(job)
        return state is not None and not state["paused"]
    except (ClaimError, AuthorityError, NominationBindingError, NominationStoreError):
        return False


def request_resume(state_root, job_id=None):
    """A resume request after a failure pause. Refused by default and always, here: the recovery
    gate of plan 08-07 supplies the only clearance. Nothing is read, written or cleared."""
    raise ClaimError("recovery gate required")
