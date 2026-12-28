"""Named admission and durable nomination scenarios."""

import copy
import tempfile
import unittest
from pathlib import Path

from _controller import FixtureController
from _intake import (
    FixtureStore,
    StoreConflict,
    admit_nomination,
    revalidate_request,
)
from test_tracer import (
    ACTOR_ID,
    ISSUE_ID,
    REPOSITORY_ID,
    admitted_job,
    bound_permission,
    create_store,
    event,
    permission_for,
)


def reopen(directory):
    return FixtureStore(Path(directory).resolve(), REPOSITORY_ID)


def counts(store):
    state = store.snapshot()
    return len(state["requests"]), len(state["jobs"])


class IntakeTests(unittest.TestCase):
    def test_nomination_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            valid = event()
            admitted = admit_nomination(
                store, valid, permission_for(valid), {ACTOR_ID}
            )
            self.assertEqual(admitted.verdict, "ACCEPTED")
            self.assertEqual(counts(store), (1, 1))

            invalid = []
            wrong_repository = event("00000005", 2)
            wrong_repository["repository_id"] = "00000009"
            invalid.append(wrong_repository)
            wrong_issue = event("00000006", 3)
            wrong_issue["issue"]["id"] = "00000009"
            invalid.append(wrong_issue)
            mismatched_actor = event("00000007", 4)
            mismatched_actor["comment"]["author_id"] = "00000008"
            invalid.append(mismatched_actor)
            edited = event("00000009", 5)
            edited["edited"] = True
            invalid.append(edited)
            deleted = event("0000000a", 6)
            deleted["deleted"] = True
            invalid.append(deleted)
            reaction = event("0000000b", 7)
            reaction["event_name"] = "issue_reaction"
            invalid.append(reaction)
            label = event("0000000c", 8)
            label["event_name"] = "issues"
            invalid.append(label)
            missing_id = event("0000000d", 9)
            missing_id["comment"].pop("id")
            invalid.append(missing_id)
            invalid.extend([
                event("0000000e", 10, "/Factory run"),
                event("0000000f", 11, " /factory run"),
                event("00000010", 12, "/factory run "),
            ])

            for candidate in invalid:
                before = counts(store)
                result = admit_nomination(
                    store, candidate,
                    permission_for(event()) if candidate is wrong_issue
                    else permission_for(candidate),
                    {ACTOR_ID},
                )
                self.assertEqual(result.verdict, "REJECTED")
                self.assertEqual(counts(store), before)
            state = store.snapshot()
            self.assertEqual(set(state["requests"]), {admitted.request_id})
            self.assertEqual(len(state["audits"]), 2)
            self.assertNotIn(ACTOR_ID, str(state["audits"]))

    def test_deduplication(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            original = event()
            admitted = admitted_job(store, original)
            store = reopen(directory)
            before = store.snapshot()
            duplicate = admit_nomination(
                store, original, permission_for(original), {ACTOR_ID}
            )
            self.assertEqual(duplicate.verdict, "DUPLICATE")
            self.assertEqual(store.snapshot(), before)

            active = event("00000005", 2)
            consumed = admit_nomination(
                store, active, permission_for(active), {ACTOR_ID}
            )
            self.assertEqual(consumed.verdict, "CONSUMED")
            self.assertEqual(consumed.job_id, admitted.job_id)
            controller = FixtureController(store, "LOCAL", lambda attempt: None)
            self.assertTrue(controller.pause_job(admitted.job_id, 3))

            candidate_event = event("00000006", 4)
            candidate = admit_nomination(
                store, candidate_event, permission_for(candidate_event), {ACTOR_ID}
            )
            self.assertEqual(candidate.verdict, "CANDIDATE")
            duplicate_candidate = admit_nomination(
                store, candidate_event, permission_for(candidate_event), {ACTOR_ID}
            )
            self.assertEqual(duplicate_candidate.verdict, "DUPLICATE")
            other = event("00000007", 5)
            other_result = admit_nomination(
                store, other, permission_for(other), {ACTOR_ID}
            )
            self.assertEqual(other_result.verdict, "CONSUMED")
            conflicting = event("00000006", 6, actor_id="00000008")
            conflicting["comment"]["author_id"] = "00000008"
            conflict = admit_nomination(
                store, conflicting, permission_for(conflicting), {"00000008"}
            )
            self.assertEqual(conflict.reason, "PROVENANCE")
            state = store.snapshot()
            self.assertEqual(len(state["jobs"]), 1)
            self.assertEqual(state["jobs"][admitted.job_id]["candidate_id"],
                             candidate.request_id)

            first = store.snapshot()
            second = store.snapshot()
            store.update(
                lambda state: (None, True),
                expected_revision=first["revision"],
            )
            with self.assertRaises(StoreConflict):
                store.update(
                    lambda state: (None, True),
                    expected_revision=second["revision"],
                )

    def test_edited_request_invalidation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            original = event()
            admitted = admitted_job(store, original)
            changed_body = copy.deepcopy(original)
            changed_body["comment"]["body"] = "/factory run changed"
            changed_marker = copy.deepcopy(original)
            changed_marker["edited"] = True
            for changed in (changed_body, changed_marker):
                self.assertFalse(revalidate_request(
                    store, admitted.request_id, changed,
                    permission_for(changed), {ACTOR_ID},
                ))
            controller = FixtureController(store, "LOCAL", lambda attempt: None)
            self.assertFalse(controller.resume_job(
                admitted.job_id, changed_marker, {}, permission_for(original),
                {ACTOR_ID},
            ))
            self.assertEqual(store.snapshot()["jobs"][admitted.job_id]["stage"],
                             "INTAKE")

    def test_deleted_request_invalidation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            original = event()
            admitted = admitted_job(store, original)
            deleted = copy.deepcopy(original)
            deleted["deleted"] = True
            self.assertFalse(revalidate_request(
                store, admitted.request_id, deleted,
                permission_for(deleted), {ACTOR_ID},
            ))
            controller = FixtureController(store, "LOCAL", lambda attempt: None)
            self.assertFalse(controller.resume_job(
                admitted.job_id, deleted, {}, permission_for(original),
                {ACTOR_ID},
            ))
            self.assertEqual(store.snapshot()["jobs"][admitted.job_id]["stage"],
                             "INTAKE")

    def test_pr_comment_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            for value in (None, False):
                candidate = event()
                candidate["issue"]["pull_request"] = value
                result = admit_nomination(
                    store, candidate, permission_for(candidate), {ACTOR_ID}
                )
                self.assertEqual(result.reason, "PR_COMMENT")
            self.assertEqual(counts(store), (0, 0))
            self.assertEqual(store.snapshot()["audits"],
                             [{"reason": "PR_COMMENT"}, {"reason": "PR_COMMENT"}])

    def test_permission_denial(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            source = event()
            role = permission_for(source)
            role["role"] = "read"
            self.assertEqual(admit_nomination(
                store, source, role, {ACTOR_ID}
            ).reason, "ROLE")
            no_member = event("00000005", 2)
            self.assertEqual(admit_nomination(
                store, no_member, permission_for(no_member), set()
            ).reason, "ALLOWLIST")
            third = event("00000006", 3)
            self.assertEqual(admit_nomination(
                store, third, permission_for(third), set()
            ).reason, "ALLOWLIST")
            state = reopen(directory).snapshot()
            self.assertEqual(state["audits"], [
                {"reason": "ALLOWLIST"}, {"reason": "ALLOWLIST"},
            ])
            self.assertEqual(counts(store), (0, 0))
            self.assertNotIn(ACTOR_ID, str(state["audits"]))
            self.assertNotIn("raw", str(state["audits"]))
            self.assertEqual(state["jobs"], {})

    def test_permission_uncertainty(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            source = event()
            self.assertEqual(admit_nomination(
                store, source, None, {ACTOR_ID}
            ).reason, "PERMISSION_UNKNOWN")
            wrong_actor = permission_for(source)
            wrong_actor["actor_id"] = "00000009"
            self.assertEqual(admit_nomination(
                store, event("00000005", 2), wrong_actor, {ACTOR_ID}
            ).reason, "PERMISSION_UNKNOWN")
            wrong_repo = permission_for(source)
            wrong_repo["repository_id"] = "00000009"
            self.assertEqual(admit_nomination(
                store, event("00000006", 3), wrong_repo, {ACTOR_ID}
            ).reason, "PERMISSION_UNKNOWN")
            state = store.snapshot()
            self.assertEqual(counts(store), (0, 0))
            self.assertEqual(state["audits"], [
                {"reason": "PERMISSION_UNKNOWN"},
                {"reason": "PERMISSION_UNKNOWN"},
            ])

    def test_fresh_nomination_after_terminal_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            original = event()
            admitted = admitted_job(store, original)
            consumed_event = event("00000005", 2)
            consumed = admit_nomination(
                store, consumed_event, permission_for(consumed_event), {ACTOR_ID}
            )
            controller = FixtureController(store, "LOCAL", lambda attempt: None)
            controller.pause_job(admitted.job_id, 3)
            candidate_event = event("00000006", 4)
            candidate = admit_nomination(
                store, candidate_event, permission_for(candidate_event), {ACTOR_ID}
            )
            self.assertEqual(candidate.verdict, "CANDIDATE")
            self.assertTrue(controller.resume_job(
                admitted.job_id, original,
                {"request_id": candidate.request_id, "event": candidate_event},
                permission_for(original), {ACTOR_ID},
            ))
            self.assertTrue(controller.finish_job(admitted.job_id, "DONE", 5))

            before = store.snapshot()
            for redelivery in (original, consumed_event, candidate_event):
                result = admit_nomination(
                    store, redelivery, permission_for(redelivery), {ACTOR_ID}
                )
                self.assertEqual(result.verdict, "DUPLICATE")
            denied_before_terminal = event("00000007", 4)
            denied = permission_for(denied_before_terminal)
            denied["role"] = "read"
            self.assertEqual(admit_nomination(
                store, denied_before_terminal, denied, {ACTOR_ID}
            ).reason, "ROLE")
            stale = admit_nomination(
                store, denied_before_terminal,
                permission_for(denied_before_terminal), {ACTOR_ID},
            )
            self.assertEqual(stale.verdict, "CONSUMED")
            self.assertEqual(stale.reason, "BEFORE_TERMINAL")
            self.assertEqual(len(store.snapshot()["jobs"]), 1)

            fresh = event("00000008", 6)
            fresh_result = admit_nomination(
                store, fresh, permission_for(fresh), {ACTOR_ID}
            )
            self.assertEqual(fresh_result.verdict, "ACCEPTED")
            self.assertNotEqual(fresh_result.job_id, admitted.job_id)
            repeated = admit_nomination(
                store, fresh, permission_for(fresh), {ACTOR_ID}
            )
            self.assertEqual(repeated.verdict, "DUPLICATE")
            self.assertEqual(len(store.snapshot()["jobs"]), 2)
            self.assertEqual(before["terminal_watermarks"],
                             {"00000001:00000002": 5})


if __name__ == "__main__":
    unittest.main()
