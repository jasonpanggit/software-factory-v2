"""FIXTURE_ONLY: model publication with fabricated records and no live transport."""

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, dataclass, replace
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


@dataclass(frozen=True)
class Attempt:
    attempt_id: str = "fixture-1"
    repo: str = "fixture/probe"
    base: str = "a" * 40
    head: str = "b" * 40
    branch: str = "fixture-only/probe"
    digest: str = "c" * 64
    expiry: int = 100


APPROVED = Attempt()
UNKNOWN = "EFFECT_UNKNOWN_UNRECONCILED"
READ_LIMIT = 3


@dataclass(frozen=True)
class Pull:
    number: int = 7
    repo: str = APPROVED.repo
    base_repo: str = APPROVED.repo
    base: str = APPROVED.base
    head: str = APPROVED.head
    branch: str = APPROVED.branch
    draft: bool = True
    open: bool = True


class FakeProvider:
    canary = "fabricated-canary-not-a-credential"

    def __init__(self):
        self.base = APPROVED.base
        self.branch = None
        self.pull = None
        self.calls = []
        self.behavior = {}
        self.condition_available = True

    def perform(self, action, binding):
        self.calls.append(action)
        behavior = self.behavior.get(action)
        if behavior == "timeout-before":
            raise TimeoutError(self.canary)
        if action == "branch" and self.branch is None and self.base == binding.base:
            self.branch = binding.head
        elif action == "pr" and self.pull is None and self.branch == binding.head:
            self.pull = Pull()
        elif action == "close" and self.condition_available and self.pull == Pull():
            self.pull = replace(self.pull, open=False)
        elif (action == "delete" and self.condition_available and self.branch == binding.head
              and (self.pull is None or self.pull == Pull(open=False))):
            self.branch = None
        else:
            return False
        if behavior == "timeout-after":
            raise TimeoutError(self.canary)
        return True

    def lookup(self, action):
        if self.behavior.get("lookup") == "timeout":
            raise TimeoutError(self.canary)
        return self.branch if action in {"branch", "delete"} else self.pull


class Fixture:
    def __init__(self, journal, provider, clock):
        self.journal = journal
        self.provider = provider
        self.clock = clock
        self.state = json.loads(journal.read_text()) if journal.exists() else {}

    def save(self):
        temporary = self.journal.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state))
        temporary.replace(self.journal)

    def start(self, request):
        if (type(self.provider) is not FakeProvider or self.state or request != APPROVED
                or self.clock() >= APPROVED.expiry or self.provider.base != APPROVED.base
                or self.provider.branch is not None or self.provider.pull is not None):
            return "REFUSED"
        self.state = {"scope": "FIXTURE_ONLY", "binding": asdict(request), "effects": {}}
        self.save()
        for action in ("branch", "pr"):
            if self.clock() >= request.expiry:
                return "REFUSED"
            result = self.effect(action)
            if result != "CONFIRMED":
                return result
        return "FIXTURE_ONLY"

    def effect(self, action):
        effects = self.state["effects"]
        if action in effects:
            return "REFUSED"
        effects[action] = "INTENT"
        self.save()
        try:
            applied = self.provider.perform(action, APPROVED)
        except TimeoutError:
            return UNKNOWN
        if not applied:
            effects[action] = "REFUSED"
            self.save()
            return "REFUSED"
        if action == "delete":
            effects[action] = "CONFIRMED"
            self.save()
            return "CONFIRMED"
        return self.reconcile(action)

    def reconcile(self, action):
        effects = self.state.get("effects", {})
        if effects.get(action) != "INTENT" or type(self.provider) is not FakeProvider:
            return "REFUSED"
        reads = self.state.setdefault("reads", {})
        if reads.get(action, 0) >= READ_LIMIT:
            return UNKNOWN
        reads[action] = reads.get(action, 0) + 1
        self.save()
        try:
            observed = self.provider.lookup(action)
        except TimeoutError:
            return UNKNOWN
        expected = {"branch": APPROVED.head, "pr": Pull(), "close": Pull(open=False)}
        # Absence is not definitive readback of an uncertain deletion.
        if action not in expected or observed != expected[action]:
            return UNKNOWN
        effects[action] = "CONFIRMED"
        self.state.setdefault("observations", {})[action] = (
            asdict(observed) if isinstance(observed, Pull) else observed
        )
        self.save()
        return "CONFIRMED"

    def cleanup(self):
        effects = self.state.get("effects", {})
        if (type(self.provider) is not FakeProvider or not self.provider.condition_available
                or effects.get("branch") != "CONFIRMED"
                or effects.get("pr") not in {None, "CONFIRMED"}
                or effects.get("delete") is not None):
            return "CLEANUP_INCOMPLETE"
        if effects.get("pr") == "CONFIRMED" and effects.get("close") != "CONFIRMED":
            if self.effect("close") != "CONFIRMED":
                return "CLEANUP_INCOMPLETE"
        if self.effect("delete") != "CONFIRMED":
            return "CLEANUP_INCOMPLETE"
        return "FIXTURE_ONLY"


@dataclass(frozen=True)
class Run:
    event: str = "pull_request"
    repo: str = APPROVED.repo
    branch: str = APPROVED.branch
    head: str = APPROVED.head
    attempt: int = 1
    run_id: int = 19
    workflow_id: int = 8
    workflow_path: str = ".github/workflows/fixture.yml"
    blob: str = "d" * 40
    pull_number: int | None = 7
    state: str = "COMPLETED"


@dataclass(frozen=True)
class Job:
    run_id: int = 19
    attempt: int = 1
    key: str = "fixture"
    name: str = "required-check"
    check_id: int = 31


@dataclass(frozen=True)
class Check:
    check_id: int = 31
    head: str = APPROVED.head
    name: str = "required-check"
    app: int = 23
    conclusion: str | None = "SUCCESS"


def evidence(pull, runs, job, check):
    if (pull != Pull() or not isinstance(runs, (list, tuple)) or len(runs) != 1
            or not isinstance(runs[0], Run) or job != Job() or not isinstance(check, Check)):
        return ("REFUSED", "UNKNOWN")
    run, = runs
    expected = {
        "pull_request": Run(),
        "push": Run(event="push", pull_number=None),
    }
    if (run.event not in expected or replace(run, state="COMPLETED") != expected[run.event]
            or replace(check, conclusion="SUCCESS") != Check()):
        return ("REFUSED", "UNKNOWN")
    provenance = "PUSH_DIAGNOSTIC_ONLY" if run.event == "push" else "FIXTURE_ONLY"
    conclusion = (check.conclusion if run.state == "COMPLETED"
                  and check.conclusion in {"SUCCESS", "FAILURE"} else "HOLD")
    return (provenance, conclusion)


class PublisherFixtureTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.journal = Path(folder.name) / "journal.json"
        self.provider = FakeProvider()
        self.fixture = self.reopen()

    def reopen(self):
        return Fixture(self.journal, self.provider, lambda: 99)

    def quiet_result(self, operation, *args):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = operation(*args)
        self.assertEqual(output.getvalue(), "")
        self.assertNotIn(self.provider.canary, result)
        self.assertNotIn(self.provider.canary, self.journal.read_text())
        return result

    def test_approval_and_provider_are_required_before_effect(self):
        for field in ("attempt_id", "repo", "base", "head", "branch", "digest"):
            with self.subTest(field=field):
                self.assertEqual(self.fixture.start(replace(APPROVED, **{field: "wrong"})), "REFUSED")
        self.assertEqual(Fixture(self.journal, None, lambda: 0).start(APPROVED), "REFUSED")
        self.assertEqual(Fixture(self.journal, self.provider, lambda: 100).start(APPROVED), "REFUSED")
        self.provider.base = "changed"
        self.assertEqual(self.fixture.start(APPROVED), "REFUSED")
        self.assertEqual(self.provider.calls, [])
        self.assertFalse(self.journal.exists())

    def test_expiry_between_effects_stops_pr_creation_but_allows_bound_cleanup(self):
        seconds = iter((98, 99, 100))
        fixture = Fixture(self.journal, self.provider, lambda: next(seconds))
        self.assertEqual(fixture.start(APPROVED), "REFUSED")
        self.assertEqual(self.provider.calls, ["branch"])
        self.assertEqual(self.reopen().cleanup(), "FIXTURE_ONLY")
        self.assertEqual(self.provider.calls, ["branch", "delete"])

    def test_visible_unknown_pr_is_reconciled_without_replay(self):
        provider = self.provider
        provider.behavior["pr"] = "timeout-after"
        self.assertEqual(self.quiet_result(self.fixture.start, APPROVED), UNKNOWN)
        fixture = self.reopen()
        self.assertEqual(fixture.start(APPROVED), "REFUSED")
        self.assertEqual(fixture.cleanup(), "CLEANUP_INCOMPLETE")
        self.assertEqual(self.quiet_result(fixture.reconcile, "pr"), "CONFIRMED")
        self.assertEqual(provider.calls, ["branch", "pr"])

    def test_absent_or_unavailable_pr_does_not_allow_branch_deletion(self):
        self.provider.behavior["pr"] = "timeout-before"
        self.assertEqual(self.quiet_result(self.fixture.start, APPROVED), UNKNOWN)
        fixture = self.reopen()
        for pull, behavior in ((None, None), (Pull(head="different"), None), (None, "timeout")):
            with self.subTest(pull=pull, behavior=behavior):
                self.provider.pull = pull
                self.provider.behavior["lookup"] = behavior
                self.assertEqual(self.quiet_result(fixture.reconcile, "pr"), UNKNOWN)
                self.assertEqual(fixture.cleanup(), "CLEANUP_INCOMPLETE")
        self.assertEqual(self.provider.calls, ["branch", "pr"])

    def test_cleanup_closes_then_deletes_confirmed_resources(self):
        self.assertEqual(self.fixture.start(APPROVED), "FIXTURE_ONLY")
        self.assertEqual(self.fixture.cleanup(), "FIXTURE_ONLY")
        state = self.reopen().state
        self.assertEqual(state["observations"]["pr"]["head"], APPROVED.head)
        self.assertFalse(state["observations"]["close"]["open"])
        self.assertIsNone(self.provider.branch)
        self.assertEqual(self.provider.calls, ["branch", "pr", "close", "delete"])

    def test_uncertain_delete_is_not_replayed_even_if_ref_disappears(self):
        self.assertEqual(self.fixture.start(APPROVED), "FIXTURE_ONLY")
        self.provider.behavior["delete"] = "timeout-after"
        self.assertEqual(self.quiet_result(self.fixture.cleanup), "CLEANUP_INCOMPLETE")
        fixture = self.reopen()
        self.assertIsNone(self.provider.branch)
        self.assertEqual(fixture.reconcile("delete"), UNKNOWN)
        self.assertEqual(fixture.cleanup(), "CLEANUP_INCOMPLETE")
        self.assertEqual(self.provider.calls, ["branch", "pr", "close", "delete"])

    def test_unavailable_cleanup_condition_does_not_issue_writes(self):
        self.assertEqual(self.fixture.start(APPROVED), "FIXTURE_ONLY")
        self.provider.condition_available = False
        self.assertEqual(self.reopen().cleanup(), "CLEANUP_INCOMPLETE")
        self.assertEqual(self.provider.pull, Pull())
        self.assertEqual(self.provider.branch, APPROVED.head)
        self.assertEqual(self.provider.calls, ["branch", "pr"])

    def test_unknown_close_reconciles_before_branch_deletion(self):
        self.assertEqual(self.fixture.start(APPROVED), "FIXTURE_ONLY")
        self.provider.behavior["close"] = "timeout-after"
        self.assertEqual(self.quiet_result(self.fixture.cleanup), "CLEANUP_INCOMPLETE")
        fixture = self.reopen()
        self.assertEqual(fixture.cleanup(), "CLEANUP_INCOMPLETE")
        self.assertEqual(fixture.reconcile("close"), "CONFIRMED")
        self.assertEqual(fixture.cleanup(), "FIXTURE_ONLY")
        self.assertEqual(self.provider.calls, ["branch", "pr", "close", "delete"])

    def test_unknown_branch_consumes_attempt_and_persists_read_budget(self):
        self.provider.behavior["branch"] = "timeout-before"
        self.assertEqual(self.fixture.start(APPROVED), UNKNOWN)
        for _ in range(READ_LIMIT):
            self.assertEqual(self.reopen().reconcile("branch"), UNKNOWN)
        self.provider.branch = APPROVED.head
        fixture = self.reopen()
        self.assertEqual(fixture.reconcile("branch"), UNKNOWN)
        self.assertEqual(fixture.start(APPROVED), "REFUSED")
        self.assertEqual(self.provider.calls, ["branch"])

    def test_cleanup_refuses_changed_head_and_does_not_repeat_writes(self):
        self.assertEqual(self.fixture.start(APPROVED), "FIXTURE_ONLY")
        self.provider.branch = "replacement"
        self.assertEqual(self.fixture.cleanup(), "CLEANUP_INCOMPLETE")
        self.assertFalse(self.provider.pull.open)
        self.assertEqual(self.provider.branch, "replacement")
        self.assertEqual(self.reopen().cleanup(), "CLEANUP_INCOMPLETE")
        self.assertEqual(self.provider.calls, ["branch", "pr", "close", "delete"])

    def test_exact_head_evidence_and_diagnostic_push(self):
        self.assertEqual(evidence(Pull(), [Run()], Job(), Check()), ("FIXTURE_ONLY", "SUCCESS"))
        push = Run(event="push", pull_number=None)
        self.assertEqual(evidence(Pull(), [push], Job(), Check()), ("PUSH_DIAGNOSTIC_ONLY", "SUCCESS"))
        for status in ("FAILURE", "QUEUED", "PENDING", "ACTION_REQUIRED", None):
            result = evidence(Pull(), [Run()], Job(), replace(Check(), conclusion=status))
            self.assertEqual(result, ("FIXTURE_ONLY", "FAILURE" if status == "FAILURE" else "HOLD"))
        for state in ("QUEUED", "PENDING", "ACTION_REQUIRED"):
            self.assertEqual(evidence(Pull(), [replace(Run(), state=state)], Job(), Check()),
                             ("FIXTURE_ONLY", "HOLD"))

    def test_mismatched_or_ambiguous_provider_evidence_is_refused(self):
        for run in (Run(), Run(event="push", pull_number=None)):
            for records in (
                (replace(Pull(), repo="fork/probe"), [run], Job(), Check()),
                (Pull(), [run, run], Job(), Check()),
                (Pull(), [replace(run, attempt=2)], Job(), Check()),
                (Pull(), [replace(run, blob="different")], Job(), Check()),
                (Pull(), [replace(run, branch="different")], Job(), Check()),
                (Pull(), [replace(run, pull_number=None if run.pull_number else 7)], Job(), Check()),
                (Pull(), [replace(run, event="workflow_dispatch")], Job(), Check()),
                (Pull(), [run], replace(Job(), check_id=32), Check()),
                (Pull(), [run], replace(Job(), run_id=20), Check()),
                (Pull(), [run], Job(), replace(Check(), head="merge-sha")),
                (Pull(), [run], Job(), replace(Check(), app=24)),
                (Pull(), [run], None, Check()),
                (Pull(), [run], Job(), None),
                (Pull(), None, Job(), Check()),
            ):
                with self.subTest(records=records):
                    self.assertEqual(evidence(*records), ("REFUSED", "UNKNOWN"))
