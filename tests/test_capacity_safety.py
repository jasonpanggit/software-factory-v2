"""Offline capacity tests; never import the live job entry point."""

import ast
import fcntl
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import controller_fixtures


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
from _intake_admission import STAGE_PREFIX, holds
from _validation_state import (ValidationError, protected_capacity_subjects, require_unprotected_effect,
                               require_unretired_record, retired_issue_numbers, retired_job_numbers)


class Refused(Exception):
    pass


def capacity_namespace():
    source = (ROOT / "factory" / "bin" / "job").read_text()
    parsed = ast.parse(source)
    wanted = {"acquire_creation_lock", "load", "all_jobs", "job_number", "running", "resolve",
              "capacity_busy", "require_slot", "slugify", "next_job_id", "cmd_summary", "cmd_queue", "main"}
    functions = [node for node in parsed.body
                 if isinstance(node, ast.FunctionDef) and node.name in wanted]
    if {node.name for node in functions} != wanted:
        raise AssertionError("capacity functions are unavailable")
    module = ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[]))
    namespace = {
        "Refused": Refused,
        "ValidationError": ValidationError,
        "TERMINAL": {"merged", "rejected"},
        "WAITING": {"needs-info", "needs-human"},
        "CONCURRENCY": 1,
        "REPO": ROOT,
        "protected_capacity_subjects": protected_capacity_subjects,
        "require_unprotected_effect": require_unprotected_effect,
        "require_unretired_record": require_unretired_record,
        "retired_issue_numbers": retired_issue_numbers,
        "retired_job_numbers": retired_job_numbers,
        "STAGE_PREFIX": STAGE_PREFIX,
        "holds": holds,
        "JOBS": ROOT / "tests" / ".unused-capacity-fixture",
        "_locks": {},
        "_creation_lock": None,
        "Path": Path,
        "fcntl": fcntl,
        "json": json,
        "os": os,
        "re": re,
        "stat": stat,
    }

    def require(condition, message):
        if not condition:
            raise Refused(message)

    namespace["require"] = require

    def die(_message):
        raise Refused("job state unavailable")

    namespace["die"] = die
    namespace["job_dir"] = lambda job_id: namespace["JOBS"] / job_id
    exec(compile(module, "factory/bin/job", "exec"), namespace)
    return namespace


class CapacitySafetyTests(unittest.TestCase):
    def setUp(self):
        self.ns = capacity_namespace()
        self.addCleanup(self.close_job_locks)

    def close_job_locks(self):
        for handle in self.ns["_locks"].values():
            handle.close()
        if self.ns["_creation_lock"] is not None:
            self.ns["_creation_lock"].close()

    def test_creation_lock_is_exclusive_and_reused_by_same_process(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            self.ns["acquire_creation_lock"]()
            handle = self.ns["_creation_lock"]
            self.ns["acquire_creation_lock"]()
            self.assertIs(self.ns["_creation_lock"], handle)
            with (Path(directory) / ".creation.lock").open("a") as contender:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_creation_lock_contention_refuses_without_caching_handle(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            with (Path(directory) / ".creation.lock").open("a") as other:
                fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(Refused):
                    self.ns["acquire_creation_lock"]()
            self.assertIsNone(self.ns["_creation_lock"])

    def test_creation_lock_symlink_refuses_without_modifying_target(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            target = Path(directory) / "fabricated"
            target.write_text("unchanged")
            (Path(directory) / ".creation.lock").symlink_to(target)
            with self.assertRaises(Refused):
                self.ns["acquire_creation_lock"]()
            self.assertIsNone(self.ns["_creation_lock"])
            self.assertEqual(target.read_text(), "unchanged")

    def test_creation_lock_fifo_without_reader_refuses_nonblocking(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            fifo = Path(directory) / ".creation.lock"
            os.mkfifo(fifo)
            original_open = os.open

            def checked_open(path, flags, *args, **kwargs):
                self.assertTrue(flags & os.O_NONBLOCK)
                return original_open(path, flags, *args, **kwargs)

            with patch.object(os, "open", side_effect=checked_open):
                with self.assertRaises(Refused):
                    self.ns["acquire_creation_lock"]()
            self.assertIsNone(self.ns["_creation_lock"])

    def test_creation_lock_fifo_with_reader_refuses_nonregular_file(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            fifo = Path(directory) / ".creation.lock"
            os.mkfifo(fifo)
            reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
            try:
                with self.assertRaises(Refused):
                    self.ns["acquire_creation_lock"]()
                self.assertIsNone(self.ns["_creation_lock"])
            finally:
                os.close(reader)

    def test_creation_lock_not_taken_when_job_lock_already_held(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            self.ns["_locks"]["fabricated"] = (Path(directory) / "other.lock").open("a")
            with self.assertRaises(Refused):
                self.ns["acquire_creation_lock"]()
            self.assertFalse((Path(directory) / ".creation.lock").exists())

    def test_main_catches_creation_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["FACTORY"] = Path(directory)
            self.ns["REPO"] = controller_fixtures.github_origin(Path(directory) / "checkout", "example/project")
            controller_fixtures.hold_controller(self, checkout=self.ns["REPO"], repository="example/project")
            (Path(directory) / ".creation.lock").symlink_to(Path(directory) / "missing")
            self.ns["cmd_queue"] = self.ns["acquire_creation_lock"]
            messages = []

            def die(message):
                messages.append(message)
                raise SystemExit(1)

            self.ns["die"] = die
            with self.assertRaises(SystemExit) as result:
                self.ns["main"](["queue"])
            self.assertEqual(result.exception.code, 1)
            self.assertEqual(messages, ["cannot acquire creation lock; inspect before retrying"])

    def test_running_counts_unknown_stage_but_not_waiting_or_terminal(self):
        jobs = [
            {"id": "001-old", "stage": "intake"},
            {"id": "002-future", "stage": "future-stage"},
            {"id": "003-wait", "stage": "needs-info"},
            {"id": "004-done", "stage": "merged"},
        ]
        self.assertEqual([job["id"] for job in self.ns["running"](jobs)],
                         ["001-old", "002-future"])

    def test_invalid_capacity_records_refuse(self):
        bad_jobs = [
            None,
            {},
            {"id": "001-old"},
            {"id": "001-old", "stage": []},
            {"id": "001-old", "stage": None},
            {"id": "001-old", "stage": ""},
            {"id": "", "stage": "intake"},
            {"id": [], "stage": "intake"},
        ]
        for job in bad_jobs:
            with self.subTest(case=repr(job)), self.assertRaises(Refused):
                self.ns["running"]([job])

    def test_duplicate_identity_refuses_even_if_one_is_terminal(self):
        jobs = [{"id": "001-old", "stage": "merged"},
                {"id": "001-old", "stage": "intake"}]
        with self.assertRaises(Refused):
            self.ns["running"](jobs)

    def test_invalid_subject_refuses(self):
        for subject in ("", [], 1):
            with self.subTest(subject=repr(subject)), self.assertRaises(Refused):
                self.ns["require_slot"](subject)

    def test_old_job_counts_for_creation_and_other_subjects(self):
        self.ns["all_jobs"] = lambda: [{"id": "001-old", "stage": "intake"}]
        for subject in (None, "002-target", "003-other"):
            with self.subTest(subject=subject), self.assertRaises(Refused):
                self.ns["require_slot"](subject)

    def test_subject_does_not_count_itself(self):
        self.ns["all_jobs"] = lambda: [{"id": "002-target", "stage": "intake"}]
        self.ns["require_slot"]("002-target")

    def test_explicit_subject_counts_old_and_every_other_running_job(self):
        jobs = [
            {"id": "001-old", "stage": "intake"},
            {"id": "002-target", "stage": "build"},
            {"id": "003-other", "stage": "review"},
            {"id": "004-finished", "stage": "merged"},
        ]
        self.assertEqual(self.ns["capacity_busy"](jobs, subject="002-target"),
                         ["001-old", "003-other"])

    def test_capacity_calculation_requires_an_explicit_subject(self):
        with self.assertRaises(TypeError):
            self.ns["capacity_busy"]([])

    def test_next_job_identity_matches_existing_number_and_slug_rules(self):
        entries = [Path("001-old"), Path("005-partial"), Path("proof-fake"), Path("notes")]
        self.assertEqual(self.ns["next_job_id"](entries, "A New, Different Task!"),
                         "006-a-new-different-task")
        self.assertEqual(self.ns["next_job_id"]([], "!!!"), "001-issue")

    def test_terminal_target_does_not_free_old_job_for_another_subject(self):
        self.ns["all_jobs"] = lambda: [
            {"id": "001-old", "stage": "intake"},
            {"id": "002-target", "stage": "merged"},
        ]
        with self.assertRaises(Refused):
            self.ns["require_slot"]("003-other")

    def test_partial_numbered_directory_blocks_real_enumeration(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            (Path(directory) / "002-target").mkdir()
            with self.assertRaises(Refused):
                self.ns["all_jobs"]()
            self.assertTrue((Path(directory) / "002-target").is_dir())

    def test_real_enumeration_skips_proof_and_counts_old_job(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            (folder / "job.json").write_text(json.dumps({"id": "001-old", "stage": "intake"}))
            (Path(directory) / "proof-fabricated").mkdir()
            with self.assertRaises(Refused):
                self.ns["require_slot"]("002-target")

    def test_real_enumeration_refuses_invalid_job_state(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            (folder / "job.json").write_text("{")
            with self.assertRaises(Refused):
                self.ns["all_jobs"]()

    def test_numbered_file_refuses_instead_of_freeing_capacity(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            (Path(directory) / "002-target").write_text("fabricated")
            with self.assertRaises(Refused):
                self.ns["all_jobs"]()

    def test_retired_number_in_store_refuses_before_any_job_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.ns.update(REPO=root, JOBS=root)
            unrelated = root / "002-finished"
            unrelated.mkdir()
            (unrelated / "job.json").write_text(json.dumps(
                {"id": unrelated.name, "issue": 2, "stage": "merged"}))
            alias = root / "0007-different"
            alias.mkdir()
            (alias / "job.json").write_text(json.dumps(
                {"id": alias.name, "issue": 3, "stage": "intake"}))
            retired = (str(root), "007-old", 1, "a" * 32, "retired")
            with patch("_validation_state.PROTECTED_JOB_BINDINGS", (retired,)):
                for args in ([], [alias.name], ["1"], ["2"]):
                    with self.subTest(args=args), self.assertRaisesRegex(Refused, "separate reconciliation"):
                        self.ns["cmd_summary"](args)
            self.assertFalse(self.ns["_locks"])
            self.assertFalse((alias / ".lock").exists())
            self.assertFalse((unrelated / ".lock").exists())

    def test_retirement_does_not_discount_pending_or_unmatched_intents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.ns.update(REPO=root, JOBS=root)
            retired = (str(root), "007-old", 1, "a" * 32, "retired")
            intent_path = root / (".intake-intent-" + "c" * 32 + ".json")
            identity = {"revision": 3, "run": "b" * 32, "grant": "1" * 64, "action": "c" * 32,
                        "action_digest": "2" * 64, "job": "008-next", "issue": 2,
                        "issue_digest": "3" * 64, "repository": "example/fabricated",
                        "operator": "fabricated", "checkout": str(root)}
            initial = dict.fromkeys(("id", "issue", "issue_url", "title", "pipeline", "branch",
                                     "worktree", "model_policy", "started", "intake"))
            initial.update(id="008-next", issue=2)
            record = {"identity": identity, "initial": initial,
                      "files": dict.fromkeys(("job.json", "issue.md", "intake.md"), "4" * 64)}
            with patch("_validation_state.PROTECTED_JOB_BINDINGS", (retired,)):
                for status, error, message in (
                        ("pending", Refused, "concurrency 1 reached"),
                        ("published", ValidationError, "published intake job is missing")):
                    with self.subTest(status=status):
                        intent_path.write_text(json.dumps({**record, "status": status}))
                        intent_path.chmod(0o600)
                        with self.assertRaisesRegex(error, message):
                            self.ns["require_slot"](None)

    def test_symlinked_job_root_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "actual").mkdir()
            (root / "jobs").symlink_to(root / "actual", target_is_directory=True)
            self.ns["JOBS"] = root / "jobs"
            with self.assertRaises(Refused):
                self.ns["all_jobs"]()
            with self.assertRaises(Refused):
                self.ns["load"]("001-old")

    def test_unreadable_jobs_directory_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            with patch.object(Path, "iterdir", side_effect=PermissionError):
                with self.assertRaises(Refused):
                    self.ns["all_jobs"]()

    def test_symlinked_job_entry_refuses_even_when_dangling(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            (Path(directory) / "002-target").symlink_to(Path(directory) / "missing")
            with self.assertRaises(Refused):
                self.ns["all_jobs"]()

    def test_symlinked_job_record_refuses_without_reading_target(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            (folder / "job.json").symlink_to(Path(directory) / "missing")
            with self.assertRaises(Refused):
                self.ns["all_jobs"]()
            with self.assertRaises(Refused):
                self.ns["load"]("001-old")

    def test_job_load_refuses_path_like_or_invalid_identities(self):
        for value in (None, "", ".", "..", "../fabricated", "/fabricated", "bad\x00id"):
            with self.subTest(value=repr(value)), self.assertRaises(Refused):
                self.ns["load"](value)

    def test_symlinked_job_lock_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            (folder / "job.json").write_text(json.dumps({"id": "001-old", "stage": "intake"}))
            target = Path(directory) / "fabricated"
            target.write_text("unchanged")
            (folder / ".lock").symlink_to(target)
            with self.assertRaises(Refused):
                self.ns["load"]("001-old")
            self.assertEqual(target.read_text(), "unchanged")

    def test_record_replaced_with_symlink_before_open_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            record = folder / "job.json"
            record.write_text(json.dumps({"id": "001-old", "stage": "intake"}))
            target = Path(directory) / "fabricated"
            target.write_text("unchanged")
            original_open = os.open

            def replace_before_open(path, flags, *args, **kwargs):
                if Path(path) == record:
                    record.unlink()
                    record.symlink_to(target)
                return original_open(path, flags, *args, **kwargs)

            with patch.object(os, "open", side_effect=replace_before_open):
                with self.assertRaises(Refused):
                    self.ns["load"]("001-old")
            self.assertEqual(target.read_text(), "unchanged")

    def test_lock_replaced_with_symlink_before_open_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            (folder / "job.json").write_text(json.dumps({"id": "001-old", "stage": "intake"}))
            lock = folder / ".lock"
            target = Path(directory) / "fabricated"
            target.write_text("unchanged")
            original_open = os.open

            def replace_before_open(path, flags, *args, **kwargs):
                if Path(path) == lock:
                    lock.symlink_to(target)
                return original_open(path, flags, *args, **kwargs)

            with patch.object(os, "open", side_effect=replace_before_open):
                with self.assertRaises(Refused):
                    self.ns["load"]("001-old")
            self.assertEqual(target.read_text(), "unchanged")

    def test_nonregular_job_record_refuses_without_waiting(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            os.mkfifo(folder / "job.json")
            with self.assertRaises(Refused):
                self.ns["load"]("001-old")

    def test_job_lock_contention_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            self.ns["JOBS"] = Path(directory)
            folder = Path(directory) / "001-old"
            folder.mkdir()
            (folder / "job.json").write_text(json.dumps({"id": "001-old", "stage": "intake"}))
            with (folder / ".lock").open("a") as other:
                fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(Refused):
                    self.ns["load"]("001-old")


if __name__ == "__main__":
    unittest.main()
