"""Exact-text gate for every existing-test edit of Phase 11.

Run from the repository root. It compares the working tree with the base commit and allows only:
- the D-16 (plan 11-02), D-11 (plan 11-04) and D-17 (plan 11-08) replacements, byte for byte;
- in the eleven D-10 files (plan 11-06), added lines only: the listed imports at module level and the listed
  setup statements in the listed class and method, at the listed place.
Added test files are not judged. The expected text below is copied from the plans, never from the working tree.

Usage: python3 -B <this file> [--self-test]
"""

import ast
import subprocess
import sys
from pathlib import Path

BASE = "0fd18d1"

# (before, after) pairs, each replaced once.
REPLACEMENTS = {
    "tests/test_safety_defects.py": [(  # D-16, plan 11-02
        """\
        # The one use in factory/bin: the releasing entry calls take_over. Nothing calls the entry itself.
        self.assertEqual(uses, {"_recovery_gate.py": [("take_over_or_release", "take_over")]})
""",
        """\
        # The releasing entry calls take_over; `job controller-takeover` is the one caller of the entry (D-16).
        self.assertEqual(uses, {"_recovery_gate.py": [("take_over_or_release", "take_over")],
                                "job": [("cmd_controller_takeover", "take_over_or_release")]})
""")],
    "tests/test_retry_budget.py": [(  # D-11, plan 11-04
        """\
        \"\"\"E-14 stays NOT PRODUCED (UNKNOWN): the budget has no consumer in factory/bin.\"\"\"
""",
        """\
        \"\"\"One consumer only: job takes ordinary-job retries (D-11). The nomination RetryBudget stays unused.\"\"\"
"""), (
        """\
        for path in files:
            if path.name != "_retry_budget.py":
                self.assertEqual(references(path.read_text()), [], path.name)
""",
        """\
        for path in files:
            if path.name != "_retry_budget.py":
                expected = ["_retry_budget"] if path.name == "job" else []
                self.assertEqual(references(path.read_text()), expected, path.name)
""")],
    "tests/test_safety_state.py": [(  # D-17, plan 11-08
        """\
        drive(state, self.root, perform, read_provider=provider)
        execute(state, self.root, self.approved(state, "create"), perform, read_provider=provider)
        paused = drive(state, self.root, perform, read_provider=provider)
        self.assertEqual(paused["pending"]["operation"], "advance-spec")
        self.assertEqual([path.name for path in Path.home().iterdir() if "factory" in path.name], [])
""",
        """\
        # D-17: a HOME with no safety state now refuses a run without a nomination.
        executor = Mock(wraps=perform)
        with self.assertRaisesRegex(ValidationError, "safety state refused: not set up"):
            drive(state, self.root, executor, read_provider=provider)
        executor.assert_not_called()
        run = read_run(state)
        self.assertEqual((run["status"], self.last_step(run)), ("BLOCKED", ("preflight", "refused")))
        self.assertEqual([path.name for path in Path.home().iterdir() if "factory" in path.name], [])
""")],
}

# D-10, plan 11-06. Per file: the module-level imports, then (class, method, place, statements).
# A place is "end" (appended), ("before", statement) or ("with after", statement): inside the method's `with`.
IMPORT = "import controller_fixtures"
IMPORT_REPOSITORY = "from nomination_fixtures import REPOSITORY"
CLAIM_AFTER_CHECKOUT = ('controller_fixtures.claim_after(self, self, "make_checkout", lambda: self.root, '
                        'repository=REPOSITORY)')
HOLD_SANDBOX = "controller_fixtures.hold_controller(self, checkout=self.root, repository=SANDBOX)"
SETUP = {
    "tests/test_factory.py": ([IMPORT], [
        ("LocalFactoryTests", "setUp", "end", [
            'controller_fixtures.github_origin(self.repo, "example/project", push_url=self.origin)',
            'controller_fixtures.hold_controller(self, checkout=self.repo, repository="example/project")'])]),
    "tests/test_capacity_safety.py": ([IMPORT], [
        ("CapacitySafetyTests", "test_main_catches_creation_refusal",
         ("with after", 'self.ns["FACTORY"] = Path(directory)'), [
             'self.ns["REPO"] = controller_fixtures.github_origin(Path(directory) / "checkout", "example/project")',
             'controller_fixtures.hold_controller(self, checkout=self.ns["REPO"], repository="example/project")'])]),
    "tests/test_disposition_integration_offline.py": ([IMPORT], [
        ("RealCreationProbe", "setUp", "end", [
            'controller_fixtures.github_origin(self.root, "example/project")',
            'controller_fixtures.hold_controller(self, checkout=self.root, repository="example/project")']),
        ("RealGrantProbe", "setUp", "end", [
            "controller_fixtures.hold_controller(self, checkout=self.checkout, repository=SANDBOX)"])]),
    "tests/test_nominated_integration.py": ([IMPORT], [
        ("NominatedIntegrationTests", "setUp", ("before", "guard = offline_effect_guard()"), [
            'controller_fixtures.hold_controller(self, checkout=self.root, '
            'repository="jasonpanggit/software-factory-v2-sandbox")'])]),
    "tests/test_nomination_run.py": ([IMPORT], [
        ("NominationRunTests", "setUp", "end", [
            'self.tool_env["FACTORY_CONTROLLER"] = controller_fixtures.hold_controller(self, checkout=self.root, '
            'repository=REPOSITORY, repository_id=REPOSITORY_ID, home=self.tools / "home")'])]),
    "tests/test_nomination_tracer.py": ([IMPORT], [
        ("NominationTracerTests", "setUp", "end", [CLAIM_AFTER_CHECKOUT])]),
    "tests/test_nominated_runner.py": ([IMPORT], [
        ("NominatedRunnerTests", "setUp", "end", [
            'controller_fixtures.hold_controller(self, checkout=ROOT, repository="example/sandbox")']),
        ("LocalRiskOfflineTests", "setUp", "end", [HOLD_SANDBOX]),
        ("GitBoundaryOfflineTests", "setUp", "end", [HOLD_SANDBOX])]),
    "tests/test_nominated_grant.py": ([IMPORT], [
        ("ScopedPilotTests", "setUp", ("before", "self.fixture.initialize()"), [
            'controller_fixtures.claim_after(self, Fixture, "initialize", lambda fixture, *_: fixture.root, '
            'repository=SANDBOX)'])]),
    "tests/test_controller_claim.py": ([IMPORT, IMPORT_REPOSITORY], [
        ("ControllerClaimTests", "setUp", "end", [CLAIM_AFTER_CHECKOUT])]),
    "tests/test_nomination_queue.py": ([IMPORT, IMPORT_REPOSITORY], [
        ("QueueCheckoutTests", "setUp", "end", [CLAIM_AFTER_CHECKOUT])]),
    "tests/test_nomination_store.py": ([IMPORT, IMPORT_REPOSITORY], [
        ("StoreTestCase", "setUp", "end", [CLAIM_AFTER_CHECKOUT])]),
}
TOTAL = len(REPLACEMENTS) + len(SETUP)


class Rejected(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Rejected(message)


def same(node, text):
    return ast.dump(node) == ast.dump(ast.parse(text).body[0])


def squash(text):
    return "".join(text.split())


def replaced(name, base):
    for before, after in REPLACEMENTS[name]:
        require(base.count(before) == 1, "an approved Before block is not in the base file exactly once")
        base = base.replace(before, after)
    return base


def method_body(tree, class_name, method_name, place):
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name]
    require(len(classes) == 1, f"class {class_name} not found")
    methods = [node for node in classes[0].body
               if isinstance(node, ast.FunctionDef) and node.name == method_name]
    require(len(methods) == 1, f"method {class_name}.{method_name} not found")
    if place == "end" or place[0] == "before":
        return methods[0].body
    blocks = [node for node in methods[0].body if isinstance(node, ast.With)]
    require(len(blocks) == 1, f"{class_name}.{method_name} has no single with block")
    return blocks[0].body


def placed(body, place, statements, where):
    """The approved statements in `body`, contiguous and at the approved place."""
    starts = [index for index, node in enumerate(body) if same(node, statements[0])]
    require(len(starts) == 1, f"{where}: approved statement missing or repeated: {statements[0]}")
    start, end = starts[0], starts[0] + len(statements)
    nodes = body[start:end]
    require(len(nodes) == len(statements) and all(map(same, nodes, statements)),
            f"{where}: the approved statements are not together in the approved order")
    if place == "end":
        require(end == len(body), f"{where}: the statements are not at the end of the method")
    elif place[0] == "before":
        require(end < len(body) and same(body[end], place[1]), f"{where}: not immediately before {place[1]}")
    else:
        require(start > 0 and same(body[start - 1], place[1]), f"{where}: not immediately after {place[1]}")
    return nodes


def check_setup(name, base, work):
    imports, groups = SETUP[name]
    tree = ast.parse(work)
    lines, base_lines = work.splitlines(keepends=True), base.splitlines(keepends=True)
    approved = []  # (containing body, node, approved text)
    for text in imports:
        found = [node for node in tree.body if same(node, text)]
        require(len(found) == 1, f"module-level `{text}` missing or repeated")
        approved.append((tree.body, found[0], text))
    for class_name, method_name, place, statements in groups:
        body = method_body(tree, class_name, method_name, place)
        nodes = placed(body, place, statements, f"{class_name}.{method_name}")
        approved.extend((body, node, text) for node, text in zip(nodes, statements))
    added = set()
    for _, node, text in approved:
        span = range(node.lineno - 1, node.end_lineno)
        require(squash("".join(lines[index] for index in span)) == squash(text),
                f"line {node.lineno}: more or other text than the approved statement")
        added.update(span)
    rest = [line for index, line in enumerate(lines) if index not in added]
    remaining = iter(rest)
    require(all(line in remaining for line in base_lines), "a line of the base file is removed or changed")
    require([line for line in rest if line.strip()] == [line for line in base_lines if line.strip()],
            "an unapproved line is added")
    for body, node, _ in approved:
        body.remove(node)
    require(ast.dump(tree) == ast.dump(ast.parse(base)), "the code differs beyond the approved statements")


def check(name, base, work):
    if name in REPLACEMENTS:
        require(work == replaced(name, base), "differs from the base file with the approved replacements")
    else:
        require(name in SETUP, "not a file with an approved edit")
        check_setup(name, base, work)


def git(*args):
    result = subprocess.run(["git", *args], capture_output=True, check=False)
    require(result.returncode == 0, f"git {args[0]} failed")
    return result.stdout.decode("utf-8")


def base_text(name):
    return git("show", f"{BASE}:{name}")


def run_gate():
    changed = 0
    for line in git("diff", "--name-status", "--no-renames", BASE, "--", "tests").splitlines():
        status, name = line.split("\t", 1)
        if status == "A":
            continue
        try:
            require(status == "M", f"an existing test file has status {status}")
            check(name, base_text(name), Path(name).read_bytes().decode("utf-8"))
        except (Rejected, OSError, SyntaxError, UnicodeError) as error:
            print(f"approved test edits: REFUSED {name}: {error}")
            return 1
        changed += 1
    print(f"approved test edits: ok, {changed} of {TOTAL} files changed")
    return 0


def approved_version(name, base):
    """The base file with exactly the approved edit: what the self-test must accept before it mutates it."""
    if name in REPLACEMENTS:
        return replaced(name, base)
    imports, groups = SETUP[name]
    tree = ast.parse(base)
    lines = base.splitlines(keepends=True)
    last_import = max(node.end_lineno for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom)))
    inserts = [(last_import, "".join(f"{text}\n" for text in imports))]
    for class_name, method_name, place, statements in groups:
        body = method_body(tree, class_name, method_name, place)
        if place == "end":
            at = body[-1].end_lineno
        else:
            [anchor] = [node for node in body if same(node, place[1])]
            at = anchor.lineno - 1 if place[0] == "before" else anchor.end_lineno
        indent = " " * body[0].col_offset
        inserts.append((at, "".join(f"{indent}{text}\n" for text in statements)))
    for at, text in sorted(inserts, reverse=True):
        lines.insert(at, text)
    return "".join(lines)


def refused(name, base, work):
    try:
        check(name, base, work)
    except (Rejected, SyntaxError):
        return True
    return False


def once(text, old, new):
    require(old in text, f"self-test text not found: {old!r}")
    return text.replace(old, new, 1)


def self_test():
    try:
        for name in [*REPLACEMENTS, *SETUP]:
            base = base_text(name)
            check(name, base, approved_version(name, base))  # each approved edit is accepted

        factory = "tests/test_factory.py"
        base = base_text(factory)
        good = approved_version(factory, base)
        _, groups = SETUP[factory]
        hold = f"        {groups[0][3][1]}\n"
        defects = "tests/test_safety_defects.py"
        defects_base = base_text(defects)
        defects_good = approved_version(defects, defects_base)
        mutations = [
            (factory, base, once(good, "\n\n", "\n")),  # a removed blank line
            (factory, base, once(good, hold, hold + "        return\n")),
            (factory, base, once(good, hold, hold + '        self.skipTest("later")\n')),
            (defects, defects_base, once(defects_good, "self.assert", "self.assert_")),  # one extra change
            (factory, base, once(once(good, hold, ""), "    def tearDown(self):\n",
                                 "    def tearDown(self):\n" + hold)),  # moved to another method
        ]
        count = sum(refused(*mutation) for mutation in mutations)
    except (Rejected, SyntaxError, ValueError) as error:
        print(f"self-test: failed: {error}")
        return 1
    print(f"self-test: {count} of {len(mutations)} refused")
    return 0 if count == len(mutations) else 1


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--self-test"]):
        sys.exit("usage: 11-test-edit-gate.py [--self-test]")
    sys.exit(self_test() if sys.argv[1:] else run_gate())
