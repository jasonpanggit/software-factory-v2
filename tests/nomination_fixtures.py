"""Offline fixtures for the Phase 8 nomination tests. Fakes and fabricated values only.

Nothing here touches a network, a model, GitHub or the real factory tree: every
test injects a temporary directory. The acceptance supplier below is TESTS ONLY
(P8-D1): no production default and no production comment-to-acceptance mapping
exists.
"""

import ast
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
import _intake_admission
import _controller_claim
import _nominated_executor as executor
import _nomination_authority
import _nomination_store
import _state_genesis
from _config import load_config, nominated_policy
from _effect_fence import FenceDescription, fence_evidence, transfer_authorizer
from _intake_admission import REVISION
from _nomination_provenance import validate_event
from _nomination_store import Limits, NominationStore
from _nominated_grant import ROLE_FLAGS, pinned_inputs
from _nominated_runner import drive, execute
from _nominated_validation import ACCEPTED_STEPS, ORDINARY_APPROVALS, context as validation_context
from _proof import evidence_digest
from _validation_state import ORDINARY, PreDispatchRefused, ValidationError, model_binding, new_run, read_run
from nominated_validation import create
from test_nominated_integration import offline_effect_guard

# ---- declared clock, identifiers and finite limits (plan 08-01 context table) ----

FIXTURE_EPOCH = 1800000000
REPOSITORY_ID = 9001
FIRST_ISSUE = 301
FIRST_COMMENT = 5001
FIRST_ACTOR = 7001
REPOSITORY = "jasonpanggit/software-factory-v2-sandbox"
FABRICATED_SECRET = "fixture-secret-not-a-real-credential-0000"
FIXTURE_ALLOWLIST = frozenset({"fixture-actor-7001", "fixture-actor-7002"})


class FixtureLimits:
    """The declared fixture values. Fixture choices, not live configuration."""

    concurrency = 1
    window_seconds = 900
    skew_margin_seconds = 60
    retention_seconds = 300
    tombstone_ceiling = 6
    resume_headroom = 2
    audit_retention = 8
    recovery_attempts_per_job = 3
    retry_limit = 2
    wake_up_nominations_per_pass = 3
    wake_up_passes = 1
    wake_up_scan_deadline_seconds = 30
    long_wait_audit_seconds = 600

    STORE_FIELDS = ("window_seconds", "skew_margin_seconds", "retention_seconds", "tombstone_ceiling",
                    "resume_headroom", "audit_retention", "concurrency")

    @classmethod
    def store_values(cls, **overrides):
        values = {name: getattr(cls, name) for name in cls.STORE_FIELDS}
        values.update(overrides)
        return values

    @classmethod
    def limits(cls, **overrides):
        return Limits(**cls.store_values(**overrides))


def scenario_slug(name):
    """Lower-case, collapse every run of non-alphanumerics to one underscore, trim."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


# ---- module import direction (lowest first; a module imports only lower ranks) ----

MODULE_RANKS = {
    "_validation_state": 0, "_intake_admission": 0,  # existing foundation modules
    "_state_genesis": 1,
    "_nomination_provenance": 2,
    "_nomination_store": 3,
    "_nomination_authority": 4,
    "_controller_claim": 5,
    "_effect_fence": 6,
    "_effect_checkpoint": 7,
    "_recovery_gate": 8,
    "_retry_budget": 9,
    "_nomination_queue": 10,
}
PHASE8_NAME = re.compile(r"_nomination_[a-z_]+|_controller_claim|_effect_[a-z_]+|_state_genesis|_recovery_gate"
                         r"|_retry_budget")
# job and _nominated_runner are the only existing modules that may import Phase 8 modules.
PHASE8_IMPORTERS = frozenset({"job", "_nominated_runner"})
FORBIDDEN_IMPORTS = frozenset({"socket", "urllib", "http", "requests", "subprocess"})
ACCEPTANCE_KEYS = frozenset({"decision", "reference", "risk", "surfaces"})


def phase8_module_names(directory=None):
    """The Phase 8 modules that exist now (later plans add more; the scans check what exists)."""
    directory = Path(directory) if directory else ROOT / "factory" / "bin"
    return sorted(path.stem for path in directory.glob("*.py") if PHASE8_NAME.fullmatch(path.stem))


def imported_modules(source):
    """Top-level module names imported anywhere in the source (function bodies included)."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def import_direction_violations(name, source):
    """Violations for one module: a Phase 8 module may import only strictly lower ranks, and
    every other module outside PHASE8_IMPORTERS may import no Phase 8 module of rank above 0."""
    imported = imported_modules(source)
    if name in MODULE_RANKS:
        own = MODULE_RANKS[name]
        # Rank 0 modules are the existing foundation: they may import each other, never a Phase 8 module.
        return [f"{name} imports {other}" for other in sorted(imported)
                if MODULE_RANKS.get(other, 0) > 0 and MODULE_RANKS[other] >= own]
    if name in PHASE8_IMPORTERS:
        return []
    return [f"{name} imports {other}" for other in sorted(imported)
            if MODULE_RANKS.get(other, 0) > 0]


def offline_violations(source):
    """Network, subprocess and environment reads in a source (AST scan)."""
    found = [f"imports {name}" for name in sorted(imported_modules(source) & FORBIDDEN_IMPORTS)]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv", "environb"):
            found.append(f"reads {node.attr}")
        elif isinstance(node, ast.Name) and node.id in ("environ", "getenv"):
            found.append(f"reads {node.id}")
        elif isinstance(node, ast.ImportFrom) and any(a.name in ("environ", "getenv") for a in node.names):
            found.append("imports environment access")
    return found


def acceptance_source_violations(source):
    """A reference to the fixture supplier, or a dict literal with exactly the accepted_intake keys."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name) and node.id == "FixtureAcceptanceSupplier":
            found.append("references FixtureAcceptanceSupplier")
        elif isinstance(node, ast.Attribute) and node.attr == "FixtureAcceptanceSupplier":
            found.append("references FixtureAcceptanceSupplier")
        elif isinstance(node, ast.alias) and node.name == "FixtureAcceptanceSupplier":
            found.append("imports FixtureAcceptanceSupplier")
        elif isinstance(node, ast.Dict) and all(isinstance(key, ast.Constant) for key in node.keys if key):
            if {key.value for key in node.keys if key} == ACCEPTANCE_KEYS and None not in node.keys:
                found.append("builds the acceptance dict")
    return found


class FixtureClock:
    """Injected callable returning integer seconds; only tests advance it."""

    def __init__(self, start=FIXTURE_EPOCH):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class ProviderUnavailable(Exception):
    pass


class FakeProvider:
    """A fake comment provider with edit, delete and post hooks and a post count."""

    def __init__(self):
        self.comments = {}
        self.unavailable = False
        self.posts = []
        self.reads = 0
        self.requested = []  # spy: every comment id a re-fetch asked for, in order

    def seed(self, comment_id=FIRST_COMMENT, *, issue=FIRST_ISSUE, author=FIRST_ACTOR, body="/factory run",
             created_at=FIXTURE_EPOCH, updated_at=None, repository_id=REPOSITORY_ID, is_pull_request=False):
        self.comments[comment_id] = {
            "id": comment_id, "repository_id": repository_id, "issue_number": issue, "author_id": author,
            "body": body, "created_at": created_at,
            "updated_at": created_at if updated_at is None else updated_at, "is_pull_request": is_pull_request}

    def get_comment(self, repository_id, comment_id):
        self.reads += 1
        self.requested.append(comment_id)
        if self.unavailable:
            raise ProviderUnavailable("fixture provider is unavailable")
        return dict(self.comments[comment_id])

    def edit(self, comment_id, body, updated_at):
        self.comments[comment_id].update(body=body, updated_at=updated_at)

    def delete(self, comment_id):
        del self.comments[comment_id]

    def post(self, body):
        self.posts.append(body)


class FakePermissionReader:
    """Returns a role string, nothing, or raises."""

    def __init__(self, role="write", error=None):
        self.role, self.error, self.reads = role, error, 0
        self.asked = []  # spy: every actor id this reader was asked about

    def permission(self, repository_id, actor_id):
        self.reads += 1
        self.asked.append(actor_id)
        if self.error is not None:
            raise self.error
        return self.role


def fixture_actor(actor_id):
    return f"fixture-actor-{actor_id}"


def fixture_allowlist_check(actor_id):
    return fixture_actor(actor_id) in FIXTURE_ALLOWLIST


def created_event(comment_id=FIRST_COMMENT, *, issue=FIRST_ISSUE, actor=FIRST_ACTOR,
                  repository_id=REPOSITORY_ID):
    """The untrusted pointer an event delivers."""
    return {"event": "issue_comment", "action": "created", "comment_id": comment_id,
            "repository_id": repository_id, "issue_number": issue, "actor_id": actor}


TARGET_FIXTURE = {"repository_id": REPOSITORY_ID}


def rejection_category(event, provider, reader, allowlist_check=fixture_allowlist_check, target=None):
    """Run the real validator and return the fixed category it rejected with.

    Raises AssertionError when the request was NOT rejected (a nomination came back).
    """
    from _nomination_provenance import Rejected
    try:
        nomination = validate_event(event, provider, reader, allowlist_check,
                                    TARGET_FIXTURE if target is None else target)
    except Rejected as rejected:
        return rejected.category
    raise AssertionError(f"expected a rejection, got a nomination {nomination.key}")


def fixture_nomination(comment_id=FIRST_COMMENT, *, issue=FIRST_ISSUE, actor=FIRST_ACTOR,
                       created_at=FIXTURE_EPOCH, provider=None, role="write"):
    """A bound Nomination produced through the real validator against fakes."""
    provider = provider or FakeProvider()
    provider.seed(comment_id, issue=issue, author=actor, created_at=created_at)
    return validate_event(created_event(comment_id, issue=issue, actor=actor), provider,
                          FakePermissionReader(role), fixture_allowlist_check,
                          {"repository_id": REPOSITORY_ID})


class FixtureAcceptanceSupplier:
    """TESTS ONLY (P8-D1). Supplies the acceptance a maintainer would record; no
    mapping from a comment to risk or surfaces exists in production."""

    def __call__(self, nomination=None):
        return {"decision": "ACCEPT", "reference": "maintainer-nomination", "risk": "low", "surfaces": []}


@contextmanager
def creation_lock(path):
    """A real blocking flock on a real file, like the factory creation lock."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o666)
    handle = os.fdopen(fd, "a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield handle
    finally:
        handle.close()


def fixture_claim_check():
    """A store-level test double for the claim check (the store takes a callable and never imports
    the claim module). Stores built by make_store get it so the earlier modules' direct admit calls
    keep their meaning; tests of the real claim pass the real require_held or build the store with
    claim_check=None (which defers every admission)."""
    return None


_KEEP = object()


def ensure_genesis(state_root, clock=None):
    """Explicitly initialize the local state genesis for `state_root` (TEST SETUP ONLY: no production
    code path creates it). Idempotent for the fixture's own restarts: an existing record is left
    untouched. A test that wants genesis LOST deletes the record afterwards and never calls this again
    for that root (or builds its store with genesis=False)."""
    try:
        _state_genesis.create_genesis(state_root, FIXTURE_TARGET, clock=clock or FixtureClock())
    except _state_genesis.GenesisError as error:
        if error.category != "already exists":
            raise


def genesis_id_of(state_root):
    """The id of the explicitly initialized genesis for `state_root`, or None when there is none or it is
    unusable (TEST SETUP ONLY; read-only, never creates)."""
    try:
        return _state_genesis.verify(state_root, FIXTURE_TARGET)["genesis_id"]
    except _state_genesis.GenesisError:
        return None


def make_store(directory, clock, lock_path, jobs_dir, *, claim_check=_KEEP, configured_concurrency=_KEEP,
               genesis=True, **overrides):
    if claim_check is _KEEP:
        claim_check = fixture_claim_check
    if configured_concurrency is _KEEP:
        configured_concurrency = overrides.get("concurrency", FixtureLimits.concurrency)
    if genesis:
        ensure_genesis(directory)
    store = NominationStore(Path(directory) / "nominations", FixtureLimits.limits(**overrides), clock,
                            lock_path, jobs_dir, claim_check=claim_check,
                            configured_concurrency=configured_concurrency,
                            # G5: every fixture store is bound to the fixture target (the production
                            # constructor is always given the target the claim was acquired for).
                            claim_target=FIXTURE_TARGET,
                            genesis_check=(lambda: _state_genesis.verify(directory, FIXTURE_TARGET)["genesis_id"])
                            if genesis else None)
    if genesis:
        # Test setup only: the explicit initialization step also stamps the store header (idempotent for
        # the fixture's own restarts). No production code path stamps or creates anything.
        store.stamp_genesis(genesis_id_of(directory))
    return store


FIXTURE_TARGET = {"repository_id": REPOSITORY_ID, "repository": REPOSITORY}
FIXTURE_CONTROLLER = "fixture-controller-1"


def fixture_authorizer(previous, controller_id):
    """The transfer authorizer fixtures use when a state root was claimed before (a restart)."""
    return True


class FakeFence:
    """A FAKE fence observation (plan 08-05). It reports whether the old path is excluded as True,
    False or unknown (None) and records every epoch it was asked about. It is not a fence: DR-06
    is UNRESOLVED and no real mechanism exists."""

    def __init__(self, excluded=None):
        self.excluded = excluded
        self.asked = []

    def describe(self, previous):
        self.asked.append(previous["epoch"])
        return FenceDescription(epoch=previous["epoch"], excluded=self.excluded)

    def authorizer(self):
        """The authorizer a caller hands to the claim: it consults this fake with the very record
        the claim is replacing, then applies the plan's authorize_transfer rule."""
        def authorizer(previous, controller_id):
            return transfer_authorizer(fence_evidence(self.describe(previous)))(previous, controller_id)
        return authorizer


class FakeEffectExecutor:
    """A FAKE effect executor for the resume contract (plan 08-07). contract only (fake executor); real
    cmd_publish re-entry not changed (P8-D2). Given a resume point it only COUNTS the effect classes it
    would run from that point on; it dispatches, pushes and calls nothing."""

    ORDER = ("launch", "push", "pr_create", "check_status", "merge")

    def __init__(self):
        self.calls = []
        self.counts = {name: 0 for name in self.ORDER}

    def __call__(self, resume_point):
        self.calls.append(resume_point)
        for name in self.ORDER[self.ORDER.index(resume_point):]:
            self.counts[name] += 1
        return resume_point


def ensure_claim(state_root, clock=None, *, controller_id=FIXTURE_CONTROLLER):
    """Make THIS process hold the controller claim for `state_root` (the directory that holds the
    nominations/ and authority/ directories). Idempotent for the root already held. Initializes the
    ownership record explicitly when it is absent. Module cleanup releases the claim at the end of the
    test module; tests with a TestCase also register reset_claim with addCleanup."""
    import unittest
    root = os.path.abspath(state_root)
    if _controller_claim.held_state_root() == root:
        return
    _controller_claim.reset_claim()
    try:
        _controller_claim.initialize(root, FIXTURE_TARGET, genesis_id=genesis_id_of(root))
    except _controller_claim.ClaimError as error:
        if error.category != "already initialized":
            raise
    _controller_claim.acquire(root, FIXTURE_TARGET, controller_id, clock=clock or FixtureClock(),
                              authorizer=fixture_authorizer)
    unittest.addModuleCleanup(_controller_claim.reset_claim)


def admit_under_lock(store, lock_path, nomination, *, active=(), full=False):
    """Admit one nomination while holding the real creation lock (fixture callables)."""
    with creation_lock(lock_path) as handle:
        return store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: list(active),
                           capacity=lambda: full)


def fill_store(store, lock_path, count, *, first_comment=5100, first_issue=400, created_at=FIXTURE_EPOCH,
               full=False):
    """Create `count` distinct-issue entries (admitted-unpublished, or QUEUED when full)."""
    nominations = []
    for offset in range(count):
        nomination = fixture_nomination(first_comment + offset, issue=first_issue + offset,
                                        created_at=created_at)
        admit_under_lock(store, lock_path, nomination, full=full)
        nominations.append(nomination)
    return nominations


def bound_job(store, lock_path, nomination, job_id="001-add-a-number"):
    """Admit, bind and publish a nomination (the real store calls under the real lock),
    configure the persisting gate context, and return a job dict carrying the marker."""
    with creation_lock(lock_path) as handle:
        outcome = store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [], capacity=lambda: False)
        assert outcome == _nomination_store.ADMITTED, outcome
        store.bind_job(nomination.key, job_id, creation_lock=handle)
        store.mark_published(nomination.key, creation_lock=handle)
    _nomination_store.configure_gate(store)
    ensure_claim(Path(store.directory).parent)
    return {"id": job_id, "issue": nomination.issue, "stage": "running",
            "nomination": {"key": nomination.key, "digest": nomination.digest}}


class Crash(Exception):
    """An injected crash: raised from the patched atomic write, never caught by the code under test."""


@contextmanager
def crash_after_writes(completed, *, before_intent_removal=False):
    """Let `completed` atomic writes succeed, then raise Crash on the next one.

    Patches write_private in the authority and the store modules (the only atomic
    write both use). With before_intent_removal, the removal of the transition
    intent file also raises Crash (the last crash point: everything applied, the
    intent not yet removed). Yields a dict whose 'count' is the writes performed.
    """
    seen = {"count": 0}
    real_write = _nomination_store.write_private
    real_unlink = os.unlink

    def write(*args, **kwargs):
        if seen["count"] >= completed:
            raise Crash(f"injected crash before atomic write {completed + 1}")
        seen["count"] += 1
        return real_write(*args, **kwargs)

    def unlink(path, *args, **kwargs):
        if before_intent_removal and re.fullmatch(r"t-[0-9]{3,}-[a-z0-9-]+\.json", str(path)):
            raise Crash("injected crash before the transition intent is removed")
        return real_unlink(path, *args, **kwargs)

    with patch.object(_nomination_store, "write_private", write), \
            patch.object(_nomination_authority, "write_private", write), \
            patch.object(os, "unlink", unlink):
        yield seen


def tree_digest(path):
    """A digest of every path and every file's content under a directory.

    The ONLY exclusion is an empty regular file named `.lock`: the unmodified
    legacy load() (reached through all_jobs()) creates one beside every existing
    job on any listing (O_CREAT on job_dir/.lock), so it is legacy listing
    behavior, not a nomination state change. A `.lock` with content, any other
    file, any directory and any content change are all included.
    """
    digest = hashlib.sha256()
    path = Path(path)
    for item in sorted(path.rglob("*")):
        if item.name == ".lock" and item.is_file() and not item.is_symlink() and item.stat().st_size == 0:
            continue
        digest.update(str(item.relative_to(path)).encode())
        if item.is_file():
            digest.update(item.read_bytes())
    return digest.hexdigest()


def install_spies(case):
    """Wrap the real publish and holds on _intake_admission BEFORE job is re-executed.

    with_job_intake re-runs the job script on every call, and its
    `from _intake_admission import ...` binds whatever is patched at that moment.
    Patching job.publish or job.holds would be lost.
    """
    calls = {"publish": 0, "holds": 0}
    real_publish, real_holds = _intake_admission.publish, _intake_admission.holds

    def publish(*args, **kwargs):
        calls["publish"] += 1
        return real_publish(*args, **kwargs)

    def holds(*args, **kwargs):
        calls["holds"] += 1
        return real_holds(*args, **kwargs)

    for name, wrapper in (("publish", publish), ("holds", holds)):
        patcher = patch.object(_intake_admission, name, wrapper)
        patcher.start()
        case.addCleanup(patcher.stop)
    return calls


def make_nominated_perform(nomination, outcomes):
    """Fixture-only: the production executor never passes a nomination.

    Wraps with_job_intake for the create step only, so the real perform (and its
    preflight, parity and admission checks) runs unchanged for every step.
    A non-job disposition becomes PreDispatchRefused.
    """
    def nominated_perform(root, run, operation, approval):
        real = executor.with_job_intake

        def wrapped(root_, grant, name, *args, **kwargs):
            if name != "cmd_create":
                return real(root_, grant, name, *args, **kwargs)
            result = real(root_, grant, name, *args, nomination=nomination, **kwargs)
            outcomes.append(result)
            if result != kwargs["expected_job_id"]:
                raise PreDispatchRefused(f"nomination was not admitted: {result}")
            return result

        with patch.object(executor, "with_job_intake", wrapped):
            return executor.perform(root, run, operation, approval)

    return nominated_perform


class CheckoutMixin:
    """A temporary checkout copy plus the ordinary-run admission environment.

    Mirrors NominatedIntegrationTests.setUp and configure_admission (copied, not
    imported, so discovery does not run those tests twice).
    """

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True,
                              check=True).stdout.strip()

    def make_checkout(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.root = self.directory / "checkout"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Factory Test")
        self.git("config", "user.email", "factory-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        shutil.copytree(ROOT / "factory" / "bin", self.root / "factory" / "bin",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "factory" / "config.json", self.root / "factory" / "config.json")
        shutil.copy2(ROOT / "factory" / "checks.sh", self.root / "factory" / "checks.sh")
        shutil.copytree(ROOT / ".github" / "agents", self.root / ".github" / "agents")
        self.git("add", ".")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "Baseline")
        self.git("remote", "add", "origin", f"https://github.com/{REPOSITORY}.git")
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "HEAD"))
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        self.jobs = self.root / "factory" / "jobs"
        self.lock_path = self.root / "factory" / ".creation.lock"

    def configure_nominated_admission(self, *, name="admission", issue_number=FIRST_ISSUE,
                                      target="001-add-a-number", acceptance=None):
        state = self.directory / f"{name}.json"
        grant_path = state.with_suffix(".grant.json")
        receipt_path = state.with_suffix(".gate-b.json")
        shutil.copy2(ROOT / "factory" / "dashboard.html", self.root / "factory" / "dashboard.html")
        (self.root / "tests").mkdir(exist_ok=True)
        shutil.copy2(ROOT / "tests" / "nominated_validation.py", self.root / "tests" / "nominated_validation.py")
        config = load_config(self.root / "factory")
        base = self.git("rev-parse", "HEAD")
        policy = nominated_policy(config)
        run = new_run(REPOSITORY, "operator", issue_number, policy, "main", config["single_issue_check"],
                      mode=ORDINARY)
        run["checkout"] = str(self.root)
        issue = {"number": issue_number, "title": "Add a number", "body": "An offline fixture.",
                 "state": "open", "user": {"login": "author"},
                 "html_url": f"https://github.com/{REPOSITORY}/issues/{issue_number}"}
        provider = {"name": "github-copilot", "hook_files": {}}
        context_run = {**run, "version": 3, "grant": {"admission_revision": REVISION}}
        grant = {
            "version": REVISION, "mode": ORDINARY, "run_id": run["id"], "host": "github.com",
            "state": str(state),
            **{key: run[key] for key in ("repository", "operator", "issue", "base", "check", "checkout")},
            **model_binding(run), "base_sha": base, "read_only_decision": "readonly",
            "issue_digest": evidence_digest({key: issue[key] for key in ("title", "body")}),
            "steps": {ORDINARY: list(ACCEPTED_STEPS)}, "role_limits": {ORDINARY: 4},
            "role_flags": {key: value for key, value in ROLE_FLAGS.items() if key != "intake"},
            "usage_nano_credits": 100, "provider": provider,
            "inputs": pinned_inputs(validation_context(self.root, context_run, "preflight")),
            "poll": {"reads": 3, "seconds": 10, "interval": 1},
            "source_paths": ["fixture/arithmetic.py"],
            "target_job": target,
            "intake_acceptance": acceptance if acceptance is not None else FixtureAcceptanceSupplier()(),
        }
        grant_path.write_text(json.dumps(grant))
        grant_path.chmod(0o600)
        receipt_path.write_text(json.dumps({
            "gate": "B", "approved": True, "run_id": run["id"], "operator": run["operator"],
            "grant_sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest(),
            "read_only_decision": "readonly"}))
        receipt_path.chmod(0o600)
        with patch("nominated_validation.new_run", return_value=run):
            create(state, self.root, run["repository"], run["operator"], issue_number, mode=ORDINARY,
                   grant_path=grant_path, receipt_path=receipt_path)

        def readonly(root, label, argv, deadline, *, attempts):
            assert argv[:6] == ["gh", "api", "--hostname", "github.com", "--method", "GET"]
            if label == "issue":
                return json.dumps(issue)
            if label == "protection":
                return json.dumps({"required_status_checks": {"checks": [
                    {"context": run["check"]["name"], "app_id": run["check"]["app_id"]}]},
                    "enforce_admins": {"enabled": True}})
            assert label == "base"
            return base

        for patcher in (patch("_nominated_executor._read_preflight", side_effect=readonly),
                        patch("_nominated_executor.bound_environment", return_value={}),
                        patch("_nominated_executor.acp_has_model", side_effect=AssertionError("no intake ACP"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        return state, target, Mock(return_value=provider), issue

    def approved(self, state, operation):
        pending = read_run(state)["pending"]
        assert pending["operation"] == operation
        return {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                "decisions": {field: f"approve-{field}" for field in ORDINARY_APPROVALS[operation]}}

    def configure_gate(self, clock, **overrides):
        """Persist the gate context in the module that survives job re-execution."""
        store = make_store(self.directory, clock, self.lock_path, self.jobs, **overrides)
        _nomination_store.configure_gate(store)
        self.addCleanup(_nomination_store.reset_gate)
        ensure_claim(self.directory, clock)
        self.addCleanup(_controller_claim.reset_claim)
        return store

    def run_nominated_create(self, state, provider, nomination, outcomes):
        """Drive to the create step and execute it through the fixture wrapper."""
        drive(state, self.root, executor.perform, read_provider=provider)
        return execute(state, self.root, self.approved(state, "create"),
                       make_nominated_perform(nomination, outcomes), read_provider=provider)


class FixtureAdmitter:
    """FIXTURE-ONLY admitter for the queue pass (plan 08-08, P8-D1): no production admitter exists.

    For each nomination it builds a fresh ordinary-run admission environment in the checkout and drives
    the real create step through make_nominated_perform, exactly as the tracer does. It returns what
    cmd_create returned: a job id (admitted), "QUEUED", "IGNORED_DUPLICATE", or None when the create step
    was never reached. It keeps no state the pass could rely on: the pass token travels on the nomination.
    """

    def __init__(self, case, prefix="queue"):
        self.case = case
        self.prefix = prefix  # distinct prefixes keep two admitters' run-state files apart
        self.calls = []      # the key of every nomination handed to it, in order
        self.outcomes = []   # what cmd_create returned for each call

    def next_target(self):
        numbers = [int(m.group(1)) for entry in (self.case.jobs.iterdir() if self.case.jobs.exists() else [])
                   if (m := re.match(r"^(\d+)-", entry.name))]
        return f"{max(numbers, default=0) + 1:03d}-add-a-number"

    def __call__(self, nomination):
        name = f"{self.prefix}-{len(self.calls) + 1}"
        state, target, provider, _ = self.case.configure_nominated_admission(
            name=name, issue_number=nomination.issue, target=self.next_target())
        outcomes = []
        self.calls.append(nomination.key)
        try:
            self.case.run_nominated_create(state, provider, nomination, outcomes)
        except ValidationError:
            # A non-job disposition (QUEUED, IGNORED_DUPLICATE) makes the real runner block the create
            # step; `outcomes` holds what cmd_create returned. Anything raised before cmd_create ran
            # (no outcome) is a real failure and propagates.
            if not outcomes:
                raise
        result = outcomes[-1] if outcomes else None
        self.outcomes.append(result)
        return result


def finish_job(jobs_dir, job_id):
    """Fixture helper: move a published job to the terminal stage `merged` so it frees its slot. The real
    lifecycle validation only accepts `merged` for a started effect with a confirmed candidate, so the
    helper writes exactly that shape (the job's identity binding does not include these fields). Test
    setup only; nothing production calls it."""
    path = Path(jobs_dir) / job_id / "job.json"
    job = json.loads(path.read_text())
    job["admission"] = {**job["admission"], "effect": "started", "started_by": "a" * 64}
    job["candidate"] = {"publication": "confirmed", "merge": "confirmed"}
    job["pr"] = 1
    job["stage"] = "merged"
    path.write_text(json.dumps(job, indent=2) + "\n")
