"""Offline exclusive-marker and child-handoff experiment using fabricated files.

The fixture does not verify real run locks, receipt authority, production lock
coordination, or same-user isolation. Later readers may validate observed
acknowledgements with a fresh barrier, without claiming that the original
writer's barrier succeeded. Capacity refusal or a bad payload after the durable
child claim is terminal for this decision; it never authorizes another attempt.
Preview uses a trusted caller snapshot and approval-shaped data; it is read-only
and does not authorize or prove production behavior.
"""

import ast
import base64
import fcntl
import hashlib
import json
import os
import re
import runpy
import secrets
import stat
import uuid
from contextlib import contextmanager
from pathlib import Path


class Refused(Exception):
    pass


class CapacityRefused(Refused):
    pass


def _require(condition):
    if not condition:
        raise Refused("fixture marker refused")


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _job_constant(name):
    source = Path(__file__).resolve().parents[1] / "factory" / "bin" / "job"
    tree = ast.parse(source.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise Refused("fixture marker refused")


def _configured_concurrency():
    factory = Path(__file__).resolve().parents[1] / "factory"
    try:
        load_config = runpy.run_path(str(factory / "bin" / "_config.py"))["load_config"]
        return load_config(factory)["concurrency"]
    except (OSError, ValueError, TypeError, KeyError, ImportError, SyntaxError,
            RuntimeError, SystemExit) as exc:
        raise Refused("fixture marker refused") from exc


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
        raise Refused("fixture marker refused") from exc
    _require(isinstance(value, dict))
    return value


class FixtureMarker:
    """One fake decision and a one-use capability that is never product authority."""

    def __init__(self, directory, expected_decision, *, fault=None):
        self.directory = Path(directory)
        self.expected = expected_decision
        self.fault = fault
        self.dirfd = None
        self.lockfd = None
        self.dead = False

    def _sync(self, fd, label):
        if self.fault is not None:
            self.fault(label)
        os.fsync(fd)

    def __enter__(self):
        try:
            self.dirfd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            self.lockfd = os.open(".fixture.lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                                  dir_fd=self.dirfd)
            metadata = os.fstat(self.lockfd)
            _require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid()
                     and metadata.st_mode & 0o077 == 0)
            fcntl.flock(self.lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return self
        except (OSError, Refused) as exc:
            self._close()
            raise Refused("fixture marker refused") from exc

    def _close(self):
        for name in ("lockfd", "dirfd"):
            fd = getattr(self, name)
            if fd is not None:
                os.close(fd)
                setattr(self, name, None)

    def __exit__(self, *_args):
        self.dead = True
        self._close()

    @contextmanager
    def _creation_lock(self):
        fd = os.open(".factory-create.lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=self.dirfd)
        try:
            metadata = os.fstat(fd)
            _require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid()
                     and metadata.st_mode & 0o077 == 0)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        except CapacityRefused:
            raise
        except (OSError, Refused) as exc:
            raise Refused("fixture marker refused") from exc
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def _read(self, directory, name):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            _require(stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid()
                     and before.st_mode & 0o077 == 0 and before.st_size <= 1024 * 1024)
            data = stream.read(1024 * 1024 + 1)
            _require(len(data) <= 1024 * 1024)
            self._sync(stream.fileno(), "read-file")
            self._sync(directory, "read-dir")
            after = os.fstat(stream.fileno())
            current = os.stat(name, dir_fd=directory, follow_symlinks=False)
            def identity(value):
                return (value.st_dev, value.st_ino, value.st_mode, value.st_uid,
                        value.st_size, value.st_mtime_ns, value.st_ctime_ns)
            _require(identity(before) == identity(after) == identity(current))
        return data

    def _new(self, directory, name, data, label):
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        with os.fdopen(fd, "wb") as stream:
            if self.fault is not None:
                self.fault(label + "-write")
            stream.write(data)
            stream.flush()
            self._sync(stream.fileno(), label + "-file")
        self._sync(directory, label + "-dir")

    def _inputs(self):
        _require(not self.dead and self.dirfd is not None)
        decision_raw = self._read(self.dirfd, "decision.json")
        archive_raw = self._read(self.dirfd, "archive.json")
        old_job_raw = self._read(self.dirfd, "old-job.json")
        old_run_raw = self._read(self.dirfd, "old-run.json")
        issue_raw = self._read(self.dirfd, "new-issue.json")
        decision, archive = _object(decision_raw), _object(archive_raw)
        _require(decision_raw == _encoded(decision) and _digest(decision_raw) == self.expected
                 and set(decision) == {"checkout", "operator", "repository", "decision_id", "old",
                                       "target", "archive_sha", "accept_overlap",
                                       "accept_unknown_usage", "concurrency"}
                 and all(isinstance(decision[key], str) and decision[key]
                         for key in ("checkout", "operator", "repository", "decision_id"))
                 and decision["accept_overlap"] is True and decision["accept_unknown_usage"] is True
                 and type(decision["concurrency"]) is int and decision["concurrency"] > 0
                 and decision["concurrency"] == _configured_concurrency()
                 and decision["archive_sha"] == _digest(archive_raw)
                 and set(archive) == {"old_job", "old_run"})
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
                 and old["issue"] != target["issue"] and old["run"] != target["run"]
                 and old["job"] != target["job"]
                 and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", target["job"])
                 and all(re.fullmatch(r"[a-f0-9]{64}", digest) for digest in
                         (old["action_sha"], old["job_sha"], old["run_sha"],
                          target["issue_sha"], decision["archive_sha"])))
        try:
            archived_job = base64.b64decode(archive["old_job"], validate=True)
            archived_run = base64.b64decode(archive["old_run"], validate=True)
        except (ValueError, TypeError) as exc:
            raise Refused("fixture marker refused") from exc
        job, run, issue = _object(old_job_raw), _object(old_run_raw), _object(issue_raw)
        history = run.get("history")
        _require(archived_job == old_job_raw and archived_run == old_run_raw
                 and _digest(old_job_raw) == old["job_sha"] and _digest(old_run_raw) == old["run_sha"]
                 and job.get("id") == old["job"] and type(job.get("issue")) is int
                 and job["issue"] == old["issue"] and job.get("stage") == "intake"
                 and run.get("id") == old["run"] and run.get("status") == "BLOCKED"
                 and isinstance(history, list) and all(isinstance(entry, dict) for entry in history)
                 and len([entry for entry in history if entry.get("id") == old["action"]]) == 1
                 and any(entry.get("id") == old["action"] and entry.get("digest") == old["action_sha"]
                         and entry.get("outcome") == "uncertain" for entry in history)
                 and _digest(issue_raw) == target["issue_sha"]
                 and type(issue.get("number")) is int and issue["number"] == target["issue"]
                 and isinstance(issue.get("title"), str) and bool(issue["title"].strip())
                 and isinstance(issue.get("body"), str) and bool(issue["body"].strip()))
        return decision

    def _jobs(self):
        return os.open("jobs", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.dirfd)

    @staticmethod
    def _target_absent(jobs, target, *, next_id=False):
        number, slug = target.split("-", 1)
        numbers = []
        for name in os.listdir(jobs):
            match = re.fullmatch(r"([0-9]+)-(.+)", name)
            if match:
                numbers.append(int(match[1]))
                if int(match[1]) == int(number) or match[2] == slug:
                    raise Refused("fixture marker refused")
        if next_id:
            _require(int(number) == max(numbers, default=0) + 1)

    def _existing_job_ids(self, jobs):
        result = []
        not_busy = set(_job_constant("TERMINAL")) | set(_job_constant("WAITING"))
        for name in os.listdir(jobs):
            if re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", name):
                metadata = os.stat(name, dir_fd=jobs, follow_symlinks=False)
                _require(stat.S_ISDIR(metadata.st_mode))
                folder = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                 dir_fd=jobs)
                try:
                    try:
                        job = _object(self._read(folder, "job.json"))
                    except FileNotFoundError:
                        result.append(name)
                        continue
                finally:
                    os.close(folder)
                stage = job.get("stage")
                _require(job.get("id") == name and isinstance(stage, str) and bool(stage))
                if stage not in not_busy:
                    result.append(name)
            elif name[:1].isdigit():
                raise Refused("fixture marker refused")
        return result

    def reserve(self, *, predicted_job):
        """Model a new attempt, assuming separate durable first-use authority.

        Missing marker and target alone do not prove that no earlier attempt or
        effects occurred. This experiment does not validate real run/grant
        history or detect rollback of all its evidence.
        """
        try:
            decision = self._inputs()
            target = decision["target"]["job"]
            _require(predicted_job == target)
            for name in ("reservation.json", "child-claim.json",
                         "capacity-consumed.json", "acknowledgement.json"):
                try:
                    os.stat(name, dir_fd=self.dirfd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                raise Refused("fixture marker refused")
            issue = _object(self._read(self.dirfd, "new-issue.json"))
            slug = "-".join(re.findall(r"[a-z0-9]+", issue["title"].lower())[:4]) or "issue"
            _require(target.split("-", 1)[1] == slug)
            jobs = self._jobs()
            try:
                with self._creation_lock():
                    self._target_absent(jobs, target, next_id=True)
                    secret = os.urandom(32)
                    marker = {"decision_sha": self.expected, "target": target,
                              "attempt": uuid.uuid4().hex,
                              "handoff_sha256": _digest(secret)}
                    self._new(self.dirfd, "reservation.json", _encoded(marker), "reservation")
                    _require(_object(self._read(self.dirfd, "reservation.json")) == marker)
            finally:
                os.close(jobs)
            return secret
        except (OSError, Refused, ValueError, TypeError, KeyError) as exc:
            self.dead = True
            raise Refused("fixture marker refused") from exc

    def _marker(self, decision):
        marker = _object(self._read(self.dirfd, "reservation.json"))
        _require(set(marker) == {"decision_sha", "target", "attempt", "handoff_sha256"}
                 and marker["decision_sha"] == self.expected
                 and marker["target"] == decision["target"]["job"]
                 and isinstance(marker["attempt"], str)
                 and re.fullmatch(r"[a-f0-9]{32}", marker["attempt"])
                 and isinstance(marker["handoff_sha256"], str)
                 and re.fullmatch(r"[a-f0-9]{64}", marker["handoff_sha256"]))
        return marker

    def _child_claim(self, decision, marker, token):
        _require(type(token) is bytes and len(token) == 32)
        token_sha = _digest(token)
        _require(secrets.compare_digest(token_sha, marker["handoff_sha256"]))
        claim = {"decision_sha": self.expected, "attempt": marker["attempt"],
                 "target": decision["target"]["job"], "handoff_sha256": token_sha}
        self._new(self.dirfd, "child-claim.json", _encoded(claim), "child-claim")
        return claim

    def _consume_capacity(self, decision, marker, claim, jobs):
        concurrency = decision["concurrency"]
        consumed = {"decision_sha": self.expected, "attempt": marker["attempt"],
                    "claim_sha256": _digest(_encoded(claim)),
                    "target": decision["target"]["job"],
                    "excluded_job": decision["old"]["job"],
                    "overlap_accepted": decision["accept_overlap"],
                    "concurrency": concurrency}
        self._new(self.dirfd, "capacity-consumed.json", _encoded(consumed), "capacity-consumed")
        current = self._existing_job_ids(jobs)
        _require(decision["old"]["job"] in current
                 and decision["target"]["job"] not in current)
        remaining = [job_id for job_id in current if job_id != decision["old"]["job"]]
        if len(remaining) >= concurrency:
            raise CapacityRefused("fixture capacity refused")
        return consumed

    def _read_consumed(self, decision, marker):
        claim = _object(self._read(self.dirfd, "child-claim.json"))
        _require(set(claim) == {"decision_sha", "attempt", "target", "handoff_sha256"}
                 and claim["decision_sha"] == self.expected
                 and claim["attempt"] == marker["attempt"]
                 and claim["target"] == decision["target"]["job"]
                 and claim["handoff_sha256"] == marker["handoff_sha256"])
        consumed = _object(self._read(self.dirfd, "capacity-consumed.json"))
        _require(set(consumed) == {"decision_sha", "attempt", "claim_sha256", "target",
                                   "excluded_job", "overlap_accepted", "concurrency"}
                 and consumed["decision_sha"] == self.expected
                 and consumed["attempt"] == marker["attempt"]
                 and consumed["claim_sha256"] == _digest(_encoded(claim))
                 and consumed["target"] == decision["target"]["job"]
                 and consumed["excluded_job"] == decision["old"]["job"]
                 and consumed["overlap_accepted"] is True
                 and type(consumed["concurrency"]) is int
                 and consumed["concurrency"] == decision["concurrency"])
        return claim, consumed

    def create_fake_target(self, token, *, job, issue):
        """Create synthetic target state after a durable one-use child claim."""
        try:
            decision = self._inputs()
            marker = self._marker(decision)
            target = decision["target"]
            with self._creation_lock():
                claim = self._child_claim(decision, marker, token)
                value = _object(job)
                _require(value.get("id") == target["job"] and type(value.get("issue")) is int
                         and value["issue"] == target["issue"] and value.get("run") == target["run"]
                         and _digest(issue) == target["issue_sha"])
                jobs = self._jobs()
                try:
                    self._target_absent(jobs, target["job"], next_id=True)
                    self._consume_capacity(decision, marker, claim, jobs)
                    os.mkdir(target["job"], 0o700, dir_fd=jobs)
                    folder = os.open(target["job"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                     dir_fd=jobs)
                    try:
                        self._new(folder, "job.json", job, "job")
                        self._new(folder, "issue.json", issue, "issue")
                    finally:
                        os.close(folder)
                    self._sync(jobs, "jobs-dir")
                finally:
                    os.close(jobs)
            return marker["attempt"]
        except CapacityRefused:
            self.dead = True
            raise
        except (OSError, Refused, ValueError, TypeError, KeyError) as exc:
            self.dead = True
            raise Refused("fixture marker refused") from exc

    def _target_evidence(self, target):
        jobs = self._jobs()
        try:
            folder = os.open(target["job"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=jobs)
            try:
                job = self._read(folder, "job.json")
                issue = self._read(folder, "issue.json")
            finally:
                os.close(folder)
            self._sync(jobs, "validate-jobs-dir")
        finally:
            os.close(jobs)
        value = _object(job)
        _require(value.get("id") == target["job"] and type(value.get("issue")) is int
                 and value["issue"] == target["issue"] and value.get("run") == target["run"]
                 and _digest(issue) == target["issue_sha"])
        identity = {"id": value["id"], "issue": value["issue"], "run": value["run"]}
        return _digest(_encoded(identity)), _digest(issue), value

    def acknowledge(self, created):
        """Acknowledge the exact created attempt after independent evidence checks."""
        try:
            _require(isinstance(created, str))
            decision = self._inputs()
            marker = self._marker(decision)
            _require(created == marker["attempt"])
            claim, consumed = self._read_consumed(decision, marker)
            identity_sha, issue_sha, _ = self._target_evidence(decision["target"])
            ack = {"decision_sha": self.expected, "attempt": marker["attempt"],
                   "child_claim_sha256": _digest(_encoded(claim)),
                   "capacity_consumed_sha256": _digest(_encoded(consumed)),
                   "job_identity_sha": identity_sha, "issue_sha": issue_sha}
            self._new(self.dirfd, "acknowledgement.json", _encoded(ack), "ack")
            _require(_object(self._read(self.dirfd, "acknowledgement.json")) == ack)
            return True
        except (OSError, Refused, ValueError, TypeError, KeyError) as exc:
            self.dead = True
            raise Refused("fixture marker refused") from exc

    def validate_target(self, *, job_id, run_id, issue_number):
        """Observe this target with fresh barriers; never grants an action or creation."""
        try:
            decision = self._inputs()
            target = decision["target"]
            _require(job_id == target["job"] and run_id == target["run"]
                     and type(issue_number) is int and issue_number == target["issue"])
            marker = self._marker(decision)
            claim, consumed = self._read_consumed(decision, marker)
            identity_sha, issue_sha, _ = self._target_evidence(target)
            ack = _object(self._read(self.dirfd, "acknowledgement.json"))
            _require(ack == {"decision_sha": self.expected, "attempt": marker["attempt"],
                             "child_claim_sha256": _digest(_encoded(claim)),
                             "capacity_consumed_sha256": _digest(_encoded(consumed)),
                             "job_identity_sha": identity_sha, "issue_sha": issue_sha})
            return True
        except (OSError, Refused, ValueError, TypeError, KeyError) as exc:
            self.dead = True
            raise Refused("fixture marker refused") from exc

    def preview_target_capacity(self, jobs, *, subject, run_id, issue_number, busy_ids,
                                transition, approval):
        """Preview with trusted snapshot and approval-shaped data; never authorize one."""
        try:
            busy = busy_ids(jobs, subject=subject)
            if subject is None:
                return busy
            decision = self._inputs()
            target, old = decision["target"], decision["old"]
            if subject != target["job"]:
                return busy
            self.validate_target(job_id=subject, run_id=run_id, issue_number=issue_number)
            old_jobs = [job for job in jobs if job["id"] == old["job"]]
            target_jobs = [job for job in jobs if job["id"] == target["job"]]
            _require(len(old_jobs) == len(target_jobs) == 1
                     and type(old_jobs[0].get("issue")) is int
                     and old_jobs[0].get("issue") == old["issue"]
                     and old_jobs[0].get("stage") == "intake"
                     and type(target_jobs[0].get("issue")) is int
                     and target_jobs[0].get("issue") == target["issue"])
            _require(isinstance(transition, dict)
                     and set(transition) == {"job", "run", "issue", "from", "to", "action_id"}
                     and transition["job"] == subject and transition["run"] == run_id
                     and type(transition["issue"]) is int and transition["issue"] == issue_number
                     and isinstance(transition["action_id"], str) and bool(transition["action_id"])
                     and isinstance(transition["from"], str) and isinstance(transition["to"], str))
            source, destination = transition["from"], transition["to"]
            transitions = _job_constant("TRANSITIONS")
            _require(isinstance(transitions, dict)
                     and source in transitions and source not in {"merged", "rejected"}
                     and destination in transitions[source]
                     and destination not in {"merged", "rejected"}
                     and target_jobs[0].get("stage") == source)
            _, _, actual_job = self._target_evidence(target)
            _require(actual_job.get("stage") == source)
            _require(isinstance(approval, dict) and approval.get("approved") is True
                     and approval == {"approved": True, "action_id": transition["action_id"],
                                      "transition_sha": _digest(_encoded(transition))})
            return [job_id for job_id in busy if job_id != old["job"]]
        except (OSError, Refused, ValueError, TypeError, KeyError) as exc:
            self.dead = True
            raise Refused("fixture marker refused") from exc
