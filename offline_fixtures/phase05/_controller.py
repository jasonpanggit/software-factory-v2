"""Fixture-only controller, effect recorder boundary, and wake-up observer."""

import copy
import fcntl
import json
import os
import stat
import uuid
from pathlib import Path

from _intake import StoreConflict, StoreError, revalidate_request


TERMINAL = frozenset({"DONE", "FAILED"})
PAUSING_REASONS = frozenset({
    "PERMISSION_LOST", "SHARED_AUTHORITY_UNKNOWN", "REPOSITORY_SAFETY_UNKNOWN",
    "OUTCOME_UNKNOWN",
})
OBSERVATION_LIMIT = 1
_NO_STALE_OBSERVATIONS = object()


class ControllerRefused(Exception):
    pass


class InjectedStop(Exception):
    pass


def _attempt_id(request_id, step, attempt):
    parts = request_id.split("-")
    if len(parts) != 5 or parts[0] != "req":
        raise ControllerRefused("invalid request identity")
    return "att-" + "-".join(parts[1:]) + f"-{step:02d}-{attempt:02d}"


def _permission_matches(permission, job, effect, step, attempt):
    if not isinstance(permission, dict):
        return False
    request = job["request_id"].split("-")
    actor_id = request[-1]
    return (
        permission.get("state") == "known"
        and permission.get("repository_id") == request[1]
        and permission.get("issue_id") == request[2]
        and permission.get("actor_id") == actor_id
        and permission.get("job_id") == job["id"]
        and permission.get("effect") == effect
        and type(permission.get("step")) is int
        and permission["step"] == step
        and type(permission.get("attempt")) is int
        and permission["attempt"] == attempt
        and permission.get("role") in {"write", "maintain", "admin"}
        and permission.get("allowlisted") is True
    )


class FixtureController:
    """Operate one synthetic host and invoke only an explicitly injected recorder."""

    def __init__(self, store, owner, recorder=None):
        if owner not in {"LOCAL", "ACTIONS"}:
            raise ControllerRefused("invalid fixture owner")
        self.store = store
        self.owner = owner
        self.recorder = recorder
        self._observation_path = store.directory / "observations.json"
        self._observation_lock = store.directory / "observations.lock"

    def _pause(self, job_id, reason, ordinal):
        if reason not in PAUSING_REASONS:
            reason = "PERMISSION_LOST"

        def apply(state):
            job = state["jobs"].get(job_id)
            if job is None or job["status"] in TERMINAL:
                return False, False
            job["status"] = "PAUSED"
            job["pause_ordinal"] = ordinal
            job["pause_reason"] = reason
            return True, True

        return self.store.update(apply)[0]

    def dispatch_effect(self, job_id, original, permission, allowlist,
                        effect="step", outcome="confirmed", stop_after=None,
                        observed_ordinal=None,
                        stale_observations=_NO_STALE_OBSERVATIONS):
        if stale_observations is not _NO_STALE_OBSERVATIONS:
            allowed_names = {
                "timeout", "lease_expired", "heartbeat_at",
                "actions_concurrency_available",
            }
            if type(stale_observations) is not dict or not stale_observations:
                raise ControllerRefused("invalid stale observations")
            if any(type(name) is not str or name not in allowed_names
                   for name in stale_observations):
                raise ControllerRefused("invalid stale observation name")
            for name, value in stale_observations.items():
                if name in {
                    "timeout", "lease_expired",
                    "actions_concurrency_available",
                }:
                    if type(value) is not bool:
                        raise ControllerRefused("invalid stale observation value")
                elif (not isinstance(value, str) or not value
                      or len(value) > 64):
                    raise ControllerRefused("invalid stale observation value")
        if self.recorder is None or not callable(self.recorder):
            raise ControllerRefused("recording stub is required")
        if outcome not in {"confirmed", "retryable_failure", "unknown"}:
            raise ControllerRefused("unsupported fixture outcome")
        snapshot = self.store.snapshot()
        job = snapshot["jobs"].get(job_id)
        if job is None or job["status"] in TERMINAL:
            raise ControllerRefused("job is not executable")
        if job["in_flight"] is not None:
            return {"verdict": "UNKNOWN", "reason": "OUTCOME_UNKNOWN"}
        if job["status"] == "PAUSED":
            return {"verdict": "PAUSED",
                    "reason": job.get("pause_reason") or "PERMISSION_LOST"}
        if not revalidate_request(
                self.store, job["request_id"], original, permission, allowlist):
            self._pause(job_id, "PERMISSION_LOST",
                        observed_ordinal if type(observed_ordinal) is int else
                        original.get("created_ordinal", -1)
                        if isinstance(original, dict) else -1)
            return {"verdict": "PAUSED", "reason": "PERMISSION_LOST"}

        attempt_number = sum(
            1 for item in job["attempts"]
            if item.get("step") == job["step"] + 1
        ) + 1
        step_number = job["step"] + 1
        if attempt_number > 2:
            raise ControllerRefused("retry limit reached")
        if not _permission_matches(
                permission, job, effect, step_number, attempt_number):
            self._pause(job_id, "PERMISSION_LOST",
                        observed_ordinal if type(observed_ordinal) is int else
                        original.get("created_ordinal", -1))
            return {"verdict": "PAUSED", "reason": "PERMISSION_LOST"}
        if snapshot.get("shared_safety") is not None:
            return {"verdict": "PAUSED", "reason": "SHARED_AUTHORITY_UNKNOWN"}

        active = [
            item for item in snapshot["jobs"].values()
            if item["status"] not in TERMINAL
            and (item["status"] == "EXECUTING" or item["in_flight"] is not None)
        ]
        if any(item["id"] != job_id for item in active):
            return {"verdict": "DEFERRED", "reason": "CONTROLLER_BUSY"}
        if job["owner"] not in (None, self.owner):
            return {"verdict": "DEFERRED", "reason": "OTHER_OWNER"}

        attempt = _attempt_id(job["request_id"], step_number, attempt_number)

        def reserve(state):
            current = state["jobs"].get(job_id)
            if current is None or current["status"] in TERMINAL:
                raise ControllerRefused("job is not executable")
            if current["in_flight"] is not None:
                return None, False
            if current["owner"] not in (None, self.owner):
                return None, False
            other_active = [
                item for item in state["jobs"].values()
                if item["id"] != job_id and item["status"] not in TERMINAL
                and (item["status"] == "EXECUTING" or item["in_flight"] is not None)
            ]
            if other_active or state.get("shared_safety") is not None:
                return None, False
            current["owner"] = self.owner
            current["status"] = "EXECUTING"
            current["stage"] = "EXECUTING"
            current["result"] = "UNKNOWN"
            current["in_flight"] = {
                "attempt_id": attempt,
                "owner": self.owner,
                "effect": effect,
                "step": step_number,
                "attempt": attempt_number,
                "outcome": "UNKNOWN",
            }
            current["attempts"].append({
                "attempt_id": attempt,
                "owner": self.owner,
                "effect": effect,
                "step": step_number,
                "attempt": attempt_number,
                "outcome": "UNKNOWN",
            })
            if stop_after == "reservation":
                current["status"] = "PAUSED"
                current["pause_reason"] = "OUTCOME_UNKNOWN"
            return attempt, True

        try:
            reserved, _ = self.store.update(
                reserve, expected_revision=snapshot["revision"]
            )
        except StoreConflict:
            return {"verdict": "DEFERRED", "reason": "STALE_REVISION"}
        if reserved is None:
            return {"verdict": "DEFERRED", "reason": "CONTROLLER_BUSY"}
        if stop_after == "reservation":
            raise InjectedStop("reservation persisted")

        self.recorder(attempt)
        if stop_after == "recorder":
            self._pause(job_id, "OUTCOME_UNKNOWN",
                        observed_ordinal if type(observed_ordinal) is int else
                        original.get("created_ordinal", -1))
            raise InjectedStop("recorder call persisted")
        if outcome == "unknown":
            self._pause(job_id, "OUTCOME_UNKNOWN",
                        observed_ordinal if type(observed_ordinal) is int else
                        original.get("created_ordinal", -1))
            return {"verdict": "UNKNOWN", "reason": "OUTCOME_UNKNOWN",
                    "attempt_id": attempt}

        def confirm(state):
            current = state["jobs"][job_id]
            flight = current["in_flight"]
            if (not isinstance(flight, dict) or flight["attempt_id"] != attempt
                    or flight["owner"] != self.owner):
                raise ControllerRefused("effect binding changed")
            current["in_flight"] = None
            flight["outcome"] = outcome
            current["attempts"][-1]["outcome"] = outcome
            if outcome == "confirmed":
                current["step"] = step_number
                current["result"] = "CONFIRMED"
                current["status"] = "RUNNING"
            else:
                current["retry_count"] += 1
                current["result"] = "CONFIRMED_RETRYABLE_FAILURE"
                current["status"] = "RUNNING"
            return attempt, True

        self.store.update(confirm)
        return {"verdict": "CONFIRMED", "reason": outcome.upper(),
                "attempt_id": attempt}

    def observe_result(self, job_id, attempt_id, owner, outcome):
        if outcome not in {"confirmed", "retryable_failure", "unknown"}:
            return False
        snapshot = self.store.snapshot()
        job = snapshot["jobs"].get(job_id)
        if (job is None or not isinstance(job.get("in_flight"), dict)
                or job["in_flight"].get("attempt_id") != attempt_id
                or job["in_flight"].get("owner") != owner
                or owner != self.owner):
            self._append_observation("quarantine", {
                "category": "LATE_OR_WRONG_OWNER",
                "attempt_id": attempt_id if isinstance(attempt_id, str) else None,
            })
            return False
        if outcome == "unknown":
            return False
        flight = job["in_flight"]

        def apply(state):
            current = state["jobs"][job_id]
            if (current.get("in_flight") != flight
                    or current["in_flight"]["attempt_id"] != attempt_id):
                return False, False
            current["in_flight"] = None
            for record in reversed(current["attempts"]):
                if record["attempt_id"] == attempt_id:
                    record["outcome"] = outcome
                    break
            if outcome == "confirmed":
                current["step"] = flight["step"]
                current["status"] = "RUNNING"
                current["result"] = "CONFIRMED"
            else:
                current["retry_count"] += 1
                current["status"] = "RUNNING"
                current["result"] = "CONFIRMED_RETRYABLE_FAILURE"
            return True, True

        return self.store.update(apply)[0]

    def pause_job(self, job_id, ordinal, reason="PERMISSION_LOST"):
        return self._pause(job_id, reason, ordinal)

    def resume_job(self, job_id, original, candidate, permission, allowlist):
        snapshot = self.store.snapshot()
        job = snapshot["jobs"].get(job_id)
        if (job is None or job["status"] != "PAUSED"
                or job["in_flight"] is not None
                or job.get("candidate_id") is None
                or job["candidate_id"] != candidate.get("request_id")):
            return False
        if (not revalidate_request(
                self.store, job["request_id"], original, permission, allowlist)
                or not revalidate_request(
                    self.store, job["candidate_id"], candidate.get("event"),
                    permission, allowlist)):
            return False

        def apply(state):
            current = state["jobs"][job_id]
            if (current["status"] != "PAUSED" or current["in_flight"] is not None
                    or current.get("candidate_id") != job["candidate_id"]):
                return False, False
            current["status"] = "RUNNING"
            current["candidate_id"] = None
            current["pause_ordinal"] = None
            current["pause_reason"] = None
            state["requests"][job["candidate_id"]]["consumed"] = True
            state["requests"][job["candidate_id"]]["retired"] = True
            return True, True

        return self.store.update(apply)[0]

    def finish_job(self, job_id, terminal_status, ordinal):
        if terminal_status not in TERMINAL or type(ordinal) is not int:
            raise ControllerRefused("invalid terminal observation")

        def apply(state):
            job = state["jobs"].get(job_id)
            if job is None or job["in_flight"] is not None:
                return False, False
            job["status"] = terminal_status
            job["stage"] = terminal_status
            job["result"] = terminal_status
            state["terminal_watermarks"][job["issue_key"]] = ordinal
            return True, True

        return self.store.update(apply)[0]

    def set_shared_safety(self, reason):
        if reason not in {
                "AUTHORITY_UNKNOWN", "REPOSITORY_SAFETY_UNKNOWN", "DIVERGENCE", None}:
            raise ControllerRefused("invalid shared safety state")

        def apply(state):
            state["shared_safety"] = reason
            if reason is not None:
                for job in state["jobs"].values():
                    if job["status"] not in TERMINAL:
                        job["status"] = "PAUSED"
                        job["pause_reason"] = "SHARED_AUTHORITY_UNKNOWN"
            return True, True

        return self.store.update(apply)[0]

    def detect_divergence(self, authoritative, competing):
        if authoritative == competing:
            return True
        self.set_shared_safety("DIVERGENCE")
        self._append_observation("divergence", {"category": "STATE_DIVERGENCE"})
        return False

    def add_hints(self, hint_ids):
        if (not isinstance(hint_ids, list) or len(hint_ids) > 2
                or any(not isinstance(value, str) for value in hint_ids)):
            raise ControllerRefused("invalid observation hints")
        self._append_observation("hints", hint_ids, replace=True)

    def reconcile_wake_up(self):
        data = self._read_observation()
        hints = data.get("hints", [])
        cursor = data.get("cursor", 0)
        if cursor >= len(hints):
            return {"observed": None, "outcome": "EMPTY", "remaining": False}
        observed = hints[cursor]
        data["cursor"] = cursor + 1
        self._write_observation(data)
        state = self.store.snapshot()
        known = any(
            item["attempt_id"] == observed and item["outcome"] != "UNKNOWN"
            for job in state["jobs"].values() for item in job["attempts"]
        )
        return {
            "observed": observed,
            "outcome": "CONFIRMED" if known else "UNKNOWN",
            "remaining": data["cursor"] < len(hints),
        }

    def _read_observation(self):
        with self._observation_lock_guard():
            try:
                fd = os.open(
                    self._observation_path,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                )
            except FileNotFoundError:
                return {"hints": [], "cursor": 0, "quarantine": []}
            except OSError as exc:
                raise ControllerRefused("observation store unavailable") from exc
            with os.fdopen(fd, "rb") as stream:
                metadata = os.fstat(stream.fileno())
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                    raise ControllerRefused("observation store is unsafe")
                try:
                    value = json.loads(stream.read(65537))
                except (ValueError, UnicodeDecodeError) as exc:
                    raise ControllerRefused("observation store invalid") from exc
            if not isinstance(value, dict):
                raise ControllerRefused("observation store invalid")
            return value

    def _write_observation(self, data):
        encoded = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
        temporary = self.store.directory / f".observation-{uuid.uuid4().hex}"
        with self._observation_lock_guard():
            fd = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
            )
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                if self._observation_path.exists():
                    metadata = self._observation_path.lstat()
                    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                        raise ControllerRefused("observation store is unsafe")
                    os.replace(temporary, self._observation_path)
                else:
                    os.link(temporary, self._observation_path)
                directory_fd = os.open(self.store.directory, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError as exc:
                raise ControllerRefused("observation write unconfirmed") from exc
            finally:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass

    def _append_observation(self, key, value, replace=False):
        data = self._read_observation()
        if replace:
            data[key] = value
        else:
            data.setdefault(key, []).append(value)
        self._write_observation(data)

    def _observation_lock_guard(self):
        return _ObservationLock(self._observation_lock)


class _ObservationLock:
    def __init__(self, path):
        self.path = path
        self.fd = None

    def __enter__(self):
        try:
            self.fd = os.open(
                self.path,
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
            )
            metadata = os.fstat(self.fd)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                raise ControllerRefused("observation lock is unsafe")
            fcntl.flock(self.fd, fcntl.LOCK_EX)
            return self
        except OSError as exc:
            if self.fd is not None:
                os.close(self.fd)
            raise ControllerRefused("observation lock unavailable") from exc

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
        return False
