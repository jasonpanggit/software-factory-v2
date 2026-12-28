"""Offline recovery of an approved synthetic draft-to-ready transition."""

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
import _ready_recovery as ready
from _validation_state import ValidationError, new_run, propose, read_run, save_run


class ReadyRecoveryTests(unittest.TestCase):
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
        run.update(version=3, ready_recovery=True)
        run["scenarios"][run["scenario"]]["job"] = "001-fixture"
        self.identity = {"repository": "example/sandbox", "pr_id": "PR_fixture",
                         "head": "a" * 40, "base": "main"}
        self.actor = {"actor_type": "User", "actor_id": 7}
        action = propose(run, "mark-ready", run["scenario"],
                         {"job": "001-fixture", "pr_id": "PR_fixture", "head": "a" * 40,
                          "boundary": 10, **self.actor})
        self.approval = {"approved": True, "action_id": action["id"], "digest": action["digest"]}
        save_run(self.path, run)
        self.snapshot = {"complete": True, "boundary": 10, "events": [],
                         "pr": {**self.identity, "state": "OPEN", "draft": True}}
        self.read = Mock(side_effect=self.remote_read)
        self.write = Mock(side_effect=self.write_then_lose_response)

    def remote_read(self, repository, pr_id, boundary):
        self.assertEqual((repository, pr_id, boundary), ("example/sandbox", "PR_fixture", 10))
        return copy.deepcopy(self.snapshot)

    def apply_ready(self, expected, *, attempt):
        action = read_run(self.path)["active"]
        self.assertEqual((action["id"], action["digest"]), (attempt, self.approval["digest"]))
        self.assertEqual(expected, {**self.identity, **self.actor, "boundary": 10})
        self.snapshot["pr"]["draft"] = False
        self.snapshot["events"] = [{**self.identity, **self.actor, "kind": "ready", "sequence": 11}]

    def write_then_lose_response(self, *args, **kwargs):
        self.apply_ready(*args, **kwargs)
        raise ConnectionError("synthetic lost response")

    def start(self):
        return ready.mark_ready(self.path, self.approval, self.write, self.read)

    def resume(self):
        return ready.reconcile_ready(self.path, self.read)

    def assert_confirmed(self, provenance="reconciled"):
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["status"], len(run["history"]), run["blocker"]),
                         (1, "PAUSED", 1, None))
        action = run["history"][0]
        self.assertEqual(action["id"], self.approval["action_id"])
        self.assertEqual((action["ready_confirmation"]["sequence"],
                          action["ready_confirmation"]["provenance"]), (11, provenance))

    def test_lost_response_with_repeated_and_competing_resumes(self):
        self.assertEqual(self.start(), "ready-dispatch-unconfirmed")
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(lambda _: self.resume(), range(2))),
                             ["ready-confirmed"] * 2)
        self.assertEqual(self.resume(), "ready-confirmed")
        self.assert_confirmed()
        self.write.assert_called_once()
        self.assertEqual(self.read.call_count, 2)

    def test_rejects_stale_or_contradictory_observations(self):
        self.start()
        good = self.snapshot
        event = good["events"][0]
        for changes in (
            {"events": []}, {"events": [{**event, "sequence": 10}]},
            {"events": [{**event, "actor_type": "Bot"}]},
            {"events": [{**event, "actor_id": 8}]},
            {"events": [{**event, "head": "b" * 40}]},
            {"events": [event, {**event, "kind": "draft", "sequence": 12},
                        {**event, "sequence": 13}]},
            {"pr": {**good["pr"], "state": "MERGED"}},
            {"pr": {**good["pr"], "state": "CLOSED"}},
            {"pr": {**good["pr"], "draft": True}},
            {"pr": {**good["pr"], "pr_id": "PR_other"}},
            {"pr": {**good["pr"], "base": "other"}},
            {"boundary": 11},
        ):
            with self.subTest(changes=changes):
                self.snapshot = {**good, **changes}
                self.assertEqual(self.resume(), "ready-evidence-unconfirmed")
                self.assertEqual(read_run(self.path)["cursor"], 0)
        self.snapshot = {**good, "complete": False}
        self.assertEqual(self.resume(), "ready-evidence-unavailable")
        self.read.side_effect = TimeoutError("synthetic timeout")
        self.assertEqual(self.resume(), "ready-evidence-unavailable")
        self.assertEqual(read_run(self.path)["history"], [])
        with self.assertRaises(ValidationError):
            self.start()
        self.write.assert_called_once()

    def test_preflight_rejects_wrong_receipt_and_later_event(self):
        earlier_receipt = self.approval
        self.reset_fixture()
        with self.assertRaisesRegex(ValidationError, "approval does not match"):
            ready.mark_ready(self.path, earlier_receipt, self.write, self.read)
        self.read.assert_not_called()
        self.snapshot["events"] = [{"sequence": 11}]
        self.assertEqual(self.start(), "ready-evidence-unconfirmed")
        self.assertEqual(read_run(self.path)["cursor"], 0)
        self.write.assert_not_called()

    def test_intent_crashes_before_dispatch_do_not_repeat_a_write(self):
        for persisted in (False, True):
            with self.subTest(persisted=persisted):
                self.reset_fixture()

                def interrupt(path, run):
                    if persisted:
                        save_run(path, run)
                    raise SystemExit

                with patch.object(ready, "save_run", side_effect=interrupt):
                    with self.assertRaises(SystemExit):
                        self.start()
                if persisted:
                    self.assertEqual(self.resume(), "ready-evidence-unconfirmed")
                    with self.assertRaises(ValidationError):
                        self.start()
                else:
                    self.assertIsNotNone(read_run(self.path)["pending"])
                self.write.assert_not_called()

    def test_crash_during_confirmation_does_not_double_advance(self):
        self.start()
        with patch.object(ready, "save_run", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.resume()
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["history"]), (0, []))
        self.assertEqual(self.resume(), "ready-confirmed")
        self.assert_confirmed()
        self.write.assert_called_once()

    def test_owner_death_after_fake_write_releases_lock(self):
        remote = self.path.with_suffix(".remote")
        pid = os.fork()
        if pid == 0:
            try:
                def write_then_die(*args, **kwargs):
                    self.apply_ready(*args, **kwargs)
                    remote.write_text(json.dumps(self.snapshot))
                    os._exit(41)

                ready.mark_ready(self.path, self.approval, write_then_die, self.read)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 41)
        self.assertEqual(read_run(self.path)["status"], "RUNNING")
        self.snapshot = json.loads(remote.read_text())
        self.assertEqual(self.resume(), "ready-confirmed")
        self.assert_confirmed()
        self.write.assert_not_called()

    def test_direct_confirmation_and_legacy_refusal(self):
        self.write.side_effect = self.apply_ready
        self.assertEqual(self.start(), "ready-confirmed")
        self.assert_confirmed("direct")
        run = read_run(self.path)
        del run["ready_recovery"]
        save_run(self.path, run)
        with self.assertRaisesRegex(ValidationError, "not enabled"):
            self.resume()
        self.write.assert_called_once()

    def test_lagged_read_can_recover_without_replaying_ready(self):
        draft_snapshot = copy.deepcopy(self.snapshot)
        self.start()
        ready_snapshot = self.snapshot
        self.snapshot = draft_snapshot
        self.assertEqual(self.resume(), "ready-evidence-unconfirmed")
        self.assertEqual(read_run(self.path)["cursor"], 0)
        self.snapshot = ready_snapshot
        self.assertEqual(self.resume(), "ready-confirmed")
        self.assert_confirmed()
        self.write.assert_called_once()
