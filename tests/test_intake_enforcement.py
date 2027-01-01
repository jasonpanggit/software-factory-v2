"""Every other command and script refuses on an activated account (plan 12-10). Fakes and fabricated values only.

The refusals come before the first model call or write, and on every activation state other than inactive where
the entry point runs no controller check of its own.
"""

import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from intake_fixtures import (ISSUE, LOGIN, NOT_INACTIVE, RECORD_NAME, REPOSITORY, REPOSITORY_ID, ROOT,
                             WITNESS_NAME, IntakeCase, activate, leave_state, write_owner)
from nomination_fixtures import REPOSITORY as GRANT_REPOSITORY, CheckoutMixin
import controller_fixtures
import _nominated_executor as executor
import _nominated_runner
from _nominated_grant import STEPS
from _nominated_runner import drive, execute
from _nominated_validation import ACCEPTED_STEPS
from _proof import Blocked, run_proof
from _proof_cli import CopilotRoles
from _validation_state import ORDINARY, ValidationError, read_run

RUNNER_OFF = "grant runner is disabled after activation"
HELD = "is held by the nomination intake"
UNMARKED = "job was not admitted through the nomination intake"


class StateCase(IntakeCase):
    """`each_state` leaves the account in every state other than inactive, one after the other."""

    def each_state(self):
        before = (self.home / RECORD_NAME).read_text()
        for name in NOT_INACTIVE:
            with self.subTest(state=name):
                leave_state(self.home, name, self.activate)
                try:
                    yield name
                finally:
                    write_owner(self.home / RECORD_NAME, before)
                    (self.home / WITNESS_NAME).unlink(missing_ok=True)
                    shutil.rmtree(self.state / "nominations", ignore_errors=True)


class ProofHarnessTests(StateCase):
    def run_harness(self, remote):
        return run_proof(self.tools / "proof-jobs", remote, CopilotRoles(self.root, remote), ISSUE,
                         "failing-check")

    def test_every_state_refuses_before_a_model_call_a_remote_call_or_a_job_folder(self):
        for _ in self.each_state():
            remote = Mock(repository=REPOSITORY)
            with self.assertRaisesRegex(Blocked, "disabled after activation"):
                self.run_harness(remote)
            self.assertEqual(remote.mock_calls, [])
            self.assertFalse((self.tools / "proof-jobs").exists())
            self.assert_no_write()  # the fake copilot records every launch there

    def test_an_inactive_account_runs_the_harness_as_before(self):
        remote = Mock(repository=REPOSITORY)
        remote.issue.side_effect = Blocked("reached the issue read")
        with self.assertRaisesRegex(Blocked, "reached the issue read"):
            self.run_harness(remote)
        self.assertTrue((self.tools / "proof-jobs").is_dir())


class NominateTests(StateCase):
    def test_every_state_refuses_before_a_github_read_or_a_launch(self):
        grant = self.tools / "draft.json"
        write_owner(grant, {"issue": ISSUE})
        for _ in self.each_state():
            result = subprocess.run(
                [sys.executable, "-B", str(self.root / "factory" / "bin" / "nominate"), "--grant", str(grant),
                 "--comment", "500", "--allowlist", str(self.allowlist)],
                cwd=self.root, capture_output=True, text=True, check=False, timeout=120)
            self.assertEqual((result.returncode, result.stderr.strip()), (1, RUNNER_OFF))
            self.assertEqual(self.gh_calls(), [])
            self.assert_no_write()
            self.assertEqual(json.loads(grant.read_text()), {"issue": ISSUE})


class RunnerStepTests(IntakeCase):
    """`_run_action` with the cursor and the lease replaced: which steps reach the step executor."""

    def attempt(self, step):
        run = {"pending": {"operation": step}, "repository": REPOSITORY}
        with patch.object(_nominated_runner, "require_unprotected_run"), \
                patch.object(_nominated_runner, "next_operation", return_value=step), \
                patch.object(_nominated_runner, "controller_run_lease") as lease, \
                patch.object(_nominated_runner, "_perform_action") as performed:
            error = None
            try:
                _nominated_runner._run_action(None, self.root, run, None, None, None, None, None)
            except ValidationError as exc:
                error = str(exc)
        return error, lease.called, performed.called

    def test_only_verify_steps_run_on_an_active_account(self):
        steps = sorted({*ACCEPTED_STEPS, *(step for row in STEPS.values() for step in row)})
        self.assertIn("preflight", steps)
        self.assertIn("verify-ordinary", steps)
        self.activate()
        for step in steps:
            with self.subTest(step=step):
                expected = (None, True, True) if step.startswith("verify-") else (RUNNER_OFF, False, False)
                self.assertEqual(self.attempt(step), expected)

    def test_every_step_runs_on_an_inactive_account(self):
        for step in ("preflight", "publish", "verify-ordinary"):
            self.assertEqual(self.attempt(step), (None, True, True))


class BoundGrantTests(CheckoutMixin, unittest.TestCase):
    """A real ordinary run whose grant was bound while the account was inactive."""

    def setUp(self):
        controller_fixtures.claim_after(self, self, "make_checkout", lambda: self.root,
                                        repository=GRANT_REPOSITORY)
        self.make_checkout()
        self.run_state, _, self.provider, _ = self.configure_nominated_admission()

    def activate_now(self):
        allowlist = self.directory / "allowlist.json"
        write_owner(allowlist, {"version": 1, "users": [1]})
        activate(os.environ["HOME"], checkout=self.root, repository=GRANT_REPOSITORY, repository_id=990001,
                 allowlist=allowlist, now=int(time.time()))

    def job_folders(self):
        return sorted(path.name for path in self.jobs.iterdir()) if self.jobs.is_dir() else []

    def test_a_grant_bound_before_activation_starts_no_step(self):
        self.activate_now()
        perform = Mock()
        with self.assertRaisesRegex(ValidationError, RUNNER_OFF):
            drive(self.run_state, self.root, perform, read_provider=self.provider)
        perform.assert_not_called()
        run = read_run(self.run_state)
        self.assertEqual((run["pending"]["operation"], run["history"]), ("preflight", []))

    def test_a_bound_grant_starts_no_step_on_a_partial_or_unreadable_state(self):
        # Through the real lease: the step is recorded as refused and the executor is never reached.
        home = Path(os.environ["HOME"])
        record = home / RECORD_NAME
        before = record.read_text()
        for number, name in enumerate(NOT_INACTIVE[1:]):
            with self.subTest(state=name):
                run_state, _, provider, _ = self.configure_nominated_admission(name=f"partial-{number}")
                leave_state(home, name, self.activate_now)
                perform = Mock()
                try:
                    with self.assertRaisesRegex(ValidationError, "safety state refused: (partial|unreadable)"):
                        drive(run_state, self.root, perform, read_provider=provider)
                finally:
                    write_owner(record, before)
                    (home / WITNESS_NAME).unlink(missing_ok=True)
                    shutil.rmtree(home / ".factory-safety-state" / "nominations", ignore_errors=True)
                perform.assert_not_called()
                self.assertEqual(self.job_folders(), [])

    def test_the_runner_creates_no_job_also_when_activation_comes_after_its_own_check(self):
        drive(self.run_state, self.root, executor.perform, read_provider=self.provider)

        def activated_first(root, run, operation, approval):
            self.activate_now()
            return executor.perform(root, run, operation, approval)

        with self.assertRaisesRegex(ValidationError, RUNNER_OFF):
            execute(self.run_state, self.root, self.approved(self.run_state, "create"), activated_first,
                    read_provider=self.provider)
        self.assertEqual(self.job_folders(), [])
        run = read_run(self.run_state)
        self.assertEqual((run["history"][-1]["operation"], run["history"][-1]["outcome"],
                          run["scenarios"][ORDINARY]["job"]), ("create", "refused", None))


class HeldIssueTests(IntakeCase):
    def setUp(self):
        super().setUp()
        state = self.gh_state()
        state["issues"][str(ISSUE)]["labels"] = ["factory"]
        state["issues"]["8"] = {"title": "Another number", "body": "An offline fixture.", "labels": ["factory"]}
        state["listed"] = [{"number": ISSUE, "title": "Add a number"}, {"number": 8, "title": "Another number"}]
        self.put_gh(state)
        self.activate()
        self.comments(self.comment(500))
        self.ok("intake", ISSUE)

    def admit(self):
        self.ok("admit", self.approval(self.offer()))
        [job_id] = self.job_folders()
        return job_id

    def rows(self):
        return {line.split("\t")[1]: line.split("\t")[0] for line in self.ok("queue").splitlines()}

    def not_created(self):
        before = self.job_folders()
        self.refused(HELD, "create", ISSUE)
        self.assertEqual(self.job_folders(), before)
        self.assert_no_write()

    def test_a_queued_issue_gets_no_label_job(self):
        self.not_created()
        self.assertEqual(self.records(), {500: "QUEUED"})

    def test_an_admitted_issue_gets_no_label_job_with_or_without_its_folder_here(self):
        job_id = self.admit()
        self.not_created()
        shutil.rmtree(self.jobs / job_id)  # as on another checkout of the account
        self.not_created()
        self.assertNotIn(str(ISSUE), self.rows())

    def test_an_unfinished_marked_job_holds_its_issue_without_a_record(self):
        self.admit()
        [record] = (self.state / "nominations").glob("n-*.json")
        record.unlink()
        self.not_created()

    def test_a_label_run_stays_for_an_issue_the_intake_does_not_hold(self):
        self.ok("create", 8)
        [job_id] = self.job_folders()
        self.assertNotIn("pipeline", self.job_json(job_id))

    def test_queue_lists_no_queued_issue_as_new(self):
        self.assertEqual(self.rows(), {"8": "new"})
        self.assert_no_write()

    def test_queue_advances_no_marked_job(self):
        job_id = self.admit()
        path = self.jobs / job_id / "job.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "pr": 1}))  # the fake reads it as merged
        before = path.read_bytes()
        self.assertNotIn(str(ISSUE), self.rows())
        self.assertEqual(path.read_bytes(), before)
        self.assert_no_write()

    def test_a_nominated_job_is_neither_created_directly_nor_retried(self):
        job_id = self.admit()
        before = self.job_folders()
        self.refused("job create --nominated is disabled after activation", "create", "--nominated", 8)
        self.refused("job retry is disabled after activation", "retry", job_id)
        self.assertEqual(self.job_folders(), before)
        self.assert_no_write()


class UnmarkedJobTests(IntakeCase):
    """A nominated job made before activation, without the marker (D-17)."""

    def setUp(self):
        super().setUp()
        self.ok("create", "--nominated", ISSUE)
        [self.job_id] = self.job_folders()
        self.folder = self.jobs / self.job_id
        (self.folder / "intake.md").write_text("DECISION: ACCEPT\nRISK: low\nSURFACES: none\n\nAccepted.\n")
        routed = self.tool("route", self.job_id)
        self.assertEqual(routed.returncode, 0, routed.stderr)
        self.ok("advance", self.job_id, "spec")
        (self.folder / "spec.md").write_text("Add a number.\n")
        self.ok("advance", self.job_id, "build")
        self.activate()

    def tool(self, name, *args):
        return subprocess.run([sys.executable, "-B", str(self.root / "factory" / "bin" / name), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, check=False, timeout=120,
                              stdin=subprocess.DEVNULL)

    def test_it_gets_no_further_launch_or_change_and_no_marker(self):
        approval = self.operator_approval("unused")
        model = self.job_json(self.job_id)["model_policy"]["roles"]["builder"]
        authorization = self.tools / "authorization.json"
        write_owner(authorization, {
            "model_calls": True, "job": self.job_id, "issue": ISSUE, "operator": LOGIN, "repository": REPOSITORY,
            "role": "builder", "model": model, "model_policy": self.job_json(self.job_id)["model_policy"]})
        job_file = self.folder / "job.json"
        before = job_file.read_bytes()
        for name, *args in (("dispatch", self.job_id, "builder", "--authorization", authorization),
                            ("gate", self.job_id)):
            with self.subTest(command=name):
                result = self.tool(name, *args)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(UNMARKED, result.stderr)
        for args in (("candidate",), ("inject-sandbox-failure", approval), ("runner-check", approval),
                     ("publish", approval), ("merge-nominated", approval), ("advance", "gate"), ("sync",),
                     ("merge",), ("park-check",), ("merge-inputs",), ("hold", "escalated"),
                     ("resume", approval)):
            with self.subTest(command=args[0]):
                self.refused(UNMARKED, args[0], self.job_id, *args[1:])
        with self.subTest(command="controller-check"):
            self.refused(UNMARKED, "controller-check", self.job_id, "builder")
        self.assertEqual(job_file.read_bytes(), before)
        self.assertEqual(self.job_folders(), [self.job_id])
        self.assert_no_write()

    def test_reading_back_and_abandon_stay(self):
        for args in (("record-verified-merge", self.job_id, self.operator_approval("unused")),
                     ("runner-inputs", self.job_id), ("reconcile", self.job_id)):
            with self.subTest(command=args[0]):
                result = self.job(*args)  # each ends on its own terms
                self.assertNotIn(UNMARKED, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.ok("abandon", self.job_id,
                self.operator_approval("abandon", job=self.job_id, issue=ISSUE, processes_stopped=True))
        self.assertEqual(self.job_json(self.job_id)["stage"], "abandoned")
        self.assertNotIn("nomination", self.job_json(self.job_id))
        self.assert_no_write()


# Answers the instruction discovery of the development loop and records every start.
LOOP_COPILOT = """#!/bin/sh
echo "$*" >> "@LOG@"
echo '[{"type":"repo","sourcePath":".github/copilot-instructions.md","defaultDisabled":false}]'
"""


class DevelopmentLoopTests(StateCase):
    def setUp(self):
        super().setUp()
        self.log = self.tools / "loop.log"
        copilot = self.tools / "fakes" / "copilot"
        copilot.write_text(LOOP_COPILOT.replace("@LOG@", str(self.log)))
        self.script = self.place(self.root)

    def place(self, checkout):
        (checkout / "scripts").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "scripts" / "factory-loop.py", checkout / "scripts" / "factory-loop.py")
        return checkout / "scripts" / "factory-loop.py"

    def loop(self, *args, script=None, environment=None):
        script = script or self.script
        return subprocess.run([sys.executable, str(script), *(args or ("--preflight",))],
                              cwd=script.parents[1], capture_output=True, text=True, check=False, timeout=120,
                              env={**os.environ} if environment is None else environment)

    def assert_refused(self, result, text):
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.log.exists(), "copilot was started")

    def test_every_state_that_is_not_inactive_starts_no_copilot(self):
        for _ in self.each_state():
            self.assert_refused(self.loop(), "disabled after activation")
            self.assert_refused(self.loop("--authorization", str(self.tools / "receipt.json"),
                                          "--max-ai-credits", "1"), "disabled after activation")

    def test_home_must_be_set_and_absolute(self):
        environment = {key: value for key, value in os.environ.items() if key != "HOME"}
        self.assert_refused(self.loop(environment=environment), "HOME is unset or not absolute")
        self.assert_refused(self.loop(environment={**environment, "HOME": "home"}),
                            "HOME is unset or not absolute")

    def test_an_inactive_account_runs_as_before(self):
        empty = self.tools / "empty-home"
        empty.mkdir()
        for home in (self.home, empty):  # a version 1 record without a witness, and no state at all
            with self.subTest(home=home.name):
                self.log.unlink(missing_ok=True)
                result = self.loop(environment={**os.environ, "HOME": str(home)})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(self.log.exists())
        self.assertFalse(list((self.root / "factory" / "bin").glob("__pycache__")))

    def test_a_checkout_without_the_state_reader_refuses_any_trace_of_state(self):
        bare = self.tools / "bare"
        shutil.copytree(self.root / ".github", bare / ".github")
        script = self.place(bare)
        self.assert_refused(self.loop(script=script), "safety state that this checkout cannot read")
        for name in (WITNESS_NAME, RECORD_NAME, ".factory-safety-state", ".factory-nomination-ledger/state.json",
                     ".software-factory-reset"):
            with self.subTest(trace=name):
                home = self.tools / ("home-" + name.replace("/", "-"))
                (home / name).parent.mkdir(parents=True)
                (home / name).write_text("{}")
                self.assert_refused(self.loop(script=script, environment={**os.environ, "HOME": str(home)}),
                                    "safety state that this checkout cannot read")
        empty = self.tools / "empty-home"
        empty.mkdir()
        result = self.loop(script=script, environment={**os.environ, "HOME": str(empty)})
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
