"""Named exact-head and synthetic projection scenarios."""

import copy
import json
import unittest
from unittest.mock import patch

from _projection import PROJECTION_KEYS, evaluate_head_gate, project_job


NOW = "2026-01-01T00:05:00Z"
HEAD = "a" * 40
CHECK_NAME = "fixture-required-check"
CHECK_SOURCE = "fixture-checks"


def evidence(head=HEAD, check_sha=None, review_sha=None, policy_sha=None):
    return {
        "check": {
            "sha": check_sha or head,
            "name": CHECK_NAME,
            "source": CHECK_SOURCE,
            "conclusion": "success",
        },
        "review": {
            "sha": review_sha or head,
            "independent": True,
            "decision": "approved",
        },
        "policy": {
            "sha": policy_sha or head,
            "allowed": True,
        },
    }


def projection(host="LOCAL", heartbeat=NOW, source_status="SUCCESS_DATA",
               source_at=NOW, last_success=None, stage="EXECUTING"):
    return project_job(
        host,
        {"stage": stage, "heartbeat_at": heartbeat},
        NOW,
        source_status,
        source_at,
        last_success,
    )


class ProjectionTests(unittest.TestCase):
    def test_stale_head_evidence(self):
        for host in ("LOCAL", "ACTIONS"):
            self.assertTrue(evaluate_head_gate(
                HEAD, evidence(), CHECK_NAME, CHECK_SOURCE
            ), host)
            invalid = [
                evidence(check_sha="b" * 40),
                evidence(review_sha="b" * 40),
                evidence(policy_sha="b" * 40),
                {},
                {**evidence(), "review": None},
                {**evidence(), "check": {**evidence()["check"], "conclusion": "failure"}},
                {**evidence(), "review": {**evidence()["review"], "decision": "dismissed"}},
            ]
            for candidate in invalid:
                self.assertFalse(evaluate_head_gate(
                    HEAD, candidate, CHECK_NAME, CHECK_SOURCE
                ), host)
            wrong_source = evidence()
            wrong_source["check"]["source"] = "other"
            self.assertFalse(evaluate_head_gate(
                HEAD, wrong_source, CHECK_NAME, CHECK_SOURCE
            ), host)
            wrong_name = evidence()
            wrong_name["check"]["name"] = "other"
            self.assertFalse(evaluate_head_gate(
                HEAD, wrong_name, CHECK_NAME, CHECK_SOURCE
            ), host)
            same_party = evidence()
            same_party["review"]["independent"] = False
            self.assertFalse(evaluate_head_gate(
                HEAD, same_party, CHECK_NAME, CHECK_SOURCE
            ), host)
            no_policy = evidence()
            no_policy["policy"]["allowed"] = False
            self.assertFalse(evaluate_head_gate(
                HEAD, no_policy, CHECK_NAME, CHECK_SOURCE
            ), host)
            self.assertFalse(evaluate_head_gate(
                "not-a-sha", evidence(), CHECK_NAME, CHECK_SOURCE
            ), host)
            missing_name = evidence()
            del missing_name["check"]["name"]
            self.assertFalse(evaluate_head_gate(HEAD, missing_name, None, CHECK_SOURCE))

    def test_successful_empty(self):
        current = projection(
            source_status="SUCCESS_EMPTY",
            source_at=NOW,
            last_success=NOW,
            stage=None,
        )
        self.assertEqual(current["source_status"], "SUCCESS_EMPTY")
        self.assertFalse(current["stale_source"])
        self.assertIsNone(current["last_known_stage"])
        old = project_job(
            "LOCAL", {"stage": "EXECUTING", "heartbeat_at": NOW},
            "2026-01-01T00:05:01Z", "SUCCESS_EMPTY",
            "2026-01-01T00:00:00Z",
        )
        self.assertTrue(old["stale_source"])
        self.assertEqual(old["source_age_seconds"], 301)

    def test_stale_source(self):
        result = project_job(
            "ACTIONS",
            {"stage": "EXECUTING", "heartbeat_at": NOW},
            "2026-01-01T00:05:01Z",
            "SUCCESS_DATA",
            "2026-01-01T00:00:00Z",
        )
        self.assertEqual(result["source_status"], "SUCCESS_DATA")
        self.assertEqual(result["source_age_seconds"], 301)
        self.assertTrue(result["stale_source"])
        self.assertEqual(result["liveness"], "LIVE")

    def test_unavailable_source(self):
        no_cache = project_job(
            "LOCAL", {"stage": "INTAKE", "heartbeat_at": NOW},
            NOW, "UNAVAILABLE",
        )
        self.assertEqual(no_cache["source_status"], "UNAVAILABLE")
        self.assertIsNone(no_cache["source_age_seconds"])
        self.assertIsNone(no_cache["stale_source"])
        stale_cache = project_job(
            "LOCAL", {"stage": "INTAKE", "heartbeat_at": NOW},
            "2026-01-01T00:05:01Z", "UNAVAILABLE",
            last_success_at="2026-01-01T00:00:00Z",
        )
        self.assertEqual(stale_cache["source_status"], "UNAVAILABLE")
        self.assertEqual(stale_cache["source_age_seconds"], 301)
        self.assertTrue(stale_cache["stale_source"])
        for invalid in (None, "bad", "2026-01-01T00:05:02Z",
                        "2026-01-01T00:05:00+00:00"):
            result = project_job(
                "LOCAL", {"stage": "INTAKE", "heartbeat_at": NOW},
                NOW, "SUCCESS_DATA", invalid,
            )
            self.assertEqual(result["source_status"], "UNAVAILABLE")
            self.assertIsNone(result["source_age_seconds"])
            self.assertIsNone(result["source_refreshed_at"])
            self.assertIsNone(result["stale_source"])
        cached = projection(source_at="bad", last_success=NOW)
        self.assertEqual(cached["source_status"], "UNAVAILABLE")
        self.assertEqual(cached["source_refreshed_at"], NOW)
        self.assertFalse(cached["stale_source"])

    def test_active_job_liveness(self):
        live = project_job(
            "LOCAL", {"stage": "EXECUTING", "heartbeat_at": "2026-01-01T00:04:59Z"},
            NOW, "UNAVAILABLE",
        )
        self.assertEqual(live["liveness"], "LIVE")
        self.assertEqual(live["heartbeat_age_seconds"], 1)
        for invalid in (None, "bad", "2026-01-01T00:05:01Z",
                        "2026-01-01T00:05:00+00:00", "٢٠٢٦-01-01T00:05:00Z"):
            unknown = project_job(
                "ACTIONS", {"stage": "EXECUTING", "heartbeat_at": invalid},
                NOW, "SUCCESS_EMPTY", NOW,
            )
            self.assertEqual(unknown["liveness"], "UNKNOWN")
            self.assertIsNone(unknown["heartbeat_at"])
            self.assertIsNone(unknown["heartbeat_age_seconds"])
            self.assertFalse(unknown["stale_source"])

    def test_five_minute_heartbeat_and_source_boundary(self):
        at_300 = project_job(
            "LOCAL", {"stage": "GATE", "heartbeat_at": "2026-01-01T00:00:00Z"},
            NOW, "SUCCESS_DATA", "2026-01-01T00:00:00Z",
        )
        self.assertEqual(at_300["heartbeat_age_seconds"], 300)
        self.assertEqual(at_300["source_age_seconds"], 300)
        self.assertEqual(at_300["liveness"], "LIVE")
        self.assertFalse(at_300["stale_source"])

        source_301 = project_job(
            "LOCAL", {"stage": "GATE", "heartbeat_at": "2026-01-01T00:00:00Z"},
            NOW, "SUCCESS_DATA", "2025-12-31T23:59:59Z",
        )
        self.assertEqual(source_301["heartbeat_age_seconds"], 300)
        self.assertEqual(source_301["source_age_seconds"], 301)
        self.assertEqual(source_301["liveness"], "LIVE")
        self.assertTrue(source_301["stale_source"])

        heartbeat_301 = project_job(
            "ACTIONS", {"stage": "GATE", "heartbeat_at": "2026-01-01T00:00:00Z"},
            "2026-01-01T00:05:01Z", "SUCCESS_DATA", "2026-01-01T00:00:01Z",
        )
        self.assertEqual(heartbeat_301["heartbeat_age_seconds"], 301)
        self.assertEqual(heartbeat_301["source_age_seconds"], 300)
        self.assertEqual(heartbeat_301["liveness"], "STALE")
        self.assertFalse(heartbeat_301["stale_source"])
        both_301 = project_job(
            "LOCAL", {"stage": "GATE", "heartbeat_at": "2026-01-01T00:00:00Z"},
            "2026-01-01T00:05:01Z", "SUCCESS_DATA", "2026-01-01T00:00:00Z",
        )
        self.assertEqual(both_301["liveness"], "STALE")
        self.assertTrue(both_301["stale_source"])
        for invalid in (None, "bad"):
            missing = projection(source_at=invalid, heartbeat=invalid)
            self.assertEqual(missing["source_status"], "UNAVAILABLE")
            self.assertIsNone(missing["stale_source"])
            self.assertEqual(missing["liveness"], "UNKNOWN")

    def test_last_known_stage(self):
        for host in ("LOCAL", "ACTIONS"):
            saved = {
                "stage": "EXECUTING",
                "heartbeat_at": "2026-01-01T00:00:00Z",
                "comment": "SENTINEL_COMMENT",
                "url": "https://invalid.example/SENTINEL_URL",
                "diagnostic": "SENTINEL_DIAGNOSTIC",
                "path": "SENTINEL_PATH",
                "nested": {"comment": "NESTED_SENTINEL", "path": "NESTED_PATH"},
            }
            with patch("_controller.FixtureController.dispatch_effect") as dispatch:
                for heartbeat, liveness in ((saved["heartbeat_at"], "STALE"), (None, "UNKNOWN")):
                    saved["heartbeat_at"] = heartbeat
                    before = copy.deepcopy(saved)
                    result = project_job(
                        host, saved, "2026-01-01T00:05:01Z", "UNAVAILABLE",
                    )
                    serialized = json.dumps(result, sort_keys=True)
                    self.assertEqual(set(result), PROJECTION_KEYS)
                    self.assertEqual(result["host"], host)
                    self.assertEqual(result["last_known_stage"], "EXECUTING")
                    self.assertEqual(result["liveness"], liveness)
                    self.assertEqual(saved, before)
                    for sentinel in (
                            "SENTINEL_COMMENT", "SENTINEL_URL", "SENTINEL_DIAGNOSTIC",
                            "SENTINEL_PATH", "NESTED_SENTINEL", "NESTED_PATH"):
                        self.assertNotIn(sentinel, serialized)
                dispatch.assert_not_called()
        invalid = projection(stage={"value": "SENTINEL_STAGE"}, source_status=["bad"])
        self.assertIsNone(invalid["last_known_stage"])
        self.assertEqual(invalid["source_status"], "UNAVAILABLE")

        local = projection("LOCAL")
        actions = projection("ACTIONS")
        self.assertEqual(
            {key: value for key, value in local.items() if key != "host"},
            {key: value for key, value in actions.items() if key != "host"},
        )


if __name__ == "__main__":
    unittest.main()
