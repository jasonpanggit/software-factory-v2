"""Single-issue proof regression tests; no GitHub or Copilot calls."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))

from _proof import Blocked, CHECK, CHECK_APP, MODEL, check_status, run_proof, usage_summary
from _proof_cli import (CopilotRoles, GitHub, acp_has_model, command, copilot_credential, diagnostic_indicators,
                        reported_credits, role_argv)

FIRST, SECOND = "a" * 40, "b" * 40


def check(head, conclusion):
    return {"name": CHECK, "head_sha": head, "app": {"id": CHECK_APP},
            "status": "completed", "conclusion": conclusion}


class ProofTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.jobs = Path(work.name)
        self.remote = Mock(repository="example/sandbox")
        self.remote.issue.return_value = {"number": 7, "state": "open", "title": "Synthetic proof",
                                          "body": "Create a synthetic result.", "html_url": "https://example/issue/7"}
        repository = {"full_name": self.remote.repository}
        self.prs = {n: {"state": "open", "merged": False, "draft": False,
                        "head": {"sha": head, "repo": repository}, "base": {"ref": "main", "repo": repository},
                        "number": n, "html_url": f"https://example/pr/{n}"}
                    for n, head in ((10, FIRST), (11, SECOND))}
        self.remote.pr.side_effect = self.prs.__getitem__
        self.remote.publish.side_effect = lambda _, issue, build, fail: (
            self.prs[10 if fail else 11], FIRST if fail else SECOND, "fixture diff")
        self.remote.checks.side_effect = lambda head: [check(head, "failure" if head == FIRST else "success")]
        self.remote.merge.side_effect = self.merge
        self.roles = Mock()
        self.roles.invoke.side_effect = lambda role, *_: (
            {"spec": "Synthetic spec", "build": "Synthetic implementation", "review": "PASS"}[role], 900)

    def merge(self, number, head):
        self.assertEqual(self.prs[number]["head"]["sha"], head)
        self.prs[number].update(merged=True, state="closed")

    def run_attempt(self, scenario="failing-check", explicit_retry=False):
        return run_proof(self.jobs, self.remote, self.roles, 7, scenario, explicit_retry)

    def test_failure_then_explicit_fresh_retry_and_exact_head_merge(self):
        failure = self.run_attempt()
        self.remote.merge.assert_not_called()
        self.assertEqual((failure["result"], failure["stage"], failure["gate"], failure["merge"]),
                         ("PASS", "needs-human", "FAIL", "not attempted"))
        with self.assertRaisesRegex(Blocked, "already started"):
            self.run_attempt()
        success = self.run_attempt("success", True)
        self.assertEqual((success["result"], success["stage"], success["merge"]), ("PASS", "merged", "confirmed"))
        self.assertEqual(success["invocation_count"], 5)
        self.remote.merge.assert_called_once_with(11, SECOND)
        self.assertFalse(self.prs[10]["merged"])
        self.assertEqual([c.args[0] for c in self.roles.invoke.call_args_list],
                         ["spec", "build", "spec", "build", "review"])
        _, review_id, reviewer_input, directory = self.roles.invoke.call_args.args
        self.assertEqual(set(reviewer_input), {"issue", "spec", "build", "head", "diff"})
        self.assertEqual(reviewer_input["spec"], "Synthetic spec")
        self.assertEqual(reviewer_input["build"], (directory / "build.md").read_text())
        record = json.loads((directory / "round-1" / "review.json").read_text())
        self.assertEqual((record["id"], record["head"], record["verdict"]), (review_id, SECOND, "PASS"))
        self.assertEqual(json.loads((directory / "job.json").read_text()), success)

    def test_no_retry_without_a_failed_check_and_explicit_authorization(self):
        with self.assertRaisesRegex(Blocked, "explicit retry"):
            self.run_attempt("success")
        with self.assertRaisesRegex(Blocked, "recorded first attempt"):
            self.run_attempt("success", True)
        self.remote.checks.return_value = []
        self.remote.checks.side_effect = None
        self.assertEqual(self.run_attempt()["result"], "UNKNOWN")
        with self.assertRaisesRegex(Blocked, "must have a failed check"):
            self.run_attempt("success", True)
        self.remote.merge.assert_not_called()

    def test_closed_issue_blocks_before_preflight_or_model(self):
        self.remote.issue.return_value["state"] = "closed"
        with self.assertRaisesRegex(Blocked, "not eligible"):
            self.run_attempt()
        self.roles.preflight.assert_not_called()
        self.remote.publish.assert_not_called()
        self.roles.invoke.assert_not_called()

    def test_unavailable_model_blocks_before_mutation(self):
        self.roles.preflight.side_effect = Blocked(f"{MODEL} is unavailable")
        with self.assertRaisesRegex(Blocked, "unavailable"):
            self.run_attempt()
        self.roles.invoke.assert_not_called()
        self.remote.publish.assert_not_called()

    def test_changed_pr_head_invalidates_review(self):
        self.run_attempt()
        invoke = self.roles.invoke.side_effect

        def move_head(role, *args):
            if role == "review":
                self.prs[11]["head"]["sha"] = "c" * 40
            return invoke(role, *args)

        self.roles.invoke.side_effect = move_head
        self.assertIn("stale", self.run_attempt("success", True)["blocker"])
        self.remote.merge.assert_not_called()

    def test_changed_base_blocks_merge_even_with_unchanged_head(self):
        self.run_attempt()

        def move_base():
            self.prs[11]["base"]["ref"] = "other"

        self.remote.require_merge_policy.side_effect = move_base
        self.assertIn("approved repository and base", self.run_attempt("success", True)["blocker"])
        self.remote.merge.assert_not_called()

    def test_failed_reviewer_stops_without_merge_and_counts_failed_start(self):
        self.run_attempt()
        invoke = self.roles.invoke.side_effect

        def denied(role, *args):
            if role == "review":
                raise Blocked("reviewer launch failed")
            return invoke(role, *args)

        self.roles.invoke.side_effect = denied
        job = self.run_attempt("success", True)
        self.assertIn("reviewer launch failed", job["blocker"])
        self.assertEqual((job["invocation_count"], job["invocations"][-1]["status"]), (5, "failed"))
        self.assertEqual(job["usage"], {"status": "partial", "nano_credits": 1800})
        self.remote.merge.assert_not_called()

    def test_failed_role_preserves_reported_usage(self):
        self.run_attempt()
        invoke = self.roles.invoke.side_effect

        def denied(role, *args):
            if role == "review":
                raise Blocked("reviewer launch failed", nano_credits=125)
            return invoke(role, *args)

        self.roles.invoke.side_effect = denied
        job = self.run_attempt("success", True)
        self.assertEqual(job["invocations"][-1]["nano_credits"], 125)
        self.assertEqual(job["usage"], {"status": "partial", "nano_credits": 1925})
        self.remote.merge.assert_not_called()

    def test_unconfirmed_merge_is_not_a_pass(self):
        self.run_attempt()
        self.remote.merge.side_effect = None
        job = self.run_attempt("success", True)
        self.assertEqual((job["result"], job["merge"]), ("UNKNOWN", "unconfirmed"))

    def test_usage_advisory_is_cumulative_and_does_not_stop_retry(self):
        output = io.StringIO()
        with patch("_proof.ALERT_AT", 3), contextlib.redirect_stdout(output):
            self.assertFalse(self.run_attempt()["usage_advisory"])
            retry = self.run_attempt("success", True)
        self.assertEqual(retry["result"], "PASS")
        self.assertTrue(retry["usage_advisory"])
        self.assertEqual(output.getvalue().count("Advisory: 3 factory invocations started"), 1)


class EvidenceTests(unittest.TestCase):
    def test_only_unique_matching_success_or_failure_counts(self):
        for bad in ([check(FIRST, "success")], [check(SECOND, "neutral")],
                    [check(SECOND, "skipped")], [check(SECOND, "success")] * 2,
                    [{**check(SECOND, "success"), "app": {"id": 99}}],
                    [{**check(SECOND, "success"), "status": "in_progress"}]):
            with self.subTest(bad=bad):
                self.assertEqual(check_status(bad, SECOND), "UNKNOWN")

    def test_usage_distinguishes_missing_partial_and_measured_zero(self):
        self.assertEqual(usage_summary([{"status": "failed"}]),
                         {"status": "unavailable", "nano_credits": None})
        self.assertEqual(usage_summary([{"status": "complete", "nano_credits": 0}]),
                         {"status": "complete", "nano_credits": 0})

    def test_usage_export_requires_matching_model_totals(self):
        source = {"currentModel": MODEL, "totalNanoAiu": 12,
                  "modelMetrics": {MODEL: {"totalNanoAiu": 12}}}
        self.assertEqual(reported_credits(source), 12)
        self.assertIsNone(reported_credits({**source, "totalNanoAiu": 0}))
        self.assertIsNone(reported_credits({**source, "modelMetrics": {MODEL: {}}}))

    def test_live_entry_does_not_initialize_adapters_without_gate_b(self):
        proc = subprocess.run([sys.executable, str(ROOT / "tests" / "live_validation.py"),
                               "--issue", "7", "--scenario", "failing-check"],
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("SKIP: Gate B is closed", proc.stdout)

    def test_role_argv_uses_exact_model_and_denies_widening(self):
        for role in ("spec", "build", "review"):
            with self.subTest(role=role):
                args = role_argv(role, "session-id", Path("usage.json"))
                self.assertIn(f"--model={MODEL}", args)
                self.assertIn("--usage-output-file=usage.json", args)
                self.assertIn("--available-tools=view", args)
                self.assertIn("--deny-tool=shell", args)
                self.assertIn("--allow-tool=read", args)
                self.assertNotIn("--deny-tool=read", args)
                self.assertIn("--deny-tool=read(.factory-credentials.env)", args)
                self.assertTrue(any("GH_TOKEN" in arg for arg in args if arg.startswith("--secret-env-vars=")))
                self.assertIn("--deny-tool=write", args)
                self.assertNotIn("--allow-all", args)
                self.assertNotIn("--resume", args)

    def test_reviewer_launch_uses_job_context_and_records_session_evidence(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            session = path / "sessions" / "synthetic-session"
            session.mkdir(parents=True)
            (session / "events.jsonl").write_text(json.dumps({
                "type": "assistant.message", "data": {"model": MODEL, "toolRequests": [{"name": "view"}]}
            }) + "\n" + json.dumps({"type": "tool.execution_start"}) + "\n")
            job = path / "job"
            job.mkdir()
            roles = CopilotRoles.__new__(CopilotRoles)
            roles.project = path
            roles.sessions = path / "sessions"
            roles.env = {}
            with patch("_proof_cli.acp_has_model", return_value=True) as catalog, \
                    patch("_proof_cli.command", return_value="PASS") as run:
                roles.preflight()
                result, usage = roles.invoke("review", "synthetic-session", {"build": "report"}, job)
            self.assertEqual((result, usage), ("PASS", None))
            catalog.assert_called_once_with(path, {})
            self.assertEqual(run.call_args.kwargs["cwd"], job.resolve())
            self.assertIn('"build": "report"', run.call_args.args[0][-1])
            self.assertEqual(run.call_args.args[0][0], "copilot")

    def test_failed_role_records_event_categories_and_usage_without_raw_data(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            session = path / "sessions" / "session"
            session.mkdir(parents=True)
            (session / "events.jsonl").write_text("\n".join(json.dumps(event) for event in [
                {"type": "assistant.message", "data": {"model": MODEL, "toolRequests": [
                    {"name": "sensitive-tool-name"}]}},
                {"type": "tool.execution_start", "data": {"secret": "synthetic-secret"}},
                {"type": "skill.invoked", "data": {"name": "sensitive-skill-name"}},
            ]) + "\n")
            roles = CopilotRoles.__new__(CopilotRoles)
            roles.sessions = path / "sessions"
            roles.env = {}

            def run(args, **kwargs):
                usage = next(arg.split("=", 1)[1] for arg in args
                             if arg.startswith("--usage-output-file="))
                Path(usage).write_text(json.dumps({
                    "currentModel": MODEL, "totalNanoAiu": 125,
                    "modelMetrics": {MODEL: {"totalNanoAiu": 125}},
                }))
                return "synthetic output"

            with patch("_proof_cli.command", side_effect=run):
                with self.assertRaises(Blocked) as caught:
                    roles.invoke("build", "session", {}, path)
            self.assertIn("skill invocation", str(caught.exception))
            self.assertNotIn("sensitive", str(caught.exception))
            self.assertNotIn("synthetic-secret", str(caught.exception))
            self.assertEqual(caught.exception.nano_credits, 125)
            self.assertEqual(json.loads((path / "usage-session.json").read_text())["totalNanoAiu"], 125)

    def test_build_accepts_read_only_tool_events(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            session = path / "sessions" / "session"
            session.mkdir(parents=True)
            (session / "events.jsonl").write_text("\n".join(json.dumps(event) for event in [
                {"type": "assistant.message", "data": {"model": MODEL, "toolRequests": [{"name": "view"}]}},
                {"type": "tool.execution_start"},
                {"type": "assistant.message", "data": {"model": MODEL}},
            ]) + "\n")
            roles = CopilotRoles.__new__(CopilotRoles)
            roles.sessions = path / "sessions"
            roles.env = {}
            with patch("_proof_cli.command", return_value="Synthetic greeting"):
                result, usage = roles.invoke("build", "session", {}, path)
            self.assertEqual((result, usage), ("Synthetic greeting", None))

    def test_failed_command_preserves_trustworthy_usage(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            roles = CopilotRoles.__new__(CopilotRoles)
            roles.env = {}

            def run(args, **kwargs):
                usage = next(arg.split("=", 1)[1] for arg in args
                             if arg.startswith("--usage-output-file="))
                Path(usage).write_text(json.dumps({
                    "currentModel": MODEL, "totalNanoAiu": 50,
                    "modelMetrics": {MODEL: {"totalNanoAiu": 50}},
                }))
                raise Blocked("synthetic launch failure")

            with patch("_proof_cli.command", side_effect=run):
                with self.assertRaises(Blocked) as caught:
                    roles.invoke("build", "session", {}, path)
            self.assertEqual(caught.exception.nano_credits, 50)

    def test_role_failure_reports_known_indicators_without_raw_output(self):
        error = "error: unexpected argument --session-id; secret synthetic-credential"
        result = Mock(returncode=1, stderr=error, stdout="other private output")
        with patch("_proof_cli.subprocess.run", return_value=result):
            with self.assertRaises(Blocked) as caught:
                command(["sandbox-exec", "-p"], diagnose=True)
        message = str(caught.exception)
        self.assertIn("exited 1", message)
        self.assertIn("unsupported CLI option", message)
        self.assertIn("option mentioned: --session-id", message)
        self.assertNotIn("synthetic-credential", message)
        self.assertNotIn("private output", message)

    def test_unrecognized_diagnostic_never_echoes_input(self):
        self.assertEqual(diagnostic_indicators("synthetic secret and arbitrary text"),
                         "no recognized error indicators")

    def test_acp_failure_reports_code_and_redacted_indicators(self):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, (json.dumps({"id": 1, "result": {}}) + "\n"
                            + json.dumps({"id": 2, "error": {"code": -32603,
                                         "message": "Permission denied; synthetic-secret"}}) + "\n").encode())
        os.close(write_fd)
        with os.fdopen(read_fd, "rb") as stdout:
            process = MagicMock(stdout=stdout, stdin=io.BytesIO())
            process.__enter__.return_value = process
            process.poll.return_value = 0
            with patch("_proof_cli.subprocess.Popen", return_value=process):
                with self.assertRaises(Blocked) as caught:
                    acp_has_model(Path("/synthetic"), {})
        self.assertIn("JSON-RPC code -32603", str(caught.exception))
        self.assertIn("permission denied", str(caught.exception))
        self.assertNotIn("synthetic-secret", str(caught.exception))

    def test_exact_head_is_sent_to_the_merge_endpoint(self):
        remote = GitHub.__new__(GitHub)
        remote.prefix = "repos/example/sandbox/"
        remote.api = Mock(return_value={"merged": True})
        remote.merge(11, SECOND)
        remote.api.assert_called_once_with("repos/example/sandbox/pulls/11/merge", "--method", "PUT",
                                          "-f", f"sha={SECOND}", "-f", "merge_method=merge")

    def test_real_git_fixture_push_does_not_change_the_check_logic(self):
        with tempfile.TemporaryDirectory() as work:
            origin = Path(work) / "origin"
            origin.mkdir()

            def git(*args, cwd=origin):
                return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                                      text=True, timeout=15).stdout

            git("init", "-qb", "main")
            (origin / "fixture").mkdir()
            (origin / "fixture" / "check-state.txt").write_text("pass\n")
            (origin / "fixture" / "check.sh").write_text('#!/bin/sh\n[ "$(cat fixture/check-state.txt)" = pass ]\n')
            git("add", "fixture")
            git("-c", "user.name=Proof Test", "-c", "user.email=proof@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "Synthetic baseline")
            baseline = git("rev-parse", "HEAD").strip()
            remote = GitHub.__new__(GitHub)
            remote.prefix = "repos/example/sandbox/"
            remote.require_merge_policy = Mock()
            remote.api = Mock(return_value={"number": 10})

            def local_git(*args, cwd):
                args = tuple(str(origin) if a.startswith("https://github.com/") else a for a in args)
                return git(*args, cwd=cwd)

            remote.git = local_git
            with patch("_proof_cli.BOOTSTRAP", baseline):
                _, fail_head, _ = remote.publish("proof-7-1", 7, "Synthetic output", fail=True)
                _, pass_head, _ = remote.publish("proof-7-2", 7, "Synthetic output", fail=False)
            self.assertNotEqual(fail_head, pass_head)
            for head, expected in ((fail_head, 1), (pass_head, 0)):
                git("checkout", "--detach", head)
                result = subprocess.run(["sh", "fixture/check.sh"], cwd=origin, timeout=10)
                self.assertEqual(result.returncode, expected)
                self.assertEqual(git("diff", baseline, head, "--", "fixture/check.sh"), "")

    @unittest.skipUnless(shutil.which("node"), "requires Node to check dashboard rendering")
    def test_dashboard_card_reports_the_actual_blocker_and_partial_usage(self):
        html = (ROOT / "factory" / "dashboard.html").read_text()
        js = html.split("<script>", 1)[1].split("document.addEventListener('click'", 1)[0]
        js += """
const job = {id: 'proof-7-1', pipeline: 'single-issue', stage: 'needs-human',
             title: 'Synthetic issue', issue: 7, pr: 10, started: new Date().toISOString(),
             gate: 'FAIL', merge: 'not attempted', blocker: '<blocked>',
             usage: {status: 'partial', nano_credits: 1200000000}}
const output = card(job, [])
for (const part of ['Check: FAIL', 'Merge: not attempted', '&lt;blocked&gt;', '(partial)']) {
  if (!output.includes(part)) process.exit(1)
}
if (output.includes('merge PR #10 to approve')) process.exit(1)
const nominated = {...job, pipeline: 'nominated', remote_gate: 'FAIL', merge: undefined,
                   candidate: {head: 'abc', publication: 'pr-started', merge: 'started'},
                   updated: '2026-01-01T00:00:00Z'}
const nominatedOutput = card(nominated, [])
for (const part of ['GitHub: FAIL', 'Head: abc', 'Publication: pr-started', 'Merge: started', 'Updated:']) {
  if (!nominatedOutput.includes(part)) process.exit(1)
}
for (const [publication, merge] of [['push-started', undefined], ['pr-started', undefined],
                                    ['confirmed', 'ready-started'], ['confirmed', 'started']]) {
  const pending = {...nominated, stage: 'build', candidate: {head: 'abc', publication, merge}}
  const rendered = card(pending, [])
  if (!rendered.includes('outcome unconfirmed') ||
      !rendered.includes('In progress or interrupted; do not retry.') ||
      rendered.includes('aria-label="running"')) process.exit(1)
}
const confirmed = card({...nominated, stage: 'build',
                        candidate: {head: 'abc', publication: 'confirmed'}}, [])
if (confirmed.includes('outcome unconfirmed') || !confirmed.includes('aria-label="running"')) process.exit(1)
for (const candidate of [{head: 'abc', publication: []},
                         {head: 'abc', publication: 'confirmed', merge: 'unexpected'}]) {
  const rendered = card({...nominated, stage: 'build', candidate}, [])
  if (!rendered.includes('outcome unconfirmed') || rendered.includes('aria-label="running"')) process.exit(1)
}
"""
        result = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "requires Node to check dashboard rendering")
    def test_dashboard_distinguishes_held_accepted_and_cancelled_intake(self):
        html = (ROOT / "factory" / "dashboard.html").read_text()
        js = html.split("<script>", 1)[1].split("document.addEventListener('click'", 1)[0]
        js += """
const id = '001-intake'
const action = 'a'.repeat(32)
const intent = {status: 'pending', identity: {job: id, issue: 30, action}}
const entry = '.intake-intent-' + action + '.json'
const job = {id, issue: 30, title: 'Fixture', stage: 'accepted',
             admission: {identity: intent.identity, effect: 'not-started'}}
const elements = {board: {}, banner: {}, totals: {}}
let visible = false
globalThis.document = {getElementById: (id) => elements[id]}
globalThis.DOMParser = class {
  parseFromString() {
    const links = visible ? [entry, id + '/'] : [entry]
    return {querySelectorAll: () => links.map((href) => ({getAttribute: () => href}))}
  }
}
globalThis.fetch = async (url) => {
  const body = url === 'jobs/' ? '' : url === 'jobs/' + entry ? JSON.stringify(intent)
    : url === 'jobs/' + id + '/job.json' && visible ? JSON.stringify(job) : undefined
  return {ok: body !== undefined, status: 404, text: async () => body}
}
async function board(flag, slots) {
  jobs = await loadJobs()
  await render()
  if (jobs.length !== 1 || !elements.board.innerHTML.includes(flag) ||
      elements.board.innerHTML.includes('aria-label="running"') ||
      !elements.totals.textContent.startsWith(slots + ' holding slots')) {
    throw new Error('Incorrect intake card or capacity: ' + flag)
  }
}
;(async () => {
  await board('outcome unconfirmed', 1)
  visible = true
  await board('outcome unconfirmed', 1)
  intent.status = 'published'
  await board('accepted by maintainer', 1)
  job.admission.effect = 'started'
  await board('outcome unconfirmed', 1)
  job.stage = 'cancelled'
  job.admission.effect = 'cancelled'
  await board('outcome unconfirmed', 1)
  intent.status = 'cancelled'
  await board('cancelled before later work', 0)
})().catch((err) => { console.error(err); process.exitCode = 1 })
"""
        result = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "requires Node to check dashboard rendering")
    def test_nominated_dashboard_uses_only_current_head_gate_report(self):
        html = (ROOT / "factory" / "dashboard.html").read_text()
        js = html.split("<script>", 1)[1].split("document.addEventListener('click'", 1)[0]
        js += """
const job = {id: '001-test', pipeline: 'nominated', stage: 'needs-human', round: 1,
             title: 'Test', issue: 7, started: new Date().toISOString(),
             candidate: {head: 'abc', publication: 'confirmed'}, gate: null,
             remote_gate: 'FAIL', agents: {reviewers: {}}}
let report = ''
globalThis.fetch = async () => ({ok: report !== null, status: 404, text: async () => report})
;(async () => {
  for (const [contents, expected] of [
    ['GATE: PASS\\nCOMMIT: abc\\n\\n', 'PASS'],
    ['GATE: FAIL\\nCOMMIT: abc\\n\\n', 'FAIL'],
    ['GATE: PASS\\nCOMMIT: other\\n\\n', 'stale'],
    ['GATE: PASS\\nCOMMIT: abc\\nCOMMIT: other\\n\\n', 'stale'],
    ['GATE: PASS\\n\\nCOMMIT: abc\\n', 'unverified'],
    ['unexpected\\n', 'invalid'],
    [null, 'pending'],
  ]) {
    report = contents
    const verdicts = await roundVerdicts(job, 1)
    if (verdicts.gate !== expected || !card(job, [], verdicts.gate).includes('Check: ' + expected)) {
      throw new Error('Expected ' + expected + ', got ' + verdicts.gate)
    }
  }
})().catch((err) => { console.error(err); process.exitCode = 1 })
"""
        result = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "requires Node to check dashboard directory links")
    def test_dashboard_ignores_parent_and_non_child_links(self):
        html = (ROOT / "factory" / "dashboard.html").read_text()
        js = html.split("<script>", 1)[1].split("document.addEventListener('click'", 1)[0]
        js += """
const pages = new Map([
  ['jobs/', '<a href="../">parent</a><a href="001-good/">job</a><a href="%2e%2e/">encoded parent</a>'],
  ['jobs/001-good/job.json', JSON.stringify({id: '001-good', stage: 'build'})],
  ['jobs/001-good/', '<a href="../">parent</a><a href="issue.md">issue</a><a href="round-1/">round</a><a href="../outside.md">outside</a>'],
  ['jobs/001-good/round-1/', '<a href="../">parent</a><a href="checks.md">checks</a><a href="../../outside.md">outside</a>'],
])
const requests = []
globalThis.DOMParser = class {
  parseFromString(html) {
    const links = [...html.matchAll(/<a\\s+href="([^"]+)"/g)]
      .map(([, href]) => ({getAttribute: (name) => name === 'href' ? href : null}))
    return {querySelectorAll: () => links}
  }
}
globalThis.fetch = async (url) => {
  requests.push(url)
  const body = pages.get(url)
  return body === undefined
    ? {ok: false, status: 404, text: async () => ''}
    : {ok: true, status: 200, text: async () => body}
}
;(async () => {
  const jobs = await loadJobs()
  if (jobs.length !== 1 || jobs[0].id !== '001-good') throw new Error('invalid job links were not ignored')
  const files = await listFiles('jobs/001-good/')
  if (files.sort().join(',') !== 'issue.md,round-1/checks.md') {
    throw new Error('unexpected drawer files: ' + files.join(','))
  }
  if (requests.some((url) => url.includes('..') || url.includes('outside'))) {
    throw new Error('dashboard requested a parent or outside path')
  }
})().catch((err) => { console.error(err); process.exitCode = 1 })
"""
        result = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_runner_token_is_not_passed_into_model_environment(self):
        remote = Mock()
        remote.api.return_value = {"login": "jasonpanggit"}
        with patch.dict("os.environ", {"FACTORY_COPILOT_TOKEN": "synthetic-model",
                                       "GH_TOKEN": "synthetic-runner",
                                       "GITHUB_TOKEN": "synthetic-other"}, clear=True):
            roles = CopilotRoles(ROOT, remote)
        self.assertNotIn("GH_TOKEN", roles.env)
        self.assertNotIn("GITHUB_TOKEN", roles.env)
        self.assertNotIn("FACTORY_COPILOT_TOKEN", roles.env)
        self.assertEqual(roles.env["COPILOT_GITHUB_TOKEN"], "synthetic-model")

    def test_owner_only_credentials_file_supplies_separate_role_token(self):
        with tempfile.TemporaryDirectory() as work:
            project = Path(work)
            credential = project / ".factory-credentials.env"
            credential.write_text('# synthetic\nFACTORY_COPILOT_TOKEN="synthetic-model"\n')
            credential.chmod(0o600)
            remote = Mock()
            remote.api.return_value = {"login": "jasonpanggit"}
            with patch.dict("os.environ", {"GH_TOKEN": "synthetic-runner"}, clear=True):
                roles = CopilotRoles(project, remote)
            self.assertEqual(roles.env["COPILOT_GITHUB_TOKEN"], "synthetic-model")
            self.assertNotIn("GH_TOKEN", roles.env)
            self.assertNotIn("FACTORY_COPILOT_TOKEN", roles.env)
            identity_env = remote.api.call_args.kwargs["env"]
            self.assertEqual(identity_env["GH_TOKEN"], "synthetic-model")

    def test_environment_credential_takes_precedence(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(
                "os.environ", {"FACTORY_COPILOT_TOKEN": "synthetic-env"}, clear=True):
            self.assertEqual(copilot_credential(Path(work)), "synthetic-env")

    def test_credentials_file_rejects_unsafe_or_invalid_input(self):
        with tempfile.TemporaryDirectory() as work, patch.dict("os.environ", {}, clear=True):
            project = Path(work)
            credential = project / ".factory-credentials.env"
            credential.write_text("FACTORY_COPILOT_TOKEN=synthetic-model\n")
            credential.chmod(0o644)
            with self.assertRaisesRegex(Blocked, "owner-only"):
                copilot_credential(project)
            credential.chmod(0o600)
            for content in ("FACTORY_COPILOT_TOKEN=\n",
                            "FACTORY_COPILOT_TOKEN=$(invalid)\n",
                            "FACTORY_COPILOT_TOKEN=a\nFACTORY_COPILOT_TOKEN=b\n",
                            "OTHER=value\n"):
                with self.subTest(content=content):
                    credential.write_text(content)
                    with self.assertRaises(Blocked):
                        copilot_credential(project)
            credential.unlink()
            target = project / "target"
            target.write_text("FACTORY_COPILOT_TOKEN=synthetic-model\n")
            target.chmod(0o600)
            credential.symlink_to(target)
            with self.assertRaisesRegex(Blocked, "cannot be safely read"):
                copilot_credential(project)

    def test_file_credential_may_match_runner_token(self):
        with tempfile.TemporaryDirectory() as work:
            project = Path(work)
            credential = project / ".factory-credentials.env"
            credential.write_text("FACTORY_COPILOT_TOKEN=synthetic-runner\n")
            credential.chmod(0o600)
            remote = Mock()
            remote.api.return_value = {"login": "jasonpanggit"}
            with patch.dict("os.environ", {"GH_TOKEN": "synthetic-runner"}, clear=True):
                roles = CopilotRoles(project, remote)
            self.assertEqual(roles.env["COPILOT_GITHUB_TOKEN"], "synthetic-runner")

    def test_normal_copilot_environment_without_dedicated_credential(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(
                "os.environ", {"GH_TOKEN": "synthetic-runner"}, clear=True):
            remote = Mock()
            roles = CopilotRoles(Path(work), remote)
        self.assertEqual(roles.env["GH_TOKEN"], "synthetic-runner")
        remote.api.assert_not_called()
