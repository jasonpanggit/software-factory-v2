"""`job activate`, the one account-wide switch (plan 12-11, D-15). Fakes, fabricated values, temporary HOMEs only.

Every command under test is the checkout's real `job`, run as a subprocess. Nothing here activates through
`intake_fixtures.activate` except to compare what the two write, and in the cases about an account that was
already switched on while something else ran.
"""

import ast
import contextlib
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from intake_fixtures import (ISSUE, RECORD_NAME, REPOSITORY, REPOSITORY_ID, ROOT, WITNESS_NAME, IntakeCase,
                             write_owner)
import _nominated_runner
import _safety_state
from _proof import Blocked, run_proof
from _state_genesis import verify
from _validation_state import ValidationError


class ActivationCase(IntakeCase):
    def approve(self, **changes):
        """An owner-only `activate` approval outside the checkout, naming the allowlist."""
        return self.operator_approval("activate", **{"allowlist": str(self.allowlist), **changes})

    def state_of(self):
        return _safety_state.activation_state(str(self.home))

    def written(self):
        """What activation writes: the witness, the store header and the existence record."""
        return [json.loads((self.home / WITNESS_NAME).read_text()),
                json.loads((self.state / "nominations" / "header.json").read_text()),
                json.loads((self.home / RECORD_NAME).read_text())]


class ActivationTracerTests(ActivationCase):
    def test_one_approved_command_activates_and_intake_works_in_the_same_session(self):
        before = (self.home / RECORD_NAME).read_text()
        self.assertEqual(self.state_of(), "inactive")
        approval = self.approve()
        self.ok("activate", approval)
        self.assertFalse(approval.exists())
        self.assertEqual(self.state_of(), "active")
        witness, header, record = self.written()
        self.assertEqual((record["version"], witness["allowlist"], witness["activated_at"]),
                         (2, str(self.allowlist), record["activated_at"]))
        self.assertGreaterEqual(record["activated_at"], self.now)
        _safety_state.require_state(self.root, REPOSITORY_ID, verify_genesis=verify, home=str(self.home))
        self.assertEqual(_safety_state.unfinished_actions(str(self.home)), [])
        marker = self.jobs / ".intake-active.json"  # the page's sign of activation before any status view
        self.assertTrue(marker.exists())

        # A comment newer than the activation by more than the skew margin, read by the same session.
        marker.unlink()
        self.comments(self.comment(500, created=self.now + 600))
        self.assertIn("comment 500: QUEUED", self.job_at(900, "intake", ISSUE))
        self.assertTrue(marker.exists())  # any command of the activated account leaves it again
        self.assertEqual(self.records(), {500: "QUEUED"})
        self.assert_no_write()

        # The same keys as the test fixture's activation of the same account.
        keys = [sorted(value) for value in (witness, header, record)]
        write_owner(self.home / RECORD_NAME, before)
        (self.home / WITNESS_NAME).unlink()
        shutil.rmtree(self.state / "nominations")
        self.activate()
        self.assertEqual([sorted(value) for value in self.written()], keys)


class ActivationRefusalTests(ActivationCase):
    def not_activated(self, text, approval, *, state="inactive"):
        before = (self.home / RECORD_NAME).read_text()
        self.refused(text, "activate", approval)
        self.assertEqual(self.state_of(), state)
        self.assertEqual((self.home / RECORD_NAME).read_text(), before)
        self.assertFalse((self.home / WITNESS_NAME).exists() and state == "inactive")

    def test_without_an_approval_nothing_is_activated(self):
        self.not_activated("approval invalid", self.tools / "no-approval.json")
        self.not_activated("approval invalid", self.operator_approval("activate"))  # names no allowlist
        other = self.operator_approval("activate", allowlist=str(self.allowlist), repository_id=1)
        self.not_activated("activate approval names another repository", other)
        self.assertTrue(other.exists())

    def test_a_reused_approval_is_refused(self):
        approval = self.approve()
        content = approval.read_text()
        self.ok("activate", approval)
        self.refused("approval invalid", "activate", approval)  # the file was consumed
        write_owner(approval, content)  # a copy of it
        self.refused("already activated", "activate", approval)

    def test_an_already_active_account_is_refused_and_keeps_its_cutoff(self):
        self.activate()
        before = self.written()
        approval = self.approve()
        self.refused("already activated", "activate", approval)
        self.assertTrue(approval.exists())
        self.assertEqual(self.written(), before)

    def test_a_missing_allowlist_is_refused_and_the_approval_kept(self):
        approval = self.approve(allowlist=str(self.tools / "no-allowlist.json"))
        self.not_activated("allowlist", approval)
        self.assertTrue(approval.exists())

    def test_an_allowlist_inside_the_checkout_is_refused(self):
        inside = self.root / "allowlist.json"
        write_owner(inside, self.allowlist.read_text())
        self.not_activated("allowlist", self.approve(allowlist=str(inside)))
        self.not_activated("allowlist", self.approve(allowlist="allowlist.json"))
    def test_an_allowlist_others_can_read_or_an_invalid_one_is_refused(self):
        self.allowlist.chmod(0o644)
        self.not_activated("allowlist", self.approve())
        write_owner(self.allowlist, {"version": 1, "users": ["maintainer"]})
        self.not_activated("allowlist", self.approve())

    def test_another_session_holding_the_claim_is_refused_and_a_released_claim_is_not(self):
        approval = self.approve()
        token = os.environ["FACTORY_CONTROLLER"]
        for other in ("0" * 64, ""):
            os.environ["FACTORY_CONTROLLER"] = other
            self.not_activated("another session holds the claim", approval)
        os.environ["FACTORY_CONTROLLER"] = token
        self.ok("controller-release")
        del os.environ["FACTORY_CONTROLLER"]
        self.ok("activate", approval)
        self.assertEqual(self.state_of(), "active")

    def test_an_unavailable_ledger_is_refused_before_anything_is_consumed(self):
        (self.home / ".factory-nomination-ledger" / "state.json").unlink()
        approval = self.approve()
        self.not_activated("ledger is unavailable", approval)
        self.assertTrue(approval.exists())

    def test_a_checked_command_holding_the_state_lock_refuses_activation(self):
        approval = self.approve()
        with _safety_state.locked(exclusive=False, home=str(self.home)):  # what every checked command holds
            self.not_activated("busy", approval)
        self.assertTrue(approval.exists())


# Runs the checkout's real `job` and ends the process at the named step of the activation, as a crash would.
CRASH = """
import os, runpy, sys
script, step = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.dirname(script))
import _nomination_store, _safety_state
owner, name = {"after the witness": (_nomination_store.NominationStore, "stamp_genesis"),
               "after the header": (_safety_state, "upgrade_record")}[step]
setattr(owner, name, lambda *args, **kwargs: os._exit(9))
runpy.run_path(script)["main"](sys.argv[3:])
"""


class InterruptedActivationTests(ActivationCase):
    def crash(self, step):
        result = subprocess.run(
            [sys.executable, "-B", "-c", CRASH, str(self.root / "factory" / "bin" / "job"), step, "activate",
             str(self.approve())], cwd=self.root, capture_output=True, text=True, check=False, timeout=120)
        self.assertEqual(result.returncode, 9, result.stderr)

    def refuses_everything_until_completed(self, step):
        self.crash(step)
        self.assertEqual(self.state_of(), "partial")
        for command in (("intake", ISSUE), ("intake-next",), ("queue",), ("create", ISSUE),
                        ("controller-check",), ("controller-release",)):
            self.refused("safety state refused: partial", *command)
        self.assertEqual(self.gh_calls(), [])
        self.ok("activate", self.approve())
        self.assertEqual(self.state_of(), "active")
        _safety_state.require_state(self.root, REPOSITORY_ID, verify_genesis=verify, home=str(self.home))
        self.assertEqual(_safety_state.unfinished_actions(str(self.home)), [])
        self.assertEqual(self.ok("intake-next").strip(), "nothing queued")

    def test_a_crash_after_the_witness_reads_partial_until_a_second_approval_completes_it(self):
        self.refuses_everything_until_completed("after the witness")

    def test_a_crash_after_the_header_reads_partial_until_a_second_approval_completes_it(self):
        self.refuses_everything_until_completed("after the header")


class DamagedStateTests(ActivationCase):
    """A completed activation is never repeated: only an interrupted one, whose record is still version 1, is
    completed. Repeating it would recreate an empty store and forget held jobs and deduplication."""

    def damaged(self, damage):
        self.ok("activate", self.approve())
        self.comments(self.comment(500, created=self.now + 600))
        self.job_at(900, "intake", ISSUE)
        self.assertEqual(self.records(), {500: "QUEUED"})
        damage()

        def kept():
            return {path.relative_to(self.home).as_posix(): path.read_bytes()
                    for path in self.home.rglob("*") if path.is_file() and not path.name.startswith(".software-factory-state")}

        before, approval = kept(), self.approve()
        self.refused("activated state is damaged", "activate", approval)
        self.assertTrue(approval.exists())
        self.assertEqual(kept(), before)
        self.assertEqual(self.state_of() == "active", (self.home / WITNESS_NAME).exists())

    def test_a_lost_nomination_store_is_not_recreated(self):
        self.damaged(lambda: shutil.rmtree(self.state / "nominations"))
        self.assertFalse((self.state / "nominations").exists())

    def test_a_lost_store_header_is_not_rewritten(self):
        self.damaged(lambda: (self.state / "nominations" / "header.json").unlink())

    def test_an_unreadable_store_header_is_not_replaced(self):
        self.damaged(lambda: write_owner(self.state / "nominations" / "header.json", "not a header\n"))

    def test_a_lost_witness_is_not_rewritten_with_a_new_cutoff(self):
        self.damaged(lambda: (self.home / WITNESS_NAME).unlink())


class ResetTests(ActivationCase):
    def reset_approval(self, replaces):
        path = self.tools / "reset.json"
        write_owner(path, {"approved": True, "action": "state-reset", "repository_id": REPOSITORY_ID,
                           "repository": REPOSITORY, "replaces": replaces, "reason": "An offline reset.",
                           "no_factory_process_running": True})
        return path

    def genesis(self):
        return json.loads((self.home / RECORD_NAME).read_text())["genesis_id"]

    def reset(self, approval):
        self.ok("state-setup", REPOSITORY_ID, REPOSITORY, "--reset", approval)
        self.assertEqual(self.state_of(), "partial")  # never read as not activated (D-15)
        del os.environ["FACTORY_CONTROLLER"]
        self.ok("activate", self.approve())
        self.assertEqual(self.state_of(), "active")

    def test_after_the_witness_is_lost_a_reset_takes_the_genesis_of_the_record(self):
        self.ok("activate", self.approve())
        (self.home / WITNESS_NAME).unlink()

        self.reset(self.reset_approval(self.genesis()))

    def test_after_the_witness_and_the_record_are_lost_a_reset_still_reads_partial(self):
        self.ok("activate", self.approve())
        (self.home / WITNESS_NAME).unlink()
        (self.home / RECORD_NAME).write_text("{")

        self.reset(self.reset_approval(None))

    def test_a_refusal_that_is_known_beforehand_keeps_the_approval(self):
        self.ok("activate", self.approve())
        (self.home / WITNESS_NAME).unlink()
        ledger = self.home / ".factory-nomination-ledger"
        ledger.chmod(0o750)
        self.addCleanup(ledger.chmod, 0o700)
        approval = self.reset_approval(self.genesis())

        self.refused("ledger unavailable", "state-setup", REPOSITORY_ID, REPOSITORY, "--reset", approval)

        self.assertTrue(approval.exists())

    def test_after_a_state_reset_the_account_reads_partial_and_older_comments_stay_refused(self):
        self.ok("activate", self.approve())
        genesis = json.loads((self.home / RECORD_NAME).read_text())["genesis_id"]
        (self.home / ".factory-nomination-ledger" / "state.json").unlink()  # a reset needs unhealthy state
        reset = self.tools / "reset.json"
        write_owner(reset, {"approved": True, "action": "state-reset", "repository_id": REPOSITORY_ID,
                            "repository": REPOSITORY, "replaces": genesis, "reason": "An offline reset.",
                            "no_factory_process_running": True})
        self.comments(self.comment(500, age=1))
        self.ok("state-setup", REPOSITORY_ID, REPOSITORY, "--reset", reset)
        self.assertEqual(self.state_of(), "partial")
        self.refused("safety state refused: partial", "intake", ISSUE)
        self.refused("safety state refused: partial", "controller-init")

        # A reset leaves no claim and no session can take one until the account is activated again.
        del os.environ["FACTORY_CONTROLLER"]
        self.ok("activate", self.approve())
        self.assertEqual(self.state_of(), "active")
        self.ok("controller-init")
        os.environ["FACTORY_CONTROLLER"] = self.ok("controller-claim").split("FACTORY_CONTROLLER=")[1].split()[0]
        self.assertIn("comment 500: rejected stale", self.ok("intake", ISSUE))
        self.assertEqual(self.records(), {})


class EveryCommandTests(ActivationCase):
    """Commands no other case runs on an unmarked nominated job of an activated account."""

    def test_feedback_reject_and_agents_refuse_an_unmarked_nominated_job(self):
        self.ok("create", "--nominated", ISSUE)
        [job_id] = self.job_folders()
        self.activate()
        before = self.job_json(job_id)
        for args in (("feedback", job_id), ("reject", job_id), ("agents", job_id, "{}")):
            with self.subTest(command=args[0]):
                self.refused("job was not admitted through the nomination intake", *args)
        self.assertEqual(self.job_json(job_id), before)
        self.assert_no_write()


# Answers the instruction discovery of the development loop, and tries to activate while the loop is running.
LOOP_COPILOT = """#!/bin/sh
"@PYTHON@" -B "@JOB@" activate "@APPROVAL@" >/dev/null 2>"@LOG@"
echo '[{"type":"repo","sourcePath":".github/copilot-instructions.md","defaultDisabled":false}]'
"""


LOOP_SETUP = """#!/bin/sh
"@PYTHON@" -B "@JOB@" state-setup @ID@ @NAME@ >/dev/null 2>>"@LOG@"
echo '[{"type":"repo","sourcePath":".github/copilot-instructions.md","defaultDisabled":false}]'
"""


class RunningRunTests(ActivationCase):
    """The proof harness, the development loop and the grant runner check activation themselves."""

    def test_the_proof_harness_keeps_activation_out_while_it_runs(self):
        approval, seen = self.approve(), []

        def issue(number):
            seen.append(self.job("activate", approval))
            raise Blocked("stop here")

        remote = Mock(repository=REPOSITORY)
        remote.issue.side_effect = issue
        with self.assertRaisesRegex(Blocked, "stop here"):
            run_proof(self.tools / "proof-jobs", remote, Mock(), ISSUE, "failing-check")
        self.assertIn("safety state refused: busy", seen[0].stderr)
        self.assertTrue(approval.exists())
        self.ok("activate", approval)  # once the run has ended

    def test_the_development_loop_keeps_activation_out_while_it_runs(self):
        approval, log = self.approve(), self.tools / "activate.log"
        (self.root / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts" / "factory-loop.py", self.root / "scripts" / "factory-loop.py")
        copilot = self.tools / "fakes" / "copilot"
        copilot.write_text(LOOP_COPILOT.replace("@PYTHON@", sys.executable).replace("@LOG@", str(log))
                           .replace("@JOB@", str(self.root / "factory" / "bin" / "job"))
                           .replace("@APPROVAL@", str(approval)))
        result = subprocess.run([sys.executable, "-B", str(self.root / "scripts" / "factory-loop.py"),
                                 "--preflight"], cwd=self.root, capture_output=True, text=True, check=False,
                                timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("safety state refused: busy", log.read_text())
        self.assertTrue(approval.exists())
        self.assertEqual(self.state_of(), "inactive")

    def unset_home(self):
        """A HOME without safety state."""
        home = self.tools / "no-state-home"
        home.mkdir()
        return home

    def setup_in(self, home):
        return subprocess.run(
            [sys.executable, "-B", str(self.root / "factory" / "bin" / "job"), "state-setup", str(REPOSITORY_ID),
             REPOSITORY], cwd=self.root, capture_output=True, text=True, check=False, timeout=120,
            env={**os.environ, "HOME": str(home)})

    def read_only_home(self):
        home = self.unset_home()
        home.chmod(0o500)
        self.addCleanup(home.chmod, 0o700)
        return home

    def test_the_proof_harness_runs_in_a_read_only_home_without_safety_state(self):
        home, remote = self.read_only_home(), Mock(repository=REPOSITORY)
        remote.issue.side_effect = Blocked("reached the first read")

        with patch.dict(os.environ, {"HOME": str(home)}), self.assertRaisesRegex(Blocked, "reached the first read"):
            run_proof(self.tools / "proof-jobs", remote, Mock(), ISSUE, "failing-check")
        self.assertEqual(os.listdir(home), [])

    def test_the_development_loop_runs_in_a_read_only_home_without_safety_state(self):
        home = self.read_only_home()
        (self.root / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts" / "factory-loop.py", self.root / "scripts" / "factory-loop.py")
        (self.tools / "fakes" / "copilot").write_text(
            "#!/bin/sh\necho '[{\"type\":\"repo\",\"sourcePath\":\".github/copilot-instructions.md\","
            "\"defaultDisabled\":false}]'\n")
        result = subprocess.run([sys.executable, "-B", str(self.root / "scripts" / "factory-loop.py"),
                                 "--preflight"], cwd=self.root, capture_output=True, text=True, check=False,
                                timeout=120, env={**os.environ, "HOME": str(home)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(home), [])

    def test_the_proof_harness_keeps_setup_out_before_any_safety_state(self):
        home, seen = self.unset_home(), []

        def issue(number):
            seen.append(self.setup_in(home))
            raise Blocked("stop here")

        remote = Mock(repository=REPOSITORY)
        remote.issue.side_effect = issue
        with patch.dict(os.environ, {"HOME": str(home)}), self.assertRaisesRegex(Blocked, "stop here"):
            run_proof(self.tools / "proof-jobs", remote, Mock(), ISSUE, "failing-check")
        self.assertIn("safety state refused: busy", seen[0].stderr)
        self.assertEqual(os.listdir(home), [])  # the run leaves nothing behind
        self.assertEqual(self.setup_in(home).returncode, 0)  # once the run has ended

    def test_the_development_loop_keeps_setup_out_before_any_safety_state(self):
        home, log = self.unset_home(), self.tools / "setup.log"
        (self.root / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts" / "factory-loop.py", self.root / "scripts" / "factory-loop.py")
        copilot = self.tools / "fakes" / "copilot"
        copilot.write_text(LOOP_SETUP.replace("@PYTHON@", sys.executable).replace("@LOG@", str(log))
                           .replace("@JOB@", str(self.root / "factory" / "bin" / "job"))
                           .replace("@ID@", str(REPOSITORY_ID)).replace("@NAME@", REPOSITORY))
        result = subprocess.run([sys.executable, "-B", str(self.root / "scripts" / "factory-loop.py"),
                                 "--preflight"], cwd=self.root, capture_output=True, text=True, check=False,
                                timeout=120, env={**os.environ, "HOME": str(home)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("safety state refused: busy", log.read_text())
        self.assertEqual(os.listdir(home), [])

    def test_a_runner_step_rechecks_activation_inside_its_lease(self):
        @contextlib.contextmanager
        def activated_first(*args, **kwargs):  # after the first check, before the lease holds the state lock
            self.activate()
            yield Mock()

        run = {"pending": {"operation": "preflight"}, "repository": REPOSITORY}
        with patch.object(_nominated_runner, "require_unprotected_run"), \
                patch.object(_nominated_runner, "next_operation", return_value="preflight"), \
                patch.object(_nominated_runner, "controller_run_lease", activated_first), \
                patch.object(_nominated_runner, "_perform_action") as performed:
            with self.assertRaisesRegex(ValidationError, "grant runner is disabled after activation"):
                _nominated_runner._run_action(None, self.root, run, None, None, None, None, None)
        performed.assert_not_called()


# The inventory of plan 12-11 (SAFE-01). For every command of `job`: what it does on an activated account and,
# for one that checks or refuses, a test that shows it. "checks": it can act on the target, launch a model or run
# branch code, and applies the checks first. "refuses": it is refused there, wholly or for what the intake holds.
# "local only": it changes local records and nothing on GitHub. "read only": it changes nothing.
UNMARKED = "test_intake_enforcement.UnmarkedJobTests.test_it_gets_no_further_launch_or_change_and_no_marker"
EVERY = "test_intake_activation.EveryCommandTests.test_feedback_reject_and_agents_refuse_an_unmarked_nominated_job"
COMMANDS = {
    "queue": ("refuses", "test_intake_enforcement.HeldIssueTests.test_queue_lists_no_queued_issue_as_new"),
    "intake": ("checks", "test_intake_tracer.ReceiptRefusalTests.test_edited_comment_is_refused"),
    "intake-next": ("checks", "test_intake_receipt.QueueOrderTests."
                              "test_an_edited_queued_comment_is_invalid_and_the_next_is_offered"),
    "admit": ("checks", "test_intake_admission.AdmissionRefusalTests."
                        "test_each_mismatched_approval_field_refuses_and_consumes_nothing"),
    "reject-intake": ("local only", None),
    "create": ("refuses", "test_intake_enforcement.HeldIssueTests."
                          "test_a_nominated_job_is_neither_created_directly_nor_retried"),
    "advance": ("checks", UNMARKED),
    "merge": ("checks", UNMARKED),
    "candidate": ("checks", "test_intake_sweep.ChokePointTests."
                            "test_an_edited_comment_pauses_the_job_at_each_of_them"),
    "runner-inputs": ("read only", None),
    "runner-check": ("checks", "test_intake_finish.FormTests."
                               "test_a_runner_check_approval_without_or_with_another_reference_is_refused"),
    "inject-sandbox-failure": ("checks", UNMARKED),
    "resume": ("checks", "test_intake_resume.ResumeTracerTests."
                         "test_a_comment_that_is_stale_edited_or_unauthorized_is_refused"),
    "publish": ("checks", "test_intake_finish.EffectTests."
                          "test_a_comment_deleted_between_push_and_pr_creation_creates_no_pr_and_pauses_the_job"),
    "merge-inputs": ("read only", None),
    "hold": ("local only", None),
    "merge-nominated": ("checks", "test_intake_merge.RecheckTests."
                                  "test_a_comment_edited_after_ready_is_not_merged"),
    "record-verified-merge": ("refuses", "test_intake_merge.HoldTests."
                                         "test_a_started_merge_is_not_recorded_by_read_back"),
    "park-check": ("local only", None),
    "retry": ("refuses", "test_intake_enforcement.HeldIssueTests."
                         "test_a_nominated_job_is_neither_created_directly_nor_retried"),
    "feedback": ("checks", EVERY),
    "reject": ("checks", EVERY),
    "agents": ("checks", EVERY),
    "sync": ("local only", None),
    "summary": ("read only", None),
    "state-setup": ("local only", None),
    "activate": ("local only", None),
    "controller-init": ("local only", None),
    "controller-status": ("read only", None),
    "controller-claim": ("local only", None),
    "controller-check": ("refuses", "test_intake_merge.HoldTests."
                                    "test_controller_check_takes_no_role_for_a_nomination_job"),
    "controller-release": ("local only", None),
    "controller-takeover": ("local only", None),
    "reset-cutoff": ("local only", None),
    "reconcile": ("local only", None),
    "clear-pause": ("local only", None),
    "abandon": ("local only", None),
    "allow-new": ("local only", None),
}
# Every other path that can act.
OTHER_PATHS = {
    "dispatch": ("checks", "test_intake_effects.LaunchTracerTests."
                           "test_comment_edited_before_the_launch_sends_nothing_and_pauses_the_job"),
    "gate": ("checks", "test_intake_sweep.ChokePointTests."
                       "test_an_edited_comment_pauses_the_job_at_each_of_them"),
    "route": ("local only", None),
    "nominate": ("refuses", "test_intake_enforcement.NominateTests."
                            "test_every_state_refuses_before_a_github_read_or_a_launch"),
    "runner steps": ("refuses", "test_intake_enforcement.RunnerStepTests."
                                "test_only_verify_steps_run_on_an_active_account"),
    "runner verify, recover-admission, cancel-admission": ("local only", None),
    "proof harness": ("refuses", "test_intake_enforcement.ProofHarnessTests."
                                 "test_every_state_refuses_before_a_model_call_a_remote_call_or_a_job_folder"),
    "factory-loop": ("refuses", "test_intake_enforcement.DevelopmentLoopTests."
                                "test_every_state_that_is_not_inactive_starts_no_copilot"),
    "doctor": ("read only", None),
    "model-settings": ("local only", None),
}
# Accepted at Gate A as an operational risk (L2) or a named limit (D-02): these neither check nor refuse.
LIMITS = ("the orchestrator's own gh writes", "the orchestrator's own agent spawns", "a role process's own tools",
          "checks.sh running branch code", "Git and Copilot hooks", "a label run's own push and pull request")


def main_commands():
    """The command names `job`'s main() compares `cmd` with."""
    tree = ast.parse((ROOT / "factory" / "bin" / "job").read_text())
    [main] = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"]
    return {right.value for node in ast.walk(main) if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Name) and node.left.id == "cmd" and isinstance(node.ops[0], ast.Eq)
            for right in node.comparators if isinstance(right, ast.Constant)}


class InventoryTests(unittest.TestCase):
    def test_every_command_of_job_is_in_the_inventory(self):
        self.assertEqual(main_commands(), set(COMMANDS))

    def test_the_readme_lists_every_row(self):
        text = (ROOT / "README.md").read_text().split("\n## Connected nomination intake\n")[1]
        section = text.split("\n## ")[0]
        for name in COMMANDS:
            self.assertIn(f"`{name}`", section)
        for name in OTHER_PATHS:
            for part in name.removeprefix("runner verify, ").split(", "):
                self.assertIn(part, section)

    def test_every_row_has_a_kind_and_each_acting_one_names_a_test_that_exists(self):
        modules = {}
        for name, (kind, test) in {**COMMANDS, **OTHER_PATHS}.items():
            with self.subTest(command=name):
                self.assertIn(kind, ("checks", "refuses", "local only", "read only"))
                if kind in ("checks", "refuses"):
                    self.assertIsNotNone(test)
                    module, owner, method = test.split(".")
                    if module not in modules:
                        tree = ast.parse((ROOT / "tests" / f"{module}.py").read_text())
                        modules[module] = {node.name: {item.name for item in node.body
                                                       if isinstance(item, ast.FunctionDef)}
                                           for node in tree.body if isinstance(node, ast.ClassDef)}
                    self.assertIn(method, modules[module].get(owner, set()))


if __name__ == "__main__":
    unittest.main()
