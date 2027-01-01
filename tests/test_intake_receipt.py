"""Plan 12-03: what starts another job, queue order, form rejection, abandon and a second checkout.

Offline: a temporary activated checkout and HOME, a fake `gh`, and the checkout's real `job` as a subprocess.
"""

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from types import SimpleNamespace

from intake_fixtures import AUTHOR_ID, ISSUE, LIMITS, LOGIN, REPOSITORY_ID, IntakeCase, timestamp, write_owner
from test_intake_admission import INTERRUPT

import _nomination_store
from _nominated_runner import INTAKE_LIMITS, issue_cutoff
from _nomination_authority import NominationAuthority
from _nomination_provenance import Nomination, bound_digest
from _nomination_store import Limits, NominationStore

JOB_ID, NEXT_ID = "001-add-a-number", "002-add-a-number"
DAY = 86400

# Runs the checkout's real `job` with other store limits, or ends the process after the first call of one
# function, which no fake boundary can reach.
PATCHED = r"""
import importlib, json, os, runpy, sys
script, limits, crash_at = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3]
sys.path.insert(0, os.path.dirname(script))
import _nominated_runner
import _nomination_store
_nominated_runner.INTAKE_LIMITS.update(limits)
if crash_at:
    first, name = crash_at.split(".")
    owner = getattr(_nomination_store, first, None) or importlib.import_module(first)
    real = getattr(owner, name)

    def crash(*args, **kwargs):
        if name != "mark_job_terminal":  # that one ends before the records change
            real(*args, **kwargs)
        os._exit(86)

    setattr(owner, name, crash)
runpy.run_path(script)["main"](sys.argv[4:])
"""


class ReceiptCase(IntakeCase):
    """An account activated a day ago, so that comments can be hours old."""

    def setUp(self):
        super().setUp()
        self.activate(now=self.now - DAY)

    def post(self, comment_id, age, *, issue=ISSUE):
        """Add a `/factory run` comment made `age` seconds ago."""
        comments = self.gh_state()["comments"]
        comments.setdefault(str(issue), []).append(self.comment(comment_id, age=age))
        self.set_gh(comments=comments)

    def said(self, comment_id, age, *, issue=ISSUE, root=None):
        """Post a comment and receive it; returns what `intake` said about it."""
        self.post(comment_id, age, issue=issue)
        output = self.ok("intake", issue, root=root)
        return re.search(rf"^comment {comment_id}: (.*)$", output, re.MULTILINE)[1]

    def admit(self, *, root=None, **changes):
        """Admit what `intake-next` offers; returns the job id."""
        approval = self.approval(self.offer(root=root), **changes)
        return self.ok("admit", approval, root=root).strip()

    def admitted(self, comment_id=5001, age=7200):
        self.assertEqual(self.said(comment_id, age), "QUEUED")
        job_id = self.admit()
        self.assertEqual(job_id, JOB_ID)
        return job_id

    def abandon(self, job_id=JOB_ID, *, ago=0, root=None):
        approval = self.operator_approval("abandon", job=job_id, issue=ISSUE, processes_stopped=True)
        return self.job_at(-ago, "abandon", job_id, approval, root=root)

    def allow_new(self, job_id=JOB_ID, *, root=None):
        approval = self.operator_approval("allow-new", job=job_id, issue=ISSUE)
        self.ok("allow-new", job_id, approval, root=root)

    def patched(self, *args, limits=None, crash_at="", root=None, code=0):
        """`job` in a process with other store limits, or one that ends after the first call of `crash_at`, as a
        crash does."""
        root = self.root if root is None else root
        result = subprocess.run(
            [sys.executable, "-B", "-c", PATCHED, str(root / "factory" / "bin" / "job"),
             json.dumps(limits or {}), crash_at, *map(str, args)],
            cwd=root, capture_output=True, text=True, check=False, timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, code, f"{args}: {result.stdout}{result.stderr}")
        return result

    def events(self, action):
        """The logged operator events of one action, in order."""
        found = (json.loads(path.read_text()) for path in (self.state / "events").iterdir())
        return sorted((event for event in found if event.get("action") == action),
                      key=lambda event: event["sequence"])

    def assert_new_job(self, comment_id, *, root=None):
        """The queued comment is admitted under a new job id and branch."""
        self.assertEqual(self.admit(root=root), NEXT_ID)
        job = self.job_json(NEXT_ID, root=root)
        self.assertEqual((job["branch"], job["request"]["comment_id"]), (f"factory/{NEXT_ID}", comment_id))
        self.assertEqual((self.record(comment_id)["disposition"], self.record(comment_id)["job_id"]),
                         ("ADMITTED", NEXT_ID))

    def assert_only_newer_comments_count(self):
        """After an end an hour ago: older and near comments are consumed, a newer one is queued."""
        self.assertEqual(self.said(5002, 4000), "IGNORED_DUPLICATE")  # before the end
        self.post(5003, 3400)  # within the skew margin of the end
        self.post(5004, 60)
        output = self.ok("intake", ISSUE)
        self.assertIn("comment 5003: IGNORED_DUPLICATE\ncomment 5004: QUEUED\n", output)
        self.assertEqual({key: self.records()[key] for key in (5002, 5003, 5004)},
                         {5002: "IGNORED_DUPLICATE", 5003: "IGNORED_DUPLICATE", 5004: "QUEUED"})


class CutoffTests(ReceiptCase):
    def cutoff_note(self, value):
        path = self.state / "intake" / f"i-{ISSUE}.json"
        path.parent.mkdir(mode=0o700, exist_ok=True)
        write_owner(path, value)
        return path

    def test_a_cutoff_note_with_any_malformed_value_refuses_and_is_never_read_as_no_cutoff(self):
        self.post(5001, 600)
        for value in ({"version": 1, "rejected_at": "yesterday"}, {"version": 1, "rejected_at": True},
                      {"version": 1, "ended_at": 0}, {"version": 1, "ended_at": 1.5},
                      {"version": 1, "ended_at": None}, {"version": 2, "rejected_at": self.now},
                      {"version": 1, "rejectd_at": self.now}, {"rejected_at": self.now}, {"version": 1}):
            with self.subTest(value=value):
                self.cutoff_note(value)
                self.refused("an intake cutoff note is invalid", "intake", ISSUE)
                self.assertEqual(self.records(), {})

    def test_an_approved_recovery_of_a_bad_cutoff_note_lets_only_newer_comments_start_work(self):
        self.assertEqual(self.said(5001, 600), "QUEUED")
        self.cutoff_note({"version": 1, "ended_at": "unknown"})
        self.post(5002, 300)
        self.refused("an intake cutoff note is invalid", "intake", ISSUE)
        other = self.operator_approval("reset-cutoff", issue=8)
        self.refused("reset-cutoff approval names another issue", "reset-cutoff", ISSUE, other)
        self.assertTrue(other.exists())
        approval = self.operator_approval("reset-cutoff", issue=ISSUE)

        self.ok("reset-cutoff", ISSUE, approval)

        self.assertFalse(approval.exists())
        self.assertGreaterEqual(self.note(f"i-{ISSUE}.json")["rejected_at"], self.now)
        self.assertEqual(self.record(5001)["disposition"], "INVALID")  # queued before the recovery
        self.assertEqual([event["stage"] for event in self.events("reset-cutoff")], ["started", "done"])
        self.assertEqual(self.said(5003, 60), "IGNORED_DUPLICATE")
        self.post(5004, -400)  # newer than the recovery by more than the skew margin
        self.assertIn("comment 5004: QUEUED", self.job_at(450, "intake", ISSUE))

    def test_a_cutoff_note_that_can_be_read_is_not_recovered_and_the_approval_is_kept(self):
        self.cutoff_note({"version": 1, "rejected_at": self.now - 600})
        approval = self.operator_approval("reset-cutoff", issue=ISSUE)

        self.refused("there is nothing to recover", "reset-cutoff", ISSUE, approval)

        self.assertTrue(approval.exists())
        self.assertEqual(self.events("reset-cutoff"), [])

    def test_a_cutoff_note_that_cannot_be_read_is_recovered_too(self):
        path = self.cutoff_note({"version": 1, "rejected_at": self.now})
        target = self.tools / "elsewhere.json"
        write_owner(target, {"version": 1, "rejected_at": self.now})

        def link():
            path.unlink()
            path.symlink_to(target)

        for comment_id, name, damage in ((5001, "not JSON", lambda: path.write_text("{")),
                                         (5002, "open to others", lambda: path.chmod(0o644)), (5003, "a link", link)):
            with self.subTest(damage=name):
                damage()
                self.post(comment_id, 600)
                self.refused("an intake cutoff note cannot be read", "intake", ISSUE)
                self.ok("reset-cutoff", ISSUE, self.operator_approval("reset-cutoff", issue=ISSUE))
                self.assertFalse(path.is_symlink())
                self.assertGreaterEqual(self.note(f"i-{ISSUE}.json")["rejected_at"], self.now)
        self.assertEqual(json.loads(target.read_text())["rejected_at"], self.now)  # the link's target is left alone

    def test_a_recovery_that_stopped_after_writing_is_completed_by_running_it_again(self):
        self.cutoff_note({"version": 1})
        approval = self.operator_approval("reset-cutoff", issue=ISSUE)
        self.patched("reset-cutoff", ISSUE, approval, crash_at="_nominated_runner.replace_cutoff_note", code=86)

        self.ok("reset-cutoff", ISSUE, self.operator_approval("reset-cutoff", issue=ISSUE))

        self.assertNotIn("reset-cutoff", self.ok("controller-status"))

    def test_abandon_still_ends_a_job_whose_cutoff_note_is_malformed(self):
        self.admitted()
        path = self.cutoff_note({"version": 1, "rejected_at": "yesterday"})
        before = path.read_bytes()

        self.abandon()

        self.assertEqual((self.job_json(JOB_ID)["stage"], path.read_bytes()), ("abandoned", before))
        self.assertEqual(self.events("abandon")[-1]["stage"], "done")

    def test_a_pause_note_without_a_real_time_counts_as_paused_now(self):
        store = SimpleNamespace(entries=dict)
        path = self.state / "intake" / "p-001-job.json"
        path.parent.mkdir(mode=0o700, exist_ok=True)
        for paused_at in (0, -5, "5", True, None):
            with self.subTest(paused_at=paused_at):
                write_owner(path, {"version": 1, "paused_at": paused_at})
                self.assertGreaterEqual(issue_cutoff(self.state, store, [], ISSUE, "001-job"), self.now)

    def test_a_comment_older_than_seven_days_is_refused_without_a_record(self):
        self.activate(now=self.now - 10 * DAY)
        self.assertEqual(self.said(5001, 8 * DAY), "rejected stale")
        self.assertEqual((self.records(), self.audit()), ({}, ["stale"]))

    def test_after_a_job_finished_only_a_newer_comment_starts_another(self):
        self.admitted()
        self.finish(JOB_ID, ago=3600)

        self.assert_only_newer_comments_count()

        self.assert_new_job(5004)

    def test_a_record_settled_late_does_not_move_the_end_of_its_job(self):
        self.admitted()
        # The job ended an hour ago and its settlement was missed: the record still has no end.
        job = {**self.job_json(JOB_ID), "stage": "merged", "ended": timestamp(self.now - 3600)}
        (self.jobs / JOB_ID / "job.json").write_text(json.dumps(job))
        self.assertIsNone(self.record(5001)["terminal_at"])
        self.assertEqual(self.said(5002, 4000), "IGNORED_DUPLICATE")
        self.assertGreaterEqual(self.record(5001)["terminal_at"], self.now)  # settled now, an hour late

        self.assertEqual(self.said(5003, 60), "QUEUED")

    def test_after_abandon_and_allow_new_only_a_newer_comment_starts_another(self):
        self.admitted()
        self.abandon(ago=3600)
        self.assertEqual(self.record(5001)["disposition"], "ADMITTED")
        self.assertLess(self.record(5001)["terminal_at"], self.now - 3000)
        self.assertLess(self.note(f"i-{ISSUE}.json")["ended_at"], self.now - 3000)
        self.allow_new()

        self.assert_only_newer_comments_count()

        self.assert_new_job(5004)

    def test_a_comment_on_an_active_job_stays_consumed_after_it_ends(self):
        self.admitted()
        self.assertEqual(self.said(5002, 6000), "IGNORED_DUPLICATE")
        self.finish(JOB_ID, ago=3600)

        self.assertEqual(self.said(5003, 4000), "IGNORED_DUPLICATE")

        self.assertEqual(self.records()[5002], "IGNORED_DUPLICATE")
        self.assertEqual(self.ok("intake-next"), "nothing queued\n")

    def test_a_paused_job_resumes_only_from_a_comment_newer_than_the_pause(self):
        self.admitted()
        _nomination_store.configure_gate(self.store())
        self.addCleanup(_nomination_store.reset_gate)
        authority = NominationAuthority(self.store(), None, None, None)
        job = self.job_json(JOB_ID)
        authority.pause(job, "nomination edited", revision=authority.load(job)["revision"])

        # With no pause note the job counts as paused now: an ambiguous comment never resumes it.
        self.assertEqual(self.said(5002, 60), "IGNORED_DUPLICATE")
        write_owner(self.state / "intake" / f"p-{JOB_ID}.json",
                    {"version": 1, "paused_at": self.now - 3600, "cause": "offline"})
        self.assertEqual(self.said(5003, 3400), "IGNORED_DUPLICATE")
        self.assertEqual(self.said(5004, 60), "resume candidate")
        self.assertNotIn(5004, self.records())


class LimitTests(ReceiptCase):
    """T-12-12: spam reaches the declared limits and never makes the state unreadable."""

    def test_at_the_tombstone_ceiling_less_headroom_a_new_request_is_refused(self):
        limits = {"tombstone_ceiling": 4, "resume_headroom": 2}
        self.post(5001, 600)
        self.post(5002, 500)
        self.post(5003, 60)

        output = self.patched("intake", ISSUE, limits=limits).stdout

        self.assertEqual(output, "comment 5001: QUEUED\ncomment 5002: IGNORED_DUPLICATE\n"
                                 "comment 5003: rejected tombstone ceiling\n")
        self.assertEqual(self.records(), {5001: "QUEUED", 5002: "IGNORED_DUPLICATE"})
        self.assertEqual(self.audit(), ["tombstone ceiling"])

    def test_a_command_keeps_only_the_declared_number_of_audit_records(self):
        write_owner(self.allowlist, {"version": 1, "users": []})
        for comment_id in range(5001, 5008):
            self.post(comment_id, 60)

        self.patched("intake", ISSUE, limits={"audit_retention": 3})

        self.assertEqual(self.audit(), ["ineligible"] * 3)
        self.assertEqual(self.records(), {})

    def test_the_audit_at_its_declared_size_stays_readable(self):
        store = NominationStore(
            self.state / "nominations", Limits(**INTAKE_LIMITS, concurrency=1), lambda: self.now,
            self.root / "factory" / ".creation.lock", self.jobs)
        key = f"{REPOSITORY_ID}:{ISSUE}:{10 ** 12}"
        for number in range(250):  # the largest kind of audit record
            store.audit_transition(key, AUTHOR_ID, f"{REPOSITORY_ID}:{ISSUE}:{10 ** 12 + number}", AUTHOR_ID)

        self.assertEqual((INTAKE_LIMITS["audit_retention"], len(store.audit_records())), (200, 200))
        self.assertLess((self.state / "nominations" / "audit.json").stat().st_size, 65536)


class RepeatTests(ReceiptCase):
    """Repeats and interrupted steps give the records of one uninterrupted run."""

    def store_files(self):
        return {path.name: path.read_bytes() for path in (self.state / "nominations").glob("n-*.json")}

    def test_the_same_comments_processed_twice_give_the_same_records(self):
        self.post(5001, 600)
        self.post(5002, 60)
        self.ok("intake", ISSUE)
        before = self.store_files()

        self.assertEqual(self.ok("intake", ISSUE),
                         "comment 5001: IGNORED_DUPLICATE\ncomment 5002: IGNORED_DUPLICATE\n")

        self.assertEqual(self.store_files(), before)

    def test_a_crash_between_records_gives_the_same_records(self):
        self.post(5001, 600)
        self.post(5002, 60)
        crashed = self.patched("intake", ISSUE, crash_at="NominationStore.admit", code=86)
        self.assertEqual((crashed.stdout, self.records()), ("", {5001: "QUEUED"}))

        self.ok("intake", ISSUE)

        self.assertEqual(self.records(), {5001: "QUEUED", 5002: "IGNORED_DUPLICATE"})
        self.assertEqual(self.offer()["comment_id"], 5001)

    def test_a_shared_pause_writes_nothing(self):
        self.post(5001, 600)
        write_owner(self.state / "controller" / "shared-pause.json", "{}")

        self.refused("shared pause", "intake", ISSUE)

        self.assertEqual((self.records(), self.audit()), ({}, []))
        self.assertFalse((self.state / "intake").exists())

    def test_a_shared_pause_recorded_during_intake_consumes_no_obsolete_comment(self):
        self.admitted()
        self.finish(JOB_ID, ago=3600)
        self.post(5002, 4000)
        self.set_gh(mutations=[{"after": "/permission",
                                "write": str(self.state / "controller" / "shared-pause.json")}])

        output = self.ok("intake", ISSUE)

        self.assertIn("comment 5002: deferred (shared pause)\n", output)
        self.assertEqual(self.records(), {5001: "ADMITTED"})


class TwoCheckoutCase(ReceiptCase):
    """Two checkouts with the same origin and HOME, so one account and one store."""

    def setUp(self):
        super().setUp()
        self.other = self.tools / "checkout-b"
        shutil.copytree(self.root, self.other)  # before any job

    def move_claim(self, source, target):
        self.ok("controller-release", root=source)
        output = self.ok("controller-claim", root=target)
        os.environ["FACTORY_CONTROLLER"] = re.search(r"FACTORY_CONTROLLER=(\S+)", output)[1]


class SharedStoreTests(TwoCheckoutCase):
    """INTAKE-03: one queued or active job per issue, and job ids are never reused."""

    def test_two_checkouts_share_one_job_per_issue_and_one_number_sequence(self):
        issue = {"title": "Add a number", "body": "An offline fixture."}
        self.set_gh(issues={str(ISSUE): issue, "8": issue})
        self.assertEqual(self.said(5001, 7200), "QUEUED")
        self.move_claim(self.root, self.other)
        self.assertEqual(self.said(5002, 7100, root=self.other), "IGNORED_DUPLICATE")  # queued in A
        self.assertEqual(self.admit(root=self.other), JOB_ID)
        self.assertEqual(self.said(5003, 7000, root=self.other), "IGNORED_DUPLICATE")  # active in B
        self.finish(JOB_ID, ago=3600, root=self.other)
        self.move_claim(self.other, self.root)

        # The end in B settled the record, so A sees it and its cutoff.
        self.assertEqual(self.said(5004, 4000), "IGNORED_DUPLICATE")
        self.assertEqual(self.said(5005, 60), "QUEUED")

        self.assert_new_job(5005)
        self.assertEqual(self.job_folders(), [NEXT_ID])


class GoneCheckoutTests(TwoCheckoutCase):
    """INTAKE-04 and OPER-02: a job whose admitting checkout is gone has an approved, logged way out."""

    def setUp(self):
        super().setUp()
        self.away = self.tools / "checkout-a-away"

    def take_over_while_gone(self):
        """A claim leaves a checkout with unfinished work only while that checkout is gone."""
        self.root.rename(self.away)
        status = self.ok("controller-status", root=self.other)
        holder = json.loads(re.search(r"^replaces: (.*)$", status, re.MULTILINE)[1])
        takeover = self.operator_approval("controller-takeover", replaces=holder, checkout=str(self.root),
                                          old_session_stopped=True)
        override = self.operator_approval("claim-override", checkout=str(self.root))
        output = self.ok("controller-takeover", takeover, override, root=self.other)
        os.environ["FACTORY_CONTROLLER"] = re.search(r"FACTORY_CONTROLLER=(\S+)", output)[1]

    def crash_after_bind(self):
        self.assertEqual(self.said(5001, 7200), "QUEUED")
        approval = self.approval(self.offer())
        result = subprocess.run(
            [sys.executable, "-B", "-c", INTERRUPT, str(self.root / "factory" / "bin" / "job"), "crash",
             "nomination_bind", "", str(approval)], cwd=self.root, capture_output=True, text=True, check=False,
            timeout=120)
        self.assertEqual(result.returncode, 86, result.stdout + result.stderr)

    def assert_abandoned_unknown(self):
        """Abandon from B records UNKNOWN; after allow-new a newer comment admits a new job there."""
        output = self.abandon(ago=3600, root=self.other)

        self.assertIn(f"{JOB_ID}: abandoned; its job record is missing here", output)
        record = self.record(5001)
        self.assertEqual((record["disposition"], record["job_id"]), ("abandoned-unknown", JOB_ID))
        self.assertIsNotNone(record["terminal_at"])
        started = self.events("abandon")[0]
        self.assertEqual({key: started["fields"][key] for key in ("record", "effects", "owner_checkout")},
                         {"record": "missing", "effects": "UNKNOWN", "owner_checkout": str(self.root)})
        self.assertEqual(self.said(5002, 4000, root=self.other), "IGNORED_DUPLICATE")
        self.assertEqual(self.said(5003, 60, root=self.other), "QUEUED")
        self.assertEqual(self.offer(root=self.other)["blocked"], "allow-new needed")
        self.allow_new(root=self.other)
        self.assert_new_job(5003, root=self.other)
        self.assertEqual(self.records()[5001], "abandoned-unknown")

    def test_an_admission_that_published_no_job_is_abandoned_as_unknown(self):
        self.crash_after_bind()
        self.take_over_while_gone()
        self.assert_abandoned_unknown()

    def test_a_published_job_is_abandoned_as_unknown(self):
        self.admitted()
        self.take_over_while_gone()
        self.assert_abandoned_unknown()

    def test_an_interrupted_abandon_is_completed_by_running_it_again(self):
        self.admitted()
        self.take_over_while_gone()
        for crash_at in ("NominationStore.mark_job_terminal", "_safety_state.finish_action"):
            with self.subTest(crash_at):
                approval = self.operator_approval("abandon", job=JOB_ID, issue=ISSUE, processes_stopped=True)
                self.patched("abandon", JOB_ID, approval, crash_at=crash_at, root=self.other, code=86)

        self.abandon(root=self.other)

        self.assertEqual(self.records(), {5001: "abandoned-unknown"})
        self.assertEqual(self.events("abandon")[-1]["stage"], "done")

    def test_abandon_refuses_while_the_owning_checkout_is_readable(self):
        self.admitted()
        self.take_over_while_gone()
        self.away.rename(self.root)
        approval = self.operator_approval("abandon", job=JOB_ID, issue=ISSUE, processes_stopped=True)

        self.refused(str(self.root), "abandon", JOB_ID, approval, root=self.other)

        self.assertTrue(approval.exists())
        self.assertEqual(self.records(), {5001: "ADMITTED"})
        self.assertIsNone(self.record(5001)["terminal_at"])
        self.assertEqual(self.job_json(JOB_ID)["stage"], "intake")

    def test_abandon_of_another_issue_than_the_bound_record_refuses(self):
        self.admitted()
        self.take_over_while_gone()
        approval = self.operator_approval("abandon", job=JOB_ID, issue=8, processes_stopped=True)

        self.refused(f"no job {JOB_ID}", "abandon", JOB_ID, approval, root=self.other)

        self.assertTrue(approval.exists())
        self.assertEqual(self.records(), {5001: "ADMITTED"})


class SlotTests(TwoCheckoutCase):
    """P-05, D-18: a paused job keeps its slot although its stage is a waiting one, and admission counts the
    account's jobs, also one whose checkout is gone."""

    def setUp(self):
        super().setUp()
        issue = {"title": "Add a number", "body": "An offline fixture."}
        self.set_gh(issues={str(ISSUE): issue, "8": issue})
        self.admitted()

    def wait(self):
        path = self.jobs / JOB_ID / "job.json"
        path.write_text(json.dumps({**self.job_json(JOB_ID), "stage": "needs-human"}))

    def pause(self):
        """Changed checks: the next command's sweep pauses the job."""
        with (self.root / "factory" / "checks.sh").open("a") as handle:
            handle.write("\n# changed\n")
        self.ok("controller-check")

    def assert_no_slot(self, *, root=None):
        self.assertEqual(self.said(5002, 60, issue=8, root=root), "QUEUED")
        offered = self.offer(root=root)
        self.assertEqual((offered["slot_free"], offered["blocked"]), (False, "no free slot"))
        self.refused("concurrency 1 reached", "admit", self.approval(offered), root=root)
        self.assertEqual(self.records(), {5001: "ADMITTED", 5002: "QUEUED"})

    def gone(self):
        away = self.tools / "checkout-a-away"
        self.root.rename(away)
        status = self.ok("controller-status", root=self.other)
        holder = json.loads(re.search(r"^replaces: (.*)$", status, re.MULTILINE)[1])
        takeover = self.operator_approval("controller-takeover", replaces=holder, checkout=str(self.root),
                                          old_session_stopped=True)
        override = self.operator_approval("claim-override", checkout=str(self.root))
        output = self.ok("controller-takeover", takeover, override, root=self.other)
        os.environ["FACTORY_CONTROLLER"] = re.search(r"FACTORY_CONTROLLER=(\S+)", output)[1]

    def test_a_paused_job_that_waits_keeps_its_slot(self):
        self.wait()
        self.pause()
        self.assert_no_slot()

    def test_a_running_job_of_a_gone_checkout_keeps_its_slot_until_abandoned(self):
        self.gone()
        self.assert_no_slot(root=self.other)

        self.abandon(root=self.other)

        self.assertTrue(self.offer(root=self.other)["slot_free"])

    def test_a_paused_waiting_job_of_a_gone_checkout_keeps_its_slot(self):
        self.wait()
        self.pause()
        self.gone()
        self.assert_no_slot(root=self.other)

    def test_another_job_under_the_same_id_does_not_free_the_slot(self):
        own = self.job_json(JOB_ID)
        self.gone()
        (self.root / "factory" / "bin").mkdir(parents=True)  # a checkout is at the recorded path again
        (self.root / "factory" / "bin" / "job").write_text("")
        folder = self.root / "factory" / "jobs" / JOB_ID
        folder.mkdir(parents=True)

        def put(**changes):
            (folder / "job.json").write_text(json.dumps({**own, "stage": "merged", **changes}))

        self.assertEqual(self.said(5002, 60, issue=8, root=self.other), "QUEUED")
        for changes in ({"issue": 8}, {"nomination": {**own["nomination"], "digest": "0" * 64}},
                        {"nomination": None}):
            with self.subTest(changes=changes):
                put(**changes)
                self.assertFalse(self.offer(root=self.other)["slot_free"])

        put()  # the stored job itself, finished

        self.assertTrue(self.offer(root=self.other)["slot_free"])

    def test_a_waiting_job_that_is_not_paused_holds_no_slot(self):
        self.wait()
        self.assertEqual(self.said(5002, 60, issue=8), "QUEUED")
        self.assertTrue(self.offer()["slot_free"])


class QueueOrderTests(ReceiptCase):
    """O-08, INTAKE-05 and D-07: oldest first, never overtaken, never aged while waiting."""

    def two_issues(self):
        """Comment 5001 queued for issue 7, then comment 5002 for issue 8; the slot is free."""
        issue = {"title": "Add a number", "body": "An offline fixture."}
        self.set_gh(issues={str(ISSUE): issue, "8": issue})
        self.assertEqual(self.said(5001, 600), "QUEUED")
        self.assertEqual(self.said(5002, 60, issue=8), "QUEUED")

    def assert_next_offered(self):
        """Comment 5001 is closed as INVALID and 5002 is offered in the same pass."""
        self.assertEqual(self.offer()["comment_id"], 5002)
        self.assertEqual(self.records(), {5001: "INVALID", 5002: "QUEUED"})

    def test_a_newer_comment_never_takes_the_free_slot_ahead_of_a_waiting_one(self):
        self.two_issues()
        offer = self.offer()
        self.assertEqual((offer["comment_id"], offer["slot_free"]), (5001, True))
        approval = self.approval(offer, issue=8, comment_id=5002)

        self.refused("not the oldest queued", "admit", approval)

        self.assertEqual(self.job_folders(), [])
        self.assertEqual(self.records(), {5001: "QUEUED", 5002: "QUEUED"})

    def test_the_store_queues_behind_a_waiting_record_only_when_asked(self):
        def store(**options):
            return NominationStore(
                self.state / "nominations", Limits(**LIMITS), lambda: self.now,
                self.root / "factory" / ".creation.lock", self.jobs, claim_check=lambda: True,
                configured_concurrency=1, **options)

        def admit(target, comment_id, *, full):
            with open(self.root / "factory" / ".creation.lock", "a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                return target.admit(Nomination(REPOSITORY_ID, comment_id - 5000, comment_id, AUTHOR_ID,
                                               "/factory run", "issue_comment", self.now, ()),
                                    creation_lock=lock, capacity=lambda: full, active_jobs=lambda issue: False)

        production = store(queue_behind_waiting=True)
        self.assertEqual(admit(production, 5001, full=True), "QUEUED")
        self.assertEqual(admit(production, 5002, full=False), "QUEUED")
        self.assertEqual(admit(store(), 5003, full=False), "ADMITTED")

    def test_a_queued_entry_older_than_seven_days_is_admitted(self):
        self.activate(now=self.now - 10 * DAY)
        self.post(5001, 8 * DAY + 60)
        self.assertEqual(self.job_at(-8 * DAY, "intake", ISSUE), "comment 5001: QUEUED\n")

        self.assertEqual(self.admit(), JOB_ID)

        self.assertEqual(self.records(), {5001: "ADMITTED"})

    def test_an_edited_queued_comment_is_invalid_and_the_next_is_offered(self):
        self.two_issues()
        comments = self.gh_state()["comments"]
        comments[str(ISSUE)] = [self.comment(5001, age=600, updated=self.now)]
        self.set_gh(comments=comments)
        self.assert_next_offered()

    def test_a_deleted_queued_comment_is_invalid_and_the_next_is_offered(self):
        self.two_issues()
        self.set_gh(comments={**self.gh_state()["comments"], str(ISSUE): []})
        self.assert_next_offered()

    def test_a_queued_comment_that_is_listed_but_not_readable_stays_queued(self):
        self.two_issues()
        self.set_gh(gone=[5001])

        self.refused("revalidation unavailable (comment 5001 of issue #7)", "intake-next")

        self.assertEqual(self.records(), {5001: "QUEUED", 5002: "QUEUED"})

    def test_a_queued_author_no_longer_eligible_is_invalid_and_the_next_is_offered(self):
        write_owner(self.allowlist, {"version": 1, "users": [AUTHOR_ID, 7002]})
        issue = {"title": "Add a number", "body": "An offline fixture."}
        self.set_gh(issues={str(ISSUE): issue, "8": issue},
                    people={LOGIN: {"id": AUTHOR_ID, "role": "write"}, "other": {"id": 7002, "role": "admin"}})
        self.assertEqual(self.said(5001, 600), "QUEUED")
        self.set_gh(comments={**self.gh_state()["comments"],
                              "8": [self.comment(5002, age=60, author_id=7002, login="other")]})
        self.assertEqual(self.ok("intake", 8), "comment 5002: QUEUED\n")
        write_owner(self.allowlist, {"version": 1, "users": [7002]})
        self.assert_next_offered()

    def test_an_unavailable_read_stops_the_pass(self):
        self.two_issues()
        self.set_gh(people={LOGIN: {"id": AUTHOR_ID, "role": None}})

        self.refused("revalidation unavailable", "intake-next")

        self.assertEqual(self.records(), {5001: "QUEUED", 5002: "QUEUED"})


class RejectTests(ReceiptCase):
    """D-08: rejecting the per-job form closes that nomination; only a newer comment asks again."""

    def reject(self, comment_id, *, ago=0, issue=ISSUE):
        approval = self.operator_approval("reject-intake", issue=issue, comment_id=comment_id)
        self.job_at(-ago, "reject-intake", approval)
        self.assertFalse(approval.exists())

    def test_reject_intake_closes_the_entry_and_only_a_newer_comment_queues(self):
        self.assertEqual(self.said(5001, 7200), "QUEUED")

        self.reject(5001, ago=3600)

        self.assertEqual(self.records(), {5001: "INVALID"})
        self.assertEqual(self.ok("intake-next"), "nothing queued\n")
        self.assertEqual([(event["stage"], event["subject"]) for event in self.events("reject-intake")],
                         [("started", "5001"), ("done", "5001")])
        self.assertEqual(self.said(5002, 4000), "IGNORED_DUPLICATE")
        self.assertEqual(self.said(5003, 60), "QUEUED")
        self.assert_no_write()

    def test_reject_intake_refuses_a_comment_that_is_not_waiting(self):
        self.assertEqual(self.said(5001, 600), "QUEUED")
        for text, values in (("is not queued", {"issue": ISSUE, "comment_id": 999}),
                             ("is not queued", {"issue": 8, "comment_id": 5001}),
                             ("names no issue and comment", {"issue": ISSUE, "comment_id": "5001"}),
                             ("names another repository",
                              {"issue": ISSUE, "comment_id": 5001, "repository": "example/other"}),
                             ("approval invalid", {"issue": ISSUE, "comment_id": 5001, "extra": 1})):
            with self.subTest(text=text, values=values):
                approval = self.operator_approval("reject-intake", **values)
                self.refused(text, "reject-intake", approval)
                self.assertTrue(approval.exists())
                self.assertEqual(self.records(), {5001: "QUEUED"})

    def test_reject_intake_closes_a_resume_candidate(self):
        self.admitted()
        _nomination_store.configure_gate(self.store())
        self.addCleanup(_nomination_store.reset_gate)
        authority = NominationAuthority(self.store(), None, None, None)
        job = self.job_json(JOB_ID)
        authority.pause(job, "nomination edited", revision=authority.load(job)["revision"])
        write_owner(self.state / "intake" / f"p-{JOB_ID}.json", {"version": 1, "paused_at": self.now - 3600})
        self.assertEqual(self.said(5002, 1800), "resume candidate")

        self.reject(5002, ago=900)

        self.assertEqual(self.records(), {5001: "ADMITTED", 5002: "IGNORED_DUPLICATE"})
        self.assertLess(self.note(f"i-{ISSUE}.json")["rejected_at"], self.now - 800)
        self.assertEqual(self.said(5003, 1200), "IGNORED_DUPLICATE")
        self.assertEqual(self.said(5004, 60), "resume candidate")

    def test_every_block_but_a_full_queue_can_be_closed(self):
        issue = {"title": "Add a number", "body": "An offline fixture."}
        self.set_gh(issues={str(ISSUE): issue, "8": issue})
        self.assertEqual(self.said(5001, 600), "QUEUED")
        self.assertEqual(self.said(5002, 60, issue=8), "QUEUED")
        for reason, changed in (("issue is not open", {**issue, "state": "CLOSED"}),
                                ("issue needs a nonempty title and body", {**issue, "body": " "})):
            with self.subTest(reason):
                self.set_gh(issues={str(ISSUE): changed, "8": issue})
                result = self.job("intake-next")
                self.assertEqual((json.loads(result.stdout)["blocked"], result.returncode), (reason, 0))
                self.assertIn("reject-intake", result.stderr)

        self.reject(5001)

        offer = self.offer()
        self.assertEqual((offer["comment_id"], offer["blocked"]), (5002, None))


class ReopenTests(ReceiptCase):
    """D-11: a finished job without the marker allows a new job only when the approval names it."""

    OLD = "001-old-job"

    def put_job(self, job_id, *, issue=ISSUE, stage="merged", **fields):
        folder = self.jobs / job_id
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({
            "id": job_id, "issue": issue, "stage": stage, "ended": timestamp(self.now - 3600), **fields}))

    def setUp(self):
        super().setUp()
        self.put_job(self.OLD)
        self.assertEqual(self.said(5001, 60), "QUEUED")

    def test_admit_naming_the_finished_job_creates_a_new_job(self):
        offer = self.offer()
        self.assertEqual((offer["target_job"], offer["blocked"]),
                         (NEXT_ID, f"finished job {self.OLD} must be named as reopen_job"))

        self.assertEqual(self.ok("admit", self.approval(offer, reopen_job=self.OLD)), f"{NEXT_ID}\n")

        job = self.job_json(NEXT_ID)
        self.assertEqual((job["request"]["reopened_job"], job["branch"]), (self.OLD, f"factory/{NEXT_ID}"))
        self.assertNotIn("nomination", self.job_json(self.OLD))  # no marker is made for the old job

    def test_admit_without_naming_it_consumes_the_comment(self):
        self.refused("the comment is consumed", "admit", self.approval(self.offer()))

        self.assertEqual(self.records(), {5001: "IGNORED_DUPLICATE"})
        self.assertEqual(self.job_folders(), [self.OLD])

    def test_reopen_job_must_name_a_finished_unmarked_job_of_the_issue(self):
        offer = self.offer()
        self.put_job("002-other-issue", issue=8)
        self.put_job("003-active", stage="build")
        self.put_job("004-marked", nomination={"key": f"{REPOSITORY_ID}:{ISSUE}:4000", "digest": "0" * 64})
        for name in ("002-other-issue", "003-active", "004-marked", "099-none", 1):
            with self.subTest(name):
                approval = self.approval(offer, target_job="005-add-a-number", reopen_job=name)
                self.refused("cannot reopen a finished job", "admit", approval)
                self.assertTrue(approval.exists())
                self.assertEqual(self.records(), {5001: "QUEUED"})

    def test_a_job_another_checkout_holds_for_the_issue_is_counted(self):
        record = self.record(5001)
        bound = {**record["nomination"], "comment_id": 4000}
        write_owner(self.state / "nominations" / f"n-{REPOSITORY_ID}-{ISSUE}-4000.json", {
            **record, "key": f"{REPOSITORY_ID}:{ISSUE}:4000", "comment_id": 4000, "nomination": bound,
            "digest": bound_digest(bound), "disposition": "ADMITTED", "job_id": "009-elsewhere"})

        offer = self.offer()

        self.assertIn("009-elsewhere", offer["blocked"])
        self.refused("the comment is consumed", "admit", self.approval(offer, reopen_job=self.OLD))
        self.assertEqual(self.records()[5001], "IGNORED_DUPLICATE")
        self.assertEqual(self.job_folders(), [self.OLD])


class TerminalMarkingTests(ReceiptCase):
    def test_a_job_id_used_for_two_issues_is_marked_for_the_named_issue_only(self):
        for comment_id, issue in ((5001, ISSUE), (5002, 8)):
            write_owner(self.state / "nominations" / f"n-{REPOSITORY_ID}-{issue}-{comment_id}.json", {
                **self.bound_record(comment_id, issue), "disposition": "ADMITTED", "job_id": JOB_ID})
        store = self.store()
        with open(self.root / "factory" / ".creation.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(store.mark_job_terminal(JOB_ID, creation_lock=lock, issue=8, unknown=True), 1)
        self.assertEqual(self.records(), {5001: "ADMITTED", 5002: "abandoned-unknown"})
        self.assertIsNone(self.record(5001)["terminal_at"])

    def bound_record(self, comment_id, issue):
        bound = {"repository_id": REPOSITORY_ID, "issue": issue, "comment_id": comment_id, "author_id": 7001,
                 "body": "/factory run", "event_type": "issue_comment", "created_at": self.now,
                 "eligibility": [["role", "write"]]}
        return {"version": 1, "key": f"{REPOSITORY_ID}:{issue}:{comment_id}", "repository_id": REPOSITORY_ID,
                "issue": issue, "comment_id": comment_id, "created_at": self.now, "disposition": "QUEUED",
                "job_id": None, "digest": bound_digest(bound), "seq": comment_id, "terminal_at": None,
                "tombstone": False, "nomination": bound, "recorded_at": self.now}


if __name__ == "__main__":
    unittest.main()
