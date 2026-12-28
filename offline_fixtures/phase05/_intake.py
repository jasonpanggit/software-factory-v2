"""Synthetic nomination admission and durable fixture state."""

import copy
import fcntl
import json
import os
import re
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path

from _report import EvidenceUnknown


IDENTIFIER = re.compile(r"[0-9a-f]{8}\Z")
MAX_STATE_BYTES = 1024 * 1024
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
AUDIT_REASONS = frozenset({
    "EVENT", "TARGET", "PROVENANCE", "COMMAND", "PR_COMMENT", "ROLE",
    "ALLOWLIST", "PERMISSION_UNKNOWN", "ORIGINAL_CHANGED", "ORIGINAL_MISSING",
})
TERMINAL = frozenset({"DONE", "FAILED"})


class StoreError(Exception):
    pass


class StoreConflict(StoreError):
    pass


@dataclass
class VirginObservation:
    directory: str
    target_id: str
    consumed: bool = False


@dataclass(frozen=True)
class AdmissionResult:
    verdict: str
    reason: str
    request_id: str | None = None
    job_id: str | None = None


def _owner_private(metadata):
    return metadata.st_uid == os.getuid() and metadata.st_mode & 0o077 == 0


class FixtureStore:
    """Atomic, target-scoped fixture record with explicit exclusive genesis."""

    def __init__(self, directory, target_id):
        if not isinstance(target_id, str) or not IDENTIFIER.fullmatch(target_id):
            raise StoreError("invalid synthetic target")
        requested = Path(directory)
        try:
            metadata = requested.lstat()
            canonical = requested.resolve(strict=True)
        except OSError as exc:
            raise StoreError("fixture directory is unavailable") from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise StoreError("fixture directory must be a real directory")
        if canonical != requested.absolute():
            raise StoreError("fixture directory must be canonical")
        if not _owner_private(metadata):
            raise StoreError("fixture directory must be owner-only")
        self.directory = canonical
        self.target_id = target_id
        self._lock_path = self.directory / "target.lock"
        self._state_path = self.directory / "state.json"
        self._genesis_path = self.directory / "genesis-used"

    @classmethod
    def observe_virgin(cls, directory, target_id):
        store = cls(directory, target_id)
        try:
            entries = tuple(store.directory.iterdir())
        except OSError as exc:
            raise StoreError("virgin observation is unavailable") from exc
        if entries:
            raise StoreError("fixture target is not virgin")
        return VirginObservation(str(store.directory), target_id)

    def initialize(self, observation):
        if (not isinstance(observation, VirginObservation) or observation.consumed
                or observation.directory != str(self.directory)
                or observation.target_id != self.target_id):
            raise StoreError("explicit virgin observation is required")
        observation.consumed = True
        with self._locked(create=True):
            marker_fd = -1
            try:
                marker_fd = os.open(
                    self._genesis_path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                )
                with os.fdopen(marker_fd, "wb") as marker:
                    marker.write(b"phase05-genesis-used\n")
                    marker.flush()
                    os.fsync(marker.fileno())
                state = self._empty_state()
                self._write_state(state, exclusive=True)
                self._sync_directory()
            except FileExistsError as exc:
                raise StoreError("fixture genesis already consumed") from exc
            except OSError as exc:
                raise StoreError("fixture genesis could not be confirmed") from exc
        return self.snapshot()

    def _empty_state(self):
        return {
            "version": 1,
            "target_id": self.target_id,
            "revision": 0,
            "requests": {},
            "request_keys": {},
            "jobs": {},
            "terminal_watermarks": {},
            "audits": [],
            "quarantine": [],
            "hints": [],
            "hint_cursor": 0,
            "shared_safety": None,
        }

    def _locked(self, create=False):
        return _StoreLock(self, create)

    def _sync_directory(self):
        fd = os.open(self.directory, DIR_FLAGS)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _read_state(self):
        try:
            fd = os.open(
                self._state_path,
                os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
            )
        except OSError as exc:
            raise StoreError("fixture state is unavailable") from exc
        with os.fdopen(fd, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if (not stat.S_ISREG(metadata.st_mode) or not _owner_private(metadata)
                    or metadata.st_size > MAX_STATE_BYTES):
                raise StoreError("fixture state is invalid")
            raw = stream.read(MAX_STATE_BYTES + 1)
        if len(raw) > MAX_STATE_BYTES:
            raise StoreError("fixture state is invalid")
        try:
            state = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise StoreError("fixture state is invalid") from exc
        if (not isinstance(state, dict) or state.get("version") != 1
                or state.get("target_id") != self.target_id
                or type(state.get("revision")) is not int
                or state["revision"] < 0):
            raise StoreError("fixture state is invalid")
        return state

    def _write_state(self, state, exclusive=False):
        data = (json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n").encode()
        if len(data) > MAX_STATE_BYTES:
            raise StoreError("fixture state exceeds its limit")
        if exclusive:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            try:
                fd = os.open(self._state_path, flags, 0o600)
            except OSError as exc:
                raise StoreError("fixture genesis state conflicts") from exc
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            return
        temporary = self.directory / f".state-{uuid.uuid4().hex}"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        try:
            fd = os.open(temporary, flags, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            metadata = self._state_path.lstat()
            if not stat.S_ISREG(metadata.st_mode) or not _owner_private(metadata):
                raise StoreError("fixture state path is unsafe")
            os.replace(temporary, self._state_path)
            self._sync_directory()
        except OSError as exc:
            raise StoreError("fixture state write could not be confirmed") from exc
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def snapshot(self):
        return self._read_state()

    def update(self, operation, expected_revision=None):
        if not callable(operation):
            raise StoreError("fixture update must be callable")
        with self._locked():
            current = self._read_state()
            if (expected_revision is not None
                    and current["revision"] != expected_revision):
                raise StoreConflict("fixture revision changed")
            updated = copy.deepcopy(current)
            result, changed = operation(updated)
            if changed:
                updated["revision"] = current["revision"] + 1
                self._write_state(updated)
            return result, copy.deepcopy(updated)


class _StoreLock:
    def __init__(self, store, create):
        self.store = store
        self.create = create
        self.fd = None

    def __enter__(self):
        flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
        if self.create:
            flags |= os.O_CREAT
        try:
            self.fd = os.open(self.store._lock_path, flags, 0o600)
            metadata = os.fstat(self.fd)
            if not stat.S_ISREG(metadata.st_mode) or not _owner_private(metadata):
                raise StoreError("fixture lock is unsafe")
            fcntl.flock(self.fd, fcntl.LOCK_EX)
            return self
        except (OSError, StoreError) as exc:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            if isinstance(exc, StoreError):
                raise
            raise StoreError("fixture lock is unavailable") from exc

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
        return False


def _event_fields(event):
    try:
        repository_id = event["repository_id"]
        issue = event["issue"]
        comment = event["comment"]
        actor_id = event["actor_id"]
        issue_id = issue["id"]
        comment_id = comment["id"]
        author_id = comment["author_id"]
        body = comment["body"]
    except (KeyError, TypeError):
        return None
    values = (repository_id, issue_id, comment_id, actor_id, author_id)
    if any(not isinstance(value, str) or not IDENTIFIER.fullmatch(value) for value in values):
        return None
    if not isinstance(body, str):
        return None
    return repository_id, issue_id, comment_id, actor_id, author_id, body


def _eligibility(event, permission, allowlist, target_id):
    if not isinstance(event, dict) or event.get("event_name") != "issue_comment":
        return "EVENT", None
    if event.get("action") != "created":
        return "EVENT", None
    if event.get("deleted") is True:
        return "ORIGINAL_MISSING", None
    if event.get("edited") is True:
        return "ORIGINAL_CHANGED", None
    if not isinstance(event.get("issue"), dict):
        return "TARGET", None
    if "pull_request" in event["issue"]:
        return "PR_COMMENT", None
    fields = _event_fields(event)
    if fields is None:
        return "PROVENANCE", None
    repository_id, issue_id, comment_id, actor_id, author_id, body = fields
    if repository_id != target_id:
        return "TARGET", None
    if actor_id != author_id:
        return "PROVENANCE", None
    if body != "/factory run":
        return "COMMAND", None
    if not isinstance(permission, dict) or permission.get("state") != "known":
        return "PERMISSION_UNKNOWN", None
    if (permission.get("repository_id") != repository_id
            or permission.get("issue_id") != issue_id
            or permission.get("actor_id") != actor_id):
        return "PERMISSION_UNKNOWN", None
    if permission.get("role") not in {"write", "maintain", "admin"}:
        return "ROLE", None
    if not isinstance(allowlist, (set, frozenset, tuple, list)) or actor_id not in allowlist:
        return "ALLOWLIST", None
    ordinal = event.get("created_ordinal")
    if type(ordinal) is not int or ordinal < 0:
        return "PROVENANCE", None
    return None, (repository_id, issue_id, comment_id, actor_id, body, ordinal)


def _audit(state, reason):
    if reason not in AUDIT_REASONS:
        reason = "EVENT"
    state["audits"].append({"reason": reason})
    state["audits"] = state["audits"][-2:]


def _request_key(repository_id, issue_id, comment_id):
    return f"{repository_id}:{issue_id}:{comment_id}"


def _identity(prefix, repository_id, issue_id, comment_id, actor_id):
    return f"{prefix}-{repository_id}-{issue_id}-{comment_id}-{actor_id}"


def admit_nomination(store, event, permission, allowlist):
    """Persist one synthetic nomination or a bounded local rejection audit."""
    reason, fields = _eligibility(event, permission, allowlist, store.target_id)

    def apply(state):
        if reason is not None:
            _audit(state, reason)
            return AdmissionResult("REJECTED", reason), True

        repository_id, issue_id, comment_id, actor_id, body, ordinal = fields
        key = _request_key(repository_id, issue_id, comment_id)
        previous_id = state["request_keys"].get(key)
        if previous_id is not None:
            previous = state["requests"][previous_id]
            if previous["actor_id"] != actor_id:
                _audit(state, "PROVENANCE")
                return AdmissionResult("REJECTED", "PROVENANCE"), True
            return AdmissionResult("DUPLICATE", "DUPLICATE",
                                   previous_id, previous.get("job_id")), False

        request_id = _identity("req", repository_id, issue_id, comment_id, actor_id)
        job_id = _identity("job", repository_id, issue_id, comment_id, actor_id)
        issue_key = f"{repository_id}:{issue_id}"
        job = next((value for value in reversed(list(state["jobs"].values()))
                    if value["issue_key"] == issue_key and value["status"] not in TERMINAL), None)
        request = {
            "id": request_id,
            "repository_id": repository_id,
            "issue_id": issue_id,
            "comment_id": comment_id,
            "actor_id": actor_id,
            "body": body,
            "ordinal": ordinal,
            "job_id": None,
            "consumed": False,
            "retired": False,
        }
        state["request_keys"][key] = request_id
        state["requests"][request_id] = request

        if job is not None:
            request["job_id"] = job["id"]
            request["consumed"] = True
            if job["status"] == "PAUSED" and job.get("candidate_id") is None:
                pause_ordinal = job.get("pause_ordinal", -1)
                if ordinal > pause_ordinal:
                    job["candidate_id"] = request_id
                    request["consumed"] = False
                    return AdmissionResult("CANDIDATE", "CANDIDATE",
                                           request_id, job["id"]), True
            return AdmissionResult("CONSUMED", "ACTIVE_JOB",
                                   request_id, job["id"]), True

        watermark = state["terminal_watermarks"].get(issue_key)
        if watermark is not None and ordinal <= watermark:
            request["consumed"] = True
            return AdmissionResult("CONSUMED", "BEFORE_TERMINAL",
                                   request_id, None), True

        request["job_id"] = job_id
        state["jobs"][job_id] = {
            "id": job_id,
            "issue_key": issue_key,
            "request_id": request_id,
            "status": "QUEUED",
            "stage": "INTAKE",
            "candidate_id": None,
            "pause_ordinal": None,
            "step": 0,
            "owner": None,
            "in_flight": None,
            "attempts": [],
            "retry_count": 0,
            "result": None,
        }
        return AdmissionResult("ACCEPTED", "NOMINATED", request_id, job_id), True

    result, _ = store.update(apply)
    return result


def revalidate_request(store, request_id, original, permission, allowlist):
    """Re-fetch and re-check the exact original request before protected work."""
    if not isinstance(request_id, str) or not isinstance(original, dict):
        return False
    reason, fields = _eligibility(original, permission, allowlist, store.target_id)
    if reason is not None or fields is None:
        return False
    repository_id, issue_id, comment_id, actor_id, body, ordinal = fields
    if original.get("edited") is True or original.get("deleted") is True:
        return False
    try:
        state = store.snapshot()
        saved = state["requests"][request_id]
    except (StoreError, KeyError, TypeError):
        return False
    return (
        saved["repository_id"] == repository_id
        and saved["issue_id"] == issue_id
        and saved["comment_id"] == comment_id
        and saved["actor_id"] == actor_id
        and saved["body"] == body
        and saved["ordinal"] == ordinal
        and saved["id"] == request_id
    )
