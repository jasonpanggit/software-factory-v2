"""Plan 12-02: a queued comment to an admitted marked job under one per-job approval.

Offline: a temporary activated checkout and HOME, a fake `gh`, and the checkout's real `job` as a subprocess.
"""

import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import unittest

from intake_fixtures import (AUTHOR_ID, DROP, ISSUE, LOGIN, RECORD_NAME, REPOSITORY, REPOSITORY_ID, WITNESS_NAME,
                             IntakeCase, signed, write_owner)

from _nominated_runner import controller_command, intake_context
from _nomination_provenance import Nomination
from _proof import evidence_digest

JOB_ID = "001-add-a-number"
TITLE, BODY = "Add a number", "An offline fixture."
COMMENT_URL = f"https://github.com/{REPOSITORY}/issues/{ISSUE}#issuecomment-5001"


class AdmissionCase(IntakeCase):
    """An activated account with comment 5001 queued."""

    def setUp(self):
        super().setUp()
        self.activate()
        self.comments(self.comment(5001))
        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: QUEUED\n")

    def interrupted(self, approval, mode, name, document=""):
        return subprocess.run(
            [sys.executable, "-B", "-c", INTERRUPT, str(self.root / "factory" / "bin" / "job"), mode, name,
             document, str(approval)], cwd=self.root, capture_output=True, text=True, check=False, timeout=120)

    def crash(self, name, document=""):
        """Admit comment 5001 and crash at `name`."""
        approval = self.approval(self.offer())
        result = self.interrupted(approval, "crash", name, document)
        self.assertEqual(result.returncode, 86, result.stdout + result.stderr)
        self.assertFalse(approval.exists())
        self.assertEqual(self.records(), {5001: "admitted-unpublished"})
        self.assertEqual(self.record(5001)["job_id"], JOB_ID)


class AdmissionTracerTests(AdmissionCase):
    def test_one_comment_and_one_approval_give_one_marked_job(self):
        offer = self.offer()
        self.assertEqual({key: value for key, value in offer.items() if key != "model_policy"}, {
            "comment_id": 5001, "issue": ISSUE, "requester_id": AUTHOR_ID, "requester_login": LOGIN,
            "comment_url": COMMENT_URL, "title": TITLE, "body": BODY,
            "issue_digest": evidence_digest({"title": TITLE, "body": BODY}), "target_job": JOB_ID,
            "slot_free": True, "blocked": None})
        self.assertIsInstance(offer["model_policy"], dict)
        self.assertEqual(self.records(), {5001: "QUEUED"})  # offering consumes nothing
        approval = self.approval(offer)

        self.assertEqual(self.ok("admit", approval), f"{JOB_ID}\n")

        job = self.job_json(JOB_ID)
        record = self.record(5001)
        self.assertEqual((record["disposition"], record["job_id"]), ("ADMITTED", JOB_ID))
        self.assertEqual(job["nomination"], {"key": record["key"], "digest": record["digest"]})
        self.assertEqual((job["pipeline"], job["stage"], job["issue"], job["model_policy"]),
                         ("nominated", "intake", ISSUE, offer["model_policy"]))
        self.assertNotIn("admission", job)
        intake = {"decision": "ACCEPT", "risk": "low", "surfaces": [], "source": "maintainer",
                  "reference": "form-admit-1"}
        self.assertEqual(job["intake"], intake)
        self.assertEqual(job["request"], {
            "issue": ISSUE, "comment_id": 5001, "comment_url": COMMENT_URL, "requester_id": AUTHOR_ID,
            "requester_login": LOGIN, "form_reference": "form-admit-1", "merge_authorized": False,
            "reopened_job": None})
        note = self.note("c-5001.json")
        self.assertEqual((note["form_reference"], note["merge_authorized"]), ("form-admit-1", False))
        owner = self.note(f"j-{JOB_ID}.json")
        self.assertGreaterEqual(owner.pop("admitted_at"), self.now)
        self.assertEqual(owner, {"version": 1, "job": JOB_ID, "issue": ISSUE,
                                 "key": f"{REPOSITORY_ID}:{ISSUE}:5001", "checkout": str(self.root)})
        folder = self.jobs / JOB_ID
        self.assertTrue((folder / "intake.md").read_text().startswith(
            "DECISION: ACCEPT\nRISK: low\nSURFACES: \n"))
        self.assertIn(BODY, (folder / "issue.md").read_text())
        self.assertEqual(sorted(path.name for path in self.jobs.iterdir()),
                         [".intake-active.json", JOB_ID, "intake-status.json"])  # no staging left
        self.assertFalse(approval.exists())  # single use
        self.assert_no_write()

        # The job reads as any other: queue, summary and a sync that keeps the maintainer's acceptance.
        self.ok("queue")
        self.ok("sync", JOB_ID)
        self.assertEqual(self.job_json(JOB_ID)["intake"], intake)
        self.assertEqual(self.ok("intake-next"), "nothing queued\n")


class AdmissionRefusalTests(AdmissionCase):
    """Every refusal leaves no job folder; one decided before admission also leaves the approval and the
    queued record as they were."""

    def assert_nothing_admitted(self, approval, text, records=None):
        self.refused(text, "admit", approval)
        self.assertEqual(self.job_folders(), [])
        self.assertEqual(self.records(), records or {5001: "QUEUED"})
        self.assertTrue(approval.exists())
        self.assertIsNone(self.note("c-5001.json")["form_reference"])
        self.assert_no_write()

    def test_each_mismatched_approval_field_refuses_and_consumes_nothing(self):
        offer = self.offer()
        good = {"decision": "ACCEPT", "reference": "form-admit-1", "risk": "low", "surfaces": []}
        cases = [
            ({"repository_id": 1}, "names another repository"),
            ({"repository": "example/other"}, "names another repository"),
            ({"issue": 8}, "one queued nomination"),
            ({"issue": "7"}, "names no issue and comment"),
            ({"comment_id": 999}, "comment 999 is not queued"),
            ({"comment_id": "5001"}, "names no issue and comment"),
            ({"target_job": "002-add-a-number"}, "nominated job identity changed"),
            ({"target_job": None}, "intake acceptance is required"),
            ({"issue_digest": "0" * 64}, "nominated issue binding changed"),
            ({"issue_digest": None}, "nominated issue binding changed"),
            ({"model_policy": {}}, "factory model policy changed"),
            ({"model_policy": None}, "factory model policy changed"),
            ({"intake_acceptance": None}, "intake acceptance is required"),
            ({"intake_acceptance": {**good, "decision": "REJECT"}}, "intake acceptance is required"),
            ({"intake_acceptance": {**good, "risk": "none"}}, "intake acceptance is required"),
            ({"intake_acceptance": {**good, "surfaces": ["ux"]}}, "intake acceptance is required"),
            ({"intake_acceptance": {**good, "surfaces": ["ui", "security"]}}, "intake acceptance is required"),
            ({"intake_acceptance": {**good, "reference": ""}}, "intake acceptance is required"),
            ({"intake_acceptance": {**good, "extra": 1}}, "intake acceptance is required"),
            ({"reopen_job": "001-add-a-number"}, "cannot reopen a finished job"),
            ({"merge_authorized": True}, "does not equal auto_merge"),
            ({"merge_authorized": 0}, "does not equal auto_merge"),
            ({"approved": False}, "approval invalid"),
            ({"reason": " "}, "approval invalid"),
            ({"unexpected": 1}, "approval invalid"),
            ({"reopen_job": DROP}, "approval invalid"),
        ]
        for changes, text in cases:
            with self.subTest(**{key: value if value is not DROP else "left out" for key, value in changes.items()}):
                self.assert_nothing_admitted(self.approval(offer, **changes), text)

    def test_an_approval_others_can_read_or_inside_the_checkout_refuses(self):
        offer = self.offer()
        approval = self.approval(offer)
        approval.chmod(0o644)
        self.assert_nothing_admitted(approval, "approval invalid")
        inside = self.root / "factory" / "approval.json"
        write_owner(inside, self.approval(offer).read_text())
        self.assert_nothing_admitted(inside, "approval invalid")

    def test_an_approval_of_another_action_refuses(self):
        offer = self.offer()
        for action in ("allow-new", "state-reset", "reject-intake"):
            with self.subTest(action=action):
                self.assert_nothing_admitted(self.approval(offer, action=action), "approval invalid")

    def test_a_reused_approval_file_refuses(self):
        approval = self.approval(self.offer())
        copy = approval.read_text()
        self.assertEqual(self.ok("admit", approval), f"{JOB_ID}\n")

        self.refused("approval invalid", "admit", approval)
        write_owner(approval, copy)  # the same answer again: its comment is no longer queued
        self.refused("comment 5001 is not queued", "admit", approval)
        self.assertEqual(self.job_folders(), [JOB_ID])

    def test_a_stale_issue_digest_refuses(self):
        approval = self.approval(self.offer())
        self.set_gh(issues={str(ISSUE): {"title": TITLE, "body": "Another body."}})
        self.assert_nothing_admitted(approval, "nominated issue binding changed")

    def test_a_wrong_predicted_job_id_refuses(self):
        offer = self.offer()
        (self.jobs / ".intake-stage-earlier").mkdir(parents=True)  # no number: it reserves nothing
        write_owner(self.state / "intake" / "j-004-earlier-job.json", {})  # another checkout's admission does
        self.assert_nothing_admitted(self.approval(offer), "nominated job identity changed")
        self.assertEqual(self.offer()["target_job"], "005-add-a-number")

    def test_a_closed_issue_refuses(self):
        approval = self.approval(self.offer())
        self.set_gh(issues={str(ISSUE): {"title": TITLE, "body": BODY, "state": "CLOSED"}})
        self.assertEqual(self.offer()["blocked"], "issue is not open")
        self.assert_nothing_admitted(approval, "issue #7 is closed")

    def test_a_comment_edited_since_it_was_queued_refuses(self):
        approval = self.approval(self.offer())
        self.comments(self.comment(5001, updated=self.now))
        self.assert_nothing_admitted(approval, "edited or deleted", records={5001: "INVALID"})
        self.assertEqual(self.ok("intake-next"), "nothing queued\n")

    def test_an_author_removed_since_the_comment_was_queued_refuses(self):
        approval = self.approval(self.offer())
        write_owner(self.allowlist, {"version": 1, "users": []})
        self.assert_nothing_admitted(approval, "no longer eligible", records={5001: "INVALID"})

    def two_issues(self):
        """Comment 5002 on issue 8, queued after 5001."""
        issue = {"title": TITLE, "body": BODY}
        self.set_gh(issues={str(ISSUE): issue, "8": issue},
                    comments={str(ISSUE): [self.comment(5001)], "8": [self.comment(5002)]})
        self.assertEqual(self.ok("intake", 8), "comment 5002: QUEUED\n")

    def test_a_newer_comment_is_never_admitted_ahead_of_an_older_one(self):
        self.two_issues()
        offer = self.offer()
        self.assertEqual(offer["comment_id"], 5001)
        approval = self.approval(offer, issue=8, comment_id=5002)
        self.assert_nothing_admitted(approval, "not the oldest queued", records={5001: "QUEUED", 5002: "QUEUED"})

    def test_no_free_slot_keeps_the_record_queued_and_the_approval(self):
        self.two_issues()
        self.ok("admit", self.approval(self.offer()))
        offer = self.offer()
        self.assertEqual((offer["comment_id"], offer["target_job"], offer["slot_free"], offer["blocked"]),
                         (5002, "002-add-a-number", False, "no free slot"))
        approval = self.approval(offer)

        self.refused("concurrency 1 reached", "admit", approval)

        self.assertTrue(approval.exists())
        self.assertEqual(self.records(), {5001: "ADMITTED", 5002: "QUEUED"})
        self.assertEqual(self.job_folders(), [JOB_ID])

    def test_an_unactivated_account_refuses_intake_next_and_admit(self):
        approval = self.approval(self.offer())
        unactivated = json.loads((self.home / RECORD_NAME).read_text())
        for key in ("digest", "activated_at"):
            unactivated.pop(key)
        write_owner(self.home / RECORD_NAME, signed({**unactivated, "version": 1}))
        (self.home / WITNESS_NAME).unlink()
        self.refused("inactive", "intake-next")
        self.assert_nothing_admitted(approval, "inactive")


class SessionKeywordTests(AdmissionCase):
    """INTAKE-02: the session keyword alone creates nothing; its checks run inside cmd_create."""

    def setUp(self):
        super().setUp()
        self.approved = self.approval(self.offer())
        bound = self.record(5001)["nomination"]
        self.nomination = Nomination(**{**bound, "eligibility": tuple(map(tuple, bound["eligibility"]))})

    def create(self, text, **arguments):
        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))
        try:
            with self.assertRaisesRegex(namespace["main"].__globals__["Refused"], text):
                namespace["cmd_create"](str(ISSUE), nominated=True, session=self.approved, **arguments)
        finally:
            namespace["close_intake_locks"]()
        self.assertEqual(self.job_folders(), [])
        self.assertEqual(self.records(), {5001: "QUEUED"})
        self.assertTrue(self.approved.exists())

    def test_session_admission_outside_an_activated_command_refuses(self):
        self.create("intake is inactive", nomination=self.nomination)
        self.create("one queued nomination")

    def test_session_admission_without_the_queue_pass_refuses(self):
        with controller_command(self.root, command="admit", environment=os.environ) as lease, \
                intake_context(self.root, lease):
            self.create("needs the queue pass", nomination=self.nomination)


# Runs `job admit` with one write patched. "crash" ends the process there, as a crash does: no cleanup of the
# command runs. "fail" makes that write raise, as a full disk would.
INTERRUPT = r"""
import os, runpy, sys
script, mode, name, document, approval = sys.argv[1:]
sys.path.insert(0, os.path.dirname(script))
values = runpy.run_path(script)["main"].__globals__
real = values[name]


def interrupt(*args, **kwargs):
    if name == "write_private" and args[1] != document:
        return real(*args, **kwargs)
    if mode == "fail":
        raise OSError("fabricated write failure")
    if name != "nomination_published":  # that one crashes before the record is published
        real(*args, **kwargs)
    os._exit(86)


values[name] = interrupt
values["main"](["admit", approval])
"""


class InterruptedAdmissionTests(AdmissionCase):
    def staged(self):
        return sorted(path.name for folder in self.jobs.glob(".intake-stage-*") for path in folder.iterdir())

    def assert_closed_unpublished(self):
        """The next intake settles it; nothing is half bound, and a new comment gets a new number."""
        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: IGNORED_DUPLICATE\n")
        self.assertEqual(self.records(), {5001: "closed-unpublished"})
        self.assertEqual(self.job_folders(), [])
        self.assertFalse((self.jobs / JOB_ID).exists())
        self.ok("queue")
        self.comments(self.comment(5001), self.comment(5003))
        self.assertIn("comment 5003: QUEUED\n", self.ok("intake", ISSUE))
        offer = self.offer()
        self.assertEqual(offer["target_job"], "002-add-a-number")
        self.assertEqual(self.ok("admit", self.approval(offer)), "002-add-a-number\n")

    def test_crash_after_bind(self):
        self.crash("nomination_bind")
        self.assertEqual(self.staged(), [])
        self.assert_closed_unpublished()

    def test_crash_with_issue_md_staged(self):
        self.crash("write_private", "issue.md")
        self.assertEqual(self.staged(), ["issue.md"])
        self.assert_closed_unpublished()

    def test_crash_with_job_json_staged(self):
        self.crash("write_private", "job.json")
        self.assertEqual(self.staged(), ["intake.md", "issue.md", "job.json"])
        self.assert_closed_unpublished()

    def test_crash_after_the_rename_and_before_the_record_is_published(self):
        self.crash("nomination_published")
        self.assertEqual(self.job_folders(), [JOB_ID])
        self.assertEqual(self.job_json(JOB_ID)["request"]["form_reference"], "form-admit-1")
        self.assertEqual(self.note("c-5001.json")["form_reference"], "form-admit-1")

        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: IGNORED_DUPLICATE\n")

        self.assertEqual(self.records(), {5001: "ADMITTED"})
        self.ok("queue")

    def test_a_write_that_fails_after_the_gate_closes_the_record(self):
        """O-20: an admission refused after the store admitted the comment leaves no bound record behind."""
        for comment_id, document, target in ((5001, "issue.md", JOB_ID), (5002, "job.json", "002-add-a-number")):
            with self.subTest(document=document):
                if comment_id != 5001:
                    self.comments(self.comment(comment_id))
                    self.ok("intake", ISSUE)
                offer = self.offer()
                self.assertEqual(offer["target_job"], target)

                result = self.interrupted(self.approval(offer), "fail", "write_private", document)

                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("cannot persist the admission", result.stderr)
                self.assertEqual(self.records()[comment_id], "closed-unpublished")
                self.assertEqual(self.job_folders(), [])


class TwoCheckoutTests(AdmissionCase):
    """INTAKE-03: only the checkout that admitted a job can say that it has none."""

    def setUp(self):
        super().setUp()
        self.other = self.tools / "checkout-b"
        shutil.copytree(self.root, self.other)  # the same code and origin, before any job
        self.away = self.tools / "checkout-a-away"

    # ---- moving the claim with the operator commands ------------------------

    def operator_approval(self, action, **values):
        path = self.tools / f"{action}.json"
        write_owner(path, {"approved": True, "action": action, "repository_id": REPOSITORY_ID,
                           "repository": REPOSITORY, "reason": "Move the offline claim.", **values})
        return path

    def adopt(self, output):
        os.environ["FACTORY_CONTROLLER"] = re.search(r"FACTORY_CONTROLLER=(\S+)", output)[1]

    def release_to_other(self):
        self.ok("controller-release")
        self.adopt(self.ok("controller-claim", root=self.other))

    def takeover(self):
        status = self.ok("controller-status", root=self.other)
        holder = json.loads(re.search(r"^replaces: (.*)$", status, re.MULTILINE)[1])
        return self.operator_approval("controller-takeover", replaces=holder, checkout=str(self.root),
                                      old_session_stopped=True)

    def take_over_while_gone(self):
        """A claim leaves a checkout with unfinished work only while that checkout is gone."""
        self.root.rename(self.away)
        override = self.operator_approval("claim-override", checkout=str(self.root))
        self.adopt(self.ok("controller-takeover", self.takeover(), override, root=self.other))

    def intake_in_other(self):
        result = self.job("intake", ISSUE, root=self.other)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def assert_held(self, recorded):
        result = self.intake_in_other()
        self.assertEqual(self.records()[5001], "admitted-unpublished")
        for text in (JOB_ID, recorded, f"job abandon {JOB_ID}"):
            self.assertIn(text, result.stderr)
        offered = self.job("intake-next", root=self.other)
        self.assertEqual((offered.returncode, offered.stdout), (0, "nothing queued\n"), offered.stderr)
        self.assertIn(f"job abandon {JOB_ID}", offered.stderr)

    # ---- the behaviours ------------------------------------------------------

    def test_another_checkout_marks_a_published_job_admitted(self):
        self.crash("nomination_published")
        refused = self.job("controller-takeover", self.takeover(), root=self.other)
        self.assertIn("has unfinished or unconfirmed work", refused.stderr)
        self.take_over_while_gone()
        self.assert_held(str(self.root))
        self.away.rename(self.root)

        result = self.intake_in_other()

        self.assertEqual(result.stderr, "")
        record = self.record(5001)
        self.assertEqual((record["disposition"], record["job_id"]), ("ADMITTED", JOB_ID))
        self.assertEqual(self.job_json(JOB_ID)["nomination"]["key"], record["key"])
        self.assertFalse((self.other / "factory" / "jobs" / JOB_ID).exists())

    def test_an_unknown_owner_leaves_the_record_and_refuses_a_second_job(self):
        self.crash("nomination_published")
        self.take_over_while_gone()
        self.assert_held(str(self.root))  # renamed away
        self.comments(self.comment(5001), self.comment(5002))
        self.assertIn("comment 5002: IGNORED_DUPLICATE\n", self.intake_in_other().stdout)
        self.away.rename(self.root)
        jobs, note = self.jobs, self.state / "intake" / f"j-{JOB_ID}.json"
        owner = json.loads(note.read_text())

        with self.subTest("the owning checkout has no jobs directory"):
            jobs.rename(self.away)
            self.assert_held(str(self.root))
            self.away.rename(jobs)
        for name, value in (("another key", {**owner, "key": f"{REPOSITORY_ID}:{ISSUE}:4999"}),
                            ("another issue", {**owner, "issue": 8}),
                            ("another job", {**owner, "job": "002-add-a-number"})):
            with self.subTest("the owner note names " + name):
                write_owner(note, value)
                self.assert_held(str(self.root))
        with self.subTest("the owner note is missing"):
            note.unlink()
            self.assert_held("no readable owner note")

        write_owner(note, owner)
        self.intake_in_other()
        self.assertEqual(self.records(), {5001: "ADMITTED", 5002: "IGNORED_DUPLICATE"})

    def test_another_checkout_closes_an_admission_that_published_no_job(self):
        self.crash("nomination_bind")
        self.release_to_other()

        result = self.intake_in_other()

        self.assertEqual(result.stderr, "")
        self.assertEqual(self.records(), {5001: "closed-unpublished"})


if __name__ == "__main__":
    unittest.main()
