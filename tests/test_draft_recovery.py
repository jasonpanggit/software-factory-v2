"""Exercise the offline draft recovery tracer with a synthetic remote."""

import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "factory" / "bin"))
import _draft_recovery as recovery
from _proof import evidence_digest
from _validation_state import ValidationError, new_run, propose, read_run, save_run


class DraftRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for target in ("socket.socket", "subprocess.Popen"):
            guard = patch(target, side_effect=AssertionError("real transport invoked"))
            guard.start()
            self.addCleanup(guard.stop)
        self.reset_fixture()

    def reset_fixture(self):
        self.path = Path(self.temp.name) / "run.json"
        self.job = {"id": "001-fixture", "publication": "push-confirmed",
                    "branch": "fixture", "head": "a" * 40, "pr": None}
        run = new_run("example/sandbox", "operator", 1, "gpt-6-luna", "main",
                      {"name": "checks", "app_id": 42})
        run.update(version=3, draft_recovery=True)
        run["scenarios"][run["scenario"]]["job"] = self.job["id"]
        action = propose(run, "create-draft", run["scenario"],
                         {"job_digest": evidence_digest(self.job)})
        self.approval = {"approved": True, "action_id": action["id"], "digest": action["digest"]}
        save_run(self.path, run)
        recovery._save_job(self.path, self.job)
        self.pulls = []
        self.create = Mock(side_effect=self.remote_create)
        self.read = Mock(side_effect=self.remote_read)

    def remote_create(self, expected):
        active = read_run(self.path)["active"]
        self.assertEqual(expected["marker"], f"<!-- factory-operation:{active['id']} -->")
        self.assertEqual(active["digest"], self.approval["digest"])
        self.pulls.append({**expected, "number": 9})
        raise ConnectionError("synthetic lost response")

    def remote_read(self, repository, branch):
        self.assertEqual((repository, branch), ("example/sandbox", "fixture"))
        return {"ref": ("refs/heads/fixture", "a" * 40), "pulls": self.pulls}

    def start(self):
        return recovery.create_draft(self.path, self.approval, self.create, self.read)

    def resume(self):
        return recovery.reconcile_draft(self.path, self.read)

    def assert_recovered(self):
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["status"], len(run["history"])), (1, "PAUSED", 1))
        self.assertIsNone(run["blocker"])
        self.assertEqual(run["history"][0]["draft_confirmation"]["provenance"], "reconciled")
        self.assertEqual(run["history"][0]["id"], self.approval["action_id"])
        self.assertEqual(recovery._job(self.path)["pr"], 9)
        self.create.assert_called_once()

    def test_lost_response_with_competing_and_repeated_resume(self):
        self.assertEqual(self.start(), "draft-create-unconfirmed")
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(lambda _: self.resume(), range(2))),
                             ["draft-confirmed"] * 2)
        self.assertEqual(self.resume(), "draft-confirmed")
        self.read.assert_called_once()
        self.assert_recovered()

    def test_unconfirmed_snapshots_do_not_advance_or_replay(self):
        self.start()
        pull = self.pulls[0]
        exact_ref = ("refs/heads/fixture", "a" * 40)
        for ref, pulls, reason in (
            (exact_ref, [], "draft-match-not-unique"),
            (exact_ref, [pull, pull], "draft-match-not-unique"),
            (exact_ref, [{**pull, "draft": False}], "draft-identity-mismatch"),
            (exact_ref, [{**pull, "source_repository": "example/fork"}], "draft-identity-mismatch"),
            (exact_ref, [{**pull, "marker": "other"}], "draft-identity-mismatch"),
            (exact_ref, [{**pull, "head": "b" * 40}], "draft-identity-mismatch"),
            (("refs/heads/fixture", "b" * 40), [pull], "draft-ref-unconfirmed"),
        ):
            with self.subTest(reason=reason, pulls=len(pulls)):
                self.read.side_effect = None
                self.read.return_value = {"ref": ref, "pulls": pulls}
                self.assertEqual(self.resume(), reason)
        self.read.side_effect = FileNotFoundError("synthetic 404")
        self.assertEqual(self.resume(), "draft-evidence-unavailable")
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["status"], run["history"]), (0, "BLOCKED", []))
        self.assertEqual(recovery._job(self.path), self.job)
        with self.assertRaises(ValidationError):
            self.start()
        self.create.assert_called_once()

    def test_interrupt_before_or_after_intent_without_dispatch(self):
        for persist in (False, True):
            with self.subTest(persist=persist):
                self.reset_fixture()

                def interrupt(path, run):
                    if persist:
                        save_run(path, run)
                    raise SystemExit

                with patch.object(recovery, "save_run", side_effect=interrupt):
                    with self.assertRaises(SystemExit):
                        self.start()
                if persist:
                    self.assertEqual(self.resume(), "draft-match-not-unique")
                    with self.assertRaises(ValidationError):
                        self.start()
                else:
                    self.assertIsNotNone(read_run(self.path)["pending"])
                self.create.assert_not_called()

    def test_restart_between_local_confirmation_writes(self):
        for crash_at_save in (1, 2):
            with self.subTest(crash_at_save=crash_at_save):
                self.reset_fixture()
                self.start()
                count = 0

                def interrupt(path, run):
                    nonlocal count
                    count += 1
                    if count == crash_at_save:
                        raise SystemExit
                    save_run(path, run)

                with patch.object(recovery, "save_run", side_effect=interrupt):
                    with self.assertRaises(SystemExit):
                        self.resume()
                self.assertEqual(read_run(self.path)["cursor"], 0)
                self.assertEqual(self.resume(), "draft-confirmed")
                self.assert_recovered()

    def test_owner_death_after_remote_write_releases_lock(self):
        remote = Path(self.temp.name) / "remote-fixture"
        pid = os.fork()
        if pid == 0:
            try:
                def write_then_die(expected):
                    remote.write_text(json.dumps({**expected, "number": 9}))
                    os._exit(41)

                recovery.create_draft(self.path, self.approval, write_then_die, self.read)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 41)
        self.assertEqual(read_run(self.path)["status"], "RUNNING")
        self.pulls = [json.loads(remote.read_text())]
        self.assertEqual(self.resume(), "draft-confirmed")
        self.assertEqual(read_run(self.path)["history"][0]["draft_confirmation"]["number"], 9)
        self.assertEqual(recovery._job(self.path)["pr"], 9)
        self.create.assert_not_called()

    def test_changed_job_and_legacy_run_refuse_recovery(self):
        self.start()
        recovery._save_job(self.path, {**self.job, "branch": "other"})
        with self.assertRaisesRegex(ValidationError, "approved draft inputs changed"):
            self.resume()
        run = read_run(self.path)
        del run["draft_recovery"]
        save_run(self.path, run)
        with self.assertRaisesRegex(ValidationError, "not enabled"):
            self.resume()
        self.read.assert_not_called()
        self.assertEqual(read_run(self.path)["cursor"], 0)

    def test_direct_confirmation_and_bad_completed_projection(self):
        self.create.side_effect = lambda expected: self.pulls.append({**expected, "number": 9})
        self.assertEqual(self.start(), "draft-confirmed")
        self.assertEqual(read_run(self.path)["history"][0]["draft_confirmation"]["provenance"],
                         "direct")
        recovery._save_job(self.path, {**recovery._job(self.path), "pr": 10})
        with self.assertRaisesRegex(ValidationError, "projection changed"):
            self.resume()
        self.read.assert_called_once()
        self.create.assert_called_once()
