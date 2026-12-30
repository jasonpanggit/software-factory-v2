"""Safety state of one user account, kept outside every checkout (HOST-06).

Everything sits directly under HOME, at fixed names that no factory flag or
variable changes: the state directory, the replay ledger, and an existence
record kept apart from both. Only `job state-setup` creates them. Reading never
creates, repairs or syncs anything, and absent, partial or unreadable state
refuses. The record is written last, so an interrupted setup reads as partial.

This does not protect against the same OS user, another HOME, another user or
another host.
"""

import fcntl
import hashlib
import json
import os
import stat
import uuid
from contextlib import contextmanager
from pathlib import Path

from _validation_state import ValidationError, open_directory, read_regular, write_private

STATE_DIRECTORY = ".factory-safety-state"
RECORD_NAME = ".software-factory-record.json"  # another prefix, so one glob does not remove both
LOCK_NAME = ".software-factory-state.lock"
RESET_MARKER = ".software-factory-reset"
LEDGER = ".factory-nomination-ledger"
LEDGER_MARKER = "state.json"
EVENTS = "events"
MAX_BYTES = 4096
RECORD_KEYS = frozenset({"version", "genesis_id", "repository_id", "repository", "created_at",
                         "comment_cutoff", "digest"})
CATEGORIES = ("not set up", "partial", "unreadable", "ledger unavailable", "target mismatch",
              "comment too old", "already set up", "healthy", "busy", "inside checkout", "approval invalid",
              "invalid argument")


class StateError(Exception):
    """Safety state refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "unreadable"
        message = f"safety state refused: {category}; the factory stays stopped"
        if category == "ledger unavailable":
            message = f"nomination ledger is unavailable; {message}"
        super().__init__(message)
        self.category = category


def _home():
    try:
        return Path.home().resolve(strict=True)
    except (OSError, RuntimeError):
        raise StateError("unreadable") from None


def state_directory():
    """The fixed owner-only state directory. It is also the state root of the Phase 8 modules."""
    return _home() / STATE_DIRECTORY


def _digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _encode(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def _sync(path):
    with open_directory(path) as handle:
        os.fsync(handle)


def _require_outside(root, *paths):
    checkout = Path(root).resolve()
    if any(path.resolve().is_relative_to(checkout) for path in paths):
        raise StateError("inside checkout")


def _owner_directory(path, missing, wrong):
    try:
        metadata = os.lstat(path)
    except FileNotFoundError:
        raise StateError(missing) from None
    except OSError:
        raise StateError(wrong) from None
    if not (stat.S_ISDIR(metadata.st_mode) and metadata.st_uid == os.getuid()
            and not metadata.st_mode & 0o077):
        raise StateError(wrong)


@contextmanager
def locked(exclusive):
    """The account-wide state lock, never waited for. Its file holds no data."""
    try:
        with open_directory(_home()) as directory:
            fd = os.open(LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    except OSError:
        raise StateError("unreadable") from None
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StateError("busy") from None
        except OSError:
            raise StateError("unreadable") from None
        yield
    finally:
        os.close(fd)


def read_record():
    """The valid existence record. Never creates anything."""
    home = _home()
    try:
        with open_directory(home) as handle:
            record = json.loads(read_regular(handle, RECORD_NAME, MAX_BYTES, private=True))
    except FileNotFoundError:
        others = (home / STATE_DIRECTORY, home / LEDGER / LEDGER_MARKER, home / RESET_MARKER)
        raise StateError("partial" if any(map(os.path.lexists, others)) else "not set up") from None
    except (OSError, ValueError, ValidationError):
        raise StateError("unreadable") from None
    if not (isinstance(record, dict) and set(record) == RECORD_KEYS and record["version"] == 1
            and isinstance(record["genesis_id"], str) and isinstance(record["repository"], str)
            and all(type(record[key]) is int and record[key] > 0
                    for key in ("repository_id", "created_at", "comment_cutoff"))
            and record["digest"] == _digest({key: record[key] for key in RECORD_KEYS - {"digest"}})):
        raise StateError("unreadable")
    return record


def require_state(root, repository_id, *, verify_genesis):
    """The existence record, only when every part of the state agrees with it. Read only.

    `verify_genesis(state root, target)` is the genesis check, handed in by the caller."""
    home = _home()
    state, ledger = home / STATE_DIRECTORY, home / LEDGER
    _require_outside(root, state, ledger, home / RECORD_NAME)
    record = read_record()
    if record["repository_id"] != repository_id:
        raise StateError("target mismatch")
    _owner_directory(state, "partial", "unreadable")
    try:
        genesis = verify_genesis(state, {"repository_id": record["repository_id"],
                                         "repository": record["repository"]})
    except Exception as error:
        raise StateError("partial" if getattr(error, "category", None) == "absent" else "unreadable") from None
    if genesis.get("genesis_id") != record["genesis_id"]:
        raise StateError("partial")
    _owner_directory(ledger, "ledger unavailable", "ledger unavailable")
    try:
        with open_directory(ledger) as handle:
            marker = json.loads(read_regular(handle, LEDGER_MARKER, MAX_BYTES, private=True))
    except (OSError, ValueError, ValidationError):
        raise StateError("ledger unavailable") from None
    if marker != {"version": 1, "genesis_id": record["genesis_id"]}:
        raise StateError("ledger unavailable")
    return record


def require_newer(record, created_at):
    """Refuse a comment created at or before the last setup or reset."""
    if not (type(created_at) is int and created_at > record["comment_cutoff"]):
        raise StateError("comment too old")


def require_fresh(root):
    """Refuse unless this HOME never had state. An existing ledger without a marker is adopted as it is."""
    home = _home()
    state, ledger = home / STATE_DIRECTORY, home / LEDGER
    _require_outside(root, state, ledger, home / RECORD_NAME)
    present = [os.path.lexists(path) for path in
               (home / RECORD_NAME, state, ledger / LEDGER_MARKER, home / RESET_MARKER)]
    if any(present):
        raise StateError("already set up" if all(present[:3]) else "partial")
    if os.path.lexists(ledger):
        _owner_directory(ledger, "ledger unavailable", "ledger unavailable")


def prepare_state_directory():
    """Create the state directory, owner-only and durable, before anything is written into it."""
    home = _home()
    try:
        os.mkdir(home / STATE_DIRECTORY, 0o700)
        _sync(home)
    except OSError:
        raise StateError("unreadable") from None


def finish(record_fields, event_fields):
    """Bind the ledger, log the action and publish the existence record last."""
    home = _home()
    state, ledger = home / STATE_DIRECTORY, home / LEDGER
    body = {"version": 1, **record_fields}
    try:
        if not os.path.lexists(ledger):
            os.mkdir(ledger, 0o700)
        _sync(home)
        with open_directory(ledger) as handle:
            write_private(handle, LEDGER_MARKER,
                          _encode({"version": 1, "genesis_id": body["genesis_id"]}), replace=False)
        os.mkdir(state / EVENTS, 0o700)
        with open_directory(state / EVENTS) as handle:
            write_private(handle, f"e-{event_fields['at']}-{uuid.uuid4().hex}.json",
                          _encode({"version": 1, **event_fields}), replace=False)
        _sync(state)  # makes the genesis and event directory names durable
        with open_directory(home) as handle:
            write_private(handle, RECORD_NAME, _encode({**body, "digest": _digest(body)}), replace=False)
    except (OSError, ValidationError):
        raise StateError("unreadable") from None
