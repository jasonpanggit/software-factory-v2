import base64
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import MagicMock, Mock, patch

import collector as c

p, gh = c.p, c.gh
NOW = 1798089600
TOKEN = "github_pat_FABRICATED_NOT_A_CREDENTIAL"
OLD = "3367afdbbf91e638efe983616377c60477cc6612"
NEW = "4804f74bd089c942c2bb4eeb116c16cc3398bf0a"
WORKFLOW = "a1e5ef79bbf56e1ded3e230b67dcb4561ca95998"
SCRIPT = "f03fc12c17cd7a449996ed78c73a4e17ce22d383"
BASE_TREE = "7e4ed46b8c04ec95b385e8af89c36e5fbe45ad85"
CANDIDATE_TREE = "bc8b7f45ed151aaf4611d1d43e60cd787ca6def9"
HEAD = "deaaa742fe915abc010e0425560506eab40fa7fa"


def manufacture(root):
    person = {"name": "Example", "email": "proof@example.invalid", "date": "2026-12-24T05:20:00Z"}
    return {"attempt": "1" * 32, "repository": gh.REPO, "repo_id": 41, "publisher_id": 51,
            "base": "a" * 40, "base_tree": BASE_TREE, "workflow": WORKFLOW, "path": "README.md",
            "old_blob": OLD, "new_blob": NEW, "content": "cmVwbGFjZW1lbnQK",
            "dependencies": {gh.WORKFLOW: WORKFLOW, "fixture/check.sh": SCRIPT},
            "tree": CANDIDATE_TREE, "head": HEAD, "author": person, "committer": person.copy(),
            "expires": NOW + 600, "read_budget": 16, "journal_dir": str(root / "state"),
            "projection_dir": str(root / "projection")}


def tree(candidate):
    # Git hash-object supplied the identifiers independently of the implementation.
    entries = (
        (".github", "040000", "tree", "d85bad369a16041ab3980c94b063a3d6cb451a02"),
        (".github/workflows", "040000", "tree", "bdc0e6d121972f21f78b8edaafa694b7c1359a98"),
        (gh.WORKFLOW, "100644", "blob", WORKFLOW),
        ("README.md", "100644", "blob", NEW if candidate else OLD),
        ("fixture", "040000", "tree", "27983c4c80246f457fa9ba5925e3a47aa4509702"),
        ("fixture/check.sh", "100644", "blob", SCRIPT),
    )
    return {"sha": CANDIDATE_TREE if candidate else BASE_TREE, "truncated": False,
            "tree": [dict(zip(("path", "mode", "type", "sha"), row)) for row in entries]}


def ref(branch, sha):
    return {"ref": f"refs/heads/{branch}", "object": {"type": "commit", "sha": sha}}


class Peer:
    def __init__(self, m):
        self.m, self.branch = m, p.branch_for(m)
        self.sent, self.created = [], []
        self.interrupt = None
        self.on_write = None
        self.overrides = {}
        self.link = {
            "number": 2, "base": {"ref": "main", "repo": {"id": 41}, "sha": m["base"]},
            "head": {"ref": self.branch, "repo": {"id": 41}, "sha": HEAD},
        }
        self.pr = {**self.link, "user": {"id": 51}, "draft": True, "state": "open",
                   "title": "Phase 06 publisher calibration",
                   "body": f"Disposable calibration attempt {m['attempt']}. Do not merge."}
        self.run = {"id": 61, "workflow_id": 462161995, "path": ".github/workflows/factory-check.yml",
                    "head_branch": self.branch, "head_sha": HEAD, "head_repository": {"id": 41},
                    "event": "pull_request", "run_attempt": 1, "check_suite_id": 62,
                    "status": "completed", "conclusion": "success", "pull_requests": [self.link]}
        self.job = {"id": 63, "run_id": 61, "head_sha": HEAD, "name": "factory-required-check",
                    "status": "completed", "conclusion": "success", "check_run_url": c.CHECK_URL + "64"}
        self.check = {"id": 64, "head_sha": HEAD, "name": "factory-required-check",
                      "app": {"id": 15368}, "check_suite": {"id": 62},
                      "status": "completed", "conclusion": "success"}

    def _payload(self, op, arg):
        if (op, arg) in self.overrides:
            return self.overrides[(op, arg)]
        if op == "repo":
            return {"id": 41}
        if op == "base":
            return ref("main", self.m["base"])
        if op == "commit":
            if arg == self.m["base"]:
                return {"sha": arg, "tree": {"sha": BASE_TREE}}
            if "new_commit" not in self.created:
                return None
            return {"sha": HEAD, "tree": {"sha": CANDIDATE_TREE}, "parents": [{"sha": self.m["base"]}],
                    "author": self.m["author"], "committer": self.m["committer"],
                    "message": "Phase 06 publisher calibration",
                    "verification": {"verified": False, "reason": "unsigned"}}
        if op == "tree":
            if arg == CANDIDATE_TREE and "new_tree" not in self.created:
                return None
            return tree(arg == CANDIDATE_TREE)
        if op == "blob":
            if "new_blob" not in self.created:
                return None
            return {"sha": NEW, "content": "cmVwbGFjZW1lbnQK\n", "encoding": "base64"}
        if op == "ref":
            return ref(self.branch, HEAD) if "new_ref" in self.created else None
        if op == "drafts":
            return [self.pr] if "new_draft" in self.created else []
        if op == "identity":
            return {"id": 51}
        if op == "runs":
            return {"total_count": 2, "workflow_runs": [{**self.run, "event": "push"}, self.run]}
        if op == "jobs":
            return {"total_count": 1, "jobs": [self.job]}
        if op == "check":
            return self.check
        if op == "pr":
            return self.pr
        raise AssertionError(op)

    def exchange(self, op, arg, body, token, seconds):
        self.sent.append((op, arg, token is not None))
        if op in gh.WRITES:
            if self.on_write is not None:
                self.on_write(op)
            if self.interrupt != (op, "before"):
                self.created.append(op)
            if self.interrupt in ((op, "before"), (op, "after")):
                raise gh.Refused("PROVIDER_UNAVAILABLE")
            return {}
        return copy.deepcopy(self._payload(op, arg))

    def reader(self):
        return gh.Client(exchange=self.exchange)

    def writer(self):
        return gh.Client(token=TOKEN, exchange=self.exchange)


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.m = manufacture(self.root)
        self.io, self.digest_fn = p.v1_helpers()
        self.digest = self.digest_fn(self.m)
        self.provider = Peer(self.m)
        self.projection = p.projection_path(self.m)
        self.projection.parent.mkdir()
        os.chmod(self.projection.parent, 0o750)
        self.state = Path(self.m["journal_dir"])
        self.state.mkdir(mode=0o700)

    def journal(self):
        return p.lock_journal(self.io, self.state, self.projection, self.digest)

    def prepare(self, journal):
        journal.sync(p.staging_state(self.m, self.digest, NOW), genesis=True, project=True)

    def attempt(self, journal):
        state = journal.read()
        p.validate_state(state, self.m, self.digest)
        return p.Attempt(self.m, state, journal, self.provider.reader(), clock=lambda: NOW)

    def handoff(self, *, manifest=None, attempt=None, digest=None, clock=lambda: NOW):
        return p.confirm_draft_handoff(self.m if manifest is None else manifest,
                                       self.m["attempt"] if attempt is None else attempt,
                                       self.digest if digest is None else digest,
                                       self.io, self.digest_fn, clock=clock)

    def admission_dir(self):
        workspace = tempfile.TemporaryDirectory(dir=p.HERE, prefix=".test-admission-")
        self.addCleanup(workspace.cleanup)
        return Path(workspace.name)

    def publish_once(self, slot, *, manifest=None, provider=None, clock=lambda: NOW):
        m = self.m if manifest is None else manifest
        peer = self.provider if provider is None else provider
        return p._publish_once(m, self.digest_fn(m), self.io, self.digest_fn, peer.reader(), peer.writer,
                               admission_dir=slot, clock=clock)

    def test_verified_git_objects_and_candidate_refusals(self):
        p.validate_manifest(self.m, self.digest, self.digest_fn, NOW)
        parsed = p.parse_tree(tree(False), BASE_TREE)
        expected = p.check_base_tree(parsed, self.m)
        self.assertEqual(p.parse_tree(tree(True), CANDIDATE_TREE), expected)
        for field, value in (("path", "FiXtUrE/check.sh"), ("path", ".gitattributes"), ("old_blob", "b" * 40),
                             ("workflow", "c" * 40), ("head", "d" * 40), ("read_budget", 14),
                             ("expires", NOW)):
            with self.subTest(field=field), self.assertRaises(gh.Refused):
                altered = {**self.m, field: value}
                p.validate_manifest(altered, self.digest_fn(altered), self.digest_fn, NOW)
                p.check_base_tree(parsed, altered)
        canonical = {**self.m, "content": "eB==", "new_blob": p.git_id("blob", b"x")}
        with self.assertRaisesRegex(gh.Refused, "BLOB_MISMATCH"):
            p.validate_manifest(canonical, self.digest_fn(canonical), self.digest_fn, NOW)
        for mode in ("120000", "160000", "100755"):
            with self.subTest(mode=mode), self.assertRaisesRegex(gh.Refused, "CANDIDATE_REFUSED"):
                p.check_base_tree({**parsed, "README.md": (mode, OLD)}, self.m)
        bad = tree(False)
        bad["tree"][0]["sha"] = "f" * 40
        for payload in (None, {**tree(False), "truncated": True}, bad):
            with self.assertRaisesRegex(gh.Refused, "TREE_UNCONFIRMED"):
                p.parse_tree(payload, BASE_TREE)

    def test_publish_writes_only_persisted_stages_and_confirms_publicly(self):
        with self.journal() as journal:
            self.prepare(journal)

            def started(op):
                durable = journal.read()
                self.assertEqual(durable["records"][-1], {"effect": op[4:], "state": "STARTED"})
                self.assertTrue(all(record["state"] == "CONFIRMED" for record in durable["records"][:-1]))

            self.provider.on_write = started
            attempt = self.attempt(journal)
            self.assertEqual(attempt.publish(self.provider.writer), "DRAFT_CONFIRMED")
            state = journal.read()
            self.assertEqual((state["status"], state["writes"], state["pr"]), ("DONE", 5, 2))
            self.assertEqual(state["reads"], p.MIN_PUBLISH_READS)
            self.assertEqual([op for op, _, auth in self.provider.sent if auth],
                             ["identity", "new_blob", "new_tree", "new_commit", "new_ref", "new_draft"])
            self.assertEqual(self.projection.stat().st_mode & 0o777, 0o640)
            self.assertNotIn(TOKEN, (self.state / "journal.json").read_text() + self.projection.read_text())
            start = self.provider.sent[:]
            with self.assertRaisesRegex(gh.Refused, "ATTEMPT_ALREADY_USED"):
                self.attempt(journal).publish(self.provider.writer)
            self.assertEqual(self.provider.sent, start)

    def test_prerequisite_refusal_does_not_open_credential(self):
        self.provider.overrides[("tree", BASE_TREE)] = {**tree(False), "truncated": True}
        open_writer = Mock(side_effect=AssertionError("credential should not open"))
        with self.journal() as journal:
            self.prepare(journal)
            with self.assertRaisesRegex(gh.Refused, "TREE_UNCONFIRMED"):
                self.attempt(journal).publish(open_writer)
            self.assertEqual(journal.read()["status"], "HELD")
            open_writer.assert_not_called()

    def test_no_replay_after_each_ambiguous_write(self):
        with self.journal() as journal:
            self.prepare(journal)
            for index, stage in enumerate(p.STAGES):
                for position in ("before", "after"):
                    with self.subTest(stage=stage, position=position):
                        # Reset only the fabricated journal between distinct trials.
                        journal.sync(p.staging_state(self.m, self.digest, NOW))
                        self.provider = Peer(self.m)
                        self.provider.interrupt = ("new_" + stage, position)
                        with self.assertRaisesRegex(gh.Refused, "EFFECT_UNKNOWN"):
                            self.attempt(journal).publish(self.provider.writer)
                        self.assertEqual(journal.read()["writes"], index + 1)
                        sent = self.provider.sent[:]
                        with self.assertRaisesRegex(gh.Refused, "ATTEMPT_ALREADY_USED"):
                            self.attempt(journal).publish(self.provider.writer)
                        self.assertEqual(self.provider.sent, sent)
                        if position == "before":
                            with self.assertRaisesRegex(gh.Refused, "EFFECT_UNKNOWN"):
                                self.attempt(journal).reconcile()
                        else:
                            self.assertEqual(self.attempt(journal).reconcile(), "POSITIVE_STATE_OBSERVED_NO_REPLAY")
                        self.assertTrue(all(not auth and op not in gh.WRITES
                                            for op, _, auth in self.provider.sent[len(sent):]))
                        with self.assertRaisesRegex(gh.Refused, "RECONCILE_REFUSED"):
                            self.attempt(journal).reconcile()

    def test_interrupted_genesis_and_copied_manifest_refuse(self):
        with self.journal() as journal:
            self.prepare(journal)
            (self.state / "journal.json").unlink()
            with self.assertRaisesRegex(gh.Refused, "JOURNAL_WRITE_UNCONFIRMED"):
                self.prepare(journal)
            with self.assertRaisesRegex(gh.Refused, "JOURNAL_INVALID"):
                journal.read()
        with self.assertRaisesRegex(gh.Refused, "APPROVAL_MISMATCH"):
            p.validate_manifest({**self.m, "journal_dir": str(self.root / "alternate")},
                                self.digest, self.digest_fn, NOW)

    def test_handoff_reads_only_the_reserved_completed_journal(self):
        with self.journal() as journal:
            self.prepare(journal)
            self.attempt(journal).publish(self.provider.writer)
        files = (*self.state.iterdir(), self.projection)
        before = [(path.read_bytes(), path.stat().st_mtime_ns) for path in files]
        sent = self.provider.sent[:]
        with self.journal(), self.assertRaises(p.HandoffUnconfirmed):
            self.handoff()
        self.assertEqual(self.handoff(), (self.m["attempt"], self.digest, self.m["repo_id"],
                                          self.m["base"], HEAD, 2))
        substitute = {**self.m, "expires": self.m["expires"] + 1}
        for kwargs in ({"attempt": "2" * 32},
                       {"manifest": substitute},
                       {"manifest": substitute, "digest": self.digest_fn(substitute)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(p.HandoffUnconfirmed):
                self.handoff(**kwargs)
        self.assertEqual(self.provider.sent, sent)
        self.assertEqual(set(self.state.iterdir()), set(files) - {self.projection})
        self.assertEqual([(path.read_bytes(), path.stat().st_mtime_ns) for path in files], before)

    def test_handoff_refuses_missing_or_presentation_only_journal(self):
        with self.assertRaisesRegex(p.HandoffUnconfirmed, "^HANDOFF_UNCONFIRMED$") as refusal:
            self.handoff()
        self.assertIsInstance(refusal.exception, ValueError)
        self.assertFalse((self.state / ".lock").exists())
        with self.journal() as journal:
            self.prepare(journal)
            self.attempt(journal).publish(self.provider.writer)
        (self.state / "journal.json").unlink()
        with self.assertRaises(p.HandoffUnconfirmed):
            self.handoff()
        with self.journal() as journal:
            journal.sync(gh.decode(self.projection.read_bytes()))
        with self.assertRaises(p.HandoffUnconfirmed):
            self.handoff()

    def test_handoff_refuses_held_and_reconciled_drafts(self):
        self.provider.interrupt = ("new_draft", "after")
        with self.journal() as journal:
            self.prepare(journal)
            with self.assertRaisesRegex(gh.Refused, "EFFECT_UNKNOWN"):
                self.attempt(journal).publish(self.provider.writer)
        with self.assertRaises(p.HandoffUnconfirmed):
            self.handoff()
        with self.journal() as journal:
            self.assertEqual(self.attempt(journal).reconcile(), "POSITIVE_STATE_OBSERVED_NO_REPLAY")
            self.assertEqual(journal.read()["pr"], 2)
        with self.assertRaises(p.HandoffUnconfirmed):
            self.handoff()

    def test_handoff_refuses_expiry_and_invalid_draft_id(self):
        with self.journal() as journal:
            self.prepare(journal)
            self.attempt(journal).publish(self.provider.writer)
        for clock in (lambda: self.m["expires"], Mock(side_effect=(NOW, self.m["expires"]))):
            with self.assertRaises(p.HandoffUnconfirmed):
                self.handoff(clock=clock)
        with self.journal() as journal:
            state = journal.read()
        for draft_id in (None, True, "2"):
            with self.subTest(draft_id=draft_id):
                with self.journal() as journal:
                    journal.sync({**state, "pr": draft_id})
                with self.assertRaises(p.HandoffUnconfirmed):
                    self.handoff()

    def test_admission_claim_precedes_every_request_and_confirms_exact_draft(self):
        with self.journal() as journal:
            self.prepare(journal)
        slot = self.admission_dir()
        claim = {"attempt": self.m["attempt"], "manifest": self.digest, "repo_id": self.m["repo_id"],
                 "base": self.m["base"], "head": HEAD}
        exchange = self.provider.exchange

        def after_claim(*args):
            self.assertEqual(gh.decode((slot / "started.json").read_bytes()), claim)
            self.assertEqual((slot / "started.json").stat().st_mode & 0o777, 0o600)
            self.assertFalse((slot / "confirmed.json").exists())
            return exchange(*args)

        self.provider.exchange = after_claim
        self.assertEqual(self.publish_once(slot), (*claim.values(), 2))
        self.assertEqual(gh.decode((slot / "confirmed.json").read_bytes()),
                         {"claim": self.digest_fn(claim), "pr": 2})
        self.assertEqual(len(self.provider.created), 5)

    def test_different_attempts_contend_for_one_admission(self):
        slot = self.admission_dir()
        with self.journal() as journal:
            self.prepare(journal)
        second_dir = self.root / "second"
        second_dir.mkdir(mode=0o700)
        second = {**self.m, "attempt": "2" * 32, "journal_dir": str(second_dir)}
        digest = self.digest_fn(second)
        with p.lock_journal(self.io, second_dir, self.projection, digest) as journal:
            journal.sync(p.staging_state(second, digest, NOW), genesis=True)
        contenders = [(self.m, self.provider), (second, Peer(second))]
        simultaneous = Barrier(2, timeout=2)
        write = self.io.write_private

        def race(directory, name, value, *, replace=True):
            if name == "started.json":
                simultaneous.wait()
            return write(directory, name, value, replace=replace)

        def publish(m, peer):
            try:
                return self.publish_once(slot, manifest=m, provider=peer)
            except gh.Refused as exc:
                return str(exc)

        with patch.object(self.io, "write_private", side_effect=race), ThreadPoolExecutor(2) as pool:
            first, other = (pool.submit(publish, *contender) for contender in contenders)
            outcomes = [result.result(timeout=5) for result in (first, other)]
        self.assertEqual(outcomes.count("ADMISSION_SPENT"), 1)
        winner = outcomes.index("ADMISSION_SPENT") ^ 1
        m, peer = contenders[winner]
        self.assertEqual(outcomes[winner], (m["attempt"], self.digest_fn(m), m["repo_id"],
                                           m["base"], HEAD, 2))
        self.assertEqual(len(peer.created), 5)
        self.assertEqual(contenders[winner ^ 1][1].sent, [])
        self.assertEqual(gh.decode((slot / "started.json").read_bytes())["attempt"], m["attempt"])

    def test_admission_uncertain_write_leaves_no_retry_path(self):
        with self.journal() as journal:
            self.prepare(journal)
        write = self.io.write_private
        for record, sent_count in (("started.json", 0), ("confirmed.json", p.MIN_PUBLISH_READS + 5)):
            with self.subTest(record=record):
                slot = self.admission_dir()

                def fail_after_link(directory, name, value, *, replace=True):
                    write(directory, name, value, replace=replace)
                    if name == record:
                        raise OSError("simulated unconfirmed write")

                with patch.object(self.io, "write_private", side_effect=fail_after_link):
                    with self.assertRaisesRegex(gh.Refused, "^ADMISSION_WRITE_UNCONFIRMED$"):
                        self.publish_once(slot)
                claimed = (slot / "started.json").read_bytes()
                self.assertEqual(len(self.provider.sent), sent_count)
                with self.assertRaisesRegex(gh.Refused, "^ADMISSION_SPENT$"):
                    self.publish_once(slot)
                self.assertEqual(len(self.provider.sent), sent_count)
                self.assertEqual((slot / "started.json").read_bytes(), claimed)

    def test_admission_hold_survives_interruption_and_reconciliation(self):
        with self.journal() as journal:
            self.prepare(journal)
        slot = self.admission_dir()

        def interrupt(operation):
            if operation == "new_draft":
                self.provider.created.append(operation)
                raise SystemExit(3)

        self.provider.on_write = interrupt
        with self.assertRaises(SystemExit):
            self.publish_once(slot)
        self.assertFalse((slot / "confirmed.json").exists())
        with self.journal() as journal:
            self.assertEqual(self.attempt(journal).reconcile(), "POSITIVE_STATE_OBSERVED_NO_REPLAY")
        sent = self.provider.sent[:]
        with self.assertRaisesRegex(gh.Refused, "^ADMISSION_SPENT$"):
            self.publish_once(slot)
        self.assertEqual(self.provider.sent, sent)
        self.assertFalse((slot / "confirmed.json").exists())

    def test_admission_never_confirms_an_expired_done_journal(self):
        with self.journal() as journal:
            self.prepare(journal)
        slot = self.admission_dir()
        clock = Mock(return_value=NOW)
        write = self.io.write_private

        def expire_after_done(directory, name, value, *, replace=True):
            write(directory, name, value, replace=replace)
            if name == "journal.json" and gh.decode(value)["status"] == "DONE":
                clock.return_value = self.m["expires"]

        with patch.object(self.io, "write_private", side_effect=expire_after_done):
            with self.assertRaisesRegex(gh.Refused, "^HANDOFF_UNCONFIRMED$"):
                self.publish_once(slot, clock=clock)
        self.assertEqual(len(self.provider.created), 5)
        self.assertEqual({item.name for item in slot.iterdir()}, {"started.json"})

    def test_unsafe_or_missing_admission_directory_never_dispatches(self):
        with self.journal() as journal:
            self.prepare(journal)
        root = self.admission_dir()
        slot = root / "slot"
        slot.mkdir(mode=0o700)
        alias = root / "alias"
        alias.symlink_to(slot, target_is_directory=True)
        for path, manifest in ((root / "missing", self.m), (alias, self.m),
                               (slot, {**self.m, "projection_dir": str(root)})):
            with self.subTest(path=path.name), self.assertRaisesRegex(gh.Refused, "^ADMISSION_UNAVAILABLE$"):
                self.publish_once(path, manifest=manifest)
        slot.chmod(0o750)
        with self.assertRaisesRegex(gh.Refused, "^ADMISSION_UNAVAILABLE$"):
            self.publish_once(slot)
        slot.chmod(0o700)
        root.chmod(0o770)
        with self.assertRaisesRegex(gh.Refused, "^ADMISSION_UNAVAILABLE$"):
            self.publish_once(slot)
        self.assertEqual(self.provider.sent, [])
        self.assertEqual(list(slot.iterdir()), [])
        self.assertFalse((root / "missing").exists())

    def test_attachment_is_not_execution_evidence(self):
        self.provider.created = ["new_tree", "new_commit", "new_ref", "new_draft"]
        proof = c.Observer(self.provider.reader(), self.m, lambda: NOW).status()
        self.assertEqual(proof["attachment"], "ATTACHMENT_CONFIRMED")
        self.assertEqual(proof["execution"], "EXECUTION_UNVERIFIED")
        self.assertEqual(proof["evidence"], {"pr": 2, "head": HEAD, "run": 61, "job": 63, "check": 64})
        self.assertTrue(all(not auth for _, _, auth in self.provider.sent))

    def test_incomplete_manual_stale_and_non_pr_results_refuse(self):
        for changes in (
            {"status": "action_required"}, {"status": "queued"}, {"event": "push"}, {"run_attempt": 2},
            {"head_sha": "a" * 40}, {"conclusion": "neutral"}, {"conclusion": "skipped"},
            {"pull_requests": []}, {"path": ".github/workflows/wrong.yml"},
        ):
            with self.subTest(changes=changes):
                peer = Peer(self.m)
                peer.created = ["new_tree", "new_commit", "new_ref", "new_draft"]
                peer.run.update(changes)
                proof = c.Observer(peer.reader(), self.m, lambda: NOW).status()
                self.assertEqual(proof["attachment"], "UNAVAILABLE")
        for values in ({"total_count": 31, "workflow_runs": [self.provider.run]},
                       {"total_count": 1, "workflow_runs": [self.provider.run]}):
            with self.subTest(count=values["total_count"]):
                self.provider.created = ["new_tree", "new_commit", "new_ref", "new_draft"]
                self.provider.overrides[("runs", HEAD)] = values
                self.provider.job["check_run_url"] = "https://example.invalid/64"
                self.assertEqual(c.Observer(self.provider.reader(), self.m, lambda: NOW).status()["attachment"],
                                 "UNAVAILABLE")

    def test_identity_base_and_existing_resources_stop_before_writes(self):
        for op, arg, payload, reason in (
            ("identity", None, {"id": 52}, "IDENTITY_MISMATCH"),
            ("base", None, ref("main", "b" * 40), "BASE_DRIFT"),
            ("ref", self.provider.branch, ref(self.provider.branch, HEAD), "REF_ALREADY_PRESENT"),
            ("drafts", self.provider.branch, [self.provider.pr], "PR_ALREADY_PRESENT"),
        ):
            with self.subTest(reason=reason), self.journal() as journal:
                journal.sync(p.staging_state(self.m, self.digest, NOW), genesis=not (self.state / "claim").exists())
                peer = Peer(self.m)
                peer.overrides[(op, arg)] = payload
                self.provider = peer
                open_writer = Mock(side_effect=peer.writer)
                with self.assertRaisesRegex(gh.Refused, reason):
                    self.attempt(journal).publish(open_writer)
                self.assertEqual(open_writer.call_count, int(op == "identity"))
                self.assertEqual(peer.created, [])
                self.assertEqual(journal.read()["writes"], 0)

    def test_base_drift_stops_ref_or_draft_without_another_write(self):
        for prior, count in (("new_commit", 3), ("new_ref", 4)):
            with self.subTest(prior=prior), self.journal() as journal:
                journal.sync(p.staging_state(self.m, self.digest, NOW), genesis=not (self.state / "claim").exists())
                peer = Peer(self.m)

                def change_base(op):
                    if op == prior:
                        peer.overrides[("base", None)] = ref("main", "b" * 40)

                peer.on_write = change_base
                self.provider = peer
                with self.assertRaisesRegex(gh.Refused, "BASE_DRIFT"):
                    self.attempt(journal).publish(peer.writer)
                self.assertEqual(len(peer.created), count)
                self.assertEqual(journal.read()["status"], "HELD")

    def test_dispatch_does_not_cross_expiry_and_reads_are_bounded(self):
        with self.journal() as journal:
            self.prepare(journal)
            attempt = self.attempt(journal)
            attempt.state["reads"] = self.m["read_budget"]
            with self.assertRaisesRegex(gh.Refused, "READ_BUDGET_SPENT"):
                attempt.read("base")
            attempt.clock = lambda: self.m["expires"]
            with self.assertRaisesRegex(gh.Refused, "APPROVAL_EXPIRED"):
                attempt._effect(self.provider.writer(), "blob", {}, None)
            self.assertEqual(self.provider.sent, [])

    def test_job_or_check_substitution_is_not_attachment(self):
        for source, changes in (
            ("job", {"head_sha": "b" * 40}), ("job", {"name": "other"}),
            ("check", {"app": {"id": 15369}}), ("check", {"check_suite": {"id": 63}}),
            ("check", {"head_sha": "b" * 40}), ("check", {"name": "other"}),
        ):
            with self.subTest(source=source, changes=changes):
                peer = Peer(self.m)
                peer.created = ["new_tree", "new_commit", "new_ref", "new_draft"]
                getattr(peer, source).update(changes)
                self.assertEqual(c.Observer(peer.reader(), self.m, lambda: NOW).status()["attachment"],
                                 "UNAVAILABLE")

    def test_projection_reads_freshness_and_liveness_independently(self):
        record = {"attempt": self.m["attempt"], "status": "RUNNING", "pr": None,
                  "last_known_stage": "draft", "heartbeat": NOW - 300}
        current = c.projection(record, NOW)
        self.assertEqual((current["liveness"], current["source_age"]), ("LIVE", 0))
        stale = c.projection(None, NOW + 301, current["cache"])
        self.assertEqual((stale["source"], stale["source_stale"], stale["last_known_stage"]),
                         ("UNAVAILABLE", True, "draft"))
        self.assertEqual(c.projection(record, NOW + 1)["liveness"], "STALE")
        self.assertEqual(c.projection([], NOW)["source"], "EMPTY")
        self.assertEqual(c.projection({**record, "heartbeat": None}, NOW)["liveness"], "UNKNOWN")

    def test_fixed_transport_and_size_ceiling(self):
        send = Mock()
        reader = gh.Client(exchange=send)
        writer = gh.Client(token=TOKEN, exchange=send)
        for op, arg, body in (("delete_ref", self.provider.branch, None), ("update_ref", None, {}),
                              ("close_pr", 2, None), ("merge", 2, {}),
                              ("check", "https://example.invalid", None)):
            with self.assertRaisesRegex(gh.Refused, "REQUEST_REFUSED"):
                writer.request(op, arg, body)
        with self.assertRaisesRegex(gh.Refused, "REQUEST_REFUSED"):
            reader.request("new_draft", body=gh.draft_fields(self.provider.branch))
        with self.assertRaisesRegex(gh.Refused, "REQUEST_REFUSED"):
            writer.request("new_blob", body={"encoding": "base64",
                                             "content": base64.b64encode(b"x" * 4097).decode("ascii")})
        send.assert_not_called()
        writer.request("new_blob", body={"encoding": "base64",
                                         "content": base64.b64encode(b"x" * 4096).decode("ascii")})
        self.assertEqual(gh._route("new_ref", None, {"ref": f"refs/heads/{self.provider.branch}", "sha": HEAD}),
                         ("POST", f"/repos/{gh.REPO}/git/refs"))
        _, drafts = gh._route("drafts", self.provider.branch, None)
        self.assertIn(f"head=jasonpanggit%3A{self.provider.branch}", drafts)

    def test_transport_declines_redirect_incomplete_and_invalid_ref_payload(self):
        connection = MagicMock()
        response = connection.getresponse.return_value.__enter__.return_value
        response.getheader.return_value = ""
        with patch.object(gh.http.client, "HTTPSConnection", return_value=connection) as create:
            response.status = 302
            with self.assertRaisesRegex(gh.Refused, "PROVIDER_UNAVAILABLE"):
                gh._request("base", None, None, None)
            connection.request.assert_called_once()
            self.assertEqual(create.call_args.args, (gh.HOST,))
            response.status, response.read.return_value = 200, b"null"
            with self.assertRaisesRegex(gh.Refused, "PROVIDER_INCOMPLETE"):
                gh._request("ref", self.provider.branch, None, None)
            response.status = 404
            self.assertIsNone(gh._request("ref", self.provider.branch, None, None))
            response.status, response.getheader.return_value = 200, '<next>; rel="next"'
            with self.assertRaisesRegex(gh.Refused, "PROVIDER_INCOMPLETE"):
                gh._request("base", None, None, None)

    def test_cli_prepares_offline_and_never_prints_input_on_refusal(self):
        m = {**self.m, "expires": int(p.time.time()) + 600}
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(m), encoding="ascii")
        argv = [sys.executable, "-I", "-S", "-B", str(p.HERE / "publisher.py"), "prepare",
                "--manifest", str(manifest), "--approval-digest", self.digest_fn(m)]
        result = subprocess.run(argv, capture_output=True, env={}, timeout=5, check=False)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"PREPARED_OFFLINE\n", b""))
        rejected = subprocess.run(argv + ["--credential-file", TOKEN], capture_output=True, env={},
                                  timeout=5, check=False)
        self.assertEqual((rejected.returncode, rejected.stdout, rejected.stderr),
                         (2, b"", b"CREDENTIAL_SCOPE_REFUSED\n"))

    def test_cli_publish_reconcile_and_observe_keep_auth_separate(self):
        m = {**self.m, "expires": int(p.time.time()) + 600}
        digest = self.digest_fn(m)
        peer = Peer(m)
        peer.interrupt = ("new_draft", "after")
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(m), encoding="ascii")
        credential = self.root / "fabricated"
        credential.write_text(TOKEN, encoding="ascii")
        credential.chmod(0o600)
        argv = ["--manifest", str(manifest), "--approval-digest", digest]
        constructor = gh.Client
        slot = self.admission_dir()
        with patch.object(p, "ADMISSION_DIR", slot), patch.object(
            gh, "Client", side_effect=lambda token=None: constructor(token=token, exchange=peer.exchange)
        ):
            self.assertEqual(p.run(["prepare", *argv]), "PREPARED_OFFLINE")
            with self.assertRaisesRegex(gh.Refused, "EFFECT_UNKNOWN"):
                p.run(["publish", *argv, "--credential-file", str(credential)])
            self.assertEqual({item.name for item in slot.iterdir()}, {"started.json"})
            credential.unlink()
            sent = len(peer.sent)
            self.assertEqual(p.run(["reconcile", *argv]), "POSITIVE_STATE_OBSERVED_NO_REPLAY")
            self.assertEqual(c.run(["observe", *argv])["provider"]["attachment"], "ATTACHMENT_CONFIRMED")
            self.assertTrue(all(not auth and op not in gh.WRITES for op, _, auth in peer.sent[sent:]))


if __name__ == "__main__":
    unittest.main()
