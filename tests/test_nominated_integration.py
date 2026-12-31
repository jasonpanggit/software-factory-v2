"""Offline integration of the nominated CLI and durable action boundary."""

import contextlib
import copy
import fnmatch
import hashlib
import io
import json
import os
import runpy
import shlex
import socket
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch
import controller_fixtures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
from _config import load_config, nominated_policy
from _intake_admission import REVISION
from _nominated_executor import perform
from _nominated_grant import (CHECKS_HANDOFF, GRANTED, ROLE_FLAGS, STEPS, attach_scope, check_candidate,
                              claim_scope, pinned_inputs, read_scope)
from _nominated_remote import verify_ordinary
from _nominated_runner import cancel_admission, drive, execute, prepare, recover_admission
from _nominated_validation import (ACCEPTED_STEPS, FIRST, ORDINARY_APPROVALS, ORDINARY_STEPS, ROLES, child_approval,
                                    context as validation_context, factory_operation)
from _proof import evidence_digest
from _validation_state import (ORDINARY, ValidationError, begin, locked_run, model_binding, new_run,
                               propose, read_run, run_policy, save_run)
from _worktree import FAILURE_MARKER, FAILURE_MARKER_CONTENT, commit_candidate, git as worktree_git, text
from nominated_validation import create, envelope, read_approval, required_fields, view


@contextmanager
def offline_effect_guard():
    """Block GitHub, remote Git effects, and socket connections in this fixture."""
    original_popen = subprocess.Popen

    def reject(*_args, **_kwargs):
        raise AssertionError("offline integration attempted a protected external effect")

    def guarded_popen(args, *popen_args, **popen_kwargs):
        argv = shlex.split(args) if isinstance(args, str) else [str(arg) for arg in args]
        if argv:
            executable = Path(argv[0]).name
            if executable in {"gh", "copilot"}:
                reject()
            if executable == "git" and any(
                    item in {"push", "fetch", "ls-remote"} for item in argv[1:]):
                reject()
        return original_popen(args, *popen_args, **popen_kwargs)

    with patch("subprocess.Popen", new=guarded_popen), \
            patch.object(socket.socket, "connect", new=reject), \
            patch.object(socket.socket, "connect_ex", new=reject), \
            patch.object(socket.socket, "sendto", new=reject), \
            patch("socket.create_connection", new=reject):
        yield


class NominatedIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.root = self.directory / "checkout"
        self.root.mkdir()
        self.state = self.directory / "run.json"
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Factory Test")
        self.git("config", "user.email", "factory-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        shutil.copytree(ROOT / "factory" / "bin", self.root / "factory" / "bin",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "factory" / "config.json", self.root / "factory" / "config.json")
        shutil.copy2(ROOT / "factory" / "checks.sh", self.root / "factory" / "checks.sh")
        shutil.copytree(ROOT / ".github" / "agents", self.root / ".github" / "agents")
        self.git("add", ".")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "Baseline")
        self.git("remote", "add", "origin",
                 "https://github.com/jasonpanggit/software-factory-v2-sandbox.git")
        head = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", head)
        self.run = create(self.state, self.root, "jasonpanggit/software-factory-v2-sandbox",
                          "operator", 7)
        controller_fixtures.hold_controller(self, checkout=self.root, repository="jasonpanggit/software-factory-v2-sandbox")
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.root, capture_output=True,
                                text=True, check=True)
        return result.stdout.strip()

    def test_ordinary_entry_requires_a_scoped_grant_and_a_gate_b_receipt(self):
        state = self.directory / "ordinary.json"
        with self.assertRaisesRegex(ValidationError, "ordinary.*grant"):
            create(state, self.root, self.run["repository"], self.run["operator"], 30,
                   mode="ordinary")
        self.assertFalse(state.exists())

    def configure_admission(self, *, revision=REVISION, acceptance=None, name="admission",
                            source_paths=("fixture/arithmetic.py",), target="001-add-a-number"):
        self.root = self.root.resolve()
        state = self.directory.resolve() / f"{name}.json"
        grant_path = state.with_suffix(".grant.json")
        receipt_path = state.with_suffix(".gate-b.json")
        shutil.copy2(ROOT / "factory" / "dashboard.html", self.root / "factory" / "dashboard.html")
        (self.root / "tests").mkdir(exist_ok=True)
        shutil.copy2(ROOT / "tests" / "nominated_validation.py", self.root / "tests" / "nominated_validation.py")
        config = load_config(self.root / "factory")
        base = self.git("rev-parse", "HEAD")
        policy = nominated_policy(config)
        run = new_run(self.run["repository"], "operator", 30, policy, "main",
                      config["single_issue_check"], mode=ORDINARY)
        run["checkout"] = str(self.root)
        issue = {"number": 30, "title": "Add a number", "body": "An offline fixture.",
                 "state": "open", "user": {"login": "author"},
                 "html_url": f"https://github.com/{run['repository']}/issues/30"}
        provider = {"name": "github-copilot", "hook_files": {}}
        version = revision == REVISION
        context_run = {**run, "version": 3, "grant": {"admission_revision": REVISION} if version else {}}
        grant = {
            "version": revision, "mode": ORDINARY, "run_id": run["id"], "host": "github.com",
            "state": str(state),
            **{key: run[key] for key in ("repository", "operator", "issue", "base", "check", "checkout")},
            **model_binding(run), "base_sha": base, "read_only_decision": "readonly",
            "issue_digest": evidence_digest({key: issue[key] for key in ("title", "body")}),
            "steps": {ORDINARY: list(ACCEPTED_STEPS if version else ORDINARY_STEPS)},
            "role_limits": {ORDINARY: 4 if version else 5},
            "role_flags": {key: value for key, value in ROLE_FLAGS.items() if not version or key != "intake"},
            "usage_nano_credits": 100, "provider": provider,
            "inputs": pinned_inputs(validation_context(self.root, context_run, "preflight")),
            "poll": {"reads": 3, "seconds": 10, "interval": 1},
            "source_paths": list(source_paths),
        }
        if version:
            grant.update(target_job=target, intake_acceptance=acceptance if acceptance is not None else
                         {"decision": "ACCEPT", "reference": "maintainer-nomination", "risk": "low", "surfaces": []})
        grant_path.write_text(json.dumps(grant))
        grant_path.chmod(0o600)
        receipt_path.write_text(json.dumps({
            "gate": "B", "approved": True, "run_id": run["id"], "operator": run["operator"],
            "grant_sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest(),
            "read_only_decision": "readonly",
        }))
        receipt_path.chmod(0o600)
        with patch("nominated_validation.new_run", return_value=run):
            create(state, self.root, run["repository"], run["operator"], 30, mode=ORDINARY,
                   grant_path=grant_path, receipt_path=receipt_path)
        def readonly(root, label, argv, deadline, *, attempts):
            self.assertEqual(argv[:6], ["gh", "api", "--hostname", "github.com", "--method", "GET"])
            if label == "issue":
                return json.dumps(issue)
            if label == "protection":
                return json.dumps({"required_status_checks": {"checks": [
                    {"context": run["check"]["name"], "app_id": run["check"]["app_id"]}]},
                    "enforce_admins": {"enabled": True}})
            self.assertEqual(label, "base")
            return base

        for patcher in (patch("_nominated_executor._read_preflight", side_effect=readonly),
                        patch("_nominated_executor.bound_environment", return_value={}),
                        patch("_nominated_executor.acp_has_model", side_effect=AssertionError("no intake ACP"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        return state, target, Mock(return_value=provider), issue

    def approved(self, state, operation):
        pending = read_run(state)["pending"]
        self.assertEqual(pending["operation"], operation)
        return {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                "decisions": {field: f"approve-{field}" for field in ORDINARY_APPROVALS[operation]}}

    def cancellation(self, state, target):
        run = read_run(state)
        action = next(item for item in run["history"] if item["operation"] == "create")
        return {"approved": True, "run_id": run["id"], "job": target, "action_id": action["id"],
                "action_digest": action["digest"], "reason": "Withdraw the offline nomination."}

    def test_maintainer_admission_routes_and_cancels_without_an_intake_launch(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        drive(state, self.root, perform, read_provider=provider)
        advance = self.approved(state, "advance-spec")
        path = self.root / "factory" / "jobs" / target
        job = json.loads((path / "job.json").read_text())
        self.assertEqual((job["stage"], job["intake"]["source"], job["admission"]["effect"]),
                         ("accepted", "maintainer", "not-started"))
        self.assertIn("code", job["agents"]["reviewers"])
        self.assertFalse(Path(job["worktree"]).exists())
        legacy = path.parent / "003-legacy-intake"
        legacy.mkdir()
        legacy_bytes = json.dumps({"id": legacy.name, "stage": "intake", "issue": 55}).encode()
        (legacy / "job.json").write_bytes(legacy_bytes)
        approval = self.cancellation(state, target)
        with self.assertRaisesRegex(ValidationError, "authorize the exact"):
            cancel_admission(state, self.root, {**approval, "job": legacy.name})
        issue_bytes = (path / "issue.md").read_bytes()
        result = cancel_admission(state, self.root, approval)
        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(json.loads((path / "job.json").read_text())["stage"], "cancelled")
        self.assertEqual((path / "issue.md").read_bytes(), issue_bytes)
        self.assertEqual((legacy / "job.json").read_bytes(), legacy_bytes)
        effect = Mock(side_effect=AssertionError("cancelled intake cannot dispatch"))
        with self.assertRaises(ValidationError):
            execute(state, self.root, advance, effect, read_provider=provider)
        effect.assert_not_called()
        self.assertEqual(read_run(state)["status"], "CANCELLED")
        self.assertFalse(Path(job["worktree"]).exists())
        rejected = subprocess.run([sys.executable, str(self.root / "factory/bin/dispatch"),
                                  target, "intake", "--print"], capture_output=True)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn(b"no authorized effect", rejected.stderr)
        job_command = runpy.run_path(str(self.root / "factory/bin/job"))
        try:
            with self.assertRaisesRegex(job_command["Refused"], legacy.name):
                job_command["require_slot"](None)
            job_command["require_slot"](legacy.name)
        finally:
            job_command["close_intake_locks"]()

    def test_maintainer_admission_reopens_publication_after_failed_acknowledgement(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        from _intake_admission import write_private

        def fail_ack(directory, name, content, **options):
            if name.startswith(".intake-intent-") and json.loads(content)["status"] == "published":
                raise OSError("simulated crash before acknowledgement")
            return write_private(directory, name, content, **options)

        with patch("_intake_admission.write_private", side_effect=fail_ack):
            with self.assertRaisesRegex(ValidationError, "create was not confirmed"):
                execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        path = self.root / "factory" / "jobs" / target
        initial = (path / "job.json").read_bytes()
        self.assertEqual(read_run(state)["status"], "BLOCKED")
        with patch("_nominated_executor.bound_environment", side_effect=AssertionError("no remote recovery")):
            result = recover_admission(state, self.root)
        self.assertEqual(result["intake_recovery"]["result"], "published")
        self.assertEqual(result["scenarios"][ORDINARY]["job"], target)
        self.assertEqual((path / "job.json").read_bytes(), initial)
        self.assertEqual([step["operation"] for step in result["history"]], ["preflight", "create"])

    def test_maintainer_admission_recovers_after_process_exit_at_publication(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        approval = self.approved(state, "create")
        from _intake_admission import _publish_exclusive

        def publish_then_exit(*args):
            _publish_exclusive(*args)
            os._exit(41)

        pid = os.fork()
        if pid == 0:
            try:
                with patch("_intake_admission._publish_exclusive", side_effect=publish_then_exit):
                    execute(state, self.root, approval, perform, read_provider=provider)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 41)
        self.assertEqual(read_run(state)["status"], "RUNNING")
        argv = [sys.executable, str(ROOT / "tests/nominated_validation.py"),
                "recover-admission", "--state", str(state)]
        result = subprocess.run(argv, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, "fresh recovery CLI refused the interrupted publication")
        run = read_run(state)
        self.assertEqual(run["intake_recovery"]["result"], "published")
        self.assertEqual(run["scenarios"][ORDINARY]["job"], target)
        self.assertEqual([step["operation"] for step in run["history"]], ["preflight", "create"])
        self.assertFalse((self.root / ".worktrees" / target).exists())

    def test_maintainer_admission_refuses_full_capacity_before_writing_an_intent(self):
        state, target, provider, _ = self.configure_admission(target="002-add-a-number")
        jobs = self.root / "factory/jobs"
        legacy = jobs / "001-legacy-intake"
        legacy.mkdir(parents=True)
        job_file = legacy / "job.json"
        original = json.dumps({"id": legacy.name, "stage": "intake", "issue": 55}).encode()
        job_file.write_bytes(original)
        drive(state, self.root, perform, read_provider=provider)
        with self.assertRaisesRegex(ValidationError, "create did not start: concurrency"):
            execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        self.assertEqual(read_run(state)["history"][-1]["outcome"], "refused")
        self.assertEqual(list(jobs.iterdir()), [legacy])
        self.assertFalse((jobs / target).exists())
        self.assertEqual(job_file.read_bytes(), original)

    def test_maintainer_missing_intent_does_not_admit_or_hold_a_job(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        from _intake_admission import write_private

        def fail_before_intent(directory, name, content, **options):
            if name.startswith(".intake-intent-"):
                raise OSError("simulated interruption before intent")
            return write_private(directory, name, content, **options)

        with patch("_intake_admission.write_private", side_effect=fail_before_intent):
            with self.assertRaisesRegex(ValidationError, "create was not confirmed"):
                execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        with self.assertRaisesRegex(ValidationError, "intake admission intent is missing"):
            recover_admission(state, self.root)
        self.assertFalse((self.root / "factory/jobs" / target).exists())
        command = runpy.run_path(str(self.root / "factory/bin/job"))
        try:
            command["require_slot"](None)
        finally:
            command["close_intake_locks"]()

    def test_maintainer_admission_closes_intact_unpublished_intent(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        with patch("_intake_admission._publish_exclusive", side_effect=OSError("simulated crash before rename")):
            with self.assertRaisesRegex(ValidationError, "create was not confirmed"):
                execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        jobs = self.root / "factory" / "jobs"
        self.assertFalse((jobs / target).exists())
        job_command = runpy.run_path(str(self.root / "factory/bin/job"))
        queue = job_command["cmd_queue"]
        queue.__globals__["gh_json"] = Mock(return_value=[{"number": 80, "title": "Queued fixture"}])
        try:
            with self.assertRaisesRegex(job_command["Refused"], target):
                job_command["require_slot"](None)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                queue()
            self.assertIn(f"hold\t30\t{target}\tunconfirmed", output.getvalue())
            self.assertIn("hold\t80\t-\t-", output.getvalue())
            job_command["close_intake_locks"]()
            result = recover_admission(state, self.root)
            self.assertEqual(result["intake_recovery"]["result"], "unpublished")
            self.assertIsNone(result["scenarios"][ORDINARY]["job"])
            job_command["require_slot"](None)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                queue()
            self.assertIn("new\t80\t-\t-", output.getvalue())
        finally:
            job_command["close_intake_locks"]()
        fresh, _, fresh_provider, _ = self.configure_admission(name="fresh-admission")
        self.assertNotEqual(read_run(state)["id"], read_run(fresh)["id"])
        drive(fresh, self.root, perform, read_provider=fresh_provider)
        execute(fresh, self.root, self.approved(fresh, "create"), perform, read_provider=fresh_provider)
        self.assertEqual(read_run(fresh)["scenarios"][ORDINARY]["job"], target)
        self.assertEqual(recover_admission(state, self.root)["intake_recovery"]["result"], "unpublished")

    def test_maintainer_cancel_persistence_failure_holds_slot_until_exact_retry(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        approval = self.cancellation(state, target)
        folder = self.root / "factory/jobs" / target
        directory = folder.stat()
        sync = os.fsync

        def fail_after_cancel_replace(fd):
            metadata = os.fstat(fd)
            if ((metadata.st_dev, metadata.st_ino) == (directory.st_dev, directory.st_ino)
                    and json.loads((folder / "job.json").read_text())["stage"] == "cancelled"):
                raise OSError("simulated cancellation directory sync failure")
            sync(fd)

        with patch.object(os, "fsync", side_effect=fail_after_cancel_replace):
            with self.assertRaisesRegex(ValidationError, "local intake job operation refused"):
                cancel_admission(state, self.root, approval)
        command = runpy.run_path(str(self.root / "factory/bin/job"))
        try:
            with self.assertRaisesRegex(command["Refused"], target):
                command["require_slot"](None)
        finally:
            command["close_intake_locks"]()
        with self.assertRaisesRegex(ValidationError, "local intake job operation refused"):
            cancel_admission(state, self.root, {**approval, "reason": "Not the recorded reason."})
        self.assertEqual(cancel_admission(state, self.root, approval)["status"], "CANCELLED")
        try:
            command["require_slot"](None)
        finally:
            command["close_intake_locks"]()

    def test_maintainer_first_effect_reservation_prevents_cross_process_cancel(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        drive(state, self.root, perform, read_provider=provider)
        receipt = state.with_name("cancel.json")
        receipt.write_text(json.dumps(self.cancellation(state, target)))
        receipt.chmod(0o600)
        argv = [sys.executable, str(ROOT / "tests/nominated_validation.py"), "cancel-admission",
                "--state", str(state), "--approval", str(receipt)]

        def effect_boundary(*args, **kwargs):
            contender = subprocess.run(argv, capture_output=True)
            self.assertNotEqual(contender.returncode, 0)
            self.assertIn(b"validation run is active", contender.stderr)
            job = json.loads((self.root / "factory/jobs" / target / "job.json").read_text())
            self.assertEqual(job["admission"]["effect"], "started")
            raise OSError("simulated interruption before worktree preparation")

        with patch("_nominated_executor.factory_operation", side_effect=effect_boundary):
            with self.assertRaisesRegex(ValidationError, "advance-spec was not confirmed"):
                execute(state, self.root, self.approved(state, "advance-spec"), perform, read_provider=provider)
        later = subprocess.run(argv, capture_output=True)
        self.assertNotEqual(later.returncode, 0)
        self.assertEqual(read_run(state)["status"], "BLOCKED")
        self.assertFalse((self.root / ".worktrees" / target).exists())
        command = runpy.run_path(str(self.root / "factory/bin/job"))
        try:
            with self.assertRaisesRegex(command["Refused"], target):
                command["require_slot"](None)
        finally:
            command["close_intake_locks"]()

    def test_maintainer_admission_advances_to_first_separately_approved_role(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        drive(state, self.root, perform, read_provider=provider)
        with self.fabricated_fetch() as fetch:
            execute(state, self.root, self.approved(state, "advance-spec"), perform, read_provider=provider)
            run = drive(state, self.root, perform, read_provider=provider)
            self.assertEqual(run["pending"]["operation"], "spec-writer")
            wrong = self.approved(state, "spec-writer")
            wrong["decisions"]["model_calls"] = "maintainer-nomination"
            with self.assertRaisesRegex(ValidationError, "nomination acceptance does not authorize"):
                execute(state, self.root, wrong, perform, read_provider=provider)
        self.assertTrue(fetch.is_file())
        self.assertTrue((self.root / ".worktrees" / target).is_dir())
        self.assertEqual([step["operation"] for step in run["history"]],
                         ["preflight", "create", "route", "advance-spec"])

    @contextmanager
    def fabricated_fetch(self):
        tools = self.directory / "tools"
        tools.mkdir()
        git = tools / "git"
        fetch = self.directory / "fabricated-fetch"
        git.write_text(f"#!/bin/sh\n"
                       f"if [ \"$1\" = fetch ]; then : > {shlex.quote(str(fetch))}; exit 0; fi\n"
                       f"exec {shlex.quote(shutil.which('git'))} \"$@\"\n")
        git.chmod(0o700)
        with patch.dict(os.environ, {"PATH": str(tools) + os.pathsep + os.environ["PATH"]}):
            yield fetch

    def test_maintainer_publication_never_overwrites_even_empty_destination(self):
        state, target, provider, _ = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        from _intake_admission import _publish_exclusive

        def conflict(directory, source, destination):
            os.mkdir(destination, dir_fd=directory)
            inode = os.stat(destination, dir_fd=directory).st_ino
            with self.assertRaises(FileExistsError):
                _publish_exclusive(directory, source, destination)
            self.assertEqual(os.stat(destination, dir_fd=directory).st_ino, inode)
            raise FileExistsError("simulated conflicting target")

        with patch("_intake_admission._publish_exclusive", side_effect=conflict):
            with self.assertRaisesRegex(ValidationError, "create was not confirmed"):
                execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        with self.assertRaisesRegex(ValidationError, "local intake job operation refused"):
            recover_admission(state, self.root)
        self.assertEqual(list((self.root / "factory/jobs" / target).iterdir()), [])

    def test_maintainer_issue_digest_change_is_refused_before_publication(self):
        state, target, provider, issue = self.configure_admission()
        drive(state, self.root, perform, read_provider=provider)
        issue["body"] = "Changed after the maintainer accepted."
        with self.assertRaisesRegex(ValidationError, "inputs changed"):
            execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        self.assertFalse((self.root / "factory/jobs" / target).exists())

    def test_maintainer_admission_refuses_checkout_monitor_without_executing_it(self):
        state, target, provider, _ = self.configure_admission()
        marker = self.directory / "monitor-ran"
        monitor = self.directory / "monitor"
        monitor.write_text(f"#!/bin/sh\n: > {shlex.quote(str(marker))}\n")
        monitor.chmod(0o700)
        self.git("config", "core.fsmonitor", str(monitor))
        with patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0", "GIT_CONFIG_PARAMETERS": ""}), \
             patch("_nominated_executor.bound_environment", side_effect=AssertionError("no account read")):
            with self.assertRaisesRegex(ValidationError, "configured Git filesystem monitor"):
                drive(state, self.root, perform, read_provider=provider)
        self.assertFalse(marker.exists())
        self.assertFalse((self.root / "factory/jobs" / target).exists())

    def test_maintainer_admission_rejects_legacy_grant_and_declined_acceptance(self):
        with self.assertRaisesRegex(ValidationError, "older runs are read-only"):
            self.configure_admission(revision=2)
        with self.assertRaisesRegex(ValidationError, "valid, exact maintainer intake acceptance"):
            self.configure_admission(acceptance={
                "decision": "REJECT", "reference": "nomination", "risk": "low", "surfaces": []})

    def test_scoped_ordinary_attempt_enforces_receipts_and_verifies_one_real_shaped_job(self):
        self.ordinary_fixture()

    def test_scoped_ordinary_blocked_builder_and_interrupted_publication(self):
        self.ordinary_fixture(blocked=True, interrupted="publish")

    def test_scoped_ordinary_interrupted_merge_is_not_replayed(self):
        self.ordinary_fixture(interrupted="merge")

    def test_maintainer_admission_preserves_exact_head_ordinary_verification(self):
        self.ordinary_fixture(admitted=True)

    def ordinary_fixture(self, *, blocked=False, interrupted=None, admitted=False):
        self.root = self.root.resolve()
        state = self.directory / "ordinary.json"
        grant_path, receipt_path = self.directory / "grant.json", self.directory / "receipt.json"
        config = load_config(self.root / "factory")
        paths = ["fixture/arithmetic.py", "fixture/test_arithmetic.py"]
        (self.root / "fixture").mkdir()
        for path in paths:
            (self.root / path).write_text("# original local fixture\n")
        entrypoint = self.root / "factory" / "checks.sh"
        checks = ("#!/usr/bin/env bash\nset -eu\n"
                  "grep -qx '# changed local fixture' fixture/arithmetic.py\n"
                  "grep -qx '# changed local fixture' fixture/test_arithmetic.py\n")
        entrypoint.write_text(checks)
        self.git("add", "fixture", "factory/checks.sh")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "Synthetic fixture base")
        base = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", base)
        run = new_run(self.run["repository"], "operator", 30, config["single_issue_model"], "main",
                      config["single_issue_check"], mode=ORDINARY)
        run["checkout"] = str(self.root)
        provider = {"name": "github-copilot", "hook_files": {}}
        grant = {
            "version": 1, "mode": ORDINARY, "run_id": run["id"], "host": "github.com",
            "state": str(state.resolve()),
            **{key: run[key] for key in ("repository", "operator", "issue", "base", "check", "checkout")},
            **model_binding(run),
            "base_sha": base, "issue_digest": "b" * 64, "read_only_decision": "readonly",
            "steps": {ORDINARY: list(ORDINARY_STEPS)}, "role_limits": {ORDINARY: 5}, "role_flags": ROLE_FLAGS,
            "usage_nano_credits": 100, "provider": provider,
            "inputs": pinned_inputs(validation_context(self.root, {**run, "version": 3}, "preflight")),
            "poll": {"reads": 3, "seconds": 10, "interval": 1}, "source_paths": paths,
        }

        def write_grant(value):
            grant_path.write_text(json.dumps(value))
            grant_path.chmod(0o600)
            receipt_path.write_text(json.dumps({
                "gate": "B", "approved": True, "run_id": run["id"], "operator": run["operator"],
                "grant_sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest(),
                "read_only_decision": value["read_only_decision"],
            }))
            receipt_path.chmod(0o600)

        job_id = "001-ordinary"
        if admitted:
            state, job_id, _, _ = self.configure_admission(source_paths=paths)
            run = read_run(state)
            grant = read_scope(state, run)
        else:
            with patch("nominated_validation.new_run", return_value=run):
                for invalid in ({key: val for key, val in grant.items() if key != "source_paths"},
                                {**grant, "mode": "pilot"}):
                    write_grant(invalid)
                    with self.assertRaises(ValidationError):
                        create(state, self.root, run["repository"], run["operator"], 30,
                               mode=ORDINARY, grant_path=grant_path, receipt_path=receipt_path)
                    self.assertFalse(state.exists())
                write_grant(grant)
                if not interrupted:
                    body = json.loads(receipt_path.read_text())
                    receipt_path.write_text(json.dumps({**body, "read_only_decision": "not-approved"}))
                    with self.assertRaisesRegex(ValidationError, "read-only scope"):
                        create(state, self.root, run["repository"], run["operator"], 30,
                               mode=ORDINARY, grant_path=grant_path, receipt_path=receipt_path)
                    self.assertFalse(state.exists())
                    write_grant(grant)
                # Exercise the historical protocol as a synthetic saved record, not a new CLI run.
                attach_scope(state, run, grant_path, receipt_path)
                claim_scope(state, run)
                save_run(state, run, replace=False)

        branch = f"factory/{job_id}"
        worktree = self.root / ".worktrees" / job_id
        folder = self.root / "factory" / "jobs" / job_id
        job_file = folder / "job.json"
        issue_url = f"https://github.com/{run['repository']}/issues/30"
        operations, reads = [], []

        def fake_operation(root, record, op, authority):
            operations.append(op)
            if admitted and op in {"preflight", "create", "route", "advance-spec", "committed-gate"}:
                if op == "advance-spec":
                    with self.fabricated_fetch():
                        perform(root, record, op, authority)
                else:
                    perform(root, record, op, authority)
                return
            if op == "preflight":
                record["preflight"] = {"base": base, "issue_digest": grant["issue_digest"],
                                       "check": grant["check"]}
                return
            if op == "create":
                folder.mkdir(parents=True)
                job_file.write_text(json.dumps({
                    "id": job_id, "pipeline": "nominated", "issue": 30, "round": 0, "stage": "intake",
                    "issue_url": issue_url, "branch": branch, "worktree": str(worktree), "pr": None,
                    "model_policy": run_policy(record), "candidate": None,
                }))
                record["scenarios"][ORDINARY]["job"] = job_id
                return
            job = json.loads(job_file.read_text())
            if op == "advance-spec":
                worktree.parent.mkdir()
                worktree_git(root, "worktree", "add", "-qb", branch, str(worktree), "main")
                job["stage"] = "spec"
            if op == "advance-build":
                (folder / "round-1").mkdir()
                job.update(round=1, stage="build")
            if op in ROLES:
                self.assertTrue(authority["model_calls"])
                usage = folder / "usage"
                usage.mkdir(exist_ok=True)
                model = run_policy(record)["roles"][op]
                metadata = {"id": str(uuid.uuid4()), "role": op, "model": model, "status": "complete"}
                report = f"STATUS: BLOCKED\n{CHECKS_HANDOFF}\n" if blocked else "STATUS: READY\n"
                stem = "001-builder-round-1" if op == "builder" else op
                if op == "builder":
                    metadata["output_digest"] = evidence_digest(report)
                (usage / f"{stem}.meta.json").write_text(json.dumps(metadata))
                (usage / f"{stem}.json").write_text(json.dumps({
                    "currentModel": model, "totalNanoAiu": 1, "modelMetrics": {model: {"totalNanoAiu": 1}},
                }))
            if op == "builder":
                for path in paths:
                    (worktree / path).write_text("# changed local fixture\n")
                (folder / "build.md").write_text(report)
            if op == "runner-before":
                self.assertTrue(authority["blocked_checks_only"] and authority["runner_checks"])
                self.assertEqual((folder / "build.md").read_text(), f"STATUS: BLOCKED\n{CHECKS_HANDOFF}\n")
                inputs = record["active"]["context"]["runner_inputs"]
                self.assertEqual(inputs["checks_digest"], evidence_digest(checks))
                self.assertEqual(inputs["worktree"], str(worktree))
            if op == "candidate":
                head = commit_candidate(worktree, branch, base, config["protected_paths"], "Ordinary fixture")
                job["candidate"] = {"head": head, "base": base, "publication": "not-started"}
            candidate = job.get("candidate") or {}
            head = candidate.get("head")
            if op == "committed-gate":
                self.assertTrue(authority["committed_gate"])
                factory_operation(root, record, op, authority)
            if op == "publish":
                self.assertTrue(authority["target_check"])
                if interrupted == op:
                    candidate["publication"] = "push-started"
                    job_file.write_text(json.dumps(job))
                    raise ValidationError("fixture publication outcome unavailable")
                candidate["publication"] = "confirmed"
                job.update(pr=31, pr_url=f"https://github.com/{run['repository']}/pull/31")
            if op == "advance-gate":
                job["stage"] = "gate"
            if op == "remote-check":
                self.assertEqual(reads, ["PENDING", "PASS"])
                invoke = Mock(return_value=(0, ""))
                factory_operation(root, record, op, authority, invoke)
                self.assertEqual(invoke.call_args.args[1][2:], ["advance", job_id, "review"])
                invoke.assert_called_once()
                job.update(stage="review", remote_gate="PASS")
            if op == "reviewer-code":
                (folder / "round-1" / "review-code.md").write_text(f"VERDICT: PASS\nCOMMIT: {head}\n")
                job["reviews"] = {"code": "PASS"}
            if op == "advance-approve":
                self.assertEqual(record["active"]["authority"]["derived"], "publish-target_check")
                job["stage"] = "approve"
            if op == "approver":
                (folder / "decision.md").write_text(f"APPROVE\nCOMMIT: {head}\n")
            if op == "merge":
                if interrupted == op:
                    candidate["merge"] = "started"
                    job_file.write_text(json.dumps(job))
                    raise ValidationError("fixture merge outcome unavailable")
                candidate.update(merge="confirmed", merge_acknowledgement=evidence_digest(
                    child_approval(record, job, op, authority)))
                job["stage"] = "merged"
                self.git("update-ref", "refs/remotes/origin/main", head)
            if op == "verify-ordinary":
                pages = [{"total_count": 1, "check_runs": [
                    {"name": record["check"]["name"], "app": {"id": record["check"]["app_id"]},
                     "head_sha": head, "status": "completed", "conclusion": "success"}]}]
                pull = {"number": 31, "state": "MERGED", "headRefOid": head, "headRefName": branch,
                        "baseRefName": "main", "isCrossRepository": False, "mergeCommit": {"oid": "c" * 40}}
                replies = [pull, pages, pull, {"number": 30, "state": "CLOSED", "url": issue_url}]
                for bad in ({**job, "issue_url": issue_url.replace("/issues/30", "/issues/31")},
                            {**job, "issue_url": issue_url.replace(run["repository"], "wrong/repo")},
                            {**job, "issue_url": 30},
                            {**job, "candidate": {**candidate, "head": "invalid"}}):
                    job_file.write_text(json.dumps(bad))
                    invoke = Mock()
                    with self.assertRaises(ValidationError):
                        verify_ordinary(root, record, invoke)
                    invoke.assert_not_called()
                job_file.write_text(json.dumps(job))
                wrong = Mock(return_value=json.dumps({**pull, "headRefOid": "e" * 40}))
                with self.assertRaises(ValidationError):
                    verify_ordinary(root, record, wrong)
                wrong.assert_called_once()
                wrong_app = [{**pages[0], "check_runs": [
                    {**pages[0]["check_runs"][0], "app": {"id": 9}}]}]
                mismatch = Mock(side_effect=[json.dumps(pull), json.dumps(wrong_app)])
                with self.assertRaises(ValidationError):
                    verify_ordinary(root, record, mismatch)
                self.assertEqual(mismatch.call_count, 2)
                verify_ordinary(root, record, Mock(side_effect=[json.dumps(reply) for reply in replies]))
                return
            job_file.write_text(json.dumps(job))

        def sample(*_):
            reads.append("PASS" if reads else "PENDING")
            return reads[-1]

        options = {"read_provider": lambda *_: provider,
                   "observer": lambda *_: {"result": "UNKNOWN", "reason": "browser-unavailable"}}
        with patch("_nominated_runner.capabilities",
                   side_effect=AssertionError("ordinary must not use grant capabilities")), \
                patch("_nominated_runner._reconcile_interrupted_merge",
                      side_effect=AssertionError("ordinary must not enter recovery")):
            steps = ACCEPTED_STEPS if admitted else ORDINARY_STEPS
            for op in steps:
                if op not in ORDINARY_APPROVALS or (op == "runner-before" and not blocked):
                    continue
                paused = drive(state, self.root, fake_operation, sample=sample, sleep=lambda _: None, **options)
                self.assertEqual(paused["pending"]["operation"], op)
                pending = paused["pending"]
                authority = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                             "decisions": {flag: f"{op}-{flag}" for flag in ORDINARY_APPROVALS[op]}}
                count = len(operations)
                with self.assertRaises(ValidationError):
                    execute(state, self.root, {**authority, "decisions": {}}, fake_operation, **options)
                self.assertEqual(len(operations), count)
                if op == "create":
                    for bad in ({**authority, "digest": "a" * 64},
                                {**authority, "decisions": {"create_job": grant["read_only_decision"]}}):
                        with self.assertRaises(ValidationError):
                            execute(state, self.root, bad, fake_operation, **options)
                    self.assertEqual(len(operations), count)
                if op == "intake":
                    bad = {**authority, "decisions": {
                        "model_calls": "create-create_job", "intake_write": "only-intake"}}
                    with self.assertRaisesRegex(ValidationError, "already used"):
                        execute(state, self.root, bad, fake_operation, **options)
                if op == "spec-writer" and not admitted:
                    measured = folder / "usage" / "intake.json"
                    content = measured.read_text()
                    for missing in (None, json.dumps({"currentModel": config["single_issue_model"],
                                                     "totalNanoAiu": 100, "modelMetrics": {
                                                         config["single_issue_model"]: {"totalNanoAiu": 100}}})):
                        if missing is None:
                            measured.unlink()
                        else:
                            measured.write_text(missing)
                        with self.assertRaisesRegex(ValidationError, "usage"):
                            execute(state, self.root, authority, fake_operation, **options)
                        self.assertEqual(len(operations), count)
                    measured.write_text(content)
                if op == "candidate" and not interrupted:
                    protected = {**grant, "source_paths": ["factory/checks.sh", *paths]}
                    with self.assertRaisesRegex(ValidationError, "protected candidate path"):
                        check_candidate(self.root, paused, protected, op)
                    path = worktree / paths[1]
                    path.write_text("# original local fixture\n")
                    with self.assertRaisesRegex(ValidationError, "paths differ"):
                        execute(state, self.root, authority, fake_operation, **options)
                    path.unlink()
                    path.symlink_to(worktree / paths[0])
                    with self.assertRaises(ValidationError):
                        execute(state, self.root, authority, fake_operation, **options)
                    path.unlink()
                    path.write_text("# changed local fixture\n")
                if op == "committed-gate" and not interrupted:
                    entrypoint.write_text(checks + "# changed\n")
                    with self.assertRaisesRegex(ValidationError, "trusted factory"):
                        execute(state, self.root, authority, fake_operation, **options)
                    entrypoint.write_text(checks)
                    git_head = text(worktree_git(worktree, "rev-parse", "HEAD"))
                    worktree_git(worktree, "checkout", "--detach", base)
                    with self.assertRaises(ValidationError):
                        execute(state, self.root, authority, fake_operation, **options)
                    worktree_git(worktree, "checkout", branch)
                    self.assertEqual(text(worktree_git(worktree, "rev-parse", "HEAD")), git_head)
                if op in {"candidate", "committed-gate"} and not interrupted:
                    for symlink in (False, True):
                        extra = worktree / ("unrelated.py" if op == "candidate" else "dirty.py")
                        if symlink:
                            extra.symlink_to(worktree / paths[0])
                        else:
                            extra.write_text("# outside the grant\n")
                        with self.assertRaises(ValidationError):
                            execute(state, self.root, authority, fake_operation, **options)
                        self.assertEqual(len(operations), count)
                        extra.unlink()
                if op == interrupted:
                    with self.assertRaisesRegex(ValidationError, "not confirmed"):
                        execute(state, self.root, authority, fake_operation, **options)
                    observed = drive(state, self.root, fake_operation, **options)
                    self.assertEqual(observed["status"], "BLOCKED")
                    self.assertEqual(observed["history"][-1]["outcome"], "uncertain")
                    with self.assertRaises(ValidationError):
                        execute(state, self.root, authority, fake_operation, **options)
                    self.assertEqual(operations.count(op), 1)
                    self.assertEqual(envelope(self.root, observed)["overall"], "UNKNOWN")
                    if blocked:
                        self.assertEqual(operations.count("runner-before"), 1)
                    return
                execute(state, self.root, authority, fake_operation, **options)

            completed = drive(state, self.root, fake_operation, sample=sample, sleep=lambda _: None, **options)
            self.assertEqual(completed["status"], "COMPLETE")
            self.assertEqual(operations, [step for step in steps if step != "runner-before"])
            self.assertEqual(completed["scenarios"][ORDINARY]["evidence"]["remote_check"], "PASS")
            output = envelope(self.root, completed)
            self.assertEqual((output["dashboard"], output["overall"]), ("UNKNOWN", "UNKNOWN"))
            self.assertEqual(output["usage"]["invocation_count"], 4 if admitted else 5)
            drive(state, self.root, fake_operation, **options)
            self.assertEqual(len(operations), len(steps) - 1)

    def test_prepare_restart_and_no_replay_after_uncertainty(self):
        pending = prepare(self.state, self.root)
        self.assertEqual(pending["operation"], "preflight")
        with locked_run(self.state) as saved:
            self.assertEqual(envelope(self.root, saved)["status"], "PAUSED")
            self.assertEqual(saved["pending"], pending)
        approval = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}
        execute(self.state, self.root, approval,
                lambda root, run, operation, authority: run.update(preflight={"mock": True}))
        next_pending = prepare(self.state, self.root)
        self.assertEqual(next_pending["operation"], "create")
        wrong = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}
        with self.assertRaises(ValidationError):
            execute(self.state, self.root, wrong, lambda *_: self.fail("must not execute"))
        right = {"approved": True, "action_id": next_pending["id"], "digest": next_pending["digest"]}
        calls = []

        def uncertain(*_):
            calls.append("started")
            raise ValidationError("outcome unavailable")

        with self.assertRaisesRegex(ValidationError, "inspect"):
            execute(self.state, self.root, right, uncertain)
        with self.assertRaises(ValidationError):
            execute(self.state, self.root, right, uncertain)
        self.assertEqual(calls, ["started"])
        self.assertEqual(json.loads(self.state.read_text())["status"], "BLOCKED")

    def test_synthetic_scoped_run_stays_offline_and_uncertain_action_is_not_replayed(self):
        state = self.directory / "synthetic-scoped-run.json"
        grant_path = self.directory / "synthetic-grant.json"
        receipt_path = self.directory / "synthetic-receipt.json"
        config = load_config(self.root / "factory")
        policy = nominated_policy(config) if "nominated_models" in config else config.get("single_issue_model")
        run = new_run(self.run["repository"], self.run["operator"], 8, policy,
                      config.get("base_branch"), config.get("single_issue_check"))
        run["checkout"] = str(self.root.resolve(strict=True))
        scoped_context_run = copy.deepcopy(run)
        scoped_context_run["version"] = 3
        provider = {"name": "github-copilot", "hook_files": {}}
        grant = {
            "version": 2 if "model_policy" in run else 1,
            "run_id": run["id"],
            "host": "github.com",
            "state": str(state.resolve()),
            **{key: run[key] for key in ("repository", "operator", "issue", "base", "check", "checkout")},
            **model_binding(run),
            "base_sha": self.git("rev-parse", "HEAD"),
            "issue_digest": "b" * 64,
            "role_limits": {"failing-check": 3, "success": 5},
            "steps": {scenario: [operation for operation in sequence if operation in GRANTED[scenario]]
                      for scenario, sequence in STEPS.items()},
            "role_flags": ROLE_FLAGS,
            "usage_nano_credits": 100,
            "inputs": pinned_inputs(validation_context(self.root, scoped_context_run, "preflight")),
            "provider": provider,
            "poll": {"reads": 3, "seconds": 10, "interval": 1},
            "source_paths": ["factory/checks.sh"],
        }
        grant_path.write_text(json.dumps(grant))
        grant_path.chmod(0o600)
        raw_grant_digest = hashlib.sha256(grant_path.read_bytes()).hexdigest()
        receipt = {"gate": "B", "run_id": run["id"], "approved": True,
                   "grant_sha256": raw_grant_digest, "operator": run["operator"]}
        receipt_path.write_text(json.dumps(receipt))
        receipt_path.chmod(0o600)

        with patch("nominated_validation.new_run", return_value=run):
            created = create(state, self.root, run["repository"], run["operator"], run["issue"],
                             grant_path=grant_path, receipt_path=receipt_path)
        self.assertEqual(created["issue"], 8)
        self.assertEqual(read_scope(state, created)["source_paths"], ["factory/checks.sh"])
        self.assertEqual(created["grant"]["digest"], raw_grant_digest)

        original_grant = grant_path.read_bytes()
        grant_path.write_text(json.dumps({**grant, "source_paths": ["factory/other.py"]}))
        refused = Mock()
        with self.assertRaisesRegex(ValidationError, "Gate B"):
            drive(state, self.root, refused, context_reader=validation_context,
                  read_provider=lambda *_: provider)
        refused.assert_not_called()
        grant_path.write_bytes(original_grant)

        callback = Mock(side_effect=ValidationError("offline fixture outcome unavailable"))
        with self.assertRaisesRegex(ValidationError, "inspect"):
            drive(state, self.root, callback, context_reader=validation_context,
                  read_provider=lambda *_: provider)
        drive(state, self.root, callback, context_reader=validation_context,
              read_provider=lambda *_: provider)
        callback.assert_called_once()
        self.assertEqual(json.loads(state.read_text())["status"], "BLOCKED")

    def test_default_create_attach_drives_marker_guard_and_real_candidate_commit(self):
        self.root = self.root.resolve(strict=True)
        fixture_dir = self.root / "fixture"
        fixture_dir.mkdir()
        (fixture_dir / "arithmetic.py").write_text("def identity(value):\n    return value\n")
        (fixture_dir / "test_arithmetic.py").write_text("# baseline fixture\n")
        self.git("add", "--", "fixture")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "Synthetic fixture base")
        base = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", base)

        state = self.directory / "default-create-attach.json"
        grant_path = self.directory / "default-create-attach-grant.json"
        receipt_path = self.directory / "default-create-attach-receipt.json"
        config = load_config(self.root / "factory")
        policy = nominated_policy(config) if "nominated_models" in config else config.get("single_issue_model")
        repository = "jasonpanggit/software-factory-v2-sandbox"
        operator = "operator"
        issue = 8
        fixed_id = uuid.UUID("00000000-0000-4000-8000-000000000123")
        original_uuid4 = uuid.uuid4
        fixed_returns = []

        def deterministic_uuid4():
            if len(fixed_returns) < 2:
                fixed_returns.append(fixed_id.hex)
                return fixed_id
            return original_uuid4()

        with patch("_validation_state.uuid.uuid4", side_effect=deterministic_uuid4):
            fixture_run = new_run(repository, operator, issue, policy,
                                  config.get("base_branch"), config.get("single_issue_check"))
            fixture_run["checkout"] = str(self.root.resolve(strict=True))
            self.assertFalse(state.exists())
            scoped_context_run = copy.deepcopy(fixture_run)
            scoped_context_run["version"] = 3
            provider = {"name": "github-copilot", "hook_files": {}}
            paths = ["fixture/arithmetic.py", "fixture/test_arithmetic.py"]
            grant = {
                "version": 2 if "model_policy" in fixture_run else 1,
                "run_id": fixture_run["id"],
                "host": "github.com",
                "state": str(state.resolve()),
                **{key: fixture_run[key] for key in
                   ("repository", "operator", "issue", "base", "check", "checkout")},
                **model_binding(fixture_run),
                "base_sha": base,
                "issue_digest": "b" * 64,
                "role_limits": {"failing-check": 3, "success": 5},
                "steps": {scenario: [operation for operation in sequence
                                     if operation in GRANTED[scenario]]
                          for scenario, sequence in STEPS.items()},
                "role_flags": ROLE_FLAGS,
                "usage_nano_credits": 100,
                "inputs": pinned_inputs(validation_context(
                    self.root, scoped_context_run, "preflight")),
                "provider": provider,
                "poll": {"reads": 3, "seconds": 10, "interval": 1},
                "source_paths": paths,
            }
            grant_path.write_text(json.dumps(grant))
            grant_path.chmod(0o600)
            digest = hashlib.sha256(grant_path.read_bytes()).hexdigest()
            receipt_path.write_text(json.dumps({
                "gate": "B", "run_id": fixture_run["id"], "approved": True,
                "grant_sha256": digest, "operator": operator,
            }))
            receipt_path.chmod(0o600)

            created = create(state, self.root, repository, operator, issue,
                             grant_path=grant_path, receipt_path=receipt_path)
            self.assertEqual(fixed_returns, [fixed_id.hex, fixed_id.hex])
            self.assertEqual((created["scenario"], created["cursor"]),
                             ("failing-check", 0))
            self.assertEqual(created["id"], fixture_run["id"])
            self.assertEqual(read_scope(state, created)["source_paths"], paths)

            protected_paths = load_config(self.root / "factory")["protected_paths"]
            callbacks = []

            class StopAfterPublish(BaseException):
                pass

            def assert_marker_authority(run):
                events = [entry for entry in run["history"]
                          if entry.get("operation") == "inject-marker"]
                self.assertEqual(len(events), 1)
                entry = events[0]
                self.assertEqual(
                    (entry["run"], entry["scenario"], entry["cursor"], entry["outcome"],
                     entry["authority"]),
                    (created["id"], "failing-check",
                     FIRST.index("inject-marker"), "confirmed", {"grant": digest}),
                )

            def effect(root, run, operation, authority):
                if operation == "preflight":
                    run["preflight"] = {"base": base, "issue_digest": "b" * 64}
                elif operation == "create":
                    job_id = "008-gate-a"
                    branch = "factory/008-gate-a"
                    worktree = root / ".worktrees" / job_id
                    worktree.parent.mkdir(parents=True, exist_ok=True)
                    worktree_git(root, "worktree", "add", "-qb", branch,
                                 str(worktree), "main")
                    folder = root / "factory" / "jobs" / job_id
                    folder.mkdir(parents=True)
                    (folder / "job.json").write_text(json.dumps({
                        "id": job_id, "pipeline": "nominated", "issue": issue,
                        "issue_url": f"https://github.com/{repository}/issues/{issue}",
                        "branch": branch, "worktree": str(worktree), "pr": 8,
                        "candidate": None,
                    }))
                    run["scenarios"][run["scenario"]]["job"] = job_id
                elif operation in {"intake", "spec-writer", "builder"}:
                    job = json.loads((root / "factory" / "jobs" /
                                      run["scenarios"][run["scenario"]]["job"] /
                                      "job.json").read_text())
                    usage = root / "factory" / "jobs" / job["id"] / "usage"
                    usage.mkdir(parents=True, exist_ok=True)
                    model = run_policy(run)["roles"][operation]
                    (usage / f"{operation}.meta.json").write_text(json.dumps({
                        "id": str(uuid.uuid4()), "role": operation,
                        "model": model, "status": "complete",
                    }))
                    (usage / f"{operation}.json").write_text(json.dumps({
                        "currentModel": model, "totalNanoAiu": 1,
                        "modelMetrics": {model: {"totalNanoAiu": 1}},
                    }))
                    if operation == "builder":
                        worktree = Path(job["worktree"])
                        (worktree / paths[0]).write_text("# nominated source\n")
                        (worktree / paths[1]).write_text("# nominated test\n")
                        (root / "factory" / "jobs" / job["id"] /
                         "build.md").write_text("STATUS: READY\nSynthetic offline report.\n")
                elif operation == "inject-marker":
                    job_path = (root / "factory" / "jobs" /
                                run["scenarios"][run["scenario"]]["job"] / "job.json")
                    job = json.loads(job_path.read_text())
                    marker = Path(job["worktree"]) / FAILURE_MARKER
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.write_bytes(FAILURE_MARKER_CONTENT.encode())
                    job["fixture_injection"] = {"status": "confirmed"}
                    job_path.write_text(json.dumps(job))
                elif operation == "candidate":
                    assert_marker_authority(run)
                    job_path = (root / "factory" / "jobs" /
                                run["scenarios"][run["scenario"]]["job"] / "job.json")
                    job = json.loads(job_path.read_text())
                    worktree = Path(job["worktree"])
                    self.assertFalse(any(fnmatch.fnmatch(FAILURE_MARKER, pattern)
                                         for pattern in protected_paths))
                    head = commit_candidate(worktree, job["branch"], base, protected_paths,
                                            "Synthetic authorized candidate")
                    job["candidate"] = {"base": base, "head": head}
                    job_path.write_text(json.dumps(job))
                    callbacks.append(operation)
                elif operation == "publish":
                    assert_marker_authority(run)
                    callbacks.append(operation)
                    raise StopAfterPublish()

            with self.assertRaises(StopAfterPublish):
                drive(state, self.root, effect,
                      context_reader=validation_context,
                      read_provider=lambda *_: provider,
                      sample=lambda *_: "FAIL")

        self.assertEqual(callbacks, ["candidate", "publish"])
        persisted = read_run(state)
        history = [entry for entry in persisted["history"]
                   if entry.get("operation") == "inject-marker"]
        self.assertEqual(len(history), 1)
        job_id = persisted["scenarios"]["failing-check"]["job"]
        job_path = self.root / "factory" / "jobs" / job_id / "job.json"
        job = json.loads(job_path.read_text())
        worktree = Path(job["worktree"])
        self.assertEqual(text(worktree_git(
            worktree, "ls-tree", job["candidate"]["head"], "--", FAILURE_MARKER)).split()[0],
            "100644")
        self.assertEqual(worktree_git(
            worktree, "show", f"{job['candidate']['head']}:{FAILURE_MARKER}").stdout,
            FAILURE_MARKER_CONTENT.encode())

    def test_cli_status_and_prepare_do_not_start_live_actions(self):
        script = str(ROOT / "tests" / "nominated_validation.py")
        for action in ("status", "prepare"):
            result = subprocess.run([sys.executable, script, action, "--state", str(self.state)],
                                    text=True, capture_output=True, check=True)
            output = json.loads(result.stdout)
            self.assertEqual(output["status"], "PAUSED")
            self.assertEqual(output["usage"]["invocation_count"], 0)
            self.assertEqual(output["report_state"], "current")
            self.assertTrue(Path(output["report_path"]).is_file())
            self.assertEqual(output["overall"], "UNKNOWN")
            if action == "status":
                self.assertFalse(self.state.with_suffix(".json.lock").exists())
        self.assertEqual(output["pending"]["operation"], "preflight")
        self.assertEqual(output["approval_fields"], ["approved", "action_id", "digest"])

    def test_status_reads_known_usage_without_completing_interrupted_role(self):
        with locked_run(self.state) as run:
            folder = self.new_job(run, first=True)
            run["cursor"] = FIRST.index("builder")
            action = propose(run, "builder", "failing-check", {})
            begin(run, self.approval(action), {})
            save_run(self.state, run)
        usage = folder / "usage"
        usage.mkdir()
        model = run["model"]
        (usage / "builder.meta.json").write_text(json.dumps(
            {"id": "c148239a-4160-488f-a7eb-65df9fcf8181", "model": model,
             "role": "builder", "status": "complete"}))
        (usage / "builder.json").write_text(json.dumps(
            {"currentModel": model, "totalNanoAiu": 0,
             "modelMetrics": {model: {"totalNanoAiu": 0}}}))
        before = self.state.read_bytes()
        script = str(ROOT / "tests" / "nominated_validation.py")
        result = subprocess.run([sys.executable, script, "status", "--state", str(self.state)],
                                text=True, capture_output=True, check=True)
        output = json.loads(result.stdout)
        self.assertEqual(output["status"], "RUNNING")
        self.assertEqual(output["active"]["id"], action["id"])
        self.assertEqual(output["report_state"], "stale")
        self.assertEqual(output["usage"]["invocation_count_status"], "partial")
        self.assertEqual(output["usage"]["invocation_count"], 1)
        self.assertEqual(output["usage"]["nano_credits"], 0)
        self.assertEqual(output["usage"]["status"], "partial")
        self.assertEqual(self.state.read_bytes(), before)

    def test_approval_files_must_be_private_regular_files(self):
        approval = self.directory / "approval.json"
        approval.write_text('{"approved": true}')
        approval.chmod(0o644)
        with self.assertRaisesRegex(ValidationError, "owner-only"):
            read_approval(approval)
        approval.chmod(0o600)
        self.assertTrue(read_approval(approval)["approved"])
        link = self.directory / "approval-link.json"
        link.symlink_to(approval)
        with self.assertRaises(ValidationError):
            read_approval(link)

    def test_changed_check_script_invalidates_prepared_action(self):
        pending = prepare(self.state, self.root)
        approval = {"approved": True, "action_id": pending["id"], "digest": pending["digest"]}
        with (self.root / "factory" / "checks.sh").open("a") as checks:
            checks.write("\n# changed\n")
        with self.assertRaisesRegex(ValidationError, "inputs changed"):
            execute(self.state, self.root, approval, lambda *_: self.fail("must not execute"))
        with locked_run(self.state) as run:
            self.assertEqual(run["status"], "PAUSED")

    @staticmethod
    def approval(pending):
        return {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                **{field: True for field in required_fields(pending["operation"])}}

    def new_job(self, run, *, first):
        job_id = "001-test" if first else "002-test"
        folder = self.root / "factory" / "jobs" / job_id
        folder.mkdir(parents=True)
        job = {"id": job_id, "pipeline": "nominated", "issue": 7,
               "issue_url": f"https://github.com/{run['repository']}/issues/7",
               "branch": f"factory/{job_id}", "pr": None, "candidate": None,
               "worktree": str(self.root / ".worktrees" / job_id)}
        (folder / "job.json").write_text(json.dumps(job))
        run["scenarios"][run["scenario"]]["job"] = job_id
        return folder

    def verified_attempt(self, root, run, operation, approval):
        first = operation == "verify-failure"
        scenario = run["scenarios"][run["scenario"]]
        head, pr, remote = ("a" * 40, 9, "FAIL") if first else ("b" * 40, 10, "PASS")
        result = {"job": scenario["job"], "pr": pr, "head": head, "base": "c" * 40,
                  "check": run["check"], "remote_check": remote,
                  "pr_state": "OPEN" if first else "MERGED"}
        extras = {"local_gate": "PASS"}
        if not first:
            extras.update(review="PASS", decision="APPROVE", merge="confirmed",
                          first_unchanged=run["scenarios"]["failing-check"]["evidence"])
        scenario.update(result="PASS", evidence=result, verified=extras)

    def arrange_first_verifier(self):
        with locked_run(self.state) as run:
            self.new_job(run, first=True)
            run["cursor"] = FIRST.index("verify-failure")
            save_run(self.state, run)
        return self.approval(prepare(self.state, self.root))

    def test_confirmation_is_saved_before_capture_error_and_not_replayed(self):
        approval = self.arrange_first_verifier()
        with patch("_nominated_runner.capture_ui_snapshot", side_effect=OSError("cannot read")):
            execute(self.state, self.root, approval, self.verified_attempt)
        saved = read_run(self.state)
        first = saved["presentation"]["checkpoints"]["first"]
        self.assertEqual((first["state"], first["result"]), ("recorded", "UNKNOWN"))
        self.assertEqual(saved["history"][-1]["outcome"], "confirmed")
        self.assertIsNone(saved["active"])
        with self.assertRaises(ValidationError):
            execute(self.state, self.root, approval, Mock(side_effect=AssertionError("replay")))
        pending = prepare(self.state, self.root)
        self.assertTrue(pending["context"]["first_checkpoint"]["diagnostic_only"])

    def test_interrupted_observer_gets_one_recovery_from_frozen_inputs(self):
        approval = self.arrange_first_verifier()
        interrupted = Mock(side_effect=RuntimeError("unexpected browser interruption"))
        with self.assertRaisesRegex(RuntimeError, "unexpected browser"):
            execute(self.state, self.root, approval, self.verified_attempt, observer=interrupted)
        saved = read_run(self.state)
        first = saved["presentation"]["checkpoints"]["first"]
        self.assertEqual((first["state"], first["observation_attempts"]), ("attempting", 1))
        self.assertEqual(saved["history"][-1]["outcome"], "confirmed")
        self.assertIsNone(saved["pending"])
        self.assertIsNone(saved["active"])

        def timeout(run, record):
            self.assertEqual(record["observation_attempts"], 2)
            self.assertEqual(record["ui_snapshot"], first["ui_snapshot"])
            self.assertEqual(record["dashboard_digest"], first["dashboard_digest"])
            raise subprocess.TimeoutExpired("browser", 1)

        with patch("_nominated_runner.capture_ui_snapshot",
                   side_effect=AssertionError("must not recapture")):
            pending = prepare(self.state, self.root, observer=timeout)
        self.assertEqual(pending["operation"], "retry")
        self.assertTrue(pending["context"]["first_checkpoint"]["diagnostic_only"])
        first = read_run(self.state)["presentation"]["checkpoints"]["first"]
        self.assertEqual((first["result"], first["observation_attempts"]), ("UNKNOWN", 2))
        observer = Mock(side_effect=AssertionError("must not observe a third time"))
        self.assertEqual(prepare(self.state, self.root, observer=observer), pending)
        observer.assert_not_called()

    def test_pending_observation_cannot_be_filled_after_later_action(self):
        approval = self.arrange_first_verifier()
        with patch("_nominated_runner.refresh_report", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(ValidationError, "report write failed"):
                execute(self.state, self.root, approval, self.verified_attempt)
        with locked_run(self.state) as run:
            first = run["presentation"]["checkpoints"]["first"]
            self.assertEqual((first["state"], first["observation_attempts"]), ("pending", 0))
            run["history"].append({**run["history"][-1], "operation": "retry"})
            save_run(self.state, run)
        with patch("_nominated_runner.capture_ui_snapshot") as capture:
            with self.assertRaisesRegex(ValidationError, "pre-retry dashboard disposition"):
                prepare(self.state, self.root)
        capture.assert_not_called()
        first = read_run(self.state)["presentation"]["checkpoints"]["first"]
        self.assertEqual((first["state"], first["result"], first["reason"]),
                         ("recorded", "UNKNOWN", "observation-interrupted"))

    def test_first_dom_fail_blocks_retry(self):
        approval = self.arrange_first_verifier()
        observer = Mock(return_value={"result": "FAIL", "observed": {"report": False, "cards": []}})
        execute(self.state, self.root, approval, self.verified_attempt, observer=observer)
        with self.assertRaisesRegex(ValidationError, "disposition failed"):
            prepare(self.state, self.root)
        self.assertEqual(read_run(self.state)["dashboard"], "FAIL")

    def test_prepare_repairs_report_write_failure_without_replay(self):
        pending = prepare(self.state, self.root)
        warning = Mock()
        call = Mock()
        with patch("_nominated_runner.refresh_report", side_effect=OSError("write denied")):
            run = execute(self.state, self.root, self.approval(pending), call, report_error=warning)
        warning.assert_called_once()
        self.assertEqual(run["history"][-1]["outcome"], "confirmed")
        self.assertEqual(envelope(self.root, run, path=self.state, report_failed=True)["report_state"],
                         "write-error")
        next_pending = prepare(self.state, self.root)
        self.assertEqual(next_pending["operation"], "create")
        self.assertEqual(envelope(self.root, read_run(self.state), path=self.state)["report_state"],
                         "current")
        with self.assertRaises(ValidationError):
            execute(self.state, self.root, self.approval(pending), call)
        call.assert_called_once()

    def test_view_and_legacy_status_do_not_write_or_backfill(self):
        run = read_run(self.state)
        report_path = Path(envelope(self.root, run, path=self.state)["report_path"])
        watched = (self.state, report_path)
        snapshots = [(item.read_bytes(), item.stat().st_mtime_ns) for item in watched]
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            view(run, seconds=0)
        self.assertIn("dashboard_url", json.loads(stream.getvalue()))
        self.assertEqual(snapshots, [(item.read_bytes(), item.stat().st_mtime_ns) for item in watched])
        self.assertFalse(self.state.with_suffix(".json.lock").exists())

        run["version"] = 1
        del run["presentation"]
        save_run(self.state, run)
        before = self.state.read_bytes()
        script = str(ROOT / "tests" / "nominated_validation.py")
        status = subprocess.run([sys.executable, script, "status", "--state", str(self.state)],
                                capture_output=True, check=True)
        self.assertEqual(json.loads(status.stdout)["report_state"], "legacy")
        with self.assertRaisesRegex(ValidationError, "legacy runs"):
            prepare(self.state, self.root)
        self.assertEqual(self.state.read_bytes(), before)

    def test_two_mock_attempts_require_each_action_and_end_with_unknown_dashboard(self):
        operations = []

        def fake_action(root, run, operation, approval):
            operations.append((run["scenario"], operation))
            if operation == "preflight":
                run["preflight"] = {"mock": True}
                return
            if operation in {"create", "retry"}:
                if operation == "retry":
                    first = read_run(self.state)["presentation"]["checkpoints"]["first"]
                    self.assertEqual((first["state"], first["result"]), ("recorded", "UNKNOWN"))
                self.new_job(run, first=operation == "create")
                return
            if operation in ("verify-failure", "verify-success"):
                self.verified_attempt(root, run, operation, approval)
                return
            job_id = run["scenarios"][run["scenario"]]["job"]
            folder = root / "factory" / "jobs" / job_id
            job = json.loads((folder / "job.json").read_text())
            if operation == "builder":
                (folder / "build.md").write_text("STATUS: READY\n")
            elif operation == "candidate":
                job["candidate"] = {"head": ("a" if job_id == "001-test" else "b") * 40}
            elif operation == "publish":
                job["pr"] = 9 if job_id == "001-test" else 10
            (folder / "job.json").write_text(json.dumps(job))

        observer = Mock(return_value={"result": "UNKNOWN", "reason": "browser-unavailable"})
        for _ in range(40):
            pending = prepare(self.state, self.root)
            run = execute(self.state, self.root, self.approval(pending), fake_action, observer=observer)
            if run["status"] == "COMPLETE":
                break
        self.assertEqual(run["status"], "COMPLETE")
        self.assertEqual(run["dashboard"], "UNKNOWN")
        self.assertEqual(observer.call_count, 2)
        checkpoints = run["presentation"]["checkpoints"]
        self.assertLess(checkpoints["first"]["sequence"], checkpoints["final"]["sequence"])
        self.assertNotEqual(checkpoints["first"]["action_id"], checkpoints["final"]["action_id"])
        self.assertIn(("failing-check", "inject-marker"), operations)
        self.assertNotIn(("success", "inject-marker"), operations)
        self.assertEqual(sum(name == "retry" for _, name in operations), 1)
        self.assertEqual(sum(name == "merge" for _, name in operations), 1)


if __name__ == "__main__":
    unittest.main()
