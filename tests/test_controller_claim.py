"""AC-306 and AC-309: the target-wide controller claim, the concurrency bound and failure scopes (plan 08-04).

Offline; fakes and fabricated values only. Every "effect" is a counter; nothing is dispatched, no
model runs and nothing reaches GitHub. Contention uses a real second open file description of the
claim lock and a real fork. SCOPE: this proves LOCAL SAME-HOST exclusion only. It says nothing about
a second host (U-01), is no fence of any external effect (DR-06 is UNRESOLVED), and complete HOST-02
stays unmet in v0.3.
"""

import ast
import fcntl
import json
import os
import runpy
import contextlib
import io
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_TARGET, ROOT, CheckoutMixin, FixtureClock, FixtureLimits,
                                 MODULE_RANKS, bound_job, creation_lock, ensure_claim, fixture_allowlist_check,
                                 fixture_authorizer, fixture_nomination, genesis_id_of, import_direction_violations,
                                 imported_modules, install_spies, make_store, offline_effect_guard,
                                 offline_violations, tree_digest)
from test_nomination_invalidation import Sandbox
import controller_fixtures
from nomination_fixtures import REPOSITORY
import _controller_claim
import _effect_checkpoint
import _nomination_store
from _controller_claim import (JOB_LOCAL_KINDS, SHARED_KINDS, ClaimError, classify, may_progress, report_failure,
                               request_resume)
from _effect_checkpoint import CheckpointRefused, bind_digest, effect_checkpoint, effect_name
from _nomination_store import (ADMITTED, IGNORED_DUPLICATE, QUEUED, NominationDeferred, NominationPaused,
                               NominationStoreError)
from _validation_state import ValidationError

TARGET_JOB = "001-add-a-number"
EFFECT_NAMES = ("model", "job", "pr", "check", "merge")


class CountingEffects:
    """Counting fakes for every protected effect a controller could start. Nothing is dispatched."""

    def __init__(self):
        self.calls = {name: 0 for name in EFFECT_NAMES}

    def dispatch_all(self):
        for name in EFFECT_NAMES:
            self.calls[name] += 1

    def total(self):
        return sum(self.calls.values())


class FakeOwner:
    """The controller that holds the claim: it works only while require_held() passes."""

    def __init__(self, effects):
        self.effects = effects

    def step(self):
        _controller_claim.require_held()
        self.effects.dispatch_all()
        return "worked"


class FakeContender:
    """A competing controller on the same host with its OWN run-state path (never shared, never
    created). It may work only if it can take the claim itself; otherwise it defers."""

    def __init__(self, name, run_state, effects, state_root, clock):
        self.name, self.run_state, self.effects = name, run_state, effects
        self.state_root, self.clock = state_root, clock
        self.deferred = None

    def step(self):
        try:
            _controller_claim.acquire(self.state_root, FIXTURE_TARGET, self.name, clock=self.clock)
        except ClaimError as error:
            self.deferred = error.category
            return "deferred"
        self.effects.dispatch_all()
        return "worked"


def legacy_issue(number):
    return {"number": number, "title": "Legacy fixture", "url": f"https://github.com/x/y/issues/{number}",
            "body": "A legacy fixture.", "author": {"login": "author"}, "comments": [], "state": "OPEN",
            "labels": []}


class ControllerClaimTests(CheckoutMixin, unittest.TestCase):
    def setUp(self):
        self.clock = FixtureClock()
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
        controller_fixtures.claim_after(self, self, "make_checkout", lambda: self.root, repository=REPOSITORY)

    # ---- helpers ------------------------------------------------------------

    def refused_claim(self, category, call, *args, **kwargs):
        with self.assertRaises(ClaimError) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.category, category)

    def fresh_root(self, name):
        root = self.directory / name
        root.mkdir()
        return root

    def set_config_concurrency(self, value):
        """Declare the checkout's configured concurrency (a temp checkout, committed so the
        dispatch parity checks see a clean tree)."""
        path = self.root / "factory" / "config.json"
        config = json.loads(path.read_text())
        config["concurrency"] = value
        path.write_text(json.dumps(config, indent=2) + "\n")
        self.git("add", "factory/config.json")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", f"Concurrency {value}")
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "HEAD"))

    def attempt(self, nomination, *, name, issue_number, target):
        state, target, provider, _ = self.configure_nominated_admission(
            name=name, issue_number=issue_number, target=target)
        outcomes = []
        try:
            self.run_nominated_create(state, provider, nomination, outcomes)
            error = None
        except ValidationError as exc:
            error = exc
        return outcomes, error

    def legacy_create(self, number):
        namespace = runpy.run_path(str(self.root / "factory" / "bin" / "job"))
        namespace["cmd_create"].__globals__["CONCURRENCY"] = 2
        try:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                namespace["cmd_create"](str(number), issue=legacy_issue(number), operator_login="operator")
        finally:
            namespace["close_intake_locks"]()
        return output.getvalue().strip()

    # ---- Task 1 -------------------------------------------------------------

    def test_scenario_controller_contention(self):
        box = Sandbox(self)
        job, nomination = box.add_job(0)  # the owner takes the claim here (fixture setup)
        root = box.directory
        (box.jobs / job["id"]).mkdir(parents=True)
        (box.jobs / job["id"] / "job.json").write_text(json.dumps(job))
        box.authority.load(job)  # the authority file exists too
        owner_record = _controller_claim.require_held()
        self.assertEqual((owner_record["epoch"], owner_record["controller_id"], owner_record["repository_id"]),
                         (1, "fixture-controller-1", FIXTURE_TARGET["repository_id"]))
        _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
        provider_reads, reader_asked = box.provider.reads, list(box.reader.asked)
        digest = bind_digest("push", job["id"], {"label": "contention"})
        claim_dir = root / "controller"
        before = tree_digest(root)
        self.assertTrue((claim_dir / "claim.json").is_file() and (claim_dir / "claim.lock").is_file())

        owner_effects = CountingEffects()
        with self.subTest("positive control: the owner works"):
            self.assertEqual(FakeOwner(owner_effects).step(), "worked")
            self.assertEqual(owner_effects.total(), len(EFFECT_NAMES))

        with self.subTest("a second open file description of the claim lock conflicts"):
            fd = os.open(claim_dir / "claim.lock", os.O_RDWR)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(fd)

        with self.subTest("same-process competing controller with a different run-state path defers"):
            effects = CountingEffects()
            run_state = self.directory / "other-run" / "run.json"  # never shared, never created
            contender = FakeContender("fake-controller-2", run_state, effects, root, self.clock)
            self.assertEqual(contender.step(), "deferred")
            self.assertEqual(contender.deferred, "contended")
            self.assertEqual(effects.calls, {name: 0 for name in EFFECT_NAMES})
            self.assertFalse(run_state.parent.exists())
            self.assertNotEqual(run_state, root / "run.json")

        with self.subTest("a forked child (inherited descriptor, different run-state path) defers"):
            pid = os.fork()
            if pid == 0:
                code = 99
                try:
                    effects = CountingEffects()
                    bits = 0
                    try:
                        _controller_claim.require_held()
                    except ClaimError:
                        bits |= 1  # an inherited descriptor is not the claim
                    contender = FakeContender("fake-controller-3", self.directory / "child-run.json", effects,
                                              root, self.clock)
                    if contender.step() == "deferred" and contender.deferred == "contended":
                        bits |= 2
                    try:
                        effect_checkpoint(job, "push", digest, "before")
                    except CheckpointRefused as refusal:
                        if refusal.category == "claim not held":
                            bits |= 4
                    try:
                        with creation_lock(box.lock_path) as handle:
                            box.store.admit(fixture_nomination(5900, issue=999, created_at=self.clock.now),
                                            creation_lock=handle, active_jobs=lambda issue: [],
                                            capacity=lambda: False, claim_check=_controller_claim.require_held,
                                            configured_concurrency=FixtureLimits.concurrency)
                    except NominationDeferred:
                        bits |= 8
                    if effects.total() == 0:
                        bits |= 16
                    code = bits
                finally:
                    os._exit(code)
            self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 1 | 2 | 4 | 8 | 16)

        self.assertEqual(tree_digest(root), before)  # jobs, nominations, authority and claim: unchanged
        self.assertEqual((box.provider.reads, box.reader.asked), (provider_reads, reader_asked))

        # A missing, unreadable, corrupt or other-target ownership record fails closed on a fresh
        # state root nobody holds: a refusal, never a creation.
        variants = {
            "never initialized": ("not initialized", None),
            "record removed": ("not initialized", lambda d: (d / "claim.json").unlink()),
            "record not owner-only": ("record unreadable", lambda d: (d / "claim.json").chmod(0o666)),
            "record corrupt": ("record unreadable", lambda d: (d / "claim.json").write_text("{not json")),
            "record wrong shape": ("record unreadable", lambda d: (d / "claim.json").write_text(
                json.dumps({"version": 1, "epoch": -1}))),
            "record of another target": ("target mismatch", lambda d: (d / "claim.json").write_text(json.dumps(
                {"version": 1, "repository_id": 9999, "repository": "other/repo", "controller_id": None,
                 "epoch": 0, "acquired_at": None}))),
            "lock file removed": ("record unreadable", lambda d: (d / "claim.lock").unlink()),
        }
        for label, (category, damage) in variants.items():
            with self.subTest(record=label):
                state = self.fresh_root(label.replace(" ", "-"))
                if damage is not None:
                    _controller_claim.initialize(state, FIXTURE_TARGET)
                    damage(state / "controller")
                snapshot = tree_digest(state)
                effects = CountingEffects()
                contender = FakeContender("fake-controller-4", self.directory / "x.json", effects, state,
                                          self.clock)
                self.assertEqual(contender.step(), "deferred")
                self.assertEqual((contender.deferred, effects.total()), (category, 0))
                self.assertEqual(tree_digest(state), snapshot)  # nothing was created or changed
                if damage is None:
                    self.assertFalse((state / "controller").exists())
                if label == "record removed":
                    self.assertFalse((state / "controller" / "claim.json").exists())

        # The holder itself fails closed when its record or lock file is damaged underneath it.
        record_path, lock_path = claim_dir / "claim.json", claim_dir / "claim.lock"
        original = record_path.read_bytes()
        tampered = {
            "record removed": ("not initialized", lambda: record_path.unlink()),
            "record corrupt": ("record unreadable", lambda: record_path.write_text("{not json")),
            "record of another target": ("target mismatch", lambda: record_path.write_text(json.dumps(
                {**json.loads(original), "repository_id": 9999}))),
            "epoch advanced by someone else": ("claim lost", lambda: record_path.write_text(json.dumps(
                {**json.loads(original), "epoch": 2}))),
        }
        for label, (category, damage) in tampered.items():
            with self.subTest(holder=label):
                try:
                    damage()
                    self.refused_claim(category, _controller_claim.require_held)
                    with self.assertRaises(CheckpointRefused) as caught:
                        effect_checkpoint(job, "push", digest, "before")
                    self.assertEqual(caught.exception.category, "claim not held")
                finally:
                    record_path.write_bytes(original)
                    record_path.chmod(0o600)
        with self.subTest(holder="lock file replaced by another file"):
            held_copy = lock_path.read_bytes()
            lock_path.unlink()
            lock_path.write_bytes(held_copy)
            lock_path.chmod(0o600)
            self.refused_claim("claim lost", _controller_claim.require_held)

    def test_claim_acquire_epoch_and_transfer_authorizer(self):
        state = self.fresh_root("epoch")
        record_path = state / "controller" / "claim.json"
        with self.subTest("an uninitialized state root is a refusal and creates nothing"):
            self.refused_claim("not initialized", _controller_claim.acquire, state, FIXTURE_TARGET,
                               "fixture-controller-1", clock=self.clock)
            self.assertFalse((state / "controller").exists())
        with self.subTest("explicit initialization creates the sole record, once"):
            record = _controller_claim.initialize(state, FIXTURE_TARGET)
            self.assertEqual((record["epoch"], record["controller_id"], record["acquired_at"]), (0, None, None))
            self.assertEqual(json.loads(record_path.read_text()), record)
            self.assertEqual(oct(record_path.stat().st_mode & 0o777), "0o600")
            self.refused_claim("already initialized", _controller_claim.initialize, state, FIXTURE_TARGET)
        with self.subTest("invalid arguments are refused"):
            for bad in ({"repository_id": 0, "repository": "x/y"}, {"repository_id": 1}, "x", None):
                self.refused_claim("invalid argument", _controller_claim.acquire, state, bad, "fixture-c1",
                                   clock=self.clock)
            for bad in ("", "Bad Id", None, 5, "x" * 65):
                self.refused_claim("invalid argument", _controller_claim.acquire, state, FIXTURE_TARGET, bad,
                                   clock=self.clock)
            self.refused_claim("invalid argument", _controller_claim.acquire, state, FIXTURE_TARGET, "fixture-c1",
                               clock=lambda: 0)
            self.assertEqual(json.loads(record_path.read_text())["epoch"], 0)
        with self.subTest("the first acquire takes the lock and durably increments the epoch"):
            taken = _controller_claim.acquire(state, FIXTURE_TARGET, "fixture-c1", clock=self.clock)
            self.assertEqual((taken["epoch"], taken["controller_id"], taken["acquired_at"]),
                             (1, "fixture-c1", self.clock.now))
            self.assertEqual(json.loads(record_path.read_text()), taken)
            self.assertEqual(_controller_claim.require_held(), taken)
            self.assertEqual(_controller_claim.held_state_root(), os.path.abspath(state))
        with self.subTest("a second acquire while held is contended, whatever authorizer it brings"):
            self.refused_claim("contended", _controller_claim.acquire, state, FIXTURE_TARGET, "fixture-c2",
                               clock=self.clock, authorizer=fixture_authorizer)
            self.assertEqual(json.loads(record_path.read_text())["epoch"], 1)
        _controller_claim.reset_claim()
        with self.subTest("require_held fails once the claim is released"):
            self.refused_claim("not held", _controller_claim.require_held)
        calls = []

        def recording(previous, controller_id):
            calls.append((previous["epoch"], previous["controller_id"], controller_id))
            return True

        with self.subTest("acquiring over a prior epoch is a transfer and needs an authorizer"):
            self.refused_claim("transfer not authorized", _controller_claim.acquire, state, FIXTURE_TARGET,
                               "fixture-c2", clock=self.clock)
            for answer in (False, None, "yes", 1):
                self.refused_claim("transfer not authorized", _controller_claim.acquire, state, FIXTURE_TARGET,
                                   "fixture-c2", clock=self.clock, authorizer=lambda *_a, answer=answer: answer)

            def explode(previous, controller_id):
                raise RuntimeError("authorizer failure")

            self.refused_claim("transfer not authorized", _controller_claim.acquire, state, FIXTURE_TARGET,
                               "fixture-c2", clock=self.clock, authorizer=explode)
            self.refused_claim("transfer not authorized", _controller_claim.acquire, state, FIXTURE_TARGET,
                               "fixture-c2", clock=self.clock, authorizer="not callable")
            self.assertEqual(json.loads(record_path.read_text())["epoch"], 1)  # no refusal changed anything
            self.refused_claim("not held", _controller_claim.require_held)
        with self.subTest("an authorized transfer increments the epoch again"):
            self.clock.advance(5)
            moved = _controller_claim.acquire(state, FIXTURE_TARGET, "fixture-c2", clock=self.clock,
                                              authorizer=recording)
            self.assertEqual((moved["epoch"], moved["controller_id"], moved["acquired_at"]),
                             (2, "fixture-c2", self.clock.now))
            self.assertEqual(calls, [(1, "fixture-c1", "fixture-c2")])
            self.assertEqual(json.loads(record_path.read_text()), moved)
        with self.subTest("a different target is refused"):
            _controller_claim.reset_claim()
            self.refused_claim("target mismatch", _controller_claim.acquire, state,
                               {"repository_id": 4242, "repository": "other/repo"}, "fixture-c1",
                               clock=self.clock, authorizer=fixture_authorizer)
        with self.subTest("module structure: no fence import, rank direction, offline"):
            path = ROOT / "factory" / "bin" / "_controller_claim.py"
            source = path.read_text()
            self.assertNotIn("_effect_fence", imported_modules(source))
            self.assertEqual(import_direction_violations("_controller_claim", source), [])
            self.assertEqual(offline_violations(source), [])
            self.assertLess(MODULE_RANKS["_nomination_authority"], MODULE_RANKS["_controller_claim"])
            self.assertLess(MODULE_RANKS["_controller_claim"], MODULE_RANKS["_effect_fence"])
            self.assertFalse(any(isinstance(node, ast.Call) and getattr(node.func, "attr", "") in
                                 ("getenv", "system", "Popen") for node in ast.walk(ast.parse(source))))
            store_source = (ROOT / "factory" / "bin" / "_nomination_store.py").read_text()
            self.assertNotIn("_controller_claim", imported_modules(store_source))

    def test_scenario_concurrency_bound(self):
        self.assertEqual((FixtureLimits.concurrency, json.loads((ROOT / "factory" / "config.json").read_text())[
            "concurrency"]), (1, 1))  # the default is one
        self.make_checkout()
        calls = install_spies(self)
        clock = self.clock
        listing = lambda: sorted(path.name for path in self.jobs.iterdir()) if self.jobs.exists() else []
        job_dirs = lambda: [name for name in listing() if not name.startswith(".")]

        with self.subTest("limit 1: the first admission starts, the second at the limit is QUEUED"):
            store = self.configure_gate(clock)
            outcomes, error = self.attempt(fixture_nomination(5001, issue=301), name="one-a", issue_number=301,
                                           target=TARGET_JOB)
            self.assertEqual((outcomes, error), ([TARGET_JOB], None))
            self.assertEqual(calls["publish"], 1)
            before = (listing(), tree_digest(self.jobs))
            calls.update(publish=0)
            queued = fixture_nomination(5002, issue=302)
            outcomes, error = self.attempt(queued, name="one-b", issue_number=302, target="002-add-a-number")
            self.assertEqual(outcomes, [QUEUED])
            self.assertIsInstance(error, ValidationError)
            self.assertEqual(calls["publish"], 0)  # no intent was published
            self.assertEqual((listing(), tree_digest(self.jobs)), before)  # no intent file, no job directory
            self.assertEqual(job_dirs(), [TARGET_JOB])
            self.assertEqual(store.read_record(queued.key)["disposition"], QUEUED)

        with self.subTest("a Limits concurrency that differs from the configured one is refused before any write"):
            for declared in (2, 3):
                store = self.configure_gate(clock, concurrency=declared)
                entries, audit, snapshot = store.entries(), store.audit_records(), (listing(), tree_digest(self.jobs))
                outcomes, error = self.attempt(fixture_nomination(5003 + declared, issue=310 + declared),
                                               name=f"mismatch-{declared}", issue_number=310 + declared,
                                               target="002-add-a-number")
                self.assertEqual(outcomes, [])
                self.assertIsInstance(error, ValidationError)
                self.assertIn("concurrency limit does not match", str(error))
                self.assertEqual((store.entries(), store.audit_records()), (entries, audit))
                self.assertEqual((listing(), tree_digest(self.jobs)), snapshot)

        # A second checkout whose configured concurrency is 2.
        self.make_checkout()
        calls.update(publish=0, holds=0)
        self.set_config_concurrency(2)
        with self.subTest("limit 2: the second admission starts, the third beyond the limit is QUEUED"):
            store = self.configure_gate(clock, concurrency=2)
            self.assertEqual(self.attempt(fixture_nomination(5101, issue=401), name="two-a", issue_number=401,
                                          target="001-add-a-number")[0], ["001-add-a-number"])
            self.assertEqual(self.attempt(fixture_nomination(5102, issue=402), name="two-b", issue_number=402,
                                          target="002-add-a-number")[0], ["002-add-a-number"])
            self.assertEqual(calls["publish"], 2)
            before = (listing(), tree_digest(self.jobs))
            calls.update(publish=0)
            outcomes, error = self.attempt(fixture_nomination(5103, issue=403), name="two-c", issue_number=403,
                                           target="003-add-a-number")
            self.assertEqual(outcomes, [QUEUED])
            self.assertIsInstance(error, ValidationError)
            self.assertEqual(calls["publish"], 0)
            self.assertEqual((listing(), tree_digest(self.jobs)), before)
            self.assertEqual(job_dirs(), ["001-add-a-number", "002-add-a-number"])

        with self.subTest("across a restart: new store objects on the same directory still hold the bound"):
            restarted = self.configure_gate(clock, concurrency=2)
            self.assertIsNot(restarted, store)
            self.assertEqual(restarted.read_record(fixture_nomination(5103, issue=403).key)["disposition"], QUEUED)
            before = (listing(), tree_digest(self.jobs))
            outcomes, error = self.attempt(fixture_nomination(5104, issue=404), name="two-d", issue_number=404,
                                           target="003-add-a-number")
            self.assertEqual(outcomes, [QUEUED])
            self.assertEqual((listing(), tree_digest(self.jobs)), before)
            self.assertEqual(job_dirs(), ["001-add-a-number", "002-add-a-number"])
            self.assertEqual(calls["publish"], 0)

    def test_claim_enforced_for_nominated_requests_only(self):
        box = Sandbox(self)
        job, nomination = box.add_job(0)
        _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
        digest = bind_digest("push", job["id"], {"label": "enforced"})
        legacy_job = {"id": "002-legacy-job", "issue": 55, "stage": "intake"}
        box.authority.load(job)  # the authority file exists before the claim is dropped
        authority_before = box.authority_path(job).read_bytes()
        provider_reads, reader_asked = box.provider.reads, list(box.reader.asked)

        _controller_claim.reset_claim()  # this process no longer holds the claim
        with self.subTest("the checkpoint defers a nomination-bound effect before any read or write"):
            with self.assertRaises(CheckpointRefused) as caught:
                effect_checkpoint(job, "push", digest, "before")
            self.assertEqual(caught.exception.category, "claim not held")
            self.assertEqual((box.provider.reads, box.reader.asked), (provider_reads, reader_asked))
            self.assertEqual(box.authority_path(job).read_bytes(), authority_before)
        with self.subTest("a job without the marker is unaffected: zero reads, no claim needed"):
            self.assertIsNone(effect_checkpoint(legacy_job, "push", digest, "before"))
            self.assertEqual((box.provider.reads, box.reader.asked), (provider_reads, reader_asked))
        with self.subTest("the store defers an admission without a passing claim check, writing nothing"):
            snapshot = tree_digest(box.directory)
            entries = box.store.entries()
            new = fixture_nomination(5800, issue=777, created_at=box.clock.now)
            for label, store in (
                    ("real require_held passed as the call argument", box.store),
                    ("no check at all (a store built without one)",
                     make_store(box.directory, box.clock, box.lock_path, box.jobs, claim_check=None))):
                with creation_lock(box.lock_path) as handle:
                    with self.assertRaises(NominationDeferred):
                        store.admit(new, creation_lock=handle, active_jobs=lambda issue: [],
                                    capacity=lambda: False,
                                    **({"claim_check": _controller_claim.require_held,
                                        "configured_concurrency": FixtureLimits.concurrency}
                                       if store is box.store else {}))
                self.assertEqual((store.entries(), tree_digest(box.directory)), (entries, snapshot), label)
        with self.subTest("positive control: with the claim held the same effect passes"):
            ensure_claim(box.directory, box.clock)
            evidence = effect_checkpoint(job, "push", digest, "before")
            self.assertEqual((evidence.job_id, evidence.action_digest), (job["id"], digest))

        # Through the real job command (cmd_create reaches the store with the real claim check).
        self.make_checkout()
        store = self.configure_gate(self.clock)
        _controller_claim.reset_claim()
        calls = install_spies(self)
        with self.subTest("cmd_create defers a nomination when the claim is not held"):
            nominated = fixture_nomination(5001, issue=301)
            outcomes, error = self.attempt(nominated, name="deferred", issue_number=301, target=TARGET_JOB)
            self.assertEqual(outcomes, [])
            self.assertIsInstance(error, ValidationError)
            self.assertIn("nomination deferred: controller claim not held", str(error))
            self.assertEqual(store.entries(), {})
            self.assertEqual(calls["publish"], 0)
            self.assertFalse(self.jobs.exists() and any(self.jobs.iterdir()))
        with self.subTest("positive control: with the claim held the nomination is admitted"):
            ensure_claim(self.directory, self.clock)
            outcomes, error = self.attempt(nominated, name="admitted", issue_number=301, target=TARGET_JOB)
            self.assertEqual((outcomes, error), ([TARGET_JOB], None))
            self.assertEqual(store.read_record(nominated.key)["disposition"], ADMITTED)
        with self.subTest("a legacy create needs no claim"):
            _controller_claim.reset_claim()
            self.assertEqual(self.legacy_create(401), "002-legacy-fixture")

    # ---- remediation B, G5: the claim is bound to the store's root and target ---------

    def test_remediation_g5_store_refuses_a_claim_for_another_root_or_target(self):
        box = Sandbox(self, "g5-store")
        store = make_store(box.directory, box.clock, box.lock_path, box.jobs,
                           claim_check=_controller_claim.require_held)
        other_root = self.fresh_root("g5-other-root")
        other_target = {"repository_id": FIXTURE_TARGET["repository_id"] + 1, "repository": "other-owner/other-repo"}
        bound_category = "claim not bound to this store"

        def attempt(candidate_store, nomination, **kwargs):
            with creation_lock(box.lock_path) as handle:
                return candidate_store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                             capacity=lambda: False, **kwargs)

        def refused(candidate_store, nomination, directory, **kwargs):
            before = tree_digest(directory)
            with self.assertRaises(NominationStoreError) as caught:
                attempt(candidate_store, nomination, **kwargs)
            self.assertEqual(getattr(caught.exception, "category", None), bound_category)
            self.assertNotIsInstance(caught.exception, NominationDeferred)
            self.assertEqual(tree_digest(directory), before)  # no record, no audit entry, nothing written

        with self.subTest("positive control: the claim of THIS root and target admits"):
            ensure_claim(box.directory, box.clock)
            self.assertEqual(attempt(store, fixture_nomination(5910, issue=910, created_at=box.clock.now)), ADMITTED)
        with self.subTest("a claim held for ANOTHER state root (same target) is refused, writing nothing"):
            _controller_claim.reset_claim()
            ensure_claim(other_root, box.clock)
            self.assertEqual(_controller_claim.held_state_root(), os.path.abspath(other_root))
            refused(store, fixture_nomination(5911, issue=911, created_at=box.clock.now), box.directory)
        with self.subTest("a claim built for ANOTHER target at this root is refused, writing nothing"):
            other_box = Sandbox(self, "g5-store-other-target")
            other_store = make_store(other_box.directory, other_box.clock, other_box.lock_path, other_box.jobs,
                                     claim_check=_controller_claim.require_held)
            _controller_claim.reset_claim()
            _controller_claim.initialize(other_box.directory, other_target,
                                         genesis_id=genesis_id_of(other_box.directory))
            _controller_claim.acquire(other_box.directory, other_target, "fixture-controller-1", clock=box.clock)
            self.assertEqual(_controller_claim.held_state_root(), os.path.abspath(other_box.directory))
            with creation_lock(other_box.lock_path) as handle:
                before = tree_digest(other_box.directory)
                with self.assertRaises(NominationStoreError) as caught:
                    other_store.admit(fixture_nomination(5912, issue=912, created_at=box.clock.now),
                                      creation_lock=handle, active_jobs=lambda issue: [], capacity=lambda: False)
                self.assertEqual(getattr(caught.exception, "category", None), bound_category)
                self.assertEqual(tree_digest(other_box.directory), before)
        with self.subTest("a bound store refuses a check result that claims a root or target it was not built for"):
            _controller_claim.reset_claim()
            ensure_claim(box.directory, box.clock)
            record = _controller_claim.require_held()

            class Claimed(dict):
                state_root = os.path.abspath(other_root)

            class ClaimedHere(dict):
                state_root = os.path.abspath(box.directory)

            for label, check in (("a bare record without a root", lambda: dict(record)),
                                 ("a record naming another root", lambda: Claimed(record)),
                                 ("a record naming another target", lambda: ClaimedHere(
                                     {**record, "repository_id": record["repository_id"] + 1})),
                                 ("a record naming another repository", lambda: ClaimedHere(
                                     {**record, "repository": "other-owner/other-repo"}))):
                with self.subTest(label):
                    refused(store, fixture_nomination(5913, issue=913, created_at=box.clock.now), box.directory,
                            claim_check=check, configured_concurrency=FixtureLimits.concurrency)
            with self.subTest("an unbound store refuses any verified claim (it cannot compare)"):
                unbound = _nomination_store.NominationStore(
                    Path(box.directory) / "nominations", FixtureLimits.limits(), box.clock, box.lock_path,
                    box.jobs, claim_check=_controller_claim.require_held,
                    configured_concurrency=FixtureLimits.concurrency)
                refused(unbound, fixture_nomination(5915, issue=915, created_at=box.clock.now), box.directory)
        with self.subTest("positive control again: the right claim still admits afterwards"):
            self.assertEqual(attempt(store, fixture_nomination(5914, issue=914, created_at=box.clock.now)), ADMITTED)

    def test_remediation_g5_require_held_validates_the_descriptor_it_holds(self):
        def held_on(name):
            _controller_claim.reset_claim()
            root = self.fresh_root(name)
            _controller_claim.initialize(root, FIXTURE_TARGET)
            return root, _controller_claim.acquire(root, FIXTURE_TARGET, "fixture-c1", clock=self.clock)

        with self.subTest("positive control: the untouched claim verifies"):
            _root, taken = held_on("g5-control")
            self.assertEqual(_controller_claim.require_held(), taken)
        with self.subTest("the held descriptor was replaced by a descriptor of another file"):
            root, _taken = held_on("g5-dup")
            held_fd = _controller_claim._HELD["fd"]
            other = os.open(root / "other.file", os.O_RDWR | os.O_CREAT, 0o600)
            os.dup2(other, held_fd)
            os.close(other)
            self.refused_claim("claim lost", _controller_claim.require_held)
        with self.subTest("the held descriptor number now names another file while a duplicate keeps the lock"):
            root, _taken = held_on("g5-dup-alive")
            held_fd = _controller_claim._HELD["fd"]
            duplicate = os.dup(held_fd)  # the same open file description: the advisory lock stays held
            self.addCleanup(os.close, duplicate)
            other = os.open(root / "other.file", os.O_RDWR | os.O_CREAT, 0o600)
            os.dup2(other, held_fd)
            os.close(other)
            self.refused_claim("claim lost", _controller_claim.require_held)
        with self.subTest("the held descriptor was closed behind the claim's back"):
            root, _taken = held_on("g5-closed")
            os.close(_controller_claim._HELD["fd"])
            try:
                self.refused_claim("claim lost", _controller_claim.require_held)
            finally:
                _controller_claim._HELD = None  # never close a number that may have been reused
        with self.subTest("the advisory lock was released on the held descriptor"):
            root, _taken = held_on("g5-unlocked")
            fcntl.flock(_controller_claim._HELD["fd"], fcntl.LOCK_UN)
            self.refused_claim("claim lost", _controller_claim.require_held)
        with self.subTest("the lock file was unlinked while held"):
            root, _taken = held_on("g5-unlinked")
            (root / "controller" / "claim.lock").unlink()
            self.refused_claim("claim lost", _controller_claim.require_held)
        with self.subTest("the recorded identity was forged to match another root's lock file"):
            root, taken = held_on("g5-forged")
            second = self.fresh_root("g5-forged-second")
            _controller_claim.initialize(second, FIXTURE_TARGET)
            (second / "controller" / "claim.json").write_text(json.dumps({**taken}))
            (second / "controller" / "claim.json").chmod(0o600)
            lock = (second / "controller" / "claim.lock").stat()
            _controller_claim._HELD["state_root"] = os.path.abspath(second)
            _controller_claim._HELD["identity"] = (lock.st_dev, lock.st_ino)
            self.refused_claim("claim lost", _controller_claim.require_held)

    # ---- remediation C, C3: the claim proves THIS descriptor owns the lock ------------------------

    def test_remediation_c3_require_held_proves_that_the_registered_descriptor_owns_the_lock(self):
        def held_on(name):
            _controller_claim.reset_claim()
            root = self.fresh_root(name)
            _controller_claim.initialize(root, FIXTURE_TARGET)
            return root, _controller_claim.acquire(root, FIXTURE_TARGET, "fixture-c1", clock=self.clock)

        with self.subTest("positive control: the registered descriptor holding its lock verifies, repeatedly"):
            _root, taken = held_on("c3-control")
            for _ in range(3):
                self.assertEqual(_controller_claim.require_held(), taken)
        with self.subTest("descriptor A is unlocked while descriptor B of the same file holds the lock"):
            root, _taken = held_on("c3-competing")
            lock_path = root / "controller" / "claim.lock"
            competitor = os.open(lock_path, os.O_RDWR)
            self.addCleanup(os.close, competitor)
            fcntl.flock(_controller_claim._HELD["fd"], fcntl.LOCK_UN)  # A lets go ...
            fcntl.flock(competitor, fcntl.LOCK_EX | fcntl.LOCK_NB)  # ... and B takes it: someone holds it, not A
            self.refused_claim("claim lost", _controller_claim.require_held)
        with self.subTest("the held descriptor number now names another open of the same lock file that holds it"):
            root, _taken = held_on("c3-reused-number")
            held_fd = _controller_claim._HELD["fd"]
            lookalike = os.open(root / "controller" / "claim.lock", os.O_RDWR)
            os.dup2(lookalike, held_fd)  # the original description is gone, its lock with it
            os.close(lookalike)
            fcntl.flock(held_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # same inode, locked: only the description differs
            try:
                self.refused_claim("claim lost", _controller_claim.require_held)
            finally:
                _controller_claim.reset_claim()
        with self.subTest("a forked child that inherited the descriptor does not hold the claim"):
            root, _taken = held_on("c3-fork")
            read_end, write_end = os.pipe()
            child = os.fork()
            if child == 0:  # pragma: no cover - the child process
                os.close(read_end)
                try:
                    _controller_claim.require_held()
                    answer = b"held"
                except ClaimError as error:
                    answer = error.category.encode()
                os.write(write_end, answer)
                os._exit(0)
            os.close(write_end)
            answer = os.read(read_end, 64)
            os.close(read_end)
            os.waitpid(child, 0)
            self.assertEqual(answer, b"not held")
            self.assertEqual(_controller_claim.require_held()["epoch"], 1)  # the parent still holds it
        with self.subTest("release drops the registration and closes the registered descriptor"):
            root, _taken = held_on("c3-release")
            held_fd = _controller_claim._HELD["fd"]
            _controller_claim.reset_claim()
            self.assertIsNone(_controller_claim._HELD)
            with self.assertRaises(OSError):
                os.fstat(held_fd)
            self.refused_claim("not held", _controller_claim.require_held)
        with self.subTest("verifying never drops the lock (a competitor probing meanwhile never gets it)"):
            root, _taken = held_on("c3-stress")
            lock_path = root / "controller" / "claim.lock"
            stop, taken_lock = threading.Event(), []

            def contend():
                while not stop.is_set():
                    probe = os.open(lock_path, os.O_RDONLY)
                    try:
                        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        taken_lock.append(True)
                    except BlockingIOError:
                        pass
                    finally:
                        os.close(probe)

            thread = threading.Thread(target=contend)
            thread.start()
            try:
                for _ in range(300):
                    _controller_claim.require_held()
            finally:
                stop.set()
                thread.join(10)
            self.assertEqual(taken_lock, [])

    # ---- remediation C, C4(a): the checkpoint is bound to the claim's root and target -----------

    def test_remediation_c4_checkpoint_refuses_a_claim_for_another_root_or_target_at_every_boundary(self):
        """C4(a): a claim for state root A (or for another target) used with an authority configured for root B
        is refused, categorized, at each effect boundary (before, confirm, after), and writes nothing in B."""
        box_b = Sandbox(self, "c4-root-b")
        job_b, _ = box_b.add_job(0)
        box_b.authority.load(job_b)
        box_a = Sandbox(self, "c4-root-a")
        box_a.add_job(0)  # the fixture takes the claim for root A here
        _effect_checkpoint.configure(box_b.store, box_b.provider, box_b.reader, fixture_allowlist_check)
        push = bind_digest("push", job_b["id"], {"label": "c4"})
        launch = bind_digest("launch", job_b["id"], {"label": "c4"})
        bound = "claim not bound to this store"

        def refused(effect_class, digest, phase, directory):
            before = tree_digest(directory)
            with self.assertRaises(CheckpointRefused) as caught:
                effect_checkpoint(job_b, effect_class, digest, phase)
            self.assertEqual(caught.exception.category, bound)
            self.assertEqual(tree_digest(directory), before)  # nothing written, nothing audited, nothing begun

        with self.subTest("before: the claim of root A does not begin an effect of root B"):
            self.assertEqual(_controller_claim.held_state_root(), os.path.abspath(box_a.directory))
            refused("push", push, "before", box_b.directory)
        with self.subTest("positive control: the claim of root B begins the effect"):
            ensure_claim(box_b.directory, box_b.clock)
            self.assertEqual(effect_checkpoint(job_b, "push", push, "before").effect_class, "push")
        ensure_claim(box_a.directory, box_a.clock)  # the claim moves back to root A while the push is STARTED
        with self.subTest("confirm: the claim of root A does not record an outcome in root B"):
            refused("push", push, "confirm", box_b.directory)
            self.assertEqual(box_b.raw(job_b)["ledger"][effect_name("push", push)], "started")
        with self.subTest("after: the claim of root A does not confirm a launch boundary of root B"):
            refused("push", push, "after", box_b.directory)
            self.assertEqual(box_b.raw(job_b)["ledger"][effect_name("push", push)], "started")
        with self.subTest("before again, for another effect class: still refused"):
            refused("launch", launch, "before", box_b.directory)
        with self.subTest("positive control: the claim of root B confirms what it began"):
            ensure_claim(box_b.directory, box_b.clock)
            self.assertIsNone(effect_checkpoint(job_b, "push", push, "confirm"))
            self.assertEqual(box_b.raw(job_b)["ledger"][effect_name("push", push)], "confirmed")
        with self.subTest("a claim built for ANOTHER target at the same root is refused at each boundary"):
            other_target = {"repository_id": FIXTURE_TARGET["repository_id"] + 1, "repository": "other-owner/other"}
            _controller_claim.reset_claim()
            shutil.rmtree(box_b.directory / "controller")
            _controller_claim.initialize(box_b.directory, other_target)
            _controller_claim.acquire(box_b.directory, other_target, "fixture-c1", clock=box_b.clock)
            for phase in ("before", "confirm", "after"):
                refused("launch", launch, phase, box_b.directory)

    # ---- Task 2 -------------------------------------------------------------

    def jobs_box(self, name, count=3):
        """A sandbox with `count` active nomination-bound jobs whose authority files exist."""
        box = Sandbox(self, name)
        jobs = []
        for index in range(count):
            job, _ = box.add_job(index)
            box.authority.load(job)
            jobs.append(job)
        _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
        return box, jobs

    def report(self, box, kind, **kwargs):
        return report_failure(box.directory, kind, authority=box.authority, store=box.store, clock=self.clock,
                              **kwargs)

    def progress(self, box, jobs):
        return [may_progress(box.directory, job, authority=box.authority) for job in jobs]

    def test_scenario_job_failure_isolation(self):
        self.assertEqual(JOB_LOCAL_KINDS, ("check failed", "review failed", "build blocked", "action uncertain"))
        for index, kind in enumerate(JOB_LOCAL_KINDS):
            with self.subTest(kind=kind):
                box, jobs = self.jobs_box(f"local-{index}")
                self.assertEqual(classify(kind), "job-local")
                others = [box.authority_path(job).read_bytes() for job in jobs[1:]]
                result = self.report(box, kind, job_id=jobs[0]["id"])
                self.assertEqual(result, {"scope": "job-local", "kind": kind, "paused": [jobs[0]["id"]],
                                          "unreachable": []})
                self.assertEqual([box.authority.load(job)["paused"] for job in jobs], [True, False, False])
                self.assertEqual([box.authority_path(job).read_bytes() for job in jobs[1:]], others)
                self.assertFalse((box.directory / "controller" / "shared-pause.json").exists())
                self.assertEqual(self.progress(box, jobs), [False, True, True])
                # The unrelated jobs stay eligible to progress: a protected effect still passes the checkpoint.
                digest = bind_digest("push", jobs[1]["id"], {"label": kind})
                self.assertEqual(effect_checkpoint(jobs[1], "push", digest, "before").job_id, jobs[1]["id"])
                with self.assertRaises(CheckpointRefused) as caught:
                    effect_checkpoint(jobs[0], "push", bind_digest("push", jobs[0]["id"], {"label": kind}), "before")
                self.assertEqual(caught.exception.category, "paused")
        with self.subTest("a job-local failure needs exactly one known active job"):
            box, jobs = self.jobs_box("local-args")
            snapshot = tree_digest(box.directory)
            for bad_job in (None, "999-no-such-job", 5, ""):
                with self.assertRaises(ClaimError) as caught:
                    self.report(box, "check failed", job_id=bad_job)
                self.assertEqual(caught.exception.category, "invalid argument" if bad_job is None else "unknown job")
            with self.assertRaises(ClaimError) as caught:
                self.report(box, "state divergence", job_id=jobs[0]["id"])  # a shared kind is not about one job
            self.assertEqual(caught.exception.category, "invalid argument")
            self.assertEqual(tree_digest(box.directory), snapshot)
            self.assertEqual(self.progress(box, jobs), [True, True, True])

    def test_scenario_shared_authority_pause(self):
        self.assertEqual(SHARED_KINDS, ("claim lost", "ownership record unreadable", "genesis lost",
                                        "state divergence", "repository-safety signal"))
        legacy_job = {"id": "099-legacy-job", "issue": 55, "stage": "intake"}
        for index, kind in enumerate(SHARED_KINDS):
            with self.subTest(kind=kind):
                box, jobs = self.jobs_box(f"shared-{index}")
                ended, ended_nomination = box.add_job(3)  # a terminal job is not an active job
                with creation_lock(box.lock_path) as handle:
                    box.store.mark_terminal(ended["nomination"]["key"], creation_lock=handle)
                self.assertEqual(classify(kind), "shared")
                if kind == "claim lost":
                    _controller_claim.reset_claim()  # the claim itself is what was lost: no claim needed
                result = self.report(box, kind)
                ids = sorted(job["id"] for job in jobs)
                self.assertEqual(result, {"scope": "shared", "kind": kind, "paused": ids, "unreachable": []})
                shared = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
                self.assertRegex(shared["generation"], r"^[a-f0-9]{32}$")
                self.assertEqual(shared, {"version": 1, "at": self.clock.now, "kinds": [kind], "jobs": ids,
                                          "generation": shared["generation"]})
                self.assertEqual([box.authority.load(job)["paused"] for job in jobs], [True, True, True])
                self.assertEqual(self.progress(box, jobs), [False, False, False])
                self.assertFalse(box.authority_path(ended).exists())  # the terminal job was not touched
                self.assertTrue(may_progress(box.directory, legacy_job, authority=box.authority))
                if kind != "claim lost":
                    for job in jobs:
                        with self.assertRaises(CheckpointRefused) as caught:
                            effect_checkpoint(job, "push", bind_digest("push", job["id"], {"label": kind}),
                                              "before")
                        self.assertEqual(caught.exception.category, "paused")
                # A resume request is refused by default and changes nothing.
                snapshot = tree_digest(box.directory)
                for call in (lambda: request_resume(box.directory),
                             lambda: request_resume(box.directory, jobs[0]["id"])):
                    with self.assertRaises(ClaimError) as caught:
                        call()
                    self.assertEqual(caught.exception.category, "recovery gate required")
                self.assertEqual(tree_digest(box.directory), snapshot)
                self.assertEqual(self.progress(box, jobs), [False, False, False])
        with self.subTest("a second shared kind merges into the same record"):
            self.clock.advance(7)
            self.report(box, "genesis lost")
            merged = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
            self.assertEqual((merged["kinds"], merged["at"]), (sorted([SHARED_KINDS[-1], "genesis lost"]),
                                                               merged["at"]))
            self.assertLess(merged["at"], self.clock.now)  # the first pause time is kept
        with self.subTest("an unreadable shared pause record is still paused, and is replaced by a valid one"):
            box, jobs = self.jobs_box("shared-corrupt")
            path = box.directory / "controller" / "shared-pause.json"
            path.write_text("{not json")
            path.chmod(0o600)
            self.assertEqual(self.progress(box, jobs), [False, False, False])
            self.report(box, "state divergence")
            self.assertEqual(json.loads(path.read_text())["kinds"], ["state divergence"])
            self.assertEqual(self.progress(box, jobs), [False, False, False])
        with self.subTest("without the controller directory every job is still paused, then the failure is reported"):
            box, jobs = self.jobs_box("shared-no-directory")
            shutil.rmtree(box.directory / "controller")
            with self.assertRaises(ClaimError):
                self.report(box, "ownership record unreadable")
            self.assertEqual([box.authority.load(job)["paused"] for job in jobs], [True, True, True])
            self.assertEqual(self.progress(box, jobs), [False, False, False])

    def test_failure_kind_unclassified_refused(self):
        self.assertEqual(set(SHARED_KINDS) & set(JOB_LOCAL_KINDS), set())
        box, jobs = self.jobs_box("unclassified", 2)
        self.report(box, "check failed", job_id=jobs[0]["id"])  # something already paused: it must stay so
        snapshot = tree_digest(box.directory)
        for bad in ("bogus", "", None, 5, ["claim lost"], "CLAIM LOST", "claim lost ", "check  failed",
                    "state-divergence", "unknown"):
            with self.subTest(kind=bad):
                self.refused_claim("unclassified", classify, bad)
                self.refused_claim("unclassified", self.report, box, bad)
                self.refused_claim("unclassified", self.report, box, bad, job_id=jobs[1]["id"])
                self.assertEqual(tree_digest(box.directory), snapshot)  # pauses nothing, clears nothing
                self.assertEqual(self.progress(box, jobs), [False, True])
                self.assertFalse((box.directory / "controller" / "shared-pause.json").exists())

    # ---- remediation C, C1: the shared pause blocks admission ---------------------------------

    def test_remediation_c1_a_shared_pause_blocks_admission_and_queue_promotion(self):
        """C1: while a shared pause record exists (or cannot be read) neither a new nomination nor a queued one
        is admitted. Nothing is written or audited; the pause is read through the claim check the store already
        calls, so the store imports nothing upward."""
        from _nomination_queue import PassConfig, _pass_nomination, wake_up
        box = Sandbox(self, "c1-admission")
        store = make_store(box.directory, box.clock, box.lock_path, box.jobs,
                           claim_check=_controller_claim.require_held, tombstone_ceiling=30, resume_headroom=2)
        ensure_claim(box.directory, box.clock)
        pause_path = box.directory / "controller" / "shared-pause.json"

        def admit(nomination, *, full=False):
            with creation_lock(box.lock_path) as handle:
                return store.admit(nomination, creation_lock=handle, active_jobs=lambda issue: [],
                                   capacity=lambda: full)

        def refused_by_pause(call):
            before = tree_digest(box.directory)
            with self.assertRaises(NominationStoreError) as caught:
                call()
            self.assertEqual(getattr(caught.exception, "category", None), "shared pause active")
            self.assertIsInstance(caught.exception, NominationDeferred)  # deferred: nothing written
            self.assertEqual(tree_digest(box.directory), before)  # no record, no audit entry

        queued = fixture_nomination(5920, issue=920, created_at=box.clock.now, provider=box.provider)
        with self.subTest("positive control: with no pause a new nomination admits and a full one queues"):
            self.assertEqual(admit(fixture_nomination(5921, issue=921, created_at=box.clock.now)), ADMITTED)
            self.assertEqual(admit(queued, full=True), QUEUED)
        report_failure(box.directory, "repository-safety signal", authority=box.authority, store=store,
                       clock=box.clock)
        self.assertTrue(pause_path.exists())
        with self.subTest("a new nomination is not admitted while a shared pause exists"):
            refused_by_pause(lambda: admit(fixture_nomination(5922, issue=922, created_at=box.clock.now)))
            self.assertIsNone(store.read_record(fixture_nomination(5922, issue=922,
                                                                    created_at=box.clock.now).key))
        with self.subTest("a queued nomination is not promoted while a shared pause exists (store level)"):
            token_nonce = "c1-nonce-" + "0" * 32
            _nomination_store.register_pass_nonce(token_nonce)
            self.addCleanup(_nomination_store.clear_pass_nonce)
            record = store.read_record(queued.key)

            def promote():
                with creation_lock(box.lock_path) as handle:
                    return store.promote_queued(_pass_nomination(record, token_nonce), creation_lock=handle,
                                                active_jobs=lambda issue: [], capacity=lambda: False)

            refused_by_pause(promote)
            self.assertEqual(store.read_record(queued.key)["disposition"], QUEUED)
        with self.subTest("the wake-up pass reads and promotes nothing while a shared pause exists"):
            calls = []
            before = tree_digest(box.directory)
            result = wake_up(store, lambda nomination: calls.append(nomination.key), provider=box.provider,
                             reader=box.reader, allowlist_check=fixture_allowlist_check,
                             creation_lock=lambda: creation_lock(box.lock_path),
                             config=PassConfig(FixtureLimits.wake_up_nominations_per_pass,
                                               FixtureLimits.wake_up_scan_deadline_seconds,
                                               FixtureLimits.long_wait_audit_seconds))
            self.assertEqual((result.ran, result.reason, result.read, calls), (False, "shared pause active", 0, []))
            self.assertEqual(tree_digest(box.directory), before)
        with self.subTest("an unreadable shared pause record also blocks admission (fail closed)"):
            pause_path.write_text("{not json")
            refused_by_pause(lambda: admit(fixture_nomination(5923, issue=923, created_at=box.clock.now)))
        with self.subTest("positive control: with the pause gone admission resumes"):
            pause_path.unlink()
            self.assertEqual(admit(fixture_nomination(5924, issue=924, created_at=box.clock.now)), ADMITTED)
            record = store.read_record(queued.key)
            _nomination_store.register_pass_nonce(token_nonce)
            with creation_lock(box.lock_path) as handle:
                self.assertEqual(store.promote_queued(_pass_nomination(record, token_nonce), creation_lock=handle,
                                                      active_jobs=lambda issue: [], capacity=lambda: False),
                                 ADMITTED)

    # ---- gap closure 08.1: every admission write rechecks the claim and the pause (O-14) -------

    def test_gap_o14_a_pause_recorded_after_the_first_check_blocks_every_admission_write(self):
        """O-14: the claim check runs again immediately before each of the four admission and promotion writes, so
        a shared pause or a lost claim that appears after the first check writes no record and no audit entry.
        A pause recorded between that recheck and the atomic replace is still not seen (MD-3)."""
        from _nomination_queue import _pass_nomination
        nonce = "o14-nonce-" + "0" * 32
        self.addCleanup(_nomination_store.clear_pass_nonce)

        def pause(box, store):
            report_failure(box.directory, "repository-safety signal", authority=box.authority, store=store,
                           clock=box.clock)

        def release(box, store):
            _controller_claim.reset_claim()

        # (write, is it a queue promotion, the callable that injects, active_jobs answer, outcome, disposition)
        writes = (("admit duplicate", False, "active_jobs", ["001-other-job"], IGNORED_DUPLICATE,
                   IGNORED_DUPLICATE),
                  ("admit admission", False, "capacity", [], ADMITTED, "admitted-unpublished"),
                  ("promote duplicate", True, "active_jobs", ["001-other-job"], IGNORED_DUPLICATE,
                   IGNORED_DUPLICATE),
                  ("promote promotion", True, "capacity", [], ADMITTED, "admitted-unpublished"))
        injections = (("no injection", None, None), ("shared pause", pause, NominationPaused),
                      ("claim released", release, NominationDeferred))

        for number, (write, promotion, where, active, outcome, disposition) in enumerate(writes):
            for index, (label, inject, refusal) in enumerate(injections):
                with self.subTest(write=write, injection=label):
                    box = Sandbox(self, f"o14-{number}-{index}")
                    store = make_store(box.directory, box.clock, box.lock_path, box.jobs,
                                       claim_check=_controller_claim.require_held, tombstone_ceiling=30,
                                       resume_headroom=2)
                    ensure_claim(box.directory, box.clock)
                    nomination = fixture_nomination(5930, issue=930, created_at=box.clock.now,
                                                    provider=box.provider)
                    fired = []

                    def fire(callable_name):
                        if inject is not None and callable_name == where:
                            fired.append(callable_name)
                            inject(box, store)

                    def active_jobs(issue):
                        fire("active_jobs")
                        return list(active)

                    def capacity():
                        fire("capacity")
                        return False

                    with creation_lock(box.lock_path) as handle:
                        if promotion:
                            self.assertEqual(store.admit(nomination, creation_lock=handle,
                                                         active_jobs=lambda issue: [], capacity=lambda: True), QUEUED)
                            _nomination_store.register_pass_nonce(nonce)
                            call, argument = store.promote_queued, _pass_nomination(
                                store.read_record(nomination.key), nonce)
                        else:
                            call, argument = store.admit, nomination
                        before = tree_digest(box.directory / "nominations")
                        record = store.read_record(nomination.key)
                        audit = store.audit_records()
                        if inject is None:  # positive control: the write itself succeeds
                            self.assertEqual(call(argument, creation_lock=handle, active_jobs=active_jobs,
                                                  capacity=capacity), outcome)
                            self.assertEqual(store.read_record(nomination.key)["disposition"], disposition)
                            continue
                        with self.assertRaises(NominationStoreError) as caught:
                            call(argument, creation_lock=handle, active_jobs=active_jobs, capacity=capacity)
                    self.assertIs(type(caught.exception), refusal)
                    self.assertEqual(fired, [where])  # the first check had passed: the injection really ran
                    self.assertEqual(store.read_record(nomination.key), record)  # none, or still QUEUED
                    self.assertEqual(store.audit_records(), audit)
                    self.assertEqual(tree_digest(box.directory / "nominations"), before)

    def test_remediation_c1_the_pause_record_is_written_when_enumeration_raises_a_filesystem_error(self):
        """C1: an uncaught OSError while enumerating the active jobs (or a lost store directory) must not
        skip writing the shared pause record. The failure is still reported, as a categorized ClaimError."""
        for label, prepare in (
                ("enumeration raises PermissionError", lambda box: patch.object(
                    box.store, "active_bound_jobs", side_effect=PermissionError("fabricated"))),
                ("enumeration raises FileNotFoundError", lambda box: patch.object(
                    box.store, "active_bound_jobs", side_effect=FileNotFoundError("fabricated"))),
                ("enumeration raises a validation error", lambda box: patch.object(
                    box.store, "active_bound_jobs", side_effect=ValidationError("fabricated")))):
            with self.subTest(label):
                box, jobs = self.jobs_box("c1-" + label.replace(" ", "-"))
                with prepare(box):
                    with self.assertRaises(ClaimError) as caught:
                        self.report(box, "genesis lost")
                self.assertEqual(caught.exception.category, "record unreadable")
                pause = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
                self.assertEqual(pause["kinds"], ["genesis lost"])
                self.assertEqual(self.progress(box, jobs), [False, False, False])
        with self.subTest("the nominations directory was removed"):
            box, jobs = self.jobs_box("c1-store-removed")
            shutil.rmtree(box.directory / "nominations")
            with self.assertRaises(ClaimError) as caught:
                self.report(box, "state divergence")
            self.assertEqual(caught.exception.category, "record unreadable")
            pause = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
            self.assertEqual(pause["kinds"], ["state divergence"])
        with self.subTest("positive control: a healthy store still reports the paused jobs"):
            box, jobs = self.jobs_box("c1-healthy")
            self.assertEqual(self.report(box, "genesis lost")["paused"], sorted(job["id"] for job in jobs))


if __name__ == "__main__":
    unittest.main()
