"""Named controller, attempt, and recovery scenarios."""

import copy
import re
import tempfile
import threading
import unittest
from pathlib import Path

from _controller import ControllerRefused, FixtureController, InjectedStop
from _intake import FixtureStore, StoreConflict, StoreError, admit_nomination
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


def reopened(directory):
    return FixtureStore(Path(directory).resolve(), REPOSITORY_ID)


def make_world(directory, issue_id=ISSUE_ID, owner="LOCAL"):
    store = create_store(directory)
    original = event(issue_id=issue_id)
    admitted = admitted_job(store, original)
    calls = []
    controller = FixtureController(store, owner, calls.append)
    return store, original, admitted, calls, controller


def attempt_permission(original, job_id, step=1, attempt=1, effect="step", **extra):
    permission = bound_permission(
        original, job_id, effect=effect, step=step, attempt=attempt
    )
    permission.update(extra)
    return permission


class ControllerTests(unittest.TestCase):
    def test_pause_on_permission_loss(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            first = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(first["verdict"], "CONFIRMED")
            revoked = attempt_permission(original, admitted.job_id, step=2)
            revoked["role"] = "read"
            second = controller.dispatch_effect(
                admitted.job_id, original, revoked, {ACTOR_ID},
                observed_ordinal=2,
            )
            self.assertEqual(second["verdict"], "PAUSED")
            self.assertEqual(len(calls), 1)
            job = store.snapshot()["jobs"][admitted.job_id]
            self.assertEqual(job["status"], "PAUSED")
            self.assertEqual(job["pause_reason"], "PERMISSION_LOST")
            self.assertIsNone(job["in_flight"])

    def test_fresh_authorized_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            controller.pause_job(admitted.job_id, 2)
            early = event("00000005", 2)
            early_result = admit_nomination(
                store, early, permission_for(early), {ACTOR_ID}
            )
            self.assertEqual(early_result.verdict, "CONSUMED")
            self.assertFalse(controller.resume_job(
                admitted.job_id, original, {}, permission_for(original), {ACTOR_ID}
            ))

            candidate_event = event("00000006", 3)
            candidate = admit_nomination(
                store, candidate_event, permission_for(candidate_event), {ACTOR_ID}
            )
            self.assertEqual(candidate.verdict, "CANDIDATE")
            self.assertTrue(controller.resume_job(
                admitted.job_id,
                original,
                {"request_id": candidate.request_id, "event": candidate_event},
                permission_for(original),
                {ACTOR_ID},
            ))
            resumed = store.snapshot()["jobs"][admitted.job_id]
            self.assertEqual(resumed["status"], "RUNNING")
            self.assertIsNone(resumed["candidate_id"])
            self.assertTrue(store.snapshot()["requests"][candidate.request_id]["retired"])
            second = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id, step=2),
                {ACTOR_ID},
            )
            self.assertEqual(second["verdict"], "CONFIRMED")
            self.assertEqual(len(calls), 2)

    def test_unknown_outcome(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            result = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            job = store.snapshot()["jobs"][admitted.job_id]
            self.assertEqual(result["verdict"], "UNKNOWN")
            self.assertEqual(job["status"], "PAUSED")
            self.assertEqual(job["result"], "UNKNOWN")
            self.assertEqual(job["in_flight"]["attempt_id"], result["attempt_id"])
            again = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(again["verdict"], "UNKNOWN")
            self.assertEqual(len(calls), 1)

    def test_unbound_effect_permission(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            invalid = [
                attempt_permission(original, admitted.job_id, effect="other"),
                attempt_permission(original, admitted.job_id, step=2),
                attempt_permission(original, admitted.job_id, attempt=2),
                attempt_permission(original, "job-00000001-00000002-00000009-00000004"),
            ]
            for permission in invalid:
                result = controller.dispatch_effect(
                    admitted.job_id, original, permission, {ACTOR_ID}
                )
                self.assertEqual(result["verdict"], "PAUSED")
                self.assertEqual(len(calls), 0)

            positive_directory = tempfile.TemporaryDirectory()
            self.addCleanup(positive_directory.cleanup)
            positive_store, positive_event, positive_job, positive_calls, positive = (
                make_world(positive_directory.name)
            )
            allowed = positive.dispatch_effect(
                positive_job.job_id,
                positive_event,
                attempt_permission(positive_event, positive_job.job_id),
                {ACTOR_ID},
            )
            self.assertEqual(allowed["verdict"], "CONFIRMED")
            self.assertEqual(len(positive_calls), 1)

    def test_bounded_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            first = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="retryable_failure",
            )
            second = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id, attempt=2),
                {ACTOR_ID}, outcome="retryable_failure",
            )
            self.assertNotEqual(first["attempt_id"], second["attempt_id"])
            self.assertEqual(len(calls), 2)
            with self.assertRaises(Exception) as caught:
                controller.dispatch_effect(
                    admitted.job_id, original,
                    attempt_permission(original, admitted.job_id, attempt=3),
                    {ACTOR_ID},
                )
            self.assertEqual(type(caught.exception).__name__, "ControllerRefused")
            self.assertEqual(len(calls), 2)

            for stop_after, expected_calls in (("reservation", 0), ("recorder", 1)):
                crash_dir = tempfile.TemporaryDirectory()
                self.addCleanup(crash_dir.cleanup)
                crash_store, crash_event, crash_job, crash_calls, crash_controller = (
                    make_world(crash_dir.name)
                )
                with self.assertRaises(InjectedStop):
                    crash_controller.dispatch_effect(
                        crash_job.job_id,
                        crash_event,
                        attempt_permission(crash_event, crash_job.job_id),
                        {ACTOR_ID},
                        stop_after=stop_after,
                    )
                reopened_store = reopened(crash_dir.name)
                reopened_controller = FixtureController(
                    reopened_store, "LOCAL", crash_calls.append
                )
                state = reopened_store.snapshot()
                job = state["jobs"][crash_job.job_id]
                self.assertEqual(job["result"], "UNKNOWN")
                self.assertEqual(job["status"], "PAUSED")
                self.assertIsNotNone(job["in_flight"])
                self.assertEqual(len(crash_calls), expected_calls)
                refused = reopened_controller.dispatch_effect(
                    crash_job.job_id,
                    crash_event,
                    attempt_permission(crash_event, crash_job.job_id),
                    {ACTOR_ID},
                )
                self.assertEqual(refused["verdict"], "UNKNOWN")
                self.assertEqual(len(crash_calls), expected_calls)

    def test_unique_attempt_identities(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            first = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="retryable_failure",
            )
            second = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id, attempt=2),
                {ACTOR_ID},
            )
            self.assertRegex(first["attempt_id"],
                             r"^att-00000001-00000002-00000003-00000004-01-01$")
            self.assertRegex(second["attempt_id"],
                             r"^att-00000001-00000002-00000003-00000004-01-02$")
            self.assertNotEqual(first["attempt_id"], second["attempt_id"])
            before = reopened(directory).snapshot()["jobs"][admitted.job_id]["attempts"]
            self.assertEqual([x["attempt_id"] for x in before],
                             [first["attempt_id"], second["attempt_id"]])
            self.assertFalse(controller.observe_result(
                admitted.job_id, second["attempt_id"], "LOCAL", "confirmed"
            ))
            after = reopened(directory).snapshot()["jobs"][admitted.job_id]["attempts"]
            self.assertEqual(before, after)

    def test_late_write_quarantine(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            unresolved = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            before = store.snapshot()
            self.assertFalse(controller.observe_result(
                admitted.job_id, "att-00000001-00000002-00000003-00000004-01-09",
                "ACTIONS", "confirmed",
            ))
            after = store.snapshot()
            self.assertEqual(before, after)
            self.assertEqual(len(calls), 1)
            self.assertEqual(unresolved["attempt_id"],
                             before["jobs"][admitted.job_id]["in_flight"]["attempt_id"])

    def test_controller_contention(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, local = make_world(directory, owner="LOCAL")
            other = event("00000005", 2, issue_id="00000009")
            second_job = admit_nomination(
                store, other, permission_for(other), {ACTOR_ID}
            )
            self.assertEqual(second_job.verdict, "ACCEPTED")
            local.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            before = store.snapshot()
            actions = FixtureController(store, "ACTIONS", calls.append)
            deferred = actions.dispatch_effect(
                second_job.job_id, other,
                attempt_permission(other, second_job.job_id), {ACTOR_ID},
            )
            self.assertEqual(deferred["verdict"], "DEFERRED")
            self.assertEqual(store.snapshot(), before)
            self.assertEqual(len(calls), 1)

            reverse_dir = tempfile.TemporaryDirectory()
            self.addCleanup(reverse_dir.cleanup)
            reverse_store, reverse_event, reverse_job, reverse_calls, actions = (
                make_world(reverse_dir.name, owner="ACTIONS")
            )
            actions.dispatch_effect(
                reverse_job.job_id, reverse_event,
                attempt_permission(reverse_event, reverse_job.job_id),
                {ACTOR_ID}, outcome="unknown",
            )
            local = FixtureController(reverse_store, "LOCAL", reverse_calls.append)
            result = local.dispatch_effect(
                reverse_job.job_id, reverse_event,
                attempt_permission(reverse_event, reverse_job.job_id),
                {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "UNKNOWN")
            self.assertEqual(len(reverse_calls), 1)

    def test_stale_revisions(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            snapshot_a = store.snapshot()
            snapshot_b = store.snapshot()
            store.update(
                lambda state: (None, True),
                expected_revision=snapshot_a["revision"],
            )
            with self.assertRaises(StoreConflict):
                store.update(
                    lambda state: (None, True),
                    expected_revision=snapshot_b["revision"],
                )
            self.assertEqual(len(calls), 0)
            self.assertEqual(store.snapshot()["jobs"][admitted.job_id]["owner"], None)

    def test_state_genesis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            stale_store = FixtureStore(root, REPOSITORY_ID)
            stale_observation = stale_store.observe_virgin(root, REPOSITORY_ID)
            barrier = threading.Barrier(3)
            worker_observations = []
            successes = []
            expected_refusals = []
            worker_errors = []

            def initialize_worker(worker_name):
                passed_barrier = False
                try:
                    worker_store = FixtureStore(root, REPOSITORY_ID)
                    observation = worker_store.observe_virgin(
                        root, REPOSITORY_ID
                    )
                    worker_observations.append(observation)
                    barrier.wait(timeout=5)
                    passed_barrier = True
                    try:
                        worker_store.initialize(observation)
                    except StoreError as exc:
                        if str(exc) != "fixture genesis already consumed":
                            raise
                        expected_refusals.append((worker_name, str(exc)))
                        return
                    worker_store.update(lambda state: (None, True))
                    snapshot = worker_store.snapshot()
                    state_bytes = (root / "state.json").read_bytes()
                    successes.append(
                        (worker_name, worker_store, snapshot, state_bytes)
                    )
                except BaseException as exc:
                    worker_errors.append((worker_name, exc))
                    if not passed_barrier:
                        barrier.abort()

            workers = [
                threading.Thread(
                    target=initialize_worker,
                    args=(f"worker-{index}",),
                    daemon=True,
                )
                for index in (1, 2)
            ]
            for worker in workers:
                worker.start()

            rendezvous_completed = False
            main_errors = []
            try:
                barrier.wait(timeout=5)
                rendezvous_completed = True
            except BaseException as exc:
                main_errors.append(exc)
            finally:
                if not rendezvous_completed:
                    barrier.abort()
                join_errors = []
                for worker in workers:
                    worker.join(timeout=5)
                    try:
                        self.assertFalse(
                            worker.is_alive(),
                            f"{worker.name} did not finish within five seconds",
                        )
                    except AssertionError:
                        join_errors.append(worker.name)
                self.assertFalse(
                    join_errors, "a genesis worker exceeded the five-second join"
                )

            self.assertFalse(main_errors, "main-thread barrier rendezvous failed")
            self.assertFalse(worker_errors, "a genesis worker failed")
            self.assertEqual(len(worker_observations), 2)
            self.assertIsNot(worker_observations[0], worker_observations[1])
            self.assertEqual(len(successes), 1)
            self.assertEqual(len(expected_refusals), 1)
            self.assertEqual(
                expected_refusals[0][1], "fixture genesis already consumed"
            )

            _, winner_store, winner_snapshot, winner_bytes = successes[0]
            self.assertGreater(winner_snapshot["revision"], 0)
            self.assertEqual(winner_store.snapshot(), winner_snapshot)
            self.assertEqual((root / "state.json").read_bytes(), winner_bytes)
            with self.assertRaises(StoreError) as caught:
                stale_store.initialize(stale_observation)
            self.assertEqual(
                str(caught.exception), "fixture genesis already consumed"
            )
            self.assertEqual((root / "state.json").read_bytes(), winner_bytes)
            self.assertEqual(winner_store.snapshot(), winner_snapshot)

        with tempfile.TemporaryDirectory() as empty:
            absent = FixtureStore(Path(empty).resolve(), REPOSITORY_ID)
            with self.assertRaises(StoreError):
                absent.snapshot()

        with tempfile.TemporaryDirectory() as marker_only:
            root = Path(marker_only).resolve()
            observed = FixtureStore.observe_virgin(root, REPOSITORY_ID)
            (root / "genesis-used").write_text("phase05-genesis-used\n")
            incomplete = FixtureStore(root, REPOSITORY_ID)
            with self.assertRaises(StoreError):
                incomplete.initialize(observed)
            self.assertFalse((root / "state.json").exists())

    def test_state_divergence(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            left = store.snapshot()
            right = copy.deepcopy(left)
            right["revision"] += 1
            right["jobs"][admitted.job_id]["owner"] = "ACTIONS"
            left_before = copy.deepcopy(left)
            right_before = copy.deepcopy(right)
            self.assertFalse(controller.detect_divergence(left, right))
            self.assertEqual(left, left_before)
            self.assertEqual(right, right_before)
            self.assertEqual(store.snapshot()["shared_safety"], "DIVERGENCE")
            result = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "PAUSED")
            self.assertEqual(len(calls), 0)

    def test_cas_only_handoff_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            state = store.snapshot()
            store.update(
                lambda value: (None, True),
                expected_revision=state["revision"],
            )
            self.assertEqual(len(calls), 0)
            unbound = permission_for(original)
            result = controller.dispatch_effect(
                admitted.job_id, original, unbound, {ACTOR_ID}
            )
            self.assertEqual(result["verdict"], "PAUSED")
            self.assertEqual(len(calls), 0)
            self.assertEqual(store.snapshot()["jobs"][admitted.job_id]["attempts"], [])

    def test_ambiguous_effect_replay_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            first = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            before = store.snapshot()
            reopened_controller = FixtureController(
                reopened(directory), "LOCAL", calls.append
            )
            second = reopened_controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(second["verdict"], "UNKNOWN")
            self.assertEqual(store.snapshot(), before)
            self.assertEqual(len(calls), 1)
            self.assertEqual(
                store.snapshot()["jobs"][admitted.job_id]["in_flight"]["attempt_id"],
                first["attempt_id"],
            )

    def test_timeout_and_heartbeat_takeover_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            pending = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            stale_signals = {
                "timeout": True,
                "lease_expired": True,
                "heartbeat_at": "synthetic-heartbeat-label",
                "actions_concurrency_available": True,
            }
            contender = FixtureController(store, "ACTIONS", calls.append)

            def assert_unchanged(expected_snapshot, expected_bytes,
                                 expected_attempt_id, expected_attempts,
                                 expected_recorder_calls):
                self.assertEqual(store._state_path.read_bytes(), expected_bytes)
                snapshot = store.snapshot()
                self.assertEqual(snapshot, expected_snapshot)
                job = snapshot["jobs"][admitted.job_id]
                self.assertEqual(job["owner"], "LOCAL")
                self.assertEqual(
                    job["in_flight"]["attempt_id"], expected_attempt_id
                )
                self.assertEqual(job["attempts"], expected_attempts)
                self.assertEqual(len(calls), expected_recorder_calls)

            baseline = contender.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(
                baseline, {"verdict": "UNKNOWN", "reason": "OUTCOME_UNKNOWN"}
            )
            expected_snapshot = store.snapshot()
            expected_bytes = store._state_path.read_bytes()
            expected_job = expected_snapshot["jobs"][admitted.job_id]
            expected_attempt_id = pending["attempt_id"]
            expected_attempts = copy.deepcopy(expected_job["attempts"])
            expected_recorder_calls = len(calls)
            self.assertEqual(expected_job["owner"], "LOCAL")
            self.assertEqual(
                expected_job["in_flight"]["attempt_id"], expected_attempt_id
            )
            self.assertEqual(len(expected_attempts), 1)

            for field, value in stale_signals.items():
                with self.subTest(field=field):
                    result = contender.dispatch_effect(
                        admitted.job_id, original,
                        attempt_permission(original, admitted.job_id),
                        {ACTOR_ID}, stale_observations={field: value},
                    )
                    self.assertEqual(result, baseline)
                    assert_unchanged(
                        expected_snapshot, expected_bytes, expected_attempt_id,
                        expected_attempts, expected_recorder_calls,
                    )

            together = contender.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                stale_observations=stale_signals,
            )
            self.assertEqual(together, baseline)
            assert_unchanged(
                expected_snapshot, expected_bytes, expected_attempt_id,
                expected_attempts, expected_recorder_calls,
            )

            invalid_observations = [
                None,
                [],
                "not-a-dict",
                1,
                (),
                {},
                {"unknown": True},
                {"timeout": 1},
                {"lease_expired": "true"},
                {"actions_concurrency_available": 1},
                {"heartbeat_at": ""},
                {"heartbeat_at": None},
                {"heartbeat_at": "x" * 65},
            ]
            for observations in invalid_observations:
                with self.subTest(observations=type(observations).__name__):
                    with self.assertRaises(ControllerRefused):
                        contender.dispatch_effect(
                            admitted.job_id, original,
                            attempt_permission(original, admitted.job_id),
                            {ACTOR_ID}, stale_observations=observations,
                        )
                    assert_unchanged(
                        expected_snapshot, expected_bytes, expected_attempt_id,
                        expected_attempts, expected_recorder_calls,
                    )

    def test_job_failure_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            first_event = event()
            first_job = admitted_job(store, first_event)
            second_event = event("00000005", 2, issue_id="00000009")
            second_job = admit_nomination(
                store, second_event, permission_for(second_event), {ACTOR_ID}
            )
            calls = []
            controller = FixtureController(store, "LOCAL", calls.append)
            first = controller.dispatch_effect(
                first_job.job_id, first_event,
                attempt_permission(first_event, first_job.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            deferred = controller.dispatch_effect(
                second_job.job_id, second_event,
                attempt_permission(second_event, second_job.job_id), {ACTOR_ID},
            )
            self.assertEqual(deferred["verdict"], "DEFERRED")
            self.assertEqual(len(calls), 1)
            self.assertTrue(controller.observe_result(
                first_job.job_id, first["attempt_id"], "LOCAL", "retryable_failure"
            ))
            result = controller.dispatch_effect(
                second_job.job_id, second_event,
                attempt_permission(second_event, second_job.job_id), {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "CONFIRMED")
            self.assertEqual(len(calls), 2)
            active = [
                job for job in store.snapshot()["jobs"].values()
                if job["status"] == "EXECUTING" or job["in_flight"] is not None
            ]
            self.assertLessEqual(len(active), 1)

    def test_shared_authority_pause(self):
        for reason in ("AUTHORITY_UNKNOWN", "REPOSITORY_SAFETY_UNKNOWN"):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                store, original, admitted, calls, controller = make_world(directory)
                controller.set_shared_safety(reason)
                state = store.snapshot()
                self.assertEqual(state["shared_safety"], reason)
                self.assertEqual(state["jobs"][admitted.job_id]["status"], "PAUSED")
                result = controller.dispatch_effect(
                    admitted.job_id, original,
                    attempt_permission(original, admitted.job_id), {ACTOR_ID},
                )
                self.assertEqual(result["verdict"], "PAUSED")
                self.assertEqual(len(calls), 0)

    def test_wake_up_only_reconciliation(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            pending = controller.dispatch_effect(
                admitted.job_id, original,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
                outcome="unknown",
            )
            controller.add_hints([
                pending["attempt_id"],
                "att-00000001-00000002-00000003-00000004-01-99",
            ])
            before = store.snapshot()
            first = controller.reconcile_wake_up()
            reopened_controller = FixtureController(
                reopened(directory), "ACTIONS", calls.append
            )
            second = reopened_controller.reconcile_wake_up()
            empty = reopened_controller.reconcile_wake_up()
            after = store.snapshot()
            self.assertEqual(first["outcome"], "UNKNOWN")
            self.assertTrue(first["remaining"])
            self.assertEqual(second["outcome"], "UNKNOWN")
            self.assertFalse(second["remaining"])
            self.assertEqual(empty["outcome"], "EMPTY")
            self.assertEqual(before, after)
            self.assertEqual(len(calls), 1)

    def test_edited_original_blocks_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            edited = copy.deepcopy(original)
            edited["comment"]["body"] = "/factory run edited"
            result = controller.dispatch_effect(
                admitted.job_id, edited,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "PAUSED")
            self.assertEqual(len(calls), 0)

            candidate_event = event("00000005", 2)
            controller.pause_job(admitted.job_id, 1)
            candidate = admit_nomination(
                store, candidate_event, permission_for(candidate_event), {ACTOR_ID}
            )
            self.assertEqual(candidate.verdict, "CANDIDATE")
            self.assertFalse(controller.resume_job(
                admitted.job_id, edited,
                {"request_id": candidate.request_id, "event": candidate_event},
                permission_for(original), {ACTOR_ID},
            ))
            self.assertEqual(len(calls), 0)

    def test_deleted_original_blocks_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            store, original, admitted, calls, controller = make_world(directory)
            deleted = copy.deepcopy(original)
            deleted["deleted"] = True
            result = controller.dispatch_effect(
                admitted.job_id, deleted,
                attempt_permission(original, admitted.job_id), {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "PAUSED")
            self.assertEqual(len(calls), 0)

            candidate_event = event("00000005", 2)
            controller.pause_job(admitted.job_id, 1)
            candidate = admit_nomination(
                store, candidate_event, permission_for(candidate_event), {ACTOR_ID}
            )
            self.assertEqual(candidate.verdict, "CANDIDATE")
            self.assertFalse(controller.resume_job(
                admitted.job_id, deleted,
                {"request_id": candidate.request_id, "event": candidate_event},
                permission_for(original), {ACTOR_ID},
            ))
            self.assertEqual(len(calls), 0)


if __name__ == "__main__":
    unittest.main()
