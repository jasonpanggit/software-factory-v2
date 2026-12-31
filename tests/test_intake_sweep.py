"""Plan 12-05: the sweep, the pause notes and the version records of a marked job (INTAKE-06, SAFE-02).

Offline: fake `gh` and `copilot`, temporary checkout and HOME. Every command is the checkout's real `job`, `gate`
or `dispatch`.
"""

import fcntl
import json
import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from intake_fixtures import (AUTHOR_ID, ISSUE, REPOSITORY, REPOSITORY_ID, LaunchCase, store_for, timestamp,
                             write_owner)

import _nomination_store
from _nominated_runner import pause_label
from _nomination_authority import NominationAuthority

JOB_ID = "001-add-a-number"
OTHER_ID = "002-ordinary"


class SweepCase(LaunchCase):
    def make_checkout(self):
        super().make_checkout()
        # A run of the checks leaves a trace, so that "never ran" can be seen.
        (self.root / "factory" / "checks.sh").write_text(
            f'#!/usr/bin/env bash\necho ran >> "{self.tools}/checks.log"\n')
        self.git("commit", "-qam", "Checks that leave a trace")
        self.git("push", "-q", "origin", "main")

    # ---- the job -------------------------------------------------------------

    def to_build(self):
        self.to_spec()
        self.launched("spec-writer")
        self.ok("advance", self.job_id, "build")

    def crash_builder(self):
        """`dispatch` is killed during the builder's run: its launch stays `started` and nothing swept."""
        self.on_copilot(role={"kill": True})
        self.assertNotEqual(self.dispatch("builder").returncode, 0)
        self.assertEqual(sorted(self.authority()["ledger"].values()), ["confirmed", "started"])

    def worktree_head(self):
        return self.git("-C", str(self.root / ".worktrees" / self.job_id), "rev-parse", "HEAD")

    def checks_ran(self):
        return (self.tools / "checks.log").exists()

    def refused_commands(self):
        """The commands that act on a built job, each as (label, run)."""
        approval = self.tools / "no-approval.json"
        return (("candidate", lambda: self.job("candidate", self.job_id)),
                ("runner-check", lambda: self.job("runner-check", self.job_id, approval)),
                ("gate", lambda: self.command("gate", self.job_id)),
                ("inject-sandbox-failure", lambda: self.job("inject-sandbox-failure", self.job_id, approval)))

    def assert_refused(self, result, text):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    # ---- its authority and notes ----------------------------------------------

    def authority_file(self, name=None):
        return self.state / "authority" / (name or f"a-{self.job_id}.json")

    def paused(self):
        state = self.authority()
        return state["paused"], state["pause_reason"]

    def note_path(self):
        return self.state / "intake" / f"p-{self.job_id}.json"

    def pause_note(self):
        return self.note(f"p-{self.job_id}.json")

    def in_process_authority(self):
        comment = {"id": 501, "repository_id": REPOSITORY_ID, "issue_number": ISSUE, "author_id": AUTHOR_ID,
                   "body": "/factory run", "created_at": self.now, "updated_at": self.now, "is_pull_request": False}
        store = store_for(self.home, self.root)
        _nomination_store.configure_gate(store)  # a job's marker is checked against the configured store
        self.addCleanup(_nomination_store.reset_gate)
        return NominationAuthority(store, SimpleNamespace(get_comment=lambda repository_id, comment_id: comment),
                                   SimpleNamespace(permission=lambda repository_id, actor_id: "write"),
                                   lambda author: True)

    def pause_in_process(self, reason="nomination edited"):
        authority, job = self.in_process_authority(), self.job_json(self.job_id)
        authority.pause(job, reason, revision=authority.load(job)["revision"])

    def resume_in_process(self):
        """The authority transition of a resume (plan 12-08 runs it): comment 501 replaces the paused one."""
        authority, job = self.in_process_authority(), self.job_json(self.job_id)
        event = {"event": "issue_comment", "action": "created", "comment_id": 501, "repository_id": REPOSITORY_ID,
                 "issue_number": ISSUE, "actor_id": AUTHOR_ID}
        with open(self.root / "factory" / ".creation.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            authority.supersede_and_install(job, event, revision=authority.load(job)["revision"],
                                            creation_lock=lock, in_flight_confirmed=lambda: True)
        self.comments(self.comment(self.COMMENT), self.comment(501, created=self.now))

    def put_ordinary_job(self, **extra):
        """An unmarked job of another issue, written as a fixture."""
        folder = self.jobs / OTHER_ID
        folder.mkdir()
        job = {"id": OTHER_ID, "issue": 8, "title": "Ordinary", "pr": None, "pr_url": None,
               "issue_url": f"https://github.com/{REPOSITORY}/issues/8", "branch": f"factory/{OTHER_ID}",
               "worktree": str(self.root / ".worktrees" / OTHER_ID), "stage": "intake", "round": 0,
               "round_limit": 3, "intake": None, "agents": None, "model_policy": self.policy, "gate": None,
               "reviews": {}, "cost_usd": None, "started": timestamp(self.now), "ended": None, **extra}
        (folder / "job.json").write_text(json.dumps(job))


class CrashTracerTests(SweepCase):
    def setUp(self):
        super().setUp()
        self.to_build()
        self.head = self.worktree_head()
        (self.root / ".worktrees" / self.job_id / "number.txt").write_text("42\n")
        self.crash_builder()
        self.crashed = self.authority_file().read_text()

    def test_each_next_command_refuses_and_pauses_the_job_before_anything_runs(self):
        for label, run in self.refused_commands()[:3]:
            with self.subTest(label):
                write_owner(self.authority_file(), self.crashed)  # as the crash left it: nothing swept yet
                self.note_path().unlink(missing_ok=True)

                self.assert_refused(run(), "effect checkpoint refused: unconfirmed effect")

                self.assertEqual(self.paused(), (True, "effect unconfirmed"))
                self.assertEqual(sorted(self.authority()["ledger"].values()), ["confirmed", "unknown"])
                self.assertFalse(self.checks_ran())
                self.assertEqual(self.worktree_head(), self.head)

    def test_the_next_dispatch_sends_no_model_probe(self):
        sent = len(self.copilot_calls())
        self.not_launched("effect checkpoint refused: unconfirmed effect", "builder")
        self.assertEqual(len(self.copilot_calls()), sent)

    def test_controller_check_of_the_job_refuses(self):
        self.refused("unconfirmed effect", "controller-check", self.job_id, "builder")
        self.assertEqual(self.paused(), (True, "effect unconfirmed"))


class PauseNoteTests(SweepCase):
    def test_a_note_records_the_time_and_cause_once_and_is_removed_after_the_resume(self):
        self.pause_in_process()
        self.ok("intake-next")
        note = self.pause_note()
        self.assertGreaterEqual(note["paused_at"], self.now)
        self.assertEqual(self.note_path().stat().st_mode & 0o777, 0o600)
        write_owner(self.note_path(), {**note, "paused_at": note["paused_at"] - 50})

        self.ok("intake-next")
        self.assertEqual(self.pause_note()["paused_at"], note["paused_at"] - 50)  # one note per pause

        self.resume_in_process()
        self.ok("intake-next")
        self.assertFalse(self.note_path().exists())

    def test_a_new_pause_after_a_resume_replaces_the_note_of_the_old_one(self):
        self.pause_in_process()
        self.ok("intake-next")
        write_owner(self.note_path(), {**self.pause_note(), "paused_at": 5})
        self.resume_in_process()  # no command in between saw the job unpaused
        self.pause_in_process()

        self.ok("intake-next")

        self.assertGreaterEqual(self.pause_note()["paused_at"], self.now)

    def test_an_uncertain_permission_is_recorded_as_the_cause(self):
        self.to_spec()
        self.set_gh(people={"maintainer": {"id": AUTHOR_ID, "role": None}})

        self.not_launched("effect checkpoint refused: permission uncertain", "spec-writer")

        self.assertEqual(self.pause_note()["cause"], "permission uncertain")
        self.assertEqual(pause_label("eligibility lost", self.pause_note()["cause"]),
                         "GitHub check unavailable or unclear")

    def test_an_unreadable_allowlist_is_not_shown_as_a_lost_eligibility(self):
        self.to_spec()
        write_owner(self.allowlist, "not json")

        self.not_launched("effect checkpoint refused: eligibility lost", "spec-writer")

        self.assertEqual(self.pause_note()["cause"], "allowlist unreadable")
        self.assertEqual(pause_label("eligibility lost", self.pause_note()["cause"]), "UNKNOWN")

    def test_a_pause_whose_cause_was_not_recorded_is_not_shown_as_a_lost_eligibility(self):
        self.pause_in_process("eligibility lost")

        self.ok("intake-next")

        self.assertEqual(pause_label("eligibility lost", self.pause_note()["cause"]), "UNKNOWN")

    def test_intake_shows_the_pause_label_with_a_resume_candidate(self):
        self.pause_in_process()
        self.ok("intake-next")
        write_owner(self.note_path(), {**self.pause_note(), "paused_at": self.now - 900})
        self.comments(self.comment(self.COMMENT), self.comment(501))

        result = self.job("intake", ISSUE)

        self.assertIn("comment 501: resume candidate\n", result.stdout, result.stderr)
        self.assertIn(f"{self.job_id} is paused: comment edited or deleted", result.stderr)


class SharedPauseTests(SweepCase):
    def test_a_repository_safety_report_pauses_marked_jobs_as_a_shared_safety_pause(self):
        self.put_ordinary_job(writes=[{"id": "a" * 32, "transition": "needs-human-rejected", "kind": "pr-close",
                                       "target": 1, "value": "", "prior": None, "state": "intended"}])

        self.refused("every job is paused", "reconcile", OTHER_ID)  # GitHub shows PR 1 merged, not closed

        self.assertEqual(self.paused(), (True, "shared safety pause"))
        self.assertGreaterEqual(self.pause_note()["paused_at"], self.now)


class UnreadableAuthorityTests(SweepCase):
    def assert_only_abandon_is_open(self):
        for args in (("sync", self.job_id), ("advance", self.job_id, "spec"),
                     ("controller-check", self.job_id, "builder")):
            with self.subTest(args[0]):
                self.refused("cannot be read or a transition is pending", *args)
        for name in ("gate", "dispatch"):
            with self.subTest(name):
                result = self.command("gate", self.job_id) if name == "gate" else self.dispatch("intake")
                self.assert_refused(result, "cannot be read or a transition is pending")
        self.assertEqual(self.copilot_calls(), [])
        self.assertFalse(self.note_path().exists())
        self.put_ordinary_job()
        self.ok("sync", OTHER_ID)  # another job's commands still work
        approval = self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True)

        self.ok("abandon", self.job_id, approval)

        job = self.job_json(self.job_id)
        self.assertEqual(job["stage"], "abandoned")
        self.assertIn({"nomination": "authority unreadable or pending"}, job["abandoned"]["unknown_writes"])

    def test_a_pending_transition_leaves_only_abandon(self):
        self.pause_in_process()
        write_owner(self.authority_file(f"t-{self.job_id}.json"), {})
        self.note_path().unlink(missing_ok=True)
        self.assert_only_abandon_is_open()

    def test_an_unreadable_authority_file_leaves_only_abandon(self):
        self.pause_in_process()
        write_owner(self.authority_file(), "not json")
        self.note_path().unlink(missing_ok=True)
        self.assert_only_abandon_is_open()


if __name__ == "__main__":
    unittest.main()
