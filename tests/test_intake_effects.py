"""The per-effect check on the launch path of a marked job (INTAKE-06, O-13). Offline: fake `gh` and `copilot`,
temporary checkout and HOME. Every launch is the checkout's real `dispatch`."""

import unittest

from intake_fixtures import AUTHOR_ID, LOGIN, REPOSITORY, REPOSITORY_ID, LaunchCase

from _effect_checkpoint import bind_digest, effect_name
from _validation_state import ValidationError


class LaunchTestCase(LaunchCase):
    def entry(self, role, args, *, round_number):
        """The ledger name of one launch: bound to the role, the round and the session id of that run."""
        return effect_name("launch", bind_digest("launch", self.job_id, {
            "role": role, "round": round_number, "session": args[args.index("--session-id") + 1], "head": None}))

    def paused(self):
        state = self.authority()
        return state["paused"], state["pause_reason"]


class LaunchTracerTests(LaunchTestCase):
    def test_intact_comment_launches_each_role_once_with_one_confirmed_entry_per_role(self):
        self.to_spec()
        self.launched("spec-writer")
        self.ok("advance", self.job_id, "build")
        self.launched("builder")
        spec, builder = self.role_calls()
        self.assertEqual(self.authority()["ledger"], {
            self.entry("spec-writer", spec, round_number=0): "confirmed",
            self.entry("builder", builder, round_number=1): "confirmed"})
        self.assertEqual(self.paused(), (False, None))

    def test_comment_edited_before_the_launch_sends_nothing_and_pauses_the_job(self):
        self.to_spec()
        self.set_gh(**self.edited())
        self.not_launched("effect checkpoint refused: nomination edited", "spec-writer")
        self.assertEqual(self.copilot_calls(), [])
        self.assertEqual(self.paused(), (True, "nomination edited"))
        self.assertEqual(self.authority()["ledger"], {})
        self.set_gh(comments={"7": [self.comment(self.COMMENT)]})  # restoring it does not unpause the job
        self.not_launched("effect checkpoint refused: paused", "spec-writer")
        self.assertEqual(self.copilot_calls(), [])

    def test_comment_edited_during_the_launch_pauses_and_leaves_the_launch_unknown(self):
        self.to_spec()
        self.on_copilot(role={"gh": self.edited()})
        self.not_launched("effect checkpoint refused: nomination edited", "spec-writer")
        [spec] = self.role_calls()
        self.assertEqual(self.paused(), (True, "nomination edited"))
        self.assertEqual(self.authority()["ledger"], {self.entry("spec-writer", spec, round_number=0): "unknown"})

    def test_comment_edited_during_the_probe_stops_the_role(self):
        self.to_spec()
        self.on_copilot(probe={"gh": self.edited()})
        self.not_launched("effect checkpoint refused: nomination edited", "spec-writer")
        self.assertEqual((len(self.copilot_calls()), self.role_calls()), (1, []))
        self.assertEqual(self.paused(), (True, "nomination edited"))
        self.assertEqual(self.authority()["ledger"], {})

    def test_permission_lost_before_the_launch_sends_nothing(self):
        self.to_spec()
        self.set_gh(people={LOGIN: {"id": AUTHOR_ID, "role": "read"}})
        self.not_launched("effect checkpoint refused: eligibility lost", "spec-writer")
        self.assertEqual(self.copilot_calls(), [])
        self.assertEqual(self.paused(), (True, "eligibility lost"))

    def test_second_launch_of_the_same_round_is_not_already_begun(self):
        self.to_spec()
        self.launched("spec-writer")
        self.launched("spec-writer")
        first, second = self.role_calls()
        self.assertEqual(self.authority()["ledger"], {
            self.entry("spec-writer", first, round_number=0): "confirmed",
            self.entry("spec-writer", second, round_number=0): "confirmed"})

    def test_role_intake_is_refused_for_a_marked_job(self):
        self.assertEqual(self.job_json(self.job_id)["stage"], "intake")
        self.not_launched("no intake agent runs", "intake")
        self.assertEqual(self.copilot_calls(), [])

    def test_gate_runs_for_a_marked_job_on_an_activated_account(self):
        self.to_spec()
        self.launched("spec-writer")
        self.ok("advance", self.job_id, "build")
        result = self.command("gate", self.job_id)
        self.assertIn("GATE: ", result.stdout, result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class PauseLabelTests(unittest.TestCase):
    """D-09: every pause shows one of six labels; anything else shows UNKNOWN."""

    def labels(self, *cases):
        from _nominated_runner import pause_label

        return [pause_label(*case) for case in cases]

    def test_an_edited_or_deleted_comment(self):
        self.assertEqual(self.labels(("nomination edited", None), ("nomination deleted", None)),
                         ["comment edited or deleted"] * 2)

    def test_an_author_no_longer_eligible(self):
        self.assertEqual(self.labels(("eligibility lost", "eligibility lost")),
                         ["author no longer permitted or allowlisted"])

    def test_a_missing_or_unrecognised_cause_of_a_lost_eligibility_is_unknown(self):
        self.assertEqual(self.labels(("eligibility lost", None), ("eligibility lost", "something else"),
                                     ("eligibility lost", "")), ["UNKNOWN"] * 3)

    def test_an_unavailable_or_unclear_github_check(self):
        self.assertEqual(self.labels(("re-fetch unavailable", None), ("re-fetch ambiguous", None),
                                     ("eligibility lost", "permission uncertain")),
                         ["GitHub check unavailable or unclear"] * 3)

    def test_an_unconfirmed_effect(self):
        self.assertEqual(self.labels(("effect unconfirmed", None)), ["an effect's outcome unconfirmed"])

    def test_a_shared_safety_pause(self):
        self.assertEqual(self.labels(("shared safety pause", None)), ["shared safety pause"])

    def test_changed_factory_code(self):
        self.assertEqual(self.labels(("factory code changed", None)), ["factory code changed"])

    def test_anything_else_is_unknown(self):
        self.assertEqual(self.labels(("transition conflict", None), (None, None), ("something else", None),
                                     ("transition conflict", "permission uncertain")), ["UNKNOWN"] * 4)

    def test_every_authority_reason_has_a_label_or_is_the_transition_conflict(self):
        from _nomination_authority import PAUSE_REASONS

        cases = [(reason, "eligibility lost" if reason == "eligibility lost" else None) for reason in PAUSE_REASONS]
        unknown = [reason for reason, label in zip(PAUSE_REASONS, self.labels(*cases)) if label == "UNKNOWN"]
        self.assertEqual(unknown, ["transition conflict"])
        self.assertLessEqual({"effect unconfirmed", "shared safety pause", "factory code changed"},
                             set(PAUSE_REASONS))


class PauseReasonTests(LaunchTestCase):
    def setUp(self):
        super().setUp()
        self.to_spec()

    def test_uncertain_permission_pauses_eligibility_lost_and_shows_the_github_check(self):
        from _nominated_runner import pause_label

        self.set_gh(people={LOGIN: {"id": AUTHOR_ID, "role": None}})  # the permission read answers HTTP 500
        self.not_launched("effect checkpoint refused: permission uncertain", "spec-writer")
        self.assertEqual(self.copilot_calls(), [])
        self.assertEqual(self.paused(), (True, "eligibility lost"))
        self.assertEqual(pause_label("eligibility lost", "permission uncertain"),
                         "GitHub check unavailable or unclear")

    def test_a_deleted_comment_pauses_as_deleted(self):
        self.set_gh(gone=[self.COMMENT])
        result = self.not_launched("effect checkpoint refused: nomination deleted", "spec-writer")
        self.assertNotIn("HTTP", result.stderr)  # gh's own text is matched, never repeated
        self.assertEqual(self.copilot_calls(), [])
        self.assertEqual(self.paused(), (True, "nomination deleted"))

    def test_a_404_of_an_unreadable_repository_pauses_as_unavailable(self):
        self.set_gh(hidden=True)
        result = self.not_launched("effect checkpoint refused: re-fetch unavailable", "spec-writer")
        self.assertNotIn("HTTP", result.stderr)
        self.assertEqual(self.copilot_calls(), [])
        self.assertEqual(self.paused(), (True, "re-fetch unavailable"))

    def test_an_interrupted_launch_pauses_as_unconfirmed_before_it_is_refused(self):
        self.on_copilot(role={"kill": True})
        self.assertNotEqual(self.dispatch("spec-writer").returncode, 0)
        [spec] = self.role_calls()
        name = self.entry("spec-writer", spec, round_number=0)
        self.assertEqual((self.authority()["ledger"], self.paused()), ({name: "started"}, (False, None)))
        self.not_launched("effect checkpoint refused: unconfirmed effect", "spec-writer")
        self.assertEqual(len(self.role_calls()), 1)
        self.assertEqual((self.authority()["ledger"], self.paused()),
                         ({name: "unknown"}, (True, "effect unconfirmed")))


class RecordedLoginTests(LaunchTestCase):
    """The checkpoint asks permission before it re-fetches the comment, and the permission read goes by login."""

    def source(self):
        from _nominated_runner import RecordedSource

        return RecordedSource(REPOSITORY, self.state)

    def test_the_login_recorded_at_receipt_answers_permission_before_any_refetch(self):
        self.assertEqual(self.source().permission(REPOSITORY_ID, AUTHOR_ID), "write")

    def test_an_author_without_a_record_or_under_another_id_is_refused(self):
        with self.assertRaisesRegex(ValidationError, "author login is unavailable"):
            self.source().permission(REPOSITORY_ID, AUTHOR_ID + 1)
        self.set_gh(people={LOGIN: {"id": AUTHOR_ID + 1, "role": "write"}})  # the login now names somebody else
        with self.assertRaisesRegex(ValidationError, "another user"):
            self.source().permission(REPOSITORY_ID, AUTHOR_ID)


if __name__ == "__main__":
    unittest.main()
