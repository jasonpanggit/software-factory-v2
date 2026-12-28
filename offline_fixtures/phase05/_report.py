"""Fixture-only assertion runner and sanitized Phase 05 outcome report."""

if __name__ == "__main__":
    import sys
    from _report import main as _canonical_main
    from _report import report_error as _report_error

    sys.excepthook = _report_error
    raise SystemExit(_canonical_main(argv=sys.argv[1:]))

import contextlib
import hashlib
import io
import json
import sys
import unittest


REASON_CODES = frozenset({
    "LEGACY_SCOPE_UNCONFIRMED",
    "EVIDENCE_UNKNOWN",
    "INVENTORY_INVALID",
    "FIXTURE_EVIDENCE_UNKNOWN",
    "STORE_UNAVAILABLE",
})


class EvidenceUnknown(Exception):
    """Evidence is unavailable or unconfirmed, rather than a test assertion failure."""

    def __init__(self, reason_code):
        if reason_code not in REASON_CODES:
            raise ValueError("unsupported fixture reason code")
        self.reason_code = reason_code
        super().__init__(reason_code)


SCENARIO_NAMES = (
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
LEGACY_NAME = SCENARIO_NAMES[-1]
INVENTORY_DIGEST = "2612598b66e2d41fd21ce2db80b2d65e8dbcb238c09a846ab6ee48d33a84587f"


def _selectors(module, methods):
    return tuple(f"{module}.{method}" for method in methods)


SCENARIOS = (
    (SCENARIO_NAMES[0], _selectors("test_intake.IntakeTests",
                                   ("test_nomination_provenance",))),
    (SCENARIO_NAMES[1], _selectors("test_intake.IntakeTests",
                                   ("test_deduplication",))),
    (SCENARIO_NAMES[2], _selectors("test_intake.IntakeTests",
                                   ("test_edited_request_invalidation",))),
    (SCENARIO_NAMES[3], _selectors("test_intake.IntakeTests",
                                   ("test_deleted_request_invalidation",))),
    (SCENARIO_NAMES[4], _selectors("test_intake.IntakeTests",
                                   ("test_pr_comment_rejection",))),
    (SCENARIO_NAMES[5], _selectors("test_intake.IntakeTests",
                                   ("test_permission_denial",))),
    (SCENARIO_NAMES[6], _selectors("test_intake.IntakeTests",
                                   ("test_permission_uncertainty",))),
    (SCENARIO_NAMES[7], _selectors("test_intake.IntakeTests",
                                   ("test_fresh_nomination_after_terminal_completion",))),
    (SCENARIO_NAMES[8], _selectors("test_controller.ControllerTests",
                                   ("test_pause_on_permission_loss",))),
    (SCENARIO_NAMES[9], _selectors("test_controller.ControllerTests", (
        "test_fresh_authorized_resume",
        "test_edited_original_blocks_dispatch",
        "test_deleted_original_blocks_dispatch",
    ))),
    (SCENARIO_NAMES[10], _selectors("test_controller.ControllerTests",
                                    ("test_unknown_outcome",))),
    (SCENARIO_NAMES[11], _selectors("test_controller.ControllerTests",
                                    ("test_unbound_effect_permission",))),
    (SCENARIO_NAMES[12], _selectors("test_controller.ControllerTests",
                                    ("test_bounded_retry",))),
    (SCENARIO_NAMES[13], _selectors("test_controller.ControllerTests",
                                    ("test_unique_attempt_identities",))),
    (SCENARIO_NAMES[14], _selectors("test_controller.ControllerTests",
                                    ("test_late_write_quarantine",))),
    (SCENARIO_NAMES[15], _selectors("test_controller.ControllerTests",
                                    ("test_controller_contention",))),
    (SCENARIO_NAMES[16], _selectors("test_controller.ControllerTests",
                                    ("test_stale_revisions",))),
    (SCENARIO_NAMES[17], _selectors("test_controller.ControllerTests",
                                    ("test_state_genesis",))),
    (SCENARIO_NAMES[18], _selectors("test_controller.ControllerTests",
                                    ("test_state_divergence",))),
    (SCENARIO_NAMES[19], _selectors("test_controller.ControllerTests",
                                    ("test_cas_only_handoff_refusal",))),
    (SCENARIO_NAMES[20], _selectors("test_controller.ControllerTests",
                                    ("test_ambiguous_effect_replay_refusal",))),
    (SCENARIO_NAMES[21], _selectors("test_controller.ControllerTests",
                                    ("test_timeout_and_heartbeat_takeover_refusal",))),
    (SCENARIO_NAMES[22], _selectors("test_controller.ControllerTests",
                                    ("test_job_failure_isolation",))),
    (SCENARIO_NAMES[23], _selectors("test_controller.ControllerTests",
                                    ("test_shared_authority_pause",))),
    (SCENARIO_NAMES[24], _selectors("test_controller.ControllerTests",
                                    ("test_wake_up_only_reconciliation",))),
    (SCENARIO_NAMES[25], _selectors("test_projection.ProjectionTests",
                                    ("test_stale_head_evidence",))),
    (SCENARIO_NAMES[26], _selectors("test_projection.ProjectionTests",
                                    ("test_successful_empty",))),
    (SCENARIO_NAMES[27], _selectors("test_projection.ProjectionTests",
                                    ("test_stale_source",))),
    (SCENARIO_NAMES[28], _selectors("test_projection.ProjectionTests",
                                    ("test_unavailable_source",))),
    (SCENARIO_NAMES[29], _selectors("test_projection.ProjectionTests",
                                    ("test_active_job_liveness",))),
    (SCENARIO_NAMES[30], _selectors("test_projection.ProjectionTests",
                                    ("test_five_minute_heartbeat_and_source_boundary",))),
    (SCENARIO_NAMES[31], _selectors("test_projection.ProjectionTests",
                                    ("test_last_known_stage",))),
    (LEGACY_NAME, None),
)
_PINNED_NAMES = SCENARIO_NAMES
_PINNED_SCENARIOS = SCENARIOS


VERDICT_REASONS = {
    "PASS": frozenset({"ASSERTIONS_MET"}),
    "FAIL": frozenset({"ASSERTION_FAILED", "TEST_ERROR"}),
    "SKIP": frozenset({"NOT_SELECTED", "EXPLICIT_SKIP"}),
    "UNKNOWN": frozenset({
        "EVIDENCE_UNKNOWN",
        "INVENTORY_INVALID",
        "LEGACY_SCOPE_UNCONFIRMED",
    }),
}


class FixtureResult(unittest.TestResult):
    """Collect actual unittest outcomes without retaining exception text in reports."""

    def __init__(self, expected=None):
        super().__init__()
        self.expected = tuple(expected or ())
        self.started = []
        self.completed = []
        self.outcomes = {}
        self.unknown_reasons = {}
        self.inventory_valid = (
            bool(self.expected)
            and all(type(name) is str and name for name in self.expected)
            and len(self.expected) == len(set(self.expected))
        )

    @staticmethod
    def _identity(test):
        try:
            return test.id()
        except (AttributeError, TypeError):
            return None

    def startTest(self, test):
        super().startTest(test)
        identity = self._identity(test)
        self.started.append(identity)

    def stopTest(self, test):
        identity = self._identity(test)
        if identity is not None:
            self.completed.append(identity)
        super().stopTest(test)

    def addSuccess(self, test):
        identity = self._identity(test)
        if self.outcomes.get(identity) not in {"FAIL", "UNKNOWN", "SKIP"}:
            self.outcomes[identity] = "PASS"
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.outcomes[self._identity(test)] = "FAIL"
        self.failures.append((test, "ASSERTION_FAILED"))

    def addError(self, test, err):
        identity = self._identity(test)
        error_type, error = err[0], err[1]
        if isinstance(error_type, type) and issubclass(error_type, EvidenceUnknown):
            self.outcomes[identity] = "UNKNOWN"
            self.unknown_reasons[identity] = error.reason_code
            return
        self.outcomes[identity] = "FAIL"
        self.errors.append((test, "TEST_ERROR"))

    def addSubTest(self, test, subtest, err):
        if err is None:
            return
        identity = self._identity(test)
        error_type, error = err[0], err[1]
        if isinstance(error_type, type) and issubclass(error_type, EvidenceUnknown):
            self.outcomes[identity] = "UNKNOWN"
            self.unknown_reasons[identity] = error.reason_code
            return
        if issubclass(error_type, test.failureException):
            self.addFailure(test, err)
        else:
            self.addError(test, err)

    def addSkip(self, test, reason):
        identity = self._identity(test)
        self.outcomes[identity] = "SKIP"
        self.skipped.append((test, "EXPLICIT_SKIP"))

    def addExpectedFailure(self, test, err):
        identity = self._identity(test)
        self.outcomes[identity] = "FAIL"
        self.expectedFailures.append((test, "TEST_ERROR"))

    def addUnexpectedSuccess(self, test):
        identity = self._identity(test)
        self.outcomes[identity] = "FAIL"
        super().addUnexpectedSuccess(test)

    def verdict(self):
        if self.failures or self.errors or self.expectedFailures or self.unexpectedSuccesses:
            return "FAIL"
        if (not self.inventory_valid or tuple(self.started) != self.expected
                or tuple(self.completed) != self.expected):
            return "UNKNOWN"
        if self.unknown_reasons:
            return "UNKNOWN"
        if self.skipped:
            return "SKIP"
        if any(self.outcomes.get(name) != "PASS" for name in self.expected):
            return "UNKNOWN"
        return "PASS"

    def reason(self):
        if self.failures:
            return "ASSERTION_FAILED"
        if self.errors or self.expectedFailures or self.unexpectedSuccesses:
            return "TEST_ERROR"
        verdict = self.verdict()
        if verdict == "PASS":
            return "ASSERTIONS_PASSED"
        if verdict == "SKIP":
            return "EXPLICIT_SKIP"
        if (tuple(self.started) == self.expected and tuple(self.completed) == self.expected
                and self.inventory_valid and self.unknown_reasons):
            return next(iter(self.unknown_reasons.values()))
        return "INVENTORY_INVALID"


def _flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _flatten(test)
        else:
            yield test


def run_case(test_case, expected=None):
    """Run one or more explicitly selected cases through unittest's real hooks."""
    if isinstance(test_case, unittest.TestSuite):
        suite = test_case
        cases = tuple(_flatten(suite))
    elif isinstance(test_case, (tuple, list)):
        cases = tuple(test_case)
        suite = unittest.TestSuite(cases)
    else:
        cases = (test_case,)
        suite = unittest.TestSuite(cases)
    identities = tuple(
        FixtureResult._identity(test) for test in cases
    ) if expected is None else tuple(expected)
    result = FixtureResult(identities)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(
            io.StringIO()):
        suite.run(result)
    return result


def validate_inventory(scenarios, trusted_names):
    try:
        if (not isinstance(scenarios, (tuple, list))
                or not isinstance(trusted_names, (tuple, list))
                or len(scenarios) != len(trusted_names)
                or not scenarios):
            return False
        names = []
        selectors = []
        if any(type(name) is not str or not name for name in trusted_names):
            return False
        for item in scenarios:
            if (not isinstance(item, (tuple, list)) or len(item) != 2
                    or type(item[0]) is not str):
                return False
            names.append(item[0])
            if item[0] == LEGACY_NAME:
                if item[1] is not None:
                    return False
                continue
            if (not isinstance(item[1], (tuple, list))
                    or not item[1]
                    or any(type(selector) is not str or not selector
                           for selector in item[1])):
                return False
            selectors.extend(item[1])
        return (
            tuple(names) == tuple(trusted_names)
            and len(set(names)) == len(names)
            and len(set(selectors)) == len(selectors)
        )
    except (TypeError, ValueError):
        return False


def _valid_full_inventory(scenarios):
    if SCENARIO_NAMES != _PINNED_NAMES or not validate_inventory(scenarios, _PINNED_NAMES):
        return False
    names_digest = hashlib.sha256(
        b"phase05-scenario-names-v1\0"
        + b"\n".join(name.encode("utf-8") for name in _PINNED_NAMES)
    ).hexdigest()
    return (names_digest == INVENTORY_DIGEST
            and tuple((name, tuple(selectors) if selectors is not None else None)
                      for name, selectors in scenarios) == _PINNED_SCENARIOS)


def resolve_selector(selector):
    """Resolve exactly one named TestCase; reject loader placeholders."""
    try:
        loaded = unittest.TestLoader().loadTestsFromName(selector)
        cases = tuple(_flatten(loaded))
        if (len(cases) != 1
                or not isinstance(cases[0], unittest.TestCase)
                or FixtureResult._identity(cases[0]) != selector):
            raise EvidenceUnknown("INVENTORY_INVALID")
        return cases[0]
    except EvidenceUnknown:
        raise
    except (ImportError, AttributeError, TypeError, ValueError):
        raise EvidenceUnknown("INVENTORY_INVALID") from None


def _legacy_outcome():
    raise EvidenceUnknown("LEGACY_SCOPE_UNCONFIRMED")


def _row_for_case(name, selectors):
    if name == LEGACY_NAME:
        try:
            _legacy_outcome()
        except EvidenceUnknown as exc:
            return {"name": name, "verdict": "UNKNOWN", "reason": exc.reason_code}
        raise RuntimeError("deferred legacy outcome was not reported")

    cases = []
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        for selector in selectors:
            try:
                cases.append(resolve_selector(selector))
            except EvidenceUnknown:
                # An unresolved selector will be missing from the started/completed IDs.
                continue
    result = run_case(cases, expected=selectors)
    verdict = result.verdict()
    reason = "ASSERTIONS_MET" if verdict == "PASS" else result.reason()
    if verdict == "UNKNOWN" and reason != "INVENTORY_INVALID":
        reason = "EVIDENCE_UNKNOWN"
    return {"name": name, "verdict": verdict, "reason": reason}


def _report_status(rows):
    if rows and all(row["verdict"] == "PASS" for row in rows):
        return 0
    if (tuple(row["name"] for row in rows) == _PINNED_NAMES
            and all(row["verdict"] == "PASS" for row in rows[:-1])
            and rows[-1]["verdict"] == "UNKNOWN"
            and rows[-1]["reason"] == "LEGACY_SCOPE_UNCONFIRMED"):
        return 2
    return 1


def build_report(scenarios=None, trusted_names=None):
    scenarios = SCENARIOS if scenarios is None else scenarios
    full_inventory = trusted_names is None or trusted_names == _PINNED_NAMES
    trusted_names = _PINNED_NAMES if full_inventory else trusted_names
    valid = (_valid_full_inventory(scenarios) if full_inventory
             else validate_inventory(scenarios, trusted_names))
    if valid:
        rows = [_row_for_case(name, selectors) for name, selectors in scenarios]
    else:
        rows = [
            {"name": name, "verdict": "UNKNOWN", "reason":
             "LEGACY_SCOPE_UNCONFIRMED" if name == LEGACY_NAME else "INVENTORY_INVALID"}
            for name in trusted_names
        ]
    payload = {
        "schema": "phase05-fixture-report-v1",
        "scope": "offline-fixtures-only",
        "live_acceptance": False,
        "scenarios": rows,
    }
    return payload, _report_status(rows) if valid else 1


def validate_report(payload, scenarios=None, trusted_names=None, returncode=None):
    scenarios = SCENARIOS if scenarios is None else scenarios
    full_inventory = trusted_names is None or trusted_names == _PINNED_NAMES
    trusted_names = _PINNED_NAMES if full_inventory else trusted_names
    if not (_valid_full_inventory(scenarios) if full_inventory
            else validate_inventory(scenarios, trusted_names)):
        return False
    if (type(payload) is not dict
            or set(payload) != {"schema", "scope", "live_acceptance", "scenarios"}
            or payload["schema"] != "phase05-fixture-report-v1"
            or payload["scope"] != "offline-fixtures-only"
            or payload["live_acceptance"] is not False
            or type(payload["scenarios"]) is not list
            or len(payload["scenarios"]) != len(trusted_names)):
        return False
    for row, name in zip(payload["scenarios"], trusted_names):
        if (type(row) is not dict or set(row) != {"name", "verdict", "reason"}
                or row["name"] != name or type(row["verdict"]) is not str
                or type(row["reason"]) is not str
                or row["reason"] not in VERDICT_REASONS.get(row["verdict"], ())):
            return False
        if name == LEGACY_NAME:
            if (row["verdict"], row["reason"]) != ("UNKNOWN", "LEGACY_SCOPE_UNCONFIRMED"):
                return False
        elif row["reason"] == "LEGACY_SCOPE_UNCONFIRMED":
            return False
    if returncode is not None:
        if type(returncode) is not int or returncode != _report_status(payload["scenarios"]):
            return False
    return True


def main(scenarios=None, trusted_names=None, *, argv=None):
    if argv is not None and argv != ["--full-inventory"]:
        print("REPORT_USAGE: --full-inventory", file=sys.stderr)
        return 1
    payload, status = build_report(scenarios, trusted_names)
    print(json.dumps(payload, separators=(",", ":"), ensure_ascii=True))
    return status


def report_error(_exception_type, _exception, _traceback):
    """Keep unexpected CLI failures nonzero without printing fixture data."""
    print("REPORT_ERROR", file=sys.stderr)
