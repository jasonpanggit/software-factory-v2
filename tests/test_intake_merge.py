"""Plan 12-07: finish or hold a marked job (D-18, INTAKE-06). A merge happens only under the per-job form that
authorized it, or under a second form bound to what it showed.

Offline: fake `gh`, `copilot` and `git remote get-url`, temporary checkout and HOME, and a local bare repository
as origin. Every command is the checkout's real `job`, `gate` or `dispatch`.
"""

import json
import unittest

from intake_fixtures import ISSUE, LOGIN, REPOSITORY
from _proof import evidence_digest  # after the fixtures, which put factory/bin on the path
from test_intake_finish import FORM, FinishCase

SECOND_FORM = "form-merge-1"


class MergeCase(FinishCase):
    """One admitted job, published and taken to the approval stage."""

    AUTO_MERGE = False
    DECISION = None  # the fake approver's default: APPROVE of the head

    def make_checkout(self):
        super().make_checkout()
        path = self.root / "factory" / "config.json"
        config = json.loads(path.read_text())
        if config["auto_merge"] is not self.AUTO_MERGE:
            path.write_text(json.dumps({**config, "auto_merge": self.AUTO_MERGE}, indent=2) + "\n")
            self.git("commit", "-qam", "auto_merge")
            self.git("push", "-q", "origin", "main")

    def approval(self, offer, **changes):
        return super().approval(offer, **{"merge_authorized": self.AUTO_MERGE, **changes})

    def setUp(self):
        super().setUp()
        self.set_gh(check="success")
        self.to_build()
        self.build()
        self.checked()
        self.ok("candidate", self.job_id)
        self.ok("publish", self.job_id, self.publish_approval())
        self.ok("advance", self.job_id, "gate")
        gate = self.command("gate", self.job_id)
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
        self.ok("advance", self.job_id, "review")
        self.role("reviewer-code", review_write=True)
        self.ok("advance", self.job_id, "approve")
        actions = {} if self.DECISION is None else {"decision": self.DECISION}
        self.on_copilot(**actions)
        self.role("approver", approve_write=True)

    def role(self, name, **approval):
        result = self.dispatch(name, **approval)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # ---- the two merge approvals ---------------------------------------------------

    def shown(self):
        return json.loads(self.ok("merge-inputs", self.job_id))

    def merge_approval(self, **changes):
        """The approval with the per-job reference; a change of None leaves a key out."""
        record = self.record_now()
        return self.approval_file("merge", {
            "merge": True, "ready": True, "issue": ISSUE, "pr": record["pr"], "branch": record["branch"],
            "head": record["candidate"]["head"], "repository": REPOSITORY, "operator": "factory-operator",
            "form_reference": FORM, **changes})

    def second_approval(self, **changes):
        changes = {"form_reference": SECOND_FORM, **changes}
        if "inputs" not in changes:
            changes["inputs"] = self.shown()["inputs"]
        return self.merge_approval(**changes)

    # ---- what happened ----------------------------------------------------------------

    def started_merge_receipt(self):
        """A started merge with an intent, and a read-back receipt that matches it."""
        path = self.jobs / self.job_id / "job.json"
        record = self.record_now()
        record["candidate"].update(merge="started", merge_intent="a" * 64)
        path.write_text(json.dumps(record))
        return self.approval_file("receipt", {
            "repository": REPOSITORY, "job": self.job_id, "pr": 1, "head": record["candidate"]["head"],
            "base": "main", "base_sha": record["candidate"]["base"], "branch": record["branch"],
            "intent": "a" * 64, "method": "merge", "state": "MERGED", "on_base": True,
            "parents": [record["candidate"]["base"], record["candidate"]["head"]],
            "request_attribution": "unknown", "commit": "e" * 40})

    def sent(self):
        """The ready and merge requests that reached GitHub, in order."""
        return [args[1] for args in self.gh_calls() if args[:2] in (["pr", "ready"], ["pr", "merge"])]

    def job_state(self):
        """The job record and the file that holds it: any save replaces the file."""
        path = self.jobs / self.job_id / "job.json"
        return path.read_text(), path.stat().st_ino, path.stat().st_mtime_ns

    def nothing_happens(self):
        return self.job_state(), self.authority()["ledger"], self.sent(), self.paused()

    def assert_refused_before_anything(self, text, approval, *, command="merge-nominated"):
        before = self.nothing_happens()
        self.refused(text, command, self.job_id, approval)
        self.assertEqual(self.nothing_happens(), before)

    def assert_merged(self):
        record = self.record_now()
        self.assertEqual((record["stage"], record["candidate"]["merge"], "hold" in record),
                         ("merged", "confirmed", False))
        self.assertEqual(self.sent(), ["ready", "merge"])
        self.assertEqual(self.effects(), [(name, "confirmed") for name in
                                          ("merge", "pr_create", "pr_ready", "push")])
        return record


class SecondFormTests(MergeCase):
    """auto_merge is false: merging needs a second approval that saw what is merged."""

    def test_a_second_form_bound_to_what_was_shown_readies_and_merges(self):
        before = self.job_state()
        shown = self.shown()
        self.assertEqual(self.job_state(), before)  # read only
        record, folder = self.record_now(), self.jobs / self.job_id
        texts = {"checks": (folder / "round-1" / "checks.md").read_text(),
                 "review": (folder / "round-1" / "review-code.md").read_text(),
                 "decision": (folder / "decision.md").read_text()}
        self.assertEqual(shown["show"], {"pr_url": record["pr_url"], "checks": texts["checks"],
                                         "reviews": {"code": texts["review"]}, "decision": texts["decision"]})
        self.assertTrue(texts["review"].startswith("VERDICT: PASS\n"))
        self.assertEqual(shown["inputs"], {
            "job": self.job_id, "issue": ISSUE, "pr": 1, "head": record["candidate"]["head"],
            "base": record["candidate"]["base"], "required_check": "PASS",
            "checks": evidence_digest(texts["checks"]), "reviews": {"code": evidence_digest(texts["review"])},
            "decision": evidence_digest(texts["decision"])})
        approval = self.second_approval(inputs=shown["inputs"])

        self.ok("merge-nominated", self.job_id, approval)

        [form] = self.assert_merged()["merge_forms"]
        self.assertEqual((form["reference"], form["inputs_digest"]),
                         (SECOND_FORM, evidence_digest(shown["inputs"])))
        self.assertEqual(set(form), {"reference", "inputs_digest", "approval_digest", "at"})

    def test_the_per_job_form_does_not_merge(self):
        inputs = self.shown()["inputs"]
        for label, approval in (("without inputs", self.merge_approval()),
                                ("with inputs", self.merge_approval(inputs=inputs))):
            with self.subTest(label):
                self.assert_refused_before_anything("needs a second form", approval)

    def test_a_missing_or_malformed_reference_is_refused(self):
        inputs = self.shown()["inputs"]
        for reference in (None, "", "not a reference", 7):
            with self.subTest(reference=repr(reference)):
                self.assert_refused_before_anything(
                    "needs a second form", self.merge_approval(inputs=inputs, form_reference=reference))

    def test_a_new_reference_without_or_with_other_inputs_is_refused(self):
        inputs = self.shown()["inputs"]
        other = {"head": "0" * 40, "base": "0" * 40, "pr": 2, "required_check": "UNKNOWN",
                 "decision": "0" * 64, "reviews": {}}
        with self.subTest("without inputs"):
            self.assert_refused_before_anything("what merge-inputs shows now",
                                                self.merge_approval(form_reference=SECOND_FORM))
        for key, value in other.items():
            with self.subTest(key):
                self.assert_refused_before_anything(
                    "what merge-inputs shows now", self.second_approval(inputs={**inputs, key: value}))

    def test_a_review_or_checks_file_changed_after_the_form_was_shown_is_refused(self):
        approval = self.second_approval()
        for name in ("review-code.md", "checks.md"):
            with self.subTest(name):
                path = self.jobs / self.job_id / "round-1" / name
                shown = path.read_text()
                path.write_text(shown + "\nOne more line.\n")
                self.assert_refused_before_anything("what merge-inputs shows now", approval)
                path.write_text(shown)
        self.ok("merge-nominated", self.job_id, approval)

    def test_a_decision_changed_after_the_form_was_shown_is_refused(self):
        approval = self.second_approval()
        path = self.jobs / self.job_id / "decision.md"
        path.write_text(path.read_text() + "\nOne more line.\n")
        self.assert_refused_before_anything("approver invocation evidence is missing", approval)

    def test_a_reference_already_used_on_the_job_is_refused(self):
        path = self.jobs / self.job_id / "job.json"
        record = self.record_now()
        record["resumes"] = [{"form_reference": "form-resume-1"}]
        record["merge_forms"] = [{"reference": "form-merge-0"}]
        path.write_text(json.dumps(record))
        for reference in (FORM, "form-resume-1", "form-merge-0"):
            with self.subTest(reference):
                self.assert_refused_before_anything("needs a second form",
                                                    self.second_approval(form_reference=reference))

    def test_the_second_form_is_recorded_before_the_ready_request(self):
        self.set_gh(fail_ready=True)
        result = self.job("merge-nominated", self.job_id, self.second_approval())

        self.assertNotEqual(result.returncode, 0, result.stdout)
        record = self.record_now()
        self.assertEqual(([item["reference"] for item in record["merge_forms"]], record["candidate"]["merge"]),
                         ([SECOND_FORM], "ready-started"))
        self.assertEqual(self.sent(), ["ready"])


class RecheckTests(MergeCase):
    """INTAKE-06: ready and merge each read the comment and the eligibility again."""

    def test_a_comment_edited_before_the_merge_command_sends_nothing(self):
        approval = self.second_approval()
        self.set_gh(**self.edited())
        self.refused("effect checkpoint refused: nomination edited", "merge-nominated", self.job_id, approval)
        self.assertEqual((self.sent(), self.paused()), ([], (True, "nomination edited")))

    def test_a_comment_edited_after_ready_is_not_merged(self):
        approval = self.second_approval()
        self.set_gh(on_ready=self.edited())
        self.refused("effect checkpoint refused: nomination edited", "merge-nominated", self.job_id, approval)
        self.assertEqual((self.sent(), self.paused()), (["ready"], (True, "nomination edited")))
        self.assertEqual(self.record_now()["stage"], "approve")

    def test_an_author_who_lost_the_role_after_ready_is_not_merged(self):
        approval = self.second_approval()
        self.set_gh(on_ready={"people": {LOGIN: {"id": 7001, "role": "read"}}})
        self.refused("effect checkpoint refused", "merge-nominated", self.job_id, approval)
        self.assertEqual((self.sent(), self.paused()), (["ready"], (True, "eligibility lost")))

    def test_without_an_intake_context_nothing_is_sent_or_written(self):
        approval = self.second_approval()
        self.deactivate()
        self.assert_refused_before_anything("nomination state is not connected", approval)
        self.refused("intake is inactive", "merge-inputs", self.job_id)


class UnattendedTests(MergeCase):
    """auto_merge is true and the per-job form authorized the unattended ready and merge."""

    AUTO_MERGE = True

    def test_the_per_job_form_readies_and_merges_after_rechecks(self):
        self.ok("merge-nominated", self.job_id, self.merge_approval())
        self.assertNotIn("merge_forms", self.assert_merged())

    def test_another_reference_without_inputs_is_refused(self):
        for reference in (None, SECOND_FORM):
            with self.subTest(reference=repr(reference)):
                self.assert_refused_before_anything("does not carry the reference of the job's per-job form",
                                                    self.merge_approval(form_reference=reference))

    def test_a_comment_edited_after_ready_is_not_merged(self):
        self.set_gh(on_ready=self.edited())
        self.refused("effect checkpoint refused: nomination edited", "merge-nominated", self.job_id,
                     self.merge_approval())
        self.assertEqual((self.sent(), self.paused()), (["ready"], (True, "nomination edited")))


class HoldCase(MergeCase):
    def queue_another(self):
        """A second nomination waits while this job holds the one slot."""
        self.set_gh(issues={**self.gh_state()["issues"], "8": {"title": "Next", "body": "Another fixture."}},
                    comments={**self.gh_state()["comments"], "8": [self.comment(800)]})
        self.ok("intake", 8)

    def assert_held(self, reason):
        self.queue_another()
        self.ok("hold", self.job_id, reason)
        record = self.record_now()
        self.assertEqual((record["stage"], record["hold"]["reason"], set(record["hold"])),
                         ("approve", reason, {"reason", "at"}))
        self.assertIs(self.offer()["slot_free"], False)
        self.assertEqual(self.records()[800], "QUEUED")
        self.assertEqual(self.sent(), [])


class HoldTests(HoldCase):
    def test_a_job_waiting_for_the_merge_decision_keeps_its_slot_and_can_still_merge(self):
        self.assert_held("merge-decision")

        self.ok("merge-nominated", self.job_id, self.second_approval())

        self.assert_merged()
        self.assertIs(self.offer()["slot_free"], True)

    def test_a_hold_needs_the_matching_decision_and_a_known_reason(self):
        self.assert_refused_before_anything_by_hold("decision.md starts with 'APPROVE', not ESCALATE", "escalated")
        self.assert_refused_before_anything_by_hold("merge-decision or escalated", "later")

    def assert_refused_before_anything_by_hold(self, text, reason):
        before = self.nothing_happens()
        self.refused(text, "hold", self.job_id, reason)
        self.assertEqual(self.nothing_happens(), before)

    def test_a_pull_request_merged_by_hand_is_not_recorded_as_a_factory_merge(self):
        approval = self.second_approval()
        self.set_gh(prs=[{**self.gh_state()["prs"][0], "state": "MERGED", "isDraft": False}])
        record = self.record_now()
        receipt = self.approval_file("receipt", {
            "repository": REPOSITORY, "job": self.job_id, "pr": 1, "head": record["candidate"]["head"],
            "base": "main", "base_sha": record["candidate"]["base"], "branch": record["branch"],
            "intent": "a" * 64, "method": "merge", "state": "MERGED", "on_base": True,
            "parents": [record["candidate"]["base"], record["candidate"]["head"]],
            "request_attribution": "unknown", "commit": "e" * 40})
        self.assert_refused_before_anything("only merge-nominated records a merge of a nomination job", "merged",
                                            command="advance")
        self.assert_refused_before_anything("attribution unknown", receipt, command="record-verified-merge")
        self.assert_refused_before_anything("nominated PR head, branch or base changed", approval)

        self.ok("abandon", self.job_id,
                self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))

        record = self.record_now()
        self.assertEqual((record["stage"], record["candidate"].get("merge"), self.sent()), ("abandoned", None, []))

    def test_controller_check_takes_no_role_for_a_nomination_job(self):
        for role in ("reviewer-code", "approver", "github-write"):
            with self.subTest(role):
                self.refused("takes no role for a nomination job", "controller-check", self.job_id, role)
        self.assertEqual(self.ok("controller-check"), "controller check: ok\n")

    def test_a_started_merge_is_not_recorded_by_read_back(self):
        receipt = self.started_merge_receipt()
        self.assert_refused_before_anything("attribution unknown", receipt, command="record-verified-merge")


class ConnectedJobTests(MergeCase):
    """STATE.md, execution decision 2026-12-31 and its addition: which jobs are held to the connected intake."""

    def drop(self, key):
        path = self.jobs / self.job_id / "job.json"
        record = self.record_now()
        del record[key]
        path.write_text(json.dumps(record))

    def test_a_request_job_that_lost_its_marker_is_not_merged_or_recorded(self):
        approval = self.second_approval()
        self.drop("nomination")
        self.assert_refused_before_anything("not admitted through the nomination intake", approval)  # 12-10
        self.assert_refused_before_anything("no nomination marker", self.started_merge_receipt(),
                                            command="record-verified-merge")

    def test_a_request_job_without_a_context_is_not_recorded_by_read_back(self):
        receipt = self.started_merge_receipt()
        self.deactivate()
        self.assert_refused_before_anything("attribution unknown", receipt, command="record-verified-merge")

    def test_a_marked_job_without_a_request_block_is_held_while_a_context_is_connected(self):
        self.drop("request")
        self.assert_refused_before_anything("needs a second form", self.merge_approval())
        self.assert_refused_before_anything("attribution unknown", self.started_merge_receipt(),
                                            command="record-verified-merge")


class EscalatedTests(HoldCase):
    DECISION = "ESCALATE\n\n## Why\nA person has to look at this.\n"

    def test_an_escalated_decision_never_merges(self):
        for label, approval in (("per-job form", self.merge_approval()),
                                ("second form", self.second_approval())):
            with self.subTest(label):
                self.assert_refused_before_anything("technical approval is missing or stale", approval)

    def test_an_escalated_job_stays_in_approve(self):
        self.assert_refused_before_anything("a nomination job stays held in approve", "needs-human",
                                            command="advance")

    def test_an_escalated_job_is_held_and_keeps_its_slot(self):
        self.assert_held("escalated")
        before = self.nothing_happens()
        self.refused("decision.md starts with 'ESCALATE', not APPROVE", "hold", self.job_id, "merge-decision")
        self.assertEqual(self.nothing_happens(), before)


if __name__ == "__main__":
    unittest.main()
