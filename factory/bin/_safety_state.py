"""Safety state of one user account, kept outside every checkout (HOST-06).

Everything sits directly under HOME, at fixed names that no factory flag or
variable changes: the state directory, the replay ledger, and an existence
record kept apart from both. Only `job state-setup` creates them, and only its
`--reset` with a maintainer's approval file replaces them. Reading never
creates, repairs or syncs anything, and absent, partial or unreadable state
refuses. The record is written last, so an interrupted setup reads as partial.

ACTIVATION of connected intake (D-15). An activated account has a witness directly
in HOME, an existence record of version 2 with the same `activated_at`, and a
header of the same genesis in the state directory's `nominations/`. Any of the
three missing, unreadable or disagreeing refuses; none is ever read as "not
activated". Only `job activate` writes them, under the exclusive state lock: the
witness, the header, then the record. There is no deactivation.

This does not protect against the same OS user, another HOME, another user or
another host.
"""

import fcntl
import hashlib
import json
import os
import re
import stat
import uuid
from contextlib import contextmanager
from pathlib import Path

from _validation_state import (GENESIS_ID, ValidationError, open_directory, read_regular, write_private)

STATE_DIRECTORY = ".factory-safety-state"
RECORD_NAME = ".software-factory-record.json"  # another prefix, so one glob does not remove both
LOCK_NAME = ".software-factory-state.lock"
RESET_MARKER = ".software-factory-reset"
LEDGER = ".factory-nomination-ledger"
LEDGER_MARKER = "state.json"
EVENTS = "events"
MAX_BYTES = 4096
EVENT_BYTES = 65536
EVENT_NAME = re.compile(r"e-[0-9]+-[a-f0-9]{32}\.json")
RECORD_KEYS = frozenset({"version", "genesis_id", "repository_id", "repository", "created_at",
                         "comment_cutoff", "digest"})
WITNESS_NAME = ".software-factory-activation.json"  # directly in HOME, outside the state directory
WITNESS_KEYS = frozenset({"version", "genesis_id", "repository_id", "repository", "activated_at", "allowlist",
                          "digest"})
# A version 2 record holds these and `activated_at`; the named ones must equal the witness's.
ACTIVATED_KEYS = RECORD_KEYS | {"activated_at"}
WITNESS_AGREES = ("genesis_id", "repository_id", "repository", "activated_at")
NOMINATIONS = "nominations"  # the nomination store in the state directory, and its genesis header
NOMINATIONS_HEADER = "header.json"
APPROVAL_KEYS = frozenset({"approved", "action", "repository_id", "repository", "replaces", "reason",
                           "no_factory_process_running"})
# Common to the operator approvals of D-02, D-07 and D-13; each action names its extra keys.
ACTION_APPROVAL_KEYS = frozenset({"approved", "action", "repository_id", "repository", "reason"})
CATEGORIES = ("not set up", "partial", "unreadable", "ledger unavailable", "target mismatch",
              "comment too old", "already set up", "healthy", "busy", "inside checkout", "approval invalid",
              "invalid argument")


class StateError(Exception):
    """Safety state refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "unreadable"
        message = f"safety state refused: {category}; the nomination path stays stopped"
        if category == "ledger unavailable":
            message = f"nomination ledger is unavailable; {message}"
        super().__init__(message)
        self.category = category


def _home(home=None):
    """The account's HOME, or the absolute `home` a caller already has (a controller command, which must
    not fall back to the account database when HOME is unset)."""
    if home is not None and not os.path.isabs(home):
        raise StateError("unreadable")
    try:
        return (Path.home() if home is None else Path(home)).resolve(strict=True)
    except (OSError, RuntimeError):
        raise StateError("unreadable") from None


def state_directory(*, home=None):
    """The fixed owner-only state directory. It is also the state root of the Phase 8 modules."""
    return _home(home) / STATE_DIRECTORY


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


def _flock(fd, exclusive):
    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
    except BlockingIOError:
        raise StateError("busy") from None
    except OSError:
        raise StateError("unreadable") from None


@contextmanager
def _home_directory(home):
    """HOME opened for reading. A flock on it needs no file, so it also works where nothing can be written."""
    try:
        fd = os.open(_home(home), os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        raise StateError("unreadable") from None
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def locked(exclusive, *, home=None):
    """The account-wide state lock, never waited for. Its file holds no data. An exclusive holder also locks
    HOME itself, which keeps it out of a run under `activation_held_off`."""
    with _home_directory(home) as directory:
        if exclusive:
            _flock(directory, True)
        try:
            fd = os.open(LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        except OSError:
            raise StateError("unreadable") from None
        try:
            _flock(fd, exclusive)
            yield
        finally:
            os.close(fd)


def _signed(value, keys):
    return (isinstance(value, dict) and set(value) == keys
            and value["digest"] == _digest({key: value[key] for key in keys - {"digest"}}))


def read_witness(*, home=None):
    """The valid activation witness. A missing one is unreadable here: callers ask only when it must exist."""
    try:
        with open_directory(_home(home)) as handle:
            witness = json.loads(read_regular(handle, WITNESS_NAME, MAX_BYTES, private=True))
    except (OSError, ValueError, ValidationError):
        raise StateError("unreadable") from None
    if not (_signed(witness, WITNESS_KEYS) and witness["version"] == 1
            and isinstance(witness["genesis_id"], str) and isinstance(witness["repository"], str)
            and isinstance(witness["allowlist"], str) and os.path.isabs(witness["allowlist"])
            and all(type(witness[key]) is int and witness[key] > 0
                    for key in ("repository_id", "activated_at"))):
        raise StateError("unreadable")
    return witness


def _existence_record(home):
    """The existence record, its own shape and digest checked. Nothing here looks at the witness's content."""
    try:
        with open_directory(home) as handle:
            record = json.loads(read_regular(handle, RECORD_NAME, MAX_BYTES, private=True))
    except FileNotFoundError:
        others = (home / STATE_DIRECTORY, home / LEDGER / LEDGER_MARKER, home / RESET_MARKER,
                  home / WITNESS_NAME)
        raise StateError("partial" if any(map(os.path.lexists, others)) else "not set up") from None
    except (OSError, ValueError, ValidationError):
        raise StateError("unreadable") from None
    activated = isinstance(record, dict) and record.get("version") == 2
    if not (_signed(record, ACTIVATED_KEYS if activated else RECORD_KEYS)
            and record["version"] == (2 if activated else 1)
            and isinstance(record["genesis_id"], str) and isinstance(record["repository"], str)
            and all(type(record[key]) is int and record[key] > 0
                    for key in ("repository_id", "created_at", "comment_cutoff",
                                *(("activated_at",) if activated else ())))):
        raise StateError("unreadable")
    return record


def read_record(*, home=None):
    """The valid existence record: version 1 without an activation witness, or version 2 with one that
    agrees. Never creates anything."""
    home = _home(home)
    record = _existence_record(home)
    if record["version"] == 1:
        if os.path.lexists(home / WITNESS_NAME):
            raise StateError("partial")  # activated, then reset or interrupted: never read as inactive
        return record
    witness = read_witness(home=home)
    if any(witness[key] != record[key] for key in WITNESS_AGREES):
        raise StateError("unreadable")
    return record


def activation_state(home=None):
    """"inactive", "active" or "partial". Reads only; `require_state` also checks the store header."""
    try:
        record = read_record(home=home)
    except StateError as error:
        return "inactive" if error.category == "not set up" else "partial"
    return "active" if record["version"] == 2 else "inactive"


@contextmanager
def activation_held_off(home=None):
    """`activation_state`, with `job activate`, `state-setup` and a state reset kept out until the block ends: for
    a long run that checks once and runs no controller command, as the proof harness and the development loop do.
    It holds a shared lock on HOME itself and creates nothing, so an inactive account is left as it was, also a
    HOME that cannot be written or has no safety state yet."""
    home = _home(home)
    with _home_directory(home) as directory:
        _flock(directory, False)
        yield activation_state(home)


def read_record_for_activation(*, home):
    """The existence record, version 1 or 2, whether or not the witness agrees: a partial activation is
    refused by `read_record` everywhere. `job activate`, which completes it, is the one caller."""
    return _existence_record(_home(home))


def _replace_signed(home, name, body, keys):
    value = {**body, "digest": _digest(body)}
    content = _encode(value)
    if set(value) != keys or len(content) > MAX_BYTES:
        raise StateError("invalid argument")
    try:
        with open_directory(_home(home)) as handle:
            write_private(handle, name, content)  # whole, synced, and the directory synced
    except (OSError, ValidationError):
        raise StateError("unreadable") from None


def write_witness(home, fields):
    """Write the activation witness, replacing an older one. The caller holds `locked(exclusive=True)`."""
    _replace_signed(home, WITNESS_NAME, {"version": 1, **fields}, WITNESS_KEYS)


def upgrade_record(home, activated_at):
    """Raise the existence record to version 2. The last step of an activation, under the same lock."""
    record = read_record_for_activation(home=home)
    body = {key: value for key, value in record.items() if key != "digest"}
    _replace_signed(home, RECORD_NAME, {**body, "version": 2, "activated_at": activated_at}, ACTIVATED_KEYS)


def _require_store_header(state, genesis_id):
    try:
        with open_directory(state / NOMINATIONS) as handle:
            header = json.loads(read_regular(handle, NOMINATIONS_HEADER, MAX_BYTES, private=True))
    except (OSError, ValueError, ValidationError):
        raise StateError("partial") from None
    if header != {"version": 1, "genesis_id": genesis_id}:
        raise StateError("partial")


def require_state(root, repository_id, *, verify_genesis, home=None):
    """The existence record, only when every part of the state agrees with it. Read only.

    `verify_genesis(state root, target)` is the genesis check, handed in by the caller."""
    home = _home(home)
    state, ledger = home / STATE_DIRECTORY, home / LEDGER
    _require_outside(root, state, ledger, home / RECORD_NAME, home / WITNESS_NAME)
    record = read_record(home=home)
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
    if record["version"] == 2:  # before the ledger: some callers pass over "ledger unavailable" alone
        _require_store_header(state, record["genesis_id"])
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
               (home / RECORD_NAME, state, ledger / LEDGER_MARKER, home / RESET_MARKER, home / WITNESS_NAME)]
    if any(present):
        raise StateError("already set up" if all(present[:3]) else "partial")
    if os.path.lexists(ledger):
        _owner_directory(ledger, "ledger unavailable", "ledger unavailable")


def read_reset_approval(path, root, repository_id, repository):
    """The maintainer's approval for one reset. A receipt of the decision, not proof of identity."""
    try:
        path = Path(os.path.abspath(path))
        _require_outside(root, path)
        with open_directory(path.parent) as directory:
            approval = json.loads(read_regular(directory, path.name, MAX_BYTES, private=True))
    except (StateError, OSError, ValueError, ValidationError):
        raise StateError("approval invalid") from None
    if not (isinstance(approval, dict) and set(approval) == APPROVAL_KEYS
            and approval["approved"] is True and approval["no_factory_process_running"] is True
            and approval["action"] == "state-reset"
            and type(approval["repository_id"]) is int and approval["repository_id"] == repository_id
            and approval["repository"] == repository
            and (approval["replaces"] is None or isinstance(approval["replaces"], str)
                 and GENESIS_ID.fullmatch(approval["replaces"]))
            and isinstance(approval["reason"], str) and approval["reason"].strip()
            and len(approval["reason"]) <= 500):
        raise StateError("approval invalid")
    return approval


def use_reset_approval(path, root, approval, *, verify_genesis):
    """Delete a valid approval, then refuse unless it may reset the state that is there now.

    A ledger or a place that cannot be reset is refused first, with the file kept. It is gone before every other
    judgement, so each approval is used at most once. The id it replaces is the existence record's, checked on
    its own: a lost witness must not hide it."""
    path = Path(os.path.abspath(path))
    home = _home()
    _require_outside(root, home / STATE_DIRECTORY, home / LEDGER, home / RECORD_NAME)
    if os.path.lexists(home / LEDGER):
        _owner_directory(home / LEDGER, "ledger unavailable", "ledger unavailable")
    try:
        os.unlink(path)
        _sync(path.parent)
    except OSError:
        raise StateError("approval invalid") from None
    try:
        replaced = _existence_record(home)["genesis_id"]
    except StateError:
        replaced = None
    if approval["replaces"] != replaced:
        raise StateError("approval invalid")
    try:
        require_state(root, approval["repository_id"], verify_genesis=verify_genesis)
    except StateError:
        pass
    else:
        raise StateError("healthy")


def read_approval(path, root, *, action, extra_keys):
    """A maintainer's approval for one operator action. A receipt of the decision, not proof of identity.

    The file is outside the checkout, owner-only and holds exactly the common keys and `extra_keys`. The
    repository it names and the extra values are NOT compared with anything here: the caller does that."""
    try:
        path = Path(os.path.abspath(path))
        _require_outside(root, path)
        with open_directory(path.parent) as directory:
            approval = json.loads(read_regular(directory, path.name, MAX_BYTES, private=True))
    except (StateError, OSError, ValueError, ValidationError):
        raise StateError("approval invalid") from None
    if not (isinstance(approval, dict) and set(approval) == ACTION_APPROVAL_KEYS | set(extra_keys)
            and approval["approved"] is True and approval["action"] == action
            and type(approval["repository_id"]) is int and approval["repository_id"] > 0
            and isinstance(approval["repository"], str) and approval["repository"]
            and isinstance(approval["reason"], str) and approval["reason"].strip()
            and len(approval["reason"]) <= 500):
        raise StateError("approval invalid")
    return approval


def use_approval(path):
    """Delete an approval durably BEFORE acting on it, so each is used at most once."""
    path = Path(os.path.abspath(path))
    try:
        os.unlink(path)
        _sync(path.parent)
    except OSError:
        raise StateError("approval invalid") from None


def write_event(home, fields):
    """Write one new event, synced, into the events directory setup made; returns its name."""
    events = _home(home) / STATE_DIRECTORY / EVENTS
    _owner_directory(events, "partial", "unreadable")
    content = _encode({"version": 1, **fields})
    if not (type(fields.get("at")) is int and fields["at"] > 0 and len(content) <= EVENT_BYTES):
        raise StateError("invalid argument")
    name = f"e-{fields['at']}-{uuid.uuid4().hex}.json"
    try:
        with open_directory(events) as handle:
            write_private(handle, name, content, replace=False)
    except (OSError, ValidationError):
        raise StateError("unreadable") from None
    return name


def _read_events(home):
    """Every event by name. One that cannot be read refuses: it may be an unfinished action."""
    events = {}
    try:
        with open_directory(_home(home) / STATE_DIRECTORY / EVENTS) as handle:
            for name in os.listdir(handle):
                if EVENT_NAME.fullmatch(name):
                    events[name] = json.loads(read_regular(handle, name, EVENT_BYTES, private=True))
                    if not isinstance(events[name], dict):
                        raise StateError("unreadable")
    except (OSError, ValueError, ValidationError):
        raise StateError("unreadable") from None
    return events


def _action_events(events):
    """The operator action events (setup and reset events have no stage)."""
    actions = {name: event for name, event in events.items() if event.get("stage") in ("started", "done")}
    if not all(type(event.get("sequence")) is int and isinstance(event.get("action"), str)
               and "subject" in event for event in actions.values()):
        raise StateError("unreadable")
    return actions


def _next_sequence(events):
    """`at` has whole seconds, so the order of actions is kept as a number of its own."""
    return 1 + max((event["sequence"] for event in _action_events(events).values()), default=0)


def start_action(home, action, *, subject, at, fields):
    """Log an operator action BEFORE it consumes an approval or changes anything; returns the event's name.
    `fields` carries the approval's fields, with its reason. A failed write refuses the action."""
    reason = fields.get("reason") if isinstance(fields, dict) else None
    if not (isinstance(action, str) and action and (subject is None or isinstance(subject, str))
            and isinstance(reason, str) and reason.strip()):
        raise StateError("invalid argument")
    return write_event(home, {"at": at, "stage": "started", "action": action, "subject": subject,
                              "sequence": _next_sequence(_read_events(home)), "reason": reason,
                              "fields": fields})


def finish_action(home, started, *, at):
    """Log that the action of the event `started` is done."""
    events = _read_events(home)
    event = _action_events(events).get(started)
    if event is None or event["stage"] != "started":
        raise StateError("invalid argument")
    return write_event(home, {"at": at, "stage": "done", "of": started, "action": event["action"],
                              "subject": event["subject"], "sequence": _next_sequence(events)})


def unfinished_actions(home):
    """Started events that no `done` names and no later `done` of the same action and subject covers, oldest
    first, each with its `name`."""
    actions = _action_events(_read_events(home))
    done = [event for event in actions.values() if event["stage"] == "done"]
    named = {event.get("of") for event in done}

    def covered(event):
        return any((item["action"], item["subject"]) == (event["action"], event["subject"])
                   and item["sequence"] > event["sequence"] for item in done)

    found = [{**event, "name": name} for name, event in actions.items()
             if event["stage"] == "started" and name not in named and not covered(event)]
    return sorted(found, key=lambda item: (item["sequence"], item["name"]))


def _was_activated(home):
    """A version 2 record or a nomination store header: only an activation makes either."""
    try:
        if _existence_record(home)["version"] == 2:
            return True
    except StateError:
        pass
    return os.path.lexists(home / STATE_DIRECTORY / NOMINATIONS / NOMINATIONS_HEADER)


def retire(now):
    """Take the old state out of use, deleting no state directory or ledger entry.

    Returns the retired directory's name, or None when there was none. The reset marker comes first and is
    never removed, so no later plain setup treats this HOME as new. An activated account whose witness is lost
    gets an empty one in its place, so that the new state reads partial and never as not activated (D-15)."""
    home = _home()
    retired = None
    try:
        with open_directory(home) as directory:
            for name in (RESET_MARKER, *((WITNESS_NAME,) if _was_activated(home) else ())):
                try:
                    os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                                     dir_fd=directory))
                except FileExistsError:
                    pass
        _sync(home)
        (home / RECORD_NAME).unlink(missing_ok=True)
        _sync(home)  # from here on, every interruption reads as partial
        if os.path.lexists(home / STATE_DIRECTORY):
            retired = f"{STATE_DIRECTORY}.retired-{now}-{uuid.uuid4().hex}"
            os.rename(home / STATE_DIRECTORY, home / retired)
        _sync(home)
    except OSError:
        raise StateError("unreadable") from None
    return retired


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
        if event_fields["kind"] == "reset":
            (ledger / LEDGER_MARKER).unlink(missing_ok=True)  # bound to the retired state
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
