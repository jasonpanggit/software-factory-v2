"""Synthetic documented-shape observations; no live GitHub or subprocesses."""

import ast
import copy
import inspect
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE = Path(__file__).resolve().parents[1] / "factory/bin/_evidence_qualification.py"
OPERATIONS = ("first-push", "create-draft", "mark-ready", "merge-ready")


def fixture(operation):
    intent = {
        "action_id": "synthetic-action", "repository": "example/project",
        "head_ref": "refs/heads/topic", "base_ref": "refs/heads/main",
        "head": "a" * 40, "base_sha": "b" * 40,
    }
    if operation != "first-push":
        intent.update(pr=9, pr_id=123, actor_id=7, actor_type="User")
    if operation == "create-draft":
        intent["marker"] = "<!-- factory-operation:synthetic-action -->"
    approval = {**intent, "operation": operation}
    ref = lambda name, sha: {"ref": name, "object": {"sha": sha, "type": "commit"}}
    reads = []
    for kind, response in (
        ("head_ref", ref(intent["head_ref"], intent["head"])),
        ("base_ref", ref(intent["base_ref"], intent["base_sha"])),
    ):
        reads.extend([{"repository": intent["repository"], "kind": kind,
                       "response": copy.deepcopy(response)} for _ in range(2)])
    collection = None
    if operation != "first-push":
        pull = {
            "id": 123, "number": 9, "state": "open", "draft": False,
            "user": {"id": 7, "type": "User"}, "body": "",
            "head": {"ref": "topic", "sha": "a" * 40,
                     "repo": {"full_name": "example/project"}},
            "base": {"ref": "main", "sha": "b" * 40,
                     "repo": {"full_name": "example/project"}},
            "merged_at": None, "merge_commit_sha": None,
        }
        if operation == "create-draft":
            pull.update(draft=True, body=intent["marker"])
        if operation == "merge-ready":
            pull.update(state="closed", merged_at="2025-01-01T00:00:00Z",
                        merge_commit_sha="c" * 40)
        reads.extend([{"repository": intent["repository"], "kind": "pull",
                       "response": copy.deepcopy(pull)} for _ in range(2)])
        if operation == "create-draft":
            items = [copy.deepcopy(pull)]
            collection = {"repository": intent["repository"], "head_ref": intent["head_ref"]}
        else:
            event = {"id": 55, "event": "ready_for_review" if operation == "mark-ready"
                     else "merged", "actor": {"id": 7, "type": "User"}}
            if operation == "merge-ready":
                event["commit_id"] = "c" * 40
            items = [event]
            collection = {"repository": intent["repository"], "pr": 9}
        # page and next are local traversal metadata, not GitHub response fields.
        collection["pages"] = [{"page": 1, "next": 2, "items": []},
                               {"page": 2, "next": None, "items": items}]
    return intent, approval, reads, collection


class EvidenceQualificationTests(unittest.TestCase):
    def setUp(self):
        self.guards = []
        for target in ("socket.socket", "socket.create_connection", "socket.getaddrinfo",
                       "subprocess.Popen", "subprocess.run", "subprocess.check_output",
                       "subprocess.call", "subprocess.check_call", "os.system",
                       "os.popen", "os.fork", "os.execv", "os.spawnv"):
            guard = patch(target, side_effect=AssertionError("forbidden transport"))
            self.guards.append(guard.start())
            self.addCleanup(guard.stop)
        self.module = runpy.run_path(str(MODULE))
        self.qualify = self.module["qualify"]

    def tearDown(self):
        for guard in self.guards:
            guard.assert_not_called()

    def check(self, operation, fixture_values, reason):
        before = copy.deepcopy(fixture_values)
        result = self.qualify(operation, *fixture_values)
        self.assertEqual(fixture_values, before, "qualification must not change observations")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], reason)
        self.assertEqual(result["request_attribution"], "unknown")
        self.assertEqual(result["protected_action"], "blocked")
        self.assertEqual(result["replay"], "forbidden")
        self.assertIs(result["revalidation_required"], True)
        return result

    def test_plausible_evidence_never_confirms_causation_or_authorizes(self):
        for operation in OPERATIONS:
            with self.subTest(operation=operation):
                result = self.check(operation, fixture(operation), "qualification-unproven")
                self.assertEqual(result["read_results"],
                                 ["match"] * (4 if operation == "first-push" else 6))

    def test_exact_approval_required_but_not_sufficient(self):
        for operation in OPERATIONS:
            with self.subTest(operation=operation):
                intent, approval, reads, pages = fixture(operation)
                for changed in ({**approval, "head": "d" * 40},
                                {**approval, "base_sha": "d" * 40},
                                {**approval, "action_id": "other"},
                                {**approval, "operation": "other"}, None):
                    self.check(operation, (intent, changed, reads, pages),
                               "approval-stale-or-unproven")

    def test_unavailable_missing_and_differing_reads_block_all_operations(self):
        for operation in OPERATIONS:
            with self.subTest(operation=operation):
                intent, approval, reads, pages = fixture(operation)
                self.check(operation, (intent, approval, reads[:-1], pages), "reads-incomplete")
                for error in ("timeout", "connection-error", "not-found"):
                    bad = copy.deepcopy(reads)
                    bad[0]["error"] = error
                    self.check(operation, (intent, approval, bad, pages), "read-unavailable")
                bad = copy.deepcopy(reads)
                bad[1]["response"]["object"]["sha"] = "d" * 40
                self.check(operation, (intent, approval, bad, pages), "read-mismatch")
                bad = copy.deepcopy(reads)
                bad[1]["response"]["object"]["type"] = "tag"
                self.check(operation, (intent, approval, bad, pages), "read-mismatch")
                bad = copy.deepcopy(reads)
                bad[1]["response"]["object"]["url"] = "synthetic-other-read"
                self.check(operation, (intent, approval, bad, pages), "reads-inconsistent")
                bad = copy.deepcopy(reads)
                bad[0]["repository"] = "example/other"
                self.check(operation, (intent, approval, bad, pages), "read-identity-mismatch")

    def test_partial_pages_and_empty_search_are_not_proof_of_absence(self):
        for operation in OPERATIONS[1:]:
            with self.subTest(operation=operation):
                intent, approval, reads, pages = fixture(operation)
                broken = copy.deepcopy(pages)
                broken["pages"].pop()
                self.check(operation, (intent, approval, reads, broken), "collection-incomplete")
                broken = copy.deepcopy(pages)
                broken["pages"][1]["page"] = 3
                self.check(operation, (intent, approval, reads, broken), "collection-incomplete")
                broken = copy.deepcopy(pages)
                broken["pages"][0]["next"] = None
                self.check(operation, (intent, approval, reads, broken), "collection-incomplete")
                broken = copy.deepcopy(pages)
                del broken["pages"][1]["next"]
                self.check(operation, (intent, approval, reads, broken), "collection-incomplete")
                broken = copy.deepcopy(pages)
                broken["pages"][1]["items"] = []
                reason = "draft-candidate-unconfirmed" if operation == "create-draft" else "event-ambiguous"
                self.check(operation, (intent, approval, reads, broken), reason)
                broken = copy.deepcopy(pages)
                broken["repository"] = "example/other"
                self.check(operation, (intent, approval, reads, broken), "collection-identity-mismatch")

    def test_event_anomalies_never_rely_on_event_ids_or_order(self):
        for operation in ("mark-ready", "merge-ready"):
            with self.subTest(operation=operation):
                intent, approval, reads, pages = fixture(operation)
                event = pages["pages"][1]["items"][0]
                for replacement, reason in (
                    ([event, event], "event-identity-ambiguous"),
                    ([{**event, "id": None}], "event-identity-ambiguous"),
                    ([{**event, "actor": {"id": 8, "type": "User"}}], "event-actor-mismatch"),
                    ([{**event, "actor": {"id": 7, "type": "Bot"}}], "event-actor-mismatch"),
                    ([], "event-ambiguous"),
                    ([event, {**event, "id": 56}], "event-ambiguous"),
                ):
                    bad = copy.deepcopy(pages)
                    bad["pages"][1]["items"] = replacement
                    self.check(operation, (intent, approval, reads, bad), reason)
                bad = copy.deepcopy(pages)
                bad["pages"][1]["items"][0]["id"] = 1
                # Neither an event ID nor an added head field proves ordering
                # or head-at-event binding.
                self.check(operation, (intent, approval, reads, bad), "qualification-unproven")
                bad = copy.deepcopy(pages)
                bad["pages"][1]["items"][0]["head"] = intent["head"]
                self.check(operation, (intent, approval, reads, bad), "qualification-unproven")
        intent, approval, reads, pages = fixture("mark-ready")
        pages["pages"][0]["items"] = [{"id": 99, "event": "converted_to_draft",
                                      "actor": {"id": 7, "type": "User"}}]
        self.check("mark-ready", (intent, approval, reads, pages), "event-ambiguous")
        intent, approval, reads, pages = fixture("merge-ready")
        pages["pages"][0]["items"] = [{"id": 99, "event": "ready_for_review",
                                      "actor": {"id": 7, "type": "User"}}]
        self.check("merge-ready", (intent, approval, reads, pages), "event-ambiguous")

    def test_pull_identity_head_base_actor_and_commit_mismatches(self):
        for operation in OPERATIONS[1:]:
            with self.subTest(operation=operation):
                intent, approval, reads, pages = fixture(operation)
                for path, value in ((("head", "sha"), "d" * 40),
                                    (("base", "sha"), "d" * 40),
                                    (("head", "repo", "full_name"), "example/fork"),
                                    (("number",), 10), (("id",), 124)):
                    bad = copy.deepcopy(reads)
                    node = bad[-1]["response"]
                    for part in path[:-1]:
                        node = node[part]
                    node[path[-1]] = value
                    self.check(operation, (intent, approval, bad, pages), "read-mismatch")
                bad = copy.deepcopy(reads)
                bad[-1]["response"]["body"] = "changed between separate reads"
                self.check(operation, (intent, approval, bad, pages),
                           "read-mismatch" if operation == "create-draft" else "reads-inconsistent")
        intent, approval, reads, pages = fixture("create-draft")
        for key, value in (("body", "unrelated"), ("user", {"id": 8, "type": "User"}),
                           ("draft", False)):
            bad = copy.deepcopy(reads)
            bad[-1]["response"][key] = value
            self.check("create-draft", (intent, approval, bad, pages), "read-mismatch")
        intent, approval, reads, pages = fixture("merge-ready")
        pages["pages"][1]["items"][0]["commit_id"] = "d" * 40
        self.check("merge-ready", (intent, approval, reads, pages), "merge-commit-mismatch")

    def test_duplicate_draft_candidates_and_collection_pr_mismatch(self):
        intent, approval, reads, pages = fixture("create-draft")
        pages["pages"][0]["items"] = copy.deepcopy(pages["pages"][1]["items"])
        self.check("create-draft", (intent, approval, reads, pages), "draft-candidate-unconfirmed")
        for operation in ("mark-ready", "merge-ready"):
            intent, approval, reads, pages = fixture(operation)
            pages["pr"] = 10
            self.check(operation, (intent, approval, reads, pages), "collection-identity-mismatch")

    def test_invalid_inputs_and_no_mutation_capability(self):
        intent, approval, reads, pages = fixture("first-push")
        for operation in ([], None, "merge"):
            self.check(operation, (intent, approval, reads, pages), "invalid-intent")
        bad = {**intent, "head": None}
        self.check("first-push", (bad, approval, reads, pages), "invalid-intent")
        for field in ("head_ref", "base_ref"):
            bad = {**intent, field: "refs/heads/"}
            self.check("first-push", (bad, approval, reads, pages), "invalid-intent")
        self.check("first-push", (intent, approval, None, pages), "reads-missing")
        for operation in OPERATIONS[1:]:
            intent, approval, reads, pages = fixture(operation)
            self.check(operation, (intent, approval, reads, None), "collection-missing")
            bad = copy.deepcopy(reads)
            bad[-1]["response"]["base"]["repo"]["full_name"] = "example/other"
            self.check(operation, (intent, approval, bad, pages), "read-mismatch")
        intent, approval, reads, pages = fixture("merge-ready")
        bad = copy.deepcopy(reads)
        bad[-1]["response"]["state"] = "open"
        self.check("merge-ready", (intent, approval, bad, pages), "read-mismatch")
        del pages["pages"][1]["items"][0]["actor"]
        self.check("merge-ready", (intent, approval, reads, pages), "event-actor-mismatch")
        intent, approval, reads, pages = fixture("create-draft")
        bad = copy.deepcopy(reads)
        bad[-1]["response"]["user"]["type"] = "Bot"
        self.check("create-draft", (intent, approval, bad, pages), "read-mismatch")
        self.assertEqual(list(inspect.signature(self.qualify).parameters),
                         ["operation", "intent", "approval", "reads", "collection"])
        tree = ast.parse(MODULE.read_text())
        imports = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                   for alias in node.names}
        self.assertEqual(imports, {"re"})
        self.assertFalse(any(isinstance(node, (ast.ImportFrom, ast.AsyncFunctionDef))
                             for node in ast.walk(tree)))
        forbidden = {"__import__", "open", "eval", "exec", "compile", "getattr"}
        self.assertFalse(any(isinstance(node, ast.Name) and node.id in forbidden
                             for node in ast.walk(tree)))


if __name__ == "__main__":
    unittest.main()
