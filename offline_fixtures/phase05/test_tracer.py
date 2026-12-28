"""One bounded synthetic nomination-to-result tracer."""

import tempfile
import unittest
from pathlib import Path

from _controller import FixtureController
from _intake import FixtureStore, admit_nomination
from _projection import project_job
from _report import run_case


REPOSITORY_ID = "00000001"
ISSUE_ID = "00000002"
COMMENT_ID = "00000003"
ACTOR_ID = "00000004"


def event(comment_id=COMMENT_ID, ordinal=1, body="/factory run", actor_id=ACTOR_ID,
          issue_id=ISSUE_ID):
    return {
        "event_name": "issue_comment",
        "action": "created",
        "repository_id": REPOSITORY_ID,
        "issue": {"id": issue_id},
        "comment": {
            "id": comment_id,
            "body": body,
            "author_id": actor_id,
        },
        "actor_id": actor_id,
        "created_ordinal": ordinal,
    }


def permission_for(source, **bound):
    evidence = {
        "state": "known",
        "repository_id": source["repository_id"],
        "issue_id": source["issue"]["id"],
        "actor_id": source["actor_id"],
        "role": "write",
    }
    evidence.update(bound)
    return evidence


def create_store(directory, target_id=REPOSITORY_ID):
    directory = Path(directory).resolve()
    store = FixtureStore(directory, target_id)
    observation = FixtureStore.observe_virgin(directory, target_id)
    store.initialize(observation)
    return store


def admitted_job(store, source=None):
    source = source or event()
    result = admit_nomination(
        store, source, permission_for(source), {ACTOR_ID}
    )
    if result.verdict != "ACCEPTED":
        raise AssertionError("fixture nomination was not accepted")
    return result


def bound_permission(source, job_id, effect="step", step=1, attempt=1):
    return permission_for(
        source,
        job_id=job_id,
        effect=effect,
        step=step,
        attempt=attempt,
        allowlisted=True,
    )


class _HappyPath(unittest.TestCase):
    def runTest(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            source = event()
            admitted = admitted_job(store, source)
            calls = []
            controller = FixtureController(store, "LOCAL", calls.append)
            result = controller.dispatch_effect(
                admitted.job_id,
                source,
                bound_permission(source, admitted.job_id),
                {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "CONFIRMED")
            self.assertEqual(len(calls), 1)

            state = store.snapshot()
            self.assertEqual(state["requests"][admitted.request_id]["id"],
                             admitted.request_id)
            self.assertEqual(state["jobs"][admitted.job_id]["step"], 1)
            self.assertEqual(state["jobs"][admitted.job_id]["stage"], "EXECUTING")
            projected = project_job(
                "LOCAL",
                {"stage": "EXECUTING", "heartbeat_at": "2026-01-01T00:05:00Z"},
                "2026-01-01T00:05:00Z",
                "SUCCESS_DATA",
                "2026-01-01T00:05:00Z",
            )
            self.assertEqual(projected["liveness"], "LIVE")
            self.assertEqual(projected["last_known_stage"], "EXECUTING")


class _DeliberatelyWrongExpectation(unittest.TestCase):
    def runTest(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            source = event()
            admitted = admitted_job(store, source)
            calls = []
            controller = FixtureController(store, "LOCAL", calls.append)
            result = controller.dispatch_effect(
                admitted.job_id,
                source,
                bound_permission(source, admitted.job_id),
                {ACTOR_ID},
            )
            self.assertEqual(result["verdict"], "REFUSED")
            self.assertEqual(len(calls), 1)


class TracerTests(unittest.TestCase):
    def test_end_to_end_verdicts(self):
        passing = run_case(_HappyPath())
        failing = run_case(_DeliberatelyWrongExpectation())
        self.assertEqual(passing.verdict(), "PASS")
        self.assertEqual(passing.reason(), "ASSERTIONS_PASSED")
        self.assertEqual(failing.verdict(), "FAIL")
        self.assertEqual(failing.reason(), "ASSERTION_FAILED")
        self.assertEqual(len(passing.started), 1)
        self.assertEqual(len(passing.completed), 1)
        self.assertEqual(len(failing.started), 1)
        self.assertEqual(len(failing.completed), 1)


if __name__ == "__main__":
    unittest.main()
