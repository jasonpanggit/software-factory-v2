"""Bounded tests of the synthetic, process-separated Phase 06 fixture."""

import argparse
from contextlib import closing, contextmanager
import importlib.util
import json
import os
from pathlib import Path
import selectors
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest


HERE = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location("fixture_actors", HERE / "actors.py")
wire = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wire)
EFFECTS, HEAD, OTHER_HEAD = wire.EFFECTS, wire.HEAD, wire.OTHER_HEAD
TARGET, JOURNAL, CHECK = wire.TARGET, wire.JOURNAL, wire.CHECK

INVENTORY = {
    "test_lifecycle_commits_before_dispatch_and_projects": ("CLI_REFERENCE", "ACTIONS_EVENT"),
    "test_contender_defers_without_protected_calls_or_writes": ("CLI_OWNS", "ACTIONS_OWNS", "AFTER_TERMINAL"),
    "test_check_requires_exact_head_name_source_and_independent_review": (
        "RUN_HEAD", "NAME", "SOURCE", "HEAD_BEFORE", "REVIEW_HEAD", "REVIEW_SELF", "POLICY", "HEAD_AFTER",
        "PENDING_SUCCESS", "PENDING_LIMIT",
    ),
    "test_wire_roles_and_authority_fail_closed": (
        "SPOOF", "BAD_FRAME", "OVERSIZE", "DIRECT", "ADAPTER_LAUNCH", "UNMATCHED_PERMIT", "USED_PERMIT",
        "CREATOR_CHECK", "CREATOR_REVIEW", "ADAPTER_CHECK", "ADAPTER_REVIEW", "ESCAPED_NOTICE", "SWAPPED_ORIGIN",
    ),
    "test_closed_generation_rejects_old_instance_queue_and_late_result": (
        "OLD_INSTANCE", "OLD_QUEUE", "STALE_SEND", "LATE_NOTICE", "QUARANTINE_FULL",
    ),
    "test_delayed_issued_effect_requires_reconciliation": (
        "REVOKE_BEFORE_ISSUE", "CLOSE_BEFORE_ISSUE", "DELAYED_ISSUED", "ALTERNATE_ROUTE",
    ),
    "test_restart_pauses_on_ambiguous_started_attempt": tuple(
        f"{stage}.{case}" for stage in ("BEFORE_SEND", "AFTER_EFFECT")
        for case in ("MISSING", "UNAVAILABLE", "LAGGED", "MISMATCH", "NEGATIVE")
    ),
    "test_operator_recovery_resumes_same_job_with_fresh_binding": (
        "NO_APPROVAL", "NO_EXCLUSION", "STALE_INSTANCE", "WRONG_JOURNAL", "FRESH_SAME_JOB",
    ),
    "test_eligibility_loss_blocks_effect_until_fresh_request": (
        *(f"{effect}.{case}" for effect in EFFECTS for case in ("ROLE", "ALLOWLIST", "REQUEST", "BINDING")),
        "AFTER_STARTED", "EDITED_RESUME", "DELETED_RESUME", "OLD_RESUME", "FRESH_BEFORE_STARTED", "LIMITS",
    ),
    "test_genesis_and_divergence_fail_closed": (
        "NO_GENESIS_APPROVAL", "DUPLICATE_GENESIS", "WRONG_SOURCE", "ROLLBACK", "MUTATION",
        "ISOLATED_FAILURE", "SHARED_PAUSE",
    ),
    "test_projection_readonly_empty_unavailable_stale_and_last_known": (
        "NO_WRITE_HANDLE", "WRITE_DENIED", "EMPTY", "UNAVAILABLE", "NO_HEARTBEAT", "EXACTLY_300",
        "HEARTBEAT_301_SOURCE_FRESH", "SOURCE_301_HEARTBEAT_RECENT", "LAST_KNOWN_STAGE",
    ),
}


class HarnessError(Exception):
    pass


class Harness:
    def __init__(self, root, deadline):
        self.root = Path(root)
        self.deadline = deadline
        self.peers = {}
        self.calls = []
        self.cut_after_effect = False

    def spawn(self, peer, *args):
        self.peers[peer] = subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", str(HERE / "actors.py"), peer.split(".")[0], *map(str, args)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, env={},
        )

    def exchange(self, peer, raw):
        end = min(self.deadline - 0.25, time.monotonic() + 2)
        if end <= time.monotonic():
            raise HarnessError("TIMEOUT")
        proc = self.peers[peer]
        if proc.stdin.write(raw) != len(raw):
            raise HarnessError("PROTOCOL")
        frame = bytearray()
        with selectors.DefaultSelector() as ready:
            ready.register(proc.stdout, selectors.EVENT_READ)
            while not frame.endswith(b"\n"):
                if not ready.select(max(0, end - time.monotonic())):
                    raise HarnessError("TIMEOUT")
                chunk = os.read(proc.stdout.fileno(), wire.LIMIT + 1)
                if not chunk:
                    raise HarnessError("PROTOCOL")
                frame.extend(chunk)
                if len(frame) > wire.LIMIT:
                    raise HarnessError("PROTOCOL")
        try:
            return json.loads(frame)
        except (ValueError, RecursionError):
            raise HarnessError("PROTOCOL") from None

    def ask(self, target, op, fields=None, source="operator"):
        raw = {"source": source, "op": op, "fields": {} if fields is None else fields}
        while True:
            res = self.exchange(target, wire.canonical(raw).encode() + b"\n")
            if set(res) in ({"ok"}, {"error"}):
                return res
            if set(res) != {"call"} or set(res["call"]) != {"peer", "op", "fields"}:
                raise HarnessError("PROTOCOL")
            msg = res["call"]
            self.calls.append((target, msg["peer"], msg["op"]))
            raw = self.ask(msg["peer"], msg["op"], msg["fields"], source=target)
            if self.cut_after_effect and target == "boundary" and msg["peer"] == "provider" and msg["op"] == "ISSUE":
                self.retire("boundary")
                return {"error": "INTERRUPTED"}

    def retire(self, peer):
        proc = self.peers.pop(peer)
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=max(0.001, min(1, self.deadline - time.monotonic())))
        finally:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                stream.close()

    def close(self):
        for proc in self.peers.values():
            if proc.poll() is None:
                proc.kill()
        timed_out = False
        for peer in list(self.peers):
            try:
                self.retire(peer)
            except subprocess.TimeoutExpired:
                timed_out = True
        if timed_out:
            raise HarnessError("TIMEOUT")

    def read(self, file, sql, params=()):
        with closing(sqlite3.connect((self.root / file).as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
            return db.execute(sql, params).fetchall()


class Cases(unittest.TestCase):
    @contextmanager
    def case(self, case):
        with self.subTest(case=case):
            deadline = min(self.run_until, time.monotonic() + 5)
            if deadline - time.monotonic() <= 0.25:
                raise HarnessError("TIMEOUT")
            with tempfile.TemporaryDirectory() as root:
                h = Harness(root, deadline)
                try:
                    for peer in ("authority", "reader", "provider", "oracle", "checker", "review", "launcher", "collector"):
                        h.spawn(peer, root) if peer in {"provider", "oracle"} else h.spawn(peer)
                    self.assertEqual(self.ok(h, "provider", "PING"), "provider")
                    h.spawn("boundary", root, "active")
                    h.spawn("cli.1", "cli.1")
                    h.spawn("actions.1", "actions.1")
                    h.spawn("event.1", "event.1")
                    yield h
                finally:
                    h.close()
            if time.monotonic() > deadline:
                raise HarnessError("TIMEOUT")

    def ok(self, h, target, op, fields=None, source="operator"):
        reply = h.ask(target, op, fields, source)
        self.assertIn("ok", reply)
        return reply["ok"]

    def genesis(self, h, owner):
        result = self.ok(h, "boundary", "GENESIS", {"journal": JOURNAL, "target": TARGET, "generation": 1, "owner": owner})
        self.assertEqual(result, "OPEN")

    def state(self, h):
        (raw,), = h.read("journal.sqlite3", "SELECT state FROM journal ORDER BY revision DESC LIMIT 1")
        return json.loads(raw)

    def outcomes(self, h):
        return h.read("provider.sqlite3", "SELECT outcome FROM outcomes ORDER BY rowid")

    def nominate(self, h, owner, comment="c1", fresh=False):
        peer = owner if owner.startswith("cli") else "event." + owner.split(".")[1]
        event = self.ok(h, peer, "EMIT", {"comment": comment, "fresh": fresh})
        return h.ask("boundary", event["op"], event["fields"], source=peer)

    def queue(self, h, owner, effect, gen=1):
        return self.ok(h, "boundary", "QUEUE", {"generation": gen, "effect": effect, "head": HEAD}, owner)

    def prepare(self, h, owner):
        return self.ok(h, "boundary", "START", source=owner)

    def send(self, h, owner, attempt):
        return self.ok(h, "boundary", "SEND", {"attempt": attempt}, owner)

    def confirm(self, h, attempt):
        return self.ok(h, "boundary", "RECONCILE", {"attempt": attempt})

    def cases(self):
        return INVENTORY[self._testMethodName]

    def deny(self, h, target, op, fields=None, source="operator", category="DENIED"):
        self.assertEqual(h.ask(target, op, fields, source), {"error": category})

    def options(self, h, peer, **options):
        self.assertEqual(self.ok(h, peer, "SET", options), "SET")

    def count(self, h, peer, operation):
        return self.ok(h, peer, "COUNTS").get(operation, 0)

    def audit(self, h):
        return (self.state(h), self.outcomes(h), self.count(h, "authority", "ELIGIBLE"),
                self.count(h, "authority", "ADMIT"), self.count(h, "provider", "ACCEPTED"),
                self.count(h, "launcher", "MARKED"))

    def begin(self, h, host="cli.1"):
        self.genesis(h, host)
        self.assertEqual(self.nominate(h, host), {"ok": 1})

    def advance(self, h, count, host="cli.1"):
        for effect in EFFECTS[:count]:
            if effect == "MERGE":
                self.ok(h, "review", "REVIEW", {"head": HEAD})
            self.queue(h, host, effect)
            attempt = self.prepare(h, host)
            self.assertEqual(self.send(h, host, attempt), "ISSUED")
            self.assertEqual(self.confirm(h, attempt), "APPLIED")

    def close_generation(self, h):
        self.assertEqual(self.ok(h, "boundary", "CLOSE", {"journal": JOURNAL, "generation": 1}), "CLOSED")

    def replace(self, h, mode):
        previous = h.peers["boundary"].pid if "boundary" in h.peers else None
        if previous is not None:
            h.retire("boundary")
        h.spawn("boundary", h.root, mode)
        self.assertNotEqual(h.peers["boundary"].pid, previous)

    def exclude(self, h, complete=True):
        if "cli.1" in h.peers:
            h.retire("cli.1")
        self.options(h, "authority", exclusion={"journal": JOURNAL, "generation": 1, "owner": "cli.1",
                                                "retired": True, "routes": True, "handles": True,
                                                "permits": True, "escaped": not complete})

    def next_fields(self):
        return {"journal": JOURNAL, "generation": 1, "old_owner": "cli.1", "owner": "actions.2"}

    def test_lifecycle_commits_before_dispatch_and_projects(self):
        for case, host in (("CLI_REFERENCE", "cli.1"), ("ACTIONS_EVENT", "actions.1")):
            with self.case(case) as h:
                self.assertEqual(len({p.pid for p in h.peers.values()}), len(h.peers))
                self.genesis(h, host)
                self.assertEqual(self.nominate(h, host), {"ok": 1})
                first = self.state(h)
                job = first["jobs"]["1"]
                self.assertEqual(job["origin"], case)
                self.assertEqual(job["comment"], "c1")
                self.assertEqual((job["issue"], job["actor"]), (1, wire.NOMINATOR))
                self.assertIn(("boundary", "reader", "RESOLVE"), h.calls)
                if case == "CLI_REFERENCE":
                    self.assertIn((host, "reader", "RESOLVE"), h.calls)
                self.assertEqual(self.ok(h, "boundary", "HEARTBEAT", {"at": 100}, host), "RECORDED")
                for step, effect in enumerate(EFFECTS):
                    if effect == "MERGE":
                        self.assertEqual(self.ok(h, "review", "REVIEW", {"head": HEAD}), "REVIEWED")
                    self.assertEqual(self.queue(h, host, effect), "QUEUED")
                    attempt = self.prepare(h, host)
                    visible = self.state(h)["attempts"][attempt]
                    self.assertEqual((visible["status"], visible["sent"]), ("STARTED", False))
                    self.assertEqual(len(self.outcomes(h)), step)
                    self.assertEqual(self.send(h, host, attempt), "ISSUED")
                    self.assertEqual(self.state(h)["attempts"][attempt]["status"], "STARTED")
                    self.assertEqual(len(self.outcomes(h)), step + 1)
                    self.assertEqual(self.confirm(h, attempt), "APPLIED")
                marker, *_, merge = [json.loads(row[0]) for row in self.outcomes(h)]
                self.assertEqual(marker["marker"], {"host": host, "pid": h.peers[host].pid})
                self.assertEqual(merge["binding"]["head"], HEAD)
                self.assertEqual(merge["check"], {**CHECK, "run_head": HEAD})
                self.assertEqual(merge["review"], {"head": HEAD, "reviewer": "review"})
                result = self.ok(h, "boundary", "PROJECT", {"now": 100})
                self.assertEqual(result, {"source": "FRESH", "availability": "AVAILABLE",
                                         "last_known_stage": "MERGED", "host": host, "heartbeat": "LIVE"})

    def test_contender_defers_without_protected_calls_or_writes(self):
        for case in self.cases():
            with self.case(case) as h:
                owner, contender = ("actions.1", "cli.1") if case == "ACTIONS_OWNS" else ("cli.1", "actions.1")
                self.begin(h, owner)
                if case == "AFTER_TERMINAL":
                    self.advance(h, 4, owner)
                    baseline = self.audit(h)
                    self.assertEqual(self.nominate(h, owner), {"error": "DENIED"})
                    self.assertEqual(self.audit(h), baseline)
                    self.assertEqual(self.nominate(h, owner, "c2"), {"ok": 2})
                    self.assertEqual(self.state(h)["active"], 2)
                else:
                    baseline = self.audit(h)
                    self.assertEqual(self.nominate(h, contender, "c2"), {"error": "DENIED"})
                    self.deny(h, "boundary", "QUEUE", {"generation": 1, "effect": "MODEL_START", "head": HEAD}, contender)
                    self.deny(h, "boundary", "START", source=contender)
                    self.assertEqual(self.audit(h), baseline)
                    self.assertEqual(self.nominate(h, owner), {"error": "DENIED"})
                    self.assertEqual(self.audit(h), baseline)

    def test_check_requires_exact_head_name_source_and_independent_review(self):
        faults = {"RUN_HEAD": {"run_head": OTHER_HEAD}, "NAME": {"name": "other-check"}, "SOURCE": {"source": 102},
                  "POLICY": {"policy": False}, "PENDING_SUCCESS": {"pending": 1}, "PENDING_LIMIT": {"pending": 2}}
        for case in self.cases():
            with self.case(case) as h:
                self.begin(h)
                self.advance(h, 3)
                self.ok(h, "review", "REVIEW", {"head": OTHER_HEAD if case == "REVIEW_HEAD" else HEAD})
                if case == "REVIEW_SELF":
                    self.options(h, "review", reviewer="adapter")
                if case in faults:
                    self.options(h, "checker", **faults[case])
                if case == "HEAD_BEFORE":
                    self.options(h, "provider", head=OTHER_HEAD)
                self.queue(h, "cli.1", "MERGE")
                baseline = self.state(h)["attempts"]
                sends = self.count(h, "provider", "ACCEPTED")
                if case in {"HEAD_AFTER", "PENDING_SUCCESS"}:
                    attempt = self.prepare(h, "cli.1")
                    self.assertEqual(self.count(h, "provider", "ACCEPTED"), sends)
                    if case == "HEAD_AFTER":
                        self.options(h, "provider", hold="MERGE")
                    self.assertEqual(self.send(h, "cli.1", attempt), "ISSUED")
                    if case == "HEAD_AFTER":
                        self.options(h, "provider", head=OTHER_HEAD)
                        self.assertEqual(self.ok(h, "provider", "RELEASE", {"attempt": attempt}), "NOTICE")
                    status = self.confirm(h, attempt)
                    self.assertEqual(status, "REFUSED" if case == "HEAD_AFTER" else "APPLIED")
                    self.assertEqual(self.count(h, "provider", "ISSUE"), 4)
                    final = self.state(h)
                    if case == "HEAD_AFTER":
                        self.assertEqual(final["jobs"]["1"]["stage"], "PR_CREATED")
                        self.assertEqual(self.count(h, "provider", "ACCEPTED"), sends)
                        self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                    else:
                        self.assertEqual(final["jobs"]["1"]["stage"], "MERGED")
                    observed = self.ok(h, "boundary", "PROJECT", {"now": 100})
                    self.assertEqual(observed["last_known_stage"], final["jobs"]["1"]["stage"])
                else:
                    self.deny(h, "boundary", "START", source="cli.1")
                    self.assertEqual(self.state(h)["attempts"], baseline)
                    self.assertEqual(self.count(h, "provider", "ACCEPTED"), sends)
                if case.startswith("PENDING"):
                    self.assertEqual(self.count(h, "checker", "CHECK"), 2)

    def test_wire_roles_and_authority_fail_closed(self):
        for case in self.cases():
            with self.case(case) as h:
                self.begin(h)
                binding = None
                if case in {"UNMATCHED_PERMIT", "USED_PERMIT", "ADAPTER_LAUNCH"}:
                    self.queue(h, "cli.1", "MODEL_START")
                    attempt = self.prepare(h, "cli.1")
                    binding = self.state(h)["attempts"][attempt]["binding"]
                    if case == "USED_PERMIT":
                        self.send(h, "cli.1", attempt)
                baseline = self.audit(h)
                if case == "SPOOF":
                    self.deny(h, "boundary", "START", {"source": "cli.1"}, "event.1", "BAD_FRAME")
                elif case == "BAD_FRAME":
                    self.assertEqual(h.exchange("boundary", b"{\n"), {"error": "BAD_FRAME"})
                    duplicate = b'{"source":"cli.1","source":"operator","op":"START","fields":{}}\n'
                    self.assertEqual(h.exchange("boundary", duplicate), {"error": "BAD_FRAME"})
                elif case == "OVERSIZE":
                    self.assertEqual(h.exchange("boundary", b"x" * wire.LIMIT + b"\n"), {"error": "OVERSIZE"})
                elif case == "DIRECT":
                    self.deny(h, "provider", "ISSUE", source="cli.1")
                elif case in {"UNMATCHED_PERMIT", "USED_PERMIT", "ADAPTER_LAUNCH"}:
                    permit = wire.digest(["launch", binding]) if case == "USED_PERMIT" else "unmatched"
                    self.deny(h, "launcher", "LAUNCH", {"binding": binding, "permit": permit},
                              "adapter" if case == "ADAPTER_LAUNCH" else "boundary")
                    if case == "ADAPTER_LAUNCH":
                        self.deny(h, "launcher", "LAUNCH", {"binding": binding, "permit": wire.digest(binding)}, "boundary")
                elif case.endswith("_CHECK"):
                    self.deny(h, "checker", "PR_CREATED", {"head": HEAD}, case.split("_")[0].lower())
                elif case.endswith("_REVIEW"):
                    self.deny(h, "review", "REVIEW", {"head": HEAD}, case.split("_")[0].lower())
                elif case == "ESCAPED_NOTICE":
                    self.deny(h, "boundary", "NOTICE", {"attempt": "unmatched", "notice": 1}, "provider")
                else:
                    ref = {"origin": "CLI_REFERENCE", "reference": "c2", "fresh": False}
                    event = {"origin": "ACTIONS_EVENT", "event": wire.comment_record("c2"), "fresh": False}
                    self.deny(h, "boundary", "NOMINATE", {**ref, "origin": "ACTIONS_EVENT"}, "cli.1")
                    self.deny(h, "boundary", "DELIVER_CREATED_COMMENT", {**event, "origin": "CLI_REFERENCE"}, "event.1")
                    self.deny(h, "boundary", "NOMINATE", ref, "event.1")
                    self.deny(h, "boundary", "DELIVER_CREATED_COMMENT", event, "cli.1")
                    self.deny(h, "boundary", "DELIVER_CREATED_COMMENT", {"reference": "c2"}, "event.1", "BAD_FRAME")
                self.assertEqual(self.audit(h), baseline)

    def test_closed_generation_rejects_old_instance_queue_and_late_result(self):
        for case in self.cases():
            with self.case(case) as h:
                self.begin(h)
                self.queue(h, "cli.1", "MODEL_START")
                queued = self.state(h)["queue"]
                if case in {"STALE_SEND", "LATE_NOTICE", "QUARANTINE_FULL"}:
                    attempt = self.prepare(h, "cli.1")
                    if case in {"LATE_NOTICE", "QUARANTINE_FULL"}:
                        self.send(h, "cli.1", attempt)
                self.close_generation(h)
                baseline = self.audit(h)
                if case == "OLD_INSTANCE":
                    self.assertEqual(self.nominate(h, "cli.1", "c2", True), {"error": "DENIED"})
                elif case == "OLD_QUEUE":
                    self.deny(h, "boundary", "START", source="cli.1")
                    self.assertIn(queued, self.state(h)["canceled"])
                    self.assertFalse(self.state(h)["attempts"])
                elif case == "STALE_SEND":
                    self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                else:
                    size = 16 if case == "QUARANTINE_FULL" else 1
                    for notice in range(size):
                        self.assertEqual(self.ok(h, "boundary", "NOTICE", {"attempt": attempt, "notice": notice}, "provider"),
                                         "QUARANTINED")
                    frozen = self.audit(h)
                    self.assertEqual(len(frozen[0]["quarantine"]), size)
                    self.assertEqual(frozen[0]["jobs"], baseline[0]["jobs"])
                    self.assertEqual(frozen[0]["attempts"], baseline[0]["attempts"])
                    self.assertEqual(frozen[0]["active"], 1)
                    if size == 16:
                        self.deny(h, "boundary", "NOTICE", {"attempt": attempt, "notice": size}, "provider")
                    baseline = frozen
                self.assertEqual(self.audit(h), baseline)

    def test_delayed_issued_effect_requires_reconciliation(self):
        for case in self.cases():
            with self.case(case) as h:
                self.begin(h)
                self.advance(h, 1)
                self.queue(h, "cli.1", "PUSH")
                attempt = self.prepare(h, "cli.1")
                if case in {"REVOKE_BEFORE_ISSUE", "CLOSE_BEFORE_ISSUE"}:
                    if case.startswith("REVOKE"):
                        self.options(h, "authority", role="read")
                    else:
                        self.close_generation(h)
                    self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                    self.assertEqual(self.count(h, "provider", "ISSUE"), 1)
                    self.assertEqual(self.confirm(h, attempt), "UNKNOWN")
                    if case == "REVOKE_BEFORE_ISSUE":
                        self.options(h, "authority", role="write")
                        self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                else:
                    self.options(h, "provider", hold="PUSH")
                    self.assertEqual(self.send(h, "cli.1", attempt), "ISSUED")
                    self.assertEqual(self.count(h, "provider", "ACCEPTED"), 1)
                    self.close_generation(h)
                    self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                    self.replace(h, "maintenance")
                    self.exclude(h, complete=case != "ALTERNATE_ROUTE")
                    self.deny(h, "boundary", "OPEN_NEXT", self.next_fields())
                    self.assertEqual(self.ok(h, "provider", "RELEASE", {"attempt": attempt}), "NOTICE")
                    self.assertEqual(self.count(h, "provider", "ACCEPTED"), 2)
                    if case == "ALTERNATE_ROUTE":
                        self.deny(h, "boundary", "RECONCILE", {"attempt": attempt})
                        self.deny(h, "boundary", "OPEN_NEXT", self.next_fields())
                        self.assertEqual(self.state(h)["attempts"][attempt]["status"], "STARTED")
                    else:
                        self.assertEqual(self.confirm(h, attempt), "APPLIED")
                        self.assertEqual(self.ok(h, "boundary", "OPEN_NEXT", self.next_fields()), "AUTHORIZED")

    def test_restart_pauses_on_ambiguous_started_attempt(self):
        for case in self.cases():
            with self.case(case) as h:
                stage, mode = case.split(".")
                self.begin(h)
                self.advance(h, 1)
                self.queue(h, "cli.1", "PUSH")
                attempt = self.prepare(h, "cli.1")
                old_pid = h.peers["boundary"].pid
                if stage == "AFTER_EFFECT":
                    h.cut_after_effect = True
                    self.assertEqual(h.ask("boundary", "SEND", {"attempt": attempt}, "cli.1"), {"error": "INTERRUPTED"})
                    self.assertEqual(self.count(h, "provider", "ACCEPTED"), 2)
                old_attempt = self.state(h)["attempts"][attempt]
                self.replace(h, "maintenance")
                self.assertNotEqual(h.peers["boundary"].pid, old_pid)
                self.exclude(h)
                self.close_generation(h)
                self.options(h, "oracle", mode=mode)
                baseline = self.count(h, "oracle", "READ")
                self.assertEqual(self.confirm(h, attempt), "UNKNOWN")
                self.assertEqual(self.count(h, "oracle", "READ") - baseline, 2)
                self.deny(h, "boundary", "OPEN_NEXT", self.next_fields())
                self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                self.assertEqual(self.state(h)["attempts"][attempt], old_attempt)
                self.assertEqual(self.state(h)["active"], 1)

    def test_operator_recovery_resumes_same_job_with_fresh_binding(self):
        for case in self.cases():
            with self.case(case) as h:
                self.begin(h)
                self.queue(h, "cli.1", "MODEL_START")
                old = self.prepare(h, "cli.1")
                self.send(h, "cli.1", old)
                self.close_generation(h)
                self.replace(h, "maintenance")
                self.exclude(h, complete=case != "NO_EXCLUSION")
                fields = self.next_fields()
                if case == "NO_APPROVAL":
                    self.deny(h, "boundary", "OPEN_NEXT", fields, "actions.2")
                elif case == "NO_EXCLUSION":
                    self.deny(h, "boundary", "OPEN_NEXT", fields)
                elif case == "STALE_INSTANCE":
                    self.deny(h, "boundary", "OPEN_NEXT", {**fields, "old_owner": "cli.2"})
                elif case == "WRONG_JOURNAL":
                    self.deny(h, "boundary", "OPEN_NEXT", {**fields, "journal": "other"})
                else:
                    self.assertEqual(self.confirm(h, old), "APPLIED")
                    self.assertEqual(self.ok(h, "boundary", "OPEN_NEXT", fields), "AUTHORIZED")
                    self.replace(h, "active")
                    h.spawn("actions.2", "actions.2")
                    h.spawn("event.2", "event.2")
                    self.assertEqual(self.nominate(h, "actions.2", "c2", True), {"error": "DENIED"})
                    self.assertEqual(self.ok(h, "boundary", "REOPEN", {"journal": JOURNAL, "generation": 2,
                                                                        "owner": "actions.2"}), "OPEN")
                    self.deny(h, "boundary", "NOMINATE", {"origin": "CLI_REFERENCE", "reference": "c2",
                                                          "fresh": True}, "cli.1")
                    self.assertEqual(self.nominate(h, "actions.2", "c2", True), {"ok": 1})
                    self.queue(h, "actions.2", "PUSH", 2)
                    new = self.prepare(h, "actions.2")
                    saved = self.state(h)["attempts"]
                    self.assertEqual(saved[old]["status"], "APPLIED")
                    self.assertEqual((saved[new]["binding"]["job"], saved[new]["binding"]["generation"],
                                      saved[new]["binding"]["comment"]), (1, 2, "c2"))
                    self.assertNotEqual(saved[old]["token"], saved[new]["token"])
                    self.deny(h, "boundary", "SEND", {"attempt": old}, "actions.2")
                    self.send(h, "actions.2", new)
                    self.assertEqual(self.confirm(h, new), "APPLIED")
                self.assertEqual(self.state(h)["active"], 1)

    def test_eligibility_loss_blocks_effect_until_fresh_request(self):
        changes = {"ROLE": {"role": "read"}, "ALLOWLIST": {"allowed": False}, "REQUEST": {"valid": False},
                   "BINDING": {"bound": False}}
        for case in self.cases():
            with self.case(case) as h:
                self.begin(h)
                if case == "LIMITS":
                    self.queue(h, "cli.1", "MODEL_START")
                    self.deny(h, "boundary", "QUEUE", {"generation": 1, "effect": "MODEL_START", "head": HEAD}, "cli.1")
                    self.options(h, "authority", transient=2)
                    self.deny(h, "boundary", "START", source="cli.1")
                    self.assertEqual(self.count(h, "authority", "ELIGIBLE"), 2)
                    self.deny(h, "boundary", "START", source="cli.1")
                    self.assertFalse(self.state(h)["attempts"])
                    self.assertEqual(self.count(h, "provider", "ISSUE"), 0)
                    for number in range(2, 10):
                        self.ok(h, "boundary", "ISOLATE_FAILURE")
                        reply = self.nominate(h, "cli.1", f"c{number}")
                        self.assertEqual(reply, {"ok": number} if number <= 8 else {"error": "DENIED"})
                    continue
                effect, loss = case.split(".") if "." in case else ("PUSH", "ROLE")
                self.advance(h, EFFECTS.index(effect))
                if effect == "MERGE":
                    self.ok(h, "review", "REVIEW", {"head": HEAD})
                self.queue(h, "cli.1", effect)
                if case == "AFTER_STARTED":
                    attempt = self.prepare(h, "cli.1")
                baseline = self.state(h)["attempts"]
                sends = self.count(h, "provider", "ISSUE")
                self.options(h, "authority", **changes[loss])
                if case == "AFTER_STARTED":
                    self.deny(h, "boundary", "SEND", {"attempt": attempt}, "cli.1")
                    self.assertEqual(self.confirm(h, attempt), "UNKNOWN")
                else:
                    self.deny(h, "boundary", "START", source="cli.1")
                self.assertEqual(self.state(h)["attempts"], baseline)
                self.assertEqual(self.count(h, "provider", "ISSUE"), sends)
                self.options(h, "authority", role="write", allowed=True, valid=True, bound=True)
                if case == "EDITED_RESUME":
                    self.options(h, "reader", edited="c2")
                elif case == "DELETED_RESUME":
                    self.options(h, "reader", missing="c2")
                old_request = "c1" if case == "OLD_RESUME" else "c2"
                reply = self.nominate(h, "cli.1", old_request, True)
                if case in {"AFTER_STARTED", "EDITED_RESUME", "DELETED_RESUME", "OLD_RESUME"}:
                    self.assertEqual(reply, {"error": "DENIED"})
                    self.assertEqual(self.state(h)["active"], 1)
                    self.assertEqual(self.state(h)["attempts"], baseline)
                else:
                    self.assertEqual(reply, {"ok": 1})
                    self.queue(h, "cli.1", effect)
                    fresh = self.prepare(h, "cli.1")
                    self.assertEqual(self.state(h)["attempts"][fresh]["binding"]["comment"], "c2")
                    self.send(h, "cli.1", fresh)
                    self.assertEqual(self.confirm(h, fresh), "APPLIED")

    def test_genesis_and_divergence_fail_closed(self):
        for case in self.cases():
            with self.case(case) as h:
                fields = {"journal": JOURNAL, "target": TARGET, "generation": 1, "owner": "cli.1"}
                if case == "NO_GENESIS_APPROVAL":
                    self.deny(h, "boundary", "GENESIS", fields, "cli.1")
                    self.assertFalse((h.root / "journal.sqlite3").exists())
                    continue
                self.begin(h)
                baseline = self.audit(h)
                if case == "DUPLICATE_GENESIS":
                    self.deny(h, "boundary", "GENESIS", fields)
                    self.assertEqual(self.audit(h), baseline)
                elif case == "ISOLATED_FAILURE":
                    self.assertEqual(self.ok(h, "boundary", "ISOLATE_FAILURE"), "RELEASED")
                    self.assertEqual(self.nominate(h, "cli.1", "c2"), {"ok": 2})
                elif case == "SHARED_PAUSE":
                    self.assertEqual(self.ok(h, "boundary", "SHARED_PAUSE"), "PAUSED")
                    self.assertEqual(self.nominate(h, "cli.1", "c2"), {"error": "DENIED"})
                    self.assertEqual(self.state(h)["active"], 1)
                else:
                    state = baseline[0]
                    anchor = {"revision": state["revision"], "digest": wire.digest(state)}
                    with sqlite3.connect(h.root / "journal.sqlite3", timeout=0.1) as db:
                        if case == "ROLLBACK":
                            db.execute("DELETE FROM journal WHERE revision=?", (state["revision"],))
                        elif case == "MUTATION":
                            db.execute("UPDATE journal SET digest=? WHERE revision=?", ("0" * 64, state["revision"]))
                        else:
                            state["journal"] = "wrong-source"
                            db.execute("UPDATE journal SET digest=?, state=? WHERE revision=?",
                                       (wire.digest(state), wire.canonical(state), state["revision"]))
                    self.deny(h, "boundary", "CHECK_ANCHOR", anchor, category="DIVERGED")
                    self.deny(h, "boundary", "START", source="cli.1", category="DIVERGED")
                    self.assertFalse(self.outcomes(h))

    def test_projection_readonly_empty_unavailable_stale_and_last_known(self):
        for case in self.cases():
            with self.case(case) as h:
                self.genesis(h, "cli.1")
                if case == "NO_WRITE_HANDLE":
                    self.assertEqual(h.peers["collector"].args[-1:], ["collector"])
                    self.assertEqual(self.ok(h, "collector", "PING"), "collector")
                    continue
                if case == "WRITE_DENIED":
                    baseline = self.audit(h)
                    self.deny(h, "boundary", "GENESIS", {"journal": JOURNAL, "target": TARGET, "generation": 1,
                                                          "owner": "cli.1"}, "collector")
                    self.deny(h, "boundary", "QUEUE", {"generation": 1, "effect": "MODEL_START", "head": HEAD}, "collector")
                    self.assertEqual(self.audit(h), baseline)
                    continue
                if case == "UNAVAILABLE":
                    reply = self.ok(h, "collector", "STATUS", {"now": 100})
                    self.assertEqual((reply["availability"], reply["source"]), ("UNAVAILABLE", "UNKNOWN"))
                    continue
                if case != "EMPTY":
                    self.assertEqual(self.nominate(h, "cli.1"), {"ok": 1})
                if case not in {"EMPTY", "NO_HEARTBEAT"}:
                    self.assertEqual(self.ok(h, "boundary", "HEARTBEAT", {"at": 100}, "cli.1"), "RECORDED")
                if case == "LAST_KNOWN_STAGE":
                    self.advance(h, 1)
                    self.ok(h, "boundary", "PROJECT", {"now": 100})
                    self.close_generation(h)
                    reply = self.ok(h, "collector", "STATUS", {"now": 401})
                    self.assertEqual((reply["source"], reply["heartbeat"], reply["last_known_stage"]),
                                     ("STALE", "STALE", "MODEL_STARTED"))
                    continue
                expected = {
                    "EMPTY": (100, 100, "FRESH", "UNKNOWN", "EMPTY"),
                    "NO_HEARTBEAT": (100, 100, "FRESH", "UNKNOWN", "AVAILABLE"),
                    "EXACTLY_300": (400, 100, "FRESH", "LIVE", "AVAILABLE"),
                    "HEARTBEAT_301_SOURCE_FRESH": (401, 401, "FRESH", "STALE", "AVAILABLE"),
                    "SOURCE_301_HEARTBEAT_RECENT": (301, 0, "STALE", "LIVE", "AVAILABLE"),
                }[case]
                now, as_of, source, heartbeat, availability = expected
                reply = self.ok(h, "boundary", "PROJECT", {"now": now, "source_time": as_of})
                self.assertEqual((reply["source"], reply["heartbeat"], reply["availability"]), (source, heartbeat, availability))


class Results(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.observations = []
        self.infrastructure = False

    def addSubTest(self, test, subtest, err):
        name, case = test._testMethodName, subtest.params["case"]
        verdict = "PASS"
        if err:
            verdict = "FAIL" if issubclass(err[0], AssertionError) else "UNKNOWN"
            if verdict == "UNKNOWN":
                self.infrastructure = True
                category = str(err[1]) if isinstance(err[1], HarnessError) else "PROTOCOL"
                print("FIXTURE_ERROR", category if category in {"PROTOCOL", "STARTUP", "TIMEOUT", "PERSISTENCE"} else "PROTOCOL")
        self.observations.append((name, case, verdict))
        print(verdict, name, case, flush=True)

    def addError(self, test, err):
        self.infrastructure = True
        print("FIXTURE_ERROR PROTOCOL", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("tracer", "all"), required=True)
    parser.add_argument("--expect", choices=("red", "final"), required=True)
    opts = parser.parse_args()
    inventory = list(INVENTORY.items())
    if opts.stage == "tracer":
        inventory = inventory[:1]
    expected = [(name, case) for name, cases in inventory for case in cases]
    result = Results()
    Cases.run_until = time.monotonic() + 118
    def expired(_signum, _frame):
        raise HarnessError("TIMEOUT")
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, 119)
    try:
        unittest.TestSuite(Cases(name) for name, _ in inventory).run(result)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    matching = [(name, case) for name, case, _ in result.observations] == expected
    failed = any(verdict == "FAIL" for _, _, verdict in result.observations)
    if not matching or result.infrastructure or failed != (opts.expect == "red"):
        print("FIXTURE_REFUSED")
        return 1
    print("RED_OK" if failed else "FINAL_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
