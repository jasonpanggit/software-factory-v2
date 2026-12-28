"""Isolated reservation experiment, not an authorization or factory integration.

The fixture exercises file barriers and an invocation-local capability. It
does not validate actual run/job locks or prevent rollback by the same user.
It must not be used to release real capacity or execute factory actions.
"""

import base64
import fcntl
import hashlib
import json
import os
import re
import stat
import uuid
from contextlib import ExitStack
from pathlib import Path


class Refused(Exception):
    pass


def _require(condition):
    if not condition:
        raise Refused("fixture disposition refused")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _object(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError) as exc:
        raise Refused("fixture disposition refused") from exc
    _require(isinstance(value, dict))
    return value


def _read_synced(directory, name):
    """Read an owner-only file and perform fresh file/directory barriers."""
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        _require(stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid()
                 and before.st_mode & 0o077 == 0 and before.st_size <= 1024 * 1024)
        raw = stream.read(1024 * 1024 + 1)
        _require(len(raw) <= 1024 * 1024)
        os.fsync(stream.fileno())
        after = os.fstat(stream.fileno())
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
        _require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                 == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                 and (after.st_dev, after.st_ino) == (current.st_dev, current.st_ino))
    os.fsync(directory)
    return raw


def _replace_synced(directory, name, value):
    temporary = ".fixture-" + uuid.uuid4().hex
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(_encoded(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


class FixtureJournal:
    """Exercise one reservation under fabricated locks; never use on real state."""

    def __init__(self, directory, lock_paths, expected_decision_digest):
        self.directory = Path(directory)
        self.lock_paths = tuple(Path(path) for path in lock_paths)
        self.expected = expected_decision_digest
        self.stack = ExitStack()
        self.dirfd = None
        self.token = None
        self.fake_action = None
        self.fake_subject = None
        self.ack_confirmed = False
        self.dead = False

    def __enter__(self):
        try:
            _require(len(self.lock_paths) == 4 and len(set(self.lock_paths)) == 4)
            for path in self.lock_paths:
                fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
                self.stack.callback(os.close, fd)
                _require(stat.S_ISREG(os.fstat(fd).st_mode))
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.dirfd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self.stack.callback(os.close, self.dirfd)
            return self
        except (OSError, Refused) as exc:
            self.stack.close()
            raise Refused("fixture disposition refused") from exc

    def __exit__(self, *_args):
        self.dead = True
        self.token = None
        self.fake_action = None
        self.stack.close()

    def _read(self):
        _require(not self.dead and self.dirfd is not None)
        try:
            record = _object(_read_synced(self.dirfd, "record.json"))
            archive_raw = _read_synced(self.dirfd, "archive.json")
            archive = _object(archive_raw)
            decision = record.get("decision")
            _require(set(record) == {"decision", "state", "attempt", "ack"}
                     and isinstance(decision, dict)
                     and set(decision) == {"checkout", "operator", "repository", "old", "target",
                                           "archive_sha", "accept_overlap", "accept_unknown_usage"}
                     and all(isinstance(decision[key], str) and decision[key]
                             for key in ("checkout", "operator", "repository"))
                     and decision["accept_overlap"] is True
                     and decision["accept_unknown_usage"] is True
                     and _digest(_encoded(decision)) == self.expected
                     and decision["archive_sha"] == _digest(archive_raw))
            old, target = decision["old"], decision["target"]
            _require(isinstance(old, dict) and isinstance(target, dict)
                     and set(old) == {"job", "run", "action", "action_sha", "issue", "job_sha", "run_sha"}
                     and set(target) == {"job", "run", "issue", "issue_sha"}
                     and all(isinstance(item.get(key), str) and item[key]
                             for item, keys in ((old, ("job", "run", "action", "action_sha", "job_sha", "run_sha")),
                                                (target, ("job", "run", "issue_sha")))
                             for key in keys)
                     and type(old["issue"]) is int and type(target["issue"]) is int
                     and old["issue"] > 0 and target["issue"] > 0
                     and old["issue"] != target["issue"] and old["job"] != target["job"]
                     and old["run"] != target["run"]
                     and all(re.fullmatch(r"[a-f0-9]{64}", digest) for digest in
                             (old["action_sha"], old["job_sha"], old["run_sha"],
                              target["issue_sha"], decision["archive_sha"]))
                     and set(archive) == {"old_job", "old_run"})
            old_job = base64.b64decode(archive["old_job"], validate=True)
            old_run = base64.b64decode(archive["old_run"], validate=True)
            _require(_digest(old_job) == old["job_sha"] and _digest(old_run) == old["run_sha"])
            if record["state"] == "AVAILABLE":
                _require(record["attempt"] is None and record["ack"] is None)
            else:
                _require(record["state"] == "RESERVED" and isinstance(record["attempt"], str)
                         and re.fullmatch(r"[a-f0-9]{32}", record["attempt"])
                         and (record["ack"] is None or isinstance(record["ack"], dict)))
                if record["ack"] is not None:
                    _require(set(record["ack"]) == {"job_sha", "issue_sha"}
                             and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)
                                     for value in record["ack"].values())
                             and record["ack"]["issue_sha"] == target["issue_sha"])
            return record
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise Refused("fixture disposition refused") from exc

    def reserve(self, *, old_job, old_run, predicted_job, target_exists):
        """Permanently spend AVAILABLE before any caller-created target directory."""
        try:
            record = self._read()
            old, target = record["decision"]["old"], record["decision"]["target"]
            _require(record["state"] == "AVAILABLE" and self.token is None
                     and _digest(old_job) == old["job_sha"] and _digest(old_run) == old["run_sha"]
                     and predicted_job == target["job"] and target_exists is False)
            record.update(state="RESERVED", attempt=uuid.uuid4().hex)
            _replace_synced(self.dirfd, "record.json", record)
            _require(self._read() == record)
            self.token = object()
            return self.token
        except (OSError, Refused) as exc:
            self.dead = True
            raise Refused("fixture disposition refused") from exc

    def acknowledge(self, token, *, target_job, issue_snapshot):
        """Record a fabricated target only from the same reservation invocation."""
        try:
            _require(token is self.token and token is not None)
            self.token = None
            record = self._read()
            target = record["decision"]["target"]
            job = _object(target_job)
            _require(record["state"] == "RESERVED" and record["ack"] is None
                     and job.get("id") == target["job"] and type(job.get("issue")) is int
                     and job["issue"] == target["issue"]
                     and _digest(issue_snapshot) == target["issue_sha"])
            record["ack"] = {"job_sha": _digest(target_job), "issue_sha": _digest(issue_snapshot)}
            _replace_synced(self.dirfd, "record.json", record)
            _require(self._read() == record)
            self.ack_confirmed = True
        except (OSError, Refused) as exc:
            self.dead = True
            raise Refused("fixture disposition refused") from exc

    def fake_action_approval(self, *, subject, run):
        """Create a synthetic action marker; this is not real authorization."""
        record = self._read()
        target = record["decision"]["target"]
        _require(self.ack_confirmed and record["state"] == "RESERVED" and record["ack"] is not None
                 and subject == target["job"] and run == target["run"])
        self.fake_action = object()
        self.fake_subject = (subject, run)
        return self.fake_action

    def model_busy(self, jobs, *, subject=None, run=None, action=None):
        """Model subject-specific counting only; never authorize real work."""
        _require(isinstance(jobs, list)
                 and all(isinstance(job, dict) and isinstance(job.get("id"), str)
                         and job["id"] and isinstance(job.get("stage"), str) and job["stage"]
                         for job in jobs)
                 and len({job["id"] for job in jobs}) == len(jobs))
        busy = [job["id"] for job in jobs
                if job["stage"] not in {"merged", "rejected", "needs-info", "needs-human"}
                and job["id"] != subject]
        record = self._read()
        old, target = record["decision"]["old"], record["decision"]["target"]
        by_id = {job["id"]: job for job in jobs}
        old_job = by_id.get(old["job"])
        _require(subject != old["job"] and old_job is not None
                 and type(old_job.get("issue")) is int and old_job["issue"] == old["issue"]
                 and old_job["stage"] == "intake")
        if action is None or action is not self.fake_action or self.fake_subject != (subject, run):
            return busy
        target_job = by_id.get(target["job"])
        _require(record["state"] == "RESERVED" and record["ack"] is not None
                 and subject == target["job"] and run == target["run"]
                 and target_job is not None and type(target_job.get("issue")) is int
                 and target_job["issue"] == target["issue"])
        if target_job["stage"] not in {"merged", "rejected"}:
            busy = [job_id for job_id in busy if job_id != old["job"]]
        return busy
