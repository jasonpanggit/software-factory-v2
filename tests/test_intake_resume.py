"""Plan 12-08: a paused marked job gets its way back: a fresh comment, one approval, confirmed outcomes, and it
continues from the last confirmed step without replaying anything (D-10, D-12, INTAKE-07).

Offline: fake `gh`, `copilot` and `git remote get-url`, temporary checkout and HOME, and a local bare repository
as origin. Every command is the checkout's real `job`, `gate` or `dispatch`.
"""

import json
import os
import subprocess
import sys
import unittest

from intake_fixtures import AT, ISSUE, LOGIN, REPOSITORY, timestamp, write_owner
from _safety_state import unfinished_actions
from test_intake_finish import FinishCase
from test_intake_merge import MergeCase

RESUMED = "form-resume-1"
EDITED = "comment edited or deleted"
UNCONFIRMED = "an effect's outcome unconfirmed"
SECOND_AUTHOR = 7002

# Runs the checkout's real `job` and kills it at one point no fake can reach: right before or after the ledger
# confirmed an effect ("confirming pr_create", "confirmed push"), after a `gh` call returned ("after pr create") or
# before one ("before pr merge").
CRASH = r"""
import os, runpy, sys
script, point = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.dirname(script))
import _effect_checkpoint
values = runpy.run_path(script)["main"].__globals__
when, _, what = point.partition(" ")
real_checkpoint, real_gh = _effect_checkpoint.effect_checkpoint, values["gh"]


def checkpoint(job, effect_class, digest, phase="before"):
    if when == "confirming" and (effect_class, phase) == (what, "confirm"):
        os._exit(9)
    result = real_checkpoint(job, effect_class, digest, phase)
    if when == "confirmed" and (effect_class, phase) == (what, "confirm"):
        os._exit(9)
    return result


def gh(*args):
    called = list(args[:2]) == what.split()
    if called and when == "before":
        os._exit(9)
    out = real_gh(*args)
    if called and when == "after":
        os._exit(9)
    return out


real_save = values["save_durable"]


def save_durable(job, operation):
    if point == "before resume record" and operation == "resume":
        os._exit(9)
    saved = real_save(job, operation)
    if point == "after resume record" and operation == "resume":
        os._exit(9)
    return saved


_effect_checkpoint.effect_checkpoint, values["gh"], values["save_durable"] = checkpoint, gh, save_durable
if point == "before apply":  # between the resume's transition intent and its apply
    import _nomination_authority

    _nomination_authority.NominationAuthority._apply = lambda *args: os._exit(9)
values["main"](sys.argv[3:])
"""


class Resuming:
    """Pauses, crashes and the resume of one admitted job. Pauses are made 900 seconds ago, so that a comment
    posted now is newer than the pause by more than the skew margin."""

    def refused_at(self, offset, text, *args):
        """`job` as if run `offset` seconds from now; it must refuse with `text`."""
        result = subprocess.run(
            [sys.executable, "-B", "-c", AT, str(self.root / "factory" / "bin" / "job"), str(offset),
             *map(str, args)],
            cwd=self.root, capture_output=True, text=True, check=False, timeout=120, stdin=subprocess.DEVNULL)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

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

    def published(self):
        """(pushes that reached origin, pull requests created)."""
        return len(self.pushes()), len(self.created_prs())

    def crash(self, point, *args):
        result = subprocess.run(
            [sys.executable, "-B", "-c", CRASH, str(self.root / "factory" / "bin" / "job"), point, *map(str, args)],
            cwd=self.root, capture_output=True, text=True, check=False, timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 9, result.stdout + result.stderr)

    def abandon(self):
        output = self.ok("abandon", self.job_id,
                         self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))
        self.assertEqual(self.record_now()["stage"], "abandoned")
        return output

    def report_shared_pause(self):
        """An ordinary job whose recorded write GitHub contradicts: reconciling it reports a repository safety
        failure, which pauses everything."""
        other = "002-ordinary"
        folder = self.jobs / other
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps({
            "id": other, "issue": 8, "title": "Ordinary", "pr": None, "pr_url": None, "stage": "intake", "round": 0,
            "issue_url": f"https://github.com/{REPOSITORY}/issues/8", "branch": f"factory/{other}",
            "worktree": str(self.root / ".worktrees" / other), "round_limit": 3, "intake": None, "agents": None,
            "gate": None, "reviews": {}, "cost_usd": None, "started": timestamp(self.now), "ended": None,
            "writes": [{"id": "a" * 32, "transition": "needs-human-rejected", "kind": "pr-close", "target": 1,
                        "value": "", "prior": None, "state": "intended"}]}))
        self.refused("every job is paused", "reconcile", other)

    def effect_states(self, kind):
        return [status for name, status in self.authority()["ledger"].items() if name.startswith(f"{kind}-")]


class ResumeCase(Resuming, FinishCase):
    def sent(self):
        return self.published()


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
        self.assertEqual((entry["comment_id"], entry["login"], entry["form_reference"], entry["merge_authorized"]),
                         (501, LOGIN, RESUMED, False))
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
        self.report_shared_pause()
        self.post()
        self.assert_not_resumed("shared pause", self.resume_approval())

    def test_a_job_that_is_not_paused_is_refused(self):
        self.post()
        self.resume()
        self.post(502)
        self.assert_not_resumed(f"{self.job_id} is not paused", self.resume_approval(502, form_reference="form-2"))


class ResumeRefusalAndSettlingTests(ResumeCase):
    def setUp(self):
        super().setUp()
        self.to_candidate()

    def test_restored_permission_without_a_new_comment_resumes_nothing(self):
        self.set_gh(people={LOGIN: {"id": 7001, "role": "read"}})
        self.refused("effect checkpoint refused", "publish", self.job_id, self.publish_approval())
        self.assertEqual(self.paused(), (True, "eligibility lost"))
        self.set_gh(people={LOGIN: {"id": 7001, "role": "write"}})

        self.assertNotIn("resume candidate", self.ok("intake", ISSUE))

        self.refused("effect checkpoint refused: paused", "publish", self.job_id, self.publish_approval())
        self.assertEqual((self.paused(), self.published()), ((True, "eligibility lost"), (0, 0)))

    def test_resume_settles_an_unknown_push_and_publish_continues_without_a_second_push(self):
        hook = self.bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        self.refused_at(-900, "", "publish", self.job_id, self.publish_approval())
        hook.unlink()  # the push did land after all
        self.git("-C", str(self.worktree), "push", "-q", "origin", f"HEAD:refs/heads/{self.record_now()['branch']}")
        self.assertEqual(self.paused(), (True, "effect unconfirmed"))
        self.assertEqual(self.effect_states("push"), ["unknown"])
        pushed = len(self.pushes())
        self.comments(self.comment(self.COMMENT), self.comment(501))

        self.resume(pause_reason=UNCONFIRMED)

        self.assertEqual((self.paused(), self.effect_states("push")), ((False, None), ["confirmed"]))
        self.assertEqual(self.version_reasons(), ["admission", "resume"])
        self.publish_resumed()
        self.assertEqual((self.publication()[0], self.published()), ("confirmed", (pushed, 1)))

    def test_resume_settles_an_unknown_pr_create_whose_number_was_saved(self):
        self.crash("confirming pr_create", "publish", self.job_id, self.publish_approval())
        self.refused_at(-900, "effect checkpoint refused: unconfirmed effect", "publish", self.job_id,
                        self.publish_approval())
        self.assertEqual((self.effect_states("pr_create"), self.record_now()["pr"]), (["unknown"], 1))
        self.comments(self.comment(self.COMMENT), self.comment(501))

        self.resume(pause_reason=UNCONFIRMED)

        self.assertEqual((self.paused(), self.effect_states("pr_create")), ((False, None), ["confirmed"]))
        self.ok("reconcile", self.job_id)
        self.assertEqual((self.publication()[0], self.published()), ("confirmed", (1, 1)))

    def test_a_confirmed_push_continues_only_with_no_pr_and_origin_at_the_head(self):
        self.pause_after_the_push()
        self.post()
        self.resume()
        branch, base = self.record_now()["branch"], self.record_now()["candidate"]["base"]
        refusal = "the confirmed push can continue only with origin's branch at its head and no pull request"

        # A pull request somebody opened and closed on this branch.
        self.set_gh(prs=[{"number": 9, "url": f"https://github.com/{REPOSITORY}/pull/9", "headRefOid": self.head(),
                          "headRefName": branch, "baseRefName": "main", "isCrossRepository": False,
                          "isDraft": True, "state": "CLOSED"}])
        self.refused(refusal, "publish", self.job_id, self.publish_approval(form_reference=RESUMED))

        self.set_gh(prs=[])
        self.git("-C", str(self.bare), "update-ref", f"refs/heads/{branch}", base)
        self.refused(refusal, "publish", self.job_id, self.publish_approval(form_reference=RESUMED))

        self.assertEqual((self.publication(), self.published()), (("push-started", True), (1, 0)))


class LostSaveTests(ResumeCase):
    """The ledger is the evidence and job.json a copy: a crash between a ledger confirmation and the job save is
    repaired from the confirmed entry without sending again."""

    def setUp(self):
        super().setUp()
        self.to_candidate()

    def reconcile(self):
        return self.ok("reconcile", self.job_id)

    def test_a_crash_after_the_push_was_confirmed_creates_the_pr_with_one_push_in_total(self):
        self.crash("confirmed push", "publish", self.job_id, self.publish_approval())
        self.assertEqual((self.publication(), self.published()), (("push-started", None), (1, 0)))

        self.assertIn("reconciled", self.reconcile())
        self.assertEqual(self.publication(), ("push-started", True))
        self.ok("publish", self.job_id, self.publish_approval())

        self.assertEqual((self.publication()[0], self.published()), ("confirmed", (1, 1)))

    def test_publish_alone_repairs_a_lost_push_confirmation(self):
        self.crash("confirmed push", "publish", self.job_id, self.publish_approval())
        self.ok("publish", self.job_id, self.publish_approval())
        self.assertEqual((self.publication()[0], self.published()), ("confirmed", (1, 1)))

    def test_a_wrong_form_is_refused_before_a_lost_push_confirmation_is_repaired(self):
        self.crash("confirmed push", "publish", self.job_id, self.publish_approval())
        path = self.jobs / self.job_id / "job.json"
        before = path.read_bytes()
        self.refused("does not carry the reference", "publish", self.job_id,
                     self.publish_approval(form_reference="form-other"))
        self.assertEqual((path.read_bytes(), self.published()), (before, (1, 0)))

    def test_a_crash_after_the_pr_was_confirmed_records_it_with_one_create(self):
        self.crash("confirmed pr_create", "publish", self.job_id, self.publish_approval())
        self.assertEqual((self.publication()[0], self.record_now()["pr"]), ("pr-started", 1))

        self.reconcile()

        self.assertEqual((self.publication()[0], self.record_now()["pr"], self.published()), ("confirmed", 1, (1, 1)))
        self.refused("publication already started", "publish", self.job_id, self.publish_approval())

    def test_a_later_round_is_confirmed_from_its_confirmed_push(self):
        self.set_gh(check="success")
        self.ok("publish", self.job_id, self.publish_approval())
        self.ok("advance", self.job_id, "gate")
        self.assertEqual(self.command("gate", self.job_id).returncode, 0)
        self.ok("advance", self.job_id, "review")
        self.on_copilot(review="VERDICT: CHANGES\nCOMMIT: {head}\n\nA finding.\n")
        self.assertEqual(self.dispatch("reviewer-code", review_write=True).returncode, 0)
        self.ok("advance", self.job_id, "build")
        self.build(files={"number.txt": "43\n"})
        self.checked()
        self.ok("candidate", self.job_id)
        self.crash("confirmed push", "publish", self.job_id, self.publish_approval())
        self.assertEqual(self.publication()[0], "push-started")
        self.set_gh(prs=[{**self.gh_state()["prs"][0], "headRefOid": self.head()}])  # the fake head does not move

        self.reconcile()

        self.assertEqual((self.publication()[0], self.published()), ("confirmed", (2, 1)))

    # ---- a create nobody recorded, and a replaced pull request --------------------

    def replace_pr(self, *, keep=True):
        """PR 1 is closed and another one is opened on the same branch and head."""
        [first] = self.gh_state()["prs"]
        closed = [{**first, "state": "CLOSED"}] if keep else []
        self.set_gh(prs=[*closed, {**first, "number": 2, "url": first["url"][:-1] + "2"}])

    def assert_abandon_is_the_way_out(self, unknown):
        self.assertNotEqual(self.job("publish", self.job_id, self.publish_approval()).returncode, 0)
        self.abandon()
        self.assertIn(unknown, json.dumps(self.record_now()["abandoned"]["unknown_writes"]))
        self.assertEqual(self.published(), (1, 1))

    def test_a_pr_whose_number_was_never_saved_is_not_adopted(self):
        for replaced in (False, True):
            with self.subTest(replaced=replaced):
                if not replaced:
                    self.crash("after pr create", "publish", self.job_id, self.publish_approval())
                else:
                    self.replace_pr(keep=False)
                self.refused("still UNKNOWN, nothing was sent", "reconcile", self.job_id)
                self.assertEqual((self.publication()[0], self.record_now()["pr"], self.published()),
                                 ("pr-started", None, (1, 1)))
                self.assertEqual(self.effect_states("pr_create"), ["unknown"])
        self.assert_abandon_is_the_way_out("pr_create-")

    def test_a_replaced_pr_is_not_confirmed_and_the_job_keeps_its_number(self):
        self.crash("confirmed pr_create", "publish", self.job_id, self.publish_approval())
        self.replace_pr()

        self.refused("draft creation outcome stays unconfirmed", "reconcile", self.job_id)

        self.assertEqual((self.publication()[0], self.record_now()["pr"]), ("pr-started", 1))
        self.assert_abandon_is_the_way_out("draft creation")


class FailedCallTests(ResumeCase):
    """A call that failed proves nothing: reconcile confirms only on positive evidence."""

    def setUp(self):
        super().setUp()
        self.to_candidate()

    def test_a_failed_push_stays_unknown_until_origin_shows_the_head(self):
        hook = self.bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        self.assertNotEqual(self.job("publish", self.job_id, self.publish_approval()).returncode, 0)

        self.refused("still UNKNOWN, nothing was sent", "reconcile", self.job_id)
        self.assertEqual((self.paused(), self.effect_states("push")), ((True, "effect unconfirmed"), ["unknown"]))
        self.assertEqual(self.published(), (0, 0))

        hook.unlink()  # the push did land after all
        self.git("-C", str(self.worktree), "push", "-q", "origin", f"HEAD:refs/heads/{self.record_now()['branch']}")
        self.ok("reconcile", self.job_id)

        self.assertEqual((self.publication(), self.effect_states("push")), (("push-started", True), ["confirmed"]))
        self.assertEqual(self.paused(), (True, "effect unconfirmed"))  # only resume takes the pause away


class MergeResumeTests(Resuming, MergeCase):
    """A marked job under the per-job form with auto_merge on."""

    AUTO_MERGE = True

    def resume_approval(self, comment_id=501, **changes):
        return super().resume_approval(comment_id, merge_authorized=True, **changes)

    def merge_again(self, reference=RESUMED):
        self.ok("merge-nominated", self.job_id, self.merge_approval(form_reference=reference))

    def merge_state(self):
        return self.record_now()["candidate"].get("merge")

    def test_a_comment_edited_before_ready_leaves_no_started_state_and_merges_after_a_resume(self):
        self.set_gh(**self.edited())
        self.refused_at(-900, "effect checkpoint refused: nomination edited", "merge-nominated", self.job_id,
                        self.merge_approval())
        self.assertEqual((self.merge_state(), self.sent()), (None, []))
        self.post()
        self.resume()

        self.merge_again()

        self.assert_merged()

    def test_a_comment_edited_before_the_merge_leaves_no_started_state_and_the_ready_is_not_repeated(self):
        self.set_gh(on_ready=self.edited())
        self.refused_at(-900, "effect checkpoint refused: nomination edited", "merge-nominated", self.job_id,
                        self.merge_approval())
        self.assertEqual((self.merge_state(), self.sent()), (None, ["ready"]))
        self.post()
        self.resume()

        self.merge_again()

        self.assert_merged()

    def test_a_crash_after_the_ready_was_confirmed_merges_with_one_ready(self):
        self.crash("confirmed pr_ready", "merge-nominated", self.job_id, self.merge_approval())
        self.assertEqual((self.merge_state(), self.sent()), ("ready-started", ["ready"]))

        self.ok("merge-nominated", self.job_id, self.merge_approval())

        self.assert_merged()

    def test_a_crash_after_the_merge_was_confirmed_is_recorded_without_a_second_merge(self):
        self.crash("confirmed merge", "merge-nominated", self.job_id, self.merge_approval())
        self.assertEqual((self.merge_state(), self.record_now()["stage"]), ("started", "approve"))

        self.assertIn("run job merge-nominated again", self.ok("reconcile", self.job_id))
        self.assertEqual(self.merge_state(), "started")
        self.ok("merge-nominated", self.job_id, self.merge_approval())

        self.assert_merged()
        self.assertIn("ended", self.record_now())

    def assert_wrong_form_changes_nothing(self, approval):
        path = self.jobs / self.job_id / "job.json"
        before, sent = path.read_bytes(), self.sent()
        self.refused("does not carry the reference", "merge-nominated", self.job_id, approval)
        self.assertEqual((path.read_bytes(), self.sent()), (before, sent))

    def test_a_wrong_form_is_refused_before_a_confirmed_ready_is_aligned(self):
        self.crash("confirmed pr_ready", "merge-nominated", self.job_id, self.merge_approval())
        self.assert_wrong_form_changes_nothing(self.merge_approval(form_reference="form-other"))
        self.assertEqual(self.merge_state(), "ready-started")

    def test_a_wrong_form_is_refused_before_a_confirmed_merge_is_recorded(self):
        self.crash("confirmed merge", "merge-nominated", self.job_id, self.merge_approval())
        for reference in ("form-other", None):
            with self.subTest(reference=reference):
                self.assert_wrong_form_changes_nothing(self.merge_approval(form_reference=reference))
        self.assertEqual((self.merge_state(), self.record_now()["stage"]), ("started", "approve"))

    def test_a_failed_ready_stays_unknown_until_the_pr_is_no_draft(self):
        self.set_gh(fail_ready=True)
        self.assertNotEqual(self.job("merge-nominated", self.job_id, self.merge_approval()).returncode, 0)
        self.set_gh(fail_ready=False)

        self.refused("still UNKNOWN, nothing was sent", "reconcile", self.job_id)
        self.assertEqual((self.merge_state(), self.effect_states("pr_ready")), ("ready-started", ["unknown"]))

        self.set_gh(prs=[{**self.gh_state()["prs"][0], "isDraft": False}])
        self.ok("reconcile", self.job_id)

        self.assertEqual((self.merge_state(), self.effect_states("pr_ready")), (None, ["confirmed"]))

    def test_a_merge_by_hand_is_never_recorded_as_the_factorys(self):
        self.crash("before pr merge", "merge-nominated", self.job_id, self.merge_approval())
        self.set_gh(prs=[{**self.gh_state()["prs"][0], "state": "MERGED"}])

        error = self.refused_at(-900, "still UNKNOWN, nothing was sent: merge-", "reconcile", self.job_id)

        self.assertIn("attribution unknown", error)
        observed = self.record_now()["merge_observed"]
        self.assertEqual((observed["state"], observed["attribution"]), ("MERGED", "unknown"))
        self.assertEqual((self.effect_states("merge"), self.merge_state(), self.record_now()["stage"]),
                         (["unknown"], "started", "approve"))
        self.refused("effect checkpoint refused", "merge-nominated", self.job_id, self.merge_approval())
        self.post()
        self.refused("escaped effect not terminal", "resume", self.job_id,
                     self.resume_approval(pause_reason=UNCONFIRMED))
        self.assertEqual((self.record_now()["stage"], self.sent()), ("approve", ["ready"]))

        output = self.abandon()

        [merge] = [name for name in self.authority()["ledger"] if name.startswith("merge-")]
        self.assertIn(f"UNKNOWN: {merge}", output)
        self.assertIn({"effect": merge, "state": "unknown"}, self.record_now()["abandoned"]["unknown_writes"])


class SecondFormResumeTests(Resuming, MergeCase):
    """auto_merge is off: a second form that was recorded with a started merge is spent."""

    def test_after_a_lost_merge_the_maintainer_answers_a_new_second_form(self):
        spent = self.second_approval()
        self.crash("confirmed pr_ready", "merge-nominated", self.job_id, spent)
        self.refused("ready transition outcome is unconfirmed", "merge-inputs", self.job_id)

        self.ok("reconcile", self.job_id)

        self.refused("needs a second form", "merge-nominated", self.job_id, spent)
        self.assertEqual(self.sent(), ["ready"])

        self.ok("merge-nominated", self.job_id, self.second_approval(form_reference="form-merge-2"))

        self.assertEqual([item["reference"] for item in self.record_now()["merge_forms"]],
                         ["form-merge-1", "form-merge-2"])
        self.assert_merged()


class OperatorExitTests(ResumeCase):
    """A pause, or an effect of unknown outcome, is not left behind by clear-pause or by a release."""

    def test_clear_pause_refuses_while_a_marked_job_has_an_unknown_effect(self):
        self.to_spec()
        self.on_copilot(role={"kill": True})
        self.assertNotEqual(self.dispatch("spec-writer").returncode, 0)
        self.report_shared_pause()
        status = dict(line.split(": ", 1) for line in self.ok("controller-status").splitlines() if ": " in line)
        generation = json.loads(status["generation"])

        self.refused(f"not confirmed or abandoned: {self.job_id}", "clear-pause",
                     self.operator_approval("clear-pause", generation=generation))

        self.abandon()
        self.ok("abandon", "002-ordinary",
                self.operator_approval("abandon", job="002-ordinary", issue=8, processes_stopped=True))
        self.ok("clear-pause", self.operator_approval("clear-pause", generation=generation))

    def test_release_refuses_while_a_marked_job_that_holds_no_slot_is_paused(self):
        self.to_build()
        self.build(report="STATUS: BLOCKED\n\nThe builder is stuck.\n")
        self.ok("advance", self.job_id, "needs-human")
        checks = self.root / "factory" / "checks.sh"
        checks.write_text(checks.read_text() + "\n# changed\n")

        self.refused(f"release refused; paused nomination jobs: {self.job_id}", "controller-release")

        self.assertEqual(self.paused(), (True, "factory code changed"))
        self.abandon()
        self.assertEqual(self.ok("controller-release"), "controller released\n")


class TakeoverCase(ResumeCase):
    def takeover_approval(self, **changes):
        status = dict(line.split(": ", 1) for line in self.ok("controller-status").splitlines() if ": " in line)
        return self.operator_approval("controller-takeover", **{
            "replaces": json.loads(status["replaces"]), "checkout": str(self.root), "old_session_stopped": True,
            **changes})

    def take_over(self):
        """As 900 seconds ago, so that a pause it causes is older than a comment posted now."""
        output = self.job_at(-900, "controller-takeover", self.takeover_approval())
        os.environ["FACTORY_CONTROLLER"] = output.split("FACTORY_CONTROLLER=")[1].split()[0]

    def identities(self):
        data = json.loads((self.state / "fence" / f"i-{self.job_id}.json").read_text())
        return sorted((item["epoch"], item["spent"]) for item in data["identities"].values())

    def x_note(self):
        return self.state / "intake" / f"x-{self.job_id}.json"

    def authority_path(self):
        return self.state / "authority" / f"a-{self.job_id}.json"


class TakeoverResumeTests(TakeoverCase):
    def test_a_job_paused_before_a_takeover_resumes_with_the_earlier_identities_spent(self):
        self.to_candidate()
        self.pause_after_the_push()
        self.assertEqual({spent for _, spent in self.identities()}, {False})

        self.take_over()

        self.assertEqual({spent for _, spent in self.identities()}, {True})
        self.post()
        self.resume()
        self.publish_resumed()
        self.assertEqual((self.publication()[0], self.published()), ("confirmed", (1, 1)))

    def test_changed_factory_code_resumes_through_takeover_comment_and_approval(self):
        self.to_build()
        code = self.root / "factory" / "bin" / "_config.py"
        code.write_text(code.read_text() + "\n# changed\n")
        self.refused_at(-900, "jobs hold a slot", "controller-release")
        self.assertEqual(self.paused(), (True, "factory code changed"))  # the refused release's sweep records it

        self.take_over()

        self.assertEqual(self.paused(), (True, "factory code changed"))
        self.comments(self.comment(self.COMMENT), self.comment(501))
        result = self.job("intake", ISSUE)
        self.assertIn("comment 501: resume candidate\n", result.stdout, result.stderr)
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED"})  # not a duplicate

        self.resume(pause_reason="factory code changed")

        self.assertEqual(self.version_reasons(), ["admission", "resume"])
        first, second = self.note(f"v-{self.job_id}.json")["entries"]
        self.assertNotEqual(first["files"]["factory/bin/_config.py"], second["files"]["factory/bin/_config.py"])
        self.assertEqual(self.paused(), (False, None))
        self.set_builder()
        self.assertEqual(self.dispatch("builder", form_reference=RESUMED).returncode, 0)

    def test_a_refused_takeover_restricts_nothing(self):
        self.to_build()
        write_owner(self.authority_path(), "not json")
        for label, changes in (("stale", {"replaces": "0" * 64}), ("checkout", {"checkout": "/elsewhere"})):
            with self.subTest(label):
                self.refused("takeover approval does not name", "controller-takeover",
                             self.takeover_approval(**changes))
                self.assertFalse(self.x_note().exists())
                self.assertNotIn("abandon_only", self.record_now())

    def test_a_job_unreadable_at_a_takeover_stays_open_to_abandon_only(self):
        self.to_candidate()
        intact = self.authority_path().read_text()
        write_owner(self.authority_path(), "not json")

        self.take_over()

        note = json.loads(self.x_note().read_text())
        self.assertEqual((note["job"], note["reason"]), (self.job_id, "nomination unreadable at takeover"))
        self.assertEqual(self.record_now()["abandon_only"], "nomination unreadable at takeover")
        write_owner(self.authority_path(), intact)
        self.post()
        path = self.jobs / self.job_id / "job.json"
        restricted, kept = path.read_text(), self.x_note().read_text()
        for label in ("both", "without the x-note", "without abandon_only"):
            with self.subTest(label):
                path.write_text(restricted)
                write_owner(self.x_note(), kept)
                if label == "without the x-note":
                    self.x_note().unlink()
                elif label == "without abandon_only":
                    path.write_text(json.dumps({key: value for key, value in json.loads(restricted).items()
                                                if key != "abandon_only"}))
                refusal = "it can only be abandoned"
                self.refused(refusal, "resume", self.job_id, self.resume_approval())
                self.refused(refusal, "publish", self.job_id, self.publish_approval())
                result = self.dispatch("builder")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(refusal, result.stderr)
        self.assertEqual(self.published(), (0, 0))

        self.abandon()


class RecoveryLimitTests(ResumeCase):
    def pause_for_changed_checks(self, number):
        checks = self.root / "factory" / "checks.sh"
        checks.write_text(checks.read_text() + f"\n# change {number}\n")
        self.refused_at(-900, "effect checkpoint refused: factory code changed", "sync", self.job_id)

    def test_the_fourth_attempt_after_three_counted_ones_is_refused(self):
        self.to_spec()
        posted = [self.comment(self.COMMENT)]
        for number in range(1, 5):
            self.pause_for_changed_checks(number)
            posted.append(self.comment(500 + number))
            self.comments(*posted)
            approval = self.resume_approval(500 + number, pause_reason="factory code changed",
                                            form_reference=f"form-resume-{number}")
            if number < 4:
                self.ok("resume", self.job_id, approval)
            else:
                self.refused("not resumed: recovery limit reached", "resume", self.job_id, approval)
        self.assertEqual((self.paused(), len(self.record_now()["resumes"])), ((True, "factory code changed"), 3))
        self.abandon()


class InterruptedResumeTests(TakeoverCase):
    def test_a_crash_between_the_intent_and_its_apply_leaves_only_abandon(self):
        self.to_candidate()
        self.pause_after_the_push()
        self.post()
        self.crash("before apply", "resume", self.job_id, self.resume_approval())
        self.assertTrue((self.state / "authority" / f"t-{self.job_id}.json").exists())

        for takeover in (False, True):
            with self.subTest(takeover=takeover):
                if takeover:
                    self.take_over()
                    self.assertTrue(self.x_note().exists())
                self.refused("a transition is pending" if not takeover else "it can only be abandoned",
                             "publish", self.job_id, self.publish_approval())
                self.refused("a transition is pending" if not takeover else "it can only be abandoned",
                             "resume", self.job_id, self.resume_approval())

        self.abandon()


    def test_a_crash_before_the_resume_is_recorded_leaves_only_abandon(self):
        self.to_candidate()
        self.pause_after_the_push()
        self.post()
        self.crash("before resume record", "resume", self.job_id, self.resume_approval())
        self.assertNotIn("resumes", self.record_now())
        self.assertEqual(self.paused(), (False, None))  # the new authority is already active
        [unfinished] = unfinished_actions(str(self.home))  # and the resume was not marked done
        self.assertEqual((unfinished["action"], unfinished["subject"]), ("resume", self.job_id))

        interrupted = "a resume of this job was interrupted before it was recorded; it can only be abandoned"
        for args in (("publish", self.job_id, self.publish_approval(form_reference=RESUMED)),
                     ("sync", self.job_id), ("resume", self.job_id, self.resume_approval())):
            with self.subTest(command=args[0]):
                self.refused(interrupted, *args)
        self.assertEqual(self.published(), (1, 0))
        [entry] = json.loads((self.jobs / "intake-status.json").read_text())["entries"]
        self.assertEqual((entry["state"], entry["reason"]), ("UNKNOWN", "the job can only be abandoned"))

        self.abandon()


    def test_a_resume_recorded_but_not_marked_done_is_settled_by_reconcile_and_by_abandon(self):
        self.to_candidate()
        self.pause_after_the_push()
        self.post()
        self.crash("after resume record", "resume", self.job_id, self.resume_approval())
        self.assertEqual([entry["comment_id"] for entry in self.record_now()["resumes"]], [501])
        [unfinished] = unfinished_actions(str(self.home))
        self.assertEqual((unfinished["action"], unfinished["subject"]), ("resume", self.job_id))

        for way in ("reconcile", "abandon"):
            with self.subTest(way=way):
                if way == "reconcile":
                    self.ok("reconcile", self.job_id)
                    self.assertEqual(unfinished_actions(str(self.home)), [])
                    # The same crash state again, for abandon.
                    for path in (self.state / "events").iterdir():
                        event = json.loads(path.read_text())
                        if (event.get("action"), event.get("stage")) == ("resume", "done"):
                            path.unlink()
                    self.assertEqual(len(unfinished_actions(str(self.home))), 1)
                else:
                    self.abandon()
                    self.assertEqual(unfinished_actions(str(self.home)), [])


class ClaimEpochTests(TakeoverCase):
    def test_a_waiting_job_that_crossed_a_release_needs_a_takeover_before_it_resumes(self):
        """A known limit: a job that holds no slot lets the session release, and its earlier identities stay
        unspent until a takeover."""
        self.to_build()
        self.build(report="STATUS: BLOCKED\n\nThe builder is stuck.\n")
        self.ok("advance", self.job_id, "needs-human")
        self.ok("controller-release")
        os.environ["FACTORY_CONTROLLER"] = self.ok("controller-claim").split("FACTORY_CONTROLLER=")[1].split()[0]
        checks = self.root / "factory" / "checks.sh"
        checks.write_text(checks.read_text() + "\n# changed\n")
        self.refused_at(-900, "effect checkpoint refused: factory code changed", "sync", self.job_id)
        self.comments(self.comment(self.COMMENT), self.comment(501))

        self.refused("not resumed: exclusion not established", "resume", self.job_id,
                     self.resume_approval(pause_reason="factory code changed"))
        self.take_over()

        self.resume(pause_reason="factory code changed")


class UnconfirmedResumeTests(ResumeCase):
    def test_a_launch_left_unknown_cannot_be_resumed_and_abandon_works(self):
        self.to_spec()
        self.on_copilot(role={"kill": True})
        self.assertNotEqual(self.dispatch("spec-writer").returncode, 0)
        self.refused_at(-900, "effect checkpoint refused", "advance", self.job_id, "build")
        self.assertEqual(self.paused(), (True, "effect unconfirmed"))
        self.comments(self.comment(self.COMMENT), self.comment(501))

        self.refused("escaped effect not terminal", "resume", self.job_id,
                     self.resume_approval(pause_reason=UNCONFIRMED))

        self.assertEqual(self.paused(), (True, "effect unconfirmed"))
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED"})
        self.ok("abandon", self.job_id,
                self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))
        record = self.record_now()
        self.assertEqual(record["stage"], "abandoned")
        self.assertIn("launch", json.dumps(record["abandoned"]["unknown_writes"]))


if __name__ == "__main__":
    unittest.main()
