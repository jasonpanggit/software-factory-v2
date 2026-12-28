"""AC-305 / DR-04 / T-08-11: every remote-effecting call site is checkpointed or excluded with a reason.

Offline and static: this module only parses source with the standard library AST. It scans every
Python source under factory/bin (including the extensionless job, dispatch and doctor scripts) for a
function that contains a gh write subcommand, a git push or a model-launch argument, and fails when
such a function is neither registered as checkpointed nor excluded with a written reason in
_effect_checkpoint.CALL_SITES, or when a checkpointed site calls its checkpoint after, or without, its
effect. Every positive control feeds the scanner synthetic source that must be reported.
Contract only (fake executor); real cmd_publish re-entry not changed (P8-D2).
"""

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))
sys.path.insert(0, str(ROOT / "tests"))
from _effect_checkpoint import CALL_SITES

BIN = ROOT / "factory" / "bin"
WRITE_WORDS = frozenset({"create", "merge", "ready", "close", "comment", "edit", "push"})
CALLERS = frozenset({"gh", "gh_json", "run", "git", "invoke", "command", "api", "Popen"})
LAUNCH_WORD = "copilot"


def call_name(node):
    return node.id if isinstance(node, ast.Name) else (node.attr if isinstance(node, ast.Attribute) else None)


def own_nodes(function):
    """Every node of `function`, not descending into nested functions or lambdas."""
    stack = list(function.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def functions(tree):
    return [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]


def scan_source(source, module):
    """Functions that contain a remote-effect marker: key -> sorted evidence."""
    flagged = {}
    for function in functions(ast.parse(source)):
        constants, callers = set(), set()
        for node in own_nodes(function):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                constants.add(node.value)
            if isinstance(node, ast.Call):
                callers.add(call_name(node.func))
        writes = constants & WRITE_WORDS
        if (writes and callers & CALLERS) or LAUNCH_WORD in constants:
            flagged[f"{module}:{function.name}"] = sorted(writes) + ([LAUNCH_WORD] if LAUNCH_WORD in constants else [])
    return flagged


def tree_sources():
    sources = {}
    for path in sorted(BIN.iterdir()):
        if path.is_dir():
            continue
        try:
            source = path.read_text()
            ast.parse(source)
        except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
            continue  # not Python (none at HEAD; the scan would otherwise miss a file)
        sources[path.stem if path.suffix == ".py" else path.name] = source
    return sources


def coverage_violations(flagged, registry, *, check_stale=True):
    problems = []
    for key in sorted(flagged):
        entry = registry.get(key)
        if entry is None:
            problems.append(f"unregistered remote-effect site {key}")
        elif entry.get("status") == "excluded":
            reason = entry.get("reason")
            if not (isinstance(reason, str) and len(reason.strip()) >= 30):
                problems.append(f"excluded site {key} has no written reason")
        elif entry.get("status") == "checkpointed":
            if not entry.get("gates"):
                problems.append(f"checkpointed site {key} names no gate")
        else:
            problems.append(f"site {key} has an unknown status")
    if check_stale:
        problems += [f"registry entry {key} matches no remote-effect function" for key in sorted(set(registry) - set(flagged))]
    return problems


def calls_in(source, function_name):
    """(name, positional string constants, has ** keyword, line) for each call in the function."""
    for function in functions(ast.parse(source)):
        if function.name == function_name:
            found = []
            for node in own_nodes(function):
                if isinstance(node, ast.Call):
                    constants = {arg.value for arg in node.args
                                 if isinstance(arg, ast.Constant) and isinstance(arg.value, str)}
                    found.append((call_name(node.func), constants, any(k.arg is None for k in node.keywords),
                                  node.lineno))
            return found
    return None


def matches(call, name, marker):
    found_name, constants, starstar, _ = call
    if found_name != name:
        return False
    if marker == "**":
        return starstar
    if isinstance(marker, tuple):
        return set(marker) <= constants
    return marker is None or marker in constants


def gate_violations(source, function_name, gates):
    calls = calls_in(source, function_name)
    if calls is None:
        return [f"{function_name} not found"]
    problems = []
    for gate in gates:
        checkpoints = [c[3] for c in calls if matches(c, gate["checkpoint"], gate["marker"])]
        effects = [c[3] for c in calls if matches(c, *gate["effect"])]
        label = f"{function_name}/{gate['effect_class']}"
        if not checkpoints:
            problems.append(f"{label}: no checkpoint call")
        if not effects:
            problems.append(f"{label}: effect call not found")
        if checkpoints and effects and min(checkpoints) >= min(effects):
            problems.append(f"{label}: checkpoint is not before the effect")
        if gate.get("after") and effects and not any(
                matches(c, *gate["after"]) and c[3] > min(effects) for c in calls):
            problems.append(f"{label}: no outcome call after the effect")
    return problems


def publish_order_violations(source):
    """The plan's order inside cmd_publish: push gate, push-started, push, pr_create gate, pr-started."""
    function = next((f for f in functions(ast.parse(source)) if f.name == "cmd_publish"), None)
    if function is None:
        return ["cmd_publish not found"]
    lines = {}
    for node in own_nodes(function):
        if isinstance(node, ast.Call):
            name = call_name(node.func)
            constants = {a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)}
            if name == "effect_checkpoint" and {"push", "before"} <= constants:
                lines.setdefault("push_gate", node.lineno)
            if name == "effect_checkpoint" and {"pr_create", "before"} <= constants:
                lines.setdefault("pr_gate", node.lineno)
            if name == "git" and "push" in constants:
                lines.setdefault("push", node.lineno)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.targets[0], ast.Subscript) \
                and isinstance(node.targets[0].slice, ast.Constant) and node.targets[0].slice.value == "publication":
            lines.setdefault(node.value.value, node.lineno)
    needed = ("push_gate", "push-started", "push", "pr_gate", "pr-started")
    missing = [name for name in needed if name not in lines]
    if missing:
        return [f"cmd_publish is missing {', '.join(missing)}"]
    return [f"{a} must come before {b}" for a, b in zip(needed, needed[1:]) if lines[a] >= lines[b]]


SYNTHETIC_UNREGISTERED = "def sneaky(job):\n    gh('pr', 'merge', str(job['pr']))\n"
SYNTHETIC_HARMLESS = "def harmless(job):\n    return gh_json('pr', 'view', str(job['pr']))\n"
SYNTHETIC_BEFORE = ("def site(job):\n    effect_checkpoint(job, 'push', d, 'before')\n    git(job, 'push', 'origin')\n"
                    "    effect_checkpoint(job, 'push', d, 'confirm')\n")
SYNTHETIC_REVERSED = ("def site(job):\n    git(job, 'push', 'origin')\n    effect_checkpoint(job, 'push', d, 'before')\n"
                      "    effect_checkpoint(job, 'push', d, 'confirm')\n")
SYNTHETIC_MISSING = ("def site(job):\n    git(job, 'push', 'origin')\n"
                     "    effect_checkpoint(job, 'push', d, 'confirm')\n")
SYNTHETIC_PUBLISH_OK = (
    "def cmd_publish(job):\n    effect_checkpoint(job, 'push', d, 'before')\n"
    "    candidate['publication'] = 'push-started'\n"
    "    git(job, 'push', 'origin')\n    effect_checkpoint(job, 'pr_create', d, 'before')\n"
    "    candidate['publication'] = 'pr-started'\n")
SYNTHETIC_PUBLISH_REVERSED = (
    "def cmd_publish(job):\n    effect_checkpoint(job, 'push', d, 'before')\n"
    "    candidate['publication'] = 'push-started'\n"
    "    git(job, 'push', 'origin')\n    candidate['publication'] = 'pr-started'\n"
    "    effect_checkpoint(job, 'pr_create', d, 'before')\n")
PUSH_GATE = [{"effect_class": "push", "checkpoint": "effect_checkpoint", "marker": ("push", "before"),
              "effect": ("git", "push"), "after": ("effect_checkpoint", ("push", "confirm"))}]


class CallSiteTests(unittest.TestCase):
    def test_scenario_per_effect_checkpoint(self):
        sources = tree_sources()
        flagged = {}
        for module, source in sources.items():
            flagged.update(scan_source(source, module))
        with self.subTest("every remote-effect function is checkpointed or excluded with a reason"):
            self.assertEqual(coverage_violations(flagged, CALL_SITES), [])
            self.assertGreaterEqual(len(flagged), 15)  # the scan really found the sites
        with self.subTest("checkpointed sites call their checkpoint before the effect"):
            for key, entry in CALL_SITES.items():
                if entry["status"] != "checkpointed":
                    continue
                module, function = key.split(":")
                self.assertEqual(gate_violations(sources[module], function, entry["gates"]), [], key)
        with self.subTest("the launch boundary calls the shared checkpoint for a launch"):
            calls = calls_in(sources["_nominated_runner"], "check_launch_boundary")
            self.assertTrue(any(matches(call, "effect_checkpoint", "launch") for call in calls))
        with self.subTest("every excluded site is listed with its reason for maintainer review"):
            excluded = {k: v["reason"] for k, v in CALL_SITES.items() if v["status"] == "excluded"}
            self.assertGreaterEqual(len(excluded), 10)
            self.assertTrue(all(len(reason.strip()) >= 30 for reason in excluded.values()))
        with self.subTest("positive control: an unregistered gh pr merge is reported"):
            found = scan_source(SYNTHETIC_UNREGISTERED, "synthetic")
            self.assertEqual(list(found), ["synthetic:sneaky"])
            self.assertEqual(coverage_violations(found, CALL_SITES, check_stale=False),
                             ["unregistered remote-effect site synthetic:sneaky"])
        with self.subTest("positive control: an exclusion without a reason is reported"):
            registry = {"synthetic:sneaky": {"status": "excluded", "reason": ""}}
            self.assertEqual(coverage_violations(found, registry, check_stale=False),
                             ["excluded site synthetic:sneaky has no written reason"])
        with self.subTest("positive control: a registry entry for a removed site is reported"):
            self.assertEqual(coverage_violations({}, {"synthetic:gone": {"status": "excluded", "reason": "x" * 40}}),
                             ["registry entry synthetic:gone matches no remote-effect function"])
        with self.subTest("negative control: a read-only function is not flagged"):
            self.assertEqual(scan_source(SYNTHETIC_HARMLESS, "synthetic"), {})
        with self.subTest("a deleted checkpoint call at a registered site is reported"):
            self.assertEqual(gate_violations(SYNTHETIC_BEFORE, "site", PUSH_GATE), [])
            self.assertEqual(gate_violations(SYNTHETIC_MISSING, "site", PUSH_GATE), ["site/push: no checkpoint call"])

    def test_checkpoint_ordering_in_cmd_publish(self):
        source = (BIN / "job").read_text()
        self.assertEqual(publish_order_violations(source), [])
        with self.subTest("positive control: the plan's order passes"):
            self.assertEqual(publish_order_violations(SYNTHETIC_PUBLISH_OK), [])
        with self.subTest("control: the pr_create checkpoint after the pr-started assignment fails"):
            self.assertEqual(publish_order_violations(SYNTHETIC_PUBLISH_REVERSED),
                             ["pr_gate must come before pr-started"])
        with self.subTest("control: a checkpoint after the effect fails"):
            self.assertEqual(gate_violations(SYNTHETIC_REVERSED, "site", PUSH_GATE),
                             ["site/push: checkpoint is not before the effect"])


if __name__ == "__main__":
    unittest.main()
