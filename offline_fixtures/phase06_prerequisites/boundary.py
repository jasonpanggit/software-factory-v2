"""Isolated fixture boundary; not a deployable adapter."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3


class Boundary:
    def __init__(self, args, call, wire):
        root, self.mode = args
        self.file = Path(root) / "journal.sqlite3"
        self.call, self.w = call, wire
        self.require = wire.require
        self.keys = wire.keys
        self.bound_generation = None
        self.diverged = False

    def handle(self, source, op, fields):
        self.require(not self.diverged, "DIVERGED")
        if op == "GENESIS":
            return self.genesis(source, fields)
        try:
            state = self.load()
        except self.w.Fault as exc:
            if str(exc) == "DIVERGED":
                self.diverged = True
            raise
        except (TypeError, ValueError, KeyError, sqlite3.Error):
            self.diverged = True
            self.require(False, "DIVERGED")
        if op in {"NOMINATE", "DELIVER_CREATED_COMMENT"}:
            return self.nominate(state, source, op, fields)
        operations = {
            "QUEUE": self.queue, "START": self.start, "SEND": self.send, "RECONCILE": self.reconcile,
            "PROJECT": self.project, "HEARTBEAT": self.heartbeat, "CLOSE": self.close_generation,
            "NOTICE": self.notice, "OPEN_NEXT": self.open_next, "REOPEN": self.reopen,
            "ISOLATE_FAILURE": self.isolate_failure, "SHARED_PAUSE": self.shared_pause, "CHECK_ANCHOR": self.check_anchor,
        }
        self.require(op in operations)
        return operations[op](state, source, fields)

    def genesis(self, source, fields):
        self.keys(fields, "journal", "target", "generation", "owner")
        self.require(source == "operator" and self.mode == "active")
        self.require(fields["journal"] == self.w.JOURNAL and fields["target"] == self.w.TARGET)
        self.require(fields["generation"] == 1 and fields["owner"] in {"cli.1", "actions.1"})
        self.require(not self.file.exists())
        state = {
            **fields, "closed": False, "revision": 1, "active": None, "jobs": {},
            "requests": [], "queue": None, "attempts": {}, "quarantine": [],
            "canceled": [], "audit": [], "last": None, "heartbeat": None, "activation": None, "shared_paused": False,
        }
        with closing(self.w.connect(self.file, "rwc")) as db, db:
            db.execute("CREATE TABLE journal (revision INTEGER PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL)")
            self.insert(db, state)
        self.bound_generation = 1
        return "OPEN"

    def latest(self, db):
        row = db.execute("SELECT revision,digest,state FROM journal ORDER BY revision DESC LIMIT 1").fetchone()
        self.require(row is not None, "PERSISTENCE")
        rev, digest, raw = row
        state = json.loads(raw)
        count, first = db.execute("SELECT count(*),min(revision) FROM journal").fetchone()
        self.require(first == 1 and count == rev and state["revision"] == rev, "DIVERGED")
        self.require(self.w.digest(state) == digest, "DIVERGED")
        self.require(state["journal"] == self.w.JOURNAL and state["target"] == self.w.TARGET, "DIVERGED")
        return state

    def load(self):
        with closing(self.w.connect(self.file, "ro")) as db:
            return self.latest(db)

    def insert(self, db, state):
        db.execute("INSERT INTO journal VALUES (?,?,?)", (state["revision"], self.w.digest(state), self.w.canonical(state)))

    def save(self, state):
        with closing(self.w.connect(self.file, "rw")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.require(self.latest(db)["revision"] == state["revision"] < 512, "DIVERGED")
            state["revision"] += 1
            self.insert(db, state)

    def owner(self, state, source):
        self.require(self.bound_generation == state["generation"] and self.mode == "active")
        self.require(not state["closed"] and not state["shared_paused"] and source == state["owner"])

    def valid_comment(self, record):
        self.require(isinstance(record, dict) and record == self.w.comment_record(record["comment"]))

    def nominate(self, state, source, op, fields):
        if op == "NOMINATE":
            self.keys(fields, "origin", "reference", "fresh")
            self.require(source in self.w.CLI_HOSTS and fields["origin"] == "CLI_REFERENCE")
            owner, reference = source, fields["reference"]
        else:
            self.keys(fields, "origin", "event", "fresh")
            self.require(source in self.w.EVENTS and fields["origin"] == "ACTIONS_EVENT")
            owner = self.w.EVENTS[source]
            reference = fields["event"]["comment"]
        self.owner(state, owner)
        self.require(type(fields["fresh"]) is bool, "BAD_FRAME")
        self.require(reference not in state["requests"] and len(state["requests"]) < 32)
        try:
            record = self.call("reader", "RESOLVE", {"comment": reference})
            self.valid_comment(record)
            if op == "DELIVER_CREATED_COMMENT":
                self.require(fields["event"] == record)
            self.require(self.call("authority", "ADMIT", {"owner": owner, "comment": reference,
                                                          "target": state["target"], "actor": record["actor"],
                                                          "issue": record["issue"]}) == "ELIGIBLE")
        except self.w.Fault:
            state["audit"] = (state["audit"] + ["INVALID_NOMINATION"])[-16:]
            self.save(state)
            raise
        if fields["fresh"]:
            job = self.job(state)
            self.require(job["status"] == "PAUSED" and not self.uncertain(state))
            job_id = state["active"]
            job.update(comment=reference, origin=fields["origin"], status="ACTIVE", host=owner)
        else:
            self.require(state["active"] is None and len(state["jobs"]) < 8)
            job_id = len(state["jobs"]) + 1
            state["jobs"][str(job_id)] = {
                "step": 0, "stage": "ACCEPTED", "status": "ACTIVE", "host": owner,
                "comment": reference, "origin": fields["origin"], "actor": record["actor"], "issue": record["issue"],
            }
        state["requests"].append(reference)
        state["last"] = state["active"] = job_id
        state["heartbeat"] = None
        self.save(state)
        return job_id

    def job(self, state):
        self.require(state["active"] is not None)
        return state["jobs"][str(state["active"])]

    def queue(self, state, source, fields):
        self.keys(fields, "generation", "effect", "head")
        self.owner(state, source)
        job = self.job(state)
        step = job["step"]
        self.require(job["status"] == "ACTIVE" and state["queue"] is None)
        self.require(fields["generation"] == state["generation"] and fields["head"] == self.w.HEAD)
        self.require(fields["effect"] == self.w.EFFECTS[step])
        self.require(not any(a["binding"]["job"] == state["active"] and a["binding"]["step"] == step
                             for a in state["attempts"].values()))
        binding = {
            **fields, "owner": source, "step": step, "job": state["active"], "comment": job["comment"],
            "target": state["target"], "journal": state["journal"], "actor": job["actor"], "issue": job["issue"],
        }
        binding["attempt"] = self.w.digest(binding)
        state["queue"] = binding
        self.save(state)
        return "QUEUED"

    def current(self, binding):
        record = self.call("reader", "RESOLVE", {"comment": binding["comment"]})
        self.valid_comment(record)
        self.require(all(binding[k] == record[k] for k in ("actor", "issue", "comment")))
        for _ in range(2):
            try:
                token = self.call("authority", "ELIGIBLE", {"binding": binding})
            except self.w.Fault as exc:
                if str(exc) != "TRANSIENT":
                    raise
            else:
                self.require(token == self.w.digest(binding))
                return token
        self.require(False)

    def merge_gate(self, head):
        self.require(self.call("provider", "PR_HEAD", {}) == head)
        expected_check = {**self.w.CHECK, "run_head": head}
        for _ in range(2):
            check = self.call("checker", "CHECK", {"head": head})
            if check["status"] != "PENDING":
                break
        self.require(check["status"] == "SUCCESS" and check["policy"] is True)
        self.require(all(check[key] == value for key, value in expected_check.items()))
        review = self.call("review", "READ", {"head": head})
        self.require(review == {"head": head, "reviewer": "review"})
        return expected_check, review

    def start(self, state, source, fields):
        self.keys(fields)
        self.owner(state, source)
        binding = state["queue"]
        self.require(binding is not None and binding["owner"] == source and binding["generation"] == state["generation"])
        self.require(self.job(state)["status"] == "ACTIVE")
        check, review = (None, None)
        try:
            token = self.current(binding)
            if binding["effect"] == "MERGE":
                check, review = self.merge_gate(binding["head"])
        except self.w.Fault:
            self.pause_job(state)
            self.save(state)
            raise
        attempt = binding["attempt"]
        self.require(attempt not in state["attempts"])
        state["attempts"][attempt] = {
            "binding": binding, "status": "STARTED", "sent": False, "token": token,
            "check": check, "review": review,
        }
        state["queue"] = None
        self.save(state)
        return attempt

    def send(self, state, source, fields):
        self.keys(fields, "attempt")
        self.owner(state, source)
        attempt = state["attempts"].get(fields["attempt"])
        self.require(attempt is not None and attempt["status"] == "STARTED" and not attempt["sent"])
        binding = attempt["binding"]
        self.require(binding["generation"] == state["generation"] and binding["owner"] == source)
        self.require(binding["job"] == state["active"] and self.job(state)["status"] == "ACTIVE")
        try:
            self.require(self.current(binding) == attempt["token"])
        except self.w.Fault:
            self.pause_job(state)
            self.save(state)
            raise
        attempt["sent"] = True
        self.save(state)
        try:
            marker = None
            if binding["effect"] == "MODEL_START":
                permit = self.call("authority", "LAUNCH_PERMIT", {"binding": binding, "token": attempt["token"]})
                marker = self.call("launcher", "LAUNCH", {"binding": binding, "permit": permit})
            self.call("provider", "ISSUE", {"binding": binding, "marker": marker,
                                            "check": attempt["check"], "review": attempt["review"]})
        except self.w.Fault:
            self.pause_job(state)
            self.save(state)
            raise
        return "ISSUED"

    def reconcile(self, state, source, fields):
        self.keys(fields, "attempt")
        self.require(source == "operator")
        self.require(not state["shared_paused"])
        if self.mode == "maintenance":
            self.require(state["closed"] and self.excluded(state))
        else:
            self.require(self.bound_generation == state["generation"])
        attempt = state["attempts"].get(fields["attempt"])
        self.require(attempt is not None)
        if attempt["status"] != "STARTED":
            return attempt["status"]
        binding = attempt["binding"]
        for _ in range(2):
            try:
                evidence = self.call("oracle", "READ", fields)
            except self.w.Fault as exc:
                if str(exc) not in {"UNAVAILABLE", "PERSISTENCE"}:
                    raise
                continue
            if evidence and evidence.get("binding") == binding and evidence.get("outcome") in {"APPLIED", "REFUSED"}:
                break
        else:
            if self.job(state)["status"] == "ACTIVE":
                self.pause_job(state)
                self.save(state)
            return "UNKNOWN"
        job = state["jobs"][str(binding["job"])]
        outcome = attempt["status"] = evidence["outcome"]
        if outcome == "APPLIED":
            self.require(job["step"] == binding["step"], "DIVERGED")
            job["step"] += 1
            job["stage"] = self.w.STAGES[job["step"]]
            if job["step"] == len(self.w.EFFECTS):
                job["status"] = "MERGED"
                state["active"] = None
        else:
            job["status"] = "REFUSED"
        self.save(state)
        return outcome

    def project(self, state, source, fields):
        if "source_time" in fields:
            self.keys(fields, "now", "source_time")
        else:
            self.keys(fields, "now")
        self.require(source == "operator")
        last = state["jobs"].get(str(state["last"]))
        now = self.w.case_clock(fields["now"])
        return self.call("collector", "OBSERVE", {
            "now": now, "source_time": self.w.case_clock(fields.get("source_time", now)),
            "host": last["host"] if last else None,
            "stage": last["stage"] if last else None, "heartbeat": state["heartbeat"],
        })

    def heartbeat(self, state, source, fields):
        self.keys(fields, "at")
        self.owner(state, source)
        self.require(self.job(state)["status"] == "ACTIVE")
        at = self.w.case_clock(fields["at"])
        self.require(state["heartbeat"] is None or at >= state["heartbeat"])
        state["heartbeat"] = at
        self.save(state)
        return "RECORDED"

    def pause_job(self, state):
        if state["queue"] is not None:
            state["canceled"].append(state["queue"])
            state["queue"] = None
        if state["active"] is not None and self.job(state)["status"] == "ACTIVE":
            self.job(state)["status"] = "PAUSED"

    def excluded(self, state):
        scope = {key: state[key] for key in ("journal", "generation", "owner")}
        return self.call("authority", "EXCLUDED", scope) is True

    def close_generation(self, state, source, fields):
        self.keys(fields, "journal", "generation")
        self.require(source == "operator" and fields == {key: state[key] for key in fields})
        self.require(self.excluded(state) if self.mode == "maintenance" else self.bound_generation == state["generation"])
        if not state["closed"]:
            state["closed"] = True
            self.pause_job(state)
            self.save(state)
        return "CLOSED"

    def uncertain(self, state):
        return any(attempt["status"] in {"STARTED", "REFUSED"} for attempt in state["attempts"].values())

    def notice(self, state, source, fields):
        self.keys(fields, "attempt", "notice")
        self.require(source == "provider" and type(fields["notice"]) is int and 0 <= fields["notice"] < 100)
        attempt = state["attempts"].get(fields["attempt"])
        self.require(attempt is not None and attempt["sent"])
        if not state["closed"] and attempt["binding"]["generation"] == state["generation"]:
            return "UNCONFIRMED"
        quarantine = state["quarantine"]
        self.require(len(quarantine) < 16 and fields not in quarantine)
        quarantine.append(fields)
        self.save(state)
        return "QUARANTINED"

    def open_next(self, state, source, fields):
        self.keys(fields, "journal", "generation", "old_owner", "owner")
        self.require(source == "operator" and self.mode == "maintenance" and state["closed"])
        self.require(not state["shared_paused"] and state["activation"] is None and state["generation"] < 4)
        self.require(fields["journal"] == state["journal"] and fields["generation"] == state["generation"])
        self.require(fields["old_owner"] == state["owner"])
        self.require(fields["owner"] in self.w.HOSTS and fields["owner"].endswith(f'.{state["generation"] + 1}'))
        self.require(self.excluded(state) and not self.uncertain(state))
        state["activation"] = {"journal": state["journal"], "generation": state["generation"] + 1,
                               "owner": fields["owner"]}
        self.save(state)
        return "AUTHORIZED"

    def reopen(self, state, source, fields):
        self.keys(fields, "journal", "generation", "owner")
        self.require(source == "operator" and self.mode == "active" and self.bound_generation is None)
        self.require(state["closed"] and not state["shared_paused"] and state["activation"] == fields)
        self.require(self.excluded(state) and not self.uncertain(state))
        state.update(activation=None, closed=False, generation=fields["generation"], owner=fields["owner"])
        self.save(state)
        self.bound_generation = state["generation"]
        return "OPEN"

    def isolate_failure(self, state, source, fields):
        self.keys(fields)
        self.require(source == "operator" and not state["closed"] and not state["shared_paused"])
        self.require(self.bound_generation == state["generation"] and not self.uncertain(state))
        job = self.job(state)
        self.require(not any(a["binding"]["job"] == state["active"] for a in state["attempts"].values()))
        self.pause_job(state)
        job["status"] = "ISOLATED_FAILURE"
        state["active"] = None
        self.save(state)
        return "RELEASED"

    def shared_pause(self, state, source, fields):
        self.keys(fields)
        self.require(source == "operator" and self.bound_generation == state["generation"])
        self.pause_job(state)
        state["shared_paused"] = True
        self.save(state)
        return "PAUSED"

    def check_anchor(self, state, source, fields):
        self.keys(fields, "revision", "digest")
        self.require(source == "operator")
        self.diverged = fields != {"revision": state["revision"], "digest": self.w.digest(state)}
        self.require(not self.diverged, "DIVERGED")
        return "MATCHED"
