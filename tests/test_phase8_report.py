"""AC-315: tests of the Phase 8 report generator's aggregation, labels, parser and output discipline
(plan 08-08, T310). Offline; synthetic results and a fabricated secret only.

The honesty labels are written out literally here, not imported from the generator, so a generator that loses
a label fails these tests instead of silently agreeing with itself (P8-D2, P8-D3).
"""

import contextlib
import io
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import FABRICATED_SECRET, scenario_slug
from phase8_report import (LIMIT_TESTS, READINESS, RESUME_SCENARIOS, SPEC, UNWIRED_SCENARIOS, Collector, aggregate,
                           build_report, discover_tests, parse_readiness, parse_scenarios, run_suite,
                           scenario_statuses)

RESUME = "contract only (fake executor); real cmd_publish re-entry not changed"
UNWIRED = "standalone API, unwired"


def synthetic(scenarios, outcome="pass"):
    """A discovered-test list with one test per scenario, and results giving each the same outcome."""
    discovered = [("m", "C", "test_scenario_" + scenario_slug(name)) for name in scenarios]
    results = {f"m.C.test_scenario_{scenario_slug(name)}": outcome for name in scenarios}
    for ids in LIMIT_TESTS.values():
        results.update({test_id: outcome for test_id in ids})
    return discovered, results


def line_for(lines, prefix):
    (found,) = [line for line in lines if line.startswith(prefix)]
    return found


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = parse_scenarios(SPEC.read_text())
        cls.readiness = parse_readiness(READINESS.read_text())

    def report(self, outcome="pass", full=None, scenarios=None, discovered_results=None):
        scenarios = self.scenarios if scenarios is None else scenarios
        discovered, results = discovered_results or synthetic(scenarios, outcome)
        return build_report(scenarios, discovered, results, self.readiness, full)

    def test_report_status_aggregation(self):
        for outcomes, expected in ((["pass", "pass"], "PASS"), (["pass"], "PASS"), (["pass", "fail"], "FAIL"),
                                   (["fail"], "FAIL"), (["skip", "skip"], "SKIP"), (["pass", "skip"], "SKIP"),
                                   ([None], "UNKNOWN"), ([], "UNKNOWN"), (["pass", None], "UNKNOWN"),
                                   (["fail", None], "FAIL"), (["skip", None], "UNKNOWN")):
            with self.subTest(outcomes=outcomes):
                self.assertEqual(aggregate(outcomes), expected)
        with self.subTest("per-scenario statuses from synthetic results"):
            discovered = [("m", "C", "test_scenario_alpha"), ("m", "C", "test_scenario_beta_one"),
                          ("m", "C", "test_scenario_beta_two"), ("m", "C", "test_scenario_gamma")]
            results = {"m.C.test_scenario_alpha": "pass", "m.C.test_scenario_beta_one": "pass",
                       "m.C.test_scenario_beta_two": "fail", "m.C.test_scenario_gamma": "skip"}
            table = scenario_statuses(["Alpha", "Beta", "Gamma", "Delta"], discovered, results)
            self.assertEqual({name: status for name, (status, _) in table.items()},
                             {"Alpha": "PASS", "Beta": "FAIL", "Gamma": "SKIP", "Delta": "UNKNOWN"})
            self.assertEqual(table["Beta"][1], ["m.C.test_scenario_beta_one", "m.C.test_scenario_beta_two"])
            self.assertEqual(table["Delta"][1], [])
        with self.subTest("the collector maps real unittest outcomes"):
            class Sample(unittest.TestCase):
                def test_pass(self):
                    pass

                def test_fail(self):
                    self.fail("x")

                def test_error(self):
                    raise RuntimeError("x")

                @unittest.skip("x")
                def test_skip(self):
                    pass

                def test_subtest(self):
                    with self.subTest("a"):
                        self.fail("inner")

            suite = unittest.TestSuite(Sample(name) for name in
                                       ("test_pass", "test_fail", "test_error", "test_skip", "test_subtest"))
            collector = Collector()
            with contextlib.redirect_stderr(io.StringIO()):
                suite.run(collector)
            by_name = {key.rsplit(".", 1)[1]: value for key, value in collector.outcomes.items()}
            self.assertEqual(by_name, {"test_pass": "pass", "test_fail": "fail", "test_error": "fail",
                                       "test_skip": "skip", "test_subtest": "fail"})
        with self.subTest("an all-pass run reports every scenario PASS; a skipped run reports SKIP, never PASS"):
            passing = self.report("pass")
            self.assertIn(f"Scenario totals: PASS {len(self.scenarios)}, FAIL 0, SKIP 0, UNKNOWN 0", passing)
            skipped = self.report("skip")
            self.assertIn(f"Scenario totals: PASS 0, FAIL 0, SKIP {len(self.scenarios)}, UNKNOWN 0", skipped)
            failing = self.report("fail")
            self.assertIn(f"Scenario totals: PASS 0, FAIL {len(self.scenarios)}, SKIP 0, UNKNOWN 0", failing)
            for line in skipped:
                if re.match(r"\d+\. ", line):
                    self.assertNotIn("| PASS", line)
        with self.subTest("E-17 needs the exact count, a passing run and byte-identical legacy tests"):
            full = {"ran": 784, "ran_line": "Ran 784 tests in 1.0s", "final_line": "OK", "exit": 0, "baseline": 661,
                    "new": 123, "legacy_identical": True}
            self.assertIn("| PRODUCED (offline fixture) |", line_for(self.report("pass", full), "E-17"))
            for change in ({"ran": 783}, {"final_line": "FAILED (failures=1)"}, {"legacy_identical": False},
                           {"baseline": None}):
                with self.subTest(change=change):
                    line = line_for(self.report("pass", {**full, **change}), "E-17")
                    self.assertIn("| NOT PRODUCED |", line)
            self.assertIn("| NOT PRODUCED |", line_for(self.report("pass", None), "E-17"))

    def test_report_resume_label_on_resume_scenarios_and_E06_E21(self):
        for outcome in ("pass", "fail", "skip"):
            lines = self.report(outcome)
            with self.subTest(outcome=outcome):
                for name in RESUME_SCENARIOS:
                    line = line_for(lines, next(f"{n}. {name} |" for n, s in enumerate(self.scenarios, 1)
                                                if s == name))
                    self.assertIn(f"| {RESUME}", line)
                for row, extra in (("E-06", ""), ("E-20", "resume part: "), ("E-21", "")):
                    line = line_for(lines, row + " |")
                    self.assertIn(extra + RESUME, line)
                    status_and_after = line.split(" | ", 2)
                    self.assertTrue(status_and_after[2].startswith(extra + RESUME), line)
                    # never a plain PRODUCED: the status is followed at once by the label
                    self.assertIsNone(re.match(rf"{row} \| PRODUCED \(offline fixture\) \| (?!{re.escape(extra + RESUME)})",
                                               line))
                non_resume = [line for line in lines if re.match(r"\d+\. ", line)
                              and not any(f". {name} |" in line for name in RESUME_SCENARIOS)]
                self.assertTrue(non_resume)
                self.assertTrue(all(RESUME not in line for line in non_resume))
        with self.subTest("the label appears in the repeated statements too"):
            self.assertTrue(any(RESUME in line for line in self.report("pass") if line.startswith("- ")))

    def test_report_e14_not_produced(self):
        for outcome in ("pass", "fail"):
            lines = self.report(outcome)
            with self.subTest(outcome=outcome):
                e14 = line_for(lines, "E-14 |")
                self.assertIn("| NOT PRODUCED (UNKNOWN) |", e14)
                self.assertNotIn("| PRODUCED", e14)
                self.assertIn("unwired", e14)
                for name in UNWIRED_SCENARIOS:
                    number = next(n for n, s in enumerate(self.scenarios, 1) if s == name)
                    line = line_for(lines, f"{number}. {name} |")
                    self.assertIn(f"| {UNWIRED}", line)  # also when the scenario test passes
                self.assertIn(UNWIRED, line_for(lines, "retries (2) |"))
        with self.subTest("a passing run still does not produce E-14, and prints the statement"):
            lines = self.report("pass")
            self.assertIn("| PASS | standalone API, unwired |", line_for(lines, "retries (2) |"))
            self.assertTrue(any(line.startswith("- E-14 is NOT PRODUCED (UNKNOWN)") for line in lines))
            self.assertIn(UNWIRED, line_for(lines, "E-19 |"))

    def test_report_parser_control(self):
        scenarios = ["Alpha one", "Beta two", "Gamma three"]
        discovered = [("m", "C", "test_scenario_alpha_one"), ("m", "C", "test_scenario_gamma_three")]
        results = {"m.C.test_scenario_alpha_one": "pass", "m.C.test_scenario_gamma_three": "pass"}
        lines = build_report(scenarios, discovered, results, self.readiness, None)
        beta = line_for(lines, "2. Beta two |")
        self.assertIn("| UNKNOWN |", beta)  # a scenario with a missing test is UNKNOWN
        self.assertNotIn("PASS", beta)
        self.assertIn("tests: (none)", beta)
        self.assertIn("Scenario totals: PASS 2, FAIL 0, SKIP 0, UNKNOWN 1", lines)
        with self.subTest("a mapped scenario that never produced a result is UNKNOWN, not PASS"):
            lines = build_report(["Alpha one"], [("m", "C", "test_scenario_alpha_one")], {}, self.readiness, None)
            self.assertIn("| UNKNOWN |", line_for(lines, "1. Alpha one |"))
        with self.subTest("evidence rows over missing scenarios are NOT PRODUCED, and E-16 counts what it reported"):
            self.assertIn("| NOT PRODUCED |", line_for(lines, "E-01 |"))
            self.assertIn("| PRODUCED (offline fixture) |", line_for(lines, "E-16 |"))
            self.assertIn("1 of 1 scenarios reported", line_for(lines, "E-16 |"))
        with self.subTest("the parser on the real specification returns the whole table"):
            self.assertGreaterEqual(len(self.scenarios), 71)
            self.assertEqual(self.scenarios[0], "Nomination provenance")
            self.assertEqual(self.scenarios[-1], "Regression")
        with self.subTest("U-01 to U-12 are each listed UNKNOWN with the readiness reason"):
            lines = self.report("pass")
            for number in range(1, 13):
                line = line_for(lines, f"U-{number:02d} |")
                self.assertIn("| UNKNOWN |", line)
                self.assertIn(self.readiness["U"][f"U-{number:02d}"][1][:30], line)

    def test_report_no_raw_logs_or_secret(self):
        class Noisy(unittest.TestCase):
            def test_leaks(self):
                print(FABRICATED_SECRET)
                print(FABRICATED_SECRET, file=sys.stderr)
                raise RuntimeError(FABRICATED_SECRET)

        shown = io.StringIO()
        with contextlib.redirect_stdout(shown), contextlib.redirect_stderr(shown):
            outcomes = run_suite(unittest.TestSuite([Noisy("test_leaks")]))
        self.assertEqual(shown.getvalue(), "")  # the runner swallowed everything the test printed
        self.assertEqual(list(outcomes.values()), ["fail"])
        lines = self.report("fail")
        everything = "\n".join(lines) + "\n".join(outcomes)
        self.assertNotIn(FABRICATED_SECRET, everything)
        allowed = re.compile(r"(PHASE 8 OFFLINE REPORT .*|== .* ==|- .*|\d+\. .* \| (PASS|FAIL|SKIP|UNKNOWN)( \| .*)?"
                             r" \| AC: .* \| tests: .*|Scenario totals: .*|E-\d\d \| .* \| .*|U-\d\d \| UNKNOWN \| .*"
                             r"|.* \| (PASS|FAIL|SKIP|UNKNOWN)( \| .*)? \| tests: .*|not run in this invocation .*|)")
        for line in lines:
            with self.subTest(line=line[:60]):
                self.assertIsNotNone(allowed.fullmatch(line), line)
        with self.subTest("the full-run lines are only the runner's own lines"):
            full = {"ran": 784, "ran_line": "Ran 784 tests in 1.0s", "final_line": "OK", "exit": 0, "baseline": 661,
                    "new": 123, "legacy_identical": True}
            lines = self.report("pass", full)
            self.assertIn("runner: Ran 784 tests in 1.0s", lines)
            self.assertIn("runner: OK", lines)


if __name__ == "__main__":
    unittest.main()
