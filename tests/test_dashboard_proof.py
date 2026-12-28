"""Offline browser and publication tests using disposable local evidence."""

import copy
import hashlib
import http.client
import json
import sys
import tempfile
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _dashboard_proof import (LOCAL_RISK_NOTICE, _route_bytes, _safe_job, capture_ui_snapshot,
                              dashboard_asset, find_browser, observe_checkpoint, serve_snapshot)
from _proof import evidence_digest
from _validation_report import (PARKED, expected_cards, persist_screenshot, refresh_report,
                                render_report, report_status, rollup_verdict, verdicts)
from _validation_state import ORDINARY, begin, finish, new_run, propose, read_run, save_run


class DashboardProofTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        self.checkout = folder / "checkout"
        self.state = folder / "run.json"
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42})
        self.first_job = self.attempt(first=True)
        self.first = self.checkpoint("first")
        save_run(self.state, self.run)

    def attempt(self, *, first):
        case = "failing-check" if first else "success"
        job = "001-first" if first else "002-retry"
        head, pr, gate = ("a" * 40, 10, "FAIL") if first else ("b" * 40, 11, "PASS")
        repo = self.run["repository"]
        source = {
            "id": job, "pipeline": "nominated", "issue": 7, "pr": pr, "round": 1,
            "issue_url": f"https://github.com/{repo}/issues/7",
            "pr_url": f"https://github.com/{repo}/pull/{pr}",
            "stage": "needs-human" if first else "merged", "remote_gate": gate,
            "candidate": {"head": head, "publication": "confirmed"},
            "started": "2026-01-01T00:00:00Z", "title": "private-injected-title",
            "worktree": "/never/serve/private-disk-path",
        }
        verified = {"local_gate": "PASS"}
        if first:
            source["blocker"] = PARKED
        else:
            source["candidate"]["merge"] = "confirmed"
            source["reviews"] = {"code": "PASS"}
            verified.update(review="PASS", decision="APPROVE", merge="confirmed",
                            first_unchanged=self.run["scenarios"]["failing-check"]["evidence"])
        self.run["scenarios"][case].update(
            result="PASS", job=job, verified=verified,
            evidence={"job": job, "pr": pr, "head": head, "base": "c" * 40,
                      "remote_check": gate, "pr_state": "OPEN" if first else "MERGED",
                      "check": self.run["check"]})
        job_folder = self.checkout / "factory" / "jobs" / job
        round_folder = job_folder / "round-1"
        round_folder.mkdir(parents=True)
        (job_folder / "job.json").write_text(json.dumps(source))
        (round_folder / "checks.md").write_text(
            f"GATE: PASS\nCOMMIT: {head}\n\nprivate-check-log\n")
        if not first:
            (round_folder / "review-code.md").write_text(
                f"VERDICT: PASS\nCOMMIT: {head}\n\nprivate-review-log\n")
        return job_folder

    def confirm(self, case, operation, context):
        self.run["scenario"] = case
        pending = propose(self.run, operation, case, context)
        begin(self.run, {"approved": True, "action_id": pending["id"], "digest": pending["digest"]},
              context)
        finish(self.run, "confirmed")
        return pending

    def checkpoint(self, which):
        case, operation = (("failing-check", "verify-failure") if which == "first"
                           else ("success", "verify-success"))
        pending = self.confirm(case, operation, {})
        record = {"checkpoint": which, "action_id": pending["id"], "run_id": self.run["id"],
                  "sequence": len(self.run["history"]), "state": "attempting",
                  "observation_attempts": 1, "expected": expected_cards(self.run, which),
                  "ui_snapshot": capture_ui_snapshot(self.checkout, self.run, which),
                  "dashboard_digest": hashlib.sha256(dashboard_asset()).hexdigest()}
        self.run["presentation"]["checkpoints"][which] = record
        return record

    def require_browser(self):
        if not find_browser():
            self.skipTest("no supported local Chromium executable")

    def test_maintainer_intake_presentation_keeps_cancellation_receipt_private(self):
        source = {"id": "001-accepted", "pipeline": "nominated", "stage": "cancelled",
                  "intake": {"source": "maintainer", "reference": "private-reference"},
                  "admission": {"effect": "cancelled", "reason": "private-reason"}}
        safe = _safe_job(source, self.run, source["id"])
        self.assertEqual(safe["stage"], "cancelled")
        self.assertEqual(safe["intake"], {"source": "maintainer"})
        self.assertEqual(safe["admission"], {"effect": "cancelled"})
        run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                      {"name": "required", "app_id": 42}, mode=ORDINARY)
        run["status"] = "CANCELLED"
        run["presentation"]["blocker_code"] = "intake-cancelled"
        run["scenarios"][ORDINARY]["observed"] = {
            "intake": {"source": "maintainer", "state": "cancelled", "recovery": "published"}}
        report = render_report(run)
        self.assertIn("Operation status: **CANCELLED**", report)
        self.assertIn("maintainer acceptance at nomination (no model intake)", report)
        self.assertIn("published; no replay", report)

    def record_result(self, run, record, result):
        png = result.pop("png", None)
        if png is not None:
            record["screenshot"] = persist_screenshot(self.state, run, record, png)
            self.assertEqual(record["screenshot"],
                             f"{record['checkpoint']}-{record['action_id']}-1.png")
            with self.assertRaises(FileExistsError):
                persist_screenshot(self.state, run, record, png)
        else:
            self.assertEqual(result["warning"], "screenshot-unavailable")
        record.update(result, state="recorded")
        save_run(self.state, run)

    def test_real_browser_first_checkpoint(self):
        self.require_browser()
        run = read_run(self.state)
        first = run["presentation"]["checkpoints"]["first"]
        refresh_report(self.state, run)
        self.assertEqual(report_status(self.state, run)[0], "current")
        result = observe_checkpoint(run, first)
        self.assertEqual(result["result"], "PASS", {k: v for k, v in result.items() if k != "png"})
        self.assertEqual(result["observed"], {"report": True, "cards": first["expected"]})
        self.record_result(run, first, result)
        self.assertEqual(verdicts(read_run(self.state)),
                         ({"first": "PASS", "final": "UNKNOWN"}, "UNKNOWN", "UNKNOWN"))

    def retry_fixture(self, first_result):
        self.record_result(self.run, self.first, first_result)
        self.confirm("success", "retry", {"first_checkpoint": {"digest": evidence_digest(self.first)}})
        return self.attempt(first=False)

    def test_real_browser_final_checkpoint(self):
        self.require_browser()
        first = observe_checkpoint(self.run, self.first)
        self.assertEqual(first["result"], "PASS", first.get("reason"))
        self.retry_fixture(first)
        final = self.checkpoint("final")
        self.assertEqual(len(final["expected"]), 2)
        result = observe_checkpoint(self.run, final)
        self.assertEqual(result["result"], "PASS",
                         {key: value for key, value in result.items() if key != "png"})
        self.record_result(self.run, final, result)
        run = read_run(self.state)
        self.assertEqual(verdicts(run), ({"first": "PASS", "final": "PASS"}, "PASS", "PASS"))
        self.assertIn("First PR rechecked: still open and unmerged", render_report(run))
        self.assertIn("review: PASS; decision: APPROVE; merge: confirmed", render_report(run))
        run["presentation"]["checkpoints"]["first"]["reason"] = "changed after retry"
        self.assertEqual(verdicts(run), ({"first": "UNKNOWN", "final": "UNKNOWN"}, "UNKNOWN", "UNKNOWN"))

    def test_scoped_run_renders_both_bound_attempts(self):
        self.require_browser()
        self.run["version"] = 3
        first = observe_checkpoint(self.run, self.first)
        self.assertEqual(first["result"], "PASS", first.get("reason"))
        self.retry_fixture(first)
        final = self.checkpoint("final")
        result = observe_checkpoint(self.run, final)
        self.assertEqual(result["result"], "PASS", result.get("reason"))
        self.record_result(self.run, final, result)
        self.assertEqual(verdicts(read_run(self.state)), (
            {"first": "PASS", "final": "PASS"}, "PASS", "PASS"))

    def test_ordinary_checkpoint_renders_only_its_exact_outcome(self):
        self.require_browser()
        self.attempt(first=False)
        proof = self.run["scenarios"]["success"]
        proof["evidence"]["issue_state"] = "CLOSED"
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42}, mode=ORDINARY)
        self.run.update(version=3, grant={"digest": "a" * 64})
        self.run["scenarios"][ORDINARY] = proof
        pending = self.confirm(ORDINARY, "verify-ordinary", {})
        final = {"checkpoint": "final", "action_id": pending["id"], "run_id": self.run["id"],
                 "sequence": len(self.run["history"]), "state": "attempting", "observation_attempts": 1,
                 "expected": expected_cards(self.run, "final"),
                 "ui_snapshot": capture_ui_snapshot(self.checkout, self.run, "final"),
                 "dashboard_digest": hashlib.sha256(dashboard_asset()).hexdigest()}
        self.run["presentation"]["checkpoints"]["final"] = final
        result = observe_checkpoint(self.run, final)
        self.assertEqual(result["result"], "PASS", result.get("reason"))
        cards = result["observed"]["cards"]
        self.assertEqual(len(cards), 1)
        self.assertEqual((cards[0]["job"], cards[0]["issue_state"]), ("002-retry", "CLOSED"))
        self.record_result(self.run, final, result)
        self.assertEqual(verdicts(read_run(self.state)), ({"final": "PASS"}, "PASS", "PASS"))
        self.run["grant"]["hook_mode"] = "local-risk"
        self.assertEqual(verdicts(self.run)[-1], "UNKNOWN")
        result = observe_checkpoint(self.run, final)
        self.assertEqual(result["result"], "PASS", result.get("reason"))
        final["observed"] = result["observed"]
        self.assertEqual(verdicts(self.run)[-1], "PASS")
        final["observed"]["cards"][0]["issue_state"] = "OPEN"
        self.assertEqual(verdicts(self.run), ({"final": "UNKNOWN"}, "UNKNOWN", "UNKNOWN"))

    def test_local_risk_notice_is_rendered_and_required_for_checkpoint(self):
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42}, mode=ORDINARY)
        self.run.update(version=3, grant={"hook_mode": "local-risk"})
        routes, _ = _route_bytes(self.run, None)
        self.assertIn(LOCAL_RISK_NOTICE.encode(), routes["dashboard.html"][1])
        self.run["grant"] = {}
        routes, _ = _route_bytes(self.run, None)
        self.assertNotIn(LOCAL_RISK_NOTICE.encode(), routes["dashboard.html"][1])

        self.run["grant"]["hook_mode"] = "local-risk"
        dom = {"run": self.run["id"], "checkpoint": "first", "report": True,
               "cards": self.first["expected"]}
        with patch("_dashboard_proof.find_browser", return_value="/fixture/browser"), \
             patch("_dashboard_proof._input_complete", return_value=True), \
             patch("_dashboard_proof.serve_snapshot",
                   return_value=nullcontext(("http://fixture/dashboard.html", set()))), \
             patch("_dashboard_proof._chromium", return_value=nullcontext((None, None))), \
             patch("_dashboard_proof._DevTools") as devtools, \
             patch("_dashboard_proof._observe", return_value=("session", dom)):
            devtools.return_value.call.side_effect = OSError("screenshot unavailable")
            self.assertEqual(observe_checkpoint(self.run, self.first)["result"], "FAIL")
            dom["localRisk"] = LOCAL_RISK_NOTICE
            self.assertEqual(observe_checkpoint(self.run, self.first)["result"], "PASS")

    def test_accepted_hooks_notice_is_rendered(self):
        self.run = new_run("example/sandbox", "operator", 7, "gpt-6-luna", "main",
                           {"name": "required", "app_id": 42}, mode=ORDINARY)
        self.run.update(version=3, grant={"hook_mode": "accepted-hooks"})
        routes, _ = _route_bytes(self.run, None)
        self.assertIn(LOCAL_RISK_NOTICE.encode(), routes["dashboard.html"][1])

    def test_real_browser_contradictory_dom(self):
        self.require_browser()
        retry = self.retry_fixture({"result": "UNKNOWN", "warning": "screenshot-unavailable"})
        path = retry / "job.json"
        job = json.loads(path.read_text())
        job.update(pr=12, pr_url=f"https://github.com/{self.run['repository']}/pull/12")
        path.write_text(json.dumps(job))
        final = self.checkpoint("final")
        result = observe_checkpoint(self.run, final)
        self.assertEqual(result["result"], "FAIL", result.get("reason"))
        self.assertEqual(final["expected"][1]["pr"], 11)
        self.assertEqual(result["observed"]["cards"][1]["pr"], 12)
        self.record_result(self.run, final, result)
        self.assertEqual(verdicts(read_run(self.state)),
                         ({"first": "UNKNOWN", "final": "FAIL"}, "FAIL", "FAIL"))

    def test_absent_browser_and_stale_inputs_cannot_pass(self):
        with patch("_dashboard_proof.find_browser", return_value=None):
            self.assertEqual(observe_checkpoint(self.run, self.first),
                             {"result": "UNKNOWN", "reason": "browser-unavailable"})
        record = copy.deepcopy(self.first)
        record["ui_snapshot"]["jobs"]["001-first"]["checks.md"] = (
            f"GATE: PASS\nCOMMIT: {'f' * 40}\n")
        with patch("_dashboard_proof.find_browser", return_value="/fixture/browser"), \
             patch("_dashboard_proof._chromium") as browser:
            result = observe_checkpoint(self.run, record)
        self.assertEqual(result, {"result": "UNKNOWN", "reason": "dashboard-input-unavailable"})
        browser.assert_not_called()

    def test_screenshot_error_leaves_confirmed_dom_pass(self):
        dom = {"run": self.run["id"], "checkpoint": "first", "report": True,
               "cards": self.first["expected"]}
        cdp = Mock()
        cdp.call.side_effect = OSError("screenshot transport closed")
        with patch("_dashboard_proof.find_browser", return_value="/fixture/browser"), \
             patch("_dashboard_proof._chromium", return_value=nullcontext((None, None))), \
             patch("_dashboard_proof._DevTools", return_value=cdp), \
             patch("_dashboard_proof._observe", return_value=("session", dom)):
            result = observe_checkpoint(self.run, self.first)
        self.assertEqual(result["result"], "PASS")
        self.assertEqual(result["warning"], "screenshot-unavailable")
        self.assertNotIn("png", result)

    def test_known_scenario_fail_and_skip_outrank_missing_browser_evidence(self):
        self.run["scenarios"]["success"]["result"] = "SKIP"
        self.assertEqual(verdicts(self.run)[-1], "SKIP")
        self.run["scenarios"]["failing-check"]["result"] = "FAIL"
        self.assertEqual(verdicts(self.run)[-1], "FAIL")
        self.assertEqual(rollup_verdict("UNKNOWN", "PASS"), "UNKNOWN")

    @staticmethod
    def request(url, path=None, **headers):
        parts = urlsplit(url)
        with closing(http.client.HTTPConnection(parts.hostname, parts.port, timeout=2)) as connection:
            connection.request("GET", path or parts.path, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()

    def test_snapshot_only_serves_redacted_registered_routes(self):
        with serve_snapshot(self.run, self.first) as (url, _):
            prefix = urlsplit(url).path.rsplit("/", 1)[0]
            self.assertEqual(self.request(url)[0], 200)
            status, report = self.request(url, f"{prefix}/report.md")
            self.assertEqual(status, 200)
            self.assertEqual(report, render_report(self.run).encode())
            status, job = self.request(url, f"{prefix}/jobs/001-first/job.json")
            self.assertEqual(status, 200)
            self.assertNotIn(b"private", job)
            status, report = self.request(url, f"{prefix}/jobs/001-first/round-1/checks.md")
            self.assertEqual(status, 200)
            self.assertNotIn(b"private", report)
            for path in ("/run.json", f"{prefix}/jobs/", f"{prefix}/../run.json",
                         f"{prefix}/%2e%2e/run.json", f"{prefix}/report.md?x=1", url):
                with self.subTest(path=path):
                    self.assertEqual(self.request(url, path)[0], 404)
            self.assertEqual(self.request(url, Host="other.example")[0], 404)
            self.assertEqual(self.request(url, Origin="https://other.example")[0], 404)

    def test_capture_rejects_symlink_inputs_and_removes_untrusted_links(self):
        file = self.first_job / "job.json"
        data = json.loads(file.read_text())
        data["pr_url"] = "javascript:alert(1)"
        file.write_text(json.dumps(data))
        actual = capture_ui_snapshot(self.checkout, self.run, "first")
        self.assertNotIn("pr_url", actual["jobs"]["001-first"]["job"])
        target = file.with_name("other.json")
        file.rename(target)
        file.symlink_to(target)
        with self.assertRaises(OSError):
            capture_ui_snapshot(self.checkout, self.run, "first")

    def test_report_is_current_only_when_derived_from_same_snapshot(self):
        self.run["blocker"] = "untrusted diagnostics and secrets"
        self.run["pending"] = {"operation": "retry", "context": {"secret": "do not serve"}}
        file = refresh_report(self.state, self.run)
        self.assertEqual(file.stat().st_mode & 0o077, 0)
        text = file.read_text()
        self.assertNotIn("secret", text)
        self.assertIn("Operation status: **PAUSED**", text)
        self.assertIn("Intentional failing check: PASS", text)
        self.assertIn("`required` (app `42`): FAIL", text)
        self.assertIn("`" + "a" * 40 + "`", text)
        self.assertEqual(report_status(self.state, self.run), ("current", str(file)))
        self.run["presentation"]["usage"] = {"status": "complete", "nano_credits": 0,
                                             "invocation_count": 0,
                                             "invocation_count_status": "complete"}
        self.assertEqual(report_status(self.state, self.run), ("stale", None))
        self.assertIn("0 (complete)", render_report(self.run))
        file.unlink()
        self.assertEqual(report_status(self.state, self.run), ("missing", None))


if __name__ == "__main__":
    unittest.main()
