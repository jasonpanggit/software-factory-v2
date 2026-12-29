"""AC-305 / DR-04 / T-08-11: every remote-effecting call site is checkpointed or excluded with a reason.

Offline and static: this module only parses source with the standard library AST. It scans every
Python source under factory/bin (including the extensionless job, dispatch and doctor scripts) for a
function that contains a gh write subcommand, a git push or a model-launch argument, and fails when
such a function is neither registered as checkpointed nor excluded with a written reason in
_effect_checkpoint.CALL_SITES, or when a checkpointed site calls its checkpoint after, or without, its
effect. Every positive control feeds the scanner synthetic source that must be reported.
The guard is structural and per function: it reads the shape of one function body, does not follow helpers and does
not prove control flow (see gate_violations).
Contract only (fake executor); real cmd_publish re-entry not changed (P8-D2).
"""

import ast
import sys
import unittest
from collections import Counter, namedtuple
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


# Control flow (remediation B, W-D). A node's field is CONDITIONAL when what sits in it may not run although the
# node is reached: a branch of an if, a loop body or its else, an except handler or a try-else, a conditional
# expression branch, every operand of a boolean operator after the first, a match case, a comprehension element.
# A finally block, and a try or with body that cannot discard a failure, are on the unconditional path (they start to
# run whenever reached). O-07: a try body with a handler that can complete normally, and a `with suppress(...)` body,
# are conditional too, because a refusal raised there can be discarded and the code after them still runs.
CONDITIONAL_FIELDS = {ast.If: ("body", "orelse"), ast.For: ("body", "orelse"), ast.AsyncFor: ("body", "orelse"),
                      ast.While: ("body", "orelse"), ast.IfExp: ("body", "orelse"),
                      ast.Try: ("handlers", "orelse"), ast.BoolOp: ("values",), ast.Match: ("cases",),
                      ast.ListComp: ("elt",), ast.SetComp: ("elt",), ast.GeneratorExp: ("elt",),
                      ast.DictComp: ("key", "value")}
TRY_NODES = (ast.Try,)
if hasattr(ast, "TryStar"):
    CONDITIONAL_FIELDS[ast.TryStar] = ("handlers", "orelse")
    TRY_NODES += (ast.TryStar,)
INDEXED_FIELDS = ("handlers", "cases", "values")
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)

# call: as calls_in; contexts: the conditional entries enclosing the call; constant: one of them is guarded by a
# constant test; protected: the try statements whose body, handler or else holds the call; final: those whose finally
# holds it; dead: an earlier statement of an enclosing block always leaves the block.
Site = namedtuple("Site", "call contexts constant protected final dead")
Exit = namedtuple("Exit", "line contexts protected")
ROOT_STATE = Site(None, frozenset(), False, frozenset(), frozenset(), False)


def is_exit(statement):
    """A statement that leaves the function by itself: return, raise, die(...) or sys.exit(...)."""
    if isinstance(statement, (ast.Return, ast.Raise)):
        return True
    if not (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)):
        return False
    func = statement.value.func
    if isinstance(func, ast.Name):
        return func.id == "die"
    return (isinstance(func, ast.Attribute) and func.attr == "exit"
            and isinstance(func.value, ast.Name) and func.value.id == "sys")


def leaves_block(statement):
    """Control never reaches the statement after this one in the same block."""
    if is_exit(statement) or isinstance(statement, (ast.Continue, ast.Break)):
        return True
    return isinstance(statement, ast.If) and bool(statement.orelse) \
        and any(map(leaves_block, statement.body)) and any(map(leaves_block, statement.orelse))


def handler_completes(handler):
    """The handler can finish without raising or leaving the function; continue and break count as completing."""
    def always_exits(statement):
        if isinstance(statement, ast.If):
            return bool(statement.orelse) and always_exits(statement.body[-1]) and always_exits(statement.orelse[-1])
        return is_exit(statement)

    return any(isinstance(node, (ast.Continue, ast.Break)) for node in ast.walk(handler)) \
        or not always_exits(handler.body[-1])


def discards_failures(node):
    if isinstance(node, TRY_NODES):
        return any(map(handler_completes, node.handlers))
    return isinstance(node, (ast.With, ast.AsyncWith)) and any(
        isinstance(item.context_expr, ast.Call) and call_name(item.context_expr.func) == "suppress"
        for item in node.items)


def root_name(node):
    while isinstance(node, (ast.Attribute, ast.Subscript, ast.Call, ast.Starred)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def unstable_names(function):
    """Names bound more than once in the function (nested functions included), declared global or nonlocal, or the
    target of an attribute or item store, a del, an augmented assignment or a method call."""
    bound, changed = Counter(), set()
    for node in ast.walk(function):
        if node is function:
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound[node.id] += 1
            if isinstance(node.ctx, ast.Del):
                changed.add(node.id)
        elif isinstance(node, ast.arg):
            bound[node.arg] += 1
        elif isinstance(node, ast.alias):
            bound[(node.asname or node.name).split(".")[0]] += 1
        elif isinstance(node, (ast.ExceptHandler, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                               ast.MatchAs, ast.MatchStar)):
            bound[node.name] += 1
        elif isinstance(node, ast.MatchMapping):
            bound[node.rest] += 1
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            changed.update(node.names)
        if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del)):
            changed.add(root_name(node))
        elif isinstance(node, ast.AugAssign):
            changed.add(root_name(node.target))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            changed.add(root_name(node.func))
    return changed | {name for name, count in bound.items() if count > 1}


def stable_condition(test, unstable):
    """The same text means the same value: no call, await or assignment, and no name that can change."""
    return not any(isinstance(node, (ast.Call, ast.Await, ast.NamedExpr, ast.Yield, ast.YieldFrom))
                   or (isinstance(node, ast.Name) and node.id in unstable) for node in ast.walk(test))


def flow_in(source, function_name):
    """(a Site for each call, an Exit for each leaving statement) in the function, nested functions excluded;
    None when the function is not found."""
    for function in functions(ast.parse(source)):
        if function.name != function_name:
            continue
        sites, exits, unstable = [], [], unstable_names(function)

        def inside(node, field, index, state):
            if field in CONDITIONAL_FIELDS.get(type(node), ()) and not (isinstance(node, ast.BoolOp) and index == 0):
                if isinstance(node, (ast.If, ast.IfExp)) and stable_condition(node.test, unstable):
                    entry = ("condition", field, ast.dump(node.test))  # a repeated condition is one context
                else:
                    entry = (id(node), field, index if field in INDEXED_FIELDS else None)
                state = state._replace(
                    contexts=state.contexts | {entry},
                    constant=state.constant or isinstance(getattr(node, "test", None), ast.Constant))
            if field in ("body", "orelse") and discards_failures(node):  # a try's else needs the body to succeed
                state = state._replace(contexts=state.contexts | {(id(node), "body", None)})
            if isinstance(node, TRY_NODES):
                if field == "finalbody":
                    state = state._replace(final=state.final | {id(node)})
                else:
                    state = state._replace(protected=state.protected | {id(node)})
            return state

        def visit_block(statements, state):
            for statement in statements:
                visit(statement, state)
                if leaves_block(statement):
                    state = state._replace(dead=True)

        def visit(node, state):
            if isinstance(node, FUNCTION_NODES):
                return
            if isinstance(node, ast.Call):
                constants = {arg.value for arg in node.args
                             if isinstance(arg, ast.Constant) and isinstance(arg.value, str)}
                sites.append(state._replace(call=(call_name(node.func), constants,
                                                  any(k.arg is None for k in node.keywords), node.lineno)))
            elif isinstance(node, ast.stmt) and is_exit(node):
                exits.append(Exit(node.lineno, state.contexts, state.protected))
            for field, value in ast.iter_fields(node):
                if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
                    visit_block(value, inside(node, field, 0, state))
                    continue
                for index, child in enumerate(value if isinstance(value, list) else [value]):
                    if isinstance(child, ast.AST):
                        visit(child, inside(node, field, index, state))

        visit_block(function.body, ROOT_STATE)
        return sites, exits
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


def confirms(site, effect, exits):
    """`site` can still be reached, and counts as unconditional, once `effect` has run."""
    return (site.call[3] > effect.call[3] and not site.dead and not site.constant and site.contexts <= effect.contexts
            # An exit every such run takes skips the confirmation, unless a finally that holds it still runs.
            and not any(effect.call[3] <= leave.line < site.call[3] and leave.contexts <= effect.contexts
                        and not (leave.protected & site.final) for leave in exits))


def gate_violations(source, function_name, gates):
    """Structural, per function: it compares the shape of one function body. It does not follow helpers, see an
    alias or a helper changing a condition's value, or prove control flow."""
    flow = flow_in(source, function_name)
    if flow is None:
        return [f"{function_name} not found"]
    sites, exits = flow
    problems = []
    for gate in gates:
        checkpoints = [site for site in sites if matches(site.call, gate["checkpoint"], gate["marker"])]
        effects = [site for site in sites if matches(site.call, *gate["effect"])]
        label = f"{function_name}/{gate['effect_class']}"
        if not checkpoints:
            problems.append(f"{label}: no checkpoint call")
        if not effects:
            problems.append(f"{label}: effect call not found")
        if checkpoints and effects and min(c.call[3] for c in checkpoints) >= min(e.call[3] for e in effects):
            problems.append(f"{label}: checkpoint is not before the effect")
        elif checkpoints and effects:
            # Reachability, not source order (remediation B, W-D): EVERY effect call needs an earlier checkpoint
            # call on its unconditional path: no constant guard, and every conditional context enclosing the
            # checkpoint also encloses the effect (so whenever the effect runs, the checkpoint ran first), as for
            # pr_create under `if not previous_head`, where checkpoint and effect share that one condition. A
            # finally runs even when its try body was refused, so a checkpoint there never covers it (O-07).
            for effect in effects:
                if not any(c.call[3] < effect.call[3] and not c.constant and c.contexts <= effect.contexts
                           and not (c.protected & effect.final) for c in checkpoints):
                    problems.append(f"{label}: checkpoint is not on the unconditional path of the effect")
                    break
        if gate.get("after") and effects and not all(
                any(matches(site.call, *gate["after"]) and confirms(site, effect, exits) for site in sites)
                for effect in effects):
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
SYNTHETIC_TAIL = "    git(job, 'push', 'origin')\n    effect_checkpoint(job, 'push', d, 'confirm')\n"
SYNTHETIC_CHECKPOINT = "effect_checkpoint(job, 'push', d, 'before')"


def flow_source(prefix, indent="    ", tail=SYNTHETIC_TAIL):
    return f"def site(job):\n{prefix}{tail}"


SYNTHETIC_FLOW_REJECTED = {
    "under `if False`": flow_source(f"    if False:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "under `if flag`": flow_source(f"    if flag:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "under `if not flag` that does not enclose the effect": flow_source(
        f"    if not flag:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "in the else branch while the effect sits in the if branch": (
        f"def site(job):\n    if flag:\n        git(job, 'push', 'origin')\n    else:\n        {SYNTHETIC_CHECKPOINT}\n"
        "    effect_checkpoint(job, 'push', d, 'confirm')\n"),
    "in the if branch while the effect sits in the else branch": (
        f"def site(job):\n    if flag:\n        {SYNTHETIC_CHECKPOINT}\n    else:\n"
        "        git(job, 'push', 'origin')\n    effect_checkpoint(job, 'push', d, 'confirm')\n"),
    "inside a loop that can run zero times": flow_source(f"    for item in items:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "inside a while loop": flow_source(f"    while flag:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "as the right operand of a boolean operator": flow_source(f"    flag and {SYNTHETIC_CHECKPOINT}\n"),
    "in a conditional expression": flow_source(f"    value = {SYNTHETIC_CHECKPOINT} if flag else None\n"),
    "inside an except handler": flow_source(
        f"    try:\n        pass\n    except ValueError:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "under a constant guard that also encloses the effect": (
        f"def site(job):\n    if False:\n        {SYNTHETIC_CHECKPOINT}\n        git(job, 'push', 'origin')\n"
        "    effect_checkpoint(job, 'push', d, 'confirm')\n"),
    "only in a nested function that is never called": flow_source(
        f"    def never():\n        {SYNTHETIC_CHECKPOINT}\n"),
}
SYNTHETIC_FLOW_ACCEPTED = {
    "unconditional, before the effect": flow_source(f"    {SYNTHETIC_CHECKPOINT}\n"),
    "inside a try body": flow_source(f"    try:\n        {SYNTHETIC_CHECKPOINT}\n    finally:\n        pass\n"),
    "under a with block": flow_source(f"    with lock:\n        {SYNTHETIC_CHECKPOINT}\n"),
    "under a documented condition shared with the effect (`if not previous_head`)": (
        f"def site(job):\n    if not previous_head:\n        {SYNTHETIC_CHECKPOINT}\n"
        "        git(job, 'push', 'origin')\n        effect_checkpoint(job, 'push', d, 'confirm')\n"),
}


SYNTHETIC_CONFIRM = "effect_checkpoint(job, 'push', d, 'confirm')"
SYNTHETIC_EFFECT = "git(job, 'push', 'origin')"
UNGATED = ["site/push: checkpoint is not on the unconditional path of the effect"]
UNCONFIRMED = ["site/push: no outcome call after the effect"]


def site_source(*lines):
    return "def site(job):\n" + "".join(f"    {line}\n" for line in lines)


def guarded_by(header, *footer):
    """The checkpoint inside `header`, the effect and its confirmation after the whole construct."""
    return site_source(header, f"    {SYNTHETIC_CHECKPOINT}", *footer, SYNTHETIC_EFFECT, SYNTHETIC_CONFIRM)


def after_effect(*lines):
    """The checkpoint, then `lines`, which hold the effect and whatever confirms it."""
    return site_source(SYNTHETIC_CHECKPOINT, *lines)


SYNTHETIC_SWALLOWED_REJECTED = {
    "handler passes": guarded_by("try:", "except Exception:", "    pass"),
    "handler only reports": guarded_by("try:", "except ValueError as exc:", "    print(exc)"),
    "handler raises in one branch only": guarded_by("try:", "except Exception:", "    if strict:", "        raise"),
    "second handler swallows": guarded_by(
        "try:", "except ValueError:", "    raise", "except Exception:", "    pass"),
    "handler breaks out of the loop": site_source(
        "for item in items:", "    try:", f"        {SYNTHETIC_CHECKPOINT}", "    except Exception:",
        "        break", f"    {SYNTHETIC_EFFECT}", f"    {SYNTHETIC_CONFIRM}"),
    "with suppress": guarded_by("with suppress(Exception):"),
    "with contextlib.suppress beside a lock": guarded_by("with lock, contextlib.suppress(Exception):"),
    "effect in the finally of the try": site_source(
        "try:", f"    {SYNTHETIC_CHECKPOINT}", "finally:", f"    {SYNTHETIC_EFFECT}", f"    {SYNTHETIC_CONFIRM}"),
    "effect in the finally although the handler raises": site_source(
        "try:", f"    {SYNTHETIC_CHECKPOINT}", "except Exception:", "    raise", "finally:",
        f"    {SYNTHETIC_EFFECT}", f"    {SYNTHETIC_CONFIRM}"),
}
SYNTHETIC_SWALLOWED_ACCEPTED = {
    "handler raises": guarded_by("try:", "except Exception as exc:", "    raise Refused(str(exc)) from exc"),
    "handler returns": guarded_by("try:", "except Exception:", "    return None"),
    "handler calls sys.exit": guarded_by("try:", "except Exception:", "    sys.exit(1)"),
    "handler calls die": guarded_by("try:", "except Exception:", "    die('refused')"),
    "handler leaves in both branches": guarded_by(
        "try:", "except Exception:", "    if strict:", "        raise", "    else:", "        return None"),
    "checkpoint and effect in the same swallowing try": site_source(
        "try:", f"    {SYNTHETIC_CHECKPOINT}", f"    {SYNTHETIC_EFFECT}", f"    {SYNTHETIC_CONFIRM}",
        "except Exception:", "    pass"),
    "effect in the else of the swallowing try": site_source(
        "try:", f"    {SYNTHETIC_CHECKPOINT}", "except Exception:", "    pass", "else:", f"    {SYNTHETIC_EFFECT}",
        f"    {SYNTHETIC_CONFIRM}"),
}
SYNTHETIC_UNREACHABLE_REJECTED = {
    "after a return": after_effect(SYNTHETIC_EFFECT, "return", SYNTHETIC_CONFIRM),
    "after a raise": after_effect(SYNTHETIC_EFFECT, "raise RuntimeError()", SYNTHETIC_CONFIRM),
    "after sys.exit": after_effect(SYNTHETIC_EFFECT, "sys.exit(0)", SYNTHETIC_CONFIRM),
    "after a return inside a with block": after_effect(
        SYNTHETIC_EFFECT, "with lock:", "    return", SYNTHETIC_CONFIRM),
    "after a return that carries the effect": after_effect(
        "with lock:", f"    return {SYNTHETIC_EFFECT}", SYNTHETIC_CONFIRM),
    "after an if whose two branches both leave": after_effect(
        SYNTHETIC_EFFECT, "if flag:", "    return", "else:", "    raise RuntimeError()", SYNTHETIC_CONFIRM),
    "after a return in the finally that holds it": after_effect(
        "try:", f"    {SYNTHETIC_EFFECT}", "finally:", "    return", f"    {SYNTHETIC_CONFIRM}"),
    "under a constant guard that also holds the effect": after_effect(
        "if True:", f"    {SYNTHETIC_EFFECT}", f"    {SYNTHETIC_CONFIRM}"),
    "only in an except handler": after_effect(
        "try:", f"    {SYNTHETIC_EFFECT}", "except Exception:", f"    {SYNTHETIC_CONFIRM}", "    raise"),
    "only in a nested function": after_effect(SYNTHETIC_EFFECT, "def later():", f"    {SYNTHETIC_CONFIRM}"),
    "under a condition that does not enclose the effect": after_effect(
        SYNTHETIC_EFFECT, "if flag:", f"    {SYNTHETIC_CONFIRM}"),
}
SYNTHETIC_UNREACHABLE_ACCEPTED = {
    "in a finally after the effect": after_effect(
        "try:", f"    {SYNTHETIC_EFFECT}", "finally:", f"    {SYNTHETIC_CONFIRM}"),
    "in a finally although the try body returns": after_effect(
        "try:", f"    {SYNTHETIC_EFFECT}", "    return", "finally:", f"    {SYNTHETIC_CONFIRM}"),
    "after an exit that only some runs take": after_effect(
        SYNTHETIC_EFFECT, "if done:", "    return", SYNTHETIC_CONFIRM),
    "after a return in an except handler": after_effect(
        "try:", f"    {SYNTHETIC_EFFECT}", "except Exception:", "    return", SYNTHETIC_CONFIRM),
    "after a return taken before the effect": after_effect(
        "if not job:", "    return", SYNTHETIC_EFFECT, SYNTHETIC_CONFIRM),
}


def repeated(condition, *between, setup=()):
    """Checkpoint under `if condition`, then `between`, then effect and confirmation under a second such `if`."""
    return site_source(*setup, f"if {condition}:", f"    {SYNTHETIC_CHECKPOINT}", *between, f"if {condition}:",
                       f"    {SYNTHETIC_EFFECT}", f"    {SYNTHETIC_CONFIRM}")


SYNTHETIC_REPEATED_ACCEPTED = {
    "a name bound once": repeated("flag", setup=("flag = job.ready",)),
    "a subscript read": repeated("pr['isDraft']", setup=("pr = view(job)",)),
    "three statements as in cmd_publish": site_source(
        "previous = job.previous", "if not previous:", f"    {SYNTHETIC_CHECKPOINT}", "if not previous:",
        f"    {SYNTHETIC_EFFECT}", "if not previous:", f"    {SYNTHETIC_CONFIRM}"),
    "conditional expressions": site_source(
        f"first = {SYNTHETIC_CHECKPOINT} if flag else None", f"second = {SYNTHETIC_EFFECT} if flag else None",
        f"third = {SYNTHETIC_CONFIRM} if flag else None"),
}
SYNTHETIC_REPEATED_REJECTED = {
    "name rebound": repeated("flag", "flag = True", setup=("flag = job.ready",)),
    "parameter rebound": repeated("job", "job = reload(job)"),
    "rebound by a nested function": repeated(
        "flag", "def reset():", "    nonlocal flag", "    flag = True", setup=("flag = job.ready",)),
    "attribute stored": repeated("state.ready", "state.ready = True"),
    "item stored": repeated("state['ready']", "state['ready'] = True"),
    "item deleted": repeated("state", "del state['ready']"),
    "augmented assignment": repeated("seen", "seen |= job.more"),
    "method called on the name": repeated("items", "items.clear()"),
    "call in the condition": repeated("ready(job)"),
}


def wrap_checkpoint(source, function_name, gate, wrapper):
    """The source with the simple statement holding the gate's checkpoint call wrapped in a control-flow
    construct (an in-memory mutation of the real source; nothing is written). None when no statement matched.
    A wrapper may return a list, which replaces the statement."""
    tree = ast.parse(source)
    function = next(f for f in functions(tree) if f.name == function_name)

    def holds_checkpoint(statement):
        return any(isinstance(n, ast.Call) and matches(
            (call_name(n.func), {a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)},
             any(k.arg is None for k in n.keywords), n.lineno), gate["checkpoint"], gate["marker"])
            for n in ast.walk(statement))

    def statement_lists(statement):
        for field in ("body", "orelse", "finalbody"):
            value = getattr(statement, field, None)
            if isinstance(value, list):
                yield value
        for handler in getattr(statement, "handlers", []):
            yield handler.body
        for case in getattr(statement, "cases", []):
            yield case.body

    def rewrite(statements):
        for position, statement in enumerate(statements):
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            nested = list(statement_lists(statement))
            if nested:
                if any(rewrite(inner) for inner in nested):
                    return True
            elif holds_checkpoint(statement):
                replacement = wrapper(statement)
                statements[position:position + 1] = replacement if isinstance(replacement, list) else [replacement]
                return True
        return False

    if not rewrite(function.body):
        return None
    return ast.unparse(ast.fix_missing_locations(tree))


NAME_FLAG = lambda: ast.Name("flag", ast.Load())
WRAPPERS = {
    "if False": lambda s: ast.If(ast.Constant(False), [s], []),
    "if flag": lambda s: ast.If(NAME_FLAG(), [s], []),
    "else of an if": lambda s: ast.If(NAME_FLAG(), [ast.Pass()], [s]),
    "while flag": lambda s: ast.While(NAME_FLAG(), [s], []),
    "for over items": lambda s: ast.For(ast.Name("_item", ast.Store()), ast.Name("items", ast.Load()), [s], [], None),
    "a try that swallows": lambda s: ast.Try(
        [s], [ast.ExceptHandler(ast.Name("Exception", ast.Load()), None, [ast.Pass()])], [], []),
    "with suppress": lambda s: ast.With(
        [ast.withitem(ast.Call(ast.Name("suppress", ast.Load()), [ast.Name("Exception", ast.Load())], []))], [s]),
}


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

    def test_remediation_w_d_checkpoint_must_be_on_the_unconditional_path(self):
        sources = tree_sources()
        with self.subTest("positive controls: a conditional or unreachable checkpoint is reported"):
            for label, source in SYNTHETIC_FLOW_REJECTED.items():
                with self.subTest(label):
                    self.assertNotEqual(gate_violations(source, "site", PUSH_GATE), [])
        with self.subTest("negative controls: sound shapes are accepted"):
            for label, source in SYNTHETIC_FLOW_ACCEPTED.items():
                with self.subTest(label):
                    self.assertEqual(gate_violations(source, "site", PUSH_GATE), [])
        with self.subTest("the real tree: wrapping any registered checkpoint in a conditional is reported"):
            checked = 0
            for key, entry in CALL_SITES.items():
                if entry["status"] != "checkpointed":
                    continue
                module, function = key.split(":")
                for gate in entry["gates"]:
                    for label, wrapper in WRAPPERS.items():
                        with self.subTest(f"{key}/{gate['effect_class']} wrapped in {label}"):
                            mutated = wrap_checkpoint(sources[module], function, gate, wrapper)
                            self.assertIsNotNone(mutated, "the checkpoint statement was not found")
                            self.assertEqual(gate_violations(sources[module], function, [gate]), [])  # unmutated: ok
                            self.assertNotEqual(gate_violations(mutated, function, [gate]), [])
                            checked += 1
            gates = sum(len(entry["gates"]) for entry in CALL_SITES.values() if entry["status"] == "checkpointed")
            self.assertGreaterEqual(gates, 5)
            self.assertEqual(checked, gates * len(WRAPPERS))  # every gate of the registry was mutated
        with self.subTest("the real tree: an early return before any registered confirmation is reported"):
            checked = 0
            for key, entry in CALL_SITES.items():
                if entry["status"] != "checkpointed":
                    continue
                module, function = key.split(":")
                for gate in entry["gates"]:
                    with self.subTest(f"{key}/{gate['effect_class']}"):
                        name, marker = gate["after"]
                        mutated = wrap_checkpoint(sources[module], function, {"checkpoint": name, "marker": marker},
                                                  lambda s: [ast.Return(None), s])
                        self.assertIsNotNone(mutated, "the confirmation statement was not found")
                        self.assertEqual(gate_violations(mutated, function, [gate]),
                                         [f"{function}/{gate['effect_class']}: no outcome call after the effect"])
                        checked += 1
            self.assertEqual(checked, gates)  # every registered gate names a confirmation

    def assert_verdicts(self, rejected, expected, accepted):
        for label, source in rejected.items():
            with self.subTest(f"rejected: {label}"):
                self.assertEqual(gate_violations(source, "site", PUSH_GATE), expected)
        for label, source in accepted.items():
            with self.subTest(f"accepted: {label}"):
                self.assertEqual(gate_violations(source, "site", PUSH_GATE), [])

    def test_gap_o07_a_swallowed_checkpoint_refusal_is_reported(self):
        self.assert_verdicts(SYNTHETIC_SWALLOWED_REJECTED, UNGATED, SYNTHETIC_SWALLOWED_ACCEPTED)

    def test_gap_o07_an_unreachable_confirmation_is_reported(self):
        self.assert_verdicts(SYNTHETIC_UNREACHABLE_REJECTED, UNCONFIRMED, SYNTHETIC_UNREACHABLE_ACCEPTED)

    def test_gap_o07_a_repeated_stable_condition_is_accepted(self):
        self.assert_verdicts(SYNTHETIC_REPEATED_REJECTED, UNGATED, SYNTHETIC_REPEATED_ACCEPTED)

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
