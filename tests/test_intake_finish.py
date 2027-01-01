"""Plan 12-06: a marked job from build to a draft pull request under one form, with a builder that has no shell
(D-03, D-04, INTAKE-06).

Offline: fake `gh`, `copilot` and `git remote get-url`, temporary checkout and HOME, and a local bare repository
as origin. Every command is the checkout's real `job` or `dispatch`.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import uuid

from intake_fixtures import (DROP, FAKE_COPILOT, ISSUE, LOGIN, REPOSITORY, IntakeCase, LaunchCase, write_owner)

HANDOFF = "STATUS: BLOCKED\nHANDOFF: checks-only/v1\n\nNo shell here; the factory runs the checks.\n"
FORM = "form-admit-1"
SHELL_FLAGS = ["--available-tools=view,grep,glob,create,edit,str_replace_editor,apply_patch", "--deny-tool=shell"]


class FinishCase(LaunchCase):
    def make_checkout(self):
        super().make_checkout()
        (self.root / "factory" / "checks.sh").write_text("#!/usr/bin/env bash\ntest ! -f FAIL_CHECKS\n")
        self.git("commit", "-qam", "The project's check")
        self.git("push", "-q", "origin", "main")

    def setUp(self):
        super().setUp()
        # `git remote get-url origin` answers GitHub, as on a real checkout; everything else is the real git, which
        # reads and writes the local bare repository.
        fake = self.tools / "fakes" / "git"
        fake.write_text('#!/bin/sh\nif [ "$*" = "remote get-url origin" ]; then\n'
                        f'  echo "https://github.com/{REPOSITORY}.git"\n  exit 0\nfi\n'
                        f'exec "{shutil.which("git")}" "$@"\n')
        fake.chmod(0o700)
        self.hook('cat >> "@TOOLS@/pushes.log"\n')
        self.set_gh(prs=[])

    def hook(self, body):
        """What the local origin does after each push it received."""
        path = self.bare / "hooks" / "post-receive"
        path.parent.mkdir(exist_ok=True)
        path.write_text("#!/bin/sh\n" + body.replace("@TOOLS@", str(self.tools)))
        path.chmod(0o700)

    # ---- the job -------------------------------------------------------------

    def to_build(self):
        self.to_spec()
        self.launched("spec-writer")
        self.ok("advance", self.job_id, "build")

    def set_builder(self, report=HANDOFF, files=None, tools=("view", "create", "edit"), **actions):
        self.on_copilot(report=report, files={"number.txt": "42\n"} if files is None else files,
                        tools=list(tools) if isinstance(tools, tuple) else tools, **actions)

    def build(self, **changes):
        self.set_builder(**changes)
        self.launched("builder")

    @property
    def worktree(self):
        return self.root / ".worktrees" / self.job_id

    def head(self):
        return self.git("-C", str(self.worktree), "rev-parse", "HEAD")

    def record_now(self):
        return self.job_json(self.job_id)

    # ---- the approvals the factory writes from the form -----------------------

    def approval_file(self, name, value):
        path = self.tools / f"{name}-{uuid.uuid4().hex}.json"
        write_owner(path, {key: item for key, item in value.items() if item is not None})
        return path

    def runner_approval(self, **changes):
        """A change of None leaves that key out."""
        return self.approval_file("runner", {
            "runner_checks": True, "blocked_checks_only": True, "authorization_id": uuid.uuid4().hex,
            "job": self.job_id, "issue": ISSUE, "repository": REPOSITORY, "operator": "factory-operator",
            "inputs": json.loads(self.ok("runner-inputs", self.job_id)), "form_reference": FORM, **changes})

    def runner_check(self, **changes):
        return self.job("runner-check", self.job_id, self.runner_approval(**changes))

    def checked(self):
        result = self.runner_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def publish_approval(self, **changes):
        record = self.record_now()
        return self.approval_file("publish", {
            "publish": True, "issue": ISSUE, "branch": record["branch"], "head": record["candidate"]["head"],
            "repository": REPOSITORY, "operator": "factory-operator", "form_reference": FORM, **changes})

    # ---- what happened ----------------------------------------------------------

    def pushes(self):
        log = self.tools / "pushes.log"
        return log.read_text().splitlines() if log.exists() else []

    def created_prs(self):
        return [args for args in self.gh_calls() if args[:2] == ["pr", "create"]]

    def inventories(self):
        log = self.tools / "inventory.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def effects(self):
        return sorted((name.split("-")[0], status) for name, status in self.authority()["ledger"].items()
                      if not name.startswith("launch"))

    def paused(self):
        state = self.authority()
        return state["paused"], state["pause_reason"]

    def assert_refused(self, result, text):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class TracerTests(FinishCase):
    def setUp(self):
        super().setUp()
        self.to_build()
        self.before = len(self.copilot_calls())

    def test_the_admitted_job_reaches_one_push_and_one_draft_pr_with_checks_run_by_the_factory(self):
        self.build()
        self.checked()
        self.ok("candidate", self.job_id)
        self.ok("publish", self.job_id, self.publish_approval())
        head, record = self.head(), self.record_now()
        self.assertEqual(len(self.pushes()), 1)
        self.assertEqual(self.pushes()[0].split()[1:], [head, f"refs/heads/{record['branch']}"])
        [created] = self.created_prs()
        self.assertIn("--draft", created)
        self.assertEqual((record["pr"], record["candidate"]["publication"], record["runner_check"]["status"]),
                         (1, "confirmed", "PASS"))
        self.assertEqual(self.effects(), [("pr_create", "confirmed"), ("push", "confirmed")])
        self.assertEqual(self.paused(), (False, None))

    def test_the_marked_builder_gets_no_shell_after_one_offline_inventory_run(self):
        os.environ.update(GH_TOKEN="fabricated", COPILOT_PROVIDER_API_KEY="fabricated",
                          COPILOT_PROVIDER_TYPE="fabricated")
        self.build()
        inventory, probe, role = self.copilot_calls()[self.before:]
        self.assertEqual(inventory[inventory.index("-p") + 1], "Reply OK.")
        self.assertIn("--acp", probe)
        for args in (inventory, role):
            self.assertEqual([item for item in args if item in SHELL_FLAGS], SHELL_FLAGS)
            self.assertLess(args.index(SHELL_FLAGS[1]), args.index("-p"))
        for flag in ("--agent", "--model"):
            self.assertEqual(inventory[inventory.index(flag) + 1], role[role.index(flag) + 1])
        for flag in ("--session-id", "--usage-output-file"):
            self.assertNotEqual(inventory[inventory.index(flag) + 1], role[role.index(flag) + 1])
        self.assertEqual(self.inventories(), [{"offline": True, "loopback": True, "cwd": str(self.root),
                                               "given": []}])

    def test_a_comment_edited_before_the_builder_dispatch_starts_no_copilot(self):
        self.set_builder()
        self.set_gh(**self.edited())
        log = self.tools / "copilot.log"
        log.unlink()
        self.not_launched("effect checkpoint refused: nomination edited", "builder")
        self.assertEqual(self.copilot_calls(), [])
        self.assertEqual(self.paused(), (True, "nomination edited"))

    def test_a_comment_edited_during_the_inventory_run_stops_the_probe_and_the_role(self):
        self.set_builder(inventory={"gh": self.edited()})
        self.not_launched("effect checkpoint refused: nomination edited", "builder")
        [only] = self.copilot_calls()[self.before:]
        self.assertIn("Reply OK.", only)
        self.assertEqual(self.paused(), (True, "nomination edited"))

    def test_the_runner_check_approval_of_the_form_needs_no_other_attestation(self):
        self.build()
        result = self.runner_check()
        self.assertEqual((result.returncode, result.stdout), (0, f"{self.job_id}: runner checks PASS\n"),
                         result.stderr)
        self.assertIs(self.record_now()["runner_check"]["blocked_checks_only"], True)


class InventoryCase(FinishCase):
    def setUp(self):
        super().setUp()
        self.to_build()
        self.before = len(self.copilot_calls())

    def assert_only_the_inventory_ran(self):
        """No model probe and no role: the inventory run is the only copilot process, and nothing is recorded."""
        launches = dict(self.authority()["ledger"])
        self.not_launched("builder shell control not shown", "builder")
        [only] = self.copilot_calls()[self.before:]
        self.assertIn("Reply OK.", only)
        self.assertEqual((self.authority()["ledger"], self.paused()), (launches, (False, None)))
        self.assertEqual(list((self.jobs / self.job_id / "usage").glob("*-builder-*")), [])


class InventoryRefusalTests(InventoryCase):
    def test_a_shell_in_the_inventory_refuses(self):
        self.set_builder(tools=["view", "edit", "bash"])
        self.assert_only_the_inventory_ran()

    def test_a_task_tool_in_the_inventory_refuses(self):
        self.set_builder(tools=["view", "task"])
        self.assert_only_the_inventory_ran()

    def test_an_unlisted_name_in_the_inventory_refuses(self):
        self.set_builder(tools=["view", "web_fetch"])
        self.assert_only_the_inventory_ran()

    def test_a_tool_without_a_name_refuses(self):
        self.set_builder(tools=["view", {"type": "web_search_preview"}])
        self.assert_only_the_inventory_ran()

    def test_an_inventory_without_tools_refuses(self):
        self.set_builder(tools=[])
        self.assert_only_the_inventory_ran()

    def test_an_inventory_that_sends_no_request_refuses(self):
        self.set_builder(tools=None)
        self.assert_only_the_inventory_ran()

    def test_every_listed_name_passes(self):
        self.build(tools=["view", "grep", "glob", "create", "edit", "str_replace_editor", "apply_patch"])


class InventoryTimeoutTests(InventoryCase):
    def command(self, name, *args):
        """The real command; a dispatch waits two seconds, not sixty, for its inventory run."""
        if name != "dispatch":
            return super().command(name, *args)
        script = self.root / "factory" / "bin" / name
        code = ("import runpy, sys\nsys.path.insert(0, sys.argv[1])\nimport _nominated_runner\n"
                "_nominated_runner.PROBE_SECONDS = 2\nsys.argv = sys.argv[2:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        return subprocess.run([sys.executable, "-B", "-c", code, str(script.parent), str(script), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, check=False, timeout=120,
                              stdin=subprocess.DEVNULL)

    def test_an_inventory_that_times_out_refuses(self):
        self.set_builder(tools="hang")
        started = time.monotonic()
        self.assert_only_the_inventory_ran()
        self.assertLess(time.monotonic() - started, 18)  # the hanging run was ended, not waited for


class FormTests(FinishCase):
    def setUp(self):
        super().setUp()
        self.to_build()

    def note_file(self):
        return self.state / "intake" / f"c-{self.COMMENT}.json"

    def assert_no_launch(self, result, text):
        before = len(self.copilot_calls())
        self.assert_refused(result(), text)
        self.assertEqual(len(self.copilot_calls()), before)

    def test_a_model_call_approval_without_or_with_another_reference_is_refused(self):
        self.set_builder()
        for reference in (DROP, None, "form-other"):
            with self.subTest(reference=repr(reference)):
                self.assert_no_launch(lambda: self.dispatch("builder", form_reference=reference),
                                      "does not carry the reference of the job's per-job form")
        self.launched("builder")

    def test_a_runner_check_approval_without_or_with_another_reference_is_refused(self):
        self.build()
        for reference in (None, "form-other"):
            with self.subTest(reference=repr(reference)):
                self.assert_refused(self.runner_check(form_reference=reference),
                                    "does not carry the reference of the job's per-job form")
        self.assertNotIn("runner_check", self.record_now())

    def to_publish(self):
        self.build()
        self.checked()
        self.ok("candidate", self.job_id)

    def publication_state(self):
        """Everything a publish can write or send."""
        folder = self.jobs / self.job_id
        return ((folder / "job.json").read_text(), (folder / "publication-body.md").exists(),
                self.authority()["ledger"], self.pushes(), self.created_prs())

    def assert_publish_sends_and_writes_nothing(self, text, **approval):
        before = self.publication_state()
        self.refused(text, "publish", self.job_id, self.publish_approval(**approval))
        self.assertEqual(self.publication_state(), before)

    def test_a_publish_approval_without_or_with_another_reference_is_refused(self):
        self.to_publish()
        for reference in (None, "form-other"):
            with self.subTest(reference=repr(reference)):
                self.assert_publish_sends_and_writes_nothing(
                    "does not carry the reference of the job's per-job form", form_reference=reference)
        self.assertEqual(self.publication_state()[1:], (False, self.authority()["ledger"], [], []))
        self.ok("publish", self.job_id, self.publish_approval())

    def test_a_removed_or_null_comment_note_refuses_publish(self):
        self.to_publish()
        intact = self.note_file().read_text()
        for label, damage in (("removed", self.note_file().unlink),
                              ("null", lambda: write_owner(self.note_file(),
                                                           {**json.loads(intact), "form_reference": None}))):
            with self.subTest(label):
                damage()
                self.assert_publish_sends_and_writes_nothing("no per-job form is recorded")
                write_owner(self.note_file(), intact)

    def test_publish_without_an_intake_context_is_refused_before_anything_is_sent_or_written(self):
        """A marked job on an account whose activation is gone: no command opens a context. Its `request` block
        still holds it to the per-job form, which cannot be read then."""
        self.to_publish()
        self.deactivate()
        self.assert_publish_sends_and_writes_nothing("nomination state is not connected")

    def assert_each_command_refuses_without_the_form(self, damage):
        """`publish` has its own cases above: it comes after a passed check, which needs the form."""
        self.build()
        intact = self.note_file().read_text()
        damage()
        with self.subTest("model call"):
            self.assert_no_launch(lambda: self.dispatch("builder"), "no per-job form is recorded")
        with self.subTest("runner check"):
            self.assert_refused(self.runner_check(), "no per-job form is recorded")
        self.assertNotIn("runner_check", self.record_now())
        write_owner(self.note_file(), intact)
        self.checked()

    def test_a_removed_comment_note_refuses_each_command(self):
        self.assert_each_command_refuses_without_the_form(lambda: self.note_file().unlink())

    def test_a_null_form_reference_refuses_each_command(self):
        def damage():
            note = json.loads(self.note_file().read_text())
            write_owner(self.note_file(), {**note, "form_reference": None})

        self.assert_each_command_refuses_without_the_form(damage)


class NotActivatedTests(FinishCase):
    """A job that carries the marker on an account that is not activated behaves as before Phase 12: the connected
    intake's rules (form, launch checkpoint, builder without a shell, handoff, held approval) do not apply."""

    def setUp(self):
        super().setUp()
        self.to_spec()
        record = self.job_json(self.job_id)
        del record["request"]  # only the connected intake writes it
        (self.jobs / self.job_id / "job.json").write_text(json.dumps(record))
        self.deactivate()

    def launch(self, role):
        result = self.dispatch(role, form_reference=DROP)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def build_with(self, report):
        self.launch("spec-writer")
        self.ok("advance", self.job_id, "build")
        self.set_builder(report=report, tools=None)
        self.launch("builder")
        self.assertEqual([args for args in self.role_calls() if "--deny-tool=shell" in args
                          or any(arg.startswith("--available-tools") for arg in args)], [])
        self.assertEqual(self.inventories(), [])

    def test_no_form_handoff_or_tool_limit_is_asked_for(self):
        self.build_with("STATUS: BLOCKED\n\nNo shell here.\n")
        self.assertEqual(self.runner_check(form_reference=None).returncode, 0)
        self.ok("candidate", self.job_id)

    def test_a_ready_report_makes_a_candidate(self):
        self.build_with("STATUS: READY\n")
        self.ok("candidate", self.job_id)

    def test_the_role_check_and_a_return_from_approve_are_not_refused(self):
        self.ok("controller-check", self.job_id, "builder")
        path = self.jobs / self.job_id / "job.json"
        path.write_text(json.dumps({**self.job_json(self.job_id), "stage": "approve"}))
        (path.parent / "decision.md").write_text("ESCALATE\n\nA person decides.\n")
        self.ok("advance", self.job_id, "needs-human")

    def test_a_finished_job_is_saved_without_a_settlement(self):
        path = self.jobs / self.job_id / "job.json"
        path.write_text(json.dumps({**self.job_json(self.job_id), "stage": "approve", "pr": 1}))

        result = self.job("advance", self.job_id, "merged")

        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.job_json(self.job_id)["stage"], "merged")


class HandoffTests(FinishCase):
    def setUp(self):
        super().setUp()
        self.to_build()

    def test_a_ready_report_is_refused_by_candidate_and_nothing_is_committed(self):
        self.build(report="STATUS: READY\n")
        base = self.head()
        self.refused("must start with STATUS: BLOCKED and HANDOFF: checks-only/v1", "candidate", self.job_id)
        self.assertEqual((self.head(), self.record_now().get("candidate")), (base, None))

    def test_blocked_without_the_handoff_line_is_refused_by_runner_check_and_candidate(self):
        self.build(report="STATUS: BLOCKED\n\nThe tests could not run.\nHANDOFF: checks-only/v1\n")
        base = self.head()
        for args in (("runner-check", self.job_id, self.runner_approval()), ("candidate", self.job_id)):
            with self.subTest(args[0]):
                self.refused("must start with STATUS: BLOCKED and HANDOFF: checks-only/v1", *args)
        record = self.record_now()
        self.assertEqual((self.head(), record.get("candidate"), record.get("runner_check")), (base, None, None))


class EffectTests(FinishCase):
    def test_a_comment_deleted_between_push_and_pr_creation_creates_no_pr_and_pauses_the_job(self):
        self.to_build()
        self.build()
        self.checked()
        self.ok("candidate", self.job_id)
        approval = self.publish_approval()
        self.hook('cat >> "@TOOLS@/pushes.log"\n'
                  f'"{sys.executable}" -c \'import json, pathlib\n'
                  'path = pathlib.Path("@TOOLS@/gh.json")\n'
                  'state = json.loads(path.read_text())\n'
                  f'state["gone"] = [{self.COMMENT}]\n'
                  'path.write_text(json.dumps(state))\'\n')
        self.refused("effect checkpoint refused: nomination deleted", "publish", self.job_id, approval)
        self.assertEqual((len(self.pushes()), self.created_prs()), (1, []))
        self.assertEqual(self.paused(), (True, "nomination deleted"))
        self.assertEqual(self.effects(), [("push", "confirmed")])


class FailingCheckTests(FinishCase):
    """D-04: the fixture's check fails while the worktree holds FAIL_CHECKS."""

    FAILING = {"number.txt": "42\n", "FAIL_CHECKS": "\n"}

    def setUp(self):
        super().setUp()
        self.to_build()

    def failed_check(self):
        self.assert_refused(self.runner_check(), "runner checks failed: checks failed")

    def fail_three_times(self):
        self.build(files=self.FAILING)
        for _ in range(3):
            self.failed_check()

    def test_a_failing_check_is_recorded_and_the_candidate_refused(self):
        self.build(files=self.FAILING)
        base = self.head()
        self.failed_check()
        record = self.record_now()
        self.assertEqual((record["stage"], record["runner_check"]["status"], record["runner_check"]["exit_code"]),
                         ("build", "FAIL", 1))
        self.refused("BLOCKED builder requires passing runner check evidence", "candidate", self.job_id)
        self.assertEqual((self.head(), self.record_now().get("candidate")), (base, None))

    def test_the_builder_runs_again_in_the_round_under_the_form_and_the_job_is_published(self):
        self.build(files=self.FAILING)
        self.failed_check()
        self.build(files={"FAIL_CHECKS": None})
        self.checked()
        self.ok("candidate", self.job_id)
        self.ok("publish", self.job_id, self.publish_approval())
        record = self.record_now()
        self.assertEqual((record["round"], [item["status"] for item in record["runner_check_attempts"]]),
                         (1, ["FAIL", "PASS"]))
        self.assertEqual((len(self.pushes()), len(self.created_prs())), (1, 1))

    def test_the_third_failed_check_of_a_round_stops_the_builder_and_the_checks(self):
        self.fail_three_times()
        sent = len(self.copilot_calls())
        way_out = f"job advance {self.job_id} needs-human"
        self.assert_refused(self.runner_check(), way_out)
        self.not_launched(way_out, "builder")
        self.assertEqual(len(self.copilot_calls()), sent)
        self.assertEqual(len(self.record_now()["runner_check_attempts"]), 3)

    def test_needs_human_frees_the_slot_and_feedback_starts_a_new_count(self):
        self.fail_three_times()
        self.set_gh(issues={**self.gh_state()["issues"], "8": {"title": "Next", "body": "Another fixture."}},
                    comments={**self.gh_state()["comments"], "8": [self.comment(800)]})
        self.ok("intake", 8)
        self.assertIs(self.offer()["slot_free"], False)
        self.ok("advance", self.job_id, "needs-human")
        self.assertIs(self.offer()["slot_free"], True)
        result = subprocess.run([sys.executable, "-B", str(self.root / "factory" / "bin" / "job"), "feedback",
                                 self.job_id], cwd=self.root, input="Remove the file.\n", capture_output=True,
                                text=True, check=False, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.record_now()["stage"], self.record_now()["round"]), ("build", 2))
        self.build(files={"FAIL_CHECKS": None})
        self.checked()


class UnmarkedBuilderTests(IntakeCase):
    """An account that is not activated: a nominated job without a comment launches its builder as before."""

    def test_an_unmarked_nominated_builder_has_neither_flag_and_runs_no_inventory(self):
        copilot = self.tools / "fakes" / "copilot"
        copilot.write_text(FAKE_COPILOT.replace("@PYTHON@", sys.executable)
                           .replace("@TOOLS@", repr(str(self.tools))))
        self.ok("create", "--nominated", ISSUE)
        [job_id] = self.job_folders()
        folder = self.jobs / job_id
        (folder / "intake.md").write_text("DECISION: ACCEPT\nRISK: low\nSURFACES: none\n\nAccepted.\n")
        routed = self.run_tool("route", job_id)
        self.assertEqual(routed.returncode, 0, routed.stderr)
        self.ok("advance", job_id, "spec")
        (folder / "spec.md").write_text("Add a number.\n")
        self.ok("advance", job_id, "build")
        policy = self.job_json(job_id)["model_policy"]
        model = policy["roles"]["builder"]
        (self.tools / "copilot.json").write_text(json.dumps({"models": [model]}))
        path = self.tools / "authorization.json"
        write_owner(path, {"model_calls": True, "job": job_id, "issue": ISSUE, "operator": LOGIN,
                           "repository": REPOSITORY, "role": "builder", "model": model, "model_policy": policy})
        result = self.run_tool("dispatch", job_id, "builder", "--authorization", path)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = [json.loads(line) for line in (self.tools / "copilot.log").read_text().splitlines()]
        probe, role = calls
        self.assertIn("--acp", probe)
        self.assertEqual([role[index] for index in (0, 2, 4, 6)],
                         ["--agent", "--model", "--session-id", "--usage-output-file"])
        self.assertEqual(role[1], "factory-nominated-builder")
        self.assertEqual(role[8:11], ["--secret-env-vars=" + ",".join(
            ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
             "FACTORY_COPILOT_TOKEN")), "--no-auto-update", "-p"])
        self.assertEqual(len(role), 12)
        self.assertFalse((self.tools / "inventory.log").exists())

    def run_tool(self, name, *args):
        return subprocess.run([sys.executable, "-B", str(self.root / "factory" / "bin" / name), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, check=False, timeout=120,
                              stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
