"""Plan 12-08: a paused marked job gets its way back: a fresh comment, one approval, confirmed outcomes, and it
continues from the last confirmed step without replaying anything (D-10, D-12, INTAKE-07).

Offline: fake `gh`, `copilot` and `git remote get-url`, temporary checkout and HOME, and a local bare repository
as origin. Every command is the checkout's real `job`, `gate` or `dispatch`.
"""

import json
import subprocess
import sys
import unittest

from intake_fixtures import AT, ISSUE, LOGIN, REPOSITORY, timestamp, write_owner
from test_intake_finish import FinishCase

RESUMED = "form-resume-1"
EDITED = "comment edited or deleted"
SECOND_AUTHOR = 7002


class ResumeCase(FinishCase):
    """One admitted job. Pauses are made 900 seconds ago, so that a comment posted now is newer than the pause by
    more than the skew margin."""

    def refused_at(self, offset, text, *args):
        """`job` as if run `offset` seconds from now; it must refuse with `text`."""
        result = subprocess.run(
            [sys.executable, "-B", "-c", AT, str(self.root / "factory" / "bin" / "job"), str(offset),
             *map(str, args)],
            cwd=self.root, capture_output=True, text=True, check=False, timeout=120, stdin=subprocess.DEVNULL)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def to_candidate(self):
        self.to_build()
        self.build()
        self.checked()
        self.ok("candidate", self.job_id)

    def pause_after_the_push(self):
        """The comment is edited between the push and the pull request's checkpoint."""
        self.set_gh(mutations=[{"after": f"/issues/comments/{self.COMMENT}", "issue": str(ISSUE),
                                "delete": [self.COMMENT],
                                "append": [self.comment(self.COMMENT, updated=self.now)]}])
        self.refused_at(-900, "effect checkpoint refused: nomination edited", "publish", self.job_id,
                        self.publish_approval())
        self.assertEqual(self.paused(), (True, "nomination edited"))

    def post(self, comment_id=501, **fields):
        """The job's first comment, edited, and one new comment."""
        self.comments(self.comment(self.COMMENT, updated=self.now), self.comment(comment_id, **fields))

    def resume_approval(self, comment_id=501, **changes):
        return self.operator_approval("resume", **{
            "job": self.job_id, "issue": ISSUE, "comment_id": comment_id, "pause_reason": EDITED,
            "form_reference": RESUMED, "merge_authorized": False, **changes})

    def resume(self, comment_id=501, **changes):
        return self.ok("resume", self.job_id, self.resume_approval(comment_id, **changes))

    def publish_resumed(self):
        self.ok("publish", self.job_id, self.publish_approval(form_reference=RESUMED))

    def version_reasons(self):
        return [entry["reason"] for entry in self.note(f"v-{self.job_id}.json")["entries"]]

    def publication(self):
        candidate = self.record_now()["candidate"]
        return candidate["publication"], candidate.get("push_confirmed")

    def sent(self):
        """(pushes that reached origin, pull requests created)."""
        return len(self.pushes()), len(self.created_prs())


class ResumeTracerTests(ResumeCase):
    def setUp(self):
        super().setUp()
        self.to_candidate()
        self.pause_after_the_push()

    def test_a_job_paused_after_its_push_resumes_and_creates_the_pr_without_a_second_push(self):
        self.assertEqual((self.publication(), self.sent()), (("push-started", True), (1, 0)))
        self.post()

        result = self.job("intake", ISSUE)

        self.assertIn("comment 501: resume candidate\n", result.stdout, result.stderr)
        self.assertIn(f"{self.job_id} is paused: {EDITED}", result.stderr)
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED"})

        output = self.resume()

        self.assertIn(f"{self.job_id}: resumed under comment 501", output)
        self.assertEqual((self.paused(), self.sent()), ((False, None), (1, 0)))
        [entry] = self.record_now()["resumes"]
        self.assertEqual((entry["comment_id"], entry["login"], entry["form_reference"]), (501, LOGIN, RESUMED))
        self.assertIn("#issuecomment-501", entry["comment_url"])
        note = self.note("c-501.json")
        self.assertEqual((note["form_reference"], note["merge_authorized"]), (RESUMED, False))
        self.assertEqual(self.version_reasons(), ["admission", "resume"])
        self.assertFalse((self.state / "intake" / f"p-{self.job_id}.json").exists())
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED", 501: "RESUME"})
        self.refused("does not carry the reference", "publish", self.job_id, self.publish_approval())

        self.publish_resumed()

        self.assertEqual((self.publication()[0], self.record_now()["pr"], self.sent()), ("confirmed", 1, (1, 1)))
        self.assertEqual(self.effects(), [("pr_create", "confirmed"), ("push", "confirmed")])

    def test_another_allowed_author_can_resume_and_is_checked_by_their_own_login(self):
        write_owner(self.allowlist, {"version": 1, "users": [7001, SECOND_AUTHOR]})
        self.set_gh(people={**self.gh_state()["people"], "second": {"id": SECOND_AUTHOR, "role": "write"}})
        self.post(author_id=SECOND_AUTHOR, login="second")
        self.resume()
        self.publish_resumed()
        self.assertEqual((self.publication()[0], self.sent()), ("confirmed", (1, 1)))

    def test_intake_takes_no_slot_and_writes_no_record_also_behind_an_older_queued_nomination(self):
        self.set_gh(issues={**self.gh_state()["issues"], "8": {"title": "Next", "body": "Another fixture."}},
                    comments={**self.gh_state()["comments"], "8": [self.comment(800, age=120)]})
        self.ok("intake", 8)
        self.set_gh(comments={**self.gh_state()["comments"], str(ISSUE): [
            self.comment(self.COMMENT, updated=self.now), self.comment(501)]})

        self.assertIn("comment 501: resume candidate\n", self.ok("intake", ISSUE))

        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED", 800: "QUEUED"})
        self.resume()
        self.assertIs(self.offer()["slot_free"], False)

    def test_restored_permission_and_comment_alone_resume_nothing(self):
        self.comments(self.comment(self.COMMENT))
        self.assertNotIn("resume candidate", self.ok("intake", ISSUE))
        self.assertEqual(self.paused(), (True, "nomination edited"))
        self.refused("effect checkpoint refused: paused", "publish", self.job_id, self.publish_approval())
        self.assertEqual(self.sent(), (1, 0))

    def assert_not_resumed(self, text, approval):
        before = (self.record_now(), self.authority(), self.records(), self.version_reasons(), self.sent())
        self.refused(text, "resume", self.job_id, approval)
        self.assertEqual((self.record_now(), self.authority(), self.records(), self.version_reasons(), self.sent()),
                         before)

    def test_an_approval_that_does_not_fit_the_job_is_refused_and_kept(self):
        self.post()
        for label, text, changes in (
                ("another pause reason", "does not name the pause reason shown: comment edited or deleted",
                 {"pause_reason": "shared safety pause"}),
                ("another job", "names another job", {"job": "002-other"}),
                ("another issue", "names another issue", {"issue": 8}),
                ("merge_authorized", "merge_authorized does not equal auto_merge", {"merge_authorized": True}),
                ("the admission's reference", "a form reference of its own", {"form_reference": "form-admit-1"}),
                ("no reference", "a form reference of its own", {"form_reference": "not a reference"}),
                ("a consumed comment", "has already been used", {"comment_id": self.COMMENT}),
                ("a missing comment", "cannot be read", {"comment_id": 999})):
            with self.subTest(label):
                approval = self.resume_approval(**changes)
                self.assert_not_resumed(text, approval)
                self.assertTrue(approval.exists())

    def test_a_comment_that_is_stale_edited_or_unauthorized_is_refused(self):
        # The pause was 900 seconds ago and the skew margin is 300: a comment made 700 seconds ago is not newer.
        for label, text, fields, people in (
                ("stale", "not newer than the pause", {"age": 700}, "write"),
                ("edited", "edited", {"updated": self.now}, "write"),
                ("unauthorized", "not resumed", {}, "read")):
            with self.subTest(label):
                self.post(**fields)
                self.set_gh(people={LOGIN: {"id": 7001, "role": people}})
                self.assert_not_resumed(text if label != "unauthorized" else "resume refused",
                                        self.resume_approval())

    def test_an_active_shared_pause_refuses_the_resume(self):
        other = "002-ordinary"
        folder = self.jobs / other
        folder.mkdir()
        # An ordinary job whose recorded write GitHub contradicts: reconciling it reports a repository safety
        # failure, which pauses everything.
        (folder / "job.json").write_text(json.dumps({
            "id": other, "issue": 8, "title": "Ordinary", "pr": None, "pr_url": None, "stage": "intake", "round": 0,
            "issue_url": f"https://github.com/{REPOSITORY}/issues/8", "branch": f"factory/{other}",
            "worktree": str(self.root / ".worktrees" / other), "round_limit": 3, "intake": None, "agents": None,
            "gate": None, "reviews": {}, "cost_usd": None, "started": timestamp(self.now), "ended": None,
            "writes": [{"id": "a" * 32, "transition": "needs-human-rejected", "kind": "pr-close", "target": 1,
                        "value": "", "prior": None, "state": "intended"}]}))
        self.refused("every job is paused", "reconcile", other)
        self.post()
        self.assert_not_resumed("shared pause", self.resume_approval())

    def test_a_job_that_is_not_paused_is_refused(self):
        self.post()
        self.resume()
        self.post(502)
        self.assert_not_resumed(f"{self.job_id} is not paused", self.resume_approval(502, form_reference="form-2"))


class UnconfirmedResumeTests(ResumeCase):
    def test_a_launch_left_unknown_cannot_be_resumed_and_abandon_works(self):
        self.to_spec()
        self.on_copilot(role={"kill": True})
        self.assertNotEqual(self.dispatch("spec-writer").returncode, 0)
        self.refused_at(-900, "effect checkpoint refused", "advance", self.job_id, "build")
        self.assertEqual(self.paused(), (True, "effect unconfirmed"))
        self.comments(self.comment(self.COMMENT), self.comment(501))

        self.refused("escaped effect not terminal", "resume", self.job_id,
                     self.resume_approval(pause_reason="an effect's outcome unconfirmed"))

        self.assertEqual(self.paused(), (True, "effect unconfirmed"))
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED"})
        self.ok("abandon", self.job_id,
                self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))
        record = self.record_now()
        self.assertEqual(record["stage"], "abandoned")
        self.assertIn("launch", json.dumps(record["abandoned"]["unknown_writes"]))


if __name__ == "__main__":
    unittest.main()
