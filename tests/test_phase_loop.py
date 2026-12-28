"""Offline tests for the two-plane phase loop and stop hook."""

import hashlib
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
LOOP = runpy.run_path(str(ROOT / "scripts" / "factory-loop.py"))
HOOK = runpy.run_path(str(ROOT / ".github" / "hooks" / "agent-stop.py"))


class StopHookTests(unittest.TestCase):
    def invoke(self, event, result=0):
        output = io.StringIO()
        errors = io.StringIO()
        with patch("sys.stdin", io.StringIO(event)), patch("sys.stdout", output), \
                patch("sys.stderr", errors), \
                patch.object(HOOK["subprocess"], "run",
                             return_value=SimpleNamespace(returncode=result)) as run:
            status = HOOK["main"]()
        return status, output.getvalue(), errors.getvalue(), run

    def test_initial_failure_blocks_once_without_output_leak(self):
        status, output, _, run = self.invoke('{"stop_hook_active": false}', 1)
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output)["decision"], "block")
        self.assertIn("checks failed", json.loads(output)["reason"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.kwargs["env"]["FACTORY_PYTHON"], sys.executable)

    def test_continuation_does_not_run_checks_or_block_again(self):
        status, output, _, run = self.invoke('{"stop_hook_active": true}', 1)
        self.assertEqual((status, json.loads(output)), (0, {}))
        run.assert_not_called()

    def test_missing_active_flag_is_not_assumed_false(self):
        status, _, error, run = self.invoke("{}")
        self.assertEqual(status, 2)
        self.assertEqual(error.strip(), "agent-stop: invalid event")
        run.assert_not_called()

    def test_check_timeout_gives_fixed_feedback(self):
        output = io.StringIO()
        timeout = HOOK["subprocess"].TimeoutExpired(["bash"], 1, output=b"fabricated-secret")
        with patch("sys.stdin", io.StringIO('{"stop_hook_active": false}')), \
                patch("sys.stdout", output), \
                patch.object(HOOK["subprocess"], "run", side_effect=timeout):
            self.assertEqual(HOOK["main"](), 0)
        self.assertEqual(json.loads(output.getvalue())["decision"], "block")
        self.assertNotIn("fabricated-secret", output.getvalue())


class PhaseLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.context = patch.dict(LOOP["run"].__globals__, {"ROOT": self.root})
        self.context.start()
        self.addCleanup(self.context.stop)
        for directory in (".planning/phases/01-example", ".github/agents", "factory", ".gsd"):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        self.state = self.root / ".planning/STATE.md"
        self.state.write_text("---\nstatus: active\ngate_b: GRANTED\ncurrent_phase: 1\n---\nphase one\n")
        self.plan = self.root / ".planning/phases/01-example/01-01-PLAN.md"
        self.plan.write_text("approved plan\n")
        self.summary = ".planning/phases/01-example/01-01-SUMMARY.md"
        (self.root / ".github/copilot-instructions.md").write_text("instructions\n")
        for profile in LOOP["PHASE_PROFILES"]:
            (self.root / f".github/agents/{profile}.agent.md").write_text("profile\n")
        (self.root / "factory/checks.sh").write_text("#!/bin/sh\nexit 0\n")
        (self.root / "factory/config.json").write_text(json.dumps({
            "models": {"builder": "gpt-6-luna"}, "protected_paths": ["factory/bin/*"]
        }))
        self.receipt = self.root.parent / (self.root.name + "-receipt.json")
        self.addCleanup(lambda: self.receipt.unlink(missing_ok=True))
        self.grant = {
            "version": 1, "gate_b": True, "model_calls": True,
            "authorization_id": "a" * 32,
            "repository": str(self.root), "model": "gpt-6-luna",
            "max_ai_credits": 1.0, "max_autopilot_continues": 15,
            "phases": [{
                "phase": 1,
                "plans": [{"path": ".planning/phases/01-example/01-01-PLAN.md",
                           "sha256": hashlib.sha256(self.plan.read_bytes()).hexdigest(),
                           "summary": self.summary}],
                "write_paths": [".planning/STATE.md", self.summary, "result.txt"],
            }],
        }
        self.receipt.write_text(json.dumps(self.grant))

    def test_current_blocked_state_prevents_all_cli_calls(self):
        self.state.write_text("---\nstatus: blocked\nstopped_at: Gate B is NOT_GRANTED\n---\n")
        with patch.object(LOOP["subprocess"], "run") as call:
            with self.assertRaisesRegex(LOOP["Refused"], "Gate B remains blocked"):
                LOOP["run"](self.receipt, 1.0, 15)
        call.assert_not_called()

    def test_unknown_state_does_not_authorize_execution(self):
        self.state.write_text("---\ncurrent_phase: 1\n---\n")
        with self.assertRaisesRegex(LOOP["Refused"], "Gate B remains blocked"):
            LOOP["run"](self.receipt, 1.0, 15)

    def test_conflicting_gate_fields_are_not_accepted(self):
        for fields in ("gate_b: GRANTED\ngate_b: NOT_GRANTED",
                       "gate_b: GRANTED\nstopped_at: Gate B is NOT_GRANTED"):
            with self.subTest(fields=fields):
                self.state.write_text(f"---\nstatus: active\ncurrent_phase: 1\n{fields}\n---\n")
                with self.assertRaises(LOOP["Refused"]):
                    LOOP["check_gate"]()

    def test_unrecognized_or_quoted_blocked_status_is_not_accepted(self):
        for status in ('"blocked"', "paused", "unknown"):
            with self.subTest(status=status):
                self.state.write_text(f"---\nstatus: {status}\ncurrent_phase: 1\n---\n")
                with self.assertRaises(LOOP["Refused"]):
                    LOOP["check_gate"]()

    def test_duplicate_receipt_fields_are_not_accepted(self):
        self.receipt.write_text('{"gate_b": false, "gate_b": true}')
        with self.assertRaisesRegex(LOOP["Refused"], "invalid JSON input"):
            LOOP["validate_grant"](self.receipt, 1.0, 15)

    def test_conflicting_summary_status_is_not_complete(self):
        (self.root / self.summary).write_text("---\nstatus: complete\nstatus: blocked\n---\n")
        with self.assertRaisesRegex(LOOP["Refused"], "does not report completion"):
            LOOP["check_summary"](self.summary)

    def test_protected_and_nonliteral_paths_are_rejected(self):
        for path in ("factory/bin/job", "src/**", "result).txt"):
            with self.subTest(path=path):
                self.grant["phases"][0]["write_paths"].append(path)
                self.receipt.write_text(json.dumps(self.grant))
                with self.assertRaises(LOOP["Refused"]):
                    LOOP["validate_grant"](self.receipt, 1.0, 15)
                self.grant["phases"][0]["write_paths"].pop()

    def test_missing_plan_and_wrong_phase_are_refused(self):
        extra = self.plan.with_name("01-02-PLAN.md")
        extra.write_text("not approved\n")
        with self.assertRaisesRegex(LOOP["Refused"], "every plan"):
            LOOP["validate_grant"](self.receipt, 1.0, 15)
        extra.unlink()
        self.state.write_text("---\nstatus: active\ngate_b: GRANTED\ncurrent_phase: 2\n---\n")
        with patch.dict(LOOP["run"].__globals__, {
            "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {},
        }), patch.object(LOOP["subprocess"], "run") as call:
            with self.assertRaisesRegex(LOOP["Refused"], "current phase does not match"):
                LOOP["run"](self.receipt, 1.0, 15)
        call.assert_not_called()

    def test_mocked_phase_uses_scoped_permissions_and_outer_check(self):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            if argv[0] == "copilot":
                role = argv[argv.index("--agent") + 1]
                if role == "factory-phase-executor":
                    (self.root / self.summary).write_text("---\nstatus: complete\n---\n")
                else:
                    rule = next(arg for arg in argv if arg.startswith("--allow-tool=write("))
                    Path(rule[len("--allow-tool=write("):-1]).write_text('{"verdict":"PASS"}')
                usage = Path(argv[argv.index("--usage-output-file") + 1])
                usage.write_text(json.dumps({
                    "currentModel": "gpt-6-luna", "totalNanoAiu": 300,
                    "modelMetrics": {"gpt-6-luna": {"totalNanoAiu": 300}}
                }))
            return SimpleNamespace(returncode=0)

        with patch.dict(LOOP["run"].__globals__, {
            "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {},
            "snapshot": lambda: "same", "git_head": lambda: b"a" * 40,
        }), patch.object(LOOP["subprocess"], "run", side_effect=fake_run), \
                patch("sys.stdout", io.StringIO()):
            LOOP["run"](self.receipt, 1.0, 15)
        self.assertEqual(len(calls), 4)
        command = calls[1]
        self.assertEqual(command[0], "copilot")
        self.assertNotIn("--allow-all", command)
        self.assertNotIn("--plan", command)
        self.assertIn("--max-autopilot-continues", command)
        self.assertIn("--max-ai-credits", command)
        self.assertEqual(len([arg for arg in command if arg.startswith("--allow-tool=write(")]), 2)
        self.assertNotIn(f"--allow-tool=write({self.state})", command)
        self.assertEqual([calls[i][calls[i].index("--agent") + 1] for i in (0, 1, 3)],
                         list(LOOP["PHASE_PROFILES"]))
        self.assertEqual(calls[2][0], "bash")
        for i in (0, 3):
            self.assertEqual(len([arg for arg in calls[i] if arg.startswith("--allow-tool=write(")]), 1)
            self.assertNotIn("--available-tools=shell", calls[i])
        self.assertEqual([calls[i][calls[i].index("--max-ai-credits") + 1] for i in (0, 1, 3)],
                         ["1.0", "0.9999997", "0.9999994"])
        self.assertIn("Verifier report: PASS", self.state.read_text())
        ledger = self.root / ".gsd/phase-loop" / self.grant["authorization_id"]
        self.assertEqual(json.loads((ledger / "result.json").read_text())["status"], "CHECKS_PASSED")
        (self.root / self.summary).unlink()
        self.receipt.write_text(json.dumps(self.grant, indent=2))
        with patch.dict(LOOP["run"].__globals__, {
            "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {}, "git_head": lambda: b"a" * 40,
        }):
            with self.assertRaisesRegex(LOOP["Refused"], "already used"):
                LOOP["run"](self.receipt, 1.0, 15)

    def test_over_budget_or_missing_usage_stops_before_outer_check(self):
        for credits, value in ((1.0, None), (0.1, 100_000_001)):
            with self.subTest(credits=credits, value=value), tempfile.TemporaryDirectory() as separate:
                self.grant["max_ai_credits"] = credits
                self.grant["authorization_id"] = hashlib.sha256(separate.encode()).hexdigest()[:32]
                self.receipt.write_text(json.dumps(self.grant))
                (self.root / self.summary).unlink(missing_ok=True)

                def fake_run(argv, **kwargs):
                    if value is not None:
                        usage = Path(argv[argv.index("--usage-output-file") + 1])
                        usage.write_text(json.dumps({
                            "currentModel": "gpt-6-luna", "totalNanoAiu": value,
                            "modelMetrics": {"gpt-6-luna": {"totalNanoAiu": value}}
                        }))
                    return SimpleNamespace(returncode=0)

                with patch.dict(LOOP["run"].__globals__, {
                    "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {},
                    "snapshot": lambda: "same", "git_head": lambda: b"a" * 40,
                }), patch.object(LOOP["subprocess"], "run", side_effect=fake_run) as call:
                    with self.assertRaises(LOOP["Refused"]):
                        LOOP["run"](self.receipt, credits, 15)
                self.assertEqual(call.call_count, 1)
                ledger = self.root / ".gsd/phase-loop" / self.grant["authorization_id"]
                self.assertEqual(json.loads((ledger / "result.json").read_text())["status"], "RUNNING")

    def test_outer_checks_cannot_change_head(self):
        def fake_run(argv, **kwargs):
            if argv[0] == "copilot":
                role = argv[argv.index("--agent") + 1]
                if role == "factory-phase-executor":
                    (self.root / self.summary).write_text("---\nstatus: complete\n---\n")
                else:
                    rule = next(arg for arg in argv if arg.startswith("--allow-tool=write("))
                    Path(rule[len("--allow-tool=write("):-1]).write_text('{"verdict":"PASS"}')
                usage = Path(argv[argv.index("--usage-output-file") + 1])
                usage.write_text(json.dumps({
                    "currentModel": "gpt-6-luna", "totalNanoAiu": 300,
                    "modelMetrics": {"gpt-6-luna": {"totalNanoAiu": 300}}
                }))
            return SimpleNamespace(returncode=0)

        with patch.dict(LOOP["run"].__globals__, {
            "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {},
            "snapshot": lambda: "same",
        }), patch.dict(LOOP["run"].__globals__, {
            "git_head": unittest.mock.Mock(side_effect=[b"a" * 40] * 4 + [b"b" * 40]),
        }), patch.object(LOOP["subprocess"], "run", side_effect=fake_run):
            with self.assertRaisesRegex(LOOP["Refused"], "outer checks failed"):
                LOOP["run"](self.receipt, 1.0, 15)

    def test_planner_cannot_change_head(self):
        state = self.state.read_bytes()

        def fake_run(argv, **kwargs):
            rule = next(arg for arg in argv if arg.startswith("--allow-tool=write("))
            Path(rule[len("--allow-tool=write("):-1]).write_text('{"verdict":"PASS"}')
            Path(argv[argv.index("--usage-output-file") + 1]).write_text(json.dumps({
                "currentModel": "gpt-6-luna", "totalNanoAiu": 300,
                "modelMetrics": {"gpt-6-luna": {"totalNanoAiu": 300}}
            }))
            return SimpleNamespace(returncode=0)

        with patch.dict(LOOP["run"].__globals__, {
            "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {},
            "git_head": unittest.mock.Mock(side_effect=[b"a" * 40, b"a" * 40, b"b" * 40]),
        }), patch.object(LOOP["subprocess"], "run", side_effect=fake_run) as call:
            with self.assertRaisesRegex(LOOP["Refused"], "changed checkout HEAD"):
                LOOP["run"](self.receipt, 1.0, 15)
        self.assertEqual(call.call_count, 1)
        self.assertEqual(self.state.read_bytes(), state)

    def test_failed_checks_stop_before_the_next_phase(self):
        second_dir = self.root / ".planning/phases/02-example"
        second_dir.mkdir()
        second_plan = second_dir / "02-01-PLAN.md"
        second_plan.write_text("second approved plan\n")
        second_summary = ".planning/phases/02-example/02-01-SUMMARY.md"
        self.grant["phases"].append({
            "phase": 2,
            "plans": [{"path": ".planning/phases/02-example/02-01-PLAN.md",
                       "sha256": hashlib.sha256(second_plan.read_bytes()).hexdigest(),
                       "summary": second_summary}],
            "write_paths": [".planning/STATE.md", second_summary],
        })
        self.receipt.write_text(json.dumps(self.grant))
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv[0])
            if argv[0] == "copilot":
                role = argv[argv.index("--agent") + 1]
                if role == "factory-phase-executor":
                    (self.root / self.summary).write_text("---\nstatus: complete\n---\n")
                else:
                    rule = next(arg for arg in argv if arg.startswith("--allow-tool=write("))
                    Path(rule[len("--allow-tool=write("):-1]).write_text('{"verdict":"PASS"}')
                usage = Path(argv[argv.index("--usage-output-file") + 1])
                usage.write_text(json.dumps({
                    "currentModel": "gpt-6-luna", "totalNanoAiu": 300,
                    "modelMetrics": {"gpt-6-luna": {"totalNanoAiu": 300}}
                }))
                return SimpleNamespace(returncode=0)
            return SimpleNamespace(returncode=1)

        with patch.dict(LOOP["run"].__globals__, {
            "cli_discovery": lambda: None, "worktree_changes": lambda allowed: {},
            "snapshot": lambda: "same", "git_head": lambda: b"a" * 40,
        }), patch.object(LOOP["subprocess"], "run", side_effect=fake_run):
            with self.assertRaisesRegex(LOOP["Refused"], "outer checks failed"):
                LOOP["run"](self.receipt, 1.0, 15)
        self.assertEqual(calls, ["copilot", "copilot", "bash"])

    def test_hook_config_uses_repo_hook(self):
        config = json.loads((ROOT / ".github/hooks/hooks.json").read_text())
        self.assertEqual(config["version"], 1)
        self.assertEqual(config["hooks"]["agentStop"][0]["bash"],
                         "bash scripts/factory-python.sh .github/hooks/agent-stop.py")

    def test_python_launcher_skips_python39(self):
        bindir = self.root / "python-bin"
        bindir.mkdir()
        old = bindir / "python3"
        old.write_text("#!/bin/sh\nexit 1\n")
        old.chmod(0o700)
        (bindir / "python3.10").symlink_to(sys.executable)
        result = subprocess.run(
            ["/bin/bash", str(ROOT / "scripts/factory-python.sh"), "-c", "print('supported')"],
            env={"PATH": str(bindir) + ":/usr/bin:/bin"}, capture_output=True, text=True, timeout=30)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "supported"))


class LoopIntegrationTests(unittest.TestCase):
    def run_fixture(self, unauthorized=False, fail_role=None, fail_phase=1,
                    failed_verdict=False, two_phases=False, nano_usage=10):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            root = base / "checkout"
            root.mkdir()
            for directory in ("scripts", ".github/agents", ".planning/phases/01-example",
                              "factory", ".gsd"):
                (root / directory).mkdir(parents=True, exist_ok=True)
            for name in ("factory-loop.sh", "factory-loop.py", "factory-python.sh"):
                shutil.copy2(ROOT / "scripts" / name, root / "scripts" / name)
            (root / ".github/agents/factory-phase-executor.agent.md").write_text("profile\n")
            (root / ".github/agents/factory-phase-planner.agent.md").write_text("profile\n")
            (root / ".github/agents/factory-phase-verifier.agent.md").write_text("profile\n")
            (root / ".github/copilot-instructions.md").write_text("instructions\n")
            (root / ".gsd/.gitignore").write_text("*\n")
            (root / ".planning/STATE.md").write_text(
                "---\nstatus: active\ngate_b: GRANTED\ncurrent_phase: 1\n---\nstart\n")
            plan = root / ".planning/phases/01-example/01-01-PLAN.md"
            plan.write_text("approved\n")
            summary = ".planning/phases/01-example/01-01-SUMMARY.md"
            second_plan = root / ".planning/phases/02-example/02-01-PLAN.md"
            if two_phases:
                second_plan.parent.mkdir()
                second_plan.write_text("second approved\n")
            (root / "factory/config.json").write_text(json.dumps({
                "models": {"builder": "gpt-6-luna"}, "protected_paths": ["factory/bin/*"]
            }))
            (root / "factory/checks.sh").write_text("#!/bin/sh\nexit 0\n")
            bin_dir = base / "bin"
            bin_dir.mkdir()
            fake = bin_dir / "copilot"
            fake.write_text(
                "#!/usr/bin/env python3\n"
                "import json,os,re,sys\nfrom pathlib import Path\n"
                "if sys.argv[1:3] == ['instruction', 'list']:\n"
                " print(json.dumps([{'type':'repo','sourcePath':'.github/copilot-instructions.md',"
                "'defaultDisabled':False}]))\n sys.exit(0)\n"
                "role = sys.argv[sys.argv.index('--agent')+1]\n"
                "phase = int(re.search(r'(?m)^current_phase:\\s*(\\d+)',"
                " Path('.planning/STATE.md').read_text()).group(1))\n"
                "assert os.environ['FACTORY_PYTHON'] == sys.executable\n"
                "with Path('.gsd/trace').open('a') as trace: trace.write(role+'\\n')\n"
                + (f"if role == {fail_role!r} and phase == {fail_phase} and not {failed_verdict!r}: sys.exit(1)\n"
                   if fail_role else "")
                + "if role == 'factory-phase-executor':\n"
                " Path(f'.planning/phases/{phase:02d}-example/{phase:02d}-01-SUMMARY.md')"
                ".write_text('---\\nstatus: complete\\n---\\n')\n"
                + (" Path('unexpected.txt').write_text('unexpected')\n" if unauthorized else "")
                + "else:\n"
                " rule = next(arg for arg in sys.argv if arg.startswith('--allow-tool=write('))\n"
                + f" verdict = 'FAIL' if role == {fail_role!r} and phase == {fail_phase} and {failed_verdict!r} else 'PASS'\n"
                " Path(rule[len('--allow-tool=write('):-1]).write_text(json.dumps({'verdict': verdict}))\n"
                "usage = Path(sys.argv[sys.argv.index('--usage-output-file')+1])\n"
                + f"usage.write_text(json.dumps({{'currentModel':'gpt-6-luna','totalNanoAiu':{nano_usage},"
                f"'modelMetrics':{{'gpt-6-luna':{{'totalNanoAiu':{nano_usage}}}}}}}))\n"
            )
            fake.chmod(0o700)
            home = base / "home"
            home.mkdir()
            env = {"PATH": str(bin_dir) + os.pathsep + os.path.dirname(sys.executable)
                           + os.pathsep + "/usr/bin:/bin:/usr/sbin:/sbin",
                   "HOME": str(home), "COPILOT_HOME": str(home / ".copilot"),
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                   "GIT_ALLOW_PROTOCOL": "file", "PYTHONDONTWRITEBYTECODE": "1"}
            for argv in (["git", "init", "-q"], ["git", "add", "."],
                         ["git", "-c", "user.name=Fixture", "-c",
                          "user.email=fixture@example.invalid", "-c",
                          "core.hooksPath=/dev/null", "commit", "-qm", "Fixture"]):
                result = subprocess.run(argv, cwd=root, env=env, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0)
            receipt = base / "receipt.json"
            grant = {
                "version": 1, "gate_b": True, "model_calls": True,
                "authorization_id": "b" * 32, "repository": str(root),
                "model": "gpt-6-luna", "max_ai_credits": 1.0,
                "max_autopilot_continues": 15, "phases": [{
                    "phase": 1, "plans": [{
                        "path": ".planning/phases/01-example/01-01-PLAN.md",
                        "sha256": hashlib.sha256(plan.read_bytes()).hexdigest(),
                        "summary": summary,
                    }], "write_paths": [".planning/STATE.md", summary],
                }]
            }
            if two_phases:
                second_summary = ".planning/phases/02-example/02-01-SUMMARY.md"
                grant["phases"].append({
                    "phase": 2, "plans": [{
                        "path": ".planning/phases/02-example/02-01-PLAN.md",
                        "sha256": hashlib.sha256(second_plan.read_bytes()).hexdigest(),
                        "summary": second_summary,
                    }], "write_paths": [".planning/STATE.md", second_summary],
                })
            receipt.write_text(json.dumps(grant))
            result = subprocess.run(["bash", "scripts/factory-loop.sh", "--authorization",
                                     str(receipt), "--max-ai-credits", "1"],
                                    cwd=root, env=env, capture_output=True, timeout=30)
            record = json.loads((root / ".gsd/phase-loop" / ("b" * 32) / "result.json").read_text())
            state = (root / ".planning/STATE.md").read_text()
            trace = (root / ".gsd/trace").read_text().splitlines()
            return result.returncode, record["status"], state, trace

    def test_fake_cli_phase_and_outer_gate_run_without_network(self):
        code, status, state, trace = self.run_fixture()
        self.assertEqual((code, status), (0, "CHECKS_PASSED"))
        self.assertIn("Verifier report: PASS", state)
        self.assertEqual(trace, list(LOOP["PHASE_PROFILES"]))

    def test_unauthorized_file_prevents_advancement(self):
        code, status, state, trace = self.run_fixture(unauthorized=True)
        self.assertEqual((code, status), (1, "RUNNING"))
        self.assertNotIn("Verifier report:", state)
        self.assertEqual(trace, list(LOOP["PHASE_PROFILES"][:2]))

    def test_planner_or_verifier_failure_does_not_advance_state(self):
        for role, expected in (("factory-phase-planner", 1), ("factory-phase-verifier", 3)):
            with self.subTest(role=role):
                code, status, state, trace = self.run_fixture(fail_role=role)
                self.assertEqual((code, status), (1, "RUNNING"))
                self.assertEqual(state, "---\nstatus: active\ngate_b: GRANTED\ncurrent_phase: 1\n---\nstart\n")
                self.assertEqual(len(trace), expected)

    def test_explicit_rejection_does_not_advance_state(self):
        for role in ("factory-phase-planner", "factory-phase-verifier"):
            with self.subTest(role=role):
                code, status, state, _ = self.run_fixture(fail_role=role, failed_verdict=True)
                self.assertEqual((code, status), (1, "RUNNING"))
                self.assertEqual(state, "---\nstatus: active\ngate_b: GRANTED\ncurrent_phase: 1\n---\nstart\n")

    def test_two_phases_advance_only_after_verification(self):
        code, status, state, trace = self.run_fixture(two_phases=True)
        self.assertEqual((code, status), (0, "CHECKS_PASSED"))
        self.assertIn("current_phase: 2", state)
        self.assertIn("Factory phase 1 verification", state)
        self.assertIn("Factory phase 2 verification", state)
        self.assertEqual(trace, list(LOOP["PHASE_PROFILES"]) * 2)

    def test_second_verifier_failure_does_not_advance_again(self):
        code, status, state, trace = self.run_fixture(two_phases=True,
                                                      fail_role="factory-phase-verifier", fail_phase=2)
        self.assertEqual((code, status), (1, "RUNNING"))
        self.assertIn("current_phase: 2", state)
        self.assertIn("Factory phase 1 verification", state)
        self.assertNotIn("Factory phase 2 verification", state)
        self.assertEqual(trace, list(LOOP["PHASE_PROFILES"]) * 2)

    def test_credit_limit_covers_all_three_roles(self):
        code, status, state, trace = self.run_fixture(nano_usage=400_000_000)
        self.assertEqual((code, status), (1, "RUNNING"))
        self.assertNotIn("Verifier report:", state)
        self.assertEqual(trace, list(LOOP["PHASE_PROFILES"]))


if __name__ == "__main__":
    unittest.main()
