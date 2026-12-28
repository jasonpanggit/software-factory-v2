"""Closed wire protocol for local, synthetic Phase 06 actors."""

from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys


LIMIT = 4096
EFFECTS = ("MODEL_START", "PUSH", "PR_CREATE", "MERGE")
HEAD = "a" * 40
OTHER_HEAD = "b" * 40
TARGET = "fake-repository"
JOURNAL = "fake-journal"
CHECK = {"name": "fake-required-check", "source": 101}
STAGES = ("ACCEPTED", "MODEL_STARTED", "PUSHED", "PR_CREATED", "MERGED")
NOMINATOR = "fake-maintainer"
HOSTS = {f"{host}.{gen}" for host in ("cli", "actions") for gen in range(1, 5)}
CLI_HOSTS = {host for host in HOSTS if host.startswith("cli.")}
EVENTS = {f"event.{gen}": f"actions.{gen}" for gen in range(1, 5)}
CONFIG_KEYS = {
    "reader": {"edited", "missing"},
    "authority": {"role", "allowed", "valid", "bound", "transient", "exclusion", "launch_allowed"},
    "checker": {"run_head", "name", "source", "policy", "pending"},
    "review": {"reviewer"},
    "provider": {"head", "hold"},
    "oracle": {"mode"},
}


class Fault(Exception):
    """Only fixed categories cross the wire."""


def require(condition, category="DENIED"):
    if not condition:
        raise Fault(category)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def connect(path, mode):
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode, uri=True, timeout=0.1)
    if mode != "ro":
        db.execute("PRAGMA synchronous=FULL")
    return db


def comment_record(comment):
    require(isinstance(comment, str) and comment in {f"c{i}" for i in range(1, 40)})
    return {"repository": TARGET, "issue": 1, "comment": comment, "actor": NOMINATOR,
            "body": "/factory run", "action": "created", "kind": "issue", "edited": False}


def keys(fields, *names):
    require(set(fields) == set(names), "BAD_FRAME")


def case_clock(value):
    require(type(value) is int and 0 <= value <= 100_000, "BAD_FRAME")
    return value


def read_frame():
    raw = sys.stdin.buffer.readline(LIMIT + 1)
    if not raw:
        return None
    if len(raw) > LIMIT or not raw.endswith(b"\n"):
        while raw and not raw.endswith(b"\n"):
            raw = sys.stdin.buffer.readline(LIMIT + 1)
        raise Fault("OVERSIZE")
    try:
        return json.loads(raw, object_pairs_hook=wire_object, parse_constant=bad_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise Fault("BAD_FRAME") from None


def wire_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "BAD_FRAME")
    return result


def bad_constant(_value):
    raise Fault("BAD_FRAME")


def send(value):
    raw = canonical(value).encode() + b"\n"
    require(len(raw) <= LIMIT, "OVERSIZE")
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()


def call(peer, op, fields):
    send({"call": {"peer": peer, "op": op, "fields": fields}})
    reply = read_frame()
    require(isinstance(reply, dict) and set(reply) in ({"ok"}, {"error"}), "PROTOCOL")
    if "error" in reply:
        require(False, reply["error"])
    return reply["ok"]


def load_boundary():
    spec = importlib.util.spec_from_file_location("fixture_boundary", Path(__file__).with_name("boundary.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Actors:
    def __init__(self, role, args):
        self.role = role
        self.local = args[0] if args and role in {"cli", "actions", "event"} else None
        self.config = {}
        self.counts = {}
        self.permits = {}
        self.markers = set()
        self.head = None
        self.checkout_head = None
        self.review = None
        self.last = None
        self.refresh = None
        self.pending = {}
        if role in {"provider", "oracle"}:
            self.file = Path(args[0]) / "provider.sqlite3"
        if role == "provider":
            with closing(connect(self.file, "rwc")) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS outcomes (attempt TEXT PRIMARY KEY, outcome TEXT NOT NULL)")

    def handle(self, source, op, fields):
        if op == "PING":
            keys(fields)
            require(source == "operator")
            return self.role
        if op == "COUNTS":
            keys(fields)
            require(source == "operator")
            return self.counts
        if op == "SET":
            require(source == "operator" and self.role in CONFIG_KEYS and set(fields) <= CONFIG_KEYS[self.role])
            self.config.update(fields)
            if self.role == "provider" and "head" in fields:
                self.head = fields["head"]
            return "SET"
        self.counts[op] = self.counts.get(op, 0) + 1
        return getattr(self, "_" + self.role)(source, op, fields)

    def _reader(self, source, op, fields):
        require(op == "RESOLVE" and (source == "boundary" or source in CLI_HOSTS))
        keys(fields, "comment")
        record = comment_record(fields["comment"])
        if record["comment"] == self.config.get("missing"):
            return None
        if record["comment"] == self.config.get("edited"):
            record["edited"] = True
        return record

    def _cli(self, source, op, fields):
        if op == "EMIT":
            require(source == "operator")
            keys(fields, "comment", "fresh")
            call("reader", "RESOLVE", {"comment": fields["comment"]})
            return {"op": "NOMINATE", "fields": {"reference": fields["comment"], "origin": "CLI_REFERENCE",
                                                 "fresh": fields["fresh"]}}
        return self._mark(source, op, fields)

    def _actions(self, source, op, fields):
        return self._mark(source, op, fields)

    def _event(self, source, op, fields):
        require(source == "operator" and op == "EMIT")
        keys(fields, "comment", "fresh")
        return {"op": "DELIVER_CREATED_COMMENT", "fields": {"event": comment_record(fields["comment"]),
                                                            "origin": "ACTIONS_EVENT", "fresh": fields["fresh"]}}

    def _mark(self, source, op, fields):
        require(source == "launcher" and op == "MARK")
        keys(fields, "binding", "permit")
        binding = fields["binding"]
        require(binding["owner"] == self.local and binding["effect"] == "MODEL_START")
        require(binding["attempt"] not in self.markers)
        require(call("authority", "CONSUME_LAUNCH", fields) == "CONSUMED")
        self.markers.add(binding["attempt"])
        return {"host": self.local, "pid": os.getpid()}

    def eligible(self):
        require(self.config.get("role", "write") in {"write", "maintain", "admin"})
        require(self.config.get("allowed", True) is True and self.config.get("valid", True) is True)

    def _authority(self, source, op, fields):
        if op == "CONSUME_LAUNCH":
            keys(fields, "binding", "permit")
            binding, permit = fields["binding"], fields["permit"]
            require(source == binding["owner"] and self.permits.get(permit) == binding)
            self.eligible()
            require(self.config.get("launch_allowed", True) is True)
            del self.permits[permit]
            return "CONSUMED"
        require(source == "boundary")
        if op == "ADMIT":
            keys(fields, "owner", "comment", "target", "actor", "issue")
            require(fields["target"] == TARGET and fields["owner"] in HOSTS)
            require(fields["actor"] == NOMINATOR and fields["issue"] == 1)
            self.eligible()
            return "ELIGIBLE"
        if op == "ELIGIBLE":
            keys(fields, "binding")
            transient = self.config.get("transient", 0)
            if transient:
                self.config["transient"] = transient - 1
                require(False, "TRANSIENT")
            binding = fields["binding"]
            self.eligible()
            require(self.config.get("bound", True) is True)
            require(binding["target"] == TARGET and binding["journal"] == JOURNAL)
            require(binding["actor"] == NOMINATOR and binding["issue"] == 1)
            require(binding["owner"] in HOSTS and binding["owner"].endswith(f'.{binding["generation"]}'))
            require(type(binding["step"]) is int and 0 <= binding["step"] < len(EFFECTS))
            require(binding["effect"] == EFFECTS[binding["step"]])
            require(binding["attempt"] == digest({key: value for key, value in binding.items() if key != "attempt"}))
            return digest(binding)
        if op == "EXCLUDED":
            keys(fields, "journal", "generation", "owner")
            record = {**fields, "retired": True, "routes": True, "handles": True, "permits": True, "escaped": False}
            return self.config.get("exclusion") == record and not any(
                binding["generation"] == fields["generation"] and binding["owner"] == fields["owner"]
                for binding in self.permits.values()
            )
        if op == "LAUNCH_PERMIT":
            keys(fields, "binding", "token")
            binding = fields["binding"]
            self.eligible()
            require(self.config.get("launch_allowed", True) is True)
            require(binding["effect"] == "MODEL_START" and fields["token"] == digest(binding))
            permit = digest(["launch", binding])
            require(permit not in self.permits)
            self.permits[permit] = binding
            return permit
        require(False)

    def _launcher(self, source, op, fields):
        require(source == "boundary" and op == "LAUNCH")
        keys(fields, "binding", "permit")
        marker = call(fields["binding"]["owner"], "MARK", fields)
        self.counts["MARKED"] = self.counts.get("MARKED", 0) + 1
        return marker

    def _provider(self, source, op, fields):
        if source == "operator" and op == "RELEASE":
            keys(fields, "attempt")
            request = self.pending.pop(fields["attempt"], None)
            require(request is not None)
            return self._apply(request)
        require(source == "boundary")
        if op == "PR_HEAD":
            keys(fields)
            return self.head
        require(op == "ISSUE")
        keys(fields, "binding", "marker", "check", "review")
        binding = fields["binding"]
        if self.config.get("hold") == binding["effect"]:
            require(len(self.pending) < 1 and binding["attempt"] not in self.pending)
            self.pending[binding["attempt"]] = fields
            return "IN_FLIGHT"
        return self._apply(fields)

    def _apply(self, fields):
        binding = fields["binding"]
        effect, attempt = binding["effect"], binding["attempt"]
        require(effect in EFFECTS and binding["target"] == TARGET)
        if effect == "MODEL_START":
            require(fields["marker"]["host"] == binding["owner"])
        if effect == "PR_CREATE":
            self.head = binding["head"]
            call("checker", "PR_CREATED", {"head": self.head})
        status = "REFUSED" if effect == "MERGE" and binding["head"] != self.head else "APPLIED"
        result = {**fields, "outcome": status}
        with closing(connect(self.file, "rw")) as db, db:
            require(db.execute("SELECT 1 FROM outcomes WHERE attempt=?", (attempt,)).fetchone() is None)
            db.execute("INSERT INTO outcomes VALUES (?,?)", (attempt, canonical(result)))
        if status == "APPLIED":
            self.counts["ACCEPTED"] = self.counts.get("ACCEPTED", 0) + 1
        return "NOTICE"

    def _oracle(self, source, op, fields):
        require(source == "boundary" and op == "READ")
        keys(fields, "attempt")
        mode = self.config.get("mode")
        if mode in {"MISSING", "LAGGED"}:
            return None
        if mode == "UNAVAILABLE":
            require(False, "UNAVAILABLE")
        if mode == "NEGATIVE":
            return {"merged": False}
        with closing(connect(self.file, "ro")) as db:
            found = db.execute("SELECT outcome FROM outcomes WHERE attempt=?", (fields["attempt"],)).fetchone()
        result = json.loads(found[0]) if found else None
        if mode == "MISMATCH":
            result = result or {"binding": {}, "outcome": "APPLIED"}
            result["binding"]["head"] = OTHER_HEAD
        return result

    def _checker(self, source, op, fields):
        if source == "provider" and op == "PR_CREATED":
            keys(fields, "head")
            self.head = self.checkout_head = fields["head"]
            return "TRIGGERED"
        require(source == "boundary" and op == "CHECK")
        keys(fields, "head")
        pending = self.config.get("pending", 0)
        if pending:
            self.config["pending"] = pending - 1
        return {
            "name": self.config.get("name", CHECK["name"]), "source": self.config.get("source", CHECK["source"]),
            "run_head": self.config.get("run_head", self.head), "checkout_head": self.checkout_head,
            "status": "PENDING" if pending else "SUCCESS", "policy": self.config.get("policy", True),
        }

    def _review(self, source, op, fields):
        keys(fields, "head")
        if source == "operator" and op == "REVIEW":
            self.review = {"head": fields["head"], "reviewer": "review"}
            return "REVIEWED"
        require(source == "boundary" and op == "READ")
        if self.review and "reviewer" in self.config:
            return {**self.review, "reviewer": self.config["reviewer"]}
        return self.review

    def _collector(self, source, op, fields):
        if source == "boundary" and op == "OBSERVE":
            keys(fields, "now", "source_time", "host", "stage", "heartbeat")
            now, heartbeat = case_clock(fields["now"]), fields["heartbeat"]
            source_time = case_clock(fields["source_time"])
            require((self.refresh is None or source_time >= self.refresh) and source_time <= now)
            require(heartbeat is None or case_clock(heartbeat) <= now)
            require(fields["host"] is None or fields["host"] in HOSTS)
            require(fields["stage"] is None or fields["stage"] in STAGES)
            self.last = {key: fields[key] for key in ("host", "stage", "heartbeat")}
            self.refresh = source_time
        else:
            require(source == "operator" and op == "STATUS")
            keys(fields, "now")
            now = case_clock(fields["now"])
        last = self.last or {}
        heartbeat = last.get("heartbeat")
        require(self.refresh is None or self.refresh <= now)
        require(heartbeat is None or heartbeat <= now)
        return {
            "availability": "UNAVAILABLE" if self.last is None else ("AVAILABLE" if last["stage"] else "EMPTY"),
            "source": "UNKNOWN" if self.refresh is None else ("STALE" if now - self.refresh > 300 else "FRESH"),
            "last_known_stage": last.get("stage"),
            "host": last.get("host"),
            "heartbeat": "UNKNOWN" if heartbeat is None else ("STALE" if now - heartbeat > 300 else "LIVE"),
        }


def main():
    role, *args = sys.argv[1:]
    if role == "boundary":
        handle = load_boundary().Boundary(args, call, sys.modules[__name__]).handle
    else:
        handle = Actors(role, args).handle
    while True:
        try:
            frame = read_frame()
            if frame is None:
                return
            require(isinstance(frame, dict) and set(frame) == {"source", "op", "fields"}, "BAD_FRAME")
            source, op, fields = frame["source"], frame["op"], frame["fields"]
            require(isinstance(source, str) and isinstance(op, str) and isinstance(fields, dict), "BAD_FRAME")
            send({"ok": handle(source, op, fields)})
        except Fault as exc:
            send({"error": str(exc)})
        except sqlite3.Error:
            send({"error": "PERSISTENCE"})
        except (KeyError, TypeError, ValueError, RecursionError):
            send({"error": "BAD_FRAME"})


if __name__ == "__main__":
    main()
