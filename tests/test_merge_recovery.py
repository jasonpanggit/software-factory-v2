"""Offline recovery of an already-ready PR's simulated merge commit."""

import copy
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "factory" / "bin"))
import _merge_recovery as merge
from _validation_state import ValidationError, new_run, propose, read_run, save_run


class MergeRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "run.json"
        for target in ("socket.socket", "subprocess.Popen"):
            guard = patch(target, side_effect=AssertionError("real transport invoked"))
            guard.start()
            self.addCleanup(guard.stop)
        self.reset_fixture()

    def reset_fixture(self):
        run = new_run("example/sandbox", "operator", 1, "gpt-6-luna", "main",
                      {"name": "checks", "app_id": 42})
        run.update(version=3, merge_recovery=True)
        run["scenarios"][run["scenario"]]["job"] = "001-fixture"
        details = {"pr": 9, "head": "a" * 40, "base_sha": "b" * 40,
                   "actor_type": "User", "actor_id": 7, "checks_digest": "c" * 64,
                   "review_digest": "d" * 64, "method": "merge"}
        action = propose(run, "merge-ready", run["scenario"], {**details, "job": "001-fixture"})
        self.approval = {"approved": True, "action_id": action["id"], "digest": action["digest"]}
        save_run(self.path, run)
        self.observed = {**details, "repository": "example/sandbox", "base_ref": "refs/heads/main",
                         "state": "OPEN", "draft": False}
        self.read = Mock(side_effect=self.remote_read)
        self.write = Mock(side_effect=self.write_then_lose_response)

    def remote_read(self, repository, pr, ref):
        self.assertEqual((repository, pr, ref), ("example/sandbox", 9, "refs/heads/main"))
        return copy.deepcopy(self.observed)

    def apply_merge(self, expected, *, attempt):
        active = read_run(self.path)["active"]
        self.assertEqual((active["id"], active["digest"]), (attempt, self.approval["digest"]))
        self.assertEqual(self.observed, {**expected, "state": "OPEN", "draft": False})
        pr = {key: expected[key] for key in ("repository", "pr", "head", "base_ref")}
        commit, tip = "e" * 40, "f" * 40
        self.observed = {
            "pr": {**pr, "state": "MERGED"}, "commit": commit, "tip": tip,
            "events": [{**pr, "id": "event_9", "commit": commit, "actor_type": "User", "actor_id": 7}],
            "parents": ["b" * 40, "a" * 40],
            "ancestry": {"repository": "example/sandbox", "ref": "refs/heads/main",
                         "ancestor": commit, "tip": tip, "contains": True},
        }

    def write_then_lose_response(self, *args, **kwargs):
        self.apply_merge(*args, **kwargs)
        raise ConnectionError("synthetic lost response")

    def start(self):
        return merge.merge_ready(self.path, self.approval, self.write, self.read)

    def resume(self):
        return merge.reconcile_merge(self.path, self.read)

    def assert_confirmed(self, provenance="reconciled"):
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["status"], len(run["history"]), run["blocker"]),
                         (1, "PAUSED", 1, None))
        self.assertEqual(run["history"][0]["id"], self.approval["action_id"])
        evidence = run["history"][0]["merge_confirmation"]
        self.assertEqual((evidence["event"], evidence["commit"], evidence["tip"],
                          evidence["provenance"]), ("event_9", "e" * 40, "f" * 40, provenance))

    def test_lost_response_and_competing_resume_with_later_target_tip(self):
        self.assertEqual(self.start(), "merge-dispatch-unconfirmed")
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(lambda _: self.resume(), range(2))),
                             ["merge-confirmed"] * 2)
        self.assertEqual(self.resume(), "merge-confirmed")
        self.assert_confirmed()
        self.assertEqual(self.read.call_count, 2)
        self.write.assert_called_once()

    def test_missing_or_inexact_evidence_blocks_without_replay(self):
        self.start()
        good = self.observed
        event = good["events"][0]
        for observed in (
            {"pr": good["pr"]}, {**good, "events": []}, {**good, "events": [event, event]},
            {**good, "events": [{**event, "actor_id": 8}]},
            {**good, "events": [{**event, "actor_type": "Bot"}]},
            {**good, "events": [{**event, "id": "malformed event"}]},
            {**good, "commit": good["parents"][1]}, {**good, "tip": "f" * 64},
            {**good, "pr": {**good["pr"], "state": "OPEN"}},
            {**good, "pr": {**good["pr"], "head": "c" * 40}},
            {**good, "parents": ["c" * 40, "a" * 40]},
            {**good, "parents": list(reversed(good["parents"]))},
            {**good, "ancestry": {**good["ancestry"], "contains": False}},
            {**good, "ancestry": {**good["ancestry"], "tip": "c" * 40}},
            {**good, "ancestry": {**good["ancestry"], "ref": "refs/heads/other"}},
        ):
            with self.subTest(observed=observed):
                self.observed = observed
                self.assertEqual(self.resume(), "merge-evidence-unconfirmed")
                self.assertEqual(read_run(self.path)["cursor"], 0)
        self.read.side_effect = TimeoutError("synthetic timeout")
        self.assertEqual(self.resume(), "merge-evidence-unavailable")
        self.assertEqual(read_run(self.path)["history"], [])
        with self.assertRaises(ValidationError):
            self.start()
        self.write.assert_called_once()

    def test_preflight_requires_exact_approval_and_ready_head_checks(self):
        with self.assertRaisesRegex(ValidationError, "approval does not match"):
            merge.merge_ready(self.path, {**self.approval, "digest": "other"}, self.write, self.read)
        self.read.assert_not_called()
        for changes in ({"draft": 0}, {"draft": True}, {"checks_digest": "e" * 64},
                        {"review_digest": "e" * 64}, {"base_sha": "c" * 40}, {"head": "c" * 40}):
            with self.subTest(changes=changes):
                self.reset_fixture()
                self.observed.update(changes)
                self.assertEqual(self.start(), "merge-preconditions-unconfirmed")
                self.write.assert_not_called()
                self.assertEqual(read_run(self.path)["cursor"], 0)

    def test_crash_after_intent_before_dispatch_cannot_replay(self):
        def stop_after_intent(path, run):
            save_run(path, run)
            raise SystemExit

        with patch.object(merge, "save_run", side_effect=stop_after_intent):
            with self.assertRaises(SystemExit):
                self.start()
        self.assertEqual(self.resume(), "merge-evidence-unconfirmed")
        with self.assertRaises(ValidationError):
            self.start()
        self.write.assert_not_called()

    def test_process_death_after_fake_merge_releases_lock(self):
        remote = self.path.with_suffix(".remote")
        pid = os.fork()
        if pid == 0:
            try:
                def write_then_die(*args, **kwargs):
                    self.apply_merge(*args, **kwargs)
                    remote.write_text(json.dumps(self.observed))
                    os._exit(41)

                merge.merge_ready(self.path, self.approval, write_then_die, self.read)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 41)
        self.assertEqual(read_run(self.path)["status"], "RUNNING")
        self.observed = json.loads(remote.read_text())
        self.assertEqual(self.resume(), "merge-confirmed")
        self.assert_confirmed()
        self.write.assert_not_called()

    def test_interrupted_confirmation_advances_only_once(self):
        self.start()
        with patch.object(merge, "save_run", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.resume()
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["history"]), (0, []))
        self.assertEqual(self.resume(), "merge-confirmed")
        self.assert_confirmed()
        self.write.assert_called_once()

    def test_direct_confirmation_and_legacy_refusal(self):
        self.write.side_effect = self.apply_merge
        self.assertEqual(self.start(), "merge-confirmed")
        self.assert_confirmed("direct")
        run = read_run(self.path)
        del run["merge_recovery"]
        save_run(self.path, run)
        with self.assertRaisesRegex(ValidationError, "not enabled"):
            self.resume()
        self.write.assert_called_once()
