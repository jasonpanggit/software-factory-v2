"""Offline scoped-driver tests with temporary git and fake boundary effects."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import controller_fixtures

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _nominated_grant import (CHECKS_HANDOFF, GRANTED, PROTECTED, ROLE_FLAGS, RUNNER_CHECKS, STEPS,
                              _require_confirmed_marker, _selected_source_paths, attach_scope,
                              check_candidate, check_slot, claim_scope, load_scope, pinned_inputs,
                              provider_context)
from _config import nominated_policy
from _nominated_preflight import SANDBOX
from _nominated_remote import read_interrupted_merge
from _nominated_runner import drive, execute
from _nominated_validation import child_approval, current_job
from _proof import evidence_digest
from _validation_state import PreDispatchRefused, ValidationError, model_binding, new_run, propose, read_run, save_run
from _worktree import FAILURE_MARKER, FAILURE_MARKER_CONTENT
from nominated_validation import envelope, required_fields


def write_json(path, value, *, private=False):
    path.write_text(json.dumps(value))
    if private:
        path.chmod(0o600)


def git(root, *args):
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=root, check=True,
                          text=True, capture_output=True).stdout.strip()


def add_confirmed_marker_history(run):
    run["history"].append({
        "operation": "inject-marker",
        "run": run["id"],
        "scenario": "failing-check",
        "cursor": STEPS["failing-check"].index("inject-marker"),
        "outcome": "confirmed",
        "authority": {"grant": run["grant"]["digest"]},
    })


class Fixture:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / "run.json"
        self.root = directory / "checkout"
        self.log = directory / "effects"
        self.grant_path = directory / "grant.json"
        self.receipt_path = directory / "gate-b.json"
        self.builder_report = "STATUS: READY\n"

    def initialize(self, *, grant_checks=False, merge_readback=False, model="gpt-6-luna",
                   source_paths=None):
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "Factory Test")
        git(self.root, "config", "user.email", "factory@example.invalid")
        git(self.root, "config", "commit.gpgsign", "false")
        folder = self.root / "fixture"
        folder.mkdir()
        (folder / "arithmetic.py").write_text("def identity(x):\n    return x\n")
        (folder / "test_arithmetic.py").write_text("# baseline\n")
        (folder / "unrelated.py").write_text("# out of bounds\n")
        git(self.root, "add", "--", "fixture")
        git(self.root, "commit", "-qm", "Baseline")
        base = git(self.root, "rev-parse", "HEAD")
        run = new_run(SANDBOX, "operator", 12, model, "main",
                      {"name": "check", "app_id": 42})
        run["checkout"] = str(self.root)
        self.grant = {
            "version": 2 if "model_policy" in run else 1,
            "run_id": run["id"], "host": "github.com", "state": str(self.path),
            **{key: run[key] for key in ("repository", "operator", "issue", "base", "check", "checkout")},
            **model_binding(run),
            "base_sha": base, "issue_digest": "b" * 64, "role_limits": {"failing-check": 3, "success": 5},
            "steps": {scenario: [op for op in seq if op in GRANTED[scenario]
                                 or (grant_checks and op in RUNNER_CHECKS)]
                      for scenario, seq in STEPS.items()},
            "role_flags": ROLE_FLAGS, "usage_nano_credits": 100,
            "inputs": pinned_inputs(self.context(self.root, run, "preflight")),
            "provider": {"name": "github-copilot", "hook_files": {}},
            "poll": {"reads": 3, "seconds": 10, "interval": 1},
        }
        if source_paths is not None:
            self.grant["source_paths"] = source_paths
        if merge_readback:
            self.grant["merge_readback"] = True
        self.write_scope()
        attach_scope(self.path, run, self.grant_path, self.receipt_path)
        claim_scope(self.path, run)
        save_run(self.path, run)

    def write_scope(self):
        write_json(self.grant_path, self.grant, private=True)
        digest = hashlib.sha256(self.grant_path.read_bytes()).hexdigest()
        self.receipt = {"gate": "B", "run_id": self.grant["run_id"], "approved": True,
                        "grant_sha256": digest, "operator": self.grant["operator"]}
        write_json(self.receipt_path, self.receipt, private=True)

    def options(self):
        return {"context_reader": self.context, "read_provider": self.provider}

    def context(self, root, run, operation):
        job = current_job(root, run)
        result = {"checkout": {"tracked_base": git(root, "rev-parse", "main")},
                  "factory_files": {"checks.sh": "1"}, "controller_files": {"job": "2"},
                  "entry_point": "3", "dashboard_asset": "4", "head": (job or {}).get("candidate")}
        if operation in RUNNER_CHECKS:
            report = (self.job_path(job["id"]).parent / "build.md").read_text()
            result.update(builder_report=report, runner_inputs={"report_digest": evidence_digest(report)})
        if operation == "merge":
            result.update(job=job["id"], branch=job["branch"], head=job["candidate"]["head"],
                          merge_pr=job["pr"], merge_method="merge", job_evidence={})
        return result

    def provider(self, *_):
        return {"name": "github-copilot", "hook_files": {}}

    def new_job(self, run):
        retry = run["scenario"] == "success"
        job_id = "002-fixture" if retry else "001-fixture"
        path = self.job_path(job_id)
        path.parent.mkdir(parents=True)
        worktree = self.root / ".worktrees" / job_id
        branch = f"factory/{job_id}"
        git(self.root, "worktree", "add", "-qb", branch, str(worktree), "main")
        write_json(path, {"id": job_id, "pipeline": "nominated", "issue": run["issue"],
                          "issue_url": f"https://github.com/{SANDBOX}/issues/{run['issue']}",
                          "branch": branch, "worktree": str(worktree), "pr": 13 if retry else 12})
        run["scenarios"][run["scenario"]]["job"] = job_id

    def job_path(self, job_id):
        return self.root / "factory" / "jobs" / job_id / "job.json"

    def acknowledge_merge(self, run, approval):
        job = current_job(self.root, run)
        child = child_approval(run, job, "merge", approval)
        job["stage"] = "merged"
        job["candidate"].update(merge="confirmed", merge_acknowledgement=evidence_digest(child))
        write_json(self.job_path(job["id"]), job)

    def usage(self, model, job, role):
        directory = self.job_path(job["id"]).parent / "usage"
        directory.mkdir(exist_ok=True)
        write_json(directory / f"{role}.meta.json",
                   {"id": str(uuid.uuid4()), "role": role, "model": model, "status": "complete"})
        write_json(directory / f"{role}.json",
                   {"currentModel": model, "totalNanoAiu": 10,
                    "modelMetrics": {model: {"totalNanoAiu": 10}}})

    def effect(self, root, run, operation, authority):
        active = read_run(self.path)["active"]
        assert active["operation"] == operation and active["authority"]
        if "human" in active["authority"]:
            assert operation in PROTECTED and authority.get("approved")
        else:
            assert not authority.get("approved")
            if operation == "publish":
                assert authority == {"publish": True}
            elif operation == "retry":
                assert authority == {"retry": True}
            elif operation == "merge":
                assert authority == {"ready": True, "merge": True}
            elif operation in RUNNER_CHECKS:
                assert authority == {"runner_checks": True, "blocked_checks_only": True,
                                     "action_id": active["id"]}
        with self.log.open("a") as log:
            log.write(f"{run['scenario']}:{operation}\n")
            log.flush()
            os.fsync(log.fileno())
        job = current_job(root, run)
        grant = json.loads(self.grant_path.read_text())
        if operation == "preflight":
            run["preflight"] = {key: grant[key] for key in ("issue_digest",)}
            run["preflight"]["base"] = grant["base_sha"]
        elif operation in ("create", "retry"):
            self.new_job(run)
        elif operation in ROLE_FLAGS:
            self.usage(run["model"], job, operation)
            if operation == "builder":
                worktree = Path(job["worktree"])
                (worktree / "fixture" / "arithmetic.py").write_text("# clamp implementation\n")
                (worktree / "fixture" / "test_arithmetic.py").write_text("# clamp tests\n")
                (self.job_path(job["id"]).parent / "build.md").write_text(self.builder_report)
        elif operation == "inject-marker":
            (Path(job["worktree"]) / FAILURE_MARKER).write_text(FAILURE_MARKER_CONTENT)
            job["fixture_injection"] = {"status": "confirmed"}
            write_json(self.job_path(job["id"]), job)
        elif operation == "candidate":
            worktree = Path(job["worktree"])
            git(worktree, "add", "--", "fixture")
            git(worktree, "commit", "-qm", run["scenario"])
            job["candidate"] = {"base": grant["base_sha"], "head": git(worktree, "rev-parse", "HEAD")}
            write_json(self.job_path(job["id"]), job)
        elif operation in ("verify-failure", "verify-success"):
            # The effect boundary is fake; separate existing tests verify browser and remote evidence.
            row = run["scenarios"][run["scenario"]]
            row["result"] = "PASS"

    def advance(self):
        return drive(self.path, self.root, self.effect,
                     observer=lambda *_: {"result": "UNKNOWN", "reason": "offline-fixture"},
                     sample=lambda _, run, __: "FAIL" if run["scenario"] == "failing-check" else "PASS",
                     **self.options())

    def start_at(self, operation, scenario="failing-check"):
        run = read_run(self.path)
        run.update(scenario=scenario, cursor=STEPS[scenario].index(operation),
                   preflight={"base": self.grant["base_sha"], "issue_digest": self.grant["issue_digest"]})
        save_run(self.path, run)
        return run


def prepare_marker_candidate(f, operation, *, scenario="failing-check", marker=True,
                             committed=False, marker_mode=None):
    run = f.start_at(operation, scenario)
    f.new_job(run)
    job = current_job(f.root, run)
    worktree = Path(job["worktree"])
    selected, _ = _selected_source_paths(f.grant)
    for name in selected:
        path = worktree.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# nominated change\n")
    if marker:
        marker_path = worktree / FAILURE_MARKER
        marker_path.parent.mkdir(parents=True, exist_ok=True)
        marker_path.write_bytes(FAILURE_MARKER_CONTENT.encode())
        if marker_mode is not None:
            marker_path.chmod(marker_mode)
        if scenario == "failing-check":
            job["fixture_injection"] = {"status": "confirmed"}
            add_confirmed_marker_history(run)
    write_json(f.job_path(job["id"]), job)
    if committed:
        git(worktree, "add", "--", "fixture")
        git(worktree, "commit", "-qm", "Synthetic marker candidate")
        job["candidate"] = {
            "base": f.grant["base_sha"],
            "head": git(worktree, "rev-parse", "HEAD"),
        }
        write_json(f.job_path(job["id"]), job)
    return run, job, worktree


def child(directory, mode):
    fixture = Fixture(directory)

    def context(*args):
        if mode == "after-confirmation" and args[-1] == "create":
            os._exit(42)
        if mode == "after-skip" and args[-1] == "inject-marker":
            os._exit(44)
        return fixture.context(*args)

    def effect(*args):
        fixture.effect(*args)
        if mode == "before-confirmation" and args[-2] == "create":
            os._exit(43)
        if mode in {"merge-acknowledged", "merge-unacknowledged", "merge-response-lost"} and args[-2] == "merge":
            if mode == "merge-acknowledged":
                fixture.acknowledge_merge(args[1], args[-1])
            if mode == "merge-response-lost":
                run = args[1]
                job = current_job(fixture.root, run)
                job["candidate"].update(
                    merge="started", merge_intent=evidence_digest(child_approval(run, job, "merge", args[-1])))
                write_json(fixture.job_path(job["id"]), job)
            os._exit(45)

    drive(fixture.path, fixture.root, effect, context_reader=context, read_provider=fixture.provider,
          sample=lambda _, run, __: "FAIL" if run["scenario"] == "failing-check" else "PASS",
          observer=lambda *_: {"result": "UNKNOWN", "reason": "offline-fixture"})


class ScopedPilotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fixture = Fixture(Path(tmp.name).resolve())
        controller_fixtures.claim_after(self, Fixture, "initialize", lambda fixture, *_: fixture.root, repository=SANDBOX)
        self.fixture.initialize()

    def start_at(self, operation, scenario="failing-check"):
        return self.fixture.start_at(operation, scenario)

    def test_role_model_grant_binds_the_full_mapping_without_scalar_downgrade(self):
        directory = self.fixture.directory / "role-models"
        directory.mkdir()
        f = Fixture(directory)
        policy = nominated_policy({"single_issue_model": "fake-model"})
        policy["roles"]["builder"] = "fake-builder"
        f.initialize(model=policy)
        run = read_run(f.path)
        approval = child_approval(run, {"id": "001-fake"}, "builder", {"model_calls": True, "build_write": True})
        self.assertEqual((approval["role"], approval["model"], approval["model_policy"]),
                         ("builder", "fake-builder", policy))
        unchecked = {**run, "version": 2}
        f.grant["model_policy"]["roles"]["reviewer-code"] = "fake-other-reviewer"
        f.write_scope()
        with self.assertRaisesRegex(ValidationError, "run identity"):
            load_scope(f.path, unchecked, f.grant_path, f.receipt_path)
        f.grant.pop("model_policy")
        f.grant.update(version=1, model="fake-model")
        f.write_scope()
        with self.assertRaisesRegex(ValidationError, "run identity"):
            load_scope(f.path, unchecked, f.grant_path, f.receipt_path)

    def test_both_scenarios_drive_grantable_protected_operations_without_receipts(self):
        f = self.fixture
        run = f.advance()
        self.assertEqual(run["status"], "COMPLETE")
        grantable = [item["operation"] for item in run["history"]
                     if item["operation"] in PROTECTED]
        self.assertEqual(grantable, ["publish", "retry", "publish", "merge"])
        self.assertTrue(all(item["authority"] == {"grant": run["grant"]["digest"]}
                            for item in run["history"] if item["operation"] in PROTECTED))
        self.assertEqual(len(run["history"]), 36)
        self.assertEqual(len({(item["scenario"], item["cursor"]) for item in run["history"]}), 36)
        self.assertEqual(len(set(f.log.read_text().splitlines())), 33)
        self.assertEqual(len(f.log.read_text().splitlines()), 33)
        injection_events = [item for item in run["history"]
                            if item.get("operation") == "inject-marker"]
        self.assertEqual(len(injection_events), 1)
        self.assertEqual(injection_events[0]["outcome"], "confirmed")
        self.assertEqual(injection_events[0]["authority"], {"grant": run["grant"]["digest"]})
        first_job = json.loads(f.job_path(run["scenarios"]["failing-check"]["job"]).read_text())
        retry_job = current_job(f.root, run)
        first_worktree = Path(first_job["worktree"])
        retry_worktree = Path(retry_job["worktree"])
        self.assertNotEqual(first_worktree, retry_worktree)
        self.assertTrue(os.path.lexists(first_worktree / FAILURE_MARKER))
        self.assertFalse(os.path.lexists(retry_worktree / FAILURE_MARKER))
        self.assertEqual(git(first_worktree, "ls-tree", first_job["candidate"]["head"],
                             "--", FAILURE_MARKER).split()[0], "100644")
        retry_changed = git(retry_worktree, "diff", "--no-renames", "--name-only",
                            f.grant["base_sha"], retry_job["candidate"]["head"], "--")
        self.assertNotIn(FAILURE_MARKER, retry_changed.splitlines())
        skips = [item for item in run["history"] if item["outcome"] == "skipped"]
        self.assertEqual([(item["scenario"], item["cursor"]) for item in skips],
                         [("failing-check", 8), ("failing-check", 10), ("success", 7)])
        self.assertTrue(all("authority" not in item and len(item["report_digest"]) == 64 for item in skips))
        self.assertEqual({item["authority"]["grant"] for item in run["history"]
                          if "grant" in item.get("authority", {})}, {run["grant"]["digest"]})
        output = envelope(f.root, run, path=f.path)
        self.assertEqual(output["report_state"], "current")
        self.assertEqual(output["usage"]["invocation_count"], 8)
        self.assertEqual(output["overall"], "UNKNOWN")  # Do not fabricate rendered proof.
        self.assertIn("Human receipts consumed: 0", Path(output["report_path"]).read_text())

    def checks_fixture(self):
        directory = self.fixture.directory / str(uuid.uuid4())
        directory.mkdir()
        f = Fixture(directory)
        f.builder_report = f"STATUS: BLOCKED\n{CHECKS_HANDOFF}\n"
        f.initialize(grant_checks=True)
        return f

    def test_explicit_handoff_drives_three_checks_without_receipts(self):
        f = self.checks_fixture()
        run = f.advance()
        self.assertEqual(run["status"], "COMPLETE")
        checks = [item for item in run["history"] if item["operation"] in RUNNER_CHECKS]
        self.assertEqual([(item["scenario"], item["operation"]) for item in checks], [
            ("failing-check", "runner-before"), ("failing-check", "runner-after"),
            ("success", "runner-before")])
        self.assertTrue(all(item["authority"] == {"grant": run["grant"]["digest"]}
                            and item["outcome"] == "confirmed" for item in checks))
        self.assertEqual(len({item["id"] for item in checks}), 3)
        self.assertIn("Human receipts consumed: 0", Path(envelope(f.root, run, path=f.path)["report_path"]).read_text())

    def test_ambiguous_handoffs_still_pause(self):
        for body in ("checks only", f"Other blocker\n{CHECKS_HANDOFF}",
                     f"{CHECKS_HANDOFF} ", f"{CHECKS_HANDOFF}\n{CHECKS_HANDOFF}"):
            with self.subTest(body=body):
                f = self.checks_fixture()
                f.builder_report = f"STATUS: BLOCKED\n{body}\n"
                run = f.advance()
                self.assertEqual(run["pending"]["operation"], "runner-before")
                self.assertNotIn(":runner-before", f.log.read_text())
                job = current_job(f.root, run)
                self.assertEqual((f.job_path(job["id"]).parent / "build.md").read_text(),
                                 f.builder_report)

    def test_runner_failure_stops_before_marker_and_is_not_replayed(self):
        f = self.checks_fixture()

        def fail_check(root, run, operation, authority):
            f.effect(root, run, operation, authority)
            if operation == "runner-before":
                raise ValidationError("fixture checks failed")

        with self.assertRaisesRegex(ValidationError, "fixture checks failed"):
            drive(f.path, f.root, fail_check, **f.options())
        log = f.log.read_text()
        self.assertTrue(log.endswith("failing-check:runner-before\n"))
        f.advance()
        self.assertEqual(f.log.read_text(), log)

    def test_manual_execute_receipt_still_authorizes_grantable_publish(self):
        f = self.fixture
        run = self.start_at("publish")
        f.new_job(run)
        job = current_job(f.root, run)
        worktree = Path(job["worktree"])
        (worktree / "fixture" / "arithmetic.py").write_text("# candidate implementation\n")
        (worktree / "fixture" / "test_arithmetic.py").write_text("# candidate tests\n")
        (worktree / FAILURE_MARKER).write_text(FAILURE_MARKER_CONTENT)
        job["fixture_injection"] = {"status": "confirmed"}
        add_confirmed_marker_history(run)
        git(worktree, "add", "--", "fixture")
        git(worktree, "commit", "-qm", "Candidate")
        job["candidate"] = {"base": f.grant["base_sha"], "head": git(worktree, "rev-parse", "HEAD")}
        write_json(f.job_path(job["id"]), job)
        context = f.context(f.root, run, "publish")
        context["provider"] = f.provider(f.root, f.grant["provider"]["hook_files"])
        pending = propose(run, "publish", run["scenario"], context)
        save_run(f.path, run)
        receipt = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                   **dict.fromkeys(required_fields("publish"), True)}

        execute(f.path, f.root, receipt, f.effect, **f.options())

        completed = read_run(f.path)
        self.assertEqual(completed["history"][-1]["authority"], {"human": pending["id"]})
        self.assertEqual(f.log.read_text().splitlines(), ["failing-check:publish"])

    def test_merge_candidate_drift_blocks_before_effect(self):
        f = self.fixture
        run = self.start_at("merge", scenario="success")
        f.new_job(run)
        save_run(f.path, run)
        job = current_job(f.root, run)
        worktree = Path(job["worktree"])
        (worktree / "fixture" / "arithmetic.py").write_text("# candidate implementation\n")
        (worktree / "fixture" / "test_arithmetic.py").write_text("# candidate tests\n")
        git(worktree, "add", "--", "fixture")
        git(worktree, "commit", "-qm", "Candidate")
        candidate_head = git(worktree, "rev-parse", "HEAD")
        (worktree / "fixture" / "arithmetic.py").write_text("# drifted implementation\n")
        git(worktree, "add", "--", "fixture/arithmetic.py")
        git(worktree, "commit", "-qm", "Drift")
        job["candidate"] = {"base": f.grant["base_sha"], "head": candidate_head}
        write_json(f.job_path(job["id"]), job)

        with self.assertRaisesRegex(ValidationError, "candidate head, base or cleanliness changed"):
            f.advance()

        self.assertFalse(f.log.exists())

    def test_blocked_builder_cannot_skip_human_attestation(self):
        f = self.fixture
        run = self.start_at("runner-before")
        f.new_job(run)
        save_run(f.path, run)
        (f.job_path("001-fixture").parent / "build.md").write_text(
            f"STATUS: BLOCKED\n{CHECKS_HANDOFF}\n")
        out = f.advance()
        self.assertEqual(out["pending"]["operation"], "runner-before")
        self.assertFalse(f.log.exists())

    def test_wrong_grant_digest_base_provider_and_role_flags_stop_before_effect(self):
        f = self.fixture
        with f.grant_path.open("a") as output:
            output.write("\n")
        with self.assertRaisesRegex(ValidationError, "Gate B"):
            f.advance()
        f.write_scope()
        with self.assertRaisesRegex(ValidationError, "base differs"):
            drive(f.path, f.root, f.effect, context_reader=lambda *_: {
                "checkout": {"tracked_base": "f" * 40}}, read_provider=f.provider)
        with self.assertRaisesRegex(ValidationError, "provider inputs"):
            drive(f.path, f.root, f.effect, context_reader=f.context, read_provider=lambda *_: {})
        f.grant["role_flags"] = {**ROLE_FLAGS, "builder": ["model_calls"]}
        f.write_scope()
        with self.assertRaisesRegex(ValidationError, "role write flags"):
            f.advance()
        self.assertFalse(f.log.exists())
        self.assertEqual(read_run(f.path)["history"], [])

    def test_provider_pin_detects_new_manifest_and_changed_dependency_without_launching(self):
        f = self.fixture
        home = f.directory / "copilot"
        hooks = home / "hooks"
        hooks.mkdir(parents=True)
        cli = f.directory / "fake-cli"
        cli.write_text("not invoked by fingerprinting")
        dependency = home / "helper"
        dependency.write_bytes(b"original")
        with patch.dict(os.environ, {"COPILOT_HOME": str(home)}), \
                patch("_nominated_grant.shutil.which", return_value=str(cli)):
            before = provider_context(f.root, [str(dependency)])
            (hooks / "startup.json").write_text("{}")
            after = provider_context(f.root, before["hook_files"])
            self.assertEqual(after["manifests"], [str(hooks / "startup.json")])
            dependency.write_bytes(b"changed")
            self.assertNotEqual(provider_context(f.root, after["hook_files"])["hook_files"],
                                after["hook_files"])

    def test_lost_state_does_not_restore_the_one_run_grant(self):
        f = self.fixture
        run = read_run(f.path)
        f.path.rename(f.directory / "retained-state.json")
        fresh = new_run(run["repository"], run["operator"], run["issue"], run["model"],
                        run["base"], run["check"])
        fresh["checkout"] = str(f.root)
        attach_scope(f.path, fresh, f.grant_path, f.receipt_path)
        with self.assertRaisesRegex(ValidationError, "already claimed"):
            claim_scope(f.path, fresh)
        self.assertFalse(f.path.exists())

    def test_consumed_slot_and_missing_usage_are_not_authority(self):
        f = self.fixture
        run = self.start_at("spec-writer")
        f.new_job(run)
        run["history"].append({"scenario": "failing-check", "cursor": 2,
                               "operation": "intake", "outcome": "confirmed"})
        save_run(f.path, run)
        with self.assertRaisesRegex(ValidationError, "usage does not match"):
            f.advance()
        f.usage(run["model"], current_job(f.root, run), "intake")
        measure = f.job_path("001-fixture").parent / "usage" / "intake.json"
        data = json.loads(measure.read_text())
        data["totalNanoAiu"] = data["modelMetrics"][run["model"]]["totalNanoAiu"] = 100
        write_json(measure, data)
        with self.assertRaisesRegex(ValidationError, "threshold was reached"):
            f.advance()
        saved = read_run(f.path)
        saved["history"].append({"scenario": "failing-check", "cursor": saved["cursor"],
                                 "operation": "spec-writer", "outcome": "confirmed"})
        save_run(f.path, saved)
        with self.assertRaisesRegex(ValidationError, "already been consumed"):
            f.advance()
        self.assertFalse(f.log.exists())

    def test_candidate_scope_checks_untracked_and_both_rename_paths_plus_committed_diff(self):
        f = self.fixture
        run = self.start_at("candidate")
        f.new_job(run)
        job = current_job(f.root, run)
        worktree = Path(job["worktree"])
        (worktree / "fixture" / "arithmetic.py").write_text("# update\n")
        (worktree / "fixture" / "test_arithmetic.py").write_text("# update tests\n")
        (worktree / FAILURE_MARKER).write_text(FAILURE_MARKER_CONTENT)
        job["fixture_injection"] = {"status": "confirmed"}
        add_confirmed_marker_history(run)
        write_json(f.job_path(job["id"]), job)
        check_candidate(f.root, run, f.grant, "candidate")
        workflow = worktree / ".github" / "workflows" / "unapproved.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("# out-of-scope workflow\n")
        with self.assertRaisesRegex(ValidationError, "paths differ"):
            check_candidate(f.root, run, f.grant, "candidate")
        workflow.unlink()
        unrelated = worktree / "fixture" / "unrelated.py"
        unrelated.rename(worktree / "fixture" / "renamed.py")
        with self.assertRaisesRegex(ValidationError, "paths differ"):
            check_candidate(f.root, run, f.grant, "candidate")
        git(worktree, "add", "--", "fixture")
        git(worktree, "commit", "-qm", "Unexpected rename")
        job["candidate"] = {"base": f.grant["base_sha"], "head": git(worktree, "rev-parse", "HEAD")}
        write_json(f.job_path(job["id"]), job)
        run["cursor"] = STEPS["failing-check"].index("publish")
        with self.assertRaisesRegex(ValidationError, "paths differ"):
            check_candidate(f.root, run, f.grant, "publish")

    def test_explicit_scope_selects_changed_paths_and_binds_the_existing_grant_digest(self):
        directory = self.fixture.directory / "explicit-scope"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(source_paths=["fixture/unrelated.py"])
        self.assertEqual(f.receipt["grant_sha256"],
                         hashlib.sha256(f.grant_path.read_bytes()).hexdigest())

        run = f.start_at("candidate", scenario="success")
        f.new_job(run)
        worktree = Path(current_job(f.root, run)["worktree"])
        (worktree / "fixture" / "unrelated.py").write_text("# explicitly nominated\n")

        check_candidate(f.root, run, f.grant, "candidate")

    def test_explicit_source_paths_require_canonical_nonempty_unique_strings(self):
        self.assertEqual(_selected_source_paths({}),
                         ({"fixture/arithmetic.py", "fixture/test_arithmetic.py"}, False))
        invalid_lists = (
            [],
            None,
            "",
            {},
            {"fixture/arithmetic.py": True},
            ["fixture/arithmetic.py", None],
            ["fixture/arithmetic.py", "fixture/arithmetic.py"],
            ["/fixture/arithmetic.py"],
            [""],
            ["."],
            ["fixture/../arithmetic.py"],
            ["fixture//arithmetic.py"],
            ["fixture/arithmetic.py/"],
            ["fixture\\arithmetic.py"],
            ["fixture/arithmetic.py\x00"],
            ["fixture/arithmetic.py\n"],
            ["fixture/arithmetic.py\r"],
            [FAILURE_MARKER],
            [17],
        )
        for paths in invalid_lists:
            with self.subTest(paths=paths):
                with self.assertRaises(ValidationError):
                    _selected_source_paths({"source_paths": paths})

    def test_explicit_scope_rejects_case_mismatch_without_filesystem_normalization(self):
        directory = self.fixture.directory / "case-mismatch"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(source_paths=["Fixture/arithmetic.py"])
        run = f.start_at("candidate", scenario="success")
        f.new_job(run)
        worktree = Path(current_job(f.root, run)["worktree"])
        (worktree / "fixture" / "arithmetic.py").write_text("# changed with different case\n")

        with self.assertRaisesRegex(ValidationError, "paths differ"):
            check_candidate(f.root, run, f.grant, "candidate")

    def test_symlinked_parent_is_rejected_even_when_target_is_inside_worktree(self):
        directory = self.fixture.directory / "symlink-parent"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(source_paths=["alias/arithmetic.py"])
        run = f.start_at("candidate", scenario="success")
        f.new_job(run)
        worktree = Path(current_job(f.root, run)["worktree"])
        (worktree / "alias").symlink_to(worktree / "fixture", target_is_directory=True)

        with patch("_nominated_grant.inspect_worktree", return_value=(worktree, {"alias/arithmetic.py"})):
            with self.assertRaisesRegex(ValidationError, "symlink"):
                check_candidate(f.root, run, f.grant, "candidate")

    def test_selected_final_symlink_and_special_file_are_rejected(self):
        directory = self.fixture.directory / "special-candidates"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(source_paths=["fixture/arithmetic.py"])
        run = f.start_at("candidate", scenario="success")
        f.new_job(run)
        worktree = Path(current_job(f.root, run)["worktree"])
        selected = worktree / "fixture" / "arithmetic.py"
        selected.unlink()
        selected.symlink_to(worktree / "fixture" / "test_arithmetic.py")
        with patch("_nominated_grant.inspect_worktree", return_value=(worktree, {"fixture/arithmetic.py"})):
            with self.assertRaisesRegex(ValidationError, "symlink"):
                check_candidate(f.root, run, f.grant, "candidate")

        selected.unlink()
        os.mkfifo(selected)
        with patch("_nominated_grant.inspect_worktree", return_value=(worktree, {"fixture/arithmetic.py"})):
            with self.assertRaisesRegex(ValidationError, "regular file"):
                check_candidate(f.root, run, f.grant, "candidate")

    def test_strict_resolution_outside_worktree_is_rejected_independently_of_symlinks(self):
        directory = self.fixture.directory / "outside-resolution"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(source_paths=["fixture/arithmetic.py"])
        run = f.start_at("candidate", scenario="success")
        f.new_job(run)
        worktree = Path(current_job(f.root, run)["worktree"])
        selected = worktree / "fixture" / "arithmetic.py"
        selected.write_text("# nominated\n")
        outside = directory / "outside" / "arithmetic.py"
        original_resolve = Path.resolve

        def resolve_selected(path, strict=False):
            if path == selected and strict is True:
                return outside
            return original_resolve(path, strict=strict)

        with patch.object(Path, "resolve", autospec=True, side_effect=resolve_selected):
            with self.assertRaisesRegex(ValidationError, "outside"):
                check_candidate(f.root, run, f.grant, "candidate")

    def test_explicit_source_paths_allow_the_confirmed_runner_marker_at_publish(self):
        directory = self.fixture.directory / "explicit-marker-drift"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(source_paths=["fixture/arithmetic.py", "fixture/test_arithmetic.py"])
        run = f.start_at("publish")
        f.new_job(run)
        save_run(f.path, run)
        job = current_job(f.root, run)
        worktree = Path(job["worktree"])
        (worktree / "fixture" / "arithmetic.py").write_text("# nominated\n")
        (worktree / "fixture" / "test_arithmetic.py").write_text("# nominated test\n")
        (worktree / FAILURE_MARKER).write_text(FAILURE_MARKER_CONTENT)
        job["fixture_injection"] = {"status": "confirmed"}
        add_confirmed_marker_history(run)
        git(worktree, "add", "--", "fixture")
        git(worktree, "commit", "-qm", "Candidate with unexpected marker")
        job["candidate"] = {"base": f.grant["base_sha"], "head": git(worktree, "rev-parse", "HEAD")}
        write_json(f.job_path(job["id"]), job)
        check_candidate(f.root, run, f.grant, "publish")

    def test_selected_scope_is_rechecked_before_candidate_publish_and_merge_effects(self):
        for operation in ("candidate", "publish", "merge"):
            with self.subTest(operation=operation):
                directory = self.fixture.directory / f"scope-guard-{operation}"
                directory.mkdir()
                f = Fixture(directory)
                f.initialize(source_paths=["fixture/arithmetic.py", "fixture/test_arithmetic.py"])
                scenario = "success"
                run = f.start_at(operation, scenario=scenario)
                f.new_job(run)
                save_run(f.path, run)
                job = current_job(f.root, run)
                worktree = Path(job["worktree"])
                (worktree / "fixture" / "arithmetic.py").write_text("# nominated\n")
                (worktree / "fixture" / "unrelated.py").write_text("# out of scope\n")
                (worktree / "fixture" / "test_arithmetic.py").write_text("# nominated test\n")
                if operation != "candidate":
                    git(worktree, "add", "--", "fixture")
                    git(worktree, "commit", "-qm", "Candidate with scope drift")
                    job["candidate"] = {
                        "base": f.grant["base_sha"],
                        "head": git(worktree, "rev-parse", "HEAD"),
                    }
                    write_json(f.job_path(job["id"]), job)

                with self.assertRaisesRegex(ValidationError, "paths differ"):
                    f.advance()
                self.assertFalse(f.log.exists())

    def test_selected_explicit_scope_is_used_at_candidate_publish_and_merge_slots(self):
        for operation in ("candidate", "publish", "merge"):
            with self.subTest(operation=operation):
                directory = self.fixture.directory / f"explicit-slot-{operation}"
                directory.mkdir()
                f = Fixture(directory)
                f.initialize(source_paths=["fixture/unrelated.py"])
                run = f.start_at(operation, scenario="success")
                f.new_job(run)
                job = current_job(f.root, run)
                worktree = Path(job["worktree"])
                (worktree / "fixture" / "unrelated.py").write_text("# exact nominated file\n")
                if operation != "candidate":
                    git(worktree, "add", "--", "fixture/unrelated.py")
                    git(worktree, "commit", "-qm", "Candidate in explicit scope")
                    job["candidate"] = {
                        "base": f.grant["base_sha"],
                        "head": git(worktree, "rev-parse", "HEAD"),
                    }
                    write_json(f.job_path(job["id"]), job)

                check_candidate(f.root, run, f.grant, operation)

    def test_marker_exception_accepts_only_grant_bound_first_candidate(self):
        for explicit in (False, True):
            for operation in ("runner-after", "candidate", "publish"):
                with self.subTest(explicit=explicit, operation=operation):
                    directory = self.fixture.directory / f"marker-allowed-{explicit}-{operation}"
                    directory.mkdir()
                    f = Fixture(directory)
                    kwargs = ({"source_paths": ["fixture/arithmetic.py", "fixture/test_arithmetic.py"]}
                              if explicit else {})
                    f.initialize(**kwargs)
                    run, job, worktree = prepare_marker_candidate(
                        f, operation, committed=operation == "publish")
                    check_candidate(f.root, run, f.grant, operation)
                    if operation != "publish":
                        git(worktree, "add", "--", "fixture")
                        git(worktree, "commit", "-qm", "Authorized first candidate")
                        job["candidate"] = {
                            "base": f.grant["base_sha"],
                            "head": git(worktree, "rev-parse", "HEAD"),
                        }
                        write_json(f.job_path(job["id"]), job)
                        run["cursor"] = STEPS["failing-check"].index("publish")
                        save_run(f.path, run)
                        check_candidate(f.root, run, f.grant, "publish")
                    self.assertEqual(
                        git(worktree, "ls-tree", "HEAD", "--", FAILURE_MARKER).split()[0],
                        "100644",
                    )

    def test_marker_exception_requires_regular_exact_marker_and_committed_blob(self):
        cases = ("missing", "symlink", "wrong-bytes", "unconfirmed", "missing-history",
                 "wrong-run", "wrong-scenario", "wrong-cursor", "uncertain", "refused",
                 "wrong-history")
        expected_errors = {
            "missing": "cannot verify candidate scope",
            "symlink": "cannot verify candidate scope",
            "wrong-bytes": "content is unauthorized or altered",
            "unconfirmed": "injection is not confirmed",
            "missing-history": "exactly one injection history entry",
            "wrong-run": "history identity does not match this run",
            "wrong-scenario": "history identity does not match this run",
            "wrong-cursor": "history identity does not match this run",
            "uncertain": "history outcome is not confirmed",
            "refused": "history outcome is not confirmed",
            "wrong-history": "history grant authority does not match",
        }
        for case in cases:
            with self.subTest(case=case):
                directory = self.fixture.directory / f"marker-invalid-{case}"
                directory.mkdir()
                f = Fixture(directory)
                f.initialize()
                run, job, worktree = prepare_marker_candidate(f, "candidate")
                marker = worktree / FAILURE_MARKER
                if case == "missing":
                    marker.unlink()
                elif case == "symlink":
                    marker.unlink()
                    marker.symlink_to(worktree / "fixture" / "arithmetic.py")
                elif case == "wrong-bytes":
                    marker.write_bytes(
                        b"x" * (len(FAILURE_MARKER_CONTENT.encode()) - 1))
                elif case == "unconfirmed":
                    job["fixture_injection"]["status"] = "uncertain"
                    write_json(f.job_path(job["id"]), job)
                elif case == "missing-history":
                    run["history"].clear()
                elif case == "wrong-run":
                    run["history"][-1]["run"] = "different-run"
                elif case == "wrong-scenario":
                    run["history"][-1]["scenario"] = "success"
                elif case == "wrong-cursor":
                    run["history"][-1]["cursor"] += 1
                elif case == "uncertain":
                    run["history"][-1]["outcome"] = "uncertain"
                elif case == "refused":
                    run["history"][-1]["outcome"] = "refused"
                elif case == "wrong-history":
                    run["history"][-1]["authority"] = {"grant": "0" * 64}
                with self.assertRaisesRegex(ValidationError, expected_errors[case]) as raised:
                    check_candidate(f.root, run, f.grant, "candidate")
                if case == "missing":
                    self.assertIsInstance(raised.exception.__cause__, FileNotFoundError)
                elif case == "symlink":
                    self.assertIsInstance(raised.exception.__cause__, OSError)
                    self.assertNotIsInstance(raised.exception.__cause__, FileNotFoundError)

        directory = self.fixture.directory / "marker-invalid-committed-mode"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize()
        run, _, _ = prepare_marker_candidate(
            f, "publish", committed=True, marker_mode=0o755)
        with self.assertRaisesRegex(ValidationError, "100644"):
            check_candidate(f.root, run, f.grant, "publish")

        directory = self.fixture.directory / "marker-invalid-committed-bytes"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize()
        run, _, _ = prepare_marker_candidate(f, "publish", committed=True)
        original_git = __import__("_nominated_grant").git

        def altered_marker_blob(worktree, *args, **kwargs):
            if args[:1] == ("show",):
                return SimpleNamespace(stdout=b"wrong committed marker bytes")
            return original_git(worktree, *args, **kwargs)

        with patch("_nominated_grant.git", side_effect=altered_marker_blob):
            with self.assertRaisesRegex(ValidationError, "content"):
                check_candidate(f.root, run, f.grant, "publish")

    def test_marker_rejects_symlinked_parent_directory(self):
        f = self.fixture
        run, job, worktree = prepare_marker_candidate(f, "candidate")
        marker_directory = worktree / Path(FAILURE_MARKER).parent
        marker_directory.rename(worktree / "fixture-original")
        outside = f.directory / "outside-marker"
        outside.mkdir()
        (outside / Path(FAILURE_MARKER).name).write_bytes(FAILURE_MARKER_CONTENT.encode())
        marker_directory.symlink_to(outside, target_is_directory=True)

        with self.assertRaises(OSError):
            _require_confirmed_marker(run, job, worktree)

    def test_marker_exception_rejects_duplicate_injection_history(self):
        f = self.fixture
        run, _, _ = prepare_marker_candidate(f, "candidate")
        run["history"].append(dict(run["history"][-1]))
        with self.assertRaisesRegex(ValidationError, "exactly one"):
            check_candidate(f.root, run, f.grant, "candidate")

        run["cursor"] = STEPS["failing-check"].index("inject-marker")
        with self.assertRaisesRegex(ValidationError, "already been consumed"):
            check_slot(run, "inject-marker")

        run["cursor"] = STEPS["failing-check"].index("advance-gate")
        with self.assertRaisesRegex(ValidationError, "unexpected first-attempt marker"):
            check_candidate(f.root, run, f.grant, "candidate")
        with self.assertRaisesRegex(ValidationError, "grant slot does not match"):
            check_slot(run, "inject-marker")

    def test_success_candidate_publish_and_merge_reject_marker(self):
        for operation in ("candidate", "publish", "merge"):
            with self.subTest(operation=operation):
                directory = self.fixture.directory / f"success-marker-{operation}"
                directory.mkdir()
                f = Fixture(directory)
                f.initialize()
                run, _, _ = prepare_marker_candidate(
                    f, operation, scenario="success", committed=operation != "candidate")
                with self.assertRaisesRegex(ValidationError, "unexpected first-attempt marker"):
                    check_candidate(f.root, run, f.grant, operation)

    def test_marker_exception_rejects_runner_before_and_intervening_cursors(self):
        operations = ("runner-before", "advance-gate", "committed-gate", "remote-check", "park")
        for operation in operations:
            with self.subTest(operation=operation):
                directory = self.fixture.directory / f"noneligible-marker-{operation}"
                directory.mkdir()
                f = Fixture(directory)
                f.initialize()
                run, _, _ = prepare_marker_candidate(f, operation)
                with self.assertRaisesRegex(ValidationError, "unexpected first-attempt marker"):
                    check_candidate(f.root, run, f.grant, operation)

    def test_poll_reservation_survives_exception_and_does_not_dispatch_transition(self):
        f = self.fixture
        self.start_at("remote-check")
        sample = Mock(side_effect=RuntimeError("reader interrupted"))
        with self.assertRaisesRegex(RuntimeError, "reader interrupted"):
            drive(f.path, f.root, f.effect, sample=sample, clock=lambda: 99, **f.options())
        poll = read_run(f.path)["polling"]["failing-check"]
        self.assertEqual((poll["reads"], poll["deadline"]), (1, 109))
        sample = Mock(return_value="PENDING")
        run = drive(f.path, f.root, f.effect, sample=sample, clock=lambda: 100,
                    sleep=Mock(), **f.options())
        self.assertEqual(sample.call_count, 2)
        self.assertEqual(run["status"], "BLOCKED")
        self.assertEqual(run["polling"]["failing-check"]["deadline"], 109)
        self.assertFalse(f.log.exists())

    def test_opposite_check_is_evidence_of_failure_not_authority_to_advance(self):
        f = self.fixture
        self.start_at("remote-check")
        run = drive(f.path, f.root, f.effect, sample=lambda *_: "PASS", **f.options())
        self.assertEqual(run["status"], "BLOCKED")
        self.assertEqual(envelope(f.root, run)["overall"], "FAIL")
        self.assertEqual(envelope(f.root, run)["approval_fields"], [])
        self.assertFalse(f.log.exists())

    def process(self, mode, fixture=None):
        return subprocess.run([sys.executable, "-c",
                               "from pathlib import Path; from test_nominated_grant import child; "
                               "import sys; child(Path(sys.argv[1]), sys.argv[2])",
                               str((fixture or self.fixture).directory), mode], cwd=ROOT / "tests",
                              capture_output=True, text=True, timeout=20)

    def test_new_process_resumes_after_confirmed_effect(self):
        f = self.fixture
        cut = self.process("after-confirmation")
        self.assertEqual(cut.returncode, 42, cut.stderr)
        self.assertEqual(read_run(f.path)["history"][0]["outcome"], "confirmed")
        restarted = self.process("resume")
        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        self.assertEqual(read_run(f.path)["status"], "COMPLETE")
        self.assertEqual(f.log.read_text().splitlines().count("failing-check:preflight"), 1)
        self.assertEqual(f.log.read_text().splitlines().count("failing-check:publish"), 1)

    def test_new_process_never_replays_an_unconfirmed_effect(self):
        f = self.fixture
        cut = self.process("before-confirmation")
        self.assertEqual(cut.returncode, 43, cut.stderr)
        self.assertEqual(read_run(f.path)["active"]["operation"], "create")
        restarted = self.process("resume")
        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        self.assertEqual(f.log.read_text().splitlines(), ["failing-check:preflight", "failing-check:create"])
        self.assertEqual(read_run(f.path)["status"], "RUNNING")

    def test_new_process_recovers_merge_with_durable_child_acknowledgement(self):
        f = self.fixture
        cut = self.process("merge-acknowledged")
        self.assertEqual(cut.returncode, 45, cut.stderr)
        self.assertEqual(read_run(f.path)["active"]["operation"], "merge")
        restarted = self.process("resume")
        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        run = read_run(f.path)
        self.assertEqual(run["status"], "COMPLETE")
        self.assertEqual(run["merge_recovery"]["result"], "merge-acknowledged")
        self.assertEqual(f.log.read_text().splitlines().count("success:merge"), 1)

    def test_scoped_readback_finishes_only_the_exact_merge_without_retry(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                directory = self.fixture.directory / str(uuid.uuid4())
                directory.mkdir()
                f = Fixture(directory)
                f.initialize(merge_readback=True)
                cut = self.process("merge-response-lost", f)
                self.assertEqual(cut.returncode, 45, cut.stderr)
                run = read_run(f.path)
                job = current_job(f.root, run)
                head, base = job["candidate"]["head"], job["candidate"]["base"]
                commit, tip = "c" * 40, "d" * 40
                repo = {"full_name": SANDBOX}
                pr = {"number": job["pr"], "state": "closed", "merged": True, "draft": False,
                      "head": {"repo": repo, "sha": head, "ref": job["branch"]},
                      "base": {"repo": repo, "ref": run["base"]}, "merge_commit_sha": commit}
                ref = {"ref": f"refs/heads/{run['base']}", "object": {"type": "commit", "sha": tip}}
                replies = iter([{"login": "operator"}, pr, ref,
                                {"sha": commit, "parents": [{"sha": sha} for sha in (base, head)]},
                                {"status": "ahead", "behind_by": 0, "merge_base_commit": {"sha": commit}},
                                pr, {**ref, "object": {**ref["object"], "sha": "e" * 40}} if changed else ref])
                endpoints = []

                def invoke(root, argv):
                    self.assertEqual(argv[:6], ["gh", "api", "--hostname", "github.com", "--method", "GET"])
                    endpoints.append(argv[-1])
                    return json.dumps(next(replies))

                def record(root, receipt):
                    job["candidate"].update(merge="confirmed", merge_readback=evidence_digest(receipt))
                    job["stage"] = "merged"
                    write_json(f.job_path(job["id"]), job)

                record_merge = Mock(side_effect=record)
                read_merge = Mock(side_effect=lambda intent: read_interrupted_merge(f.root, intent, invoke))
                def resume(recorder):
                    return drive(f.path, f.root, f.effect, read_merge=read_merge, record_merge=recorder,
                                 observer=lambda *_: {"result": "UNKNOWN", "reason": "offline-fixture"},
                                 **f.options())

                if not changed:
                    with self.assertRaisesRegex(OSError, "synthetic recording interruption"):
                        resume(Mock(side_effect=OSError("synthetic recording interruption")))
                    self.assertEqual(read_run(f.path)["merge_readback"]["receipt"]["commit"], commit)
                    self.assertEqual(current_job(f.root, run)["candidate"]["merge"], "started")
                run = resume(record_merge)
                self.assertEqual(endpoints, ["user", f"repos/{SANDBOX}/pulls/{job['pr']}",
                    f"repos/{SANDBOX}/git/ref/heads/main", f"repos/{SANDBOX}/git/commits/{commit}",
                    f"repos/{SANDBOX}/compare/{commit}...{tip}", f"repos/{SANDBOX}/pulls/{job['pr']}",
                    f"repos/{SANDBOX}/git/ref/heads/main"])
                self.assertEqual(run["status"], "BLOCKED" if changed else "COMPLETE")
                self.assertEqual(record_merge.call_count, int(not changed))
                if not changed:
                    self.assertEqual(run["merge_recovery"]["result"], "merge-verified-on-github")
                    action = next(item for item in run["history"] if item["operation"] == "merge")
                    self.assertEqual((action["initial_outcome"], action["request_attribution"]),
                                     ("uncertain", "unknown"))
                    self.assertIn("request attribution is unknown",
                                  Path(envelope(f.root, run, path=f.path)["report_path"]).read_text())
                else:
                    self.assertEqual(resume(record_merge)["status"], "BLOCKED")
                read_merge.assert_called_once()
                self.assertEqual(f.log.read_text().splitlines().count("success:merge"), 1)

    def test_observed_merge_without_attempt_acknowledgement_stays_blocked(self):
        f = self.fixture
        cut = self.process("merge-unacknowledged")
        self.assertEqual(cut.returncode, 45, cut.stderr)
        cursor = read_run(f.path)["cursor"]
        log = f.log.read_text()
        read_merge = Mock(side_effect=lambda intent: {
            **intent, "state": "MERGED", "commit": "f" * 40,
            "parents": [intent["base_sha"], intent["head"]], "on_base": True,
        })
        for _ in range(2):
            run = drive(f.path, f.root, f.effect, read_merge=read_merge, **f.options())
            self.assertEqual(run["status"], "BLOCKED")
            self.assertEqual(run["cursor"], cursor)
            self.assertEqual(run["blocker"], "merge-effect-observed-cause-unproven")
        read_merge.assert_called_once()
        self.assertEqual(f.log.read_text(), log)
        action = run["history"][-1]
        job = current_job(f.root, run)
        job["stage"] = "merged"
        job["candidate"].update(merge="confirmed", merge_acknowledgement="e" * 64)
        write_json(f.job_path(job["id"]), job)
        self.assertEqual(f.advance()["status"], "BLOCKED")
        f.acknowledge_merge({**run, "active": action}, {"ready": True, "merge": True})
        recovered = f.advance()
        self.assertEqual(recovered["status"], "COMPLETE")
        self.assertEqual(recovered["merge_recovery"]["initial_result"],
                         "merge-effect-observed-cause-unproven")
        self.assertEqual(f.log.read_text().splitlines().count("success:merge"), 1)

    def test_uncertain_controller_result_recovers_only_matching_acknowledgement(self):
        f = self.fixture

        def disconnected(root, run, operation, approval):
            f.effect(root, run, operation, approval)
            if operation == "merge":
                f.acknowledge_merge(run, approval)
                raise ValidationError("offline-controller-disconnected")

        with self.assertRaisesRegex(ValidationError, "offline-controller-disconnected"):
            drive(f.path, f.root, disconnected,
                  sample=lambda _, run, __: "FAIL" if run["scenario"] == "failing-check" else "PASS",
                  observer=lambda *_: {"result": "UNKNOWN", "reason": "offline-fixture"}, **f.options())
        self.assertEqual(read_run(f.path)["history"][-1]["outcome"], "uncertain")
        run = f.advance()
        self.assertEqual(run["status"], "COMPLETE")
        action = next(item for item in run["history"] if item["operation"] == "merge")
        self.assertEqual((action["initial_outcome"], action["outcome"]), ("uncertain", "confirmed"))
        self.assertEqual(f.log.read_text().splitlines().count("success:merge"), 1)

    def test_pre_dispatch_refusal_is_not_an_uncertain_effect_and_is_not_replayed(self):
        f = self.fixture

        def guarded(root, run, operation, approval):
            if operation == "builder":
                raise PreDispatchRefused("read-only preflight protection failed: HTTP 503; no more retries")
            return f.effect(root, run, operation, approval)

        with self.assertRaisesRegex(ValidationError, "builder did not start"):
            drive(f.path, f.root, guarded, **f.options())
        run = read_run(f.path)
        self.assertEqual(run["history"][-1]["outcome"], "refused")
        self.assertEqual(run["presentation"]["blocker_code"], "pre-dispatch-refused")
        self.assertIn("The action did not start",
                      Path(envelope(f.root, run, path=f.path)["report_path"]).read_text())
        self.assertEqual(f.advance()["status"], "BLOCKED")
        self.assertNotIn("failing-check:builder", f.log.read_text().splitlines())

    def test_opted_in_drive_reconciles_reported_merge_interruption_without_a_second_drive(self):
        directory = self.fixture.directory / "live-style-interruption"
        directory.mkdir()
        f = Fixture(directory)
        f.initialize(merge_readback=True)

        def disconnected(root, run, operation, approval):
            f.effect(root, run, operation, approval)
            if operation == "merge":
                job = current_job(root, run)
                job["candidate"].update(merge="started", merge_intent=evidence_digest(
                    child_approval(run, job, operation, approval)))
                write_json(f.job_path(job["id"]), job)
                raise ValidationError("offline worker stopped after dispatch")

        def record(root, receipt):
            job = current_job(root, read_run(f.path))
            job["stage"] = "merged"
            job["candidate"].update(merge="confirmed", merge_readback=evidence_digest(receipt))
            write_json(f.job_path(job["id"]), job)

        read_merge = Mock(side_effect=lambda intent: {
            **intent, "commit": "f" * 40, "state": "MERGED", "on_base": True,
            "parents": [intent["base_sha"], intent["head"]],
        })
        run = drive(f.path, f.root, disconnected, read_merge=read_merge, record_merge=record,
                    sample=lambda _, run, __: "FAIL" if run["scenario"] == "failing-check" else "PASS",
                    observer=lambda *_: {"result": "UNKNOWN", "reason": "offline-fixture"}, **f.options())
        self.assertEqual(run["status"], "COMPLETE")
        self.assertEqual(run["merge_recovery"]["result"], "merge-verified-on-github")
        read_merge.assert_called_once()
        self.assertEqual(f.log.read_text().splitlines().count("success:merge"), 1)

    def test_new_process_preserves_derived_skip_and_advanced_cursor(self):
        f = self.fixture
        cut = self.process("after-skip")
        self.assertEqual(cut.returncode, 44, cut.stderr)
        state = read_run(f.path)
        self.assertEqual((state["history"][-1]["outcome"], state["history"][-1]["cursor"]), ("skipped", 8))
        self.assertNotIn("authority", state["history"][-1])
        restarted = self.process("resume")
        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        state = read_run(f.path)
        self.assertEqual(state["status"], "COMPLETE")
        self.assertEqual([item["cursor"] for item in state["history"] if item["outcome"] == "skipped"],
                         [8, 10, 7])
        self.assertEqual(f.log.read_text().splitlines().count("failing-check:publish"), 1)
