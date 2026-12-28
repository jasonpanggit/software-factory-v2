# Two-plane factory

The Copilot App is the control plane for reviewing plans, changes, and factory
rules. The CLI loop is an execution-plane prototype. Gate A approved its
offline implementation only. Gate B is currently **NOT_GRANTED**; no phase
model call, sandbox write, GitHub write, or live validation is authorized by
this guide.

## CLI discovery

From the repository root, run:

```sh
bash scripts/factory-loop.sh --preflight
```

This uses `copilot instruction list --json` without a model call to verify that
the CLI discovers `.github/copilot-instructions.md`, checks that the three
phase profiles exist, and refuses same-named personal profiles. It does not
establish what the App actually loads, whether other sources change the CLI's
effective instructions, or which agent or model a live invocation used.
The CLI can also load policy, user, and plugin hooks with host permissions;
this preflight does not assess them.

The planner, executor and verifier profiles are in `.github/agents/`. Each
phase starts a fresh CLI session for each role, using the configured builder
model. Usage reports must match that model; they do not prove a model or role
never changed or establish effective CLI profile resolution.

The planner validates already approved, hash-bound plans; it cannot rewrite
them. The executor can edit only approved paths other than `STATE.md`. The
controller runs `factory/checks.sh` for the verifier, which receives the
result and writes a staged verdict rather than running arbitrary shell
commands or editing state. Only after a passing verifier verdict does the
controller append evidence to `STATE.md` and advance to an authorized next phase.
The verifier sees the plans and changed paths, but is not supplied a baseline
diff. Its judgment is model-reported, not proof of effective isolation.

## Hooks and checks

The `agentStop` hook runs `factory/checks.sh` at the initial stop and requests
one continuation if it fails. On `stop_hook_active` it exits without blocking
again. Hook failures or timeouts can be skipped by Copilot, so the hook is
feedback only. The outer loop reruns `factory/checks.sh`, checks its exit
status and checks that HEAD, Git-visible worktree state, and the check script did not
change during the check. Ignored files and external dependencies are not
covered. Checks execute project code, including candidate tests, on the host;
scoped CLI permissions do not contain that code. Use only separately authorized
execution conditions. The existing job-specific `factory/bin/gate` remains the authority for
its own protected-path and exact-commit checks; the phase loop does not replace
it. No linter or typechecker is configured in this repository.

The launcher selects a Python 3.10+ interpreter, or uses `FACTORY_PYTHON`
when explicitly set. The loop passes its `sys.executable` to its CLI sessions,
hooks, and checks. Standalone hooks without that variable select a supported
interpreter; there is no repository-declared interpreter path.

## Separately authorized execution

Do not run a live loop until the maintainer has separately granted Gate B,
resolved its readiness conditions, and approved the exact phase plans, model,
write paths and limits. A receipt records that decision; it does not itself
constitute an approval. The loop refuses a blocked current state or an explicit
not-granted Gate B marker. It does not independently establish readiness or
operator authorization. A receipt is one-use and an interrupted run is not
automatically replayed.

After that separate authorization, place a JSON receipt outside the checkout
with this shape, replacing every placeholder with the approved exact value:

```json
{
  "version": 1,
  "gate_b": true,
  "model_calls": true,
  "authorization_id": "unique-32-lowercase-hexadecimal-characters",
  "repository": "/absolute/path/to/checkout",
  "model": "configured-builder-model",
  "max_ai_credits": 1.0,
  "max_autopilot_continues": 15,
  "phases": [
    {
      "phase": 7,
      "plans": [{
        "path": ".planning/phases/07-example/07-01-PLAN.md",
        "sha256": "full-sha256-of-approved-plan",
        "summary": ".planning/phases/07-example/07-01-SUMMARY.md"
      }],
      "write_paths": [".planning/STATE.md", ".planning/phases/07-example/07-01-SUMMARY.md", "path/to/approved-file"]
    }
  ]
}
```

Start from a clean checkout. Every write path must be a literal file, not a
directory or glob. Every plan in the phase directory must be listed, and the current phase in
`STATE.md` must match. Each summary must be new and have `status: complete`
in its frontmatter; it is a worker report, not independent evidence. The model
must match `factory/config.json`; protected factory paths cannot be granted.
Include a separate entry for each ordered phase. Determine an approved plan's
digest locally with:

```sh
python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' .planning/phases/07-example/07-01-PLAN.md
```

For one phase use a receipt with one entry; for a loop use an ordered list:

```sh
bash scripts/factory-loop.sh --authorization /absolute/path/to/receipt.json \
  --max-ai-credits 1.0 --max-autopilot-continues 15
```

The example numbers are placeholders, not approved limits. Each role runs in
a fresh CLI session with explicitly scoped file-write permissions and no
`--allow-all`. The CLI credit limit is soft: a phase can exceed it; the loop
subtracts reported usage across all three roles and stops if their total exceeds
the approved per-phase threshold. A
continuation limit is not a total turn, duration, or spending guarantee.
`--plan` is deliberately omitted because combining it with autopilot would
approve a newly generated plan rather than execute only the reviewed plan.

The loop records sanitized results under `.gsd/phase-loop/`. A `RUNNING` record
after an error or interruption is not a pass and must not be replayed blindly.
The authorization ID must be unique for the approved receipt; reuse is
refused even if its JSON formatting changes.
`CHECKS_PASSED` means only the outer checks passed; it is not acceptance,
independent review, a merge decision, or evidence that Phase 06 is unblocked.
The CLI permission rules are not OS isolation.

When diagnosing a failure in the App, share only the fixed failure category
and reviewed, sanitized evidence. Never paste raw session logs, environment,
Git configuration, authentication output, or credentials into the App.
