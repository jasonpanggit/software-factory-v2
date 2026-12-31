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

from intake_fixtures import ISSUE, REPOSITORY_ID, IntakeCase, write_owner
from test_intake_admission import INTERRUPT

import _nomination_store
from _nomination_authority import NominationAuthority
from _nomination_provenance import bound_digest

JOB_ID, NEXT_ID = "001-add-a-number", "002-add-a-number"
DAY = 86400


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
        self.finish(JOB_ID, ago=3600)  # saved without settling the store record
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


class GoneCheckoutTests(ReceiptCase):
    """INTAKE-04 and OPER-02: a job whose admitting checkout is gone has an approved, logged way out."""

    def setUp(self):
        super().setUp()
        self.other = self.tools / "checkout-b"
        shutil.copytree(self.root, self.other)  # the same code and origin, before any job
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

    def events(self):
        return [json.loads(path.read_text()) for path in sorted((self.state / "events").iterdir())]

    def assert_abandoned_unknown(self):
        """Abandon from B records UNKNOWN; after allow-new a newer comment admits a new job there."""
        output = self.abandon(ago=3600, root=self.other)

        self.assertIn(f"{JOB_ID}: abandoned; its job record is missing here", output)
        record = self.record(5001)
        self.assertEqual((record["disposition"], record["job_id"]), ("abandoned-unknown", JOB_ID))
        self.assertIsNotNone(record["terminal_at"])
        [started] = [event for event in self.events()
                     if event.get("action") == "abandon" and event["stage"] == "started"]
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
