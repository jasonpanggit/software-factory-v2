"""AC-315: the scenario coverage guard, the limit-test resolution guard and the Regression scenario tests
(plan 08-08, T310). Offline; fakes and fabricated values only.

Phase 8 delivers the nomination contract against fakes and is NOT a usable production nomination path
(P8-D1). The coverage guard fails if any scenario of the specification's Offline Fixture Scenarios table has
no test named by the scenario-slug rule; a scenario without a test is reported UNKNOWN, never PASS.
"""

import contextlib
import inspect
import io
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_TARGET, CheckoutMixin, FakePermissionReader, FakeProvider,
                                 fixture_allowlist_check, make_store)
from phase8_report import (AC_SCENARIOS, DERIVED_ROWS, EVIDENCE_ROWS, LIMIT_TESTS, ROW_SCENARIOS, SPEC, READINESS,
                           RESUME_SCENARIOS, UNKNOWN, UNKNOWN_ROWS, UNWIRED_SCENARIOS, Collector, aggregate,
                           discover_tests, parse_readiness, parse_scenarios, tests_for)
import _controller_claim
import _effect_checkpoint
import _nomination_store
from _effect_checkpoint import bind_digest, effect_checkpoint
from _intake_admission import REVISION, _valid_identity, identity

MINIMUM_SCENARIOS = 71
PRE_PHASE8_IDENTITY_KEYS = {"revision", "run", "grant", "action", "action_digest", "job", "issue", "issue_digest",
                            "repository", "operator", "checkout"}
LEGACY_KEYS = {"id", "issue", "title", "issue_url", "pr", "pr_url", "branch", "worktree", "stage", "round",
               "round_limit", "intake", "agents", "model_policy", "gate", "reviews", "cost_usd", "started",
               "ended"}


def legacy_issue(number):
    return {"number": number, "title": "Legacy fixture", "url": f"https://github.com/x/y/issues/{number}",
            "body": "A legacy fixture.", "author": {"login": "author"}, "comments": [], "state": "OPEN",
            "labels": []}


class Phase8ScenarioTests(CheckoutMixin, unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        _effect_checkpoint.reset()
        _controller_claim.reset_claim()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_effect_checkpoint.reset)
        self.addCleanup(_controller_claim.reset_claim)

    # ---- the coverage guards -------------------------------------------------------------------------

    def test_every_spec_scenario_has_a_test(self):
        scenarios = parse_scenarios(SPEC.read_text())
        # a sanity floor: a changed table format must fail here, never silently parse nothing
        self.assertGreaterEqual(len(scenarios), MINIMUM_SCENARIOS)
        self.assertEqual(len(scenarios), len(set(scenarios)))
        discovered = discover_tests()
        missing = [name for name in scenarios if not tests_for(name, discovered)]
        self.assertEqual(missing, [], "scenarios with no test named by the scenario-slug rule")
        with self.subTest("control: the parser and the slug rule on a synthetic table"):
            table = ("### Offline Fixture Scenarios\n\n| Scenario | Expected behavior for PASS |\n|---|---|\n"
                     "| Alpha one | x |\n| Beta-two! | y |\n\n## Next section\n| Not a scenario | z |\n")
            self.assertEqual(parse_scenarios(table), ["Alpha one", "Beta-two!"])
            fake = [("m", "C", "test_scenario_alpha_one"), ("m", "C", "test_scenario_alpha_one_extra"),
                    ("m", "C", "test_scenario_alpha_oneness"), ("m", "C", "test_scenario_beta_two")]
            self.assertEqual(tests_for("Alpha one", fake), ["m.C.test_scenario_alpha_one",
                                                             "m.C.test_scenario_alpha_one_extra"])
            self.assertEqual(tests_for("Beta-two!", fake), ["m.C.test_scenario_beta_two"])
            self.assertEqual(tests_for("Gamma three", fake), [])  # no test: never PASS
            self.assertEqual(aggregate(tests_for("Gamma three", fake)), UNKNOWN)
            self.assertEqual(parse_scenarios("no table here"), [])
            self.assertLess(len(parse_scenarios("no table here")), MINIMUM_SCENARIOS)
            self.assertEqual(parse_scenarios("### Offline Fixture Scenarios\n\nnothing\n"), [])
        with self.subTest("the acceptance-criterion map names only real scenarios and covers every scenario"):
            named = {name for names in AC_SCENARIOS.values() for name in names}
            self.assertEqual(sorted(named - set(scenarios)), [])
            self.assertEqual(sorted(set(scenarios) - named), [])
            self.assertEqual(sorted(AC_SCENARIOS), [f"AC-{number}" for number in range(301, 318)])
        with self.subTest("the evidence-row map covers E-01 to E-21 and names only real scenarios"):
            self.assertEqual(sorted(set(ROW_SCENARIOS) | set(DERIVED_ROWS)), list(EVIDENCE_ROWS))
            used = {name for names in ROW_SCENARIOS.values() for name in names}
            self.assertEqual(sorted(used - set(scenarios)), [])
            self.assertEqual(sorted(set(scenarios) - used), [])
            readiness = parse_readiness(READINESS.read_text())
            self.assertEqual(sorted(readiness["E"]), list(EVIDENCE_ROWS))
            self.assertEqual(sorted(readiness["U"]), list(UNKNOWN_ROWS))
        with self.subTest("the label constants name real scenarios"):
            self.assertEqual(sorted(set(RESUME_SCENARIOS + UNWIRED_SCENARIOS) - set(scenarios)), [])
            self.assertEqual(len(RESUME_SCENARIOS), 6)
            self.assertEqual(len(UNWIRED_SCENARIOS), 2)

    def test_limit_tests_resolve(self):
        declared = ("concurrency", "recovery attempts", "retries", "nomination record retention",
                    "tombstone ceiling with headroom", "clock-skew margin", "admission window", "audit retention",
                    "wake-up pass size", "queued-wait audit")
        self.assertEqual(len(LIMIT_TESTS), len(declared))
        for prefix in declared:
            with self.subTest(prefix):
                self.assertEqual(len([name for name in LIMIT_TESTS if name.startswith(prefix)]), 1)
        loader = unittest.defaultTestLoader
        for name, ids in LIMIT_TESTS.items():
            self.assertTrue(ids, name)
            for test_id in ids:
                with self.subTest(limit=name, test=test_id):
                    suite = loader.loadTestsFromName(test_id)
                    self.assertEqual(suite.countTestCases(), 1)
                    (loaded,) = list(_flatten(suite))
                    self.assertEqual(loaded.id(), test_id)  # a failed import would be a different id

    # ---- the Regression scenario: the new path is inactive -------------------------------------------------

    def test_scenario_regression_new_path_inactive_identity(self):
        run = {"id": "a" * 32, "grant": {"digest": "b" * 64, "target_job": "001-add-a-number"}, "issue": 301,
               "preflight": {"issue_digest": "c" * 64}, "repository": "o/r", "operator": "op",
               "checkout": "/tmp/checkout"}
        action = {"id": "d" * 32, "digest": "e" * 64}
        built = identity(run, action)  # no nomination exists anywhere in this call
        self.assertEqual(set(built), PRE_PHASE8_IDENTITY_KEYS)
        self.assertEqual(built["revision"], REVISION)
        self.assertTrue(_valid_identity(built))
        self.assertEqual(list(inspect.signature(identity).parameters), ["run", "action"])
        with self.subTest("a key beyond the pre-Phase-8 set is not a valid identity"):
            self.assertFalse(_valid_identity({**built, "nomination": "x"}))
            self.assertFalse(_valid_identity({key: value for key, value in built.items() if key != "operator"}))

    def test_scenario_regression_new_path_inactive_create_and_jobs(self):
        self.make_checkout()
        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))  # a copy this test loads itself
        create = namespace["cmd_create"]
        parameter = inspect.signature(create).parameters["nomination"]
        self.assertIsNone(parameter.default)
        self.assertEqual(parameter.kind, inspect.Parameter.KEYWORD_ONLY)
        create.__globals__["CONCURRENCY"] = 2  # through __globals__, never the returned dictionary
        try:
            with patch.object(_nomination_store, "gate_store", side_effect=AssertionError("no store")), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                create("401", issue=legacy_issue(401), operator_login="operator")
            job_id = output.getvalue().strip()
            self.assertEqual(job_id, "001-legacy-fixture")
            job = json.loads((self.jobs / job_id / "job.json").read_text())
            self.assertEqual(set(job), LEGACY_KEYS)  # no nomination and no admission key
            with self.subTest("all_jobs ignores factory/.local-state"):
                state = self.root / "factory" / ".local-state"
                (state / "jobs" / "999-state-junk").mkdir(parents=True)
                (state / "jobs" / "999-state-junk" / "job.json").write_text(json.dumps(
                    {"id": "999-state-junk", "issue": 9, "stage": "intake"}))
                (state / "nominations").mkdir()
                (state / "nominations" / "n-1-2-3.json").write_text("{}")
                self.assertEqual([item["id"] for item in namespace["all_jobs"]()], [job_id])
        finally:
            namespace["close_intake_locks"]()

    def test_scenario_regression_new_path_inactive_checkpoint(self):
        job = {"id": "001-legacy-fixture", "issue": 401, "stage": "intake"}  # no nomination marker
        digest = bind_digest("push", job["id"], {"label": "a"})
        provider, reader = FakeProvider(), FakePermissionReader("write")
        with self.subTest("not configured at all: the checkpoint is a no-op"):
            self.assertIsNone(effect_checkpoint(job, "push", digest, "before"))
        with self.subTest("configured: zero provider reads, zero permission reads, zero store reads"):
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            directory = Path(temp.name).resolve()
            store = make_store(directory, lambda: 1800000000, directory / ".creation.lock", directory / "jobs")
            _effect_checkpoint.configure(store, provider, reader, fixture_allowlist_check)
            with patch.object(type(store), "read_record", side_effect=AssertionError("no record read")), \
                    patch.object(type(store), "entries", side_effect=AssertionError("no entries read")):
                for phase in ("before", "confirm", "after"):
                    self.assertIsNone(effect_checkpoint(job, "push", digest, phase))
            self.assertEqual((provider.reads, reader.reads, reader.asked), (0, 0, []))
            self.assertFalse((directory / "authority").exists())
        with self.subTest("the label-queue regression pin from plan 08-02 still passes"):
            name = "test_nomination_provenance.ProvenanceTestCase.test_scenario_reaction_and_label_authority"
            collector = Collector()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                unittest.defaultTestLoader.loadTestsFromName(name).run(collector)
            self.assertEqual(collector.outcomes, {name: "pass"})


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


if __name__ == "__main__":
    unittest.main()
