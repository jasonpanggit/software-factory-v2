"""Target-wide local controller ownership claim (AC-306, DR-05, DR-08; plan 08-04).

One ownership record, keyed on the configured TARGET repository and not on any run
path, decides which single controller on this host may claim work or start
protected effects of nomination-bound jobs. The record lives under
`<state root>/controller/` (the state root is the account's safety-state
directory, `_safety_state.state_directory()`; the session commands of `job` and the
runner's lease in `_nominated_runner` build this module) beside a lock file that the
holder keeps open for the life of the claim. The state root also keeps the retired
job identities under `retired/`.

A failure that cannot be recorded leaves a BARRIER. A shared report creates its
own `shared-report-<random>.pending` file there before it writes the pause
record and removes it only after that write succeeded; while any such file
exists every reader treats the shared pause as unreadable. When even that file
cannot be made, the directory is made inaccessible (mode 0), which every reader
refuses too. A job-local failure that can neither pause the job nor read it back
as paused leaves the same barrier. A takeover and the pause-exempt commands turn a
mode-0 directory into the marker file `controller.barrier` beside it
(`convert_barrier`), which every reader refuses too and which removes nothing.
A barrier now has a clear: only `clear_barrier`, on an exact yes, removes one
(`job clear-pause`, on an approval). One `flock` on the state root directory keeps
reports, conversion and clear apart: a report holds it shared from before it lists
the jobs until it returns, a clear needs it exclusively, and a report that cannot
take it leaves the mode-0 barrier. `clear_shared_pause` (the recovery gate,
which no command runs) does not take that lock: whoever connects it must add
the lock first. Limits: when neither the file nor the mode change can be made,
or there is no claim directory yet, only the job pauses that succeeded hold;
deleting `shared-pause.json`, a pending file or the marker by hand, or
restoring the directory's mode by hand, removes that barrier.

A CONTROLLER SESSION (Phase 11, D-01) is a lasting claim held by a token across many processes. The same
record carries it: `controller_id` is the SHA-256 digest of the token (the only stored form), with `checkout`,
`released_at` and `pins`. Every command also holds `claim.lock` for its whole run (`command_lock`); a factory
command it starts proves it belongs with a per-command nonce and holds `children.lock` shared, so no lock
descriptor is passed to any process. Nothing here is released or moved because time passed.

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
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from _nomination_authority import WITNESS_DIRECTORY, AuthorityError, record_witness, witness_present
from _nomination_store import JOB_ID, NominationBindingError, NominationStoreError
from _validation_state import (GENESIS_ID, ValidationError, open_directory, read_regular, read_run,
                               write_private)

CLAIM_DIRECTORY = "controller"
RECORD_NAME = "claim.json"
LOCK_NAME = "claim.lock"
SHARED_PAUSE_NAME = "shared-pause.json"
SHARED_PAUSE_LOCK = "shared-pause.lock"
# One per report that has not (yet) recorded its pause: shared-report-<random>.pending (the barrier).
PENDING_PREFIX, PENDING_SUFFIX = "shared-report-", ".pending"
# The converted form of a mode-0 barrier, in the state root beside the claim directory.
BARRIER_MARKER = "controller.barrier"
MAX_BYTES = 4096
CONTROLLER_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
RECORD_KEYS = frozenset({"version", "repository_id", "repository", "controller_id", "epoch", "acquired_at"})
# Optional genesis header (plan 08-06): written only when initialize is given the genesis id.
RECORD_OPTIONAL_KEYS = frozenset({"genesis_id"})
# The session fields (D-01): all three or none, on either shape above.
SESSION_KEYS = frozenset({"checkout", "released_at", "pins"})
CHECKOUT_LIMIT = 1024
CHILDREN_LOCK = "children.lock"
NONCE_NAME = "command.nonce"
TAKEOVER_RUN_NAME = "takeover-run.json"
CLAIM_WITNESS = "claim"
DIGEST = re.compile(r"[a-f0-9]{64}")
STARTED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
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
              "unknown job", "recovery gate required", "not holder", "released", "checkout mismatch",
              "code changed", "shared pause")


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


def _digest_text(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def _checkout_text(value):
    return isinstance(value, str) and len(value) <= CHECKOUT_LIMIT and os.path.isabs(value)


def _valid_record(record):
    if not isinstance(record, dict):
        return False
    keys = set(record)
    if keys >= SESSION_KEYS:
        if not (_checkout_text(record["checkout"]) and _digest_text(record["pins"])
                and (record["released_at"] is None or _int(record["released_at"]))):
            return False
        keys -= SESSION_KEYS
    if not (keys in (RECORD_KEYS, RECORD_KEYS | RECORD_OPTIONAL_KEYS)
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


# ---- the controller session (D-01) --------------------------------------------


def new_token():
    """A new session token. Only its digest is ever stored."""
    return secrets.token_hex(32)


def session_digest(token):
    """The stored form of a token; anything but 64 lowercase hex characters is refused."""
    if not _digest_text(token):
        raise ClaimError("invalid argument")
    return hashlib.sha256(token.encode()).hexdigest()


def code_digest(directory):
    """What "pinned code" means (proposal Q4): one digest over the names and contents of the source files
    directly in `directory` (regular, not dot-named, `.py` or without a suffix)."""
    entries = []
    try:
        with os.scandir(directory) as found:
            for entry in found:
                if (entry.name.startswith(".") or os.path.splitext(entry.name)[1] not in (".py", "")
                        or not entry.is_file(follow_symlinks=False)):
                    continue
                entries.append([entry.name, hashlib.sha256(Path(entry.path).read_bytes()).hexdigest()])
    except OSError:
        raise ClaimError("record unreadable") from None
    return hashlib.sha256(json.dumps(sorted(entries)).encode()).hexdigest()


def claim_recorded(state_root):
    """False only when the ownership record was never created: no witness and no file. Anything that cannot
    be ruled out counts as recorded, so the check that follows refuses it."""
    try:
        if witness_present(state_root, CLAIM_WITNESS):
            return True
        os.lstat(_directory_path(state_root) / RECORD_NAME)
    except FileNotFoundError:
        return False
    except OSError:
        pass
    return True


def create_session_record(state_root, target, *, genesis_id):
    """Create the ownership record and the files a session needs, once. The witness is made durable first, so a
    record that is later lost is refused here and never created again (HOST-05)."""
    target = _target(target)
    if not (isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id)):
        raise ClaimError("invalid argument")
    try:
        if (witness_present(state_root, CLAIM_WITNESS)
                and not os.path.lexists(_directory_path(state_root) / RECORD_NAME)):
            raise ClaimError("record unreadable")
        record_witness(state_root, CLAIM_WITNESS)
    except OSError:
        raise ClaimError("record unreadable") from None
    record = initialize(state_root, target, genesis_id=genesis_id)
    with _Directory(state_root) as directory:
        try:
            os.close(os.open(CHILDREN_LOCK, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                             dir_fd=directory))
            write_private(directory, TAKEOVER_RUN_NAME, _encode({"version": 1, "id": secrets.token_hex(16)}),
                          replace=False)
        except (OSError, ValidationError):
            raise ClaimError("record unreadable") from None
    return record


def _open_lock(directory, name):
    """Open an existing owner-only lock file. Never creates it."""
    try:
        fd = os.open(name, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except OSError:
        raise ClaimError("record unreadable") from None
    metadata = os.fstat(fd)
    if not (stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid() and metadata.st_mode & 0o077 == 0):
        os.close(fd)
        raise ClaimError("record unreadable")
    return fd


def _flock(fd, operation):
    try:
        fcntl.flock(fd, operation | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ClaimError("contended") from None
    except OSError:
        raise ClaimError("record unreadable") from None


def start_session(state_root, target, digest, *, clock, checkout, pins, may_start):
    """Give an unclaimed or released target to the session `digest`, under `claim.lock`. `may_start(record)`
    decides on the record read under that lock and must return exactly True. Nothing stays held afterwards."""
    target = _target(target)
    if not (_digest_text(digest) and _digest_text(pins) and _checkout_text(checkout) and callable(clock)
            and callable(may_start)):
        raise ClaimError("invalid argument")
    now = clock()
    if not _int(now):
        raise ClaimError("invalid argument")
    with _Directory(state_root) as directory:
        _read_record(directory, target)
        fd = _open_lock(directory, LOCK_NAME)
        try:
            _flock(fd, fcntl.LOCK_EX)
            record = _read_record(directory, target)
            try:
                allowed = ((record["epoch"] == 0 or record.get("released_at") is not None)
                           and may_start(dict(record)) is True)
            except Exception:
                allowed = False
            if not allowed:
                raise ClaimError("transfer not authorized")
            new = {**record, "controller_id": digest, "epoch": record["epoch"] + 1, "acquired_at": now,
                   "checkout": checkout, "released_at": None, "pins": pins}
            content = _encode(new)
            if len(content) > MAX_BYTES:
                raise ClaimError("invalid argument")  # a record that cannot be read back is never written
            try:
                write_private(directory, RECORD_NAME, content, replace=True)
            except (OSError, ValidationError):
                raise ClaimError("record unreadable") from None
        finally:
            os.close(fd)
    return new


def session_record(state_root, target):
    """The validated ownership record, read only."""
    target = _target(target)
    with _Directory(state_root) as directory:
        return _read_record(directory, target)


def require_session(record, digest, *, checkout, pins):
    """Refuse unless `record` is held by the session `digest` in `checkout` with the pinned code; `pins`
    None does not compare the code."""
    if record.get("released_at") is not None:
        raise ClaimError("released")
    holder = record["controller_id"]
    if not (isinstance(holder, str) and _digest_text(digest) and hmac.compare_digest(holder, digest)):
        raise ClaimError("not holder")
    if record.get("checkout") is None or record["checkout"] != str(checkout):
        raise ClaimError("checkout mismatch")
    if pins is not None and record.get("pins") != pins:
        raise ClaimError("code changed")


def release_session(state_root, target, digest, *, clock):
    """Give the target up at a clean finish. Needs the command lock of this process and the holder's digest;
    the record keeps its holder, epoch, checkout and pins."""
    target = _target(target)
    held = _command_held()
    if held is None or held["name"] != LOCK_NAME or held["state_root"] != os.path.abspath(state_root):
        raise ClaimError("not held")
    now = clock() if callable(clock) else None
    if not _int(now):
        raise ClaimError("invalid argument")
    with _Directory(state_root) as directory:
        record = _read_record(directory, target)
        require_session(record, digest, checkout=record.get("checkout"), pins=None)
        new = {**record, "released_at": now}
        try:
            write_private(directory, RECORD_NAME, _encode(new), replace=True)
        except (OSError, ValidationError):
            raise ClaimError("record unreadable") from None
    return new


def bind_session(checkout, pins):
    """Bind the claim this process holds (`require_held`, after a takeover) to a checkout and its code."""
    held = require_held()
    if not (_checkout_text(checkout) and _digest_text(pins)):
        raise ClaimError("invalid argument")
    new = {**held, "checkout": checkout, "released_at": None, "pins": pins}
    content = _encode(new)
    if len(content) > MAX_BYTES:
        raise ClaimError("invalid argument")
    with _Directory(held.state_root) as directory:
        try:
            write_private(directory, RECORD_NAME, content, replace=True)
        except (OSError, ValidationError):
            raise ClaimError("record unreadable") from None
    return new


# ---- the per-command lock and the child lock ----------------------------------

# Separate from _HELD: a command holds these descriptors for its own run only, reentrant in one process.
_COMMAND = None


def _command_held():
    held = _COMMAND
    return held if held is not None and held["pid"] == os.getpid() else None


def _require_owner(directory):
    """A shared probe of `claim.lock` must be refused: only its owner holds it exclusively. (A shared probe
    never collides with the probe of a sibling child, so a dead owner is not mistaken for a living one.)"""
    probe = _open_lock(directory, LOCK_NAME)
    try:
        fcntl.flock(probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    except OSError:
        raise ClaimError("record unreadable") from None
    else:
        raise ClaimError("claim lost")
    finally:
        os.close(probe)


def _write_nonce(directory, value):
    """Atomic replace, owner-only, not synced: a nonce only has to outlive the processes that were given it."""
    temporary = f".nonce-{secrets.token_hex(16)}"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            os.write(fd, value.encode())
        finally:
            os.close(fd)
        os.replace(temporary, NONCE_NAME, src_dir_fd=directory, dst_dir_fd=directory)
    except OSError:
        raise ClaimError("record unreadable") from None


def _require_nonce(directory, value):
    try:
        current = read_regular(directory, NONCE_NAME, 32, private=True)
    except (OSError, ValidationError):
        raise ClaimError("contended") from None
    if not hmac.compare_digest(current, value.encode(errors="replace")):
        raise ClaimError("contended")  # another command's nonce


def _verify_command(held, target):
    """A reentrant entry fails closed when a held lock file was removed or replaced, or the owner is gone."""
    with _Directory(held["state_root"]) as directory:
        _read_record(directory, target)
        try:
            current = os.stat(held["name"], dir_fd=directory, follow_symlinks=False)
        except OSError:
            raise ClaimError("claim lost") from None
        descriptor = os.fstat(held["fd"])
        if (current.st_dev, current.st_ino) != (descriptor.st_dev, descriptor.st_ino):
            raise ClaimError("claim lost")
        if held["name"] == CHILDREN_LOCK:
            _require_owner(directory)
        _require_nonce(directory, held["nonce"])


@contextmanager
def command_lock(state_root, target, *, nonce=None):
    """The exclusion of one command, never waited for. Neither lock file is created here.

    The owner (`nonce` None) holds `claim.lock` exclusively. It replaces the nonce while it still holds
    `children.lock` exclusively, so a child of an earlier, killed command can take the child lock only before
    that (and the owner is refused) or after the old nonce is gone (and the child is refused).

    A factory child (`nonce` given) holds `children.lock` shared for the whole call, and needs a living owner
    of `claim.lock` and the owner's nonce. It never takes `claim.lock`."""
    global _COMMAND
    target = _target(target)
    root = os.path.abspath(state_root)
    held = _command_held()
    if held is not None:
        if held["state_root"] != root or nonce not in (None, held["nonce"]):
            raise ClaimError("contended")
        _verify_command(held, target)
        yield
        return
    name = LOCK_NAME if nonce is None else CHILDREN_LOCK
    with _Directory(root) as directory:
        _read_record(directory, target)
        fd = _open_lock(directory, name)
        try:
            if nonce is None:
                _flock(fd, fcntl.LOCK_EX)
                children = _open_lock(directory, CHILDREN_LOCK)
                try:
                    _flock(children, fcntl.LOCK_EX)
                    value = secrets.token_hex(16)
                    _write_nonce(directory, value)
                finally:
                    os.close(children)
            else:
                _flock(fd, fcntl.LOCK_SH)
                _require_owner(directory)
                _require_nonce(directory, nonce)
                value = nonce
        except BaseException:
            os.close(fd)
            raise
    try:
        _COMMAND = {"pid": os.getpid(), "state_root": root, "name": name, "fd": fd, "nonce": value}
        yield
    finally:
        _COMMAND = None
        os.close(fd)


def command_nonce():
    """The nonce of the command this process is in, or None."""
    held = _command_held()
    return None if held is None else held["nonce"]


def owns_command_lock(state_root):
    """True when this process holds the command lock of `state_root` as its owner, not as a factory child."""
    held = _command_held()
    return held is not None and held["name"] == LOCK_NAME and held["state_root"] == os.path.abspath(state_root)


@contextmanager
def command_claim(state_root, target):
    """The held claim (`require_held`) for the one command that owns the command lock.

    The session's command already holds `claim.lock` exclusively, so this registers a duplicate of that
    descriptor as the held claim, for the holder and epoch on record; it takes no lock and changes no record.
    Without the owned command lock, or without a holder on record, it refuses "not held"."""
    global _HELD
    target = _target(target)
    root = os.path.abspath(state_root)
    if not owns_command_lock(root):
        raise ClaimError("not held")
    with _Directory(root) as directory:
        record = _read_record(directory, target)
    if record["controller_id"] is None or record.get("released_at") is not None:
        raise ClaimError("not held")
    if _HELD is not None and _HELD["pid"] == os.getpid() and _HELD["state_root"] == root:
        yield
        return
    token = (1 << 20) + secrets.randbits(40)  # the offset marker of `acquire` (remediation C, C3)
    try:
        fd = os.dup(_command_held()["fd"])
    except OSError:
        raise ClaimError("record unreadable") from None
    try:
        metadata = os.fstat(fd)
        os.lseek(fd, token, os.SEEK_SET)
    except OSError:
        os.close(fd)
        raise ClaimError("record unreadable") from None
    _release()  # a stale claim of this process on another root
    registered = _HELD = {"pid": os.getpid(), "fd": fd, "state_root": root, "target": dict(target),
                          "controller_id": record["controller_id"], "epoch": record["epoch"],
                          "identity": (metadata.st_dev, metadata.st_ino), "token": token}
    try:
        require_held()
        yield
    finally:
        if _HELD is registered:
            _release()  # closing the duplicate leaves the command lock held


@contextmanager
def no_children(state_root):
    """Hold `children.lock` exclusively: no factory child of any command is running (used by takeover)."""
    with _Directory(state_root) as directory:
        fd = _open_lock(directory, CHILDREN_LOCK)
    try:
        _flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


# ---- the session adopted in this process and the running command --------------

_ADOPTED = None
_COMMAND_STATE = None


def adopt_session(state_root, target, digest, *, home):
    """Name the session this process acts for, so the check needs no token or HOME from the environment.
    Adopting again replaces it. It proves nothing by itself: the check still compares it with the record."""
    global _ADOPTED
    target = _target(target)
    if not (_digest_text(digest) and isinstance(home, (str, os.PathLike)) and os.path.isabs(home)):
        raise ClaimError("invalid argument")
    _ADOPTED = {"state_root": Path(os.path.abspath(state_root)), "target": target, "digest": digest,
                "home": str(home)}


def adopted_session():
    return None if _ADOPTED is None else dict(_ADOPTED)


def forget_session():
    global _ADOPTED
    _ADOPTED = None


def set_command_state(state_root, record):
    """Set by the composite check for the length of a command; `state_root` None clears it."""
    global _COMMAND_STATE
    _COMMAND_STATE = None if state_root is None else {"state_root": Path(state_root), "record": dict(record)}


def active_command_state():
    """{"state_root", "record": the safety existence record} inside a checked command, else None."""
    return None if _COMMAND_STATE is None else dict(_COMMAND_STATE)


def started_before(job, created_at):
    """True when the job started before the safety state was created. A `started` that cannot be read counts
    as earlier; an absent one is not judged; the same second counts as current."""
    if "started" not in job:
        return False
    value = job["started"]
    if not (isinstance(value, str) and STARTED.fullmatch(value)):
        return True
    try:
        moment = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return True
    return moment.timestamp() < created_at


def predates_state(job):
    """Inside a command: whether the job is older than the safety state. Outside one: False, reading nothing."""
    state = active_command_state()
    return state is not None and started_before(job, state["record"]["created_at"])


# ---- retired job identities (D-13, D-14) --------------------------------------
# Kept in safety state, not in the job folder: they outlive the folder and apply in every checkout.

RETIRED_DIRECTORY = "retired"
RETIRED_WITNESS = "r-"
RETIRED_KEYS = frozenset({"version", "job", "repository_id", "issue", "branch"})
SET_ASIDE = ".retired-"  # a reset renames the old state directory to <name>.retired-*
EVENTS_DIRECTORY = "events"


def _retired_path(state_root):
    return Path(os.path.abspath(state_root)) / RETIRED_DIRECTORY


def _read_retired_file(state_root, name):
    """The object in retired/`name`, or None when there is no such file. Anything else is refused."""
    try:
        with open_directory(_retired_path(state_root)) as directory:
            value = json.loads(read_regular(directory, name, MAX_BYTES, private=True))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, ValidationError):
        raise ClaimError("record unreadable") from None
    if not isinstance(value, dict):
        raise ClaimError("record unreadable")
    return value


def _write_retired_file(state_root, name, value):
    """Write retired/`name` durably, once. An identical file is fine; another one is never replaced."""
    try:
        path = _retired_path(state_root)
        path.mkdir(mode=0o700, exist_ok=True)
        with open_directory(path) as directory:
            metadata = os.fstat(directory)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise ClaimError("record unreadable")
            try:
                write_private(directory, name, _encode(value), replace=False)
            except FileExistsError:
                if _read_retired_file(state_root, name) != value:
                    raise ClaimError("record unreadable") from None
            os.fsync(directory)
        with open_directory(state_root) as directory:
            os.fsync(directory)
    except (OSError, ValidationError):
        raise ClaimError("record unreadable") from None


def _retired_identity(state_root, job_id):
    """The validated record of one retired job, without its allowance; None when there is no file."""
    if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id)):
        raise ClaimError("invalid argument")
    record = _read_retired_file(state_root, f"{job_id}.json")
    if record is None:
        return None
    if not (set(record) == RETIRED_KEYS and record["version"] == 1 and record["job"] == job_id
            and (record["repository_id"] is None or _int(record["repository_id"])) and _int(record["issue"])
            and isinstance(record["branch"], str) and record["branch"]):
        raise ClaimError("record unreadable")
    return {key: record[key] for key in ("repository_id", "issue", "branch")}


def _retired_allowed(state_root, job_id):
    allowed = _read_retired_file(state_root, f"{job_id}.allowed.json")
    if allowed not in (None, {"version": 1, "job": job_id}):
        raise ClaimError("record unreadable")
    return allowed is not None


def retired_known(state_root, job_id):
    """Whether retiring `job_id` was ever started here: a witness or a record file."""
    try:
        return (witness_present(state_root, RETIRED_WITNESS + job_id)
                or os.path.lexists(_retired_path(state_root) / f"{job_id}.json"))
    except OSError:
        raise ClaimError("record unreadable") from None


def retired_record(state_root, job_id):
    """{"repository_id", "issue", "branch", "allowed"} of one retired job, or None when it was never retired.
    A witnessed but missing record, or one that does not validate, is refused."""
    record = _retired_identity(state_root, job_id)
    allowed = _retired_allowed(state_root, job_id)
    if record is None:
        if allowed or retired_known(state_root, job_id):
            raise ClaimError("record unreadable")
        return None
    return {**record, "allowed": allowed}


def _retired_ids(state_root):
    """Every job id that is witnessed or has a record file."""
    found = set()
    for directory, prefix, suffix in ((Path(os.path.abspath(state_root)) / WITNESS_DIRECTORY, RETIRED_WITNESS, ""),
                                      (_retired_path(state_root), "", ".json")):
        try:
            with open_directory(directory) as handle:
                names = os.listdir(handle)
        except FileNotFoundError:
            continue
        except OSError:
            raise ClaimError("record unreadable") from None
        for name in names:
            if name.startswith(prefix) and name.endswith(suffix):
                job_id = name[len(prefix):len(name) - len(suffix)]
                if JOB_ID.fullmatch(job_id):
                    found.add(job_id)
    return sorted(found)


def retired_records(state_root):
    """Every retired job by id. One that is lost or damaged refuses all of them."""
    return {job_id: retired_record(state_root, job_id) for job_id in _retired_ids(state_root)}


def record_retired(state_root, job_id, *, repository_id, issue, branch):
    """Retire a job's number and branch, and hold its issue (`repository_id` None: it holds no issue). The
    witness is made durable first, so a record that is later lost is refused and not read as never retired."""
    if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id) and (repository_id is None or _int(repository_id))
            and _int(issue) and isinstance(branch, str) and branch):
        raise ClaimError("invalid argument")
    try:
        record_witness(state_root, RETIRED_WITNESS + job_id)
    except OSError:
        raise ClaimError("record unreadable") from None
    _write_retired_file(state_root, f"{job_id}.json", {"version": 1, "job": job_id, "repository_id": repository_id,
                                                       "issue": issue, "branch": branch})


def allow_retired(state_root, job_id):
    """Record the maintainer's approval of a new job for a retired job's issue. Again is fine."""
    if retired_record(state_root, job_id) is None:
        raise ClaimError("record unreadable")
    _write_retired_file(state_root, f"{job_id}.allowed.json", {"version": 1, "job": job_id})


def active_retired_records():
    """Inside a command: every retired job, with `issue` None when it holds no issue of the current repository
    (its number stays retired in every case). Outside one: empty, reading nothing."""
    state = active_command_state()
    if state is None:
        return {}
    try:
        records = retired_records(state["state_root"])
    except ClaimError as error:
        raise ValidationError(f"retired job records: {error}") from None
    current = state["record"]["repository_id"]
    return {job_id: {**record, "issue": record["issue"] if record["repository_id"] == current else None}
            for job_id, record in records.items()}


def carry_retired(state_root):
    """Copy the retired records and approvals of every set-aside state directory beside `state_root` that this
    state does not have yet (used by the reset, plan 11-08). Nothing in an old directory changes. Returns the
    job ids that are witnessed or present there but cannot be read, and the name of a set-aside directory that
    cannot be listed."""
    root = Path(os.path.abspath(state_root))
    try:
        names = sorted(os.listdir(root.parent))
    except OSError:
        raise ClaimError("record unreadable") from None
    unread = set()
    for name in names:
        if not name.startswith(root.name + SET_ASIDE):
            continue
        old = root.parent / name
        try:
            jobs = _retired_ids(old)
        except ClaimError:
            unread.add(name)
            continue
        for job_id in jobs:
            try:
                record = _retired_identity(old, job_id)
                if record is None:
                    unread.add(job_id)
                    continue
                if _retired_identity(root, job_id) is None:
                    record_retired(root, job_id, **record)
                if _retired_allowed(old, job_id) and _retired_identity(root, job_id) == record:
                    allow_retired(root, job_id)
            except ClaimError:
                unread.add(job_id)
    return sorted(unread)


def require_intact(state_root, target):
    """Read only: refuse (ClaimError) when session or retired state that was recorded is lost or damaged (used
    before a reset, plan 11-08). A claim never created passes, and so do a barrier and a mode-0 directory:
    takeover and clear handle those."""
    target = _target(target)
    root = Path(os.path.abspath(state_root))
    if not _is_closed_directory(root):
        if claim_recorded(root):
            session_record(root, target)
            with _Directory(root) as directory:
                for name in (LOCK_NAME, CHILDREN_LOCK):
                    os.close(_open_lock(directory, name))
            try:
                read_run(_directory_path(root) / TAKEOVER_RUN_NAME)
            except (OSError, ValidationError):
                raise ClaimError("record unreadable") from None
        if os.path.lexists(_directory_path(root)):
            with _Directory(root) as directory:
                _read_shared_pause(directory)
    retired_records(root)
    try:
        events = os.lstat(root / EVENTS_DIRECTORY)
    except OSError:
        raise ClaimError("record unreadable") from None
    if not stat.S_ISDIR(events.st_mode):
        raise ClaimError("record unreadable")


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
    """What every reader of the shared pause uses: a pending report file means a failure was not recorded, and
    the barrier marker means a mode-0 barrier was converted, so the pause is unreadable; otherwise the pause
    record."""
    try:
        names = os.listdir(directory)
    except OSError:
        raise ClaimError("record unreadable") from None
    if any(name.startswith(PENDING_PREFIX) and name.endswith(PENDING_SUFFIX) for name in names):
        raise ClaimError("record unreadable")
    try:
        os.stat(f"../{BARRIER_MARKER}", dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return _read_shared_pause(directory)
    except OSError:
        pass
    raise ClaimError("record unreadable")


def _lock_state_root(state_root, operation):
    """The one lock between reporters, conversion and clear: an flock on the state root directory itself, so
    there is no lock file to lose. The caller closes the descriptor, which releases it."""
    fd = os.open(os.path.abspath(state_root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, operation)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _close_claim_directory(state_root):
    """The mode-0 barrier by path (best effort), never through a link."""
    path = _directory_path(state_root)
    try:
        if stat.S_ISDIR(os.lstat(path).st_mode):
            os.chmod(path, 0)
    except OSError:
        pass


@contextmanager
def _barrier(state_root):
    """Open the claim directory and durably create this report's own pending file; yields (directory, name).
    The file stays unless the caller removes it. The reporters' lock is held shared from before the file is
    made until exit. When the lock cannot be taken or the file cannot be made, the directory is made
    inaccessible instead (a metadata change that works on a full disk; best effort) and ClaimError is raised."""
    opened, lock = False, None
    try:
        try:
            lock = _lock_state_root(state_root, fcntl.LOCK_SH)
        except FileNotFoundError:
            raise ClaimError("not initialized") from None
        except OSError:
            raise ClaimError("record unreadable") from None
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
        if not opened:  # the directory could not be opened or locked: the same change by path
            _close_claim_directory(state_root)
        raise
    finally:
        if lock is not None:
            os.close(lock)


def _is_closed_directory(state_root):
    """True for our own real claim directory with mode 0."""
    try:
        metadata = os.lstat(_directory_path(state_root))
    except OSError:
        return False
    return stat.S_ISDIR(metadata.st_mode) and metadata.st_uid == os.getuid() and not stat.S_IMODE(metadata.st_mode)


def convert_barrier(state_root):
    """Turn a mode-0 barrier into the marker file, so the holder can reach its ways out. The marker is durable
    BEFORE the mode changes, so no reader ever sees the barrier gone. Nothing is removed and the pause keeps
    blocking, so this is not an operator action. True when it converted."""
    if not _is_closed_directory(state_root):
        return False
    try:
        lock = _lock_state_root(state_root, fcntl.LOCK_SH)
        try:
            if not _is_closed_directory(state_root):
                return False
            try:
                os.close(os.open(BARRIER_MARKER, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                                 dir_fd=lock))
            except FileExistsError:
                pass
            os.fsync(lock)
            os.chmod(_directory_path(state_root), 0o700)
        finally:
            os.close(lock)
    except OSError:
        raise ClaimError("record unreadable") from None
    return True


def clear_barrier(state_root, may_clear):
    """Remove the whole barrier (pending report files, the pause record and last the marker) only when
    `may_clear(record or None)` returns exactly True. `may_clear` reads; it must not report a failure, which
    would wait on this clear's own lock.

    The reporters' lock is taken exclusively first ("contended": a report or a conversion is running) and
    kept to the end. A record that is unreadable or does not validate is never cleared. The claim record,
    genesis and the witnesses are never touched. True when everything is gone, else False; whatever was not
    removed keeps blocking."""
    try:
        lock = _lock_state_root(state_root, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ClaimError("contended") from None
    except OSError:
        raise ClaimError("record unreadable") from None
    try:
        with _Directory(state_root) as directory:
            pause_lock = os.open(SHARED_PAUSE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600,
                                 dir_fd=directory)
            try:
                fcntl.flock(pause_lock, fcntl.LOCK_EX)
                pending = [name for name in os.listdir(directory)
                           if name.startswith(PENDING_PREFIX) and name.endswith(PENDING_SUFFIX)]
                try:
                    record = _read_shared_pause(directory)
                except ClaimError:
                    return False
                try:
                    allowed = may_clear(None if record is None else dict(record)) is True
                except Exception:
                    allowed = False
                if not allowed:
                    return False
                for name in pending:
                    os.unlink(name, dir_fd=directory)
                if record is not None:
                    os.unlink(SHARED_PAUSE_NAME, dir_fd=directory)
                os.fsync(directory)
                try:
                    os.unlink(BARRIER_MARKER, dir_fd=lock)
                except FileNotFoundError:
                    pass
                os.fsync(lock)
                return True
            finally:
                os.close(pause_lock)
    except OSError:
        return False
    finally:
        os.close(lock)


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


def barrier_report(state_root):
    """What `job controller-status` shows, read only: {"barrier": None, "mode 0", "marker" or "pending report",
    "record": the validated pause record, None, or "unreadable"}. Unlike the readers that decide anything, it
    reads the record also behind a marker or a pending report, because an approved clear names its generation."""
    if _is_closed_directory(state_root):
        return {"barrier": "mode 0", "record": "unreadable"}
    barrier = "marker" if os.path.lexists(Path(os.path.abspath(state_root)) / BARRIER_MARKER) else None
    try:
        with _Directory(state_root) as directory:
            if barrier is None and any(name.startswith(PENDING_PREFIX) and name.endswith(PENDING_SUFFIX)
                                       for name in os.listdir(directory)):
                barrier = "pending report"
            record = _read_shared_pause(directory)
    except (ClaimError, OSError):
        record = "unreadable"
    return {"barrier": barrier, "record": record}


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
    reads back as paused; both raise 'record unreadable'. An unknown job id writes nothing.

    The reporters' lock is held shared from before the jobs are listed until the report returns or raises, so
    a clear cannot run between the pause record and the job pauses. When it cannot be taken, the report still
    pauses the jobs it can, leaves the mode-0 barrier and raises 'record unreadable'."""
    scope = classify(kind)
    if not callable(clock) or (scope == "job-local") != (job_id is not None):
        raise ClaimError("invalid argument")
    lock, unlocked = None, False
    try:
        lock = _lock_state_root(state_root, fcntl.LOCK_SH)
    except FileNotFoundError:
        pass  # no state root, so no claim directory: there is nothing a clear could remove
    except OSError:
        unlocked = True
    try:
        return _record_and_pause(state_root, kind, scope, unlocked, authority=authority, store=store,
                                 clock=clock, job_id=job_id)
    finally:
        if lock is not None:
            os.close(lock)


def _record_and_pause(state_root, kind, scope, unlocked, *, authority, store, clock, job_id):
    """The body of `report_failure`; `unlocked` when the reporters' lock could not be taken."""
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
    if unlocked:
        # Closed BEFORE any job is paused, so a crash part-way still fails closed.
        _close_claim_directory(state_root)
        record_error = ClaimError("record unreadable")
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
    finally:
        if unlocked:
            # A clear is not excluded without the lock: close again, in case one ran during the job pauses.
            _close_claim_directory(state_root)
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
