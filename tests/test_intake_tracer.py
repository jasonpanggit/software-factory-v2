"""Plan 12-01: one `/factory run` comment to one QUEUED record on an activated temporary account.

Offline: a temporary checkout and HOME, a fake `gh`, and the checkout's real `job` as a subprocess.
"""

import json
import os
import unittest
from unittest.mock import patch

from intake_fixtures import (AUTHOR_ID, ISSUE, LOGIN, RECORD_NAME, REPOSITORY, REPOSITORY_ID, WITNESS_NAME,
                             IntakeCase, signed, write_owner)

import _nomination_store
from _controller_claim import ClaimError, command_claim, command_lock, require_held, session_record
from _nomination_authority import NominationAuthority
from _safety_state import StateError, activation_state, read_record, require_state
from _state_genesis import verify

TARGET = {"repository_id": REPOSITORY_ID, "repository": REPOSITORY}
JOB_ID = "001-add-a-number"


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


class ActivationRowTests(IntakeCase):
    """D-15: every non-active activated row refuses intake and an ordinary checked command."""

    def assert_refused_everywhere(self, category, state="partial"):
        self.comments(self.comment(5001))
        self.assertEqual(activation_state(self.home), state)
        self.refused(category, "intake", ISSUE)
        self.refused(category, "queue")  # an ordinary checked command
        self.assertEqual(self.records(), {})
        self.assertEqual(self.gh_calls(), [])

    def test_activation_row_inactive(self):
        self.comments(self.comment(5001))
        self.assertEqual(activation_state(self.home), "inactive")
        self.refused("inactive", "intake", ISSUE)
        self.ok("queue")
        self.assertFalse((self.state / "nominations").exists())

    def test_activation_row_active(self):
        self.activate()
        self.comments(self.comment(5001))
        self.assertEqual(activation_state(self.home), "active")
        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: QUEUED\n")
        self.ok("queue")

    def test_activation_row_witness_with_version_1_record(self):
        unactivated = (self.home / RECORD_NAME).read_text()
        self.activate()
        write_owner(self.home / RECORD_NAME, unactivated)
        self.assert_refused_everywhere("safety state refused: partial")

    def test_activation_row_version_2_record_without_witness(self):
        self.activate()
        (self.home / WITNESS_NAME).unlink()
        self.assert_refused_everywhere("safety state refused: unreadable")

    def test_activation_row_unreadable_witness(self):
        self.activate()
        write_owner(self.home / WITNESS_NAME, "{")
        self.assert_refused_everywhere("safety state refused: unreadable")

    def test_activation_row_witness_open_to_others(self):
        self.activate()
        (self.home / WITNESS_NAME).chmod(0o644)
        self.assert_refused_everywhere("safety state refused: unreadable")

    def test_activation_row_witness_disagreeing_with_record(self):
        self.activate()
        witness = json.loads((self.home / WITNESS_NAME).read_text())
        witness.pop("digest")
        write_owner(self.home / WITNESS_NAME, signed({**witness, "activated_at": witness["activated_at"] - 1}))
        self.assert_refused_everywhere("safety state refused: unreadable")

    def test_activation_row_unreadable_record(self):
        self.activate()
        write_owner(self.home / RECORD_NAME, "{")
        self.assert_refused_everywhere("safety state refused: unreadable")

    def test_activation_row_store_header_missing(self):
        self.activate()
        (self.state / "nominations" / "header.json").unlink()
        # activation_state reads the witness and the record; require_state also reads the header.
        self.assert_refused_everywhere("safety state refused: partial", state="active")

    def test_activation_row_store_header_for_another_genesis(self):
        self.activate()
        write_owner(self.state / "nominations" / "header.json", {"version": 1, "genesis_id": "0" * 32})
        self.assert_refused_everywhere("safety state refused: partial", state="active")

    def test_missing_header_is_not_hidden_by_an_unavailable_ledger(self):
        self.activate()
        (self.state / "nominations" / "header.json").unlink()
        (self.home / ".factory-nomination-ledger" / "state.json").unlink()
        with self.assertRaises(StateError) as refused:
            require_state(self.root, REPOSITORY_ID, verify_genesis=verify, home=self.home)
        self.assertEqual(refused.exception.category, "partial")  # some callers pass over a ledger refusal

    def test_witness_only_home_reads_partial_for_state_setup(self):
        self.activate()
        other = self.tools / "witness-only"
        other.mkdir()
        write_owner(other / WITNESS_NAME, (self.home / WITNESS_NAME).read_text())
        self.assertEqual(activation_state(other), "partial")
        with self.assertRaises(StateError) as refused:
            read_record(home=other)
        self.assertEqual(refused.exception.category, "partial")
        with patch.dict(os.environ, {"HOME": str(other)}):
            self.refused("safety state refused: partial", "state-setup", REPOSITORY_ID, REPOSITORY)
        self.assertEqual(sorted(path.name for path in other.iterdir()),
                         [".software-factory-activation.json", ".software-factory-state.lock"])

    def test_command_claim_needs_the_owned_command_lock_and_changes_no_record(self):
        before = session_record(self.state, TARGET)
        with self.assertRaisesRegex(ClaimError, "not held"):
            with command_claim(self.state, TARGET):
                self.fail("a claim without the command lock")
        with command_lock(self.state, TARGET):
            with self.assertRaisesRegex(ClaimError, "not held"):
                require_held()
            with command_claim(self.state, TARGET):
                self.assertEqual(require_held()["epoch"], before["epoch"])
                with command_claim(self.state, TARGET):
                    require_held()
                require_held()  # the inner block released nothing
            with self.assertRaisesRegex(ClaimError, "not held"):
                require_held()
        self.assertEqual(session_record(self.state, TARGET), before)


class ListingRefusalTests(IntakeCase):
    """D-16: an incomplete, changing or ambiguous listing refuses and records nothing."""

    def setUp(self):
        super().setUp()
        self.activate()

    def thread(self, count, run_at=None):
        return [self.comment(number, created=self.now - 2000 + number,
                             body="/factory run" if number == run_at else "A note.")
                for number in range(1, count + 1)]

    def assert_listing_refused(self, text):
        self.refused(text, "intake", ISSUE)
        self.assertEqual(self.records(), {})
        self.assertEqual(self.audit(), [])
        self.assertFalse((self.state / "intake").exists())
        self.assert_no_write()

    def test_listing_over_one_page_is_read_completely(self):
        self.comments(*self.thread(60, run_at=55))
        self.assertEqual(self.ok("intake", ISSUE), "comment 55: QUEUED\n")
        self.assertTrue(any(call[-1].endswith("page=2") for call in self.gh_calls()))

    def test_listing_that_shifts_between_pages_is_refused(self):
        # Comment 51 is skipped by the first read, whose count and ascending ids still look complete.
        self.comments(*self.thread(60, run_at=51))
        self.set_gh(mutations=[{"after": "page=1", "issue": str(ISSUE), "delete": [10],
                                "append": [self.comment(61, body="A note.")]}])
        self.assert_listing_refused("listing unstable")

    def test_listing_with_an_edit_between_the_two_reads_is_refused(self):
        self.comments(self.comment(5001))
        self.set_gh(mutations=[{"after": "page=1", "issue": str(ISSUE), "delete": [5001],
                                "append": [self.comment(5001, updated=self.now)]}])
        self.assert_listing_refused("listing unstable")

    def test_listing_beyond_the_page_bound_is_refused(self):
        self.comments(*self.thread(1001, run_at=1))
        self.assert_listing_refused("page bound")

    def test_listing_page_over_the_byte_cap_is_refused(self):
        self.comments(self.comment(5001, body="x" * (8 * 1024 * 1024)))
        self.assert_listing_refused("page is too large")

    def test_listing_with_a_descending_id_is_refused(self):
        self.comments(self.comment(5002), self.comment(5001))
        self.assert_listing_refused("ascending order")

    def test_listing_with_a_repeated_id_is_refused(self):
        self.comments(self.comment(5001), self.comment(5001))
        self.assert_listing_refused("ascending order")

    def test_listing_whose_count_differs_from_the_issue_is_refused(self):
        self.comments(self.comment(5001))
        self.set_gh(counts={str(ISSUE): 2})
        self.assert_listing_refused("listing unstable")

    def test_listing_with_a_missing_field_or_no_list_is_refused(self):
        whole = self.comment(5001)
        answers = {name: [{key: value for key, value in whole.items() if key != name}]
                   for name in ("id", "user", "body", "created_at", "updated_at")}
        answers["user id"] = [{**whole, "user": {"login": LOGIN}}]
        answers["not a list"] = {"message": "Not Found"}
        self.set_gh(counts={str(ISSUE): 1})
        for name, answer in answers.items():
            with self.subTest(name):
                self.set_gh(page_answer=answer)
                self.assert_listing_refused("comment listing is invalid")


class ReceiptRefusalTests(IntakeCase):
    """INTAKE-02 and INTAKE-03: what queues nothing."""

    def setUp(self):
        super().setUp()
        self.activate()

    def assert_rejected(self, category, *items, note=False):
        """No record and no tombstone: one audit record with the fixed category (D-16)."""
        before = self.audit()
        if items:
            self.comments(*items)
        self.assertEqual(self.ok("intake", ISSUE), f"comment 5001: rejected {category}\n")
        self.assertEqual(self.records(), {})
        self.assertEqual(self.audit(), before + [category])
        self.assertEqual((self.state / "intake").exists(), note)
        self.assert_no_write()

    def test_comment_at_the_activation_cutoff_is_refused(self):
        cutoff = self.activated_at + 300
        self.assert_rejected("stale", self.comment(5001, created=cutoff))
        self.comments(self.comment(5002, created=cutoff + 1))
        self.assertEqual(self.ok("intake", ISSUE), "comment 5002: QUEUED\n")

    def test_comment_older_than_seven_days_is_refused(self):
        self.activate(now=self.now - 10 * 86400)
        # The store's admission window refuses it, after its note was written: an unused note is left.
        self.assert_rejected("stale", self.comment(5001, created=self.now - 8 * 86400), note=True)

    def test_role_read_triage_or_none_is_refused(self):
        self.comments(self.comment(5001))
        for role in ("read", "triage", "none"):
            with self.subTest(role):
                self.set_gh(people={LOGIN: {"id": AUTHOR_ID, "role": role}})
                self.assert_rejected("ineligible")

    def test_unallowlisted_author_is_refused(self):
        write_owner(self.allowlist, {"version": 1, "users": [AUTHOR_ID + 1]})
        self.assert_rejected("ineligible", self.comment(5001))

    def test_edited_comment_is_refused(self):
        self.assert_rejected("edited or edit marker not equal to creation time",
                             self.comment(5001, updated=self.now))

    def test_uncertain_permission_is_refused(self):
        self.set_gh(people={LOGIN: {"id": AUTHOR_ID, "role": None}})
        self.assert_rejected("permission uncertain", self.comment(5001))

    def test_listed_comment_that_cannot_be_fetched_again_is_refused(self):
        self.set_gh(gone=[5001])
        self.assert_rejected("re-fetch unavailable", self.comment(5001))

    def test_comment_on_a_pull_request_is_refused(self):
        self.set_gh(issues={str(ISSUE): {"title": "A change", "body": "Text.", "pull_request": {}}})
        self.assert_rejected("not an issue", self.comment(5001))

    def test_label_or_other_text_queues_nothing(self):
        self.set_gh(issues={str(ISSUE): {"title": "Add a number", "body": "Text.",
                                         "labels": [{"name": "factory"}]}})
        self.comments(self.comment(5001, body="/factory run "), self.comment(5002, body="please /factory run"))
        self.assertEqual(self.ok("intake", ISSUE), f"issue #{ISSUE}: no /factory run comment\n")
        self.assertEqual((self.records(), self.audit()), ({}, []))

    def test_shared_pause_recorded_during_intake_defers(self):
        self.comments(self.comment(5001))
        self.set_gh(mutations=[{"after": "/permission", "write": str(self.state / "controller" /
                                                                    "shared-pause.json")}])
        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: deferred (shared pause)\n")
        self.assertEqual(self.records(), {})

    def test_second_comment_while_queued_is_ignored_as_duplicate(self):
        self.comments(self.comment(5001))
        self.ok("intake", ISSUE)
        self.comments(self.comment(5001), self.comment(5002, age=30))
        self.assertEqual(self.ok("intake", ISSUE),
                         "comment 5001: IGNORED_DUPLICATE\ncomment 5002: IGNORED_DUPLICATE\n")
        self.assertEqual(self.records(), {5001: "QUEUED", 5002: "IGNORED_DUPLICATE"})

    def test_candidates_are_taken_by_creation_time(self):
        self.comments(self.comment(5001, age=60), self.comment(5002, age=120))
        self.assertEqual(self.ok("intake", ISSUE), "comment 5002: QUEUED\ncomment 5001: IGNORED_DUPLICATE\n")

    def put_job(self, **fields):
        folder = self.jobs / JOB_ID
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({"id": JOB_ID, "issue": ISSUE, "stage": "build", **fields}))

    def test_comment_for_an_issue_with_an_active_job_is_ignored_as_duplicate(self):
        self.put_job()
        self.comments(self.comment(5001))
        self.assertEqual(self.ok("intake", ISSUE), "comment 5001: IGNORED_DUPLICATE\n")
        self.assertEqual(self.records(), {5001: "IGNORED_DUPLICATE"})

    def test_fresh_comment_on_a_paused_marked_job_is_a_resume_candidate(self):
        self.comments(self.comment(5001, age=120))
        self.ok("intake", ISSUE)
        # Fixture only (admission is plan 12-02): bind the queued record to a job and pause its authority.
        store = self.store()
        [record] = store.queued()
        path = self.state / "nominations" / f"n-{REPOSITORY_ID}-{ISSUE}-5001.json"
        write_owner(path, {**record, "disposition": "ADMITTED", "job_id": JOB_ID})
        marker = {"key": record["key"], "digest": record["digest"]}
        self.put_job(nomination=marker)
        _nomination_store.configure_gate(store)
        self.addCleanup(_nomination_store.reset_gate)
        job = {"id": JOB_ID, "issue": ISSUE, "nomination": marker}
        authority = NominationAuthority(store, None, None, None)
        authority.pause(job, "nomination edited", revision=authority.load(job)["revision"])
        # Since plan 12-03 a paused job with no pause note counts as paused now, so the note says when it was.
        write_owner(self.state / "intake" / f"p-{JOB_ID}.json", {"version": 1, "paused_at": self.now - 1000})

        self.comments(self.comment(5001, age=120), self.comment(5002))
        self.assertEqual(self.ok("intake", ISSUE),
                         "comment 5001: IGNORED_DUPLICATE\ncomment 5002: resume candidate\n")
        self.assertEqual(self.records(), {5001: "ADMITTED"})
        self.assertFalse((self.state / "intake" / "c-5002.json").exists())
        self.assert_no_write()


if __name__ == "__main__":
    unittest.main()
