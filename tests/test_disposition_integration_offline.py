"""Fabricated integration probes: no live factory or external commands."""

import ast
import argparse
import contextlib
import contextvars
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import select
import subprocess
import sys
import tempfile
import types
import unittest
import uuid
from pathlib import Path
import stat
from unittest.mock import Mock, patch
import controller_fixtures


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))

from _nominated_grant import (LOCAL_RISK_EFFECTS, LOCAL_RISK_LAUNCHES, ROLE_FLAGS,
                              _create_ack_path, _create_marker_path, _durable_private_snapshot, abandon_create_attempt,
                              attach_scope, claim_scope, fresh_create_scope, load_scope, read_scope,
                              read_acknowledged_create, reserve_create_attempt)
from _nominated_preflight import SANDBOX
from _nominated_validation import FIRST, ORDINARY_STEPS, RETRY, factory_operation
from _proof import evidence_digest
from _validation_state import (ORDINARY, PreDispatchRefused, ValidationError, begin, finish, model_binding,
                               local_risk_create_dispatch, locked_run, new_run, propose, read_run,
                               require_current_run_lock,
                               require_unprotected_effect, require_unprotected_run,
                               require_unprotected_worktree, retired_job_numbers, save_run)
import _nominated_runner as runner
import _nominated_executor as executor
import _nominated_remote as remote

SPEC = importlib.util.spec_from_file_location(
    "capacity_safety_fixture", ROOT / "tests" / "test_capacity_safety.py"
)
capacity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capacity)


class DurableJobStateProbe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "001-fabricated"
        self.folder.mkdir()
        self.path = self.folder / "job.json"
        self.original = b'{"old": true}\n'
        self.path.write_bytes(self.original)
        self.job = {"id": self.folder.name, "pipeline": "nominated",
                    "candidate": {"publication": "push-started"}}
        parsed = ast.parse((ROOT / "factory" / "bin" / "job").read_text())
        wanted = {"save_durable", "save_intent", "save_confirmation"}
        nodes = [n for n in parsed.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        self.assertEqual({n.name for n in nodes}, wanted)
        self.ns = {"os": os, "json": json, "uuid": uuid, "stat": stat, "Refused": capacity.Refused,
                   "job_dir": lambda _job_id: self.folder, "now": lambda: "fabricated-time"}
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])),
                     "factory/bin/job", "exec"), self.ns)

    def test_file_sync_precedes_atomic_replace_and_directory_sync(self):
        events = []
        real_sync, real_replace = os.fsync, os.replace

        def sync(fd):
            events.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
            return real_sync(fd)

        def replace(src, dst, **kwargs):
            self.assertEqual(events, ["file"])
            self.assertEqual(self.path.read_bytes(), self.original)
            self.assertEqual(json.loads((self.folder / src).read_bytes())["candidate"],
                             self.job["candidate"])
            events.append("replace")
            return real_replace(src, dst, **kwargs)

        with patch.object(os, "fsync", side_effect=sync), patch.object(os, "replace", side_effect=replace):
            self.ns["save_intent"](self.job)
        self.assertEqual(events, ["file", "replace", "directory"])
        self.assertEqual(json.loads(self.path.read_bytes()), self.job)
        self.assertEqual(self.job["updated"], "fabricated-time")
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"job.json"})

    def test_failures_before_replace_preserve_prior_record_without_retry(self):
        real_sync = os.fsync
        for fault in ("write", "file-sync", "replace", "unsupported-replace"):
            self.path.write_bytes(self.original)
            calls = []

            def sync(fd):
                calls.append("sync")
                if fault == "file-sync" and stat.S_ISREG(os.fstat(fd).st_mode):
                    raise OSError("fabricated")
                return real_sync(fd)

            error = NotImplementedError("fabricated") if fault == "unsupported-replace" else OSError("fabricated")
            with self.subTest(fault=fault), \
                 patch.object(os, "fsync", side_effect=sync), \
                 patch.object(os, "write", side_effect=OSError("fabricated") if fault == "write" else os.write), \
                 patch.object(os, "replace", side_effect=error if fault in ("replace", "unsupported-replace") else os.replace) as replace:
                with self.assertRaisesRegex(capacity.Refused, "cannot persist operation intent"):
                    self.ns["save_intent"](self.job)
                self.assertLessEqual(replace.call_count, 1)
            self.assertEqual(self.path.read_bytes(), self.original)
            self.assertEqual({p.name for p in self.folder.iterdir()}, {"job.json"})

    def test_temporary_cleanup_is_attempted_even_if_file_close_fails(self):
        real_open, real_close = os.open, os.close
        temporary_fd = []

        def opened(path, flags, *args, **kwargs):
            fd = real_open(path, flags, *args, **kwargs)
            if isinstance(path, str) and path.startswith(".job-") and path.endswith(".tmp"):
                temporary_fd.append(fd)
            return fd

        def closed(fd):
            real_close(fd)
            if fd in temporary_fd:
                raise OSError("fabricated close failure")

        with patch.object(os, "open", side_effect=opened), \
             patch.object(os, "close", side_effect=closed), \
             patch.object(os, "write", side_effect=OSError("fabricated write failure")):
            with self.assertRaisesRegex(capacity.Refused, "cannot persist operation intent"):
                self.ns["save_intent"](self.job)
        self.assertEqual(len(temporary_fd), 1)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"job.json"})

    def test_temporary_unlink_failure_is_reported_without_claiming_cleanup(self):
        real_unlink = os.unlink
        def unlink(path, *args, **kwargs):
            if isinstance(path, str) and path.startswith(".job-") and path.endswith(".tmp"):
                raise OSError("fabricated cleanup failure")
            return real_unlink(path, *args, **kwargs)
        with patch.object(os, "write", side_effect=OSError("fabricated write failure")), \
             patch.object(os, "unlink", side_effect=unlink):
            with self.assertRaisesRegex(capacity.Refused, "cannot persist operation intent"):
                self.ns["save_intent"](self.job)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(len(list(self.folder.glob(".job-*.tmp"))), 1)

    def test_directory_sync_failure_leaves_possible_replacement_and_refuses(self):
        real_sync = os.fsync
        def sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("fabricated")
            return real_sync(fd)
        with patch.object(os, "fsync", side_effect=sync), \
             patch.object(os, "replace", wraps=os.replace) as replace:
            with self.assertRaisesRegex(capacity.Refused, "cannot persist operation confirmation"):
                self.ns["save_confirmation"](self.job)
            replace.assert_called_once()
        self.assertEqual(json.loads(self.path.read_bytes()), self.job)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"job.json"})

    def test_file_replacement_after_directory_barrier_refuses(self):
        real_sync = os.fsync
        replaced = False
        def sync(fd):
            nonlocal replaced
            result = real_sync(fd)
            if stat.S_ISDIR(os.fstat(fd).st_mode) and not replaced:
                replaced = True
                replacement = self.folder / "replacement"
                replacement.write_bytes(self.path.read_bytes())
                replacement.replace(self.path)
            return result
        with patch.object(os, "fsync", side_effect=sync):
            with self.assertRaisesRegex(capacity.Refused, "cannot persist operation intent"):
                self.ns["save_intent"](self.job)
        self.assertTrue(replaced)

    def test_parent_replacement_after_directory_barrier_refuses(self):
        real_sync = os.fsync
        replaced = False
        def sync(fd):
            nonlocal replaced
            result = real_sync(fd)
            if stat.S_ISDIR(os.fstat(fd).st_mode) and not replaced:
                replaced = True
                self.folder.rename(self.root / "old-fabricated")
                self.folder.mkdir()
                self.path.write_bytes(self.original)
            return result
        with patch.object(os, "fsync", side_effect=sync):
            with self.assertRaisesRegex(capacity.Refused, "cannot persist operation intent"):
                self.ns["save_intent"](self.job)
        self.assertTrue(replaced)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_exclusive_temporary_symlink_refuses_and_preserves_old_state(self):
        self.ns["uuid"] = types.SimpleNamespace(uuid4=lambda: types.SimpleNamespace(hex="fixed"))
        target = self.folder / "unrelated"
        target.write_text("unchanged")
        (self.folder / ".job-fixed.tmp").symlink_to(target)
        with self.assertRaises(capacity.Refused):
            self.ns["save_intent"](self.job)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(target.read_text(), "unchanged")
        self.assertTrue((self.folder / ".job-fixed.tmp").is_symlink())

    def test_unique_temporaries_and_legacy_save_shape(self):
        sources = []
        real_replace = os.replace
        def replace(src, dst, **kwargs):
            sources.append(src)
            return real_replace(src, dst, **kwargs)
        legacy = {"id": self.folder.name, "pipeline": "legacy", "value": 1}
        with patch.object(os, "replace", side_effect=replace):
            self.ns["save_confirmation"](legacy)
            self.ns["save_confirmation"](legacy)
        self.assertEqual(len(set(sources)), 2)
        self.assertEqual(json.loads(self.path.read_bytes()), legacy)
        self.assertNotIn("updated", legacy)

    def test_short_writes_complete_before_publication(self):
        real_write = os.write
        writes = []
        def partial(fd, data):
            written = real_write(fd, data[:3])
            writes.append(written)
            return written
        with patch.object(os, "write", side_effect=partial):
            self.ns["save_intent"](self.job)
        self.assertGreater(len(writes), 1)
        self.assertEqual(json.loads(self.path.read_bytes()), self.job)

    def test_process_interruption_before_and_after_replace_preserves_evidence(self):
        script = """
import ast, json, os, stat, sys, uuid
from pathlib import Path
folder, source, point = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
class Refused(Exception): pass
tree = ast.parse(source.read_text())
node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "save_durable")
ns = {"os": os, "json": json, "uuid": uuid, "stat": stat, "Refused": Refused,
      "job_dir": lambda _: folder, "now": lambda: "fabricated-time"}
exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), "job", "exec"), ns)
old_replace, old_fsync = os.replace, os.fsync
def replace(*args, **kwargs):
    if point == "before-replace": os._exit(37)
    return old_replace(*args, **kwargs)
def sync(fd):
    if point == "after-replace" and stat.S_ISDIR(os.fstat(fd).st_mode): os._exit(38)
    return old_fsync(fd)
os.replace, os.fsync = replace, sync
ns["save_durable"]({"id": "001-fabricated", "pipeline": "nominated", "intent": "started"}, "intent")
"""
        for point, expected in (("before-replace", 37), ("after-replace", 38)):
            with self.subTest(point=point), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                state = folder / "job.json"
                state.write_bytes(self.original)
                result = subprocess.run(
                    [sys.executable, "-B", "-c", script, str(folder),
                     str(ROOT / "factory" / "bin" / "job"), point],
                    capture_output=True, timeout=30)
                self.assertEqual(result.returncode, expected)
                if point == "before-replace":
                    self.assertEqual(state.read_bytes(), self.original)
                    self.assertEqual(len(list(folder.glob(".job-*.tmp"))), 1)
                else:
                    self.assertEqual(json.loads(state.read_bytes())["intent"], "started")
                    self.assertFalse(list(folder.glob(".job-*.tmp")))

    def test_real_publish_stops_before_fake_push_when_intent_sync_fails(self):
        parsed = ast.parse((ROOT / "factory" / "bin" / "job").read_text())
        node = next(n for n in parsed.body if isinstance(n, ast.FunctionDef) and n.name == "cmd_publish")
        git_calls = []
        head, base, branch = "a" * 40, "b" * 40, "fabricated-branch"
        def fake_git(_job, *args):
            git_calls.append(args)
            responses = {
                ("status", "--porcelain"): "",
                ("branch", "--show-current"): branch,
                ("rev-parse", "HEAD"): head,
                ("rev-parse", "origin/main"): base,
                ("ls-remote", "--heads", "origin", "refs/heads/main"): f"{base} refs/heads/main",
                ("ls-remote", "--heads", "origin", branch): "",
            }
            if args not in responses:
                raise AssertionError("unexpected fabricated git operation")
            return types.SimpleNamespace(stdout=responses[args])
        def require(condition, message):
            if not condition:
                raise capacity.Refused(message)
        fake_gh = Mock(return_value="fabricated")
        fake_gh_json = Mock(side_effect=lambda *args: {"state": "OPEN", "number": 2}
                            if args[0] == "issue" else [])
        self.ns.update(Path=Path, require=require, first_line=lambda _: "STATUS: OK",
                       origin_repository=lambda _: "example.invalid/project",
                       gh=fake_gh, gh_json=fake_gh_json, git=fake_git, BASE="main")
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                     "factory/bin/job", "exec"), self.ns)
        approval = self.root / "approval.json"
        approval.write_text(json.dumps({"publish": True, "issue": 2, "branch": branch,
                                        "head": head, "repository": "example.invalid/project",
                                        "operator": "fabricated"}))
        real_sync = os.fsync
        for failure in ("file", "directory"):
            self.path.write_bytes(self.original)
            job = {"id": self.folder.name, "pipeline": "nominated", "stage": "build",
                   "issue": 2, "title": "Synthetic", "branch": branch,
                   "candidate": {"publication": "not-started", "head": head, "base": base}}
            def sync(fd):
                mode = os.fstat(fd).st_mode
                if (failure == "file" and stat.S_ISREG(mode)
                        or failure == "directory" and stat.S_ISDIR(mode)):
                    raise OSError("fabricated")
                return real_sync(fd)
            with self.subTest(failure=failure), patch.object(os, "fsync", side_effect=sync):
                with self.assertRaisesRegex(capacity.Refused, "cannot persist operation intent"):
                    self.ns["cmd_publish"](job, approval)
            self.assertFalse(any(args[0] == "push" for args in git_calls))
            self.assertFalse(any(call.args[:2] == ("pr", "create") for call in fake_gh.call_args_list))
            if failure == "file":
                self.assertEqual(self.path.read_bytes(), self.original)
            else:
                saved = json.loads(self.path.read_bytes())
                self.assertEqual(saved["candidate"]["publication"], "push-started")
                with self.assertRaisesRegex(capacity.Refused, "publication already started"):
                    self.ns["cmd_publish"](saved, approval)


class PipeHandoffPlatformProbe(unittest.TestCase):
    def test_duplicated_reader_consumes_the_same_stream_once(self):
        read_fd, write_fd = os.pipe()
        duplicate = os.dup(read_fd)
        try:
            frame = b'{"action":"fabricated","subject":"002-new"}'
            self.assertEqual(os.write(write_fd, frame), len(frame))
            os.close(write_fd)
            write_fd = None
            self.assertEqual(os.read(duplicate, len(frame)), frame)
            self.assertEqual(os.read(read_fd, len(frame)), b"")
        finally:
            if write_fd is not None:
                os.close(write_fd)
            os.close(duplicate)
            os.close(read_fd)

    def test_split_duplicate_reads_are_not_complete_capabilities(self):
        read_fd, write_fd = os.pipe()
        duplicate = os.dup(read_fd)
        try:
            frame = b'{"action":"fabricated","subject":"002-new"}'
            self.assertEqual(os.write(write_fd, frame), len(frame))
            os.close(write_fd)
            write_fd = None
            first = os.read(duplicate, 5)
            second = os.read(read_fd, len(frame))
            for fragment in (first, second):
                with self.assertRaises((ValueError, UnicodeDecodeError)):
                    json.loads(fragment)
            self.assertEqual(first + second, frame)
        finally:
            if write_fd is not None:
                os.close(write_fd)
            os.close(duplicate)
            os.close(read_fd)

    def test_writer_crash_does_not_retract_complete_pipe_bytes(self):
        read_fd, write_fd = os.pipe()
        frame = b'{"action":"fabricated","subject":"002-new"}'
        try:
            script = "import os,sys; os.write(int(sys.argv[1]), " + repr(frame) + "); os._exit(73)"
            writer = subprocess.run([sys.executable, "-B", "-c", script, str(write_fd)],
                                    pass_fds=(write_fd,), capture_output=True, timeout=10, check=False)
            self.assertEqual(writer.returncode, 73)
            os.close(write_fd)
            write_fd = None
            self.assertEqual(os.read(read_fd, len(frame)), frame)
            self.assertEqual(os.read(read_fd, 1), b"")
        finally:
            if write_fd is not None:
                os.close(write_fd)
            os.close(read_fd)


class ClaimLinkPlatformProbe(unittest.TestCase):
    def test_dirfd_hard_link_does_not_follow_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fabricated").write_bytes(b"synthetic")
            (root / "source").symlink_to("fabricated")
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.link("source", "linked", src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                self.assertTrue(stat.S_ISLNK(os.stat("linked", dir_fd=fd, follow_symlinks=False).st_mode))
                os.fsync(fd)
            finally:
                os.close(fd)
            self.assertEqual((root / "fabricated").read_bytes(), b"synthetic")


class RealCreationProbe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.jobs = self.root / "jobs"
        self.jobs.mkdir()
        self.ns = capacity.capacity_namespace()
        self.ns.update(FACTORY=self.root, JOBS=self.jobs, REPO=self.root,
                       CONFIG={"max_rounds": 2}, require_unprotected_effect=require_unprotected_effect)
        parsed = ast.parse((ROOT / "factory" / "bin" / "job").read_text())
        create = next(n for n in parsed.body
                      if isinstance(n, ast.FunctionDef) and n.name == "cmd_create")
        advance = next(n for n in parsed.body
                       if isinstance(n, ast.FunctionDef) and n.name == "advance")
        transitions = next(n.value for n in parsed.body if isinstance(n, ast.Assign)
                           and any(isinstance(target, ast.Name) and target.id == "TRANSITIONS"
                                   for target in n.targets))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[create, advance], type_ignores=[])),
                     "factory/bin/job", "exec"), self.ns)
        self.ns["TRANSITIONS"] = ast.literal_eval(transitions)
        self.ns["require_confirmed_outcome"] = Mock()
        self.ns["worker_policy"] = lambda *_: {"fake": "policy"}
        self.ns["job_policy"] = lambda *_: {"fake": "policy"}
        self.ns["now"] = lambda: "fabricated-time"
        self.ns["evidence_digest"] = evidence_digest
        self.ns["write_issue_md"] = Mock()
        self.ns["save"] = Mock()
        self.ns["fetch_issue"] = Mock(side_effect=AssertionError("unexpected external read"))
        self.ns["operator"] = Mock(side_effect=AssertionError("unexpected identity read"))
        self.addCleanup(self.close_locks)
        self.issue = {"number": 2, "title": "New", "body": "Fabricated",
                      "url": "https://example.invalid/issues/2"}
        controller_fixtures.github_origin(self.root, "example/project")
        controller_fixtures.hold_controller(self, checkout=self.root, repository="example/project")

    def close_locks(self):
        for handle in self.ns["_locks"].values():
            handle.close()
        if self.ns["_creation_lock"] is not None:
            self.ns["_creation_lock"].close()

    def old_job(self, stage="intake"):
        folder = self.jobs / "001-old"
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps(
            {"id": "001-old", "issue": 1, "stage": stage, "pipeline": "nominated"}))

    def test_existing_busy_job_still_blocks_real_creation_path(self):
        self.old_job()
        self.ns["next_job_id"] = Mock(wraps=self.ns["next_job_id"])
        self.ns["require_slot"] = Mock(wraps=self.ns["require_slot"])
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(capacity.Refused):
                self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                      operator_login="fabricated")
        self.ns["next_job_id"].assert_called_once()
        self.ns["require_slot"].assert_called_once_with(None)
        self.assertFalse((self.jobs / "002-new").exists())
        self.ns["write_issue_md"].assert_not_called()
        self.ns["save"].assert_not_called()
        self.ns["fetch_issue"].assert_not_called()
        self.ns["operator"].assert_not_called()

    def test_locked_old_job_refuses_before_capacity_decision(self):
        self.old_job()
        self.ns["require_slot"] = Mock(wraps=self.ns["require_slot"])
        lock_path = self.jobs / "001-old" / ".lock"
        with lock_path.open("w") as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(capacity.Refused):
                self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                      operator_login="fabricated", expected_job_id="002-new")
        self.ns["require_slot"].assert_not_called()
        self.assertFalse((self.jobs / "002-new").exists())
        self.ns["save"].assert_not_called()

    def test_pinned_old_job_blocks_real_creation_even_when_stage_is_terminal(self):
        self.old_job(stage="merged")
        binding = (str(self.root.resolve()), "001-old", 1, "a" * 32)
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", (binding,)):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(capacity.Refused):
                self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                      operator_login="fabricated")
        self.assertFalse((self.jobs / "002-new").exists())
        self.assertTrue((self.jobs / "001-old" / "job.json").exists())
        self.ns["write_issue_md"].assert_not_called()
        self.ns["save"].assert_not_called()

    def test_retired_highest_number_leaves_one_slot_and_preserves_exact_target_check(self):
        self.old_job(stage="merged")
        retired = (str(self.root.resolve()), "007-archived", 3, "a" * 32, "retired")

        def record(job):
            (self.jobs / job["id"] / "job.json").write_text(json.dumps(job))

        self.ns["save"].side_effect = record
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", (retired,)), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(capacity.Refused, "nominated job identity changed"):
                self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                      operator_login="fabricated", expected_job_id="002-new")
            self.ns["save"].assert_not_called()
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated", expected_job_id="008-new")
            other = {**self.issue, "number": 4, "title": "Other"}
            with self.assertRaises(capacity.Refused):
                self.ns["cmd_create"](4, issue=other, operator_login="fabricated")
        self.assertEqual({path.name for path in self.jobs.iterdir()}, {"001-old", "008-new"})
        self.ns["save"].assert_called_once()

    def test_prediction_occurs_under_creation_lock_before_default_capacity_check(self):
        self.old_job(stage="merged")
        original_next = self.ns["next_job_id"]
        original_slot = self.ns["require_slot"]
        order = []

        def predict(entries, title):
            self.assertIsNotNone(self.ns["_creation_lock"])
            order.append("predict")
            return original_next(entries, title)

        def slot(subject):
            order.append("slot")
            self.assertIsNone(subject)
            return original_slot(subject)

        self.ns["next_job_id"] = predict
        self.ns["require_slot"] = slot
        with contextlib.redirect_stdout(io.StringIO()):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated")
        self.assertEqual(order, ["predict", "slot"])

    def test_prediction_enumeration_error_refuses_before_creating(self):
        self.old_job(stage="merged")
        original_iterdir = Path.iterdir
        calls = 0

        def fail_second_listing(path):
            nonlocal calls
            if path == self.jobs:
                calls += 1
                if calls == 2:
                    raise OSError("fabricated")
            return original_iterdir(path)

        with patch.object(Path, "iterdir", fail_second_listing):
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(capacity.Refused):
                    self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                          operator_login="fabricated")
        self.assertEqual(calls, 2)
        self.assertFalse((self.jobs / "002-new").exists())
        self.ns["save"].assert_not_called()

    def test_missing_jobs_root_still_creates_first_job(self):
        self.ns["JOBS"] = self.root / "missing-jobs"
        with contextlib.redirect_stdout(io.StringIO()):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated")
        self.assertTrue((self.ns["JOBS"] / "001-new").is_dir())
        self.assertEqual(self.ns["save"].call_args.args[0]["id"], "001-new")

    def test_real_creation_job_format_has_no_run_binding(self):
        self.old_job(stage="merged")
        with contextlib.redirect_stdout(io.StringIO()):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated")
        self.assertTrue((self.jobs / "002-new").is_dir())
        saved = self.ns["save"].call_args.args[0]
        self.assertEqual((saved["id"], saved["issue"], saved["pipeline"]),
                         ("002-new", 2, "nominated"))
        self.assertNotIn("run", saved)
        self.ns["fetch_issue"].assert_not_called()
        self.ns["operator"].assert_not_called()

    def test_create_checks_exact_issue_body_and_number_before_lock(self):
        digest = evidence_digest({"title": self.issue["title"], "body": self.issue["body"]})
        for issue in ({**self.issue, "body": "Changed"}, {**self.issue, "number": 3},
                      {**self.issue, "number": True}):
            with self.subTest(case=type(issue["number"]).__name__, body=issue["body"] == "Changed"):
                with self.assertRaises(capacity.Refused):
                    self.ns["cmd_create"](2, nominated=True, issue=issue,
                                          operator_login="fabricated", expected_issue_digest=digest)
                self.assertIsNone(self.ns["_creation_lock"])
                self.ns["save"].assert_not_called()
        with contextlib.redirect_stdout(io.StringIO()):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated", expected_issue_digest=digest)
        self.assertTrue((self.jobs / "001-new").is_dir())

    def test_create_rejects_malformed_issue_digest_without_effects(self):
        with self.assertRaises(capacity.Refused):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated", expected_issue_digest="not-a-digest")
        self.assertIsNone(self.ns["_creation_lock"])
        self.ns["save"].assert_not_called()

    def test_create_rejects_unexpected_target_before_capacity_or_mkdir(self):
        self.ns["require_slot"] = Mock(wraps=self.ns["require_slot"])
        with self.assertRaises(capacity.Refused):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated", expected_job_id="002-new")
        self.ns["require_slot"].assert_not_called()
        self.assertFalse((self.jobs / "001-new").exists())
        self.ns["save"].assert_not_called()

    def test_create_accepts_exact_predicted_target(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.ns["cmd_create"](2, nominated=True, issue=self.issue,
                                  operator_login="fabricated", expected_job_id="001-new")
        self.assertTrue((self.jobs / "001-new").is_dir())

    def test_pipe_transition_fixture_binds_exact_subject_and_production_transition(self):
        # Protocol exploration only: this does not authorize product capacity.
        action = {"run": "a" * 32, "action": "b" * 32, "issue": 2, "target_job": "002-new",
                  "from": "needs-human", "to": "build"}
        job = {"id": "002-new", "issue": 2, "stage": "needs-human"}

        def verify(frame, expected_action, current_job):
            if len(frame) > 4096:
                raise ValueError("fixture frame too large")
            record = json.loads(frame)
            if not isinstance(record, dict) or record != expected_action:
                raise ValueError("fixture action mismatch")
            if (current_job.get("id") != record["target_job"]
                    or current_job.get("issue") != record["issue"]
                    or current_job.get("stage") != record["from"]
                    or record["to"] not in self.ns["TRANSITIONS"].get(record["from"], set())):
                raise ValueError("fixture transition mismatch")

        encoded = json.dumps(action).encode()
        verify(encoded, action, job)
        for field, replacement in (("run", "c" * 32), ("action", "d" * 32), ("issue", 3),
                                   ("target_job", "003-other"), ("from", "needs-info"),
                                   ("to", "rejected")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(json.dumps({**action, field: replacement}).encode(), action, job)
        for changed in ({**job, "id": "003-other"}, {**job, "issue": 3},
                        {**job, "stage": "needs-info"}, {**job, "stage": "merged"}):
            with self.subTest(subject=changed["stage"]), self.assertRaises(ValueError):
                verify(encoded, action, changed)
        for malformed in (b"", encoded[:5], b"{}" * 3000):
            with self.subTest(length=len(malformed)), self.assertRaises(ValueError):
                verify(malformed, action, job)

    def test_create_cli_accepts_both_exact_binding_options(self):
        self.ns["cmd_create"] = Mock()
        self.ns["main"](["create", "--nominated", "2", "--expect-model-policy", "{}",
                         "--expect-issue-digest", "a" * 64, "--expect-job-id", "001-new"])
        self.ns["cmd_create"].assert_called_once_with(
            "2", nominated=True, expected_policy={}, expected_issue_digest="a" * 64,
            expected_job_id="001-new")

    def test_create_cli_keeps_legacy_nominated_forms(self):
        self.ns["cmd_create"] = Mock()
        self.ns["main"](["create", "--nominated", "2"])
        self.ns["main"](["create", "--nominated", "2", "--expect-model-policy", "{}"])
        self.assertEqual(self.ns["cmd_create"].call_count, 2)
        self.assertIsNone(self.ns["cmd_create"].call_args_list[0].kwargs["expected_issue_digest"])
        self.assertEqual(self.ns["cmd_create"].call_args_list[1].kwargs["expected_policy"], {})

    def test_create_cli_rejects_duplicate_or_invalid_options(self):
        self.ns["cmd_create"] = Mock()
        for options in (["--expect-issue-digest", "a" * 64, "--expect-issue-digest", "b" * 64],
                        ["--expect-model-policy", "null"], ["--unknown", "value"],
                        ["--expect-job-id", "001-new", "--expect-job-id", "002-new"],
                        ["--expect-job-id", "../unsafe"]):
            with self.subTest(option_count=len(options)), self.assertRaises(capacity.Refused):
                self.ns["main"](["create", "--nominated", "2", *options])
        self.ns["cmd_create"].assert_not_called()

    def test_issue_digest_option_is_not_a_non_nominated_capability(self):
        self.ns["cmd_create"] = Mock()
        with self.assertRaises(capacity.Refused):
            self.ns["main"](["create", "2", "--expect-issue-digest", "a" * 64])
        self.ns["cmd_create"].assert_not_called()

    def test_retry_path_holds_job_lock_before_creation_lock(self):
        self.old_job()
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(capacity.Refused):
                self.ns["cmd_create"](2, nominated=True, retry_of="001-old",
                                      issue=self.issue, operator_login="fabricated")
        self.assertIn("001-old", self.ns["_locks"])
        self.assertIsNone(self.ns["_creation_lock"])
        self.assertFalse((self.jobs / "002-new").exists())

    def test_waiting_human_resume_counts_other_busy_jobs_before_effects(self):
        self.old_job()
        folder = self.jobs / "002-new"
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps(
            {"id": "002-new", "issue": 2, "stage": "needs-human", "pipeline": "nominated"}))
        job = self.ns["load"]("002-new")
        before = dict(job)
        before_bytes = (folder / "job.json").read_bytes()
        self.ns["next_round"] = Mock()
        with self.assertRaises(capacity.Refused):
            self.ns["advance"](job, "build")
        self.assertEqual(job, before)
        self.assertEqual((folder / "job.json").read_bytes(), before_bytes)
        self.ns["next_round"].assert_not_called()

    def test_waiting_human_resume_works_when_slot_is_free(self):
        self.old_job(stage="merged")
        folder = self.jobs / "002-new"
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps(
            {"id": "002-new", "issue": 2, "stage": "needs-human", "pipeline": "nominated",
             "round": 1}))
        decision, feedback = folder / "decision.md", folder / "feedback-1.md"
        decision.write_text("fabricated")
        feedback.write_text("fabricated")
        os.utime(decision, (10, 10))
        os.utime(feedback, (20, 20))
        job = self.ns["load"]("002-new")
        self.ns["next_round"] = Mock()
        result = self.ns["advance"](job, "build")
        self.assertEqual(result["stage"], "build")
        self.ns["next_round"].assert_called_once_with(job)

    def test_waiting_info_resume_still_counts_other_busy_jobs(self):
        self.old_job()
        folder = self.jobs / "002-new"
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps(
            {"id": "002-new", "issue": 2, "stage": "needs-info", "pipeline": "nominated"}))
        job = self.ns["load"]("002-new")
        with self.assertRaises(capacity.Refused):
            self.ns["advance"](job, "intake")
        self.assertEqual(job["stage"], "needs-info")
        self.ns["write_issue_md"].assert_not_called()

    def test_failed_check_waiting_resume_refuses_without_effects(self):
        self.old_job()
        folder = self.jobs / "002-new"
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps(
            {"id": "002-new", "issue": 2, "stage": "needs-human",
             "pipeline": "nominated", "remote_gate": "FAIL"}))
        job = self.ns["load"]("002-new")
        before = dict(job)
        self.ns["require_slot"] = Mock(wraps=self.ns["require_slot"])
        self.ns["next_round"] = Mock()
        with self.assertRaises(capacity.Refused):
            self.ns["advance"](job, "build")
        self.assertEqual(job, before)
        self.ns["require_slot"].assert_not_called()
        self.ns["next_round"].assert_not_called()
        self.ns["save"].assert_not_called()


class RealGrantProbe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve()
        self.checkout = self.directory / "checkout"
        self.checkout.mkdir()
        self.state = self.directory / "run.json"
        self.grant_file = self.directory / "grant.json"
        self.gate_file = self.directory / "gate.json"
        self.risk_file = self.directory / "risk.json"
        self.run = new_run(SANDBOX, "fabricated", 31, "fake-model", "main",
                           {"name": "required", "app_id": 42}, mode=ORDINARY)
        self.run["checkout"] = str(self.checkout)
        self.grant = {
            "version": 1, "mode": ORDINARY, "hook_mode": "local-risk",
            "run_id": self.run["id"], "host": "github.com", "state": str(self.state),
            **{key: self.run[key] for key in
               ("repository", "operator", "issue", "base", "check", "checkout")},
            **model_binding(self.run), "base_sha": "a" * 40, "issue_digest": "b" * 64,
            "read_only_decision": "readonly", "steps": {ORDINARY: list(ORDINARY_STEPS)},
            "role_limits": {ORDINARY: 5}, "role_flags": ROLE_FLAGS,
            "usage_nano_credits": 100,
            "target_job": "030-new",
            "provider": {"name": "github-copilot", "hook_files": {}},
            "inputs": {"factory_files": {}, "controller_files": {},
                       "entry_point": "a", "dashboard_asset": "b"},
            "poll": {"reads": 1, "seconds": 1, "interval": 1},
            "source_paths": ["fixture/arithmetic.py", "fixture/test_arithmetic.py"],
        }
        controller_fixtures.hold_controller(self, checkout=self.checkout, repository=SANDBOX)

    @staticmethod
    def write_private(path, value):
        path.write_text(json.dumps(value))
        path.chmod(0o600)

    def write_scope(self):
        self.write_private(self.grant_file, self.grant)
        digest = hashlib.sha256(self.grant_file.read_bytes()).hexdigest()
        self.write_private(self.gate_file, {
            "gate": "B", "approved": True, "run_id": self.run["id"],
            "operator": self.run["operator"], "grant_sha256": digest,
            "read_only_decision": "readonly", "conditional_preflight_only": True,
        })
        self.write_private(self.risk_file, {
            "approved": True, "run_id": self.run["id"], "grant_sha256": digest,
            "operator": self.run["operator"], "checkout": self.run["checkout"],
            "issue": self.run["issue"], "source_paths": self.grant["source_paths"],
            "launches": list(LOCAL_RISK_LAUNCHES), "accepted_effects": list(LOCAL_RISK_EFFECTS),
        })

    def fake_child_create(self, *_args, **_kwargs):
        target = "030-new"
        folder = self.checkout / "factory" / "jobs" / target
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({
            "id": target, "issue": 30, "pipeline": "nominated",
            "branch": f"factory/{target}", "worktree": str(self.checkout / ".worktrees" / target),
            "issue_url": f"https://github.com/{SANDBOX}/issues/30", "title": "New",
            "stage": "intake",
        }))
        (folder / "issue.md").write_text("# Issue #30: New\n\n## Body\n\n> fabricated\n")
        return subprocess.CompletedProcess(["fabricated-job"], 0, target + "\n", "")

    def test_even_exact_new_issue_receipts_hit_existing_issue_guard(self):
        self.write_scope()
        with self.assertRaises(ValidationError) as caught:
            load_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        self.assertEqual(str(caught.exception), "local-risk grant is limited to the approved issue")

    def test_fabricated_approved_issue_binding_is_accepted_offline(self):
        self.run["issue"] = self.grant["issue"] = 30
        self.write_scope()
        grant, _ = load_scope(self.state, self.run, self.grant_file,
                              self.gate_file, self.risk_file)
        self.assertEqual(grant["issue"], 30)

    def scoped_run(self):
        self.run["issue"] = self.grant["issue"] = 30
        self.write_scope()
        attach_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        claim_scope(self.state, self.run)
        save_run(self.state, self.run)
        return self.state.with_name(f"validation-{self.run['id']}.claim")

    def test_existing_claim_binds_exact_state_and_grant(self):
        claim_path = self.scoped_run()
        self.assertEqual(read_scope(self.state, read_run(self.state))["issue"], 30)
        claim = json.loads(claim_path.read_text())
        claim["grant_sha256"] = "0" * 64
        self.write_private(claim_path, claim)
        with self.assertRaises(ValidationError):
            read_scope(self.state, read_run(self.state))

    def test_missing_claim_refuses_even_with_intact_run(self):
        claim_path = self.scoped_run()
        claim_path.unlink()
        with self.assertRaises(ValidationError):
            read_scope(self.state, read_run(self.state))

    def test_existing_claim_prevents_reinitialization_after_missing_state(self):
        claim_path = self.scoped_run()
        self.state.unlink()
        with self.assertRaises(ValidationError):
            claim_scope(self.state, self.run)
        self.assertTrue(claim_path.exists())
        self.assertFalse(self.state.exists())

    def test_claim_read_alone_does_not_verify_state_exists(self):
        self.scoped_run()
        self.state.unlink()
        self.assertEqual(read_scope(self.state, self.run)["run_id"], self.run["id"])
        with self.assertRaises(ValidationError):
            read_run(self.state)

    def test_claim_read_alone_does_not_enforce_uncertain_history(self):
        self.scoped_run()
        run = read_run(self.state)
        context = {"predicted_job": "002-new"}
        action = propose(run, "create", ORDINARY, context)
        begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
              context)
        finish(run, "uncertain", blocker="fabricated uncertain outcome")
        save_run(self.state, run)
        self.assertEqual(read_scope(self.state, run)["run_id"], run["id"])
        with self.assertRaises(ValidationError):
            propose(run, "create", ORDINARY, context)

    def test_uncertain_create_blocks_new_proposal(self):
        self.scoped_run()
        run = read_run(self.state)
        context = {"predicted_job": "002-new"}
        action = propose(run, "create", ORDINARY, context)
        begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
              context)
        finish(run, "uncertain", blocker="fabricated uncertain outcome")
        save_run(self.state, run)
        persisted = read_run(self.state)
        self.assertEqual(read_scope(self.state, persisted)["run_id"], persisted["id"])
        self.assertEqual(persisted["history"][-1]["outcome"], "uncertain")
        with self.assertRaises(ValidationError):
            propose(persisted, "create", ORDINARY, context)

    def test_uncertain_create_stays_blocked_if_status_is_inconsistent(self):
        self.scoped_run()
        run = read_run(self.state)
        context = {"predicted_job": "002-new"}
        action = propose(run, "create", ORDINARY, context)
        begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
              context)
        finish(run, "uncertain", blocker="fabricated uncertain outcome")
        run["status"] = "PAUSED"
        with self.assertRaisesRegex(ValidationError, "prior creation requires inspection"):
            propose(run, "create", ORDINARY, context)

    def test_prior_creation_appearing_after_proposal_blocks_begin(self):
        self.scoped_run()
        run = read_run(self.state)
        context = {"predicted_job": "002-new"}
        action = propose(run, "create", ORDINARY, context)
        run["history"].append({"id": "different-action", "operation": "create",
                               "outcome": "uncertain"})
        with self.assertRaisesRegex(ValidationError, "prior creation requires inspection"):
            begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
                  context)
        self.assertIsNone(run["active"])

    def test_first_creation_still_works_and_retry_is_not_create(self):
        self.scoped_run()
        run = read_run(self.state)
        context = {"predicted_job": "002-new"}
        action = propose(run, "create", ORDINARY, context)
        begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
              context)
        finish(run, "confirmed")
        action = propose(run, "retry", ORDINARY, {"job": "002-new"})
        self.assertEqual(action["operation"], "retry")

    def test_create_refuses_malformed_history(self):
        self.scoped_run()
        for history in (None, {}, [None], [{}], [{"operation": ""}]):
            run = read_run(self.state)
            run["history"] = history
            with self.subTest(history_type=type(history).__name__):
                with self.assertRaisesRegex(ValidationError, "creation history"):
                    propose(run, "create", ORDINARY, {"predicted_job": "002-new"})

    def test_refused_create_blocks_another_create_even_if_paused(self):
        self.scoped_run()
        run = read_run(self.state)
        context = {"predicted_job": "002-new"}
        action = propose(run, "create", ORDINARY, context)
        begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
              context)
        finish(run, "refused", blocker="fabricated pre-dispatch refusal")
        run["status"] = "PAUSED"
        with self.assertRaisesRegex(ValidationError, "prior creation requires inspection"):
            propose(run, "create", ORDINARY, context)

    def test_step_tables_use_one_create_and_legacy_retry_separately(self):
        self.assertEqual(ORDINARY_STEPS.count("create"), 1)
        self.assertEqual(FIRST.count("create"), 1)
        self.assertEqual(RETRY.count("create"), 0)
        self.assertEqual(RETRY.count("retry"), 1)

    def test_local_risk_factory_create_passes_reviewed_issue_digest(self):
        self.saved_active_create()
        invoke = Mock(return_value=(0, "030-new\n"))
        with locked_run(self.state) as run, local_risk_create_dispatch(self.state, run):
            factory_operation(self.checkout, run, "create", {}, invoke=invoke)
        argv = invoke.call_args.args[1]
        self.assertEqual(argv[argv.index("--expect-issue-digest") + 1], self.grant["issue_digest"])
        self.assertEqual(argv[argv.index("--expect-job-id") + 1], "030-new")
        self.assertEqual(run["scenarios"][ORDINARY]["job"], "030-new")

    def test_direct_local_risk_factory_create_refuses_before_invoke(self):
        run, _ = self.saved_active_create()
        invoke = Mock()
        with self.assertRaises(ValidationError):
            factory_operation(self.checkout, run, "create", {}, invoke=invoke)
        invoke.assert_not_called()

    def test_existing_no_hook_and_pilot_create_commands_remain_unchanged(self):
        ordinary, _, _ = self.active_create()
        ordinary["grant"] = {**ordinary["grant"], "hook_mode": None}
        pilot = new_run(SANDBOX, "fabricated", 30, "fake-model", "main",
                        {"name": "required", "app_id": 42})
        for run in (ordinary, pilot):
            invoke = Mock(return_value=(0, "002-new\n"))
            factory_operation(self.checkout, run, "create", {}, invoke=invoke)
            self.assertNotIn("--expect-issue-digest", invoke.call_args.args[1])

    def test_existing_action_guard_detects_exact_transition_context_drift(self):
        self.scoped_run()
        context = {"job": "002-new", "issue": 30, "run": self.run["id"],
                   "from": "needs-info", "to": "intake"}
        for field, replacement in (("job", "003-other"), ("issue", 31),
                                   ("run", "0" * 32), ("from", "needs-human"),
                                   ("to", "build")):
            run = read_run(self.state)
            action = propose(run, "fabricated-transition", ORDINARY, context)
            changed = {**context, field: replacement}
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    begin(run, {"approved": True, "action_id": action["id"],
                                "digest": action["digest"]}, changed)
                self.assertIsNone(run["active"])
        run = read_run(self.state)
        action = propose(run, "fabricated-transition", ORDINARY, context)
        begin(run, {"approved": True, "action_id": action["id"], "digest": action["digest"]},
              context)
        self.assertEqual(run["active"]["context"], context)

    def test_current_claim_reader_does_not_perform_a_fresh_fsync(self):
        self.scoped_run()
        persisted = read_run(self.state)
        with patch("_validation_state.os.fsync") as fsync:
            read_scope(self.state, persisted)
        fsync.assert_not_called()

    def test_claim_parent_sync_failure_can_leave_claim_and_prevents_reissue(self):
        self.run["issue"] = self.grant["issue"] = 30
        self.write_scope()
        attach_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        calls = 0

        def fail_parent(_fd):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("fabricated")

        with patch("_validation_state.os.fsync", side_effect=fail_parent), \
             patch("_validation_state.os.link", wraps=os.link) as link:
            with self.assertRaisesRegex(ValidationError, "claim may be present.*do not retry"):
                claim_scope(self.state, self.run)
            link.assert_called_once()
        claim_path = self.state.with_name(f"validation-{self.run['id']}.claim")
        self.assertTrue(claim_path.exists())
        self.assertFalse(self.state.exists())
        with self.assertRaises(ValidationError):
            claim_scope(self.state, self.run)

    def test_unsupported_claim_link_refuses_without_fallback_or_retry(self):
        self.run["issue"] = self.grant["issue"] = 30
        self.write_scope()
        attach_scope(self.state, self.run, self.grant_file, self.gate_file, self.risk_file)
        for error in (NotImplementedError("fabricated"), OSError("fabricated"), TypeError("fabricated")):
            with self.subTest(error=type(error).__name__), \
                 patch("_validation_state.os.link", side_effect=error) as link:
                with self.assertRaisesRegex(ValidationError, "claim may be present.*do not retry"):
                    claim_scope(self.state, self.run)
                link.assert_called_once()
            self.assertFalse(self.state.exists())
            self.assertFalse(self.state.with_name(f"validation-{self.run['id']}.claim").exists())

    def active_create(self):
        self.scoped_run()
        run = read_run(self.state)
        run["cursor"] = ORDINARY_STEPS.index("create")
        run["preflight"] = {"base": self.grant["base_sha"], "issue_digest": self.grant["issue_digest"]}
        run["history"].append({"id": "a" * 32, "operation": "preflight", "outcome": "confirmed",
                               "scenario": ORDINARY, "cursor": 0})
        context = {"operation": "create", "target_job": "030-new"}
        pending = propose(run, "create", ORDINARY, context)
        approval = {"approved": True, "action_id": pending["id"], "digest": pending["digest"],
                    "decisions": {"create_job": "fabricated-decision"}}
        return run, context, approval

    def saved_active_create(self):
        run, context, approval = self.active_create()
        action = begin(run, approval, context)
        action["decisions"] = dict(approval["decisions"])
        save_run(self.state, run)
        return run, read_scope(self.state, run)

    def fresh_locked(self, run, grant):
        with locked_run(self.state, nonblocking=True):
            return fresh_create_scope(self.state, run, grant)

    def test_create_barrier_refuses_without_in_process_run_lock(self):
        run, grant = self.saved_active_create()
        with self.assertRaises(ValidationError):
            fresh_create_scope(self.state, run, grant)

    def test_create_barrier_and_reacquired_lock_are_not_one_use_capability(self):
        run, grant = self.saved_active_create()
        # A stale active record can pass a later independent lock acquisition.
        # The runner's state machine prevents replay; a future child must not
        # treat this barrier plus a descriptor as authority to create.
        self.assertEqual(self.fresh_locked(run, grant), grant)
        self.assertEqual(self.fresh_locked(run, grant), grant)
        self.assertEqual(read_run(self.state)["status"], "RUNNING")

    def test_platform_probe_pipe_child_cannot_revalidate_parent_lock_context(self):
        run, grant = self.saved_active_create()
        child_code = (
            "import json,os,sys; from pathlib import Path; "
            "sys.path.insert(0,sys.argv[1]); "
            "from _validation_state import read_run,ValidationError; "
            "from _nominated_grant import read_scope,fresh_create_scope; "
            "state=Path(sys.argv[2]); data=b''; fd=int(sys.argv[3]); "
            "\nwhile True:\n"
            " part=os.read(fd,4096)\n"
            " if not part: break\n"
            " data+=part\n"
            "record=json.loads(data); run=read_run(state); grant=read_scope(state,run)\n"
            "assert record['run']==run['id'] and record['action']==run['active']['id']\n"
            "assert record['target_job']==run['grant']['target_job']\n"
            "try:\n fresh_create_scope(state,run,grant)\n"
            "except ValidationError:\n sys.exit(0)\n"
            "sys.exit(1)\n"
        )
        with locked_run(self.state, nonblocking=True, expose_lock=True) as (active, lock_fd):
            token = reserve_create_attempt(self.state, active, grant)
            read_fd, write_fd = os.pipe()
            try:
                payload = json.dumps(token.record, sort_keys=True).encode()
                self.assertLessEqual(len(payload), 4096)
                self.assertEqual(os.write(write_fd, payload), len(payload))
                os.close(write_fd)
                write_fd = None
                child = subprocess.run(
                    [sys.executable, "-B", "-c", child_code, str(ROOT / "factory" / "bin"),
                     str(self.state), str(read_fd)], pass_fds=(read_fd, lock_fd),
                    capture_output=True, timeout=10, check=False)
                self.assertEqual(child.returncode, 0)
                require_current_run_lock(self.state)
            finally:
                if write_fd is not None:
                    os.close(write_fd)
                os.close(read_fd)
                abandon_create_attempt(token)

    def test_pipe_probe_broken_reader_leaves_real_reservation_spent(self):
        run, grant = self.saved_active_create()
        with locked_run(self.state) as active:
            token = reserve_create_attempt(self.state, active, grant)
            read_fd, write_fd = os.pipe()
            try:
                os.close(read_fd)
                with self.assertRaises(BrokenPipeError):
                    os.write(write_fd, json.dumps(token.record).encode())
            finally:
                os.close(write_fd)
                abandon_create_attempt(token)
        with locked_run(self.state) as active, self.assertRaises(ValidationError):
            reserve_create_attempt(self.state, active, grant)
        self.assertTrue(_create_marker_path(self.state, run).is_file())

    def test_pipe_probe_child_exit_after_read_leaves_real_reservation_spent(self):
        run, grant = self.saved_active_create()
        with locked_run(self.state) as active:
            token = reserve_create_attempt(self.state, active, grant)
            read_fd, write_fd = os.pipe()
            try:
                payload = json.dumps(token.record).encode()
                self.assertLessEqual(len(payload), 4096)
                self.assertEqual(os.write(write_fd, payload), len(payload))
                os.close(write_fd)
                write_fd = None
                script = "import os,sys; os.read(int(sys.argv[1]),4096); os._exit(74)"
                child = subprocess.run([sys.executable, "-B", "-c", script, str(read_fd)],
                                       pass_fds=(read_fd,), capture_output=True, timeout=10, check=False)
                self.assertEqual(child.returncode, 74)
                self.assertEqual(os.read(read_fd, 1), b"")
            finally:
                if write_fd is not None:
                    os.close(write_fd)
                os.close(read_fd)
                abandon_create_attempt(token)
        with locked_run(self.state) as active, self.assertRaises(ValidationError):
            reserve_create_attempt(self.state, active, grant)
        self.assertTrue(_create_marker_path(self.state, run).is_file())

    def test_copied_context_cannot_reuse_closed_run_lock(self):
        self.scoped_run()
        with locked_run(self.state, nonblocking=True):
            copied = contextvars.copy_context()
            require_current_run_lock(self.state)
        with self.assertRaises(ValidationError):
            copied.run(require_current_run_lock, self.state)

    def test_create_barrier_refuses_replaced_lock_path(self):
        run, grant = self.saved_active_create()
        lock_path = self.state.with_name(self.state.name + ".lock")
        with locked_run(self.state, nonblocking=True):
            lock_path.rename(self.directory / "old-fixture.lock")
            lock_path.touch(mode=0o600)
            with self.assertRaises(ValidationError):
                fresh_create_scope(self.state, run, grant)

    def test_fresh_create_scope_syncs_all_files_and_parents(self):
        run, grant = self.saved_active_create()
        original = os.fsync
        kinds = []
        def capture(fd):
            mode = os.fstat(fd).st_mode
            kinds.append("file" if stat.S_ISREG(mode) else "directory" if stat.S_ISDIR(mode) else "other")
            return original(fd)
        with patch("_nominated_grant.os.fsync", side_effect=capture):
            self.assertEqual(self.fresh_locked(run, grant), grant)
        self.assertEqual(kinds.count("file"), 5)
        self.assertEqual(kinds.count("directory"), 5)
        self.assertNotIn("other", kinds)

    def test_fresh_create_scope_refuses_each_failed_barrier(self):
        run, grant = self.saved_active_create()
        original = os.fsync
        for fail_at in range(1, 11):
            calls = 0
            def fault(fd):
                nonlocal calls
                calls += 1
                if calls == fail_at:
                    raise OSError("fabricated")
                return original(fd)
            with self.subTest(barrier=fail_at), patch("_nominated_grant.os.fsync", side_effect=fault):
                with self.assertRaisesRegex(ValidationError, "create authority durability check failed"):
                    self.fresh_locked(run, grant)

    def test_fresh_create_scope_refuses_missing_claim_and_state_drift(self):
        run, grant = self.saved_active_create()
        claim = self.state.with_name(f"validation-{run['id']}.claim")
        claim.unlink()
        with self.assertRaises(ValidationError):
            self.fresh_locked(run, grant)
        claim_scope_path = self.state.with_name(f"validation-{run['id']}.claim")
        self.write_private(claim_scope_path, {"run_id": run["id"], "state": str(self.state),
                                             "grant_sha256": run["grant"]["digest"]})
        changed = read_run(self.state)
        changed["status"] = "BLOCKED"
        save_run(self.state, changed)
        with self.assertRaises(ValidationError):
            self.fresh_locked(run, grant)

    def test_fresh_create_scope_refuses_claim_symlink_and_grant_drift(self):
        run, grant = self.saved_active_create()
        claim = self.state.with_name(f"validation-{run['id']}.claim")
        claim.unlink()
        claim.symlink_to(self.grant_file)
        with self.assertRaises(ValidationError):
            self.fresh_locked(run, grant)
        claim.unlink()
        self.write_private(claim, {"run_id": run["id"], "state": str(self.state),
                                   "grant_sha256": run["grant"]["digest"]})
        self.write_private(self.grant_file, {**self.grant, "issue_digest": "0" * 64})
        with self.assertRaises(ValidationError):
            self.fresh_locked(run, grant)

    def test_fresh_create_scope_refuses_receipt_and_risk_drift(self):
        run, grant = self.saved_active_create()
        for path in (self.gate_file, self.risk_file):
            original = path.read_bytes()
            value = json.loads(original)
            value["approved"] = False
            self.write_private(path, value)
            with self.subTest(receipt=path.name):
                with self.assertRaises(ValidationError):
                    self.fresh_locked(run, grant)
            path.write_bytes(original)
            path.chmod(0o600)

    def test_fresh_create_scope_refuses_active_identity_or_preflight_drift(self):
        run, grant = self.saved_active_create()
        for mutate in ("issue", "preflight", "decision"):
            changed = read_run(self.state)
            if mutate == "issue":
                changed["active"]["issue"] = 31
            elif mutate == "preflight":
                changed["preflight"]["issue_digest"] = "0" * 64
            else:
                changed["active"]["decisions"]["create_job"] = grant["read_only_decision"]
            save_run(self.state, changed)
            with self.subTest(field=mutate):
                with self.assertRaises(ValidationError):
                    self.fresh_locked(changed, grant)
            save_run(self.state, run)

    def test_fresh_create_scope_refuses_state_replacement_during_barrier(self):
        run, grant = self.saved_active_create()
        original = os.fsync
        replaced = False
        def replace_state(fd):
            nonlocal replaced
            if not replaced and stat.S_ISREG(os.fstat(fd).st_mode):
                replaced = True
                replacement = self.directory / "replacement.json"
                replacement.write_bytes(self.state.read_bytes())
                replacement.chmod(0o600)
                replacement.replace(self.state)
            return original(fd)
        with patch("_nominated_grant.os.fsync", side_effect=replace_state):
            with self.assertRaises(ValidationError):
                self.fresh_locked(run, grant)
        self.assertTrue(replaced)

    def test_fresh_create_scope_refuses_state_replacement_after_directory_barrier(self):
        run, grant = self.saved_active_create()
        original = os.fsync
        replaced = False
        def replace_after_sync(fd):
            nonlocal replaced
            result = original(fd)
            if not replaced and stat.S_ISDIR(os.fstat(fd).st_mode):
                replaced = True
                replacement = self.directory / "replacement-after-barrier.json"
                replacement.write_bytes(self.state.read_bytes())
                replacement.chmod(0o600)
                replacement.replace(self.state)
            return result
        with patch("_nominated_grant.os.fsync", side_effect=replace_after_sync):
            with self.assertRaisesRegex(ValidationError, "create authority durability check failed"):
                self.fresh_locked(run, grant)
        self.assertTrue(replaced)

    def test_snapshot_recheck_refuses_parent_replacement_after_barrier(self):
        parent = self.directory / "fabricated-parent"
        parent.mkdir()
        path = parent / "receipt"
        path.write_bytes(b"fabricated")
        path.chmod(0o600)
        with contextlib.ExitStack() as stack:
            raw, recheck = _durable_private_snapshot(stack, path, 128)
            self.assertEqual(raw, b"fabricated")
            parent.rename(self.directory / "old-fabricated-parent")
            parent.mkdir()
            path.write_bytes(raw)
            path.chmod(0o600)
            with self.assertRaises(ValidationError):
                recheck()

    def test_fresh_create_scope_refuses_duplicate_state_keys(self):
        run, grant = self.saved_active_create()
        raw = self.state.read_text()
        self.assertIn('"version": 3', raw)
        self.state.write_text(raw.replace('"version": 3', '"version": 3, "version": 3', 1))
        with self.assertRaises(ValidationError):
            self.fresh_locked(run, grant)

    def test_fresh_create_scope_refuses_prior_create_even_if_run_is_active(self):
        run, grant = self.saved_active_create()
        run["history"].append({"operation": "create", "outcome": "uncertain", "id": "b" * 32})
        save_run(self.state, run)
        with self.assertRaises(ValidationError):
            self.fresh_locked(run, grant)

    def test_runner_checks_durable_scope_before_fake_create(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        grant = read_scope(self.state, run)
        seen = []
        def fake_create(_root, active, operation, _approval):
            self.assertEqual(read_run(self.state), active)
            self.assertEqual(operation, "create")
            seen.append("create")
            active["scenarios"][ORDINARY]["job"] = "002-new"
        with locked_run(self.state, nonblocking=True), patch.object(runner, "_publish"), \
             patch.object(runner, "fresh_create_scope", wraps=fresh_create_scope) as guard:
            runner._run_action(self.state, self.checkout, run, approval, fake_create,
                               lambda *_: context, None, None, grant=grant)
        guard.assert_called_once()
        self.assertEqual(seen, ["create"])
        self.assertEqual(read_run(self.state)["history"][-1]["outcome"], "confirmed")

    def test_runner_refuses_before_create_when_durable_scope_fails(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        grant = read_scope(self.state, run)
        create = Mock()
        with locked_run(self.state, nonblocking=True), patch.object(runner, "_publish"), \
             patch.object(runner, "fresh_create_scope", side_effect=ValidationError("fabricated")):
            with self.assertRaises(ValidationError):
                runner._run_action(self.state, self.checkout, run, approval, create,
                                   lambda *_: context, None, None, grant=grant)
        create.assert_not_called()
        persisted = read_run(self.state)
        self.assertEqual(persisted["status"], "BLOCKED")
        self.assertEqual(persisted["history"][-1]["outcome"], "refused")
        self.assertIsNone(persisted["scenarios"][ORDINARY]["job"])

    def test_execute_holds_real_run_lock_through_barrier_and_fake_create(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        seen = []
        def fake_create(_root, active, operation, _approval):
            with self.state.with_name(self.state.name + ".lock").open("r+") as contender:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            seen.append(operation)
            active["scenarios"][ORDINARY]["job"] = "002-new"
        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "fresh_create_scope", wraps=fresh_create_scope) as guard:
            result = runner.execute(self.state, self.checkout, approval, fake_create)
        self.assertEqual(seen, ["create"])
        guard.assert_called_once()
        self.assertEqual(result["history"][-1]["outcome"], "confirmed")

    def test_real_runner_and_executor_recheck_before_mocked_child(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(runner, "fresh_create_scope", wraps=fresh_create_scope) as parent_guard, \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight"), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(executor, "fresh_create_scope", wraps=fresh_create_scope) as child_guard, \
             patch.object(executor.subprocess, "run", side_effect=self.fake_child_create) as child:
            result = runner.execute(self.state, self.checkout, approval, executor._perform)
        parent_guard.assert_called_once()
        child_guard.assert_called_once()
        child.assert_called_once()
        self.assertNotIn("pass_fds", child.call_args.kwargs)
        self.assertEqual(result["scenarios"][ORDINARY]["job"], "030-new")
        self.assertEqual(result["history"][-1]["outcome"], "confirmed")
        with locked_run(self.state) as persisted:
            self.assertEqual(read_acknowledged_create(self.state, self.checkout, persisted), "030-new")
            acknowledgement = _create_ack_path(self.state, persisted)
            content = acknowledgement.read_bytes()
            acknowledgement.unlink()
            with self.assertRaises(ValidationError):
                read_acknowledged_create(self.state, self.checkout, persisted)
            acknowledgement.write_bytes(content)
            acknowledgement.chmod(0o600)
            self.assertEqual(read_acknowledged_create(self.state, self.checkout, persisted), "030-new")
            acknowledgement.write_bytes(b"{}")
            with self.assertRaises(ValidationError):
                read_acknowledged_create(self.state, self.checkout, persisted)
            acknowledgement.write_bytes(content)
            marker = _create_marker_path(self.state, persisted)
            marker_content = marker.read_bytes()
            marker.unlink()
            with self.assertRaises(ValidationError):
                read_acknowledged_create(self.state, self.checkout, persisted)
            marker.write_bytes(marker_content)
            marker.chmod(0o600)
            self.assertEqual(read_acknowledged_create(self.state, self.checkout, persisted), "030-new")
            job_file = self.checkout / "factory" / "jobs" / "030-new" / "job.json"
            job = json.loads(job_file.read_text())
            job["stage"] = "build"
            job_file.write_text(json.dumps(job))
            self.assertEqual(read_acknowledged_create(self.state, self.checkout, persisted), "030-new")
            job["issue"] = 31
            job_file.write_text(json.dumps(job))
            with self.assertRaises(ValidationError):
                read_acknowledged_create(self.state, self.checkout, persisted)
            job["issue"] = 30
            job_file.write_text(json.dumps(job))
            risk_content = self.risk_file.read_bytes()
            self.risk_file.write_bytes(b"{}")
            with self.assertRaises(ValidationError):
                read_acknowledged_create(self.state, self.checkout, persisted)
            self.risk_file.write_bytes(risk_content)
            with patch("os.fsync", side_effect=OSError("fabricated barrier failure")):
                with self.assertRaises(ValidationError):
                    read_acknowledged_create(self.state, self.checkout, persisted)
            self.assertEqual(read_acknowledged_create(self.state, self.checkout, persisted), "030-new")

    def test_ack_sync_failure_is_uncertain_but_fresh_reader_can_verify_target(self):
        import _nominated_grant as grant_module
        run, context, approval = self.active_create()
        save_run(self.state, run)
        real_writer = grant_module._write_exclusive_durable
        real_sync = os.fsync

        def writer(path, value):
            if path == _create_ack_path(self.state, run):
                def fail_directory(fd):
                    if stat.S_ISDIR(os.fstat(fd).st_mode):
                        raise OSError("fabricated acknowledgement sync failure")
                    return real_sync(fd)
                with patch.object(os, "fsync", side_effect=fail_directory):
                    return real_writer(path, value)
            return real_writer(path, value)

        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight"), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(executor.subprocess, "run", side_effect=self.fake_child_create) as child, \
             patch.object(grant_module, "_write_exclusive_durable", side_effect=writer):
            with self.assertRaises(runner.UncertainAction):
                runner.execute(self.state, self.checkout, approval, executor._perform)
        child.assert_called_once()
        with locked_run(self.state) as persisted:
            self.assertEqual(persisted["history"][-1]["outcome"], "uncertain")
            self.assertEqual(read_acknowledged_create(self.state, self.checkout, persisted), "030-new")
            with self.assertRaises(ValidationError):
                propose(persisted, "create", ORDINARY, context)

    def test_reserved_attempt_refuses_again_after_fresh_run_lock(self):
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        with locked_run(self.state) as active:
            token = reserve_create_attempt(self.state, active, grant)
            abandon_create_attempt(token)
        self.assertTrue(marker.is_file())
        with locked_run(self.state) as active:
            with self.assertRaises(ValidationError) as failure:
                reserve_create_attempt(self.state, active, grant)
        self.assertNotIsInstance(failure.exception, PreDispatchRefused)
        self.assertTrue(marker.is_file())

    def test_pre_marker_scope_failure_is_refused_without_opening_marker(self):
        import _nominated_grant as grant_module
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        with locked_run(self.state) as active, \
             patch.object(grant_module, "fresh_create_scope",
                          side_effect=ValidationError("fabricated")) as scope, \
             patch.object(grant_module, "_write_exclusive_durable") as writer:
            with self.assertRaises(PreDispatchRefused):
                reserve_create_attempt(self.state, active, grant)
        scope.assert_called_once()
        writer.assert_not_called()
        self.assertFalse(os.path.lexists(marker))

    def test_post_marker_scope_failure_is_uncertain_and_never_retried(self):
        import _nominated_grant as grant_module
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        with locked_run(self.state) as active, \
             patch.object(grant_module, "fresh_create_scope",
                          side_effect=[grant, ValidationError("fabricated")]):
            with self.assertRaises(ValidationError) as failure:
                reserve_create_attempt(self.state, active, grant)
        self.assertNotIsInstance(failure.exception, PreDispatchRefused)
        self.assertTrue(marker.is_file())
        with locked_run(self.state) as active:
            with self.assertRaises(ValidationError) as failure:
                reserve_create_attempt(self.state, active, grant)
        self.assertNotIsInstance(failure.exception, PreDispatchRefused)

    def test_marker_is_exclusive_and_abandon_only_clears_the_token(self):
        import _nominated_grant as grant_module
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        real_open = os.open
        marker_flags = []

        def capture(path, flags, *args, **kwargs):
            if path == marker.name:
                marker_flags.append(flags)
            return real_open(path, flags, *args, **kwargs)

        with locked_run(self.state) as active, patch.object(os, "open", side_effect=capture):
            token = reserve_create_attempt(self.state, active, grant)
            self.assertTrue(token.active)
            abandon_create_attempt(token)
            abandon_create_attempt(token)
            self.assertFalse(token.active)
            self.assertIsNone(grant_module._CREATE_ATTEMPT.get())
        self.assertEqual(len([flags for flags in marker_flags if flags & os.O_CREAT]), 1)
        created = next(flags for flags in marker_flags if flags & os.O_CREAT)
        self.assertEqual(created & (os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW),
                         os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW)
        self.assertTrue(marker.is_file())

    def test_runner_records_pre_marker_refusal_and_blocks_future_create(self):
        import _nominated_grant as grant_module
        run, context, approval = self.active_create()
        save_run(self.state, run)
        marker = _create_marker_path(self.state, run)
        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight"), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(grant_module, "fresh_create_scope", side_effect=ValidationError("fabricated")), \
             patch.object(executor.subprocess, "run") as child:
            with self.assertRaises(ValidationError) as failure:
                runner.execute(self.state, self.checkout, approval, executor._perform)
        self.assertNotIsInstance(failure.exception, runner.UncertainAction)
        child.assert_not_called()
        self.assertFalse(os.path.lexists(marker))
        persisted = read_run(self.state)
        self.assertEqual(persisted["history"][-1]["outcome"], "refused")
        persisted["status"] = "PAUSED"
        save_run(self.state, persisted)
        with self.assertRaises(ValidationError):
            propose(read_run(self.state), "create", ORDINARY, context)

    def test_existing_marker_is_uncertain_even_if_later_scope_would_refuse(self):
        run, grant = self.saved_active_create()
        binding = (self.state, run["active"]["id"], run["active"]["digest"])
        with locked_run(self.state) as active:
            token = reserve_create_attempt(self.state, active, grant)
            abandon_create_attempt(token)
        self.risk_file.write_bytes(b"{}")
        with locked_run(self.state) as active, \
             patch.object(executor, "action_binding", return_value=binding), \
             patch.object(executor, "check_dispatch_parity", side_effect=ValidationError("fabricated")) as parity, \
             patch.object(executor.subprocess, "run") as child:
            with self.assertRaises(ValidationError) as failure:
                executor._perform(self.checkout, active, "create", {})
        self.assertNotIsInstance(failure.exception, PreDispatchRefused)
        parity.assert_not_called()
        child.assert_not_called()

    def test_marker_appearing_during_parity_failure_is_uncertain(self):
        run, _ = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        binding = (self.state, run["active"]["id"], run["active"]["digest"])

        def parity_failure(*_args):
            marker.touch(mode=0o600)
            raise ValidationError("fabricated")

        with locked_run(self.state) as active, \
             patch.object(executor, "action_binding", return_value=binding), \
             patch.object(executor, "check_dispatch_parity", side_effect=parity_failure), \
             patch.object(executor.subprocess, "run") as child:
            with self.assertRaises(ValidationError) as failure:
                executor._perform(self.checkout, active, "create", {})
        self.assertNotIsInstance(failure.exception, PreDispatchRefused)
        child.assert_not_called()
        self.assertTrue(marker.is_file())

    def test_runner_records_unknown_if_marker_appears_during_scope_failure(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        marker = _create_marker_path(self.state, run)

        def scope_failure(*_args):
            marker.touch(mode=0o600)
            raise ValidationError("fabricated")

        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(runner, "fresh_create_scope", side_effect=scope_failure), \
             patch.object(executor.subprocess, "run") as child:
            with self.assertRaises(runner.UncertainAction):
                runner.execute(self.state, self.checkout, approval, executor._perform)
        child.assert_not_called()
        self.assertEqual(read_run(self.state)["history"][-1]["outcome"], "uncertain")
        self.assertTrue(marker.is_file())

    def test_existing_partial_or_special_marker_never_allows_reservation(self):
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        for kind in ("empty", "partial", "symlink", "fifo"):
            with self.subTest(kind=kind):
                if kind == "empty":
                    marker.touch(mode=0o600)
                elif kind == "partial":
                    marker.write_bytes(b'{"version":')
                    marker.chmod(0o600)
                elif kind == "symlink":
                    marker.symlink_to(self.state)
                else:
                    os.mkfifo(marker, 0o600)
                with locked_run(self.state) as active, self.assertRaises(ValidationError):
                    reserve_create_attempt(self.state, active, grant)
                self.assertTrue(os.path.lexists(marker))
                marker.unlink()

    def test_failed_marker_sync_remains_spent_on_new_lock(self):
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        import _nominated_grant as grant_module
        real_writer = grant_module._write_exclusive_durable
        real_sync = os.fsync

        def partial_writer(path, value):
            def fail_directory(fd):
                if stat.S_ISDIR(os.fstat(fd).st_mode):
                    raise OSError("fabricated marker sync failure")
                return real_sync(fd)
            with patch.object(os, "fsync", side_effect=fail_directory):
                return real_writer(path, value)

        with locked_run(self.state) as active, \
             patch.object(grant_module, "_write_exclusive_durable", side_effect=partial_writer):
            with self.assertRaises(ValidationError):
                reserve_create_attempt(self.state, active, grant)
        self.assertTrue(marker.is_file())
        with locked_run(self.state) as active, \
             patch.object(grant_module, "_write_exclusive_durable", wraps=real_writer):
            with self.assertRaises(ValidationError):
                reserve_create_attempt(self.state, active, grant)

    def test_failed_marker_file_sync_keeps_visible_marker_and_refuses_retry(self):
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        import _nominated_grant as grant_module
        real_writer = grant_module._write_exclusive_durable
        real_sync = os.fsync

        def writer(path, value):
            def fail_file(fd):
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    raise OSError("fabricated marker file sync failure")
                return real_sync(fd)
            with patch.object(os, "fsync", side_effect=fail_file):
                return real_writer(path, value)

        with locked_run(self.state) as active, \
             patch.object(grant_module, "_write_exclusive_durable", side_effect=writer):
            with self.assertRaises(ValidationError):
                reserve_create_attempt(self.state, active, grant)
        self.assertTrue(marker.is_file())
        with locked_run(self.state) as active, self.assertRaises(ValidationError):
            reserve_create_attempt(self.state, active, grant)

    def test_partial_marker_write_stays_spent(self):
        run, grant = self.saved_active_create()
        marker = _create_marker_path(self.state, run)
        import _nominated_grant as grant_module
        real_writer, real_write = grant_module._write_exclusive_durable, os.write
        writes = []

        def writer(path, value):
            def partial(fd, data):
                if writes:
                    raise OSError("fabricated marker write failure")
                writes.append(True)
                return real_write(fd, data[:5])
            with patch.object(os, "write", side_effect=partial):
                return real_writer(path, value)

        with locked_run(self.state) as active, \
             patch.object(grant_module, "_write_exclusive_durable", side_effect=writer):
            with self.assertRaises(ValidationError):
                reserve_create_attempt(self.state, active, grant)
        self.assertEqual(marker.stat().st_size, 5)
        with locked_run(self.state) as active, self.assertRaises(ValidationError):
            reserve_create_attempt(self.state, active, grant)

    def test_uncertain_child_start_cannot_dispatch_again_on_new_lock(self):
        run, grant = self.saved_active_create()
        binding = (self.state, run["active"]["id"], run["active"]["digest"])
        with patch.object(executor, "action_binding", return_value=binding), \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight"), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(executor.subprocess, "run", side_effect=OSError("fabricated")) as child:
            for attempt_number in range(2):
                with self.subTest(attempt=attempt_number), locked_run(self.state) as active:
                    with self.assertRaises(ValidationError) as failure:
                        executor._perform(self.checkout, active, "create", {})
                    self.assertNotIsInstance(failure.exception, PreDispatchRefused)
            child.assert_called_once()
        self.assertTrue(_create_marker_path(self.state, run).is_file())

    def test_runner_persists_uncertain_child_start_without_retry(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight"), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(executor.subprocess, "run", side_effect=OSError("fabricated")) as child:
            with self.assertRaises(runner.UncertainAction):
                runner.execute(self.state, self.checkout, approval, executor._perform)
            self.assertEqual(read_run(self.state)["history"][-1]["outcome"], "uncertain")
            with self.assertRaises(ValidationError):
                runner.execute(self.state, self.checkout, approval, executor._perform)
            child.assert_called_once()

    def test_real_runner_and_executor_stop_if_final_barrier_refuses(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight"), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(executor, "fresh_create_scope", side_effect=ValidationError("fabricated")), \
             patch.object(executor.subprocess, "run") as child:
            with self.assertRaises(ValidationError):
                runner.execute(self.state, self.checkout, approval, executor._perform)
        child.assert_not_called()
        persisted = read_run(self.state)
        self.assertEqual(persisted["status"], "BLOCKED")
        self.assertEqual(persisted["history"][-1]["outcome"], "refused")

    def test_changed_claim_after_preflight_refuses_before_mocked_child(self):
        run, context, approval = self.active_create()
        save_run(self.state, run)
        claim = self.state.with_name(f"validation-{run['id']}.claim")
        def preflight(*_args):
            self.write_private(claim, {"run_id": run["id"], "state": str(self.state),
                                       "grant_sha256": "0" * 64})
        with patch.object(runner, "_publish"), \
             patch.object(runner, "_scoped_reader", return_value=lambda *_: context), \
             patch.object(runner, "_require_no_git_hooks"), \
             patch.object(executor, "check_dispatch_parity"), \
             patch.object(executor, "bound_environment", return_value={}), \
             patch.object(executor, "preflight", side_effect=preflight), \
             patch.object(executor, "guard_git_boundary"), \
             patch.object(executor.subprocess, "run") as child:
            with self.assertRaises(ValidationError):
                runner.execute(self.state, self.checkout, approval, executor._perform)
        child.assert_not_called()
        self.assertEqual(read_run(self.state)["history"][-1]["outcome"], "refused")

    def test_real_run_lock_can_refuse_contention_without_waiting(self):
        self.scoped_run()
        lock_path = self.state.with_name(self.state.name + ".lock")
        with lock_path.open("w+") as contender:
            lock_path.chmod(0o600)
            fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValidationError, "validation run is active"):
                with locked_run(self.state, nonblocking=True):
                    self.fail("contended run lock must refuse")

    def test_platform_probe_inherited_run_lock_survives_parent_context_close(self):
        self.scoped_run()
        child = None
        code = ("import fcntl,sys; fd=int(sys.argv[1]); "
                "fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB); "
                "print('READY',flush=True); sys.stdin.read(1)")
        try:
            with locked_run(self.state, nonblocking=True, expose_lock=True) as (run, fd):
                self.assertEqual(run["id"], self.run["id"])
                child = subprocess.Popen([sys.executable, "-B", "-c", code, str(fd)],
                                         pass_fds=(fd,), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True)
                ready, _, _ = select.select([child.stdout], [], [], 10)
                self.assertTrue(ready)
                self.assertEqual(child.stdout.readline(), "READY\n")
            with self.state.with_name(self.state.name + ".lock").open("r+") as contender:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                child.communicate(input="x", timeout=10)
                self.assertEqual(child.returncode, 0)
                fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            if child is not None and child.poll() is None:
                child.kill()
                child.communicate(timeout=10)

    def test_platform_probe_duplicated_run_lock_is_not_one_use_authority(self):
        self.scoped_run()
        with locked_run(self.state, nonblocking=True, expose_lock=True) as (_, fd):
            duplicate = os.dup(fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(duplicate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(duplicate)

    def test_default_run_lock_keeps_original_yield_shape(self):
        self.scoped_run()
        with locked_run(self.state) as run:
            self.assertIsInstance(run, dict)
            self.assertEqual(run["id"], self.run["id"])


class ProtectedBindingProbe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.job = "001-old"
        self.run_id = "a" * 32
        self.binding = (str(self.root), self.job, 1, self.run_id)
        self.run = {"id": self.run_id, "issue": 1, "scenario": ORDINARY, "version": 2,
                    "scenarios": {ORDINARY: {"job": self.job}}}
        self.pins = patch("_validation_state.PROTECTED_JOB_BINDINGS", (self.binding,))
        self.pins.start()
        self.addCleanup(self.pins.stop)

    def function(self, filename, name, namespace):
        parsed = ast.parse((ROOT / "factory" / "bin" / filename).read_text())
        node = next(n for n in parsed.body if isinstance(n, ast.FunctionDef) and n.name == name)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                     "factory/bin/" + filename, "exec"), namespace)
        return namespace[name]

    def test_pinned_identity_refuses_independent_of_missing_or_invalid_marker(self):
        marker_path = self.root / "disposition.json"
        for marker_bytes in (None, b"{", b'{"approved": false}'):
            if marker_bytes is not None:
                marker_path.write_bytes(marker_bytes)
            for subject in ({"job_id": self.job}, {"issue": 1}, {"run_id": self.run_id}):
                with self.subTest(marker=marker_bytes is None, subject=list(subject)[0]):
                    with self.assertRaisesRegex(ValidationError, "separate reconciliation"):
                        require_unprotected_effect(self.root, **subject)
        require_unprotected_effect(self.root, job_id="002-new", issue=2, run_id="b" * 32)
        require_unprotected_effect(self.root / "different-checkout", job_id=self.job, issue=1)

    def test_invalid_or_missing_subject_and_invalid_pins_refuse(self):
        for subject in ({}, {"job_id": "../001-old"}, {"issue": True}, {"run_id": "invalid"}):
            with self.subTest(subject=bool(subject)), self.assertRaises(ValidationError):
                require_unprotected_effect(self.root, **subject)
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", ((str(self.root),),)):
            with self.assertRaises(ValidationError):
                require_unprotected_effect(self.root, job_id="002-new")

    def test_anchor_is_code_policy_not_a_missing_sidecar_inference(self):
        with self.assertRaises(ValidationError):
            require_unprotected_effect(self.root, job_id=self.job)
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", ()):
            require_unprotected_effect(self.root, job_id=self.job)

    def test_checkout_symlink_alias_cannot_bypass_binding(self):
        alias = self.root / "checkout-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValidationError):
            require_unprotected_effect(alias, job_id=self.job)

    def test_other_job_cannot_redirect_effects_to_pinned_worktree(self):
        old = self.root / ".worktrees" / self.job
        new = self.root / ".worktrees" / "002-new"
        with self.assertRaises(ValidationError):
            require_unprotected_worktree(self.root, "002-new", str(old))
        require_unprotected_worktree(self.root, "002-new", str(new))

    def test_job_effect_commands_and_old_issue_creation_stop_before_effects(self):
        resolve = Mock(side_effect=AssertionError("unexpected resolve"))
        ns = {"REPO": self.root, "Refused": capacity.Refused, "ValidationError": ValidationError,
              "ValueError": ValueError, "require_unprotected_effect": require_unprotected_effect,
              "require": capacity.capacity_namespace()["require"],
              "resolve": resolve, "die": lambda _: (_ for _ in ()).throw(capacity.Refused("blocked"))}
        main = self.function("job", "main", ns)
        commands = ("merge", "candidate", "runner-inputs", "runner-check", "inject-sandbox-failure",
                    "publish", "merge-nominated", "record-verified-merge", "park-check",
                    "retry", "feedback", "reject", "agents", "sync")
        two_args = {"runner-check", "inject-sandbox-failure", "publish", "merge-nominated",
                    "record-verified-merge", "agents"}
        for argv in (["advance", self.job, "spec"], ["sync", "1"],
                     *([command, self.job] + (["fake"] if command in two_args else [])
                       for command in commands)):
            with self.subTest(command=argv[0]), self.assertRaises(capacity.Refused):
                main(argv)
        resolve.assert_not_called()
        self.function("job", "cmd_create", ns)
        ns["worker_policy"] = Mock(side_effect=AssertionError("unexpected policy read"))
        with self.assertRaises(ValidationError):
            ns["cmd_create"](1, nominated=True)
        ns["worker_policy"].assert_not_called()

    def test_numeric_resolution_rechecks_pinned_job_identity(self):
        resolved = Mock(return_value={"id": self.job, "issue": 2})
        ns = {"REPO": self.root, "resolve": resolved,
              "require_unprotected_effect": require_unprotected_effect,
              "require_unprotected_worktree": require_unprotected_worktree}
        resolve_effect = self.function("job", "resolve_for_effect", ns)
        with self.assertRaises(ValidationError):
            resolve_effect("2")
        resolved.assert_called_once_with("2")
        resolved.return_value = {"id": "002-new", "issue": 2, "retry_of": self.job}
        with self.assertRaises(ValidationError):
            resolve_effect("002-new")
        resolved.return_value = {"id": "002-new", "issue": 2,
                                 "worktree": str(self.root / ".worktrees" / self.job)}
        with self.assertRaises(ValidationError):
            resolve_effect("002-new")

    def test_run_with_old_job_in_another_scenario_refuses(self):
        run = {"id": "b" * 32, "issue": 2, "scenario": "success",
               "scenarios": {"success": {"job": "002-new"},
                             "failing-check": {"job": self.job}}}
        with self.assertRaises(ValidationError):
            require_unprotected_run(self.root, run)

    def test_pinned_job_always_counts_and_missing_evidence_refuses(self):
        ns = capacity.capacity_namespace()
        ns["REPO"] = self.root
        job = {"id": self.job, "issue": 1, "pipeline": "nominated", "stage": "intake"}
        for stage in ("intake", "needs-human", "merged", "unknown"):
            ns["all_jobs"] = lambda stage=stage: [{**job, "stage": stage}]
            for subject in (None, "002-new", self.job):
                with self.subTest(stage=stage, subject=subject), self.assertRaises(capacity.Refused):
                    ns["require_slot"](subject)
        for jobs in ([], [{**job, "issue": 2}], [{**job, "pipeline": "other"}],
                     [{**job, "stage": None}]):
            ns["all_jobs"] = lambda jobs=jobs: jobs
            with self.subTest(records=len(jobs)), self.assertRaises(ValidationError):
                ns["require_slot"]("002-new")

    def test_queue_refuses_missing_pinned_job_before_remote_read(self):
        remote = Mock(side_effect=AssertionError("unexpected external read"))
        ns = {"REPO": self.root, "FACTORY": self.root / "factory",
              "JOBS": self.root / "factory" / "jobs", "acquire_creation_lock": Mock(),
              "holds": capacity.holds, "all_jobs": lambda: [],
              "protected_capacity_subjects": capacity.protected_capacity_subjects, "gh_json": remote}
        queue = self.function("job", "cmd_queue", ns)
        with self.assertRaises(ValidationError):
            queue()
        remote.assert_not_called()

    def test_retired_issue_does_not_take_a_queue_slot_or_become_runnable(self):
        ns = capacity.capacity_namespace()
        ns.update(REPO=self.root, FACTORY=self.root, JOBS=self.root / "jobs",
                  LABELS={"queue": "fabricated"},
                  gh_json=Mock(return_value=[{"number": 1, "title": "Retired"},
                                             {"number": 2, "title": "Eligible"}]))
        self.addCleanup(lambda: ns["_creation_lock"].close() if ns["_creation_lock"] else None)
        output = io.StringIO()
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", ((*self.binding, "retired"),)), \
                contextlib.redirect_stdout(output):
            ns["cmd_queue"]()
        self.assertEqual(output.getvalue(), "new\t2\t-\t-\tEligible\n")
        ns["gh_json"].assert_called_once()

    def test_retired_issue_lineage_and_admission_run_cannot_be_loaded_under_another_job(self):
        ns = capacity.capacity_namespace()
        ns.update(REPO=self.root, JOBS=self.root / "jobs")
        folder = ns["JOBS"] / "002-new"
        folder.mkdir(parents=True)
        record = folder / "job.json"
        job = {"id": folder.name, "issue": 2, "stage": "intake"}
        self.addCleanup(lambda: ns["_locks"][folder.name].close() if folder.name in ns["_locks"] else None)
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", ((*self.binding, "retired"),)):
            for conflict in ({"issue": 1}, {"retry_of": "001-alternate"},
                             {"admission": {"identity": {"run": self.run_id}}}):
                with self.subTest(field=next(iter(conflict))):
                    record.write_text(json.dumps({**job, **conflict}))
                    with self.assertRaisesRegex(ValidationError, "separate reconciliation"):
                        ns["load"](folder.name)
            record.write_text(json.dumps(job))
            self.assertEqual(ns["load"](folder.name), job)

    def test_retired_only_policy_denies_subjects_and_planned_target_before_run_lock(self):
        pending = {"id": "b" * 32, "issue": 2, "scenario": ORDINARY, "version": 3,
                   "scenarios": {ORDINARY: {"job": None}}}
        invoke = Mock(side_effect=AssertionError("unexpected action"))
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", ((*self.binding, "retired"),)), \
                patch.object(runner, "read_run") as read, \
                patch.object(runner, "locked_run", side_effect=AssertionError("unexpected run lock")) as lock:
            require_unprotected_run(self.root, {**pending, "grant": {"target_job": "002-new"}})
            for subject in ({"issue": 1}, {"run_id": self.run_id}, {"job_id": "0001-other"}):
                with self.subTest(subject=subject), self.assertRaisesRegex(ValidationError, "separate reconciliation"):
                    require_unprotected_effect(self.root, **subject)
            with self.assertRaisesRegex(ValidationError, "worktree subject changed"):
                require_unprotected_worktree(self.root, "002-new", str(self.root / ".worktrees" / self.job))
            for target in (self.job, "0001-other"):
                read.return_value = {**pending, "grant": {"target_job": target}}
                for entry, args in ((runner.prepare, ()), (runner.drive, (invoke,)),
                                    (runner.execute, ({}, invoke))):
                    with self.subTest(target=target, entry=entry.__name__), \
                            self.assertRaisesRegex(ValidationError, "separate reconciliation"):
                        entry(self.root / "state", self.root, *args)
            lock.assert_not_called()
            invoke.assert_not_called()

    def test_retirement_cannot_replace_or_conflict_with_a_held_pin(self):
        other = (str(self.root), "002-retired", 2, "b" * 32, "retired")
        ns = capacity.capacity_namespace()
        ns.update(REPO=self.root, JOBS=self.root / "jobs", all_jobs=lambda: [])
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", (self.binding, other)):
            self.assertEqual(retired_job_numbers(self.root), {2})
            self.assertEqual(retired_job_numbers(self.root / "other-checkout"), set())
            with self.assertRaisesRegex(ValidationError, "capacity evidence"):
                ns["require_slot"](None)
            ns["all_jobs"] = lambda: [{"id": self.job, "issue": 1, "pipeline": "nominated", "stage": "merged"}]
            with self.assertRaisesRegex(capacity.Refused, "concurrency 1 reached"):
                ns["require_slot"](None)
        for conflict in ((*self.binding, "retired"), (str(self.root), "0001-other", 2, "b" * 32, "retired"),
                         (str(self.root), "002-other", 1, "b" * 32, "retired"),
                         (str(self.root), "002-other", 2, self.run_id, "retired")):
            with self.subTest(conflict=conflict), self.assertRaisesRegex(ValidationError, "bindings conflict"):
                with patch("_validation_state.PROTECTED_JOB_BINDINGS", (self.binding, conflict)):
                    retired_job_numbers(self.root)
        with patch("_validation_state.PROTECTED_JOB_BINDINGS", ((*self.binding, "unknown"),)), \
                self.assertRaisesRegex(ValidationError, "binding is invalid"):
            retired_job_numbers(self.root)

    def test_route_and_gate_refuse_before_child_or_checks(self):
        fake_child, fake_checks = Mock(), Mock()
        def refuse(_):
            raise capacity.Refused("blocked")
        route_ns = {"FACTORY": self.root / "factory", "ValidationError": ValidationError,
                    "require_unprotected_effect": require_unprotected_effect,
                    "die": refuse, "subprocess": types.SimpleNamespace(run=fake_child)}
        route_main = self.function("route", "main", route_ns)
        with self.assertRaises(capacity.Refused):
            route_main([self.job])
        fake_child.assert_not_called()
        gate_ns = {"REPO": self.root, "FACTORY": self.root / "factory",
                   "ValidationError": ValidationError, "require_unprotected_effect": require_unprotected_effect,
                   "require_unprotected_worktree": require_unprotected_worktree,
                   "die": refuse, "run_checks": fake_checks}
        gate = self.function("gate", "gate", gate_ns)
        with self.assertRaises(capacity.Refused):
            gate(self.job, False)
        folder = self.root / "factory" / "jobs" / "002-new"
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps(
            {"id": "002-new", "issue": 2, "retry_of": self.job}))
        gate_ns["json"] = json
        with self.assertRaises(capacity.Refused):
            gate("002-new", False)
        (folder / "job.json").write_text(json.dumps(
            {"id": "002-new", "issue": 2, "worktree": str(self.root / ".worktrees" / self.job)}))
        with self.assertRaises(capacity.Refused):
            gate("002-new", False)
        fake_checks.assert_not_called()

    def test_dispatch_refuses_before_config_or_launcher(self):
        config, launcher = Mock(), Mock()
        ns = {"argparse": argparse, "Path": Path, "sys": sys, "REPO": self.root,
              "FACTORY": self.root / "factory", "load_config": config,
              "ValidationError": ValidationError, "Blocked": capacity.Refused,
              "require_unprotected_effect": require_unprotected_effect,
              "subprocess": types.SimpleNamespace(run=launcher)}
        main = self.function("dispatch", "main", ns)
        with patch.object(sys, "argv", ["dispatch", self.job, "intake"]):
            with self.assertRaises(SystemExit):
                main()
        config.assert_not_called()
        launcher.assert_not_called()

    def test_runner_and_executor_entry_points_refuse_before_action(self):
        invoke = Mock(side_effect=AssertionError("unexpected action"))
        with patch.object(runner, "read_run", return_value=self.run), \
             patch.object(runner, "locked_run", return_value=contextlib.nullcontext(self.run)) as lock, \
             patch.object(runner, "_check_path"):
            for name in ("prepare", "execute", "drive"):
                with self.subTest(entry=name), self.assertRaises(ValidationError):
                    if name == "prepare":
                        runner.prepare(self.root / "state", self.root)
                    elif name == "execute":
                        runner.execute(self.root / "state", self.root, {}, invoke)
                    else:
                        runner.drive(self.root / "state", self.root, invoke)
            lock.assert_not_called()
        with self.assertRaises(ValidationError):
            executor.perform(self.root, self.run, "intake", {})
        with self.assertRaises(ValidationError):
            factory_operation(self.root, self.run, "intake", {}, invoke=invoke)
        invoke.assert_not_called()

    def test_remote_evidence_entry_points_refuse_before_reads(self):
        invoke = Mock(side_effect=AssertionError("unexpected external read"))
        with self.assertRaises(ValidationError):
            remote.remote_snapshot(self.root, self.run, {"id": self.job, "issue": 1}, invoke)
        with self.assertRaises(ValidationError):
            remote.sample_pending_check(self.root, self.run, 1)
        for verify in (remote.verify_failure, remote.verify_success, remote.verify_ordinary):
            with self.subTest(verify=verify.__name__), self.assertRaises(ValidationError):
                verify(self.root, self.run, invoke)
        with self.assertRaises(ValidationError):
            remote.read_interrupted_merge(self.root, {}, invoke)
        other_run = {"id": "b" * 32, "issue": 2, "scenario": "success",
                     "scenarios": {"success": {"job": "002-new"}}}
        with self.assertRaises(ValidationError):
            remote.remote_snapshot(self.root, other_run, {"id": self.job, "issue": 1}, invoke)
        invoke.assert_not_called()

    def test_runner_rechecks_subject_after_acquiring_lock(self):
        other = {"id": "b" * 32, "issue": 2, "scenario": ORDINARY, "version": 2,
                 "scenarios": {ORDINARY: {"job": "002-new"}}}
        invoke = Mock(side_effect=AssertionError("unexpected action"))
        with patch.object(runner, "read_run", return_value=other), \
             patch.object(runner, "locked_run", return_value=contextlib.nullcontext(self.run)) as lock, \
             patch.object(runner, "_check_path"):
            with self.assertRaises(ValidationError):
                runner.execute(self.root / "state", self.root, {}, invoke)
        lock.assert_called_once()
        invoke.assert_not_called()


class DirectReaderProbe(unittest.TestCase):
    def test_route_default_behavior_is_unchanged_without_bindings(self):
        parsed = ast.parse((ROOT / "factory" / "bin" / "route").read_text())
        main = next(n for n in parsed.body
                    if isinstance(n, ast.FunctionDef) and n.name == "main")
        with tempfile.TemporaryDirectory() as directory:
            factory = Path(directory)
            folder = factory / "jobs" / "001-old"
            folder.mkdir(parents=True)
            (folder / "job.json").write_text(json.dumps(
                {"id": "001-old", "issue": 1, "stage": "intake"}))
            fake_run = Mock(return_value=types.SimpleNamespace(returncode=0, stderr=""))
            namespace = {
                "FACTORY": factory, "json": json, "os": os, "LOCK_FD": "_OFFLINE_MISSING_LOCK",
                "subprocess": types.SimpleNamespace(run=fake_run),
                "routed_agents": lambda _job: {"reviewers": {}},
                "ValidationError": ValidationError,
                "require_unprotected_effect": require_unprotected_effect,
                "die": lambda _msg: (_ for _ in ()).throw(AssertionError("unexpected refusal")),
            }
            exec(compile(ast.fix_missing_locations(ast.Module(body=[main], type_ignores=[])),
                         "factory/bin/route", "exec"), namespace)
            with contextlib.redirect_stdout(io.StringIO()):
                namespace["main"](["001-old"])
            self.assertEqual([call.args[0][1] for call in fake_run.call_args_list],
                             ["sync", "agents"])


if __name__ == "__main__":
    unittest.main()
