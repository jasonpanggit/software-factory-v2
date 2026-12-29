"""The Phase 8 per-scenario report generator (plan 08-08, T310, AC-315). A script, not a test: its file name
does not start with test_, so discovery never runs it and the full suite cannot recurse into it.

Usage (from the repository root):
    PYTHONPATH=tests python3 -B tests/phase8_report.py --scenarios    # per-scenario table; exit 0 only if all PASS
    PYTHONPATH=tests python3 -B tests/phase8_report.py --full         # also run the full suite; print the runner's lines
Both flags may be given together.

What it prints: the honesty statements, a separate PASS, FAIL, SKIP or UNKNOWN for every scenario of the
specification's Offline Fixture Scenarios table, the evidence rows E-01 to E-21, the declared limits, and
U-01 to U-12 each marked UNKNOWN with the reason taken from 07-READINESS.md. It prints ONLY allowlisted
fields (scenario names, statuses, test ids, acceptance-criterion ids, the Ran N line and the final OK or
FAILED line of the full run); it never prints a raw log, a traceback, a test output, an environment value or
a credential. A scenario with no test is UNKNOWN, never PASS; a skipped one is SKIP, never PASS.

The labels are constants here so that no line can print without them (P8-D2, P8-D3):
- every resume-labelled scenario, and E-06, E-20 (its resume part) and E-21, print
  "contract only (fake executor); real cmd_publish re-entry not changed", never a plain PRODUCED;
- Bounded retry and Retry count across restart print "standalone API, unwired";
- E-14 is fixed at NOT PRODUCED (UNKNOWN): the retry budget is unwired and no abandon exists.

Fakes are offline evidence and not proof of GitHub or Actions guarantees. This script reads no network and
accepts no requirement; it grants nothing, and Gate B is neither granted nor implied.
"""

import ast
import io
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
sys.path.insert(0, str(TESTS))
from nomination_fixtures import scenario_slug  # noqa: E402

SPEC = ROOT / "specs" / "003-durable-intake-controller-safety" / "spec.md"
READINESS = ROOT / ".planning" / "phases" / "07-design-readiness" / "07-READINESS.md"
PHASE_DIR = ROOT / ".planning" / "phases" / "08-offline-intake-controller-safety"
BASELINE_SUMMARY = PHASE_DIR / "08-01-SUMMARY.md"

PASS, FAIL, SKIP, UNKNOWN = "PASS", "FAIL", "SKIP", "UNKNOWN"
PRODUCED = "PRODUCED (offline fixture)"
NOT_PRODUCED = "NOT PRODUCED"
E14_STATUS = "NOT PRODUCED (UNKNOWN)"
E14_REASON = "the retry budget is unwired and no abandon exists (P8-D3)"

RESUME_LABEL = "contract only (fake executor); real cmd_publish re-entry not changed"
UNWIRED_LABEL = "standalone API, unwired"
RESUME_SCENARIOS = ("Fresh authorized resume", "Restored permission alone", "UNKNOWN outcome", "Resume after deletion",
                    "Invalid resume nomination", "Resume nomination at the concurrency limit")
UNWIRED_SCENARIOS = ("Bounded retry", "Retry count across restart")
# Evidence rows that carry a label on every line they print (never a plain PRODUCED).
ROW_LABELS = {"E-06": RESUME_LABEL, "E-20": "resume part: " + RESUME_LABEL, "E-21": RESUME_LABEL,
              "E-19": "retry limit part: " + UNWIRED_LABEL}

STATEMENTS = (
    "Phase 8 delivers the nomination contract against fakes and is NOT a usable production nomination path; "
    "a production comment-to-acceptance mapping is a separate future decision (P8-D1).",
    "Every resume line carries: " + RESUME_LABEL + " (P8-D2).",
    "E-14 is " + E14_STATUS + ": " + E14_REASON + ".",
    "Fakes are offline evidence and not proof of GitHub or Actions guarantees.",
    "U-01 to U-12 stay UNKNOWN; no second-host or live claim is made; P-08 stays open; no cross-host "
    "guarantee exists; the DR-06 positive fence stays UNRESOLVED.",
    "INTAKE-01 and HOST-02 stay Pending (unmet) in v0.3: only the local slice is evidenced. This report "
    "accepts no requirement and neither grants nor implies Gate B.",
    "A scenario PASS means only that the tests mapped to it passed. It does not close the open items recorded "
    "in 08-OPEN-ITEMS.md and it is not a claim beyond what those fakes exercise.",
)

# Acceptance criterion -> scenarios (the map in plan 08-08's context).
AC_SCENARIOS = {
    "AC-301": ("Nomination provenance", "Spoofed actor", "Mismatched comment", "Mismatched target",
               "Unavailable re-fetch", "Forged created event", "Edit before admission",
               "Unestablished creation provenance", "Missing provenance", "Pull-request comment rejection",
               "Reaction and label authority"),
    "AC-302": ("Deduplication of redelivery", "Redelivery after retention",
               "Stale delivery outside the admission window", "Tombstone ceiling", "Ignored duplicate consumed",
               "Concurrent admission at the last tombstone slot", "Crash at the ceiling", "Tombstone pruning",
               "Duplicate during active job", "Staged-but-unpublished window",
               "Fresh nomination after terminal completion"),
    "AC-303": ("Edited-request invalidation", "Deleted-request invalidation", "Edit while a job runs"),
    "AC-304": ("Unauthorized flood", "Permission denial", "Permission uncertainty", "Audit retention limit"),
    "AC-305": ("Per-effect checkpoint", "Role subprocess boundary",
               "Permission loss between push and pull-request creation", "Edit between push and pull-request creation",
               "Unbound effect permission", "Pause on permission loss", "Fresh authorized resume",
               "Restored permission alone", "UNKNOWN outcome"),
    "AC-306": ("Controller contention",),
    "AC-307": ("Stale revisions", "CAS-only handoff refusal", "Timeout and heartbeat takeover refusal",
               "Fence contract"),
    "AC-308": ("Ambiguous-effect replay refusal", "UNKNOWN outcome"),
    "AC-309": ("Concurrency bound", "Job-failure isolation", "Shared-authority pause"),
    "AC-310": ("Fresh authorized resume", "Restored permission alone", "UNKNOWN outcome",
               "Same-host replacement meets a surviving worker", "Delayed result after same-host restart",
               "Same-host restart without exclusion evidence", "Escaped effect read back absent",
               "Escaped effect read back completed", "Recovery attempt limit"),
    "AC-311": ("Bounded retry", "Retry count across restart"),
    "AC-312": ("State genesis", "Genesis loss", "State divergence"),
    "AC-313": ("Unique attempt identities", "Late-write quarantine"),
    "AC-314": ("Wake-up-only reconciliation", "Wake-up for invalid nomination"),
    "AC-315": ("Regression",),
    "AC-316": ("Queued nomination end to end", "Queue ordering and fairness",
               "Resume nomination at the concurrency limit", "Queued nomination expiry"),
    "AC-317": ("Resume after deletion", "Per-effect checks after transition", "Authority transition crash",
               "Invalid resume nomination", "Resume nomination at the concurrency limit",
               "Fresh authorized resume"),
}

# Evidence row -> scenarios, authored from the row text in 07-READINESS.md. E-16 to E-19 are about the
# report, the regression line, the fixture-versus-live statement and the limits, and are derived separately.
ROW_SCENARIOS = {
    "E-01": ("Nomination provenance", "Spoofed actor", "Mismatched comment", "Mismatched target",
             "Unavailable re-fetch", "Forged created event", "Edit before admission",
             "Unestablished creation provenance", "Missing provenance", "Pull-request comment rejection"),
    "E-02": ("Deduplication of redelivery", "Duplicate during active job", "Staged-but-unpublished window",
             "Fresh nomination after terminal completion", "Redelivery after retention",
             "Stale delivery outside the admission window", "Tombstone ceiling", "Ignored duplicate consumed",
             "Concurrent admission at the last tombstone slot", "Crash at the ceiling", "Unauthorized flood",
             "Tombstone pruning"),
    "E-03": ("Edited-request invalidation", "Deleted-request invalidation", "Edit while a job runs",
             "Reaction and label authority"),
    "E-04": ("Permission denial", "Permission uncertainty", "Audit retention limit"),
    "E-05": ("Unbound effect permission", "Pause on permission loss", "Per-effect checkpoint",
             "Permission loss between push and pull-request creation", "Edit between push and pull-request creation",
             "Role subprocess boundary"),
    "E-06": ("Fresh authorized resume", "Restored permission alone", "UNKNOWN outcome"),
    "E-07": ("Controller contention",),
    "E-08": ("Concurrency bound", "Job-failure isolation", "Shared-authority pause"),
    "E-09": ("Stale revisions", "CAS-only handoff refusal", "Timeout and heartbeat takeover refusal",
             "Fence contract"),
    "E-10": ("UNKNOWN outcome", "Ambiguous-effect replay refusal"),
    "E-11": ("Unique attempt identities", "Late-write quarantine"),
    "E-12": ("State genesis", "Genesis loss", "State divergence"),
    "E-13": ("Same-host replacement meets a surviving worker", "Delayed result after same-host restart",
             "Same-host restart without exclusion evidence", "Escaped effect read back absent",
             "Escaped effect read back completed", "Recovery attempt limit", "Fence contract"),
    "E-14": ("Bounded retry", "Retry count across restart"),
    "E-15": ("Wake-up-only reconciliation", "Wake-up for invalid nomination"),
    "E-17": ("Regression",),
    "E-20": ("Queued nomination end to end", "Queue ordering and fairness",
             "Resume nomination at the concurrency limit", "Queued nomination expiry"),
    "E-21": ("Resume after deletion", "Per-effect checks after transition", "Authority transition crash",
             "Invalid resume nomination"),
}
DERIVED_ROWS = ("E-16", "E-17", "E-18", "E-19")
EVIDENCE_ROWS = tuple(f"E-{number:02d}" for number in range(1, 22))
UNKNOWN_ROWS = tuple(f"U-{number:02d}" for number in range(1, 13))

# Each declared limit -> the named tests that exercise it at, beyond and across a restart.
LIMIT_TESTS = {
    "concurrency (1 and 2)": ("test_controller_claim.ControllerClaimTests.test_scenario_concurrency_bound",),
    "recovery attempts per job (3)": (
        "test_recovery_gate.RecoveryTestCase.test_scenario_recovery_attempt_limit",
        "test_recovery_gate.RecoveryTestCase.test_recovery_blocked_polls_do_not_exhaust_limit"),
    "retries (2)": ("test_retry_budget.RetryTestCase.test_scenario_bounded_retry",
                    "test_retry_budget.RetryTestCase.test_scenario_retry_count_across_restart"),
    "nomination record retention (300)": (
        "test_nomination_store.StoreTestCase.test_limits_at_beyond_across_restart_retention",),
    "tombstone ceiling with headroom (6 / 2)": (
        "test_nomination_store.StoreTestCase.test_limits_at_beyond_across_restart_ceiling_with_headroom",
        "test_nomination_store.StoreTestCase.test_scenario_tombstone_ceiling"),
    "clock-skew margin (60)": ("test_nomination_store.StoreTestCase.test_limits_at_beyond_across_restart_margin",),
    "admission window (900)": ("test_nomination_store.StoreTestCase.test_limits_at_beyond_across_restart_window",),
    "audit retention (8)": (
        "test_nomination_store.StoreTestCase.test_limits_at_beyond_across_restart_audit_retention",),
    "wake-up pass size (3) and scan deadline (30)": (
        "test_nomination_queue.QueueStoreTests.test_scenario_wake_up_only_reconciliation",),
    "queued-wait audit (600), no queue-age cap": (
        "test_nomination_queue.QueueStoreTests.test_scenario_queued_nomination_expiry",
        "test_nomination_queue.QueueStoreTests.test_ceiling_full_of_queued_drains_after_terminal"),
}
LIMIT_LABELS = {"retries (2)": UNWIRED_LABEL}

# The Phase 8 test modules (the full-suite gate counts these as the new tests).
PHASE8_MODULES = ("test_nomination_tracer", "test_nomination_store", "test_nomination_imports",
                  "test_nomination_provenance", "test_nomination_invalidation", "test_effect_checkpoint",
                  "test_effect_callsites", "test_controller_claim", "test_effect_fence", "test_state_genesis",
                  "test_recovery_gate", "test_retry_budget", "test_nomination_queue", "test_phase8_scenarios",
                  "test_phase8_report")


# ---- parsing --------------------------------------------------------------------------------------------


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split(" | ")]


def parse_scenarios(text):
    """The scenario names of the Offline Fixture Scenarios table, in order. Returns [] when the heading or
    the table is missing (the coverage test fails on a short result, so a changed format is never silent)."""
    lines = text.splitlines()
    try:
        start = next(index for index, line in enumerate(lines) if line.strip() == "### Offline Fixture Scenarios")
    except StopIteration:
        return []
    names, seen_header = [], False
    for line in lines[start + 1:]:
        if not line.strip():
            if seen_header:
                break
            continue
        if not line.startswith("|"):
            if seen_header:
                break
            continue
        if re.fullmatch(r"[\s|:-]+", line):
            continue  # the |---|---| separator row
        cells = _cells(line)
        if not seen_header:
            seen_header = cells[0] == "Scenario"
            continue
        names.append(cells[0])
    return names


def parse_readiness(text):
    """{'E': {row: title}, 'U': {row: (title, reason)}} from 07-READINESS.md."""
    rows = {"E": {}, "U": {}}
    for line in text.splitlines():
        match = re.match(r"\| ([EU])-(\d\d) \| ", line)
        if not match:
            continue
        cells = _cells(line)
        key = f"{match.group(1)}-{match.group(2)}"
        if match.group(1) == "E":
            rows["E"][key] = cells[1]
        else:
            rows["U"][key] = (cells[1], cells[2])
    return rows


def discover_tests(tests_dir=TESTS):
    """Every `test_scenario_*` method in the tests directory as (module, class, method), by AST (nothing
    is imported or run)."""
    found = []
    for path in sorted(Path(tests_dir).glob("test_*.py")):
        tree = ast.parse(path.read_text())
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                            and item.name.startswith("test_scenario_"):
                        found.append((path.stem, node.name, item.name))
    return found


def tests_for(name, discovered):
    """Dotted test ids for one scenario by the slug rule: a method named test_scenario_ plus the slug, exactly
    or followed by an underscore suffix."""
    prefix = "test_scenario_" + scenario_slug(name)
    return sorted(f"{module}.{cls}.{method}" for module, cls, method in discovered
                  if method == prefix or method.startswith(prefix + "_"))


# ---- running and aggregation -----------------------------------------------------------------------------


class Collector(unittest.TestResult):
    """Records one outcome per test id: 'pass', 'fail' (a failure, an error or a failing subtest) or 'skip'."""

    def __init__(self):
        super().__init__()
        self.outcomes = {}

    def addSuccess(self, test):
        self.outcomes.setdefault(test.id(), "pass")

    def addFailure(self, test, err):
        self.outcomes[test.id()] = "fail"

    def addError(self, test, err):
        self.outcomes[test.id()] = "fail"

    def addSkip(self, test, reason):
        self.outcomes.setdefault(test.id(), "skip")

    def addExpectedFailure(self, test, err):
        self.outcomes.setdefault(test.id(), "skip")

    def addUnexpectedSuccess(self, test):
        self.outcomes[test.id()] = "fail"

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.outcomes[test.id()] = "fail"


def load_suite(ids):
    return unittest.defaultTestLoader.loadTestsFromNames(sorted(ids))


def run_suite(suite):
    """Run a suite and return {test id: 'pass' | 'fail' | 'skip'}. Everything the tests print is swallowed:
    stdout, stderr and the runner's own stream are in-memory buffers that are never shown."""
    collector = Collector()
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        suite.run(collector)
    return dict(collector.outcomes)


def aggregate(outcomes):
    """PASS only when at least one test is mapped and every one ran and passed. FAIL on any failure or error.
    SKIP when none failed and any was skipped (a skipped part is not a pass). UNKNOWN when there is no mapped
    test or any mapped test has no result (it did not run). `outcomes` holds 'pass', 'fail', 'skip' or None."""
    outcomes = list(outcomes)
    if not outcomes:
        return UNKNOWN
    if "fail" in outcomes:
        return FAIL
    if any(item is None for item in outcomes):
        return UNKNOWN
    if "skip" in outcomes:
        return SKIP
    return PASS if all(item == "pass" for item in outcomes) else UNKNOWN


def scenario_statuses(scenarios, discovered, results):
    """{scenario: (status, test ids)} for every scenario, from the run results."""
    table = {}
    for name in scenarios:
        ids = tests_for(name, discovered)
        table[name] = (aggregate(results.get(test_id) for test_id in ids), ids)
    return table


def limit_statuses(results):
    return {name: (aggregate(results.get(test_id) for test_id in ids), ids) for name, ids in LIMIT_TESTS.items()}


# ---- the full-suite line ------------------------------------------------------------------------------------


def _summary_value(key):
    for line in BASELINE_SUMMARY.read_text().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip()
    return None


def new_test_count():
    return load_suite(PHASE8_MODULES).countTestCases()


def legacy_identical():
    """True when every test file recorded at the baseline commit is byte-identical now (read-only git)."""
    commit = _summary_value("BASELINE_COMMIT")
    if not commit:
        return False
    listing = subprocess.run(["git", "ls-tree", "-r", "--name-only", commit, "tests/"], cwd=ROOT,
                             capture_output=True, text=True)
    files = listing.stdout.split()
    if listing.returncode != 0 or not files:
        return False
    return subprocess.run(["git", "diff", "--quiet", commit, "--", *files], cwd=ROOT).returncode == 0


def run_full_suite():
    """Run the full offline suite in a subprocess, capture its output in memory and keep ONLY the runner's
    own `Ran N tests` line and its final OK or FAILED line."""
    done = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-q"], cwd=ROOT,
                          capture_output=True, text=True)
    text = done.stderr + "\n" + done.stdout
    ran = re.search(r"^Ran (\d+) tests? in [0-9.]+s$", text, re.M)
    final = re.search(r"^(OK(?: \(.*\))?|FAILED \(.*\))$", text, re.M)
    baseline = _summary_value("BASELINE_LEGACY_RAN")
    return {"ran": int(ran.group(1)) if ran else None,
            "ran_line": ran.group(0) if ran else "(no runner line)",
            "final_line": final.group(0) if final else "(no final line)",
            "exit": done.returncode,
            "baseline": int(baseline) if baseline and baseline.isdigit() else None,
            "new": new_test_count(), "legacy_identical": legacy_identical()}


# ---- the report -----------------------------------------------------------------------------------------------


def scenario_line(name, status, ids):
    """One scenario line. The labels are appended here and nowhere else, whatever the status."""
    suffix = ""
    if name in RESUME_SCENARIOS:
        suffix = " | " + RESUME_LABEL
    elif name in UNWIRED_SCENARIOS:
        suffix = " | " + UNWIRED_LABEL
    criteria = ", ".join(ac for ac, names in AC_SCENARIOS.items() if name in names) or "(none)"
    return f"{name} | {status}{suffix} | AC: {criteria} | tests: {', '.join(ids) if ids else '(none)'}"


def evidence_status(row, statuses, limits, full, parsed_count, unknown_count):
    """(status, reason) for one evidence row, derived from the run. E-14 is fixed; E-16 to E-19 are derived."""
    if row == "E-14":
        return E14_STATUS, E14_REASON
    if row == "E-16":
        complete = parsed_count > 0 and len(statuses) == parsed_count
        return (PRODUCED if complete else NOT_PRODUCED), f"{len(statuses)} of {parsed_count} scenarios reported"
    if row == "E-18":
        done = unknown_count == len(UNKNOWN_ROWS)
        return (PRODUCED if done else NOT_PRODUCED), f"{unknown_count} of {len(UNKNOWN_ROWS)} UNKNOWN items listed"
    if row == "E-19":
        ok = bool(limits) and all(status == PASS for status, _ in limits.values())
        return (PRODUCED if ok else NOT_PRODUCED), "every declared limit's named tests passed" if ok \
            else "a limit's named tests did not all pass"
    if row == "E-17":
        regression = statuses.get("Regression", (UNKNOWN, ()))[0]
        if full is None:
            return NOT_PRODUCED, "the full suite was not run in this invocation (use --full)"
        good = (full["final_line"] == "OK" and full["ran"] is not None and full["baseline"] is not None
                and full["ran"] == full["baseline"] + full["new"] and full["legacy_identical"]
                and regression == PASS)
        return (PRODUCED if good else NOT_PRODUCED), (
            f"full suite {full['ran_line']} / {full['final_line']}; baseline {full['baseline']} + "
            f"{full['new']} new = {None if full['baseline'] is None else full['baseline'] + full['new']}; "
            f"legacy test files byte-identical: {full['legacy_identical']}; Regression scenario {regression}")
    names = ROW_SCENARIOS[row]
    found = [statuses.get(name, (UNKNOWN, ()))[0] for name in names]
    ok = all(status == PASS for status in found)
    return (PRODUCED if ok else NOT_PRODUCED), ", ".join(f"{n}={s}" for n, s in zip(names, found) if s != PASS) \
        or "every mapped scenario passed"


def evidence_line(row, title, status, reason):
    """One evidence line. A labelled row never prints a bare PRODUCED."""
    label = ROW_LABELS.get(row)
    shown = f"{status} | {label}" if label else status
    return f"{row} | {shown} | {title} | {reason}"


def build_report(scenarios, discovered, results, readiness, full=None, phase8_count=None):
    """The whole report as a list of lines, from parsed inputs only (a pure function). `phase8_count` is the
    number of Phase 8 tests the caller measured just now (None: this build did not measure it)."""
    statuses = scenario_statuses(scenarios, discovered, results)
    limits = limit_statuses(results)
    lines = ["PHASE 8 OFFLINE REPORT (tests/phase8_report.py)", "", "== Statements =="]
    lines += [f"- {statement}" for statement in STATEMENTS]
    lines += ["", f"== Scenarios ({len(scenarios)}) =="]
    lines += [f"{number}. " + scenario_line(name, statuses[name][0], statuses[name][1])
              for number, name in enumerate(scenarios, 1)]
    counts = {status: sum(1 for name in scenarios if statuses[name][0] == status)
              for status in (PASS, FAIL, SKIP, UNKNOWN)}
    lines += ["", "Scenario totals: " + ", ".join(f"{status} {counts[status]}" for status in counts),
              "- These totals count mapped tests that passed; they do not close the open items in 08-OPEN-ITEMS.md."]
    unknowns = readiness["U"]
    lines += ["", "== Evidence rows E-01 to E-21 =="]
    for row in EVIDENCE_ROWS:
        status, reason = evidence_status(row, statuses, limits, full, len(scenarios), len(unknowns))
        lines.append(evidence_line(row, readiness["E"].get(row, "(title not found)"), status, reason))
    lines += ["", "== Declared limits (at, beyond and across a restart) =="]
    for name, (status, ids) in limits.items():
        suffix = f" | {LIMIT_LABELS[name]}" if name in LIMIT_LABELS else ""
        lines.append(f"{name} | {status}{suffix} | tests: {', '.join(ids)}")
    lines += ["", "== Full offline suite =="]
    lines.append("- Phase 8 test modules discovered now: "
                 + (f"{phase8_count} tests (measured by this run)" if phase8_count is not None
                    else "not measured by this build"))
    lines.append("- The 784-test figure in 08-OFFLINE-REPORT.md is the historical count at plan 08-08, "
                 "not the current count; the current full-suite count is measured only with --full.")
    if full is None:
        lines.append("not run in this invocation (use --full)")
    else:
        lines += [f"baseline (08-01-SUMMARY): Ran {full['baseline']} tests", f"new Phase 8 tests: {full['new']}",
                  f"runner: {full['ran_line']}", f"runner: {full['final_line']}",
                  f"legacy test files byte-identical to the baseline commit: {full['legacy_identical']}"]
    lines += ["", "== Stays UNKNOWN (U-01 to U-12) =="]
    for row in UNKNOWN_ROWS:
        title, reason = unknowns.get(row, ("(not found)", "(not found)"))
        lines.append(f"{row} | UNKNOWN | {title} | {reason}")
    lines += ["", "== Statements (repeated) =="] + [f"- {statement}" for statement in STATEMENTS]
    return lines


def main(argv):
    flags = set(argv[1:])
    if not flags or flags - {"--scenarios", "--full"}:
        print("usage: phase8_report.py [--scenarios] [--full]")
        return 2
    scenarios = parse_scenarios(SPEC.read_text())
    readiness = parse_readiness(READINESS.read_text())
    discovered = discover_tests()
    results = {}
    if "--scenarios" in flags:
        wanted = {test_id for name in scenarios for test_id in tests_for(name, discovered)}
        wanted |= {test_id for ids in LIMIT_TESTS.values() for test_id in ids}
        results = run_suite(load_suite(wanted))
    full = run_full_suite() if "--full" in flags else None
    for line in build_report(scenarios, discovered, results, readiness, full, phase8_count=new_test_count()):
        print(line)
    statuses = scenario_statuses(scenarios, discovered, results)
    everything = len(scenarios) >= 71 and all(status == PASS for status, _ in statuses.values())
    good = "--scenarios" in flags and everything or "--scenarios" not in flags
    if full is not None:
        good = good and full["final_line"] == "OK" and full["exit"] == 0
    print("")
    print("RESULT: " + ("every scenario PASS" if everything else "not every scenario PASS")
          + ("; full suite " + full["final_line"] if full is not None else ""))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
