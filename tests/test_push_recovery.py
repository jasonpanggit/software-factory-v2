"""Offline first-push recovery against an injected remote."""

import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "factory" / "bin"))
import _draft_recovery as draft
import _push_recovery as push
from _proof import evidence_digest
from _validation_state import ValidationError, locked_run, new_run, propose, read_run, save_run


class PushRecoveryTests(unittest.TestCase):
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
        self.job = {"id": "001-fixture", "publication": "not-started",
                    "branch": "fixture", "head": "a" * 40, "pr": None}
        run = new_run("example/sandbox", "operator", 1, "gpt-6-luna", "main",
                      {"name": "checks", "app_id": 42})
        run.update(version=3, push_recovery=True, draft_recovery=True)
        run["scenarios"][run["scenario"]]["job"] = self.job["id"]
        action = propose(run, "first-push", run["scenario"],
                         {"job_digest": evidence_digest(self.job), "previous_head": None,
                          "base_sha": "b" * 40})
        self.approval = {"approved": True, "action_id": action["id"], "digest": action["digest"]}
        save_run(self.path, run)
        draft._save_job(self.path, self.job)
        self.observation = {"repository": "example/sandbox", "ref": "refs/heads/fixture",
                            "head": None, "base_ref": "refs/heads/main", "base_sha": "b" * 40}
        self.read = Mock(side_effect=self.remote_read)
        self.write = Mock(side_effect=self.write_then_lose_response)

    def remote_read(self, repository, ref, base_ref):
        self.assertEqual((repository, ref, base_ref),
                         ("example/sandbox", "refs/heads/fixture", "refs/heads/main"))
        return dict(self.observation)

    def apply_push(self, expected, *, expected_previous, attempt):
        active = read_run(self.path)["active"]
        self.assertEqual((active["id"], active["digest"]),
                         (attempt, self.approval["digest"]))
        self.assertIsNone(expected_previous)
        self.assertEqual(self.observation, {**expected, "head": expected_previous})
        self.observation = dict(expected)

    def write_then_lose_response(self, *args, **kwargs):
        self.apply_push(*args, **kwargs)
        raise ConnectionError("synthetic lost response")

    def start(self):
        return push.first_push(self.path, self.approval, self.write, self.read)

    def resume(self):
        return push.reconcile_push(self.path, self.read)

    def assert_confirmed(self, provenance="reconciled"):
        run = read_run(self.path)
        self.assertEqual((run["cursor"], run["status"], len(run["history"]), run["blocker"]),
                         (1, "PAUSED", 1, None))
        self.assertEqual(run["history"][0]["push_confirmation"]["provenance"], provenance)
        self.assertEqual(draft._job(self.path), {**self.job, "publication": "push-confirmed",
                                                "push_action": self.approval["action_id"]})

    def test_lost_response_concurrent_resume_and_draft_handoff(self):
        self.assertEqual(self.start(), "push-dispatch-unconfirmed")
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(lambda _: self.resume(), range(2))),
                             ["push-ref-confirmed"] * 2)
        self.assertEqual(self.resume(), "push-ref-confirmed")
        self.assertEqual(self.read.call_count, 2)
        self.write.assert_called_once()
        self.assert_confirmed()
        with locked_run(self.path) as run:
            job = draft._job(self.path)
            action = propose(run, "create-draft", run["scenario"],
                             {"job_digest": evidence_digest(job)})
            self.assertEqual(draft._expected(run, action, job)["head"], self.job["head"])
        self.assertIsNone(draft._job(self.path)["pr"])

    def test_refuses_existing_ref_or_changed_base_before_dispatch(self):
        for changes in ({"head": "a" * 40}, {"head": "c" * 40}, {"base_sha": "c" * 40}):
            with self.subTest(changes=changes):
                self.reset_fixture()
                self.observation.update(changes)
                self.assertEqual(self.start(), "push-ref-unconfirmed")
                self.write.assert_not_called()
                self.assertEqual(read_run(self.path)["cursor"], 0)

    def test_inexact_or_unavailable_readback_blocks_without_replay(self):
        self.start()
        exact = dict(self.observation)
        self.read.side_effect = None
        for observation in (None, {}, [exact, exact], {**exact, "head": None},
                            {**exact, "head": "c" * 40}, {**exact, "base_sha": "c" * 40},
                            {**exact, "repository": "example/other"},
                            {**exact, "ref": "refs/heads/other"}):
            with self.subTest(observation=observation):
                self.read.return_value = observation
                self.assertEqual(self.resume(), "push-ref-unconfirmed")
                self.assertEqual(read_run(self.path)["cursor"], 0)
        self.read.side_effect = TimeoutError("synthetic timeout")
        self.assertEqual(self.resume(), "push-evidence-unavailable")
        self.assertEqual(draft._job(self.path), self.job)
        with self.assertRaises(ValidationError):
            self.start()
        self.write.assert_called_once()

    def test_intent_saved_before_dispatch_is_not_replayed_on_absence(self):
        def stop_after_intent(path, run):
            save_run(path, run)
            raise SystemExit

        with patch.object(push, "save_run", side_effect=stop_after_intent):
            with self.assertRaises(SystemExit):
                self.start()
        self.assertEqual(self.resume(), "push-ref-unconfirmed")
        self.assertEqual(read_run(self.path)["cursor"], 0)
        self.write.assert_not_called()

    def test_process_death_after_fake_push_releases_lock(self):
        remote = self.path.with_suffix(".remote")
        pid = os.fork()
        if pid == 0:
            try:
                def write_then_die(*args, **kwargs):
                    self.apply_push(*args, **kwargs)
                    remote.write_text(json.dumps(self.observation))
                    os._exit(41)

                push.first_push(self.path, self.approval, write_then_die, self.read)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 41)
        self.assertEqual(read_run(self.path)["status"], "RUNNING")
        self.observation = json.loads(remote.read_text())
        self.assertEqual(self.resume(), "push-ref-confirmed")
        self.assert_confirmed()
        self.write.assert_not_called()

    def test_resume_between_confirmation_projection_and_cursor(self):
        for step in ("projection", "cursor"):
            with self.subTest(step=step):
                self.reset_fixture()
                self.start()

                def save_before_cursor(path, run):
                    if run["active"] is None:
                        raise SystemExit
                    save_run(path, run)

                interrupt = (patch.object(push, "_save_job", side_effect=SystemExit)
                             if step == "projection" else
                             patch.object(push, "save_run", side_effect=save_before_cursor))
                with interrupt, self.assertRaises(SystemExit):
                    self.resume()
                self.assertEqual(read_run(self.path)["cursor"], 0)
                self.assertEqual(self.resume(), "push-ref-confirmed")
                self.assert_confirmed()
                self.write.assert_called_once()

    def test_malformed_run_refuses_recovery_without_reading_remote(self):
        self.start()
        self.path.write_text("{")
        with self.assertRaisesRegex(ValidationError, "run record is unavailable or invalid"):
            self.resume()
        self.assertEqual(self.read.call_count, 1)
        self.write.assert_called_once()

    def test_direct_confirmation_and_approval_binding(self):
        with self.assertRaisesRegex(ValidationError, "approval does not match"):
            push.first_push(self.path, {**self.approval, "digest": "other"}, self.write, self.read)
        self.read.assert_not_called()
        self.write.assert_not_called()
        self.write.side_effect = self.apply_push
        self.assertEqual(self.start(), "push-ref-confirmed")
        self.assert_confirmed("direct")

    def test_combined_draft_refuses_unbound_push_projection(self):
        self.start()
        self.resume()
        with locked_run(self.path) as run:
            job = {**draft._job(self.path), "push_action": "unrelated"}
            action = propose(run, "create-draft", run["scenario"],
                             {"job_digest": evidence_digest(job)})
            with self.assertRaises(ValidationError):
                draft._expected(run, action, job)
            job = draft._job(self.path)
            run["pending"] = None
            action = propose(run, "create-draft", run["scenario"],
                             {"job_digest": evidence_digest(job)})
            run["history"][-1]["outcome"] = "refused"
            with self.assertRaisesRegex(ValidationError, "no confirmed first-push handoff"):
                draft._expected(run, action, job)

    def test_completed_synthetic_draft_keeps_its_push_binding(self):
        self.start()
        self.resume()
        with locked_run(self.path) as run:
            job = draft._job(self.path)
            action = propose(run, "create-draft", run["scenario"],
                             {"job_digest": evidence_digest(job)})
            save_run(self.path, run)
        approval = {"approved": True, "action_id": action["id"], "digest": action["digest"]}
        pulls = []
        read = Mock(return_value={"ref": ("refs/heads/fixture", self.job["head"]), "pulls": pulls})
        create = Mock(side_effect=lambda expected: pulls.append({**expected, "number": 9}))
        self.assertEqual(draft.create_draft(self.path, approval, create, read), "draft-confirmed")
        self.assertEqual(draft.reconcile_draft(self.path, read), "draft-confirmed")
        self.assertEqual(read_run(self.path)["cursor"], 2)
        self.write.assert_called_once()
        create.assert_called_once()
        read.assert_called_once()
