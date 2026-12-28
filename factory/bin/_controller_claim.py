"""Target-wide local controller ownership claim (AC-306, DR-05, DR-08; plan 08-04).

One ownership record, keyed on the configured TARGET repository and not on any run
path, decides which single controller on this host may claim work or start
protected effects of nomination-bound jobs. The record lives under
`<state root>/controller/` (the checkout's factory/.local-state/ in production)
beside a lock file that the holder keeps open for the life of the claim.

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
import stat
from pathlib import Path

from _validation_state import ValidationError, open_directory, read_regular, write_private

CLAIM_DIRECTORY = "controller"
RECORD_NAME = "claim.json"
LOCK_NAME = "claim.lock"
MAX_BYTES = 4096
CONTROLLER_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
RECORD_KEYS = frozenset({"version", "repository_id", "repository", "controller_id", "epoch", "acquired_at"})

# Fixed categories a ClaimError can carry (nothing else, never free text).
CATEGORIES = ("not initialized", "already initialized", "record unreadable", "target mismatch", "contended",
              "transfer not authorized", "not held", "claim lost", "invalid argument")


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
    if not (isinstance(record, dict) and set(record) == RECORD_KEYS and record["version"] == 1
            and _int(record["repository_id"]) and isinstance(record["repository"], str) and record["repository"]
            and type(record["epoch"]) is int and record["epoch"] >= 0):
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


def initialize(state_root, target):
    """Create the sole ownership record: epoch 0, no controller. Explicit action only.

    Refuses when a record already exists. Nothing else ever creates the record."""
    target = _target(target)
    directory_path = _directory_path(state_root)
    try:
        directory_path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        raise ClaimError("record unreadable") from None
    with _Directory(state_root) as directory:
        record = {"version": 1, "repository_id": target["repository_id"], "repository": target["repository"],
                  "controller_id": None, "epoch": 0, "acquired_at": None}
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
    _HELD = {"pid": os.getpid(), "fd": fd, "state_root": os.path.abspath(state_root), "target": dict(target),
             "controller_id": controller_id, "epoch": new["epoch"], "identity": (metadata.st_dev, metadata.st_ino)}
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
            current = os.stat(LOCK_NAME, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        raise ClaimError("record unreadable") from None
    except OSError:
        raise ClaimError("record unreadable") from None
    if (current.st_dev, current.st_ino) != held["identity"]:
        raise ClaimError("claim lost")
    if record["epoch"] != held["epoch"] or record["controller_id"] != held["controller_id"]:
        raise ClaimError("claim lost")
    return dict(record)
