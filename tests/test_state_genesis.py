"""AC-312, DR-09 (plan 08-06, task 1): the explicit sole state genesis record and its loss.

Offline; fakes and fabricated values only. Nothing here reaches a network, a model, GitHub or the real
factory tree: every test works in a temporary directory.

SCOPE, stated plainly: this is LOCAL-FILE genesis. Genesis agreement between hosts and divergence
between hosts need a shared canonical state source that does not exist and cannot be proven offline
(U-04 stays UNKNOWN; complete HOST-02 stays unmet in v0.3). The in-checkout state tree is lost by
`git clean -fdx`; these tests show that loss is DETECTED and paused on, never recovered from.
"""

import ast
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIXTURE_EPOCH, FIXTURE_TARGET, ROOT, FixtureClock, offline_effect_guard,
                                 tree_digest)
from test_nomination_invalidation import Sandbox
import _controller_claim
import _nomination_store
import _state_genesis
from _state_genesis import GENESIS_LOST, GenesisError, check_loss, create_genesis, verify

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
        self.assertEqual(found, {"_state_genesis": ["defines create_genesis", "names genesis.json"]})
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
        with self.subTest("the public surface is the explicit create, verify and the loss check only"):
            public = [name for name in dir(_state_genesis) if not name.startswith("_")
                      and callable(getattr(_state_genesis, name)) and getattr(
                          getattr(_state_genesis, name), "__module__", None) == "_state_genesis"]
            self.assertEqual(sorted(public), ["GenesisError", "check_loss", "create_genesis", "verify"])


if __name__ == "__main__":
    unittest.main()
