"""The explicit, sole local state genesis record (AC-312, DR-09; plan 08-06).

One record under `<state root>/genesis/` names the local state tree that every
other local record family (claim, nomination store, authority, attempt registry)
must agree with. It answers one question for this user account's local files: is
the state in front of us the state that was started here, or a different or lost
one?

Scope, stated plainly:
- LOCAL FILES ONLY. Genesis agreement between hosts, and divergence between hosts,
  need a shared canonical state source that does not exist and cannot be proven
  offline. They stay UNKNOWN (U-04). Complete HOST-02 stays unmet in v0.3.
- The production state root is the fixed directory under HOME that
  `_safety_state.state_directory()` names, outside every checkout. A lost or
  altered record is DETECTED and refused, or paused on through an injected
  callable. No function here recreates it: loss is recovered only by an approved
  reset (`job state-setup --reset`), which starts a new state tree.
- An absent record cannot tell "never created here" from "deleted"; both are
  refused for nomination-bound work. The consistency check of plan 08-06 task 2
  is where other families that still exist make the loss visible.

Contract:
- `create_genesis` is the ONLY writer. It is an explicit action: its one caller in
  factory/bin is the `job state-setup` command (an AST test scans for that, with
  a positive control). The write is exclusive and never replaces: a second or
  competing create is refused even when its content would be identical.
- `verify` and `check_loss` never create, repair or rewrite anything.
- The pause is an injected callable. This module ranks low (it imports only
  _validation_state) and never imports the claim, store, authority or fence.

No network, environment, subprocess or wall clock: the clock is injected.
"""

import hashlib
import json
import os
import uuid
from pathlib import Path

from _validation_state import GENESIS_ID, ValidationError, open_directory, read_regular, write_private

GENESIS_DIRECTORY = "genesis"
RECORD_NAME = "genesis.json"
MAX_BYTES = 4096
RECORD_KEYS = frozenset({"version", "genesis_id", "repository_id", "repository", "created_at", "digest"})
# The shared failure kind the controller claim classifies (SHARED_KINDS); a test pins the two strings equal.
GENESIS_LOST = "genesis lost"

# Fixed categories a GenesisError can carry (nothing else, never free text).
CATEGORIES = ("already exists", "absent", "unreadable", "target mismatch", "invalid argument", "pause failed")


class GenesisError(Exception):
    """Genesis was refused or cannot be trusted; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "unreadable"
        super().__init__(f"state genesis refused: {category}")
        self.category = category


def _int(value):
    return type(value) is int and value > 0


def _target(target):
    if not (isinstance(target, dict) and set(target) == {"repository_id", "repository"}
            and _int(target["repository_id"]) and isinstance(target["repository"], str)
            and target["repository"]):
        raise GenesisError("invalid argument")
    return {"repository_id": target["repository_id"], "repository": target["repository"]}


def _digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _encode(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def _directory_path(state_root):
    return Path(os.path.abspath(state_root)) / GENESIS_DIRECTORY


def _valid_record(record):
    if not (isinstance(record, dict) and set(record) == RECORD_KEYS and record["version"] == 1
            and isinstance(record["genesis_id"], str) and GENESIS_ID.fullmatch(record["genesis_id"])
            and _int(record["repository_id"]) and isinstance(record["repository"], str)
            and record["repository"] and _int(record["created_at"])
            and isinstance(record["digest"], str)):
        return False
    return record["digest"] == _digest({name: record[name] for name in RECORD_KEYS - {"digest"}})


def create_genesis(state_root, target, *, clock, id_source=None):
    """Write the sole genesis record. Explicit action only; no automatic caller exists.

    The write is exclusive (no replace), so a second or competing create is refused with
    `already exists` even when its content is identical, and the existing record is untouched.
    `id_source` (tests only) supplies the id; by default it is random."""
    target = _target(target)
    if not callable(clock):
        raise GenesisError("invalid argument")
    now = clock()
    if not _int(now):
        raise GenesisError("invalid argument")
    genesis_id = id_source() if callable(id_source) else uuid.uuid4().hex
    if not (isinstance(genesis_id, str) and GENESIS_ID.fullmatch(genesis_id)):
        raise GenesisError("invalid argument")
    body = {"version": 1, "genesis_id": genesis_id, "repository_id": target["repository_id"],
            "repository": target["repository"], "created_at": now}
    record = {**body, "digest": _digest(body)}
    try:
        _directory_path(state_root).mkdir(mode=0o700, parents=True, exist_ok=True)
        with open_directory(_directory_path(state_root)) as directory:
            metadata = os.fstat(directory)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise GenesisError("unreadable")
            try:
                write_private(directory, RECORD_NAME, _encode(record), replace=False)
            except FileExistsError:
                raise GenesisError("already exists") from None
    except (OSError, ValidationError):
        raise GenesisError("unreadable") from None
    return dict(record)


def verify(state_root, target):
    """The validated genesis record for this target. Never creates, repairs or rewrites anything.

    Raises GenesisError: `absent` (no record, or no directory: a lost tree or never created),
    `unreadable` (corrupt, wrong shape, wrong digest, not an owner-only regular file) or
    `target mismatch`."""
    target = _target(target)
    try:
        with open_directory(_directory_path(state_root)) as directory:
            metadata = os.fstat(directory)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise GenesisError("unreadable")
            record = json.loads(read_regular(directory, RECORD_NAME, MAX_BYTES, private=True))
    except FileNotFoundError:
        raise GenesisError("absent") from None
    except (OSError, ValueError, ValidationError):
        raise GenesisError("unreadable") from None
    if not _valid_record(record):
        raise GenesisError("unreadable")
    if record["repository_id"] != target["repository_id"] or record["repository"] != target["repository"]:
        raise GenesisError("target mismatch")
    return dict(record)


def check_loss(state_root, target, *, pause):
    """Verify genesis; when it is lost, corrupt or for another target, pause through the injected callable.

    `pause(kind)` is called ONCE with the shared failure kind `genesis lost`; the caller decides what
    that touches (a real caller hands in a function that reports the shared failure to the controller
    claim). This function writes nothing itself and never recreates the record: a record that is gone
    stays gone. Returns {"ok": True, "genesis_id": ...} or {"ok": False, "category": ..., "paused": True}."""
    if not callable(pause):
        raise GenesisError("invalid argument")
    try:
        record = verify(state_root, target)
    except GenesisError as error:
        if error.category == "invalid argument":
            raise
        try:
            pause(GENESIS_LOST)
        except Exception:
            raise GenesisError("pause failed") from None
        return {"ok": False, "category": error.category, "paused": True}
    return {"ok": True, "genesis_id": record["genesis_id"]}


# ---- consistency of every local record family with the genesis (AC-312, DR-09; plan 08-06 task 2) ----

DIVERGENCE = "state divergence"  # the shared failure kind the claim classifies (a test pins the two equal)
FAMILIES = ("claim", "store", "authority", "registry")
# Family-level references: a family that holds records needs these families to exist. A family with records
# whose referenced family is gone is divergence (a lost tombstone store beside authority records is the case).
FAMILY_REFERENCES = {"store": ("claim",), "authority": ("claim", "store"),
                     "registry": ("claim", "store", "authority")}
# Per-job references: a job with records in the first family needs a record for that job in the second.
# Only families whose records are never removed by normal operation are named: a nomination tombstone is
# pruned by design, so the store is deliberately NOT a per-job target.
JOB_REFERENCES = (("registry", "authority"),)
FINDING_PROBLEMS = ("unreadable", "genesis mismatch", "missing family", "missing job record")


def _read_family(reader):
    """One family reading, or None when the reader fails (an unreadable family). Readers are read-only."""
    try:
        reading = reader()
    except Exception:
        return None
    if not (isinstance(reading, dict) and set(reading) == {"present", "records"}
            and type(reading["present"]) is bool and isinstance(reading["records"], list)):
        return None
    return reading


def check_consistency(state_root, target, *, families, pause):
    """Compare the genesis id of every local record family with the genesis; pause the affected jobs.

    `families` maps each of FAMILIES to a read-only reader that returns {"present": bool, "records":
    [{"job": job id or None, "genesis_id": id or None, "compare": bool}]} (the readers belong to the family
    modules and are handed in, so this module imports none of them). A family is DIVERGENT when its reader
    fails, when a compared record carries any id other than the genesis (a headerless record included), or
    when it is missing while another family's records reference it (FAMILY_REFERENCES, JOB_REFERENCES).
    A genesis that cannot be verified is itself loss and pauses everything known.

    Nothing is written, selected, repaired or deleted: the readers read, this function compares, and the only
    effect is ONE call `pause(kind, jobs)` with the shared kind `genesis lost` or `state divergence` and the
    sorted affected job ids (every job any readable family knows when the finding names no job).
    Returns {"ok": True, "genesis_id": id} or {"ok": False, "paused": True, "jobs": [...],
    "findings": [{"family", "problem"}...]} with fixed vocabulary only. LOCAL FILES ONLY: divergence
    between hosts is not provable offline and stays UNKNOWN (U-04)."""
    if not callable(pause) or not isinstance(families, dict) or set(families) != set(FAMILIES) \
            or not all(callable(reader) for reader in families.values()):
        raise GenesisError("invalid argument")
    readings = {name: _read_family(families[name]) for name in FAMILIES}
    known = sorted({record["job"] for reading in readings.values() if reading
                    for record in reading["records"]
                    if isinstance(record, dict) and isinstance(record.get("job"), str)})
    try:
        genesis_id = verify(state_root, target)["genesis_id"]
    except GenesisError as error:
        if error.category == "invalid argument":
            raise
        try:
            pause(GENESIS_LOST, list(known))
        except Exception:
            raise GenesisError("pause failed") from None
        return {"ok": False, "paused": True, "jobs": known, "findings": [{"family": "genesis",
                                                                           "problem": error.category}]}
    findings, affected, everyone = [], set(), False

    def jobs_of(name):
        reading = readings.get(name)
        return {record["job"] for record in reading["records"]
                if isinstance(record, dict) and isinstance(record.get("job"), str)} if reading else set()

    def has_records(name):
        reading = readings.get(name)
        return bool(reading and reading["present"] and reading["records"])

    for name in FAMILIES:
        reading = readings[name]
        if reading is None:
            findings.append({"family": name, "problem": "unreadable"})
            everyone = True
            continue
        if not reading["present"]:
            referrers = [other for other, needs in FAMILY_REFERENCES.items() if name in needs
                         and has_records(other)]
            if referrers:
                findings.append({"family": name, "problem": "missing family"})
                for other in referrers:
                    named = jobs_of(other)
                    affected |= named
                    everyone = everyone or not named
            continue
        for record in reading["records"]:
            if not (isinstance(record, dict) and record.get("compare") is True):
                continue
            if record.get("genesis_id") != genesis_id:
                if {"family": name, "problem": "genesis mismatch"} not in findings:
                    findings.append({"family": name, "problem": "genesis mismatch"})
                if isinstance(record.get("job"), str):
                    affected.add(record["job"])
                else:
                    everyone = True
    for source, target_family in JOB_REFERENCES:
        if readings.get(target_family) and readings[target_family]["present"]:
            orphans = jobs_of(source) - jobs_of(target_family)
            if orphans:
                findings.append({"family": target_family, "problem": "missing job record"})
                affected |= orphans
    if not findings:
        return {"ok": True, "genesis_id": genesis_id}
    jobs = list(known) if everyone else sorted(affected)
    try:
        pause(DIVERGENCE, list(jobs))
    except Exception:
        raise GenesisError("pause failed") from None
    return {"ok": False, "paused": True, "jobs": jobs, "findings": findings}
