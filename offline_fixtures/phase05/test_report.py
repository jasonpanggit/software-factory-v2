"""Bounded tests for assertion-backed Phase 05 fixture reports."""

import contextlib
import hashlib
import io
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _report
from _controller import FixtureController
from test_tracer import (
    ACTOR_ID,
    admitted_job,
    bound_permission,
    create_store,
    event,
)


EXPECTED_NAMES = (
    "Nomination provenance",
    "Deduplication",
    "Edited-request invalidation",
    "Deleted-request invalidation",
    "PR-comment rejection",
    "Permission denial",
    "Permission uncertainty",
    "Fresh nomination after terminal completion",
    "Pause on permission loss",
    "Fresh authorized resume",
    "UNKNOWN outcome",
    "Unbound effect permission",
    "Bounded retry",
    "Unique attempt identities",
    "Late-write quarantine",
    "Controller contention",
    "Stale revisions",
    "State genesis",
    "State divergence",
    "CAS-only handoff refusal",
    "Ambiguous-effect replay refusal",
    "Timeout and heartbeat takeover refusal",
    "Job-failure isolation",
    "Shared-authority pause",
    "Wake-up-only reconciliation",
    "Stale-head evidence",
    "Successful-empty",
    "Stale source",
    "Unavailable source",
    "Active-job liveness",
    "Five-minute heartbeat and source boundary",
    "Last-known stage",
    "v0.1 regression isolation",
)
EXPECTED_DEFERRED_ROW = {
    "name": EXPECTED_NAMES[-1],
    "verdict": "UNKNOWN",
    "reason": "LEGACY_SCOPE_UNCONFIRMED",
}


def _verified_payload(stdout, stderr, status):
    def unique_object(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate report key")
        return result

    if stderr or len(stdout.splitlines()) != 1:
        return None
    try:
        payload = json.loads(stdout, object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        return None
    return payload if _report.validate_report(payload, returncode=status) else None


def _run_inner(assertion):
    return _report.run_case(unittest.FunctionTestCase(assertion))


class ReportContractTests(unittest.TestCase):
    class _Canary(unittest.TestCase):
        runs = 0

        def test_once(self):
            type(self).runs += 1

        def test_unknown(self):
            raise _report.EvidenceUnknown("EVIDENCE_UNKNOWN")

        def test_unknown_subtest(self):
            with self.subTest():
                self.test_unknown()

        def test_failure(self):
            self.fail("SENTINEL_ASSERTION")

        def test_error(self):
            raise RuntimeError("SENTINEL_ERROR")

        def test_skip(self):
            self.skipTest("SENTINEL_SKIP")

    def _assert_report_outcome(self, selector, verdict, reason):
        payload, status = _report.build_report((("canary", (selector,)),), ("canary",))
        self.assertEqual(payload["scenarios"], [{
            "name": "canary", "verdict": verdict, "reason": reason,
        }])
        self.assertEqual(status, 1)

    def test_typed_unknown_is_nonzero(self):
        for method in ("test_unknown", "test_unknown_subtest"):
            with self.subTest(method=method):
                selector = self._Canary(method).id()
                result = _report.run_case(_report.resolve_selector(selector))
                self.assertEqual(result.verdict(), "UNKNOWN")
                self.assertEqual(result.reason(), "EVIDENCE_UNKNOWN")
                self.assertFalse(result.errors or result.failures or result.skipped)
                self._assert_report_outcome(selector, "UNKNOWN", "EVIDENCE_UNKNOWN")

    def test_wrong_policy_result_is_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            source = event()
            admitted = admitted_job(store, source)
            calls = []
            controller = FixtureController(store, "LOCAL", calls.append)
            permission = bound_permission(source, admitted.job_id)
            denied = controller.dispatch_effect(
                admitted.job_id, source, {**permission, "allowlisted": False}, {ACTOR_ID},
            )
            self.assertEqual(denied["verdict"], "PAUSED")
            self.assertEqual(calls, [])

        with tempfile.TemporaryDirectory() as directory:
            store = create_store(directory)
            admitted = admitted_job(store, source)
            calls = []
            controller = FixtureController(store, "LOCAL", calls.append)

            def wrong_expectation():
                observed = controller.dispatch_effect(
                    admitted.job_id, source, bound_permission(source, admitted.job_id), {ACTOR_ID},
                )
                self.assertEqual(observed["verdict"], "REFUSED")

            case = unittest.FunctionTestCase(wrong_expectation)
            with patch.object(_report, "resolve_selector", return_value=case):
                self._assert_report_outcome(case.id(), "FAIL", "ASSERTION_FAILED")
            self.assertEqual(len(calls), 1)

    def test_failures_errors_and_subtests(self):
        def failure():
            self.fail("SENTINEL_ASSERTION")

        def error():
            raise RuntimeError("SENTINEL_ERROR")

        class Inner(unittest.TestCase):
            def runTest(self):
                with self.subTest():
                    raise _report.EvidenceUnknown("EVIDENCE_UNKNOWN")
                with self.subTest():
                    failure()

        for result, reason in (
            (_run_inner(failure), "ASSERTION_FAILED"),
            (_report.run_case(Inner()), "ASSERTION_FAILED"),
            (_run_inner(error), "TEST_ERROR"),
        ):
            self.assertEqual((result.verdict(), result.reason()), ("FAIL", reason))
            self.assertEqual([message for _, message in result.failures + result.errors], [reason])
        self._assert_report_outcome(self._Canary("test_failure").id(), "FAIL", "ASSERTION_FAILED")
        self._assert_report_outcome(self._Canary("test_error").id(), "FAIL", "TEST_ERROR")

    def test_skip_and_missing_counts(self):
        def skip():
            self.skipTest("SENTINEL_SKIP")

        result = _run_inner(skip)
        self.assertEqual((result.verdict(), result.reason()), ("SKIP", "EXPLICIT_SKIP"))
        self.assertEqual([message for _, message in result.skipped], ["EXPLICIT_SKIP"])
        case = self._Canary("test_once")
        for include_start in (False, True):
            incomplete = _report.FixtureResult((case.id(),))
            if include_start:
                incomplete.startTest(case)
                incomplete.addSuccess(case)
            self.assertEqual(incomplete.reason(), "INVENTORY_INVALID")
        self._assert_report_outcome(self._Canary("test_skip").id(), "SKIP", "EXPLICIT_SKIP")
        self._assert_report_outcome(
            f"{__name__}.MissingCase.test_missing", "UNKNOWN", "INVENTORY_INVALID",
        )

    def test_phase05_legacy_unknown_never_launches(self):
        with patch.object(subprocess, "Popen") as launch, patch.object(
            _report, "resolve_selector"
        ) as resolve:
            for supplied in (None, (), ({"approved": True},), ("test_isolation.test_legacy",)):
                self.assertEqual(_report._row_for_case(EXPECTED_NAMES[-1], supplied),
                                 EXPECTED_DEFERRED_ROW)
            launch.assert_not_called()
            resolve.assert_not_called()

    def test_progress_without_footer_is_unknown(self):
        progress = "test_placeholder (fixture.Placeholder.test_placeholder) ... ok\n"
        self.assertIsNone(_verified_payload(progress, "", 0))
        self.assertIsNone(_verified_payload("", progress, 0))

    def test_inventory_executes_named_selectors(self):
        self.assertEqual(_report.SCENARIO_NAMES, EXPECTED_NAMES)
        digest = hashlib.sha256(
            b"phase05-scenario-names-v1\0" + b"\n".join(name.encode() for name in EXPECTED_NAMES)
        ).hexdigest()
        self.assertEqual(digest, "2612598b66e2d41fd21ce2db80b2d65e8dbcb238c09a846ab6ee48d33a84587f")
        self.assertEqual(_report.SCENARIOS[-1], (EXPECTED_NAMES[-1], None))
        offline = _report.SCENARIOS[:-1]
        expected_groups = []
        for index, name in enumerate(EXPECTED_NAMES[:-1]):
            if index < 8:
                owner = "test_intake.IntakeTests"
            elif index < 25:
                owner = "test_controller.ControllerTests"
            else:
                owner = "test_projection.ProjectionTests"
            method = name.lower().replace("-", "_").replace(" ", "_")
            group = (f"{owner}.test_{method}",)
            if name == "Fresh authorized resume":
                group += (f"{owner}.test_edited_original_blocks_dispatch",
                          f"{owner}.test_deleted_original_blocks_dispatch")
            expected_groups.append((name, group))
        self.assertEqual(offline, tuple(expected_groups))
        expected_ids = [selector for _, group in expected_groups for selector in group]
        observed_ids = []
        run_case = _report.run_case

        def observe(cases, expected):
            result = run_case(cases, expected)
            self.assertEqual(tuple(result.started), tuple(expected))
            self.assertEqual(tuple(result.completed), tuple(expected))
            observed_ids.extend(result.completed)
            return result

        with patch.object(_report, "run_case", side_effect=observe):
            _, status = _report.build_report()
        self.assertEqual(observed_ids, expected_ids)
        self.assertEqual(status, 2)

        wrong_selector = ((offline[0][0], (f"{__name__}.ReportContractTests._Canary.test_once",)),)
        for inventory in (offline, (*offline, offline[0]), wrong_selector + _report.SCENARIOS[1:]):
            with patch.object(_report, "resolve_selector") as resolve:
                invalid, status = _report.build_report(inventory)
                resolve.assert_not_called()
            self.assertEqual(status, 1)
            self.assertEqual(tuple(row["name"] for row in invalid["scenarios"]), EXPECTED_NAMES)
            self.assertEqual(invalid["scenarios"][-1], EXPECTED_DEFERRED_ROW)
            self.assertTrue(all(row["reason"] == "INVENTORY_INVALID"
                                for row in invalid["scenarios"][:-1]))

    def test_full_inventory_reports_32_pass_one_legacy_unknown(self):
        # Run the CLI entry point with a child-local guard before fixture imports.
        bootstrap = """
import runpy
import sys
from pathlib import Path

sys.path.append(str(Path.cwd()))
attempted_external_effect = False

def forbid_external_effect(event, args):
    global attempted_external_effect
    if event.startswith("socket.") or event in {
        "subprocess.Popen", "os.system", "os.posix_spawn", "os.exec",
        "os.fork", "os.forkpty",
    }:
        attempted_external_effect = True
        raise RuntimeError("UNEXPECTED_EXTERNAL_EFFECT")

sys.addaudithook(forbid_external_effect)
try:
    runpy.run_module("_report", run_name="__main__", alter_sys=True)
finally:
    if attempted_external_effect:
        raise SystemExit("UNEXPECTED_EXTERNAL_EFFECT")
"""
        child = subprocess.run(
            [sys.executable, "-I", "-B", "-c", bootstrap, "--full-inventory"],
            cwd=Path(_report.__file__).resolve().parent, capture_output=True,
            timeout=30, env={"LANG": "C", "LC_ALL": "C"},
        )
        payload = _verified_payload(child.stdout, child.stderr, child.returncode)
        self.assertIsNotNone(payload, "REPORT_UNCONFIRMED")
        rows = payload["scenarios"]
        self.assertEqual(tuple(row["name"] for row in rows), EXPECTED_NAMES)
        self.assertEqual([(row["verdict"], row["reason"]) for row in rows[:-1]],
                         [("PASS", "ASSERTIONS_MET")] * 32)
        self.assertEqual(rows[-1], EXPECTED_DEFERRED_ROW)
        self.assertEqual(child.returncode, 2)

    def test_envelope_and_canonical_entry(self):
        scenarios = (("canary", (self._Canary("test_once").id(),)),)
        names = ("canary",)
        self._Canary.runs = 0
        output, error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            with patch.object(unittest.TestLoader, "loadTestsFromName") as load:
                runpy.run_path(_report.__file__, run_name="report_import_canary")
                load.assert_not_called()
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(error.getvalue(), "")
            main = _report.main
            with (patch.object(_report, "main", side_effect=lambda **kwargs:
                               main(scenarios, names, **kwargs)) as entry,
                  patch.object(sys, "argv", [_report.__file__, "--full-inventory"]),
                  patch.object(sys, "excepthook")):
                with self.assertRaises(SystemExit) as caught:
                    runpy.run_path(_report.__file__, run_name="__main__")
                self.assertIs(sys.excepthook, _report.report_error)
            entry.assert_called_once_with(argv=["--full-inventory"])
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(self._Canary.runs, 1)
        self.assertEqual(error.getvalue(), "")
        self.assertEqual(len(output.getvalue().splitlines()), 1)
        payload = json.loads(output.getvalue())
        self.assertTrue(_report.validate_report(payload, scenarios, names, 0))
        for invalid in (
            {**payload, "extra": "SENTINEL"},
            {**payload, "live_acceptance": 0},
            {**payload, "scenarios": [{**payload["scenarios"][0], "name": "SENTINEL"}]},
            {**payload, "scenarios": [{**payload["scenarios"][0], "verdict": "UNKNOWN"}]},
        ):
            self.assertFalse(_report.validate_report(invalid, scenarios, names, 0))
        self.assertFalse(_report.validate_report(payload, scenarios, names, 2))
        self.assertNotIn("SENTINEL", output.getvalue())


def _direct_main():
    selectors = unittest.TestLoader().getTestCaseNames(ReportContractTests)
    suite = unittest.TestSuite(ReportContractTests(name) for name in selectors)
    suite.addTest(unittest.TestLoader().loadTestsFromName("test_tracer.TracerTests"))
    result = _report.run_case(suite)
    if result.verdict() != "PASS":
        print("REPORT_CANARIES_NOT_PASS", file=sys.stderr)
        return 1

    output, error = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
        status = _report.main(argv=["--full-inventory"])
    payload = _verified_payload(output.getvalue(), error.getvalue(), status)
    if payload is None:
        print("REPORT_UNCONFIRMED", file=sys.stderr)
        return 1
    print(json.dumps(payload, separators=(",", ":"), ensure_ascii=True))
    return status


if __name__ == "__main__":
    from test_report import _direct_main as _canonical_direct_main

    sys.excepthook = _report.report_error
    raise SystemExit(_canonical_direct_main())
