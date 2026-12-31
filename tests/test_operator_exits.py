"""Operator exits: abandon, approved replacement, clear and the retired records (OPER-01, OPER-02, HOST-04;
plan 11-03).

Offline. Every test sets HOME to a temporary directory, creates real safety state and a real session, and calls the
functions of a checkout copy's real job script inside a real controller command. `gh` is a fake that answers only
reads. The commands through main() are in test_controller_enforcement.
"""

import contextlib
import fcntl
import io
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _controller_claim
import _dashboard_proof
import _intake_admission
import _safety_state
import _validation_state
import test_controller_session as session  # a module import: its TestCases must not be collected here
import test_safety_state as safety
from _controller_claim import ClaimError
from _nominated_runner import controller_command
from _safety_state import StateError
from _validation_state import ValidationError

TARGET = session.TARGET
Interrupted = session.Interrupted
ATTESTED = ("attested, not verified: nothing from this job, including background agents and checks, "
            "is still running")
NEEDS_APPROVAL = "abandoned; a new job needs the maintainer's approval"
OLD = "1970-01-01T00:00:01Z"  # before the safety state, which these tests create at epoch 1000
PORTS = {"base": 41000, "step": 10}  # nothing listens there

# Another process holds a job's lock until its input closes.
HOLD_LOCK = ("import fcntl, sys\n"
             "handle = open(sys.argv[1], 'a')\n"
             "fcntl.flock(handle, fcntl.LOCK_EX)\n"
             "print('locked', flush=True)\n"
             "sys.stdin.read()\n")


class OperatorTestCase(session.CommandTestCase):
    def setUp(self):
        super().setUp()
        self.gh_calls = []
        self.queued = []
        self.fail_reads = False
        self.token = self.claimed()

    def ns(self, root=None):
        fresh = (root or self.root) not in self.namespaces
        namespace = super().ns(root)
        if fresh:
            values = namespace["main"].__globals__  # run_path returns a copy of the module globals
            values["gh"] = self.fake_gh
            values["CONFIG"]["ports"] = dict(PORTS)
        return namespace

    def script(self, root=None):
        return self.ns(root)["main"].__globals__

    def issue(self, number):
        return {"number": number, "title": f"Thing {number}", "body": "Do it.", "author": {"login": "author"},
                "labels": [{"name": "factory"}], "state": "OPEN", "comments": [],
                "url": f"https://github.com/{safety.REPOSITORY}/issues/{number}"}

    def fake_gh(self, *args):
        self.gh_calls.append(args)
        if args[:2] == ("api", "user"):
            return "operator\n"
        if args[:2] == ("issue", "view"):
            if self.fail_reads:
                raise self.ns()["Refused"]("gh failed")
            return json.dumps(self.issue(int(args[2])))
        if args[:2] == ("issue", "list"):
            return json.dumps([{"number": n, "title": f"Thing {n}"} for n in self.queued])
        if args[:2] == ("pr", "view"):
            return json.dumps({"state": "MERGED"})
        raise AssertionError(f"not a read: {args}")

    def assertOnlyReads(self):
        for args in self.gh_calls:
            self.assertIn(args[:2], (("api", "user"), ("issue", "view"), ("issue", "list"), ("pr", "view")))

    # ---- commands ------------------------------------------------------------

    def operate(self, function, *args, root=None, token=None, command="abandon"):
        """One command: a real controller command around the function, then its locks are let go."""
        try:
            with controller_command(root or self.root, command=command, environment=self.env(token or self.token)):
                return self.call(function, *args, root=root)
        finally:
            self.script(root)["close_intake_locks"]()

    def refuse(self, text, function, *args, **kwargs):
        with self.assertRaises(self.ns(kwargs.get("root"))["Refused"]) as caught:
            self.operate(function, *args, **kwargs)
        self.assertIn(text, str(caught.exception))

    def abandon_approval(self, job_id="001-job", issue=1, **changes):
        return self.approval(**{"action": "abandon", "job": job_id, "issue": issue, "processes_stopped": True,
                                **changes})

    def abandon(self, job_id="001-job", issue=1, **kwargs):
        return self.operate("cmd_abandon", job_id, self.abandon_approval(job_id, issue), **kwargs)

    def allow_new(self, job_id="001-job", issue=1, **kwargs):
        path = self.approval("allow-new", job=job_id, issue=issue)
        return self.operate("cmd_allow_new", job_id, path, command="allow-new", **kwargs)

    def create(self, number, **kwargs):
        return self.operate("cmd_create", str(number), command="create", **kwargs).strip()

    def create_refused(self, text, number, **kwargs):
        errors = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(errors):
            self.create(number, **kwargs)
        self.assertIn(text, errors.getvalue())

    def queue(self, *issues, **kwargs):
        """The queue rows by issue number."""
        self.queued = list(issues)
        output = self.operate("cmd_queue", command="queue", **kwargs)
        rows = [line.split("\t") for line in output.splitlines()]
        return {int(row[1]): (row[0], row[2], row[3], row[4]) for row in rows}

    def release(self, **kwargs):
        self.operate("cmd_controller_release", command="controller-release", **kwargs)

    # ---- state ---------------------------------------------------------------

    def put_job(self, job_id="001-job", **changes):
        return super().put_job(job_id, **{"pr": None, "agents": None, "reviews": {}, **changes})

    def jobs(self, root=None):
        return (root or self.root) / "factory" / "jobs"

    def retired(self):
        return _controller_claim.retired_records(self.state)

    def unfinished(self):
        return [(item["action"], item["subject"], item["reason"])
                for item in _safety_state.unfinished_actions(str(self.home))]

    def held(self, root=None):
        jobs = self.jobs(root)
        records = {}
        for path in jobs.glob("[0-9]*/job.json"):
            with contextlib.suppress(ValueError):  # an unreadable record is not handed to holds
                records[path.parent.name] = json.loads(path.read_text())
        return _intake_admission.holds(jobs, records)

    def pause(self, *jobs, generation="0" * 32):
        path = self.claim_directory / "shared-pause.json"
        path.write_text(json.dumps({"version": 1, "kinds": ["claim lost"], "at": 1, "jobs": sorted(jobs),
                                    "generation": generation}))
        path.chmod(0o600)
        return path

    def admitted(self, job_id="002-intake", *, issue=2, started=False):
        """A published intake job, by the real publication. `started`: its first effect has run."""
        jobs = self.jobs()
        jobs.mkdir(parents=True, exist_ok=True)
        expected = {"revision": 3, "run": "1" * 32, "grant": "2" * 64, "action": f"{issue:032d}",
                    "action_digest": "4" * 64, "job": job_id, "issue": issue, "issue_digest": "5" * 64,
                    "repository": safety.REPOSITORY, "operator": "operator", "checkout": str(self.root)}
        job = self.job_record(id=job_id, issue=issue, title="t", pipeline="nominated", branch=f"factory/{job_id}",
                              issue_url=f"https://github.com/{safety.REPOSITORY}/issues/{issue}",
                              worktree=str(self.root / ".worktrees" / job_id), model_policy={}, intake={},
                              stage="accepted", round=0, pr=None, candidate=None, ended=None,
                              admission={"identity": expected, "effect": "not-started", "reason": None,
                                         "started_by": None})
        _intake_admission.publish(jobs, expected, {"job.json": json.dumps(job).encode(), "issue.md": b"issue\n",
                                                   "intake.md": b"intake\n"})
        if started:
            job.update(stage="build", round=1)
            job["admission"].update(effect="started", started_by="6" * 64)
            (jobs / job_id / "job.json").write_text(json.dumps(job))
        return expected

    def intent(self, expected):
        return json.loads((self.jobs() / f".intake-intent-{expected['action']}.json").read_text())


# ---- abandon and replace ------------------------------------------------------


class AbandonTests(OperatorTestCase):
    def test_abandon_frees_the_slot_and_a_new_job_needs_approval(self):
        job_id = self.create(1)
        self.create_refused("concurrency 1 reached", 2)
        output = self.abandon(job_id)
        self.assertIn(ATTESTED, output)
        stored = self.stored(job_id)
        self.assertEqual((stored["stage"], stored["abandoned"]["from"], stored["abandoned"]["reason"],
                          stored["abandoned"]["unknown_writes"]),
                         ("abandoned", "intake", "the maintainer said so", []))
        self.assertIsNotNone(stored["ended"])
        self.assertEqual(self.retired(), {job_id: {"repository_id": safety.REPOSITORY_ID, "issue": 1,
                                                   "branch": f"factory/{job_id}", "allowed": False}})
        rows = self.queue(1, 2)
        self.assertEqual(rows[1], ("skip", job_id, "abandoned", NEEDS_APPROVAL))
        self.assertEqual(rows[2][0], "new")  # the slot is free
        self.create_refused(job_id, 1)
        self.allow_new(job_id)
        self.assertEqual(self.queue(1)[1][0], "new")
        second = self.create(1)
        self.assertTrue(second.startswith("002-"), second)
        self.assertEqual(self.stored(second)["branch"], f"factory/{second}")
        self.assertEqual(self.queue(1)[1], ("resume", second, "intake", "round 0"))  # the live job wins
        self.assertEqual(self.actions()[-4:], [("abandon", "started"), ("abandon", "done"),
                                               ("allow-new", "started"), ("allow-new", "done")])
        self.assertEqual(self.unfinished(), [])
        self.assertOnlyReads()

    def test_retired_identities_hold_without_the_folder_and_in_another_checkout(self):
        job_id = self.create(1)
        self.abandon(job_id)
        self.drop_jobs()
        self.create_refused(job_id, 1)
        self.assertEqual(self.queue(1)[1], ("skip", job_id, "abandoned", NEEDS_APPROVAL))
        self.release()
        other = self.other_checkout()
        token = self.token_of(self.call("cmd_controller_claim", root=other))
        self.create_refused(job_id, 1, root=other, token=token)
        self.assertEqual(self.queue(1, root=other, token=token)[1],
                         ("skip", job_id, "abandoned", NEEDS_APPROVAL))
        self.allow_new(job_id, root=other, token=token)  # no job folder is needed
        self.assertEqual(self.queue(1, root=other, token=token)[1][0], "new")
        second = self.create(1, root=other, token=token)
        self.assertTrue(second.startswith("002-"), second)  # the retired number is never reused

    def test_abandon_refuses_a_finished_job_and_a_wrong_approval(self):
        for number, stage in enumerate(("merged", "rejected", "cancelled"), 1):
            job_id = f"00{number}-job"
            self.put_job(job_id, stage=stage)
            with self.subTest(stage):
                self.refuse("finished", "cmd_abandon", job_id, self.abandon_approval(job_id, number))
        self.put_job("004-job")
        cases = {
            "another action": ({"action": "allow-new"}, "approval invalid"),
            "another job": ({"job": "001-job"}, "another job"),
            "another issue": ({"issue": 9}, "another issue"),
            "a text issue": ({"issue": "4"}, "issue number"),
            "a boolean issue": ({"issue": True}, "issue number"),
            "processes not stopped": ({"processes_stopped": False}, "processes_stopped"),
            "another repository": ({"repository": "example/other"}, "another repository"),
            "another repository id": ({"repository_id": safety.OTHER_ID}, "another repository"),
        }
        for label, (changes, text) in cases.items():
            with self.subTest(label):
                path = self.abandon_approval(**{"job_id": "004-job", "issue": 4, **changes})
                self.refuse(text, "cmd_abandon", "004-job", path)
                self.assertTrue(os.path.exists(path))
        self.assertEqual((self.stored("004-job")["stage"], self.retired(), self.unfinished()), ("build", {}, []))
        path = self.abandon_approval("004-job", 4)
        self.operate("cmd_abandon", "004-job", path)
        self.refuse("approval invalid", "cmd_abandon", "004-job", path)  # used once

    def test_abandon_refuses_outside_a_controller_command(self):
        self.put_job()
        with self.assertRaises(self.ns()["Refused"]):
            self.call("cmd_abandon", "001-job", self.abandon_approval())
        with self.assertRaises(self.ns()["Refused"]):
            self.call("cmd_allow_new", "001-job", self.approval("allow-new", job="001-job", issue=1))
        self.assertEqual(self.stored()["stage"], "build")

    def test_abandon_refuses_a_job_locked_by_another_process(self):
        lock = self.put_job().parent / ".lock"
        with subprocess.Popen([sys.executable, "-B", "-c", HOLD_LOCK, str(lock)], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as holder:
            self.assertEqual(holder.stdout.readline(), "locked\n")
            self.refuse("is active", "cmd_abandon", "001-job", self.abandon_approval())
            holder.stdin.close()
        self.assertEqual(self.retired(), {})

    def test_abandon_refuses_while_a_job_port_has_a_listener(self):
        self.put_job()
        self.jobs().joinpath("002-job").mkdir()  # unreadable: the other path probes too
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            for job_id, issue, offset in (("001-job", 1, 0), ("001-job", 1, 1), ("001-job", 1, 2),
                                          ("002-job", 2, 0)):
                with self.subTest(host=host, job=job_id, offset=offset), socket.socket(family) as listener:
                    listener.bind((host, 0))
                    listener.listen()
                    port = listener.getsockname()[1]
                    self.script()["CONFIG"]["ports"] = {"base": port - offset - 10 * issue, "step": 10}
                    path = self.abandon_approval(job_id, issue)
                    self.refuse("listens", "cmd_abandon", job_id, path)
                    self.assertTrue(os.path.exists(path))
        self.assertEqual((self.retired(), self.unfinished()), ({}, []))

    def test_abandon_reports_what_is_left_and_writes_nothing_to_github(self):
        job_id = "001-job"
        worktree = self.root / ".worktrees" / job_id
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("worktree", "add", "-q", "-b", f"factory/{job_id}", str(worktree))
        self.put_job(job_id, stage="review", branch=f"factory/{job_id}", worktree=str(worktree), pr=7,
                     pr_url="https://github.com/example/target/pull/7")
        output = self.abandon(job_id)
        for text in ("#7", "pull/7", f"factory/{job_id}", str(worktree), "factory", ATTESTED):
            self.assertIn(text, output)
        self.assertNotIn("unknown", output)
        self.assertTrue(worktree.is_dir())
        self.assertIn(f"factory/{job_id}", self.git("branch", "--list", f"factory/{job_id}"))
        self.assertEqual([args[:2] for args in self.gh_calls], [("issue", "view")])
        self.fail_reads = True
        self.put_job("002-job", pr=None, branch="factory/002-job", worktree=str(self.root / "nowhere"))
        self.assertIn("labels unknown", self.abandon("002-job", 2))
        self.assertEqual(self.stored("002-job")["stage"], "abandoned")

    def test_an_unconfirmed_job_can_be_abandoned_and_keeps_the_record(self):
        entry = {"state": "intended", "kind": "push"}
        self.put_job("001-job", writes=[entry])
        self.put_job("002-job", pipeline="nominated", candidate={"publication": "push-started"})
        self.abandon("001-job")
        self.abandon("002-job", 2)
        first, second = self.stored("001-job"), self.stored("002-job")
        self.assertEqual((first["writes"], first["abandoned"]["unknown_writes"]), ([entry], [entry]))
        self.assertEqual(second["abandoned"]["unknown_writes"], [{"operation": "push"}])
        self.release()

    def test_a_job_of_another_repository_holds_no_issue_here(self):
        self.put_job("001-job", issue_url="https://github.com/example/other/issues/1")
        output = self.abandon()
        self.assertIn("labels unknown", output)
        self.assertEqual(self.gh_calls, [])
        self.assertIsNone(self.retired()["001-job"]["repository_id"])
        self.assertEqual(self.queue(1)[1][0], "new")
        self.assertTrue(self.create(1).startswith("002-"))  # the number stays retired
        self.assertEqual(self.queue(1)[1][:2], ("resume", "002-thing-1"))

    def test_advance_cannot_reach_abandoned(self):
        self.put_job(worktree=str(self.root / "nowhere"), pr=None)
        job = self.stored()
        with self.assertRaisesRegex(self.ns()["Refused"], "not a legal transition"):
            self.script()["advance"](dict(job), "abandoned")
        errors = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(errors):
            self.ns()["main"](["advance", "001-job", "abandoned"])
        self.assertIn("controller check refused: no controller session", errors.getvalue())
        errors = io.StringIO()
        with patch.dict(os.environ, {"FACTORY_CONTROLLER": self.token}), \
                self.assertRaises(SystemExit), contextlib.redirect_stderr(errors):
            self.ns()["main"](["advance", "001-job", "abandoned"])
        self.script()["close_intake_locks"]()
        self.assertIn("not a legal transition", errors.getvalue())
        self.assertEqual(self.stored()["stage"], "build")
        for stage in ("merged", "rejected", "cancelled", "abandoned"):
            with self.subTest(stage), self.assertRaisesRegex(self.ns()["Refused"], "not a legal transition"):
                self.script()["advance"]({**job, "stage": stage, "abandoned": {}}, "abandoned")

    def test_queue_holds_back_unconfirmed_and_retired_state_jobs(self):
        self.put_job("001-job", writes=[{"state": "intended"}], pr=5)
        self.put_job("002-job", started=OLD, pr=6)
        self.put_job("003-job", stage="merged", started=OLD, pr=None)
        self.put_job("004-job", stage="rejected", started=OLD, pr=None)
        self.put_job("005-job", stage="needs-info", started=OLD, pr=None)
        _controller_claim.record_retired(self.state, "006-job", repository_id=safety.REPOSITORY_ID, issue=6,
                                         branch="factory/006-job")
        self.put_job("006-job", pr=8)  # an abandon that stopped after the retired record
        rows = self.queue(1, 2, 3, 4, 5, 6)
        self.assertEqual(rows[1][:2], ("hold", "001-job"))
        self.assertEqual(rows[2], ("skip", "002-job", "build", "from a retired state; abandon it"))
        self.assertEqual(rows[3], ("skip", "003-job", "merged", "merged"))
        self.assertEqual(rows[4][:3], ("skip", "004-job", "rejected"))
        self.assertIn("rejected", rows[4][3])
        self.assertEqual(rows[5], ("skip", "005-job", "needs-info", "from a retired state; abandon it"))
        self.assertEqual(rows[6], ("skip", "006-job", "build", NEEDS_APPROVAL))
        for job_id in ("001-job", "002-job", "006-job"):  # their PRs read as merged and they are not advanced
            self.assertEqual(self.stored(job_id)["stage"], "build", job_id)
        self.assertNotIn("pr", [args[0] for args in self.gh_calls])

    def test_the_nomination_gate_passes_over_an_abandoned_job_only_when_approved(self):
        self.put_job()
        self.abandon()
        nomination = Mock(issue=1, pass_token=None)
        store = Mock()
        store.admit.side_effect = lambda nomination, **kwargs: kwargs["active_jobs"](nomination.issue)

        def gate():
            with patch("_nomination_store.gate_store", return_value=store), \
                    controller_command(self.root, command="create", environment=self.env(self.token)):
                return self.script()["nomination_gate"](nomination, 1, "3" * 32)

        self.assertEqual(gate(), ["001-job"])
        self.allow_new()
        self.assertEqual(gate(), [])

    def test_a_nomination_marked_job_frees_its_slot_and_starts_retention(self):
        marker = {"key": f"{safety.REPOSITORY_ID}:1:5001", "digest": "7" * 64}
        self.put_job("001-job", pipeline="nominated", nomination=marker)
        store = Mock()
        with patch("_nomination_store.gate_store", return_value=store):
            self.abandon()
        self.assertEqual([call.args for call in store.mark_job_terminal.call_args_list], [("001-job",)])
        self.assertTrue(self.create(2).startswith("002-"))  # concurrency is one

    def test_allow_new_needs_a_matching_retired_record(self):
        self.put_job()
        path = self.approval("allow-new", job="001-job", issue=1)
        self.refuse("no retired record", "cmd_allow_new", "001-job", path, command="allow-new")
        self.abandon()
        cases = {
            "another issue": {"issue": 2}, "another job": {"job": "002-job"},
            "another repository": {"repository": "example/other"}, "another action": {"action": "abandon"},
        }
        for label, changes in cases.items():
            with self.subTest(label):
                path = self.approval(**{"action": "allow-new", "job": "001-job", "issue": 1, **changes})
                with self.assertRaises(self.ns()["Refused"]):
                    self.operate("cmd_allow_new", "001-job", path, command="allow-new")
                self.assertTrue(os.path.exists(path))
        self.assertFalse(self.retired()["001-job"]["allowed"])
        self.allow_new()
        self.allow_new()  # already allowed is fine
        self.assertTrue(self.retired()["001-job"]["allowed"])


# ---- missing, unreadable and interrupted --------------------------------------


class MissingJobTests(OperatorTestCase):
    def test_a_job_named_by_the_pause_and_missing_here_is_retired(self):
        self.pause("001-gone")
        self.refuse("no job 002-job", "cmd_abandon", "002-job", self.abandon_approval("002-job", 2))
        self.assertEqual(self.retired(), {})
        output = self.abandon("001-gone", 5)
        for text in ("missing", "UNKNOWN", "factory/001-gone", ATTESTED):
            self.assertIn(text, output)
        self.assertEqual(self.retired()["001-gone"]["issue"], 5)
        started = [event for event in self.events() if event.get("action") == "abandon"][0]
        self.assertEqual((started["fields"]["record"], started["fields"]["effects"], started["subject"]),
                         ("missing", "UNKNOWN", "001-gone"))
        self.assertEqual(self.unfinished(), [])
        self.assertOnlyReads()

    def test_a_job_with_an_unreadable_record_is_set_aside(self):
        for number, content in enumerate((b"not json", b'{"id": "other", "stage": "build"}',
                                          b'{"id": "003-job", "issue": 3}'), 1):
            job_id = f"00{number}-job"
            with self.subTest(content):
                folder = self.put_job(job_id).parent
                (folder / "job.json").write_bytes(content)
                (folder / "spec.md").write_text("kept")
                with self.assertRaises((self.ns()["Refused"], KeyError)):  # KeyError: no stage, as before
                    self.operate("cmd_queue", command="queue")
                self.assertIn("unreadable", self.abandon(job_id, number))
                aside = self.jobs() / f".unreadable-{job_id}"
                self.assertFalse(os.path.lexists(folder))
                self.assertEqual((aside / "job.json.unreadable").read_bytes(), content)
                self.assertEqual((aside / "spec.md").read_text(), "kept")
                self.assertEqual(self.queue(9)[9][0], "new")
        self.assertTrue(self.create(9).startswith("004-"))

    def test_an_admitted_job_that_is_missing_or_unreadable_can_be_abandoned(self):
        def delete(folder):
            shutil.rmtree(folder)

        def garble(folder):
            (folder / "job.json").write_text("{")

        def named(folder):
            shutil.rmtree(folder)
            self.pause(folder.name)

        for number, (label, damage) in enumerate((("deleted", delete), ("unreadable", garble),
                                                  ("named by the pause", named)), 2):
            job_id = f"00{number}-intake"
            with self.subTest(label):
                expected = self.admitted(job_id, issue=number, started=True)
                damage(self.jobs() / job_id)
                with self.assertRaises((ValidationError, OSError)):
                    self.held()
                self.abandon(job_id, number)
                self.assertEqual((self.intent(expected)["status"], self.held()), ("abandoned", []))
                (self.claim_directory / "shared-pause.json").unlink(missing_ok=True)
                self.assertEqual(self.queue(9)[9][0], "new")
        self.assertTrue(self.create(9).startswith("005-"))
        self.abandon("005-thing-9", 9)
        self.release()

    def test_an_interrupted_intake_attempt_can_be_abandoned(self):
        expected = self.pending_intake()
        self.assertEqual(self.held(), [expected])
        self.refuse("intake", "cmd_controller_release", command="controller-release")
        self.abandon("002-intake", 2)
        self.assertEqual((self.intent(expected)["status"], self.held()), ("abandoned", []))
        self.assertTrue((self.jobs() / f".intake-stage-{expected['action']}").is_dir())
        with self.assertRaisesRegex(ValidationError, "abandoned"):
            _intake_admission.recover(self.jobs(), expected)
        self.release()

    def test_a_published_but_unconfirmed_intake_job_is_abandoned_by_its_record(self):
        expected = self.pending_intake(published=True)
        self.abandon("002-intake", 2)
        self.assertEqual((self.stored("002-intake")["stage"], self.intent(expected)["status"], self.held()),
                         ("abandoned", "abandoned", []))

    def test_admitted_jobs_started_and_not_started_can_be_abandoned(self):
        for number, started in ((2, False), (3, True)):
            job_id = f"00{number}-intake"
            with self.subTest(started=started):
                expected = self.admitted(job_id, issue=number, started=started)
                self.abandon(job_id, number)
                self.assertEqual((self.stored(job_id)["stage"], self.intent(expected)["status"], self.held()),
                                 ("abandoned", "abandoned", []))
        self.create(9)

    def test_a_missing_job_must_match_the_issue_of_its_intent(self):
        self.admitted(started=True)
        shutil.rmtree(self.jobs() / "002-intake")
        path = self.abandon_approval("002-intake", 7)
        self.refuse("another issue", "cmd_abandon", "002-intake", path)
        self.assertEqual((self.retired(), os.path.exists(path)), ({}, True))

    def test_a_missing_job_that_was_not_abandoned_still_stops_admission(self):
        self.admitted(started=True)
        shutil.rmtree(self.jobs() / "002-intake")
        self.put_job("001-job")
        self.abandon()
        with self.assertRaisesRegex(ValidationError, "published intake job is missing"):
            self.held()


class InterruptedActionTests(OperatorTestCase):
    """A failure after each step leaves a started event that the same action, newly approved, completes."""

    def interrupted(self, action, job_id, run, faults):
        for label, fault in faults.items():
            with self.subTest(job=job_id, after=label):
                with fault, self.assertRaises(Interrupted):
                    run()
                self.assertEqual(self.unfinished(), [(action, job_id, "the maintainer said so")])
                run()
                self.assertEqual(self.unfinished(), [])

    def faults(self):
        def stop(module, name):
            return patch.object(module, name, side_effect=Interrupted)

        return {"the started event": stop(_safety_state, "use_approval"),
                "the approval": stop(_controller_claim, "record_retired"),
                "the retired record": stop(_intake_admission, "close_intents"),
                "the last change": stop(_safety_state, "finish_action")}

    def test_abandon_of_a_readable_job(self):
        for number in range(1, 6):
            job_id = f"00{number}-job"
            self.put_job(job_id)
            faults = self.faults()
            if number == 5:
                faults = {"the intents": patch.dict(self.script(), {"save_durable": Mock(side_effect=Interrupted)})}
            else:
                faults = dict([list(faults.items())[number - 1]])
            self.interrupted("abandon", job_id, lambda: self.abandon(job_id, number), faults)
            self.assertEqual((self.stored(job_id)["stage"], self.stored(job_id)["abandoned"]["from"]),
                             ("abandoned", "build"))

    def test_abandon_of_a_missing_record(self):
        names = [f"00{number}-gone" for number in range(1, 5)]
        self.pause(*names)
        for number, (job_id, item) in enumerate(zip(names, self.faults().items()), 1):
            self.interrupted("abandon", job_id, lambda: self.abandon(job_id, number), dict([item]))
            self.assertIn(job_id, self.retired())

    def test_abandon_of_an_unreadable_record(self):
        real = os.rename

        def stop_at(count):
            calls = []

            def rename(*args, **kwargs):
                calls.append(args)
                if len(calls) == count:
                    real(*args, **kwargs)
                    raise Interrupted
                return real(*args, **kwargs)

            return patch.object(os, "rename", side_effect=rename)

        faults = [*self.faults().items(), ("renaming the record", stop_at(1)), ("renaming the folder", stop_at(2))]
        for number, item in enumerate(faults, 1):
            job_id = f"00{number}-job"
            (self.put_job(job_id)).write_text("{")
            self.interrupted("abandon", job_id, lambda: self.abandon(job_id, number), dict([item]))
            self.assertTrue((self.jobs() / f".unreadable-{job_id}" / "job.json.unreadable").is_file(), job_id)
            self.assertIn(job_id, self.retired())

    def test_allow_new(self):
        self.put_job()
        self.abandon()

        def stop(module, name):
            return patch.object(module, name, side_effect=Interrupted)

        self.interrupted("allow-new", "001-job", self.allow_new, {
            "the started event": stop(_safety_state, "use_approval"),
            "the approval": stop(_controller_claim, "allow_retired"),
            "the allowance": stop(_safety_state, "finish_action")})
        self.assertTrue(self.retired()["001-job"]["allowed"])

    def test_nothing_changes_when_the_started_event_cannot_be_written(self):
        self.put_job()
        self.jobs().joinpath("002-job").mkdir()
        _controller_claim.record_retired(self.state, "003-job", repository_id=safety.REPOSITORY_ID, issue=3,
                                         branch="factory/003-job")
        events = self.state / "events"
        events.chmod(0o500)
        self.addCleanup(events.chmod, 0o700)
        cases = (("cmd_abandon", "001-job", self.abandon_approval(), "abandon"),
                 ("cmd_abandon", "002-job", self.abandon_approval("002-job", 2), "abandon"),
                 ("cmd_allow_new", "003-job", self.approval("allow-new", job="003-job", issue=3), "allow-new"))
        for function, job_id, path, command in cases:
            with self.subTest(job_id):
                self.refuse("safety state refused", function, job_id, path, command=command)
                self.assertTrue(os.path.exists(path))
        self.assertEqual(sorted(self.retired()), ["003-job"])
        self.assertFalse(self.retired()["003-job"]["allowed"])
        self.assertEqual((self.stored()["stage"], (self.jobs() / "002-job").is_dir(), self.gh_calls),
                         ("build", True, []))


# ---- release ------------------------------------------------------------------


class ReleaseProtectedTests(OperatorTestCase):
    def test_release_waits_for_a_protected_subject_that_holds_a_slot(self):
        self.put_job("001-job", stage="needs-info", pipeline="nominated")
        bindings = ((os.path.realpath(self.root), "001-job", 1, "1" * 32),)
        with patch.object(_validation_state, "PROTECTED_JOB_BINDINGS", bindings):
            self.refuse("001-job", "cmd_controller_release", command="controller-release")
        self.assertIsNone(self.claim_record()["released_at"])
        self.release()


# ---- the retired records and the state check -----------------------------------


class RetiredRecordTests(session.SessionTestCase):
    def retire(self, job_id="001-job", issue=1, root=None):
        _controller_claim.record_retired(root or self.state, job_id, repository_id=safety.REPOSITORY_ID,
                                         issue=issue, branch=f"factory/{job_id}")

    def test_records_are_private_witnessed_and_never_replaced(self):
        self.setup_state()
        self.assertEqual(_controller_claim.retired_records(self.state), {})
        self.retire()
        self.retire()  # identical
        self.assertClaimError("record unreadable", self.retire, issue=2)
        for path in (self.state / "retired", self.state / "retired" / "001-job.json",
                     self.state / "witness" / "r-001-job"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0, path)
        _controller_claim.allow_retired(self.state, "001-job")
        _controller_claim.allow_retired(self.state, "001-job")
        self.assertTrue(_controller_claim.retired_records(self.state)["001-job"]["allowed"])
        self.assertClaimError("record unreadable", _controller_claim.allow_retired, self.state, "002-job")

    def test_a_lost_or_damaged_record_is_refused(self):
        self.setup_state()
        self.retire()
        record = self.state / "retired" / "001-job.json"
        content = record.read_bytes()
        for label, damage in (("lost", record.unlink), ("corrupt", lambda: record.write_text("{")),
                              ("another job", lambda: record.write_text(content.decode().replace("001", "002")))):
            with self.subTest(label):
                damage()
                self.assertClaimError("record unreadable", _controller_claim.retired_records, self.state)
                record.write_bytes(content)
                record.chmod(0o600)
        allowed = self.state / "retired" / "001-job.allowed.json"
        allowed.write_text("{}")
        allowed.chmod(0o600)
        self.assertClaimError("record unreadable", _controller_claim.retired_records, self.state)

    def test_active_records_are_empty_outside_a_command_and_read_no_home(self):
        self.setup_state()
        self.retire()
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(Path, "home", side_effect=AssertionError("HOME was read")):
            self.assertEqual(_controller_claim.active_retired_records(), {})

    def test_an_intact_state_passes_and_each_loss_is_refused(self):
        self.claim_session()
        self.retire()
        claim = self.claim_directory
        backup = self.tools / "backup"
        shutil.copytree(self.state, backup, symlinks=True)

        def intact():
            _controller_claim.require_intact(self.state, TARGET)

        def linked(path):
            path.rename(path.with_name("moved"))
            path.symlink_to("moved")

        def directory(path):
            path.unlink()
            path.mkdir()

        def pause(content):
            (claim / "shared-pause.json").write_text(content)
            (claim / "shared-pause.json").chmod(0o600)

        cases = {
            "lost claim record": lambda: (claim / "claim.json").unlink(),
            "corrupt claim record": lambda: (claim / "claim.json").write_text("{"),
            "lost claim directory": lambda: shutil.rmtree(claim),
            "open claim directory": lambda: claim.chmod(0o755),
            "lost takeover record": lambda: (claim / "takeover-run.json").unlink(),
            "invalid takeover record": lambda: (claim / "takeover-run.json").write_text("{}"),
            "invalid pause record": lambda: pause("{"),
            "lost retired record": lambda: (self.state / "retired" / "001-job.json").unlink(),
            "lost events": lambda: shutil.rmtree(self.state / "events"),
        }
        for name in ("claim.lock", "children.lock"):
            cases[f"lost {name}"] = lambda name=name: (claim / name).unlink()
            cases[f"shared {name}"] = lambda name=name: (claim / name).chmod(0o644)
            cases[f"linked {name}"] = lambda name=name: linked(claim / name)
            cases[f"replaced {name}"] = lambda name=name: directory(claim / name)
        intact()
        for label, damage in cases.items():
            with self.subTest(label):
                damage()
                before = self.listing()
                with self.assertRaises(ClaimError):
                    intact()
                self.assertEqual(self.listing(), before)  # read only
                if claim.is_dir():
                    claim.chmod(0o700)
                shutil.rmtree(self.state)
                shutil.copytree(backup, self.state, symlinks=True)
                intact()
        with self.assertRaises(ClaimError):
            _controller_claim.require_intact(self.state, {"repository_id": safety.OTHER_ID,
                                                          "repository": safety.OTHER_REPOSITORY})

    def test_a_barrier_alone_and_a_claim_never_created_pass(self):
        self.setup_state()
        _controller_claim.require_intact(self.state, TARGET)  # never created
        genesis_id = json.loads(self.record.read_text())["genesis_id"]
        _controller_claim.create_session_record(self.state, TARGET, genesis_id=genesis_id)
        (self.claim_directory / f"shared-report-{'a' * 32}.pending").touch(mode=0o600)
        (self.state / "controller.barrier").touch(mode=0o600)
        _controller_claim.require_intact(self.state, TARGET)
        self.claim_directory.chmod(0)
        _controller_claim.require_intact(self.state, TARGET)

    def test_retired_records_and_approvals_are_carried_into_a_new_state(self):
        self.setup_state()
        for number in range(1, 5):
            self.retire(f"00{number}-job", number)
        _controller_claim.allow_retired(self.state, "002-job")
        (self.state / "retired" / "003-job.json").unlink()  # witnessed and missing
        (self.state / "retired" / "004-job.json").write_text("{")
        old = self.state.with_name(f"{self.state.name}.retired-5-abc")
        self.state.rename(old)
        self.state.mkdir(mode=0o700)
        self.assertEqual(_controller_claim.carry_retired(self.state), ["003-job", "004-job"])
        carried = _controller_claim.retired_records(self.state)
        self.assertEqual({job: (record["issue"], record["allowed"]) for job, record in carried.items()},
                         {"001-job": (1, False), "002-job": (2, True)})
        self.assertEqual(_controller_claim.carry_retired(self.state), ["003-job", "004-job"])  # again is fine
        self.assertEqual(_controller_claim.retired_records(self.state), carried)
        self.assertTrue((old / "retired" / "001-job.json").is_file())  # nothing is moved


# ---- clear a pause -------------------------------------------------------------


class ClearPauseTests(OperatorTestCase):
    def clear_approval(self, generation="0" * 32, **changes):
        return self.approval(**{"action": "clear-pause", "generation": generation, **changes})

    def clear(self, path, token=None):
        """`cmd_clear_pause` opens its own controller command."""
        try:
            return self.call("cmd_clear_pause", path, token=token or self.token)
        finally:
            self.script()["close_intake_locks"]()

    def refused_clear(self, text, path=None, token=None):
        """Refused: the claim directory and the marker are as they were and no approval is consumed."""
        path = path or self.clear_approval()
        before, actions = self.barrier_files(), self.actions()
        with self.assertRaises(self.ns()["Refused"]) as caught:
            self.clear(path, token)
        self.assertIn(text, str(caught.exception))
        self.assertEqual((self.barrier_files(), self.actions()), (before, actions))
        self.assertTrue(os.path.exists(path))

    def barrier_files(self):
        found = {path.name: path.read_bytes() for path in self.claim_directory.iterdir()
                 if path.name not in ("command.nonce", "shared-pause.lock")}
        return found, (self.state / "controller.barrier").exists()

    def paused(self):
        return _controller_claim.shared_pause_state(self.state)

    def test_a_pause_naming_two_jobs_clears_only_when_both_are_settled(self):
        self.put_job("001-job", writes=[{"state": "intended"}])
        self.put_job("002-job", pipeline="nominated", candidate={"publication": "push-started"})
        self.pause("001-job", "002-job")
        self.refused_clear("001-job")
        self.put_job("001-job", writes=[{"state": "confirmed"}])
        self.refused_clear("002-job")
        self.abandon("002-job", 2)
        path = self.clear_approval()
        output = self.clear(path)
        self.assertIn("cleared", output)
        self.assertEqual((self.paused(), os.path.exists(path)), (None, False))
        self.assertEqual(self.actions()[-2:], [("clear-pause", "started"), ("clear-pause", "done")])
        started = [event for event in self.events() if event.get("action") == "clear-pause"][0]
        self.assertEqual((started["reason"], started["fields"]["generation"]), ("the maintainer said so", "0" * 32))
        self.assertEqual(self.claim_record()["controller_id"], _controller_claim.session_digest(self.token))
        self.assertEqual(self.stored("002-job")["candidate"], {"publication": "push-started"})  # stays UNKNOWN

    def test_every_named_and_every_unfinished_job_must_be_settled(self):
        self.pause("001-job")
        cases = {
            "an intended write on a named finished job": ("001-job", {"stage": "merged",
                                                                      "writes": [{"state": "intended"}]}),
            "an unconfirmed merge": ("001-job", {"pipeline": "nominated", "stage": "approve",
                                                 "candidate": {"publication": "confirmed", "merge": "started"}}),
            "an open resume check": ("001-job", {"resume_check": {"at": "x", "round": 1, "passed": False}}),
            "writes that cannot be read": ("001-job", {"writes": "?"}),
            "an intended write on an unnamed unfinished job": ("003-job", {"writes": [{"state": "intended"}]}),
        }
        for label, (job_id, changes) in cases.items():
            with self.subTest(label):
                self.drop_jobs()
                self.put_job("001-job", stage="merged")
                self.put_job(job_id, **changes)
                self.refused_clear(job_id)
        self.drop_jobs()
        self.put_job("001-job", stage="merged")
        self.put_job("003-job", resume_check={"at": "x", "round": 1, "passed": True})
        (self.put_job("004-job")).write_text("{")  # an unnamed record that cannot be read
        self.refused_clear("004-job")
        self.abandon("004-job", 4)
        self.clear(self.clear_approval())
        self.assertIsNone(self.paused())

    def test_a_named_job_that_is_missing_clears_after_it_is_abandoned(self):
        self.pause("001-gone")
        self.refused_clear("001-gone")
        self.abandon("001-gone", 1)
        self.clear(self.clear_approval())
        self.assertIsNone(self.paused())

    def test_an_approval_must_name_the_current_pause(self):
        self.pause()
        cases = {
            "another generation": {"generation": "1" * 32},
            "no generation": {"generation": None},
            "another repository": {"repository": "example/other"},
            "another repository id": {"repository_id": safety.OTHER_ID},
            "another action": {"action": "abandon"},
        }
        for label, changes in cases.items():
            with self.subTest(label):
                text = ("another repository" if label.startswith("another repo")
                        else "approval invalid" if label == "another action" else "generation")
                self.refused_clear(text, self.clear_approval(**changes))
        self.assertEqual(self.paused(), "active")
        with self.assertRaises(self.ns()["Refused"]):
            self.call("cmd_clear_pause", self.clear_approval(), token=session.TOKEN_B)
        self.assertEqual(self.paused(), "active")

    def test_a_report_in_progress_and_an_unreadable_record_are_not_cleared(self):
        self.pause()
        handle = os.open(self.state, os.O_RDONLY)
        try:
            fcntl.flock(handle, fcntl.LOCK_SH)
            self.refused_clear("in progress")
        finally:
            os.close(handle)
        (self.claim_directory / "shared-pause.json").write_text("{")
        self.refused_clear("state reset")
        self.assertEqual(self.paused(), "unreadable")

    def test_a_pending_report_is_cleared_under_the_same_rule(self):
        (self.claim_directory / f"shared-report-{'a' * 32}.pending").touch(mode=0o600)
        self.put_job("001-job", writes=[{"state": "intended"}])
        self.refused_clear("001-job", self.clear_approval(None))
        self.assertEqual(self.paused(), "unreadable")
        self.abandon()
        self.clear(self.clear_approval(None))
        self.assertIsNone(self.paused())

    def test_a_mode_0_barrier_of_a_lost_session_is_cleared_after_a_takeover(self):
        self.pause("001-job")
        self.put_job("001-job", writes=[{"state": "intended"}])
        self.claim_directory.chmod(0)
        self.call("cmd_controller_takeover")  # no approval: the barrier becomes the marker
        status = self.status()
        path = self.approval("controller-takeover", replaces=status["replaces"], checkout=status["checkout"],
                             old_session_stopped=True)
        token = self.token_of(self.call("cmd_controller_takeover", path))
        self.refused_clear("001-job", token=token)
        self.assertEqual(self.paused(), "unreadable")
        self.put_job("001-job")
        self.clear(self.clear_approval(), token)
        self.assertIsNone(self.paused())
        self.assertFalse((self.state / "controller.barrier").exists())

    def test_the_holder_clears_from_mode_0_and_a_refusal_still_blocks(self):
        self.put_job("001-job", writes=[{"state": "intended"}])
        self.claim_directory.chmod(0)
        with self.assertRaises(self.ns()["Refused"]):
            self.clear(self.clear_approval(None))
        self.assertEqual(self.paused(), "unreadable")
        self.abandon()
        self.clear(self.clear_approval(None))
        self.assertIsNone(self.paused())

    def stop_after(self, name):
        real = os.unlink

        def unlink(path, *args, **kwargs):
            real(path, *args, **kwargs)
            if os.path.basename(str(path)) == name:
                raise Interrupted

        return patch.object(os, "unlink", side_effect=unlink)

    def test_an_interrupted_clear_is_listed_and_completed_by_a_new_approval(self):
        pending = f"shared-report-{'a' * 32}.pending"
        steps = ("the started event", "the approval", pending, "shared-pause.json", "controller.barrier",
                 "the clear")
        for step in steps:
            with self.subTest(after=step):
                self.pause()
                (self.claim_directory / pending).touch(mode=0o600)
                (self.state / "controller.barrier").touch(mode=0o600)
                path = self.clear_approval()
                if step == "the started event":
                    fault = patch.object(_safety_state, "use_approval", side_effect=Interrupted)
                elif step == "the clear":
                    fault = patch.object(_safety_state, "finish_action", side_effect=Interrupted)
                else:
                    fault = self.stop_after(Path(path).name if step == "the approval" else step)
                with fault, self.assertRaises(Interrupted):
                    self.clear(path)
                self.assertEqual(self.unfinished(), [("clear-pause", None, "the maintainer said so")])
                generation = self.status()["generation"]
                self.assertEqual(generation is None, step in ("shared-pause.json", "controller.barrier", "the clear"))
                self.clear(self.clear_approval(generation))  # also when nothing is left to remove
                self.assertEqual((self.unfinished(), self.paused()), ([], None))

    def test_a_removal_that_fails_leaves_the_barrier(self):
        self.pause()
        real = os.unlink

        def unlink(path, *args, **kwargs):
            if path == "shared-pause.json":
                raise OSError("injected")
            real(path, *args, **kwargs)

        with patch.object(os, "unlink", side_effect=unlink), self.assertRaisesRegex(self.ns()["Refused"],
                                                                                    "still blocks"):
            self.clear(self.clear_approval())
        self.assertEqual(self.paused(), "active")
        self.assertEqual(len(self.unfinished()), 1)


# ---- the dashboard ------------------------------------------------------------

# Runs the page's own loadJobs and render. argv: the page, then {url: body}.
PAGE = r"""
const fs = require('fs')
const [page, files] = [process.argv[1], JSON.parse(process.argv[2])]
const script = fs.readFileSync(page, 'utf8').split('<script>')[1].split('</script>')[0]
const elements = {}
const element = () => ({ addEventListener() {} })
globalThis.document = { addEventListener() {}, getElementById: (id) => (elements[id] ||= element()) }
globalThis.DOMParser = class {
  parseFromString(text) {
    return { querySelectorAll: () => JSON.parse(text).map((href) => ({ getAttribute: () => href })) }
  }
}
globalThis.fetch = async (url) => ({ ok: url in files, status: url in files ? 200 : 404, text: async () => files[url] })
const body = script.split('const snapshotPath')[0] +
  'return (async () => { jobs = await loadJobs(); await render(); return jobs })()'
new Function(body)().then((jobs) =>
  console.log(JSON.stringify({ jobs, board: elements.board.innerHTML, banner: elements.banner.innerHTML })))
"""


class DashboardTests(OperatorTestCase):
    def test_the_snapshot_projection_keeps_the_stage(self):
        source = {"id": "001-job", "pipeline": "nominated", "stage": "abandoned"}
        safe = _dashboard_proof._safe_job(source, {"repository": safety.REPOSITORY}, "001-job")
        self.assertEqual(safe["stage"], "abandoned")

    @unittest.skipUnless(shutil.which("node"), "node runs the page script")
    def test_the_page_lists_abandoned_jobs_with_the_finished_ones(self):
        self.admitted("002-intake", issue=2, started=True)
        self.abandon("002-intake", 2)
        self.admitted("003-intake", issue=3)
        shutil.rmtree(self.jobs() / "003-intake")  # abandoned without a folder
        self.abandon("003-intake", 3)
        (self.put_job("004-job")).write_text("{")  # set aside
        self.abandon("004-job", 4)
        self.pending_intake(job_id="005-intake")  # its staging folder stays
        self.abandon("005-intake", 2)
        entries = sorted(self.jobs().iterdir())
        files = {"jobs/": json.dumps([path.name + ("/" if path.is_dir() else "") for path in entries])}
        for path in self.jobs().rglob("*"):
            if path.is_file():
                files[f"jobs/{path.relative_to(self.jobs()).as_posix()}"] = path.read_text()
        result = subprocess.run(["node", "-e", PAGE, str(ROOT / "factory" / "dashboard.html"), json.dumps(files)],
                                capture_output=True, text=True, timeout=60,
                                env={"HOME": str(self.home), "PATH": os.environ["PATH"]})
        self.assertEqual(result.returncode, 0, result.stderr)
        page = json.loads(result.stdout)
        self.assertEqual([(job["id"], job["stage"]) for job in page["jobs"]], [("002-intake", "abandoned")])
        self.assertEqual(page["banner"], "")
        [done] = [part for part in page["board"].split("<section") if "merged-col" in part]
        for text in ('data-job="002-intake"', ">abandoned<", "rejected · cancelled · abandoned"):
            self.assertIn(text, done)
        self.assertEqual(page["board"].count("data-job="), 1)
        self.assertNotIn("unconfirmed", page["board"])


if __name__ == "__main__":
    unittest.main()
