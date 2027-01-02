"""Plan 12-05: the sweep, the pause notes and the version records of a marked job (INTAKE-06, SAFE-02).

Offline: fake `gh` and `copilot`, temporary checkout and HOME. Every command is the checkout's real `job`, `gate`
or `dispatch`.
"""

import fcntl
import hashlib
import json
import os
import shutil
import unittest
from types import SimpleNamespace

from intake_fixtures import (AUTHOR_ID, ISSUE, REPOSITORY, REPOSITORY_ID, LaunchCase, store_for, timestamp,
                             write_owner)

import _nomination_store
import _nominated_runner
from _nominated_runner import pause_label
from _nomination_authority import NominationAuthority
from _validation_state import ValidationError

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

        # The approved exits still work: clear-pause enters the intake context itself.
        self.ok("abandon", OTHER_ID,
                self.operator_approval("abandon", job=OTHER_ID, issue=8, processes_stopped=True))
        status = dict(line.split(": ", 1) for line in self.ok("controller-status").splitlines() if ": " in line)
        self.ok("clear-pause", self.operator_approval("clear-pause",
                                                      generation=json.loads(status["generation"])))
        self.refused("effect checkpoint refused: paused", "sync", self.job_id)  # its own pause stays

    def test_check_and_release_of_an_activated_account_still_succeed(self):
        self.assertEqual(self.ok("controller-check"), "controller check: ok\n")
        self.refused("takes no role for a nomination job", "controller-check", self.job_id, "spec-writer")
        self.ok("abandon", self.job_id,
                self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))
        self.assertEqual(self.ok("controller-release"), "controller released\n")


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


class VersionRecordTests(SweepCase):
    PROFILE = ".github/agents/factory-nominated-builder.agent.md"
    SKILL = ".github/skills/factory/SKILL.md"

    def matches(self):
        return _nominated_runner.versions_match(self.root, self.state, self.job_id)

    def rewrite_config(self, **changes):
        path = self.root / "factory" / "config.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))

    def test_admission_records_the_digest_of_every_enforcing_file(self):
        [entry] = self.note(f"v-{self.job_id}.json")["entries"]
        self.assertEqual((entry["reason"], entry["head"]), ("admission", self.git("rev-parse", "HEAD")))
        files = entry["files"]
        for name in ("factory/bin/job", "factory/bin/_nominated_runner.py", "factory/checks.sh", self.PROFILE,
                     self.SKILL):
            self.assertEqual(files[name], hashlib.sha256((self.root / name).read_bytes()).hexdigest(), name)
        self.assertEqual(set(files) - {"factory/config.json"}, {
            *(f"factory/bin/{path.name}" for path in (self.root / "factory" / "bin").iterdir() if path.is_file()),
            *(f".github/agents/{path.name}"
              for path in (self.root / ".github" / "agents").glob("factory-nominated-*.agent.md")),
            "factory/checks.sh", self.SKILL})
        self.assertIn("factory/config.json", files)
        self.assertTrue(self.matches())

    def test_a_directory_beside_the_modules_is_a_mismatch_and_is_never_recorded(self):
        # A package would be imported instead of the module of the same name.
        package = self.root / "factory" / "bin" / "_effect_checkpoint"
        package.mkdir()
        (package / "__init__.py").write_text("")
        self.assertFalse(self.matches())
        with self.assertRaises(ValidationError):
            _nominated_runner.record_versions(self.root, self.state, self.job_id, "resume")
        self.assertEqual(len(self.note(f"v-{self.job_id}.json")["entries"]), 1)
        shutil.rmtree(package)
        (self.root / "factory" / "bin" / "__pycache__").mkdir(exist_ok=True)
        self.assertTrue(self.matches())

    def test_each_changed_enforcing_file_is_a_mismatch(self):
        changes = {name: lambda path: path.write_bytes(path.read_bytes() + b"\n# changed\n")
                   for name in ("factory/bin/job", "factory/bin/_config.py", "factory/checks.sh", self.PROFILE,
                                self.SKILL)}
        changes["factory/bin/added.py"] = lambda path: path.write_text("")
        changes["factory/config.json"] = lambda path: self.rewrite_config(auto_merge=True)
        for name, change in changes.items():
            with self.subTest(name):
                path = self.root / name
                before = path.read_bytes() if path.exists() else None
                change(path)
                self.assertFalse(self.matches())
                path.unlink() if before is None else path.write_bytes(before)
                self.assertTrue(self.matches())

    def test_a_missing_record_is_a_mismatch(self):
        (self.state / "intake" / f"v-{self.job_id}.json").unlink()
        self.assertFalse(self.matches())

    def test_a_record_of_another_version_refuses(self):
        path = self.state / "intake" / f"v-{self.job_id}.json"
        note = json.loads(path.read_text())
        for version in (2, "1", True, None):
            with self.subTest(version=version):
                write_owner(path, {**note, "version": version})
                with self.assertRaises(ValidationError):
                    self.matches()

    def test_a_symlink_among_the_enforcing_files_refuses(self):
        (self.root / "factory" / "bin" / "linked.py").symlink_to(self.root / "factory" / "checks.sh")
        with self.assertRaises(ValidationError):
            _nominated_runner.record_versions(self.root, self.state, self.job_id, "resume")
        self.assertEqual(len(self.note(f"v-{self.job_id}.json")["entries"]), 1)

    def test_a_changed_model_id_is_not_a_change(self):
        config = json.loads((self.root / "factory" / "config.json").read_text())
        self.rewrite_config(models={**config["models"], "intake": "another-model"}, single_issue_model="another-model")
        self.assertTrue(self.matches())
        self.ok("sync", self.job_id)
        self.assertEqual(self.paused(), (False, None))

    def test_a_changed_file_pauses_the_job_at_the_next_command(self):
        self.ok("sync", self.job_id)
        unpaused = self.authority_file().read_text()
        for name in ("factory/checks.sh", "factory/config.json", self.PROFILE, self.SKILL):
            with self.subTest(name):
                path = self.root / name
                before = path.read_text()
                write_owner(self.authority_file(), unpaused)
                if name == "factory/config.json":
                    self.rewrite_config(max_rounds=4)
                else:
                    path.write_text(before + "\n# changed\n")

                self.refused("effect checkpoint refused: factory code changed", "sync", self.job_id)

                self.assertEqual(self.paused(), (True, "factory code changed"))
                self.assertEqual(pause_label(*self.paused()[1:], self.pause_note()["cause"]), "factory code changed")
                path.write_text(before)

    def test_changed_factory_code_is_recorded_when_the_session_releases(self):
        path = self.root / "factory" / "bin" / "_config.py"
        path.write_text(path.read_text() + "\n# changed\n")
        self.refused("code changed", "sync", self.job_id)  # the Phase 11 claim refuses it first

        self.refused("jobs hold a slot", "controller-release")

        self.assertEqual(self.paused(), (True, "factory code changed"))
        self.assertIn("paused_at", self.pause_note())

    def test_a_change_during_the_model_probe_pauses_before_the_role_is_launched(self):
        self.to_spec()
        self.on_copilot(probe={"write": str(self.root / self.SKILL)})

        self.not_launched("effect checkpoint refused: factory code changed", "spec-writer")

        self.assertEqual(self.role_calls(), [])
        self.assertEqual((self.authority()["ledger"], self.paused()), ({}, (True, "factory code changed")))

    def test_a_change_during_the_role_run_pauses_and_leaves_the_launch_unknown(self):
        self.to_spec()
        self.on_copilot(role={"write": str(self.root / self.SKILL)})

        self.not_launched("effect checkpoint refused: factory code changed", "spec-writer")

        self.assertEqual(list(self.authority()["ledger"].values()), ["unknown"])
        self.assertEqual(self.paused(), (True, "factory code changed"))


class ChokePointTests(SweepCase):
    def setUp(self):
        super().setUp()
        self.to_build()
        self.head = self.worktree_head()
        self.unpaused = self.authority_file().read_text()

    def assert_each_refuses(self, text, reason, *, before_each=lambda: None):
        for label, run in self.refused_commands():
            with self.subTest(label):
                before_each()
                self.assert_refused(run(), text)
                self.assertEqual(self.paused(), (True, reason))
                self.assertFalse(self.checks_ran())
                self.assertEqual(self.worktree_head(), self.head)

    def restore(self):
        write_owner(self.authority_file(), self.unpaused)
        self.note_path().unlink(missing_ok=True)

    def test_a_paused_marked_job_is_refused(self):
        self.pause_in_process()
        self.assert_each_refuses("effect checkpoint refused: paused", "nomination edited")

    def test_an_edited_comment_pauses_the_job_at_each_of_them(self):
        self.set_gh(**self.edited())
        self.assert_each_refuses("effect checkpoint refused: nomination edited", "nomination edited",
                                 before_each=self.restore)
        self.assertEqual(self.pause_note()["paused_at"] >= self.now, True)

    def test_a_lost_permission_pauses_the_job_at_each_of_them(self):
        self.set_gh(people={"maintainer": {"id": AUTHOR_ID, "role": "read"}})
        self.assert_each_refuses("effect checkpoint refused: eligibility lost", "eligibility lost",
                                 before_each=self.restore)
        self.assertEqual(self.pause_note()["cause"], "eligibility lost")

    def test_reconcile_runner_inputs_and_abandon_stay_open_on_a_paused_job(self):
        self.pause_in_process()
        self.assertIn("reconciled; nothing was sent", self.ok("reconcile", self.job_id))  # 12-08: read back only
        self.assertEqual(self.paused(), (True, "nomination edited"))
        self.refused("cannot validate runner check inputs", "runner-inputs", self.job_id)
        self.ok("abandon", self.job_id,
                self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))
        self.assertEqual(self.job_json(self.job_id)["stage"], "abandoned")


class AdvanceTests(SweepCase):
    """INTAKE-06: `job advance` has no per-effect checkpoint, so the comment is read again before it acts."""

    def setUp(self):
        super().setUp()
        result = self.command("route", self.job_id)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_no_worktree(self, text, reason, *args):
        self.refused(text, "advance", self.job_id, *args)
        self.assertEqual(self.paused(), (True, reason))
        self.assertFalse((self.root / ".worktrees" / self.job_id).exists())
        self.assertEqual(self.git("branch", "--list", "factory/*"), "")
        self.assertEqual(self.job_json(self.job_id)["stage"], "intake")

    def test_a_lost_permission_stops_the_worktree_and_pauses_the_job(self):
        self.set_gh(people={"maintainer": {"id": AUTHOR_ID, "role": "read"}})
        self.assert_no_worktree("effect checkpoint refused: eligibility lost", "eligibility lost", "spec")

    def test_a_deleted_comment_stops_the_worktree_and_pauses_the_job(self):
        self.comments()
        self.assert_no_worktree("effect checkpoint refused: nomination deleted", "nomination deleted", "spec")


class OrderTests(SweepCase):
    """The pause is on record before a comment is classified, so it never swallows a comment made afterwards."""

    def change(self, name):
        path = self.root / name
        path.write_text(path.read_text() + "\n# changed\n")

    def post(self, *comment_ids):
        """Add comments made now, or `later` than now: more than the skew margin after anything done here."""
        self.comments(self.comment(self.COMMENT),
                      *(self.comment(number, created=self.now + (600 if number == 502 else 0))
                        for number in comment_ids))

    def later_intake(self):
        return self.job_at(700, "intake", ISSUE)

    def test_intake_records_the_code_pause_and_judges_no_comment_of_the_issue(self):
        self.change("factory/checks.sh")
        self.post(501)

        result = self.job("intake", ISSUE)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.paused(), (True, "factory code changed"))
        self.assertIn(f"{self.job_id} was paused just now (factory code changed); nothing was recorded", result.stdout)
        self.assertIn(f"after {timestamp(self.pause_note()['paused_at'] + 300)}", result.stdout)
        self.assertNotIn("comment 501", result.stdout)
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED"})
        self.assertFalse((self.state / "intake" / "c-501.json").exists())

    def test_the_comment_posted_after_the_pause_resumes_and_the_earlier_one_never_does(self):
        self.change("factory/checks.sh")
        self.post(501)
        self.ok("intake", ISSUE)

        self.post(501, 502)
        output = self.later_intake()

        self.assertIn("comment 501: IGNORED_DUPLICATE\ncomment 502: resume candidate\n", output)
        self.assertEqual(self.records(), {self.COMMENT: "ADMITTED", 501: "IGNORED_DUPLICATE"})

    def test_takeover_under_changed_code_pauses_the_job_so_a_later_comment_resumes(self):
        self.change("factory/bin/_config.py")
        status = dict(line.split(": ", 1) for line in self.ok("controller-status").splitlines() if ": " in line)
        approval = self.operator_approval("controller-takeover", replaces=json.loads(status["replaces"]),
                                          checkout=str(self.root), old_session_stopped=True)

        output = self.ok("controller-takeover", approval)

        os.environ["FACTORY_CONTROLLER"] = output.split("FACTORY_CONTROLLER=")[1].split()[0]
        self.assertEqual(self.paused(), (True, "factory code changed"))
        self.assertGreaterEqual(self.pause_note()["paused_at"], self.now)
        self.post(502)
        self.assertIn("comment 502: resume candidate\n", self.later_intake())


if __name__ == "__main__":
    unittest.main()
