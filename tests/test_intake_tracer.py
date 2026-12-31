"""Plan 12-01: one `/factory run` comment to one QUEUED record on an activated temporary account.

Offline: a temporary checkout and HOME, a fake `gh`, and the checkout's real `job` as a subprocess.
"""

import json
import unittest

from intake_fixtures import AUTHOR_ID, ISSUE, LOGIN, REPOSITORY, REPOSITORY_ID, IntakeCase


class IntakeTracerTests(IntakeCase):
    def test_unactivated_home_refuses_intake_and_creates_nothing(self):
        self.comments(self.comment(5001))
        self.refused("inactive", "intake", ISSUE)
        self.assertFalse((self.state / "nominations").exists())
        self.assertFalse((self.state / "intake").exists())
        self.assertEqual(self.gh_calls(), [])

    def test_one_comment_becomes_one_queued_record(self):
        self.activate()
        self.comments(self.comment(5000, body="Looks good."), self.comment(5001))

        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: QUEUED\n")

        [record] = self.store().queued()
        self.assertEqual((record["key"], record["nomination"]["author_id"], record["job_id"]),
                         (f"{REPOSITORY_ID}:{ISSUE}:5001", AUTHOR_ID, None))
        self.assertEqual(self.records(), {5001: "QUEUED"})
        note = self.state / "intake" / "c-5001.json"
        self.assertEqual((note.stat().st_mode & 0o777, note.parent.stat().st_mode & 0o777), (0o600, 0o700))
        found = json.loads(note.read_text())
        self.assertGreaterEqual(found.pop("received_at"), self.now)
        self.assertEqual(found, {
            "version": 1, "key": record["key"], "issue": ISSUE,
            "comment_url": f"https://github.com/{REPOSITORY}/issues/{ISSUE}#issuecomment-5001",
            "author_id": AUTHOR_ID, "login": LOGIN, "form_reference": None, "merge_authorized": None})
        # The listed comment is only a pointer: it is fetched again before the record.
        self.assertIn(f"repos/{REPOSITORY}/issues/comments/5001", [call[-1] for call in self.gh_calls()])
        self.assert_no_write()
        self.assertEqual(list(self.jobs.glob("*")), [])

    def test_second_intake_of_the_same_comment_creates_nothing(self):
        self.activate()
        self.comments(self.comment(5001))
        self.ok("intake", ISSUE)
        before = self.store().entries()

        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: IGNORED_DUPLICATE\n")

        self.assertEqual(self.store().entries(), before)
        self.assertEqual(self.audit(), [])
        self.assert_no_write()


if __name__ == "__main__":
    unittest.main()
