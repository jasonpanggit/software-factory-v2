"""Plan 12-02: a queued comment to an admitted marked job under one per-job approval.

Offline: a temporary activated checkout and HOME, a fake `gh`, and the checkout's real `job` as a subprocess.
"""

import unittest

from intake_fixtures import AUTHOR_ID, ISSUE, LOGIN, REPOSITORY, REPOSITORY_ID, IntakeCase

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
        self.assertEqual(sorted(path.name for path in self.jobs.iterdir()), [JOB_ID])  # no staging left
        self.assertFalse(approval.exists())  # single use
        self.assert_no_write()

        # The job reads as any other: queue, summary and a sync that keeps the maintainer's acceptance.
        self.ok("queue")
        self.ok("sync", JOB_ID)
        self.assertEqual(self.job_json(JOB_ID)["intake"], intake)
        self.assertEqual(self.ok("intake-next"), "nothing queued\n")


if __name__ == "__main__":
    unittest.main()
