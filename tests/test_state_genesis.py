"""AC-312, DR-09 (plan 08-06, task 1): the explicit sole state genesis record and its loss.

Offline; fakes and fabricated values only. Nothing here reaches a network, a model, GitHub or the real
factory tree: every test works in a temporary directory.

SCOPE, stated plainly: this is LOCAL-FILE genesis. Genesis agreement between hosts and divergence
between hosts need a shared canonical state source that does not exist and cannot be proven offline
(U-04 stays UNKNOWN; complete HOST-02 stays unmet in v0.3). The in-checkout state tree is lost by
`git clean -fdx`; these tests show that loss is DETECTED and paused on, never recovered from.
"""

import ast
import dataclasses
import inspect
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIRST_COMMENT, FIRST_ISSUE, FIXTURE_EPOCH, FIXTURE_TARGET, ROOT, FakePermissionReader,
                                 FakeProvider, FixtureClock, FixtureLimits, admit_under_lock, bound_job,
                                 creation_lock, fixture_allowlist_check, fixture_nomination, genesis_id_of,
                                 make_store, offline_effect_guard, tree_digest)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _effect_checkpoint
import _nomination_authority
import _nomination_store
import _state_genesis
from _effect_checkpoint import bind_digest, effect_checkpoint
from _effect_fence import AttemptRegistry, FenceError
from _nomination_provenance import Nomination
from _nomination_queue import PassNomination, _PassToken
from _state_genesis import (DIVERGENCE, GENESIS_LOST, GenesisError, check_consistency, check_loss,
                            create_genesis, verify)
from _validation_state import (ValidationError, new_run, propose, read_run, require_genesis,
                               require_unretired_record, retired_issue_numbers, retired_job_numbers, save_run)

DROP = object()  # a field to remove from a record in a test

BIN = ROOT / "factory" / "bin"
OTHER_TARGET = {"repository_id": 9002, "repository": "example/other-target"}
FIXED_ID = "ab" * 16


def bin_sources():
    """Every module under factory/bin: the extension-less job script and every .py file."""
    found = {path.stem: path for path in BIN.glob("*.py")}
    found["job"] = BIN / "job"
    return found


def genesis_creation_references(source):
    """Every way a source could reach the sole writer or its record: a definition, a name or attribute
    reference (calls included), an import of the name, or a string constant naming the function or the
    record file (a getattr or a hand-built path)."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == "create_genesis":
            found.append("defines create_genesis")
        elif isinstance(node, ast.Name) and node.id == "create_genesis":
            found.append("references create_genesis")
        elif isinstance(node, ast.Attribute) and node.attr == "create_genesis":
            found.append("references create_genesis")
        elif isinstance(node, ast.alias) and node.name == "create_genesis":
            found.append("imports create_genesis")
        elif isinstance(node, ast.Constant) and node.value in ("create_genesis", "genesis.json"):
            found.append(f"names {node.value}")
    return found


class GenesisTestCase(unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        _controller_claim.reset_claim()
        self.addCleanup(_nomination_store.reset_gate)
        self.addCleanup(_controller_claim.reset_claim)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    def assertCategory(self, category, function, *args, **kwargs):
        with self.assertRaises(GenesisError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.category, category)

    # ---- State genesis -------------------------------------------------------------------------

    def test_scenario_state_genesis(self):
        root = self.directory / "state"
        record = create_genesis(root, FIXTURE_TARGET, clock=FixtureClock(), id_source=lambda: FIXED_ID)
        path = root / "genesis" / "genesis.json"
        with self.subTest("exactly one record, owner-only, with the declared fields"):
            self.assertEqual(sorted(os.listdir(root)), ["genesis"])
            self.assertEqual(os.listdir(root / "genesis"), ["genesis.json"])  # no temporary file left
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(path.read_text()), record)
            self.assertEqual(sorted(record), ["created_at", "digest", "genesis_id", "repository",
                                              "repository_id", "version"])
            self.assertEqual((record["genesis_id"], record["created_at"]), (FIXED_ID, FIXTURE_EPOCH))
            self.assertEqual((record["repository_id"], record["repository"]),
                             (FIXTURE_TARGET["repository_id"], FIXTURE_TARGET["repository"]))
            self.assertEqual(verify(root, FIXTURE_TARGET), record)
        before = path.read_bytes()
        with self.subTest("a second create with IDENTICAL content is refused"):
            self.assertCategory("already exists", create_genesis, root, FIXTURE_TARGET, clock=FixtureClock(),
                                id_source=lambda: FIXED_ID)
            self.assertEqual(path.read_bytes(), before)
        with self.subTest("a competing create with a different id, time or target is refused"):
            later = FixtureClock()
            later.advance(5)
            self.assertCategory("already exists", create_genesis, root, FIXTURE_TARGET, clock=later)
            self.assertCategory("already exists", create_genesis, root, OTHER_TARGET, clock=FixtureClock())
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(os.listdir(root / "genesis"), ["genesis.json"])
        with self.subTest("the default id is random and well formed"):
            ids = set()
            for index in range(3):
                other = create_genesis(self.directory / f"random-{index}", FIXTURE_TARGET, clock=FixtureClock())
                self.assertRegex(other["genesis_id"], r"^[0-9a-f]{32}$")
                ids.add(other["genesis_id"])
            self.assertEqual(len(ids), 3)
        with self.subTest("racing creators: exactly one wins and the record is the winner's"):
            raced = self.directory / "raced"
            outcomes, barrier = [], threading.Barrier(8)

            def contender(index):
                barrier.wait()
                try:
                    outcomes.append(("won", create_genesis(raced, FIXTURE_TARGET, clock=FixtureClock(),
                                                           id_source=lambda: f"{index:032x}")))
                except GenesisError as error:
                    outcomes.append((error.category, None))

            threads = [threading.Thread(target=contender, args=(index,)) for index in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            winners = [record for outcome, record in outcomes if outcome == "won"]
            self.assertEqual(len(winners), 1)
            self.assertEqual([outcome for outcome, _ in outcomes].count("already exists"), 7)
            self.assertEqual(verify(raced, FIXTURE_TARGET), winners[0])
            self.assertEqual(os.listdir(raced / "genesis"), ["genesis.json"])
        with self.subTest("verify never creates, and refuses another target"):
            fresh = self.directory / "never-created"
            self.assertCategory("absent", verify, fresh, FIXTURE_TARGET)
            self.assertFalse(fresh.exists())
            self.assertCategory("target mismatch", verify, root, OTHER_TARGET)
        with self.subTest("invalid arguments create nothing"):
            invalid = self.directory / "invalid"
            for kwargs in ({"clock": None}, {"clock": lambda: 0}, {"clock": lambda: True},
                           {"clock": FixtureClock(), "id_source": lambda: "not-hex"}):
                self.assertCategory("invalid argument", create_genesis, invalid, FIXTURE_TARGET, **kwargs)
            self.assertCategory("invalid argument", create_genesis, invalid, {"repository_id": 1},
                                clock=FixtureClock())
            self.assertFalse(invalid.exists())

    # ---- no automatic caller -------------------------------------------------------------------

    def test_genesis_create_has_no_automatic_caller(self):
        found = {}
        for name, path in sorted(bin_sources().items()):
            references = genesis_creation_references(path.read_text())
            if references:
                found[name] = references
        self.assertEqual(found, {"_state_genesis": ["defines create_genesis", "names genesis.json"],
                                 "job": ["imports create_genesis", "references create_genesis"]})
        with self.subTest("the genesis module itself never calls its own writer"):
            tree = ast.parse(bin_sources()["_state_genesis"].read_text())
            calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                     and getattr(node.func, "id", getattr(node.func, "attr", None)) == "create_genesis"]
            self.assertEqual(calls, [])
        with self.subTest("positive controls: the scan sees every way of reaching the writer"):
            controls = {
                "a direct call": ("def f():\n    create_genesis(root, target, clock=clock)\n",
                                  ["references create_genesis"]),
                "an attribute call": ("import _state_genesis\n_state_genesis.create_genesis(r, t, clock=c)\n",
                                      ["references create_genesis"]),
                "an import": ("from _state_genesis import create_genesis\n", ["imports create_genesis"]),
                "a getattr by name": ("f = getattr(mod, 'create_genesis')\n", ["names create_genesis"]),
                "a hand-built record path": ("p = root / 'genesis' / 'genesis.json'\n", ["names genesis.json"]),
                "a redefinition": ("def create_genesis(*a):\n    pass\n", ["defines create_genesis"]),
            }
            for label, (source, expected) in controls.items():
                with self.subTest(label):
                    self.assertEqual(genesis_creation_references(source), expected)
            self.assertEqual(genesis_creation_references("def verify():\n    return None\n"), [])

    # ---- Genesis loss --------------------------------------------------------------------------

    def damage(self, box, variant):
        """Damage the genesis record of one sandbox in a named way; return the expected category."""
        root = box.directory
        path = root / "genesis" / "genesis.json"
        if variant == "record deleted":
            path.unlink()
            return "absent"
        if variant == "genesis directory deleted":
            shutil.rmtree(root / "genesis")
            return "absent"
        if variant == "garbage":
            path.write_bytes(b"not json at all")
        elif variant == "empty":
            path.write_bytes(b"")
        elif variant == "digest no longer matches":
            data = json.loads(path.read_text())
            data["created_at"] += 1
            path.write_text(json.dumps(data))
        elif variant == "extra key":
            data = json.loads(path.read_text())
            data["extra"] = 1
            path.write_text(json.dumps(data))
        elif variant == "readable by others":
            path.chmod(0o644)
        elif variant == "a symlink in place":
            other = self.directory / f"valid-elsewhere-{box.directory.name}.json"
            other.write_bytes(path.read_bytes())
            other.chmod(0o600)
            path.unlink()
            path.symlink_to(other)
        elif variant == "a record for another target":
            donor = self.directory / f"donor-{box.directory.name}"
            create_genesis(donor, OTHER_TARGET, clock=FixtureClock())
            path.write_bytes((donor / "genesis" / "genesis.json").read_bytes())
            return "target mismatch"
        else:
            raise AssertionError(variant)
        return "unreadable"

    def test_scenario_genesis_loss(self):
        variants = ("record deleted", "genesis directory deleted", "garbage", "empty",
                    "digest no longer matches", "extra key", "readable by others", "a symlink in place",
                    "a record for another target")
        self.assertIn(GENESIS_LOST, _controller_claim.SHARED_KINDS)  # the kind the claim classifies as shared
        for index, variant in enumerate(variants):
            with self.subTest(variant):
                box = Sandbox(self, f"loss-{index}")
                box.add_job()
                good = check_loss(box.directory, FIXTURE_TARGET, pause=lambda kind: self.fail("healthy"))
                self.assertTrue(good["ok"])  # a healthy genesis pauses nothing
                category = self.damage(box, variant)
                path = box.directory / "genesis" / "genesis.json"
                existed = path.exists() or path.is_symlink()
                damaged = path.read_bytes() if existed and path.is_file() else None
                before = tree_digest(box.directory)
                calls = []
                result = check_loss(box.directory, FIXTURE_TARGET, pause=calls.append)
                self.assertEqual(result, {"ok": False, "category": category, "paused": True})
                self.assertEqual(calls, [GENESIS_LOST])
                # Not recreated, not repaired: the record is exactly as damaged, and nothing else was touched
                # (no job, intent, nomination, authority, claim or audit change anywhere in the state tree).
                self.assertEqual(path.exists() or path.is_symlink(), existed)
                if damaged is not None:
                    self.assertEqual(path.read_bytes(), damaged)
                self.assertEqual(tree_digest(box.directory), before)
                self.assertEqual(box.intents(), [])
                # Asking again (a restart) pauses again and still recreates nothing.
                again = []
                self.assertEqual(check_loss(box.directory, FIXTURE_TARGET, pause=again.append)["paused"], True)
                self.assertEqual(again, [GENESIS_LOST])
                self.assertEqual(tree_digest(box.directory), before)
                self.assertCategory(category, verify, box.directory, FIXTURE_TARGET)
        with self.subTest("the whole state tree is gone (git clean -fdx): detected, nothing recreated"):
            box = Sandbox(self, "cleaned")
            box.add_job()
            _controller_claim.reset_claim()  # the claim lock file is part of the deleted tree
            shutil.rmtree(box.directory)
            calls = []
            result = check_loss(box.directory, FIXTURE_TARGET, pause=calls.append)
            self.assertEqual(result, {"ok": False, "category": "absent", "paused": True})
            self.assertEqual(calls, [GENESIS_LOST])
            self.assertFalse(box.directory.exists())  # no restart from an empty tree
            self.assertCategory("absent", verify, box.directory, FIXTURE_TARGET)
        with self.subTest("the pause callable is the shared failure report: every active job is paused"):
            box = Sandbox(self, "real-pause")
            job, _ = box.add_job()
            state = box.authority.load(job)
            self.assertFalse(state["paused"])
            self.damage(box, "record deleted")
            nominations, jobs = tree_digest(box.store.directory), tree_digest(box.jobs)

            def report(kind):
                return _controller_claim.report_failure(box.directory, kind, authority=box.authority,
                                                        store=box.store, clock=box.clock)

            result = check_loss(box.directory, FIXTURE_TARGET, pause=report)
            self.assertEqual(result, {"ok": False, "category": "absent", "paused": True})
            self.assertTrue(box.authority.load(job)["paused"])
            self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))
            pause = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
            self.assertEqual(pause["kinds"], [GENESIS_LOST])
            self.assertEqual(pause["jobs"], [job["id"]])
            self.assertFalse((box.directory / "genesis" / "genesis.json").exists())  # still lost
            self.assertEqual((tree_digest(box.store.directory), tree_digest(box.jobs)), (nominations, jobs))
            self.assertEqual(box.intents(), [])
        with self.subTest("a pause that fails is reported, never swallowed"):
            box = Sandbox(self, "pause-fails")
            self.damage(box, "record deleted")

            def broken(kind):
                raise RuntimeError("pause backend down")

            self.assertCategory("pause failed", check_loss, box.directory, FIXTURE_TARGET, pause=broken)
            self.assertCategory("invalid argument", check_loss, box.directory, FIXTURE_TARGET, pause=None)
        with self.subTest("the public surface is the explicit create, verify and the loss and consistency checks"):
            public = [name for name in dir(_state_genesis) if not name.startswith("_")
                      and callable(getattr(_state_genesis, name)) and getattr(
                          getattr(_state_genesis, name), "__module__", None) == "_state_genesis"]
            self.assertEqual(sorted(public), ["GenesisError", "check_consistency", "check_loss", "create_genesis",
                                              "verify"])
    # ---- State divergence (plan 08-06 task 2) -----------------------------------------------------------

    def healthy(self, name, jobs=2):
        """A sandbox with `jobs` nomination-bound jobs, every family genesis-stamped and populated: the
        claim, the store header, one authority record per job and one attempt registry per job."""
        box = Sandbox(self, name)
        genesis = genesis_id_of(box.directory)
        made = [box.add_job(index)[0] for index in range(jobs)]
        registry = AttemptRegistry(box.directory, genesis_id=genesis)
        for job in made:
            box.authority.load(job)
            registry.issue(job, "push")
        return box, made, registry, genesis

    @staticmethod
    def readers(box, registry):
        return {"claim": lambda: _controller_claim.genesis_reading(box.directory, FIXTURE_TARGET),
                "store": box.store.genesis_reading, "authority": box.authority.genesis_reading,
                "registry": registry.genesis_reading}

    @staticmethod
    def rewrite(path, **changes):
        data = json.loads(path.read_text())
        for name, value in changes.items():
            if value is DROP:
                data.pop(name, None)
            else:
                data[name] = value
        path.write_text(json.dumps(data, sort_keys=True) + "\n")

    def test_scenario_state_divergence(self):
        self.assertIn(DIVERGENCE, _controller_claim.SHARED_KINDS)
        other = "cd" * 16

        def claim_file(box):
            return box.directory / "controller" / "claim.json"

        def header_file(box):
            return box.store.directory / "header.json"

        def a_file(box, job):
            return box.directory / "authority" / f"a-{job['id']}.json"

        def i_file(box, job):
            return box.directory / "fence" / f"i-{job['id']}.json"

        def recreate_store(box, jobs):
            shutil.rmtree(box.store.directory)
            box.store.directory.mkdir(mode=0o700)

        def garbage(path):
            path.write_bytes(b"not json")

        claim_bad = [{"family": "claim", "problem": "genesis mismatch"}]
        store_bad = [{"family": "store", "problem": "genesis mismatch"}]
        auth_bad = [{"family": "authority", "problem": "genesis mismatch"}]
        reg_bad = [{"family": "registry", "problem": "genesis mismatch"}]
        everyone, first, second = "all", 0, 1
        # (label, damage, affected jobs, findings)
        cases = (
            ("claim carries another genesis", lambda b, j: self.rewrite(claim_file(b), genesis_id=other),
             everyone, claim_bad),
            ("claim lost its header", lambda b, j: self.rewrite(claim_file(b), genesis_id=DROP), everyone,
             claim_bad),
            ("claim record corrupt", lambda b, j: garbage(claim_file(b)), everyone,
             [{"family": "claim", "problem": "unreadable"}]),
            ("claim directory lost", lambda b, j: shutil.rmtree(b.directory / "controller"), everyone,
             [{"family": "claim", "problem": "missing family"}]),
            ("store header names another genesis",
             lambda b, j: self.rewrite(header_file(b), genesis_id=other), everyone, store_bad),
            ("store header deleted", lambda b, j: header_file(b).unlink(), everyone, store_bad),
            ("store recreated empty without a header (restart after loss)", recreate_store, everyone, store_bad),
            ("tombstone store lost while authority records exist",
             lambda b, j: shutil.rmtree(b.store.directory), everyone,
             [{"family": "store", "problem": "missing family"}]),
            ("authority record of one job names another genesis",
             lambda b, j: self.rewrite(a_file(b, j[0]), genesis_id=other), first, auth_bad),
            ("authority record of one job lost its header",
             lambda b, j: self.rewrite(a_file(b, j[0]), genesis_id=DROP), first, auth_bad),
            ("authority record of one job corrupt", lambda b, j: garbage(a_file(b, j[0])), first, auth_bad),
            ("authority directory lost while attempt registries exist",
             lambda b, j: shutil.rmtree(b.directory / "authority"), everyone,
             [{"family": "authority", "problem": "missing family"}]),
            ("authority file of one job deleted while its attempt registry survives (the 08-02 hazard)",
             lambda b, j: a_file(b, j[0]).unlink(), first,
             [{"family": "authority", "problem": "missing job record"}]),
            ("attempt registry of one job names another genesis",
             lambda b, j: self.rewrite(i_file(b, j[1]), genesis_id=other), second, reg_bad),
            ("attempt registry of one job lost its header",
             lambda b, j: self.rewrite(i_file(b, j[1]), genesis_id=DROP), second, reg_bad),
        )
        with self.subTest("healthy: every family agrees, nothing is paused"):
            box, jobs, registry, genesis = self.healthy("healthy")
            result = check_consistency(box.directory, FIXTURE_TARGET, families=self.readers(box, registry),
                                       pause=lambda kind, names: self.fail("healthy"))
            self.assertEqual(result, {"ok": True, "genesis_id": genesis})
            for family in (json.loads(claim_file(box).read_text()), json.loads(header_file(box).read_text()),
                           json.loads(a_file(box, jobs[0]).read_text()), json.loads(i_file(box, jobs[1]).read_text())):
                self.assertEqual(family["genesis_id"], genesis)  # every family carries the id
        for index, (label, damage, scope, findings) in enumerate(cases):
            with self.subTest(label):
                box, jobs, registry, _ = self.healthy(f"divergent-{index}")
                families = self.readers(box, registry)
                damage(box, jobs)
                expected = sorted(job["id"] for job in jobs) if scope == everyone else [jobs[scope]["id"]]
                snapshot = tree_digest(box.directory)
                listing = sorted(str(path.relative_to(box.directory)) for path in box.directory.rglob("*"))
                calls = []
                result = check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                           pause=lambda kind, names: calls.append((kind, list(names))))
                self.assertEqual(result, {"ok": False, "paused": True, "jobs": expected, "findings": findings})
                self.assertEqual(calls, [(DIVERGENCE, expected)])  # one pause, the shared kind, the affected jobs
                # Nothing selected, overwritten, deleted or created: every byte and every path is as damaged.
                self.assertEqual(tree_digest(box.directory), snapshot)
                self.assertEqual(sorted(str(path.relative_to(box.directory)) for path in box.directory.rglob("*")),
                                 listing)
                again = []
                check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                  pause=lambda kind, names: again.append((kind, list(names))))
                self.assertEqual((again, tree_digest(box.directory)), (calls, snapshot))
        with self.subTest("a mismatching authority record is never used: its job cannot progress"):
            box, jobs, registry, _ = self.healthy("never-selected")
            self.rewrite(a_file(box, jobs[0]), genesis_id=other)
            before = a_file(box, jobs[0]).read_bytes()
            with self.assertRaises(_nomination_authority.AuthorityError) as caught:
                box.authority.load(jobs[0])
            self.assertEqual(caught.exception.category, "authority mismatch")
            self.assertFalse(_controller_claim.may_progress(box.directory, jobs[0], authority=box.authority))
            self.assertTrue(_controller_claim.may_progress(box.directory, jobs[1], authority=box.authority))
            self.assertEqual(a_file(box, jobs[0]).read_bytes(), before)
        with self.subTest("an unreadable reader is a divergence of every known job; bad arguments are refused"):
            box, jobs, registry, _ = self.healthy("reader-fails")
            families = self.readers(box, registry)

            def broken():
                raise RuntimeError("reader down")

            families["registry"] = broken
            calls = []
            result = check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                       pause=lambda kind, names: calls.append((kind, list(names))))
            self.assertEqual(result["findings"], [{"family": "registry", "problem": "unreadable"}])
            self.assertEqual(calls, [(DIVERGENCE, sorted(job["id"] for job in jobs))])
            good = self.readers(box, registry)
            self.assertCategory("invalid argument", check_consistency, box.directory, FIXTURE_TARGET,
                                families=good, pause=None)
            self.assertCategory("invalid argument", check_consistency, box.directory, FIXTURE_TARGET,
                                families={"claim": good["claim"]}, pause=lambda kind, names: None)
            self.assertCategory("invalid argument", check_consistency, box.directory, FIXTURE_TARGET,
                                families={**good, "extra": good["claim"]}, pause=lambda kind, names: None)

            def pause_down(kind, names):
                raise RuntimeError("pause backend down")

            before = tree_digest(box.directory)
            self.assertCategory("pause failed", check_consistency, box.directory, FIXTURE_TARGET,
                                families=families, pause=pause_down)
            self.assertEqual(tree_digest(box.directory), before)
        with self.subTest("a lost genesis pauses everything known and is not recreated"):
            box, jobs, registry, _ = self.healthy("genesis-gone")
            families = self.readers(box, registry)
            shutil.rmtree(box.directory / "genesis")
            snapshot = tree_digest(box.directory)
            calls = []
            result = check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                       pause=lambda kind, names: calls.append((kind, list(names))))
            expected = sorted(job["id"] for job in jobs)
            self.assertEqual(result, {"ok": False, "paused": True, "jobs": expected,
                                      "findings": [{"family": "genesis", "problem": "absent"}]})
            self.assertEqual(calls, [(GENESIS_LOST, expected)])
            self.assertEqual(tree_digest(box.directory), snapshot)
            self.assertFalse((box.directory / "genesis").exists())
        with self.subTest("the real shared failure report pauses every job and keeps the files"):
            box, jobs, registry, _ = self.healthy("real-pause")
            families = self.readers(box, registry)
            self.rewrite(claim_file(box), genesis_id=other)
            damaged = claim_file(box).read_bytes()

            def report(kind, names):
                return _controller_claim.report_failure(box.directory, kind, authority=box.authority,
                                                        store=box.store, clock=box.clock)

            result = check_consistency(box.directory, FIXTURE_TARGET, families=families, pause=report)
            self.assertFalse(result["ok"])
            for job in jobs:
                self.assertTrue(box.authority.load(job)["paused"])
                self.assertFalse(_controller_claim.may_progress(box.directory, job, authority=box.authority))
            self.assertEqual(claim_file(box).read_bytes(), damaged)  # the mismatching claim is left exactly as is
            pause = json.loads((box.directory / "controller" / "shared-pause.json").read_text())
            self.assertEqual(pause["kinds"], [DIVERGENCE])
        with self.subTest("the 08-02 hazard: detected only while another record still references the job"):
            box, jobs, registry, genesis = self.healthy("hazard", jobs=3)
            lone = jobs[2]
            # A job that never had an attempt registry or observation: nothing else references its authority.
            lone_registry = i_file(box, lone)
            lone_registry.unlink()
            families = self.readers(box, registry)
            a_file(box, lone).unlink()
            result = check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                       pause=lambda kind, names: self.fail("nothing references the lone job"))
            self.assertEqual(result, {"ok": True, "genesis_id": genesis})  # NOT detected: a known limit
            # The referenced job IS detected, and only until anything loads its authority again.
            a_file(box, jobs[0]).unlink()
            calls = []
            result = check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                       pause=lambda kind, names: calls.append((kind, list(names))))
            self.assertEqual(calls, [(DIVERGENCE, [jobs[0]["id"]])])
            self.assertFalse(a_file(box, jobs[0]).exists())  # the check recreated nothing
            # Superseded assertion (remediation A, F3): a plain load used to re-create the authority from the
            # job's marker (revision 1, unpaused), erasing replay history. It is now refused and recreates
            # nothing, so the check keeps detecting the loss instead of being defeated by a load.
            with self.assertRaises(_nomination_authority.AuthorityError) as refused:
                box.authority.load(jobs[0])
            self.assertEqual(refused.exception.category, "authority unreadable")
            self.assertFalse(a_file(box, jobs[0]).exists())
            with self.assertRaises(_nomination_authority.AuthorityError):
                box.authority.load(lone)  # the lone job too: it was initialised, so its marker survives
            again = []
            late = check_consistency(box.directory, FIXTURE_TARGET, families=families,
                                     pause=lambda kind, names: again.append((kind, list(names))))
            self.assertEqual((late["ok"], again), (False, [(DIVERGENCE, [jobs[0]["id"]])]))  # still detected
        with self.subTest("the attempt registry never silently accepts another genesis or a missing header"):
            box, jobs, registry, genesis = self.healthy("registry-strict", jobs=3)
            path = i_file(box, jobs[0])
            before = path.read_bytes()
            for label, reader in (("no expectation", AttemptRegistry(box.directory)),
                                  ("another genesis", AttemptRegistry(box.directory, genesis_id=other))):
                with self.subTest(label):
                    with self.assertRaises(FenceError) as caught:
                        reader.status(jobs[0], "0" * 64)
                    self.assertEqual(caught.exception.category, "registry unreadable")
                    self.assertEqual(path.read_bytes(), before)
            self.assertEqual(registry.status(jobs[0], "0" * 64), "unissued")  # the matching registry reads it
            legacy = AttemptRegistry(box.directory)  # no genesis: the 08-05 shape, headerless
            i_file(box, jobs[2]).unlink()  # start this job's registry afresh, as a legacy writer would
            identity = legacy.issue(jobs[2], "push")
            self.assertNotIn("genesis_id", json.loads(i_file(box, jobs[2]).read_text()))
            self.assertEqual(legacy.status(jobs[2], identity), "issued")
            with self.assertRaises(FenceError):
                registry.status(jobs[2], identity)  # a headerless file beside a genesis is refused
            for bad in ("nope", 5, "AB" * 16):
                with self.assertRaises(FenceError):
                    AttemptRegistry(box.directory, genesis_id=bad)
        with self.subTest("a claim and a store header with an invalid id are refused, not written"):
            fresh = self.directory / "invalid-ids"
            with self.assertRaises(_controller_claim.ClaimError):
                _controller_claim.initialize(fresh, FIXTURE_TARGET, genesis_id="not-an-id")
            self.assertFalse(fresh.exists())
            box, _, _, genesis = self.healthy("stamp-rules", jobs=1)
            self.assertFalse(box.store.stamp_genesis(genesis))  # the same id again: a no-op, not a rewrite
            with self.assertRaises(_nomination_store.NominationStoreError):
                box.store.stamp_genesis(other)  # another id: refused
            with self.assertRaises(_nomination_store.NominationStoreError):
                box.store.stamp_genesis("not-an-id")
            self.assertEqual(box.store.genesis_id(), genesis)

    # ---- remediation B, G6: genesis reaches every checkpoint-created file and every store mutator ----------

    def test_remediation_g6_checkpoint_created_files_carry_the_store_genesis(self):
        _effect_checkpoint.reset()
        self.addCleanup(_effect_checkpoint.reset)
        with self.subTest("a registry and an authority created by the checkpoint carry the store's genesis"):
            box = Sandbox(self, "g6-created")
            genesis = genesis_id_of(box.directory)
            self.assertIsNotNone(genesis)
            job, _ = box.add_job()
            _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
            effect_checkpoint(job, "push", bind_digest("push", job["id"], {"n": 1}), "before")
            registry_file = box.directory / "fence" / f"i-{job['id']}.json"
            self.assertEqual(json.loads(registry_file.read_text()).get("genesis_id"), genesis)
            self.assertEqual(box.raw(job).get("genesis_id"), genesis)
            calls = []
            check_consistency(box.directory, FIXTURE_TARGET,
                              families=self.readers(box, AttemptRegistry(box.directory, genesis_id=genesis)),
                              pause=lambda kind, jobs: calls.append((kind, jobs)))
            self.assertEqual(calls, [])  # no divergence: nothing headerless beside a stamped store
        with self.subTest("an existing stamped registry is not rejected by the checkpoint"):
            box = Sandbox(self, "g6-existing")
            genesis = genesis_id_of(box.directory)
            job, _ = box.add_job()
            AttemptRegistry(box.directory, genesis_id=genesis).issue(job, "launch-earlier")
            _effect_checkpoint.configure(box.store, box.provider, box.reader, fixture_allowlist_check)
            evidence = effect_checkpoint(job, "push", bind_digest("push", job["id"], {"n": 2}), "before")
            self.assertEqual(evidence.job_id, job["id"])
            stamped = json.loads((box.directory / "fence" / f"i-{job['id']}.json").read_text())
            self.assertEqual(stamped["genesis_id"], genesis)
            self.assertEqual(len(stamped["identities"]), 2)
        with self.subTest("positive control: a store that never had a genesis keeps the headerless legacy shape"):
            legacy = self.directory / "g6-legacy"
            legacy.mkdir()
            clock, lock_path, provider = FixtureClock(), legacy / ".creation.lock", FakeProvider()
            store = make_store(legacy, clock, lock_path, legacy / "jobs", genesis=False)
            job = bound_job(store, lock_path, fixture_nomination(5001, issue=301, provider=provider),
                            "001-fixture-job")
            _effect_checkpoint.configure(store, provider, FakePermissionReader("write"), fixture_allowlist_check)
            effect_checkpoint(job, "push", bind_digest("push", job["id"], {"n": 3}), "before")
            legacy_file = json.loads((legacy / "fence" / f"i-{job['id']}.json").read_text())
            self.assertNotIn("genesis_id", legacy_file)

    def prepare_mutator_calls(self, box):
        """Valid state for, and one call of, every public store mutator that must verify the genesis. Each
        call would succeed on a healthy store (the positive control runs them all)."""
        lock = box.lock_path
        store = box.store

        def admitted(comment, issue, *, full=False):
            nomination = fixture_nomination(comment, issue=issue, provider=box.provider)
            with creation_lock(lock) as handle:
                store.admit(nomination, creation_lock=handle, active_jobs=lambda candidate: [],
                            capacity=lambda: full)
            return nomination

        to_bind, to_publish, to_end = admitted(6001, 701), admitted(6002, 702), admitted(6003, 703)
        queued_promote, queued_invalid = admitted(6004, 704, full=True), admitted(6005, 705, full=True)
        with creation_lock(lock) as handle:
            store.bind_job(to_publish.key, "702-job", creation_lock=handle)
            store.bind_job(to_end.key, "703-job", creation_lock=handle)
            store.mark_published(to_end.key, creation_lock=handle)
        fresh = {name: fixture_nomination(6010 + index, issue=710 + index, provider=box.provider)
                 for index, name in enumerate(("admit", "admit_resume", "check_resume", "record_resume"))}
        promotion = PassNomination(**{f.name: getattr(queued_promote, f.name)
                                      for f in dataclasses.fields(Nomination)},
                                   pass_token=_PassToken("a" * 32, queued_promote.key))
        _nomination_store.register_pass_nonce("a" * 32)
        self.addCleanup(_nomination_store.clear_pass_nonce)
        return {
            "admit": lambda h: store.admit(fresh["admit"], creation_lock=h, active_jobs=lambda i: [],
                                           capacity=lambda: False),
            "bind_job": lambda h: store.bind_job(to_bind.key, "701-job", creation_lock=h),
            "mark_published": lambda h: store.mark_published(to_publish.key, creation_lock=h),
            "mark_terminal": lambda h: store.mark_terminal(to_end.key, creation_lock=h),
            "mark_job_terminal": lambda h: store.mark_job_terminal("702-job", creation_lock=h),
            "admit_resume": lambda h: store.admit_resume(fresh["admit_resume"], creation_lock=h),
            "check_resume": lambda h: store.check_resume(fresh["check_resume"], creation_lock=h),
            "record_resume": lambda h: store.record_resume(fresh["record_resume"], "713-job", creation_lock=h),
            "promote_queued": lambda h: store.promote_queued(promotion, creation_lock=h,
                                                             active_jobs=lambda i: [], capacity=lambda: False),
            "mark_invalid": lambda h: store.mark_invalid(queued_invalid.key, creation_lock=h),
            "audit_transition": lambda h: store.audit_transition(to_bind.key, 7001, fresh["admit"].key, 7002),
            "audit_long_wait": lambda h: store.audit_long_wait(queued_promote.key),
            "maintain": lambda h: store.maintain(creation_lock=h),
            "reconcile": lambda h: store.reconcile(creation_lock=h),  # last: it settles unpublished records
        }

    def test_remediation_g6_every_store_mutator_verifies_the_genesis(self):
        read_only = {"read_record", "entries", "active_bound_jobs", "queued", "audit_records", "genesis_id",
                     "genesis_reading", "now", "verified_genesis_id", "verify_claim_binding"}
        # stamp_genesis writes the header itself (explicit setup, never an admission path); audit records only a
        # fixed category of an untrusted or invalid request (it reaches no nomination state and must keep working
        # when the genesis is the thing that failed).
        exempt = {"stamp_genesis", "audit"}
        writing = ("write_private", "self._write", "os.unlink", "os.rename", "O_CREAT")
        box = Sandbox(self, "g6-mutators-healthy")
        calls = self.prepare_mutator_calls(box)
        public = {name for name, _ in inspect.getmembers(_nomination_store.NominationStore, inspect.isfunction)
                  if not name.startswith("_")}
        with self.subTest("every public method is classified (a new mutator must be added here, with a call)"):
            self.assertEqual(public, read_only | exempt | set(calls))
            self.assertEqual(set(calls) & (read_only | exempt), set())
        with self.subTest("a method classified read-only writes nothing"):
            for name in sorted(read_only):
                source = inspect.getsource(getattr(_nomination_store.NominationStore, name))
                for token in writing:
                    self.assertNotIn(token, source, f"{name} is classified read-only but contains {token}")
        with self.subTest("positive control: every prepared call succeeds on a healthy store"):
            for name, call in calls.items():
                with creation_lock(box.lock_path) as handle:
                    call(handle)
        broken = Sandbox(self, "g6-mutators-broken")
        calls = self.prepare_mutator_calls(broken)
        (broken.directory / "genesis" / "genesis.json").unlink()  # the genesis is lost
        for name, call in calls.items():
            with self.subTest(mutator=name):
                before = tree_digest(broken.store.directory)
                with creation_lock(broken.lock_path) as handle:
                    with self.assertRaises(_nomination_store.NominationStoreError) as caught:
                        call(handle)
                self.assertIn("state genesis", str(caught.exception))
                self.assertEqual(tree_digest(broken.store.directory), before)  # nothing written, nothing audited

    # ---- run-level optional keyword and legacy shape ----------------------------------------------------

    def test_run_level_genesis_optional_keyword(self):
        genesis = "ab" * 16
        base = new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1})
        bound = new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}, genesis_id=genesis)
        with self.subTest("recorded only when supplied"):
            self.assertNotIn("genesis_id", base)
            self.assertEqual(set(bound), set(base) | {"genesis_id"})
            self.assertEqual(bound["genesis_id"], genesis)
            for bad in ("", "xyz", "AB" * 16, "ab" * 15, 7, b"ab" * 16):
                with self.assertRaises(ValidationError):
                    new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1}, genesis_id=bad)
        with self.subTest("the run reader is lenient about the extra key: both shapes round-trip"):
            for label, run in (("legacy", base), ("bound", bound)):
                path = self.directory / f"{label}.json"
                save_run(path, run)
                self.assertEqual(read_run(path), run)
        with self.subTest("require_genesis verifies the id and nothing else"):
            require_genesis(bound, genesis)
            for run, wanted in ((bound, "cd" * 16), (base, genesis), ({"genesis_id": "cd" * 16}, genesis)):
                with self.assertRaises(ValidationError):
                    require_genesis(run, wanted)
            for bad in (None, "nope", 5):
                with self.assertRaises(ValidationError):
                    require_genesis(bound, bad)
        with self.subTest("the digest-bound action dict gains no key from the genesis id"):
            self.assertEqual(frozenset(propose(bound, "read", "failing-check", {"a": 1})),
                             frozenset(propose(base, "read", "failing-check", {"a": 1})))

    def test_legacy_run_shape_and_retired_pins_unchanged(self):
        with self.subTest("a run built without the keyword has exactly the HEAD key set"):
            run = new_run("o/r", "op", 1, "gpt-5", "main", {"name": "ci", "app_id": 1})
            self.assertEqual(frozenset(run), frozenset({
                "active", "base", "blocker", "check", "cursor", "dashboard", "history", "id", "issue", "model",
                "operator", "pending", "presentation", "repository", "scenario", "scenarios", "status", "version"}))
        with self.subTest("retired job and issue pins behave as before, with or without a genesis"):
            root = self.directory / "checkout"
            root.mkdir()
            retired = (str(root), "007-old", 1, "a" * 32, "retired")
            admission = {"identity": {"run": "b" * 32}}
            for with_genesis in (False, True):
                if with_genesis:
                    create_genesis(root / "state", FIXTURE_TARGET, clock=FixtureClock())
                with patch("_validation_state.PROTECTED_JOB_BINDINGS", (retired,)):
                    self.assertEqual(retired_job_numbers(root), {7})
                    self.assertEqual(retired_issue_numbers(root), {1})
                    require_unretired_record(root, {"issue": 2, "retry_of": None, "admission": admission})
                    for job in ({"issue": 1, "retry_of": None, "admission": admission},
                                {"issue": 2, "retry_of": "007-old", "admission": admission}):
                        with self.assertRaises(ValidationError):
                            require_unretired_record(root, job)
                self.assertEqual(retired_job_numbers(root), set())  # no pin: nothing retired
        with self.subTest("a nomination-bound request with no genesis record is refused, never auto-created"):
            box = Sandbox(self, "no-genesis")
            nomination = fixture_nomination(FIRST_COMMENT, issue=FIRST_ISSUE, provider=box.provider)
            shutil.rmtree(box.directory / "genesis")
            with creation_lock(box.lock_path):
                pass  # the lock file itself is created by the caller, not by the store: make it first
            snapshot = tree_digest(box.directory)
            with self.assertRaises(_nomination_store.NominationStoreError) as caught:
                admit_under_lock(box.store, box.lock_path, nomination)
            self.assertIn("state genesis is absent or unreadable", str(caught.exception))
            with self.assertRaises(_nomination_store.NominationStoreError):
                with creation_lock(box.lock_path) as handle:
                    box.store.admit_resume(nomination, creation_lock=handle)
            self.assertFalse((box.directory / "genesis").exists())  # not auto-created
            self.assertEqual(tree_digest(box.directory), snapshot)  # nothing written, nothing audited
            self.assertEqual(box.store.entries(), {})
        with self.subTest("a store header that differs from the verified genesis is refused too"):
            box = Sandbox(self, "other-header")
            nomination = fixture_nomination(FIRST_COMMENT, issue=FIRST_ISSUE, provider=box.provider)
            (box.store.directory / "header.json").write_text(
                json.dumps({"version": 1, "genesis_id": "cd" * 16}) + "\n")
            with creation_lock(box.lock_path):
                pass  # the lock file is the caller's, not the store's
            snapshot = tree_digest(box.directory)
            with self.assertRaises(_nomination_store.NominationStoreError) as caught:
                admit_under_lock(box.store, box.lock_path, nomination)
            self.assertIn("store header does not match", str(caught.exception))
            self.assertEqual(tree_digest(box.directory), snapshot)
        with self.subTest("legacy: a store built without the genesis check admits as before, no genesis needed"):
            box = Sandbox(self, "legacy-store")
            shutil.rmtree(box.directory / "genesis")
            legacy = _nomination_store.NominationStore(
                box.directory / "legacy-nominations", FixtureLimits.limits(), box.clock, box.lock_path, box.jobs,
                claim_check=lambda: None, configured_concurrency=FixtureLimits.concurrency)
            nomination = fixture_nomination(FIRST_COMMENT, issue=FIRST_ISSUE, provider=box.provider)
            self.assertEqual(admit_under_lock(legacy, box.lock_path, nomination), _nomination_store.ADMITTED)
            self.assertIsNone(legacy.genesis_id())
            self.assertFalse((box.directory / "genesis").exists())
            self.assertFalse((legacy.directory / "header.json").exists())


if __name__ == "__main__":
    unittest.main()
