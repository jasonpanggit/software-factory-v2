# Codebase Structure

**Analysis Date:** 2026-12-21

> **Status note:** This repo is itself a distributable toolkit meant to be
> copied into other projects (see `INSTALL.md`). Layout guidance below
> describes both "how this toolkit repo is laid out" and, where relevant,
> "where its own copy-in script places files inside a target repo."

## Directory Layout

```
software-factory-v2/
├── .github/
│   ├── agents/              # Copilot custom-agent profiles (prompts, not code)
│   │   ├── factory.agent.md             # orchestrator profile
│   │   ├── factory-intake.agent.md
│   │   ├── factory-spec-writer.agent.md
│   │   ├── factory-builder.agent.md
│   │   ├── factory-approver.agent.md
│   │   ├── factory-reviewer-code.agent.md
│   │   ├── factory-reviewer-security.agent.md
│   │   ├── factory-reviewer-ux.agent.md
│   │   └── factory-reviewer-ui.agent.md
│   └── skills/
│       └── factory/
│           └── SKILL.md     # the orchestrator's full pipeline instructions
├── factory/
│   ├── bin/                 # deterministic Python CLI scripts (the "code")
│   │   ├── _config.py       # shared config loader/validator (not a CLI itself)
│   │   ├── job               # state machine; sole writer of job.json
│   │   ├── route              # risk/surface → reviewer+model routing
│   │   ├── gate               # runs checks.sh, enforces protected paths
│   │   ├── dispatch            # CLI fallback to launch one role via `copilot`
│   │   └── doctor              # static prerequisite checks, no model calls
│   ├── config.json           # toolkit configuration (concurrency, models, routing, protected paths...)
│   ├── checks.sh              # the gate's pass/fail oracle (self-tests only, for THIS repo)
│   ├── dashboard.html         # static local-only job viewer
│   └── jobs/                  # runtime job state — GITIGNORED, created at runtime, empty/absent in this checkout
├── tests/
│   └── test_factory.py       # unittest suite covering config validation + simulated job lifecycle
├── .worktrees/                # GITIGNORED — per-job git worktrees, created at runtime
├── DESIGN.md                  # architecture/intent narrative for the Copilot port
├── PORTING-GAPS.md            # gap analysis vs. upstream Claude-based version
├── MODEL-MAPPING.md           # upstream→Copilot model mapping rationale
├── INSTALL.md                 # how to copy this toolkit into a target repository
├── NOTICE.md                  # GPLv3 provenance/modification notice (upstream attribution)
├── README.md                  # top-level usage/safety documentation
├── LICENSE                    # GPLv3 full text
└── .planning/                 # GSD planning artifacts (this mapping's output lives under .planning/codebase/)
```

## Directory Purposes

**`.github/agents/`:**
- Purpose: Defines each Copilot custom-agent "role" (name, description, allowed tool aliases, default model) via YAML frontmatter + markdown instructions
- Contains: 9 `.agent.md` files — 1 orchestrator (`factory.agent.md`) + 8 pipeline roles
- Key files: `factory.agent.md` (orchestrator entry point, points to `SKILL.md`), `factory-builder.agent.md` (longest/most detailed role, covers worktree discipline, testing, commit/PR mechanics, `build.md` format)

**`.github/skills/factory/`:**
- Purpose: Single `SKILL.md` is the orchestrator's complete runbook — pipeline stage walkthrough, file layout reference, agent-spawning conventions, guardrails
- Contains: One file, ~230 lines
- Key files: `SKILL.md`

**`factory/bin/`:**
- Purpose: The only executable logic in the repo; each script is independently runnable and does one job (state transition, routing, gating, dispatch, doctor checks)
- Contains: 6 Python files, all stdlib-only, no `__init__.py` (not an importable package — `tests/test_factory.py` loads them via `runpy.run_path`)
- Key files: `job` (686 lines, by far the largest and most central — the state machine), `_config.py` (shared validation, imported by every other script)

**`factory/jobs/`:**
- Purpose: Runtime-created, per-job state directories (`factory/jobs/<NNN-slug>/`)
- Contains (when populated): `job.json`, `.lock`, `issue.md`, `intake.md`, `spec.md`, `build.md`, `round-<N>/{checks.md,checks.log,review-<r>.md,merge-checks.md,merge-checks.log}`, `decision.md`, `feedback-<k>.md`, `rejection.md`, `usage/<ts>-<role>-round-<N>.json`
- Key files: N/A — empty/absent in this checkout since no jobs have run (`.gitignore` excludes this directory entirely)

**`tests/`:**
- Purpose: Offline regression coverage for the config validator and job-lifecycle scripts, using temporary local git repos and mocked `gh`/`subprocess` boundaries — explicitly "no model calls or GitHub writes" (file docstring)
- Contains: One file, `test_factory.py`
- Key files: `test_factory.py` (defines `ConfigTests` and `LocalFactoryTests`; uses `runpy.run_path` + `unittest.mock.patch`)

**`.worktrees/`:**
- Purpose: Runtime-created git worktree checkouts, one per active job, on branch `factory/<job-id>`
- Contains (when populated): a full working copy of the target repo at that job's branch tip
- Generated: Yes; Committed: No (gitignored)

## Key File Locations

**Entry Points:**
- `.github/skills/factory/SKILL.md`: the orchestrator's full runbook (the real "main" of this system, interpreted by an AI agent, not executed as code)
- `factory/bin/job`: CLI entry for every state transition (`queue`, `create`, `advance`, `merge`, `feedback`, `reject`, `agents`, `sync`, `summary` subcommands via `main()`)
- `factory/bin/dispatch`: CLI entry to launch one role's interactive Copilot session
- `factory/bin/doctor`: CLI entry for static prerequisite checks (`--repo` flag for live-repo checks)
- `factory/checks.sh`: entry for the gate's test run

**Configuration:**
- `factory/config.json`: concurrency, max_rounds, base_branch, merge_method, auto_merge, models (per stage), routing (per risk level), surface_reviewers, labels, protected_paths, ports
- `factory/bin/_config.py`: the validator that every script calls before trusting `config.json`

**Core Logic:**
- `factory/bin/job`: the state machine (`TRANSITIONS`, `advance()`, `sync()`), GitHub side effects (`gh()`, `comment()`, `label()`), job creation/queue logic (`cmd_create()`, `cmd_queue()`), merge flow (`cmd_merge()`)
- `factory/bin/gate`: checks runner + protected-path diffing (`run_checks()`, `protected_changes()`, `gate()`)
- `factory/bin/route`: risk/surface → reviewer/model resolution (`main()`)

**Testing:**
- `tests/test_factory.py`: `ConfigTests` (config validation edge cases), `LocalFactoryTests` (simulated job lifecycle against a real temp git repo with mocked GitHub calls)
- `factory/checks.sh`: invokes the above via `python3 -m unittest discover -s tests -v`

## Naming Conventions

**Files:**
- CLI scripts: unqualified lowercase names with no extension, `#!/usr/bin/env python3` shebang (`job`, `route`, `gate`, `dispatch`, `doctor`) — explicitly not `.py` except the shared, non-executable `_config.py`
- Agent profiles: `factory-<role>.agent.md`, kebab-case role names (e.g. `factory-reviewer-security.agent.md`)
- Job artifacts: fixed per-stage names (`intake.md`, `spec.md`, `build.md`, `decision.md`) plus numbered variants for repeats (`intake-<k>.md` after a needs-info resubmission, `feedback-<k>.md`, `round-<N>/`)

**Directories:**
- Job IDs: `NNN-slug` zero-padded 3-digit sequence + up-to-4-word kebab-case slug derived from the issue title (`factory/bin/job::slugify()`, `cmd_create()`)
- Round directories: `round-<N>` (1-indexed) under each job directory

## Where to Add New Code

**New pipeline stage or CLI behavior:**
- Primary code: add/extend a script under `factory/bin/`, following the existing pattern of importing `_config.py`, defining a `main(argv)`, and using `die()`/`Refused` for error handling
- If it changes job state, route all mutation through `factory/bin/job` (the "only writer of job.json" invariant is load-bearing for every other script and for the orchestrator's trust model) — do not have a new script write `job.json` directly
- Tests: add cases to `tests/test_factory.py`, following the existing `runpy.run_path(str(BIN / name))` loading pattern for untestable-as-import scripts, and the temp-repo + mocked-`gh` pattern in `LocalFactoryTests`

**New reviewer role or risk/surface category:**
- Config: extend `routing`/`surface_reviewers`/`models` in `factory/config.json`, update the corresponding `STAGES`/`REVIEWERS` sets and validation branches in `factory/bin/_config.py`
- Profile: add a new `.github/agents/factory-reviewer-<name>.agent.md`
- Wiring: `factory/bin/route` and `factory/bin/dispatch::command()`'s role list/`expected` dict need the new role name added

**New protected-path rule:**
- Add the fnmatch pattern to `protected_paths` in `factory/config.json`; `factory/bin/gate::protected_changes()` already enforces any pattern present there — no code change needed for a simple new pattern

**Utilities:**
- Shared helpers so far live inline in `factory/bin/job` (e.g. `header()`, `section()`, `first_line()`) rather than a separate utils module; if helpers need to be shared across more than `job`/`gate`/`route`, consider extracting them into `_config.py` or a new shared module following the existing no-package-just-import pattern

## Special Directories

**`factory/jobs/`:**
- Purpose: runtime job state, one subdirectory per job
- Generated: Yes (by `factory/bin/job create`/`advance`)
- Committed: No (`.gitignore`: `/factory/jobs/`)

**`.worktrees/`:**
- Purpose: isolated git checkouts per active job
- Generated: Yes (by `factory/bin/job advance`, stage `intake → spec`)
- Committed: No (`.gitignore`: `/.worktrees/`)

**`.planning/`:**
- Purpose: GSD planning/codebase-mapping artifacts (this document's home); not part of the factory toolkit's own runtime
- Generated: Partially (created by GSD tooling)
- Committed: Depends on project convention; not addressed by this toolkit's own `.gitignore`

---

*Structure analysis: 2026-12-21*
