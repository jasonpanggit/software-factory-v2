"""AC-311: the bounded retry budget, a STANDALONE and UNWIRED API (plan 08-07, T308).

Offline; fakes and fabricated values only. UNWIRED BY MAINTAINER DECISION (P8-D3): no module under
factory/bin imports the budget (an AST test keeps it that way), so these tests are evidence of an API
CONTRACT only, not of a wired retry. Evidence row E-14 is NOT PRODUCED (UNKNOWN). The classification of real
GitHub failures is UNKNOWN (U-08). No abandon and no counter reset exist (P8-D3; P-03(b) stays open). A
recorded create is never retried: require_first_creation is unchanged (the DR-12 tension is flagged in the
SUMMARY, not solved here).
"""

import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_TARGET, ROOT, FixtureLimits, fixture_authorizer, imported_modules,
                                 offline_effect_guard)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _effect_checkpoint
import _effect_fence
import _nomination_store
from _effect_checkpoint import bind_digest, effect_name
from _effect_fence import AttemptRegistry
from _nomination_authority import STARTED, UNKNOWN
from _nominated_runner import UncertainAction
from _retry_budget import NOT_ELIGIBLE, RETRY_ELIGIBLE, RetryBudget, RetryError, classify
from _validation_state import PreDispatchRefused, ValidationError, require_first_creation

LIMIT = FixtureLimits.retry_limit


class ReadBack:
    def __init__(self, answer):
        self.answer = answer

    def __call__(self, effect):
        return self.answer


class RetryTestCase(unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        _effect_checkpoint.reset()
        _controller_claim.reset_claim()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_effect_checkpoint.reset)
        self.addCleanup(_controller_claim.reset_claim)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    def setup_job(self):
        box = Sandbox(self, "box")
        job, _ = box.add_job(0)
        box.authority.load(job)
        box.registry = AttemptRegistry(box.directory)
        box.budget = self.budget_for(box)
        return box, job

    @staticmethod
    def budget_for(box):
        return RetryBudget(box.directory, box.authority, box.registry, retry_limit=LIMIT)

    @staticmethod
    def name(job, effect_class="push", label="a"):
        return effect_name(effect_class, bind_digest(effect_class, job["id"], {"label": label}))

    def begin(self, box, job, name):
        box.authority.begin_effect(job, name, revision=box.authority.load(job)["revision"])

    def retry_files(self, box):
        directory = box.directory / "retry"
        return {path.name: path.read_bytes() for path in sorted(directory.iterdir())} if directory.exists() else {}

    def test_scenario_bounded_retry(self):
        box, job = self.setup_job()
        name = self.name(job)
        refused = PreDispatchRefused("a read-only guard stopped the action")
        self.assertEqual(LIMIT, 2)
        with self.subTest("a PreDispatchRefused is retry-eligible up to the declared limit; each retry has a new identity"):
            self.assertEqual(classify(refused), RETRY_ELIGIBLE)
            first = box.budget.take(job, name, refused)
            second = box.budget.take(job, name, refused)
            self.assertNotEqual(first, second)
            self.assertEqual((box.registry.status(job, first), box.registry.status(job, second)), ("issued", "issued"))
            self.assertEqual((box.budget.used(job, name), box.registry.attempt_counter(job)), (2, 2))
        with self.subTest("the third is refused and nothing is spent"):
            files = self.retry_files(box)
            with self.assertRaises(RetryError) as caught:
                box.budget.take(job, name, refused)
            self.assertEqual(caught.exception.category, "retry limit reached")
            self.assertEqual((box.budget.used(job, name), box.registry.attempt_counter(job)), (2, 2))
            self.assertEqual(self.retry_files(box), files)
        other = self.name(job, "pr_create")
        for label, error in (("UncertainAction", UncertainAction("uncertain")),
                             ("a generic ValidationError", ValidationError("generic")),
                             ("a timeout", TimeoutError("fabricated timeout")),
                             ("an unavailable read-back", "unavailable"),
                             ("no error at all", None)):
            with self.subTest(never_eligible=label):
                self.assertEqual(classify(error), NOT_ELIGIBLE)
                with self.assertRaises(RetryError) as caught:
                    box.budget.take(job, other, error)
                self.assertEqual(caught.exception.category, "not retry-eligible")
                self.assertEqual((box.budget.used(job, other), box.registry.attempt_counter(job)), (0, 2))
        for status, mark in (("started", None), ("unknown", box.authority.mark_unknown)):
            with self.subTest(ambiguous_effect=status):
                ambiguous = self.name(job, "merge", status)
                self.begin(box, job, ambiguous)
                if mark:
                    mark(job, ambiguous, revision=box.authority.load(job)["revision"])
                self.assertEqual(box.authority.load(job)["ledger"][ambiguous], STARTED if mark is None else UNKNOWN)
                with self.assertRaises(RetryError) as caught:
                    box.budget.take(job, ambiguous, refused)
                self.assertEqual(caught.exception.category, "ambiguous effect")
                self.assertEqual((box.budget.used(job, ambiguous), box.registry.attempt_counter(job)), (0, 2))
        with self.subTest("without the claim nothing is spent"):
            _controller_claim.reset_claim()
            with self.assertRaises(RetryError) as caught:
                box.budget.take(job, other, refused)
            self.assertEqual(caught.exception.category, "claim not held")
            self.assertEqual(box.budget.used(job, other), 0)
        with self.subTest("the limit must be a declared finite positive integer"):
            for bad in (0, -1, None, "2", 2.0, True):
                with self.assertRaises(RetryError):
                    RetryBudget(box.directory, box.authority, box.registry, retry_limit=bad)

    def test_scenario_retry_count_across_restart(self):
        box, job = self.setup_job()
        name = self.name(job)
        refused = PreDispatchRefused("a read-only guard stopped the action")
        box.budget.take(job, name, refused)
        with self.subTest("at the limit minus one, across a restart"):
            box.restart()
            box.registry = AttemptRegistry(box.directory)
            self.assertEqual(self.budget_for(box).used(job, name), 1)
        # A forked child takes the second retry in a fresh controller epoch and exits abruptly, with no cleanup.
        _controller_claim.reset_claim()
        pid = os.fork()
        if pid == 0:
            code = 2
            try:
                _controller_claim.acquire(box.directory, FIXTURE_TARGET, "fixture-controller-2", clock=box.clock,
                                          authorizer=fixture_authorizer)
                child = RetryBudget(box.directory, box.authority, AttemptRegistry(box.directory), retry_limit=LIMIT)
                child.take(job, name, refused)
                code = 0
            except BaseException:
                code = 3
            finally:
                os._exit(code)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 0)
        _controller_claim.acquire(box.directory, FIXTURE_TARGET, "fixture-controller-3", clock=box.clock,
                                  authorizer=fixture_authorizer)
        for label in ("at the limit, in new objects after the abrupt exit", "beyond the limit",
                      "after another restart"):
            with self.subTest(label):
                if label == "after another restart":
                    box.restart()
                    box.registry = AttemptRegistry(box.directory)
                budget = self.budget_for(box)
                self.assertEqual(budget.used(job, name), LIMIT)  # neither reset nor lost
                with self.assertRaises(RetryError) as caught:
                    budget.take(job, name, refused)
                self.assertEqual(caught.exception.category, "retry limit reached")
                self.assertEqual(budget.used(job, name), LIMIT)

    def test_retry_reconcile_consumes_nothing(self):
        box, job = self.setup_job()
        name, escaped = self.name(job), self.name(job, "merge")
        refused = PreDispatchRefused("a read-only guard stopped the action")
        box.budget.take(job, name, refused)
        self.begin(box, job, escaped)
        for answer in ("absent", "unavailable", "completed"):
            with self.subTest(read_back=answer):
                counters = (self.retry_files(box), box.budget.used(job, name), box.budget.used(job, escaped),
                            box.registry.attempt_counter(job), (box.directory / "fence" / f"i-{job['id']}.json").read_bytes())
                _effect_fence.reconcile(box.authority, job, escaped, ReadBack(answer), clock=box.clock)
                after = (self.retry_files(box), box.budget.used(job, name), box.budget.used(job, escaped),
                         box.registry.attempt_counter(job), (box.directory / "fence" / f"i-{job['id']}.json").read_bytes())
                self.assertEqual(after, counters)  # no retry spent, no identity issued

    def test_retry_never_applies_to_create_pin(self):
        """A pin of EXISTING behavior (true at HEAD by design); it guards against a change."""
        history = [{"operation": "preflight", "outcome": "confirmed"},
                   {"operation": "create", "outcome": "refused"}]
        with self.subTest("a recorded create, even a pre-dispatch refusal, is refused: do not replay"):
            run = {"history": history}
            with self.assertRaises(ValidationError) as caught:
                require_first_creation(run, "create")
            self.assertIn("do not replay", str(caught.exception))
            self.assertEqual(classify(PreDispatchRefused("refused create")), RETRY_ELIGIBLE)  # eligibility is not permission
            self.assertEqual(run, {"history": history})
        with self.subTest("a first create and every other operation are not affected"):
            self.assertIsNone(require_first_creation({"history": history[:1]}, "create"))
            self.assertIsNone(require_first_creation({"history": history}, "merge"))
        with self.subTest("an invalid history is refused too"):
            with self.assertRaises(ValidationError):
                require_first_creation({"history": [{"outcome": "refused"}]}, "create")

    def test_retry_budget_is_unwired(self):
        """One consumer only: job takes ordinary-job retries (D-11). The nomination RetryBudget stays unused."""
        def references(source):
            tree = ast.parse(source)
            found = [name for name in imported_modules(source) if name == "_retry_budget"]
            found += [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                      and node.value == "_retry_budget"]
            return found

        files = sorted(path for path in (ROOT / "factory" / "bin").iterdir()
                       if path.is_file() and (path.suffix == ".py" or path.name == "job"))
        self.assertIn("job", [path.name for path in files])
        self.assertIn("_retry_budget.py", [path.name for path in files])
        for path in files:
            if path.name != "_retry_budget.py":
                expected = ["_retry_budget"] if path.name == "job" else []
                self.assertEqual(references(path.read_text()), expected, path.name)
        for control in ("import _retry_budget\n", "from _retry_budget import RetryBudget\n",
                        "def lazy():\n    from _retry_budget import classify\n",
                        "import importlib\nimportlib.import_module('_retry_budget')\n"):
            with self.subTest(control=control):
                self.assertNotEqual(references(control), [])


if __name__ == "__main__":
    unittest.main()
