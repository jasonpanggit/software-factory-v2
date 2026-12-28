"""One-shot Phase 06 publisher using the v1 proof's durable file helpers."""

import argparse
import base64
import fcntl
import hashlib
import importlib.util
import os
import re
import stat
import sys
import time
import uuid
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
V1 = HERE.parents[1] / "factory" / "bin"


def load_exact(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gh = load_exact("calibration_github", HERE / "github.py")
need = gh.need
MAX_RECORD = 32 * 1024
MAX_TREE = 512
MAX_WINDOW = 20 * 60
MIN_PUBLISH_READS = 15
MAX_PUBLISH_READS = 24
MAX_OBSERVE_READS = 10
MAX_RECONCILE_READS = 2
STAGES = ("blob", "tree", "commit", "ref", "draft")
ADMISSION_DIR = Path("/var/lib/factory-phase06/calibration-admission")
DIGEST = re.compile(r"[0-9a-f]{64}")
TREE_TYPES = {"100644": "blob", "100755": "blob", "120000": "blob",
              "040000": "tree", "160000": "commit"}
UNIX_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


class HandoffUnconfirmed(ValueError):
    """An expected handoff failure that the v1 runner treats as uncertain."""


def v1_helpers():
    load_exact("_config", V1 / "_config.py")
    proof = load_exact("_proof", V1 / "_proof.py")
    return load_exact("_validation_state", V1 / "_validation_state.py"), proof.evidence_digest


def git_id(kind, data):
    return hashlib.sha1(f"{kind} {len(data)}\0".encode("ascii") + data).hexdigest()


def utc_seconds(value):
    need(gh.matches(UNIX_TIME, value), "MANIFEST_INVALID")
    try:
        return int(datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except (ValueError, OverflowError):
        raise gh.Refused("MANIFEST_INVALID") from None


def commit_fields(m):
    return {"author": m["author"], "committer": m["committer"], "message": "Phase 06 publisher calibration",
            "parents": [m["base"]], "tree": m["tree"]}


def commit_id(fields):
    lines = [f"tree {fields['tree']}", f"parent {fields['parents'][0]}"]
    for key in ("author", "committer"):
        person = fields[key]
        stamp = utc_seconds(person["date"])
        lines.append(f"{key} {person['name']} <{person['email']}> {stamp} +0000")
    return git_id("commit", ("\n".join(lines) + "\n\n" + fields["message"] + "\n").encode("ascii"))


def validate_manifest(m, digest, evidence_digest, now):
    gh.exact_keys(m, "attempt repository repo_id publisher_id base base_tree workflow path old_blob "
                     "new_blob content dependencies tree head author committer expires read_budget "
                     "journal_dir projection_dir")
    need(gh.matches(DIGEST, digest) and evidence_digest(m) == digest, "APPROVAL_MISMATCH")
    need(m["repository"] == gh.REPO and gh.positive(m["repo_id"]) and gh.positive(m["publisher_id"])
         and gh.matches(gh.ATTEMPT, m["attempt"]), "MANIFEST_INVALID")
    need(type(m["expires"]) is int and now < m["expires"] <= now + MAX_WINDOW, "APPROVAL_EXPIRED")
    need(type(m["read_budget"]) is int and MIN_PUBLISH_READS <= m["read_budget"] <= MAX_PUBLISH_READS,
         "MANIFEST_INVALID")
    for key in ("journal_dir", "projection_dir"):
        path = m[key]
        need(isinstance(path, str) and len(path) <= 512 and Path(path).is_absolute()
             and len(Path(path).parts) >= 3 and ".." not in Path(path).parts and str(Path(path)) == path,
             "MANIFEST_INVALID")
    journal, projection = Path(m["journal_dir"]), Path(m["projection_dir"])
    need(journal != projection and journal not in projection.parents and projection not in journal.parents,
         "MANIFEST_INVALID")
    for key in ("base", "base_tree", "workflow", "old_blob", "new_blob", "tree", "head"):
        need(gh.matches(gh.SHA, m[key]), "MANIFEST_INVALID")
    path = m["path"]
    need(gh.file_path(path) and not any(part.startswith(".") for part in path.split("/"))
         and path.split("/")[0].lower() not in ("fixture", "factory")
         and m["new_blob"] != m["old_blob"], "CANDIDATE_REFUSED")
    deps = m["dependencies"]
    need(isinstance(deps, dict) and 2 <= len(deps) <= 64 and deps.get(gh.WORKFLOW) == m["workflow"]
         and "fixture/check.sh" in deps, "DEPENDENCIES_UNBOUND")
    for dependency, sha in deps.items():
        need(gh.file_path(dependency) and gh.matches(gh.SHA, sha)
             and dependency.lower() != path.lower(), "DEPENDENCIES_UNBOUND")
    gh._write_shape("new_blob", {"encoding": "base64", "content": m["content"]})
    content = base64.b64decode(m["content"], validate=True)
    need(base64.b64encode(content).decode("ascii") == m["content"]
         and git_id("blob", content) == m["new_blob"], "BLOB_MISMATCH")
    fields = commit_fields(m)
    gh._write_shape("new_commit", fields)
    need(commit_id(fields) == m["head"], "COMMIT_MISMATCH")


def branch_for(m):
    return f"factory-phase06-{m['attempt']}"


def projection_path(m):
    return Path(m["projection_dir"]) / "projection.json"


def member(payload, *path):
    for key in path:
        if not isinstance(payload, dict):
            return None
        payload = payload.get(key)
    return payload


def ref_matches(payload, branch, sha):
    return (member(payload, "ref") == f"refs/heads/{branch}"
            and member(payload, "object", "sha") == sha and member(payload, "object", "type") == "commit")


def pr_matches(pr, m):
    expected = gh.draft_fields(branch_for(m))
    return (gh.positive(member(pr, "number"))
            and gh.id_matches(member(pr, "user", "id"), m["publisher_id"])
            and gh.id_matches(member(pr, "base", "repo", "id"), m["repo_id"])
            and member(pr, "base", "ref") == gh.BASE and member(pr, "base", "sha") == m["base"]
            and gh.id_matches(member(pr, "head", "repo", "id"), m["repo_id"])
            and member(pr, "head", "ref") == expected["head"] and member(pr, "head", "sha") == m["head"]
            and member(pr, "state") == "open" and member(pr, "draft") is True
            and member(pr, "title") == expected["title"] and member(pr, "body") == expected["body"])


def parse_tree(payload, sha):
    raw = member(payload, "tree")
    need(member(payload, "sha") == sha and member(payload, "truncated") is False
         and isinstance(raw, list) and 0 < len(raw) <= MAX_TREE, "TREE_UNCONFIRMED")
    entries, seen = {}, set()
    for item in raw:
        path, mode, oid = (member(item, key) for key in ("path", "mode", "sha"))
        need(gh.file_path(path) and path.lower() not in seen and isinstance(mode, str) and mode in TREE_TYPES
             and member(item, "type") == TREE_TYPES[mode] and gh.matches(gh.SHA, oid), "TREE_UNCONFIRMED")
        entries[path] = mode, oid
        seen.add(path.lower())
    identified, complete = tree_ids(entries)
    need(identified == sha and complete == entries, "TREE_UNCONFIRMED")
    return entries


def tree_ids(entries):
    directories = {"": []}
    for path, (mode, oid) in entries.items():
        parent, _, leaf = path.rpartition("/")
        need(not parent or (parent in entries and entries[parent][0] == "040000"), "TREE_UNCONFIRMED")
        directories.setdefault(parent, []).append((leaf, path, mode, oid))
        if mode == "040000":
            directories.setdefault(path, [])
    rewritten = dict(entries)
    for directory in sorted(directories, key=lambda p: (p.count("/"), bool(p)), reverse=True):
        chunks = []
        for leaf, path, mode, _oid in sorted(directories[directory],
                                             key=lambda i: i[0] + ("/" if i[2] == "040000" else "")):
            chunks.append(f"{mode.lstrip('0')} {leaf}\0".encode("ascii") + bytes.fromhex(rewritten[path][1]))
        sha = git_id("tree", b"".join(chunks))
        if directory:
            rewritten[directory] = "040000", sha
    return sha, rewritten


def check_base_tree(entries, m):
    need(entries.get(m["path"]) == ("100644", m["old_blob"]) and gh.MARKER not in entries,
         "CANDIDATE_REFUSED")
    for path, sha in m["dependencies"].items():
        mode, oid = entries.get(path, (None, None))
        need(mode in ("100644", "100755") and oid == sha, "DEPENDENCIES_UNBOUND")
    expected = dict(entries)
    expected[m["path"]] = ("100644", m["new_blob"])
    root, rewritten = tree_ids(expected)
    need(root == m["tree"], "TREE_UNCONFIRMED")
    return rewritten


def check_commit(payload, m):
    expected = commit_fields(m)
    actual = {key: member(payload, key) for key in ("author", "committer", "message")}
    parents = member(payload, "parents")
    need(isinstance(parents, list) and len(parents) == 1, "COMMIT_UNCONFIRMED")
    actual["parents"] = [member(parents[0], "sha")]
    actual["tree"] = member(payload, "tree", "sha")
    need(actual == expected and member(payload, "sha") == m["head"]
         and member(payload, "verification", "verified") is False
         and member(payload, "verification", "reason") == "unsigned", "COMMIT_UNCONFIRMED")


def read_input(io, path, limit, *, private):
    path = Path(path).absolute()
    try:
        with io.open_directory(path.parent) as directory:
            return io.read_regular(directory, path.name, limit, private=private)
    except (io.ValidationError, OSError):
        raise gh.Refused("LOCAL_INPUT_UNAVAILABLE") from None


def staging_state(m, digest, now):
    return {"manifest": digest, "attempt": m["attempt"], "status": "PREPARED", "writes": 0,
            "reads": 0, "reconcile_reads": 0, "reconcile_used": False, "records": [],
            "pr": None, "heartbeat": None, "updated": now}


def validate_state(state, m, digest):
    category = "JOURNAL_INVALID"
    gh.exact_keys(state, "manifest attempt status writes reads reconcile_reads reconcile_used records "
                         "pr heartbeat updated", category)
    records = state["records"]
    need(state["manifest"] == digest and state["attempt"] == m["attempt"]
         and state["status"] in ("PREPARED", "RUNNING", "HELD", "DONE", "RECONCILED")
         and isinstance(records, list) and type(state["writes"]) is int
         and state["writes"] == len(records) <= len(STAGES)
         and type(state["reads"]) is int and 0 <= state["reads"] <= m["read_budget"]
         and type(state["reconcile_reads"]) is int and 0 <= state["reconcile_reads"] <= MAX_RECONCILE_READS
         and type(state["reconcile_used"]) is bool and gh.positive(state["updated"])
         and (state["heartbeat"] is None or gh.positive(state["heartbeat"]) and state["heartbeat"] <= state["updated"])
         and (state["pr"] is None or gh.positive(state["pr"])), category)
    need(state["status"] != "PREPARED" or (
        not records and state["reads"] == state["reconcile_reads"] == 0 and not state["reconcile_used"]
        and state["pr"] is None and state["heartbeat"] is None), category)
    for index, record in enumerate(records):
        gh.exact_keys(record, "effect state", category)
        need(record["effect"] == STAGES[index]
             and record["state"] in ("STARTED", "CONFIRMED", "RECONCILED")
             and (index == len(records) - 1 or record["state"] == "CONFIRMED"), category)
    if state["status"] == "DONE":
        need(len(records) == len(STAGES) and records[-1]["state"] == "CONFIRMED"
             and gh.positive(state["pr"]), category)
    if state["status"] == "RECONCILED":
        need(records and records[-1]["state"] == "RECONCILED" and state["reconcile_used"], category)


class Journal:
    def __init__(self, io, directory, projection, digest):
        self.io, self.directory, self.projection, self.digest = io, directory, Path(projection), digest

    def read(self):
        try:
            claim = self.io.read_regular(self.directory, "claim", 64, private=True)
            need(claim == self.digest.encode("ascii"), "JOURNAL_INVALID")
            return gh.decode(self.io.read_regular(self.directory, "journal.json", MAX_RECORD, private=True))
        except (self.io.ValidationError, OSError):
            raise gh.Refused("JOURNAL_INVALID") from None

    def sync(self, state, *, genesis=False, project=False):
        try:
            if genesis:
                self.io.write_private(self.directory, "claim", self.digest.encode("ascii"), replace=False)
            self.io.write_private(self.directory, "journal.json", gh.encoded(state), replace=not genesis)
        except (self.io.ValidationError, OSError):
            raise gh.Refused("JOURNAL_WRITE_UNCONFIRMED") from None
        if project:
            records = state["records"]
            value = {"attempt": state["attempt"], "status": state["status"], "pr": state["pr"],
                     "last_known_stage": records[-1]["effect"] if records else "reserve",
                     "heartbeat": state["heartbeat"]}
            try:
                self._project(value)
            except (self.io.ValidationError, OSError):
                raise gh.Refused("PROJECTION_UNAVAILABLE") from None

    def _project(self, value):
        need(self.projection.name == "projection.json", "PROJECTION_PATH_REFUSED")
        with self.io.open_directory(self.projection.absolute().parent) as directory:
            metadata = os.fstat(directory)
            need(metadata.st_uid == os.getuid() and stat.S_IMODE(metadata.st_mode) in (0o750, 0o2750),
                 "PROJECTION_PATH_REFUSED")
            name = f".projection-{uuid.uuid4().hex}"
            try:
                self.io.write_private(directory, name, gh.encoded(value), replace=False)
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
                with os.fdopen(fd, "rb") as stream:
                    if os.fstat(stream.fileno()).st_gid != metadata.st_gid:
                        os.fchown(stream.fileno(), -1, metadata.st_gid)
                    os.fchmod(stream.fileno(), 0o640)
                    os.fsync(stream.fileno())
                os.replace(name, self.projection.name, src_dir_fd=directory, dst_dir_fd=directory)
                os.fsync(directory)
            finally:
                try:
                    os.unlink(name, dir_fd=directory)
                except FileNotFoundError:
                    pass


@contextmanager
def lock_journal(io, path, projection, digest, *, create_lock=True):
    with io.open_directory(path) as directory:
        data = os.fstat(directory)
        need(data.st_uid == os.getuid() and data.st_mode & 0o077 == 0, "JOURNAL_PATH_REFUSED")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if create_lock:
            flags |= os.O_CREAT
        fd = os.open(".lock", flags, 0o600, dir_fd=directory)
        with os.fdopen(fd, "rb") as lock:
            meta = os.fstat(lock.fileno())
            need(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.getuid()
                 and meta.st_mode & 0o077 == 0, "JOURNAL_PATH_REFUSED")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise gh.Refused("JOURNAL_BUSY") from None
            yield Journal(io, directory, projection, digest)


def confirm_draft_handoff(m, expected_attempt, expected_digest, io, digest_fn, *, clock=time.time):
    """Read prior confirmation for the controller's reservation, never for recovery."""
    try:
        validate_manifest(m, expected_digest, digest_fn, clock())
        need(m["attempt"] == expected_attempt, "HANDOFF_UNCONFIRMED")
        with lock_journal(io, Path(m["journal_dir"]), projection_path(m), expected_digest,
                          create_lock=False) as journal:
            state = journal.read()
            validate_state(state, m, expected_digest)
            need(state["status"] == "DONE" and not state["reconcile_used"]
                 and state["reconcile_reads"] == 0 and clock() < m["expires"],
                 "HANDOFF_UNCONFIRMED")
            return expected_attempt, expected_digest, m["repo_id"], m["base"], m["head"], state["pr"]
    except (gh.Refused, io.ValidationError, OSError, TypeError, ValueError):
        raise HandoffUnconfirmed("HANDOFF_UNCONFIRMED") from None


def _directory_lineage(io, directory, *, trusted=False):
    directory = os.dup(directory)
    identities = []
    try:
        for _ in range(512):
            metadata = os.fstat(directory)
            if trusted:
                need(metadata.st_uid in (0, os.getuid()) and not metadata.st_mode & 0o022,
                     "ADMISSION_UNAVAILABLE")
            identity = (metadata.st_dev, metadata.st_ino)
            if identities and identity == identities[-1]:
                return identities
            need(identity not in identities, "ADMISSION_UNAVAILABLE")
            identities.append(identity)
            parent = os.open("..", io.DIR_FLAGS, dir_fd=directory)
            os.close(directory)
            directory = parent
        raise gh.Refused("ADMISSION_UNAVAILABLE")
    finally:
        os.close(directory)


@contextmanager
def _open_admission(io, path, m):
    with ExitStack() as stack:
        try:
            directory = stack.enter_context(io.open_directory(path))
            metadata = os.fstat(directory)
            need(metadata.st_uid == os.getuid() and not metadata.st_mode & 0o077,
                 "ADMISSION_UNAVAILABLE")
            slot = _directory_lineage(io, directory, trusted=True)
            need(not os.listdir(directory), "ADMISSION_SPENT")
            for key in ("journal_dir", "projection_dir"):
                with io.open_directory(m[key]) as other:
                    lineage = _directory_lineage(io, other)
                need(slot[0] not in lineage and lineage[0] not in slot, "ADMISSION_UNAVAILABLE")
        except OSError:
            raise gh.Refused("ADMISSION_UNAVAILABLE") from None
        yield directory


def _write_admission(io, directory, name, value):
    try:
        io.write_private(directory, name, gh.encoded(value), replace=False)
    except FileExistsError:
        raise gh.Refused("ADMISSION_SPENT") from None
    except (io.ValidationError, OSError):
        raise gh.Refused("ADMISSION_WRITE_UNCONFIRMED") from None


def _publish_once(m, digest, io, digest_fn, reader, open_writer, *, admission_dir, clock=time.time):
    validate_manifest(m, digest, digest_fn, clock())
    binding = (m["attempt"], digest, m["repo_id"], m["base"], m["head"])
    claim = dict(zip(("attempt", "manifest", "repo_id", "base", "head"), binding))
    with _open_admission(io, admission_dir, m) as directory:
        with lock_journal(io, m["journal_dir"], projection_path(m), digest, create_lock=False) as journal:
            state = journal.read()
            validate_state(state, m, digest)
            need(state["status"] == "PREPARED", "ATTEMPT_ALREADY_USED")
            need(clock() < m["expires"], "APPROVAL_EXPIRED")
            _write_admission(io, directory, "started.json", claim)
            Attempt(m, state, journal, reader, clock=clock).publish(open_writer)
        try:
            receipt = confirm_draft_handoff(m, binding[0], digest, io, digest_fn, clock=clock)
        except HandoffUnconfirmed:
            raise gh.Refused("HANDOFF_UNCONFIRMED") from None
        need(receipt[:-1] == binding and clock() < m["expires"], "HANDOFF_UNCONFIRMED")
        _write_admission(io, directory, "confirmed.json",
                         {"claim": digest_fn(claim), "pr": receipt[-1]})
        return receipt


class Attempt:
    def __init__(self, m, state, journal, reader, *, clock=time.time):
        self.m, self.state, self.journal, self.reader, self.clock = m, state, journal, reader, clock
        self.branch = branch_for(m)

    def _remaining(self):
        remaining = self.m["expires"] - self.clock()
        need(remaining > 0, "APPROVAL_EXPIRED")
        return min(remaining, gh.CALL_TIMEOUT)

    def _record(self):
        self.state["updated"] = int(self.clock())
        self.state["heartbeat"] = self.state["updated"]
        self.journal.sync(self.state, project=True)

    def read(self, op, arg=None):
        key = "reconcile_reads" if self.state["reconcile_used"] else "reads"
        limit = MAX_RECONCILE_READS if self.state["reconcile_used"] else self.m["read_budget"]
        return self._read(self.reader, key, limit, op, arg)

    def _read(self, client, key, limit, op, arg=None):
        self._remaining()
        need(self.state[key] < limit, "READ_BUDGET_SPENT")
        self.state[key] += 1
        self.journal.sync(self.state)
        return client.request(op, arg, seconds=self._remaining())

    def _base(self):
        need(ref_matches(self.read("base"), gh.BASE, self.m["base"]), "BASE_DRIFT")

    def _base_tree(self):
        self._base()
        baseline = self.read("commit", self.m["base"])
        need(member(baseline, "sha") == self.m["base"]
             and member(baseline, "tree", "sha") == self.m["base_tree"], "BASE_DRIFT")
        return parse_tree(self.read("tree", self.m["base_tree"]), self.m["base_tree"])

    def confirm(self, stage, expected_tree=None):
        m = self.m
        if stage == "blob":
            blob = self.read("blob", m["new_blob"])
            content = member(blob, "content")
            need(member(blob, "sha") == m["new_blob"] and member(blob, "encoding") == "base64"
                 and isinstance(content, str) and content.replace("\n", "") == m["content"], "BLOB_UNCONFIRMED")
        elif stage == "tree":
            observed = parse_tree(self.read("tree", m["tree"]), m["tree"])
            if expected_tree is not None:
                need(observed == expected_tree, "TREE_UNCONFIRMED")
        elif stage == "commit":
            check_commit(self.read("commit", m["head"]), m)
        elif stage == "ref":
            need(ref_matches(self.read("ref", self.branch), self.branch, m["head"]), "REF_UNCONFIRMED")
        else:
            prs = self.read("drafts", self.branch)
            need(isinstance(prs, list) and len(prs) == 1 and pr_matches(prs[0], m), "PR_UNCONFIRMED")
            self.state["pr"] = prs[0]["number"]

    def _effect(self, writer, name, body, expected_tree):
        self._remaining()
        records = self.state["records"]
        need(self.state["status"] == "RUNNING" and not self.state["reconcile_used"]
             and len(records) < len(STAGES) and STAGES[len(records)] == name
             and all(record["state"] == "CONFIRMED" for record in records), "JOURNAL_INVALID")
        record = {"effect": name, "state": "STARTED"}
        records.append(record)
        self.state["writes"] += 1
        self._record()
        writer.request(f"new_{name}", body=body, seconds=self._remaining())
        self.confirm(name, expected_tree)
        record["state"] = "CONFIRMED"
        self._record()

    def publish(self, open_writer):
        state, m = self.state, self.m
        need(state["status"] == "PREPARED" and state["writes"] == 0, "ATTEMPT_ALREADY_USED")
        state["status"] = "RUNNING"
        self._record()
        try:
            need(gh.id_matches(member(self.read("repo"), "id"), m["repo_id"]), "REPOSITORY_MISMATCH")
            expected_tree = check_base_tree(self._base_tree(), m)
            need(self.read("ref", self.branch) is None, "REF_ALREADY_PRESENT")
            need(self.read("drafts", self.branch) == [], "PR_ALREADY_PRESENT")
            writer = open_writer()
            identity = self._read(writer, "reads", m["read_budget"], "identity")
            need(gh.id_matches(member(identity, "id"), m["publisher_id"]), "IDENTITY_MISMATCH")
            for name, body in (
                ("blob", {"encoding": "base64", "content": m["content"]}),
                ("tree", {"base_tree": m["base_tree"], "tree": [
                    {"path": m["path"], "mode": "100644", "type": "blob", "sha": m["new_blob"]}]}),
                ("commit", commit_fields(m)),
                ("ref", {"ref": f"refs/heads/{self.branch}", "sha": m["head"]}),
                ("draft", gh.draft_fields(self.branch)),
            ):
                if name in ("ref", "draft"):
                    self._base()
                if name == "draft":
                    self.confirm("ref")
                self._effect(writer, name, body, expected_tree)
        except gh.Refused:
            state["status"] = "HELD"
            in_flight = bool(state["records"] and state["records"][-1]["state"] == "STARTED")
            self._record()
            if in_flight:
                raise gh.Refused("EFFECT_UNKNOWN") from None
            raise
        state["status"] = "DONE"
        self._record()
        return "DRAFT_CONFIRMED"

    def reconcile(self):
        state = self.state
        records = state["records"]
        need(state["status"] in ("RUNNING", "HELD") and records and records[-1]["state"] == "STARTED"
             and not state["reconcile_used"], "RECONCILE_REFUSED")
        state["status"], state["reconcile_used"] = "HELD", True
        self._record()
        record = records[-1]
        try:
            need(gh.id_matches(member(self.read("repo"), "id"), self.m["repo_id"]), "REPOSITORY_MISMATCH")
            self.confirm(record["effect"])
        except gh.Refused:
            raise gh.Refused("EFFECT_UNKNOWN") from None
        record["state"], state["status"] = "RECONCILED", "RECONCILED"
        self._record()
        return "POSITIVE_STATE_OBSERVED_NO_REPLAY"


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise gh.Refused("INPUT_INVALID")


def run(argv=None):
    parser = Parser(allow_abbrev=False)
    parser.add_argument("command", choices=("prepare", "publish", "reconcile"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--approval-digest", required=True)
    parser.add_argument("--credential-file")
    args = parser.parse_args(argv)
    need((args.command == "publish") == (args.credential_file is not None), "CREDENTIAL_SCOPE_REFUSED")
    io, digest_fn = v1_helpers()
    m = gh.decode(read_input(io, args.manifest, MAX_RECORD, private=False))
    digest = args.approval_digest
    if args.command == "publish":
        def open_writer():
            raw = read_input(io, args.credential_file, 513, private=True)
            try:
                token = raw.removesuffix(b"\n").decode("ascii")
            except UnicodeError:
                raise gh.Refused("CREDENTIAL_REFUSED") from None
            need(gh.matches(gh.TOKEN, token), "CREDENTIAL_REFUSED")
            return gh.Client(token=token)

        _publish_once(m, digest, io, digest_fn, gh.Client(), open_writer, admission_dir=ADMISSION_DIR)
        return "DRAFT_CONFIRMED"

    validate_manifest(m, digest, digest_fn, time.time())
    with lock_journal(io, m["journal_dir"], projection_path(m), digest) as journal:
        if args.command == "prepare":
            journal.sync(staging_state(m, digest, int(time.time())), genesis=True, project=True)
            return "PREPARED_OFFLINE"
        state = journal.read()
        validate_state(state, m, digest)
        return Attempt(m, state, journal, gh.Client()).reconcile()


def main():
    try:
        print(run())
    except gh.Refused as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from None
    except (OSError, ValueError, UnicodeError, KeyError, TypeError):
        print("LOCAL_INPUT_OR_STATE_UNAVAILABLE", file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
