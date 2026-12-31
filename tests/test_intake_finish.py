"""Plan 12-06: a marked job from build to a draft pull request under one form, with a builder that has no shell
(D-03, D-04, INTAKE-06).

Offline: fake `gh`, `copilot` and `git remote get-url`, temporary checkout and HOME, and a local bare repository
as origin. Every command is the checkout's real `job` or `dispatch`.
"""

import json
import os
import shutil
import sys
import unittest
import uuid

from intake_fixtures import (FAKE_COPILOT, ISSUE, LOGIN, REPOSITORY, IntakeCase, LaunchCase, write_owner)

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

    def set_builder(self, report=HANDOFF, files=None, **actions):
        self.on_copilot(report=report, files={"number.txt": "42\n"} if files is None else files, **actions)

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
        import subprocess

        return subprocess.run([sys.executable, "-B", str(self.root / "factory" / "bin" / name), *map(str, args)],
                              cwd=self.root, capture_output=True, text=True, check=False, timeout=120,
                              stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
