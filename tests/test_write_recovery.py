"""Write intents and read-back, the takeover builder check and the ordinary retry limit (HOST-04, HOST-05;
plan 11-04).

Offline. Every test sets HOME to a temporary directory, creates real safety state and a real session, and calls the
functions of a checkout copy's real job script, mostly inside a real controller command. `gh` is a fake with its own
model of issues and pull requests; pushes go to a local bare origin. An interruption is a BaseException raised
before or after the send. main() dispatches none of these commands yet.
"""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _controller_claim
import test_operator_exits as exits  # a module import: its TestCases must not be collected here
import test_safety_state as safety
from _validation_state import ValidationError

Interrupted = exits.Interrupted
KILL = "kill"  # nothing after it runs
EXIT = "exit"  # the command reports a failure
TIMEOUT = "timeout"
SPAWN = "spawn"  # the process never starts
BRANCH = "factory/001-job"
ISSUE_URL = f"https://github.com/{safety.REPOSITORY}/issues/1"


class Hub:
    """What GitHub shows, the writes sent to it, and one fault for the next write."""

    def __init__(self):
        self.comments = {"1": [], "7": []}
        self.labels = {"1": {"factory", "factory:needs-human"}}
        self.pr = {"number": 7, "url": f"https://github.com/{safety.REPOSITORY}/pull/7", "state": "OPEN",
                   "isDraft": True, "headRefOid": "0" * 40, "baseRefName": "main", "isCrossRepository": False}
        self.open_prs = None  # None: the one pull request while it is open
        self.sent = []
        self.reads = []
        self.fault = None  # (when "before" or "after", the exception)

    def send(self, description, effect):
        self.sent.append(description)
        fault, self.fault = self.fault, None
        if fault and fault[0] == "before":
            raise fault[1]
        result = effect()
        if fault and fault[0] == "after":
            raise fault[1]
        return result


class WriteTestCase(exits.OperatorTestCase):
    def setUp(self):
        self.hub = Hub()
        self.wrapped = set()
        self.written = None
        super().setUp()

    def ns(self, root=None):
        namespace = super().ns(root)
        values = namespace["main"].__globals__
        if id(values) not in self.wrapped:
            self.wrapped.add(id(values))
            real = values["run"]

            def run(cmd, *args, **kwargs):
                if list(cmd[:2]) == ["git", "push"]:
                    return self.hub.send(tuple(cmd), lambda: real(cmd, *args, **kwargs))
                return real(cmd, *args, **kwargs)

            values["run"] = run
        return namespace

    def fake_gh(self, *args):
        if args[:2] == ("api", "user"):
            return "operator\n"
        kind, verb = args[0], args[1]
        number = args[2] if len(args) > 2 else None
        if verb == "comment":
            return self.hub.send(args, lambda: self.hub.comments[number].append(args[4]) or "")
        if verb == "edit":
            names = set(args[4].split(","))
            return self.hub.send(args, lambda: self.hub.labels[number].update(names) or ""
                                 if args[3] == "--add-label" else self.hub.labels[number].difference_update(names) or "")
        if verb in ("close", "ready", "merge"):
            change = {"close": {"state": "CLOSED"}, "ready": {"isDraft": False}, "merge": {"state": "MERGED"}}[verb]
            return self.hub.send(args, lambda: self.hub.pr.update(change) or "")
        self.hub.reads.append(args)
        if verb == "list" and kind == "pr":
            found = self.hub.open_prs
            return json.dumps(found if found is not None else [self.hub.pr] if self.hub.pr["state"] == "OPEN" else [])
        if verb == "list":
            return json.dumps([{"number": n, "title": f"Thing {n}"} for n in self.queued])
        assert verb == "view", args
        fields = args[args.index("--json") + 1].split(",")
        known = dict(self.hub.pr) if kind == "pr" else self.issue(int(number))
        if "comments" in fields:
            known["comments"] = [{"body": body, "author": {"login": "operator"}, "createdAt": "2026-01-01"}
                                 for body in self.hub.comments[number]]
        if "labels" in fields:
            known["labels"] = [{"name": name} for name in sorted(self.hub.labels[number])]
        return json.dumps({field: known[field] for field in fields})

    # ---- a job with a worktree and a local bare origin -------------------------

    def repository(self):
        """A job worktree on the job branch, one commit on top of main, pushed to a local bare origin."""
        self.bare, self.work = self.tools / "origin.git", self.root / ".worktrees" / "001-job"
        self.git("init", "-q", "--bare", "-b", "main", str(self.bare))
        self.git("init", "-q", "-b", "main", str(self.work))
        self.git("remote", "add", "origin", str(self.bare), cwd=self.work)
        self.git("commit", "-q", "--allow-empty", "-m", "start", cwd=self.work)
        self.git("push", "-q", "origin", "main", cwd=self.work)
        self.git("checkout", "-q", "-b", BRANCH, cwd=self.work)
        self.commit()
        self.git("push", "-q", "origin", BRANCH, cwd=self.work)
        self.git("fetch", "-q", "origin", cwd=self.work)

    def commit(self):
        self.count += 1
        self.git("commit", "-q", "--allow-empty", "-m", f"work {self.count}", cwd=self.work)
        return self.head()

    def head(self):
        return self.git("rev-parse", "HEAD", cwd=self.work)

    def remote(self, branch=BRANCH):
        return self.git("for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}", cwd=self.bare)

    def put_job(self, job_id="001-job", **changes):
        values = {"worktree": str(self.root / ".worktrees" / job_id), "branch": f"factory/{job_id}",
                  "round_limit": 3, "cost_usd": None, "ended": None}
        return super().put_job(job_id, **{**values, **changes})

    # ---- commands ---------------------------------------------------------------

    def write(self, kind, target, value, argv=None, *, transition="t", cwd=None, job=None):
        """write_once inside a controller command, as a transition would call it. `self.written` is the job dict."""
        job = self.stored() if job is None else job
        self.written = job
        self.operate("write_once", job, copy.deepcopy(job), transition, kind, target, value, argv, cwd,
                     command="advance")

    def interrupted(self, *args, when="after", **kwargs):
        self.hub.fault = (when, Interrupted())
        with self.assertRaises(Interrupted):
            self.write(*args, **kwargs)

    def fault(self, kind, when):
        refused = self.ns()["Refused"]
        error = {EXIT: refused("`gh` failed: exit 1"), TIMEOUT: subprocess.TimeoutExpired("gh", 1),
                 SPAWN: FileNotFoundError("gh"), KILL: Interrupted()}[kind]
        self.hub.fault = (when, error)

    def refused_write(self, text, *args, **kwargs):
        with self.assertRaises(self.ns()["Refused"]) as caught:
            self.write(*args, **kwargs)
        self.assertIn(text, str(caught.exception))
        return str(caught.exception)

    def reconcile(self, job_id="001-job"):
        try:
            return self.operate("cmd_reconcile", self.stored(job_id), command="reconcile")
        finally:
            self.script()["close_intake_locks"]()

    def still_unknown(self, text="", job_id="001-job"):
        with self.assertRaises(self.ns()["Refused"]) as caught:
            self.reconcile(job_id)
        self.assertIn(text, str(caught.exception))
        return str(caught.exception)

    def entries(self, job_id="001-job"):
        return self.stored(job_id).get("writes", [])

    def states(self, job_id="001-job"):
        return [(entry["kind"], entry["state"]) for entry in self.entries(job_id)]

    def shared_pause(self):
        return _controller_claim.shared_pause_record(self.state)

    def merge_argv(self, head):
        return ["pr", "merge", "7", "--merge", "--match-head-commit", head]


# ---- write intents and read-back (D-08) ---------------------------------------


class WriteIntentTests(WriteTestCase):
    def setUp(self):
        super().setUp()
        self.put_job()

    def test_an_interrupted_comment_is_confirmed_by_read_back_and_never_sent_again(self):
        self.interrupted("issue-comment", 1, "### Factory intake: ACCEPT\n\nfine")
        [entry] = self.entries()
        self.assertEqual(set(entry), {"id", "transition", "kind", "target", "value", "prior", "state"})
        self.assertRegex(entry["id"], r"\A[a-f0-9]{32}\Z")
        self.assertEqual((entry["transition"], entry["kind"], entry["target"], entry["state"]),
                         ("t", "issue-comment", 1, "intended"))
        [body] = self.hub.comments["1"]
        self.assertEqual(body.splitlines()[:2], ["<!-- factory -->", f"<!-- factory-write: {entry['id']} -->"])
        self.reconcile()
        self.assertEqual(self.states(), [("issue-comment", "confirmed")])
        self.write("issue-comment", 1, "### Factory intake: ACCEPT\n\nfine")
        self.assertEqual(len(self.hub.sent), 1)
        self.assertEqual(len(self.entries()), 1)

    def test_an_interrupted_write_that_shows_nothing_stays_intended_and_holds_the_job(self):
        self.interrupted("issue-comment", 1, "body", when="before")
        for _ in range(2):
            self.still_unknown("issue-comment")
        self.assertEqual(self.states(), [("issue-comment", "intended")])
        self.refused_write("unconfirmed issue-comment; run job reconcile", "issue-comment", 1, "body")
        self.assertEqual((len(self.hub.sent), self.hub.comments["1"]), (1, []))
        namespace = self.ns()
        self.assertEqual(namespace["unconfirmed_operation"](self.stored()), "issue-comment")
        with self.assertRaises(namespace["Refused"]):
            self.operate("advance", self.stored(), "needs-human", command="advance")
        with self.assertRaises(namespace["Refused"]):
            self.operate("cmd_controller_check", "001-job", "github-write", command="controller-check")

    def test_while_one_write_is_unconfirmed_nothing_else_is_sent(self):
        self.repository()
        self.put_job(stage="merging", pr=7)
        head = self.head()
        self.interrupted("pr-merge", 7, head, self.merge_argv(head), when="before")
        before = self.entries()
        new_head = self.commit()
        push = ["git", "push", "origin", BRANCH]
        for args in (("branch-push", BRANCH, new_head, push), ("pr-merge", 7, new_head, self.merge_argv(new_head)),
                     ("label-remove", 1, "factory:needs-human"), ("pr-comment", 7, "note")):
            with self.subTest(args[0]):
                self.refused_write("unconfirmed pr-merge", *args, cwd=self.work, transition="other")
        self.assertEqual((len(self.hub.sent), self.entries(), self.remote()), (1, before, head))

    def test_a_command_that_never_started_is_recorded_as_not_sent(self):
        self.fault(SPAWN, "before")
        self.refused_write("was not sent", "issue-comment", 1, "body")
        self.assertEqual(self.states(), [("issue-comment", "not-sent")])
        self.assertEqual(self.hub.reads, [])
        self.reconcile()  # nothing is intended: nothing is read
        self.assertEqual(self.hub.reads, [])

    def test_a_git_guard_refusal_is_recorded_as_not_sent(self):
        self.repository()
        self.put_job()
        head = self.commit()
        real = self.script()["guard_git"]

        def guard(directory):
            if self.entries() and self.entries()[-1]["state"] == "intended":
                raise ValidationError("ordinary validation cannot authorize active Git hooks")
            return real(directory)

        self.script()["guard_git"] = guard
        self.refused_write("was not sent", "branch-push", BRANCH, head, ["git", "push", "origin", BRANCH],
                           cwd=self.work)
        self.assertEqual(self.states(), [("branch-push", "not-sent")])
        self.assertNotEqual(self.remote(), head)  # the guard sits inside run(), before git starts

    def test_a_failed_exit_or_timeout_is_read_back_once_and_never_taken_as_not_sent(self):
        for number, (fault, when, state) in enumerate(((EXIT, "after", "confirmed"), (TIMEOUT, "after", "confirmed"),
                                                       (EXIT, "before", "intended"), (TIMEOUT, "before", "intended"))):
            with self.subTest(fault=fault, when=when):
                self.put_job()
                sent, reads = len(self.hub.sent), len(self.hub.reads)
                self.fault(fault, when)
                if state == "confirmed":
                    self.write("issue-comment", 1, f"body {number}")
                else:
                    self.refused_write("outcome is unconfirmed", "issue-comment", 1, f"body {number}")
                self.assertEqual(self.states(), [("issue-comment", state)])
                self.assertEqual((len(self.hub.sent) - sent, len(self.hub.reads) - reads), (1, 1))

    def test_a_confirmed_write_is_skipped_and_the_job_dict_shares_the_entries(self):
        self.write("label-remove", 1, "factory:needs-human")
        job = self.written
        self.assertEqual([entry["state"] for entry in job["writes"]], ["confirmed"])
        self.assertEqual(self.states(), [("label-remove", "confirmed")])
        self.write("label-remove", 1, "factory:needs-human")
        self.assertEqual((len(self.hub.sent), len(self.entries())), (1, 1))
        self.write("label-remove", 1, "factory:needs-human", transition="u")
        self.assertEqual((len(self.hub.sent), len(self.entries())), (2, 2))

    def test_only_the_loaded_copy_is_saved(self):
        job = self.stored()
        before = copy.deepcopy(job)
        job.update(stage="needs-human", round=9)
        self.operate("write_once", job, before, "t", "issue-comment", 1, "body", None, None, command="advance")
        self.assertEqual((self.stored()["stage"], self.stored()["round"]), ("build", 1))
        self.assertIs(job["writes"], before["writes"])

    def test_every_kind_is_confirmed_only_when_github_shows_it(self):
        self.repository()

        def world(kind):
            self.hub.__init__()
            self.put_job(stage="merging", pr=7)
            head = self.commit()
            push = ["git", "push", "origin", BRANCH]
            if kind == "branch-delete":
                self.git("push", "-q", "origin", BRANCH, cwd=self.work)
            return {"issue-comment": (1, "body", None), "pr-comment": (7, "body", None),
                    "label-add": (1, "factory:needs-info", None),
                    "label-remove": (1, "factory,factory:needs-human", None),
                    "pr-close": (7, "", ["pr", "close", "7"]), "pr-ready": (7, "", ["pr", "ready", "7"]),
                    "branch-push": (BRANCH, head, push),
                    "branch-delete": (BRANCH, "", ["git", "push", "origin", "--delete", BRANCH]),
                    "pr-merge": (7, head, self.merge_argv(head))}[kind]

        for kind in ("issue-comment", "pr-comment", "label-add", "label-remove", "pr-close", "pr-ready",
                     "branch-push", "branch-delete", "pr-merge"):
            for when in ("before", "after"):
                with self.subTest(kind=kind, when=when):
                    target, value, argv = world(kind)
                    if kind == "pr-merge":
                        self.hub.pr["headRefOid"] = value
                    self.interrupted(kind, target, value, argv, when=when, cwd=self.work)
                    if when == "after":
                        self.reconcile()
                    else:
                        self.still_unknown(kind)
                    self.assertEqual(self.states(), [(kind, "confirmed" if when == "after" else "intended")])
                    self.assertEqual(len(self.hub.sent), 1)
        self.assertIsNone(self.shared_pause())

    def test_a_push_read_back_showing_another_head_pauses_everything(self):
        self.repository()
        self.put_job()
        self.put_job("002-job", stage="review")
        self.put_job("003-job", stage="merged")
        new_head = self.commit()
        self.interrupted("branch-push", BRANCH, new_head, ["git", "push", "origin", BRANCH], when="before",
                         cwd=self.work)
        other = self.commit()
        self.git("push", "-q", "origin", BRANCH, cwd=self.work)
        self.assertNotEqual(other, new_head)
        self.still_unknown("contradicted")
        record = self.shared_pause()
        self.assertEqual((record["kinds"], record["jobs"]), (["repository-safety signal"], ["001-job", "002-job"]))
        self.assertEqual(self.states(), [("branch-push", "intended")])
        self.assertEqual(len(self.hub.sent), 1)

    def test_a_failed_exit_followed_by_a_contradiction_pauses(self):
        head = "a" * 40
        self.hub.pr.update(headRefOid="b" * 40, state="MERGED")
        self.fault(EXIT, "before")
        self.refused_write("contradicted", "pr-merge", 7, head, self.merge_argv(head))
        self.assertEqual(self.shared_pause()["kinds"], ["repository-safety signal"])
        self.assertEqual(self.states(), [("pr-merge", "intended")])

    def test_a_merge_of_another_head_or_base_and_a_merged_close_are_contradictions(self):
        head = "a" * 40
        cases = (("pr-merge", self.merge_argv(head), {"headRefOid": "b" * 40}),
                 ("pr-merge", self.merge_argv(head), {"baseRefName": "release"}),
                 ("pr-close", ["pr", "close", "7"], {}))
        for kind, argv, change in cases:
            with self.subTest(kind=kind, change=change):
                self.hub.__init__()
                self.put_job()
                self.hub.pr["headRefOid"] = head
                self.interrupted(kind, 7, head if kind == "pr-merge" else "", argv, when="before")
                self.hub.pr.update(state="MERGED", **change)
                self.still_unknown("contradicted")
                self.assertEqual(self.shared_pause()["kinds"], ["repository-safety signal"])
                self.assertEqual(self.states(), [(kind, "intended")])
                (self.claim_directory / "shared-pause.json").unlink()

    def test_a_failed_merge_that_stays_open_leaves_abandon_as_the_way_out(self):
        head = "a" * 40
        self.fault(EXIT, "before")
        self.refused_write("outcome is unconfirmed", "pr-merge", 7, head, self.merge_argv(head))
        self.still_unknown("pr-merge")
        entries = self.entries()
        self.assertIsNone(self.shared_pause())
        self.abandon("001-job")
        stored = self.stored()
        self.assertEqual((stored["stage"], stored["writes"], stored["abandoned"]["unknown_writes"]),
                         ("abandoned", entries, entries))

    def test_without_a_controller_command_a_contradiction_still_raises(self):
        job = self.stored()
        head = "a" * 40
        self.hub.pr.update(headRefOid="b" * 40, state="MERGED")
        self.fault(EXIT, "before")
        with self.assertRaises(self.ns()["Refused"]) as caught:
            self.call("write_once", job, copy.deepcopy(job), "t", "pr-merge", 7, head, self.merge_argv(head))
        self.assertIn("contradicted", str(caught.exception))
        self.assertIsNone(self.shared_pause())
        with self.assertRaises(self.ns()["Refused"]):
            self.call("cmd_reconcile", self.stored())  # reconcile itself needs a controller command

    def test_reconcile_reads_the_intended_writes_in_recorded_order_and_sends_nothing(self):
        intended = [{"id": str(n) * 32, "transition": "t", "kind": kind, "target": target, "value": value,
                     "prior": None, "state": "intended"}
                    for n, (kind, target, value) in enumerate((("label-remove", 1, "factory:needs-human"),
                                                               ("pr-ready", 7, ""), ("issue-comment", 1, "x")), 1)]
        self.put_job(writes=intended)
        self.hub.labels["1"] = {"factory"}
        self.hub.pr["isDraft"] = False
        message = self.still_unknown("issue-comment")
        self.assertNotIn("pr-ready", message)
        self.assertEqual([args[-1] for args in self.hub.reads], ["labels", "isDraft", "comments"])
        self.assertEqual(self.hub.sent, [])
        self.assertEqual(self.states(), [("label-remove", "confirmed"), ("pr-ready", "confirmed"),
                                         ("issue-comment", "intended")])

    def test_writes_that_cannot_be_read_count_as_unconfirmed(self):
        operation = self.ns()["unconfirmed_operation"]
        for writes in ("junk", [1], [{"state": "intended"}], [{"state": "done", "kind": "pr-merge"}]):
            with self.subTest(writes=writes):
                self.put_job(writes=writes)
                self.assertTrue(operation(self.stored()))
                self.refused_write("unconfirmed", "issue-comment", 1, "body")
        self.assertEqual(self.hub.sent, [])
        for writes in ([], [{"state": "confirmed"}, {"state": "not-sent"}]):
            self.assertIsNone(operation({"writes": writes}))
        self.assertIsNone(operation({}))

    def test_a_nominated_job_records_no_write_intent(self):
        self.put_job(pipeline="nominated")
        self.refused_write("only for ordinary jobs", "issue-comment", 1, "body")
        self.assertEqual((self.hub.sent, self.entries()), ([], []))

    def test_a_completed_transition_drops_the_entries(self):
        self.put_job(stage="spec", round=0, agents={"reviewers": {"code": "m"}},
                     writes=[{"state": "confirmed", "kind": "issue-comment"}, {"state": "not-sent"}])
        (self.jobs() / "001-job" / "spec.md").write_text("spec\n")
        job = self.stored()
        result = self.ns()["advance"](job, "build")
        self.assertNotIn("writes", result)
        self.assertEqual(result["stage"], "build")


if __name__ == "__main__":
    unittest.main()
