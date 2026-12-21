<!-- refreshed: 2026-12-21 -->
# Architecture

**Analysis Date:** 2026-12-21

> **Status note:** This describes the architecture **as coded**. The design
> intent is documented in `DESIGN.md` and `.github/skills/factory/SKILL.md`;
> actual multi-role end-to-end execution has not been verified against a live
> GitHub repository or live Copilot model calls (`PORTING-GAPS.md`). Where
> intended behavior and observed code diverge or where behavior depends on
> an external AI agent's judgment rather than deterministic code, this is
> called out explicitly.

## System Overview

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                     Copilot session ("the orchestrator")                  │
│   driven by `.github/skills/factory/SKILL.md` + `.github/agents/factory.  │
│   agent.md` — NOT code in this repo; an AI agent interpreting a prompt    │
└───────────────────────┬────────────────────────────────┬──────────────────┘
                         │ spawns role agents              │ shells out to
                         ▼                                  ▼
┌─────────────────────────────────────┐   ┌─────────────────────────────────┐
│   8 role profiles (prompts only)     │   │  Deterministic CLI spine        │
│   `.github/agents/factory-*.agent.md`│   │  `factory/bin/{job,route,gate}` │
│   intake/spec-writer/builder/approver│   │  state machine + git/gh side    │
│   reviewer-{code,security,ux,ui}     │   │  effects, the ONLY writer of    │
└───────────────┬──────────────────────┘   │  job.json                       │
                │ writes markdown files      └───────────┬─────────────────┘
                ▼                                         ▼
┌───────────────────────────────────────────────────────────────────────────┐
│           File-backed job state: `factory/jobs/<job-id>/*`                │
│   job.json, issue.md, intake.md, spec.md, build.md, round-N/*.md,         │
│   decision.md, feedback-*.md, rejection.md, usage/*.json  (gitignored)    │
└───────────────────────┬────────────────────────────────┬──────────────────┘
                         │                                 │
                         ▼                                 ▼
          ┌───────────────────────────┐      ┌──────────────────────────────┐
          │  git worktree per job      │      │  GitHub (via `gh` CLI)        │
          │  `.worktrees/<job-id>/`    │      │  issues, labels, PRs, merges  │
          │  branch `factory/<job-id>` │      └──────────────────────────────┘
          └───────────────────────────┘
```

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| Orchestrator (AI agent, prompt-driven) | Spawns role agents, reads their one-line verdicts, calls the CLI scripts to transition state; never edits job.json directly | `.github/skills/factory/SKILL.md`, `.github/agents/factory.agent.md` |
| `job` CLI | Sole writer of `job.json`; enforces legal stage transitions (`TRANSITIONS` dict), GitHub side effects (labels/comments/worktree/merge) tied to each transition, advisory file locking via `fcntl` | `factory/bin/job` (686 lines) |
| `route` CLI | Maps intake's risk level + UI/security surfaces to a concrete reviewer/model set, recorded into job.json via `job agents` | `factory/bin/route` |
| `gate` CLI | Runs the repo's `checks.sh` inside the job's worktree; verdict depends on checks exit code AND no protected-path diffs AND clean/unchanged working tree after the run | `factory/bin/gate` |
| `dispatch` CLI | CLI-only fallback to launch one role's interactive `copilot` session with the exact configured model; prints argv only with `--print` | `factory/bin/dispatch` |
| `doctor` CLI | Static prerequisite checks (files present, Python version, `copilot`/`git`/`gh` installed, optionally repo write access) — explicitly makes no model call | `factory/bin/doctor` |
| `_config.py` | Shared config loader/validator used by all four scripts above | `factory/bin/_config.py` |
| Role profiles | Prompt/instruction files read by Copilot when spawning each named agent type; not executable code | `.github/agents/factory-*.agent.md` |
| `checks.sh` | The gate's pass/fail oracle; this repo's own copy only runs its own unittest suite and is explicitly documented as a placeholder to replace per installed project | `factory/checks.sh` |
| Dashboard | Static local-only HTML/JS viewer of `job.json` files | `factory/dashboard.html` |

## Pattern Overview

**Overall:** File-backed finite-state-machine orchestration of external AI agents, with a small deterministic Python CLI acting as the sole state-transition authority and the only component permitted to perform GitHub side effects. This is **not** a conventional service architecture — there is no server process, no API, no database; "architecture" here means the division of responsibility between a human/AI orchestrator loop and a set of guarded CLI scripts.

**Key Characteristics:**
- Single source of truth for state is `factory/jobs/<job-id>/job.json`, mutated only by `factory/bin/job` (`job::save()`), never by the AI agents or by hand (explicitly forbidden in `SKILL.md`)
- Legality of every stage change is enforced centrally via the `TRANSITIONS` adjacency dict and per-transition `require(...)` guard clauses in `job::advance()` (`factory/bin/job` lines ~44-55 and ~325-460), not by the calling agent's judgment
- All AI-authored artifacts are plain markdown files with a convention-based first line (`STATUS: READY`/`STATUS: BLOCKED`, `DECISION: ACCEPT|NEEDS-INFO|REJECT`, `VERDICT: PASS|CHANGES`, `APPROVE|ESCALATE`) that the deterministic scripts parse via `header()`/`first_line()` helpers — the scripts trust only that one line's exact format, not free-text content
- Evidence is commit-bound: gate/review/approval records embed `COMMIT: <sha>` headers, and `advance()`/`check_reviews_done()` reject stale evidence written for a different HEAD
- Each job runs in an isolated `git worktree` on its own branch so concurrent/parallel jobs never collide in the main checkout

## Layers

**Prompt/policy layer (not Python):**
- Purpose: Tells the external AI agent what to do at each pipeline stage and how to call the deterministic scripts
- Location: `.github/skills/factory/SKILL.md`, `.github/agents/*.agent.md`
- Contains: Markdown instructions, guardrails, pipeline stage walkthrough
- Depends on: Nothing in-repo (interpreted by Copilot)
- Used by: The orchestrator session and each spawned role agent

**Deterministic CLI layer:**
- Purpose: State transitions, validation, GitHub/git side effects, gating
- Location: `factory/bin/{job,route,gate,dispatch,doctor,_config.py}`
- Contains: Stdlib-only Python scripts, each independently invocable
- Depends on: `git`, `gh`, `copilot` binaries via `subprocess`; `factory/config.json`
- Used by: The orchestrator (via shell), `tests/test_factory.py`

**State/artifact layer:**
- Purpose: Durable, file-based record of each job's progress and evidence
- Location: `factory/jobs/<job-id>/` (gitignored, created at runtime)
- Contains: JSON state (`job.json`), markdown artifacts per stage/round
- Depends on: Being written by the CLI layer (job.json) or by role agents (markdown files)
- Used by: `job sync`/`job summary`, the dashboard, resumed orchestrator sessions

**External systems:**
- GitHub (issues/PRs/labels) via `gh`
- Target repository's own git history/worktrees
- GitHub Copilot CLI/App (the actual model execution surface)

## Data Flow

### Primary Request Path (one factory job, intended/observed-in-code)

1. Human labels a GitHub issue `factory`; operator runs `/factory run` in a Copilot session (`.github/skills/factory/SKILL.md`)
2. Orchestrator calls `factory/bin/job queue` to classify every labeled issue into `new`/`resume`/`hold`/`wait`/`skip` rows, respecting `concurrency` (`factory/bin/job::cmd_queue()`)
3. For a `new` row, orchestrator runs `factory/bin/job create <issue>` → writes `issue.md` (quoting GitHub issue/comments as untrusted data) and a fresh `job.json` at stage `intake` (`factory/bin/job::cmd_create()`)
4. Orchestrator spawns the `factory-intake` role agent; on `ACCEPT`, runs `factory/bin/route <job-id>` (reads `intake.md`'s `RISK`/`SURFACES` header, looks up `config.json` `routing`/`surface_reviewers`, snapshots the resolved reviewer/model set into `job.json` via `job agents`) then `factory/bin/job advance <job-id> spec` (comments on the issue, creates the git worktree) (`factory/bin/route`, `factory/bin/job::advance()` stage `intake`)
5. Orchestrator spawns `factory-spec-writer` → writes `spec.md`; `job advance <id> build` starts round 1
6. Orchestrator spawns `factory-builder` → commits/pushes code in the worktree, opens a draft PR, writes `build.md` with `STATUS: READY`; `job advance <id> gate` requires a clean, pushed, non-empty diff and a found PR
7. `factory/bin/gate <job-id>` runs `checks.sh` in the worktree, checks `protected_paths` diffs and worktree cleanliness, writes `round-N/checks.md` with `GATE: PASS|FAIL`
8. On PASS, `job advance <id> review`; orchestrator spawns all routed reviewers in parallel, waits for all `review-<r>.md` files; on any `CHANGES`, loops back to build (new round) up to `max_rounds`, else `needs-human`
9. On all-PASS reviews, `job advance <id> approve`; orchestrator spawns `factory-approver` → writes `decision.md` (`APPROVE` or `ESCALATE`)
10. `APPROVE` only proceeds to `job merge <id>` if `config.json.auto_merge` is `true` **and** an explicit human has authorized it that session (code checks the config flag; the "explicit operator authorization" requirement is a prompt-level instruction in `SKILL.md`, not something the Python code can verify) — merge re-syncs with base, re-gates (`gate --merge`), pushes, and calls `gh pr merge`
11. `ESCALATE` (the default expectation) moves the job to `needs-human`: PR marked ready, decision posted as a PR comment, issue labeled `factory:needs-human` — a person merges manually on GitHub

### Resume Flow

- State lives entirely in files, so a new orchestrator session can resume any job from its current `stage` field without replaying earlier stages (`SKILL.md` "Resuming" section; `factory/bin/job::cmd_queue()` emits `resume` rows for in-flight jobs)
- `job sync <job-id>` recomputes `intake`/`gate`/`reviews`/`cost_usd` fields from on-disk markdown files without changing `stage` (`factory/bin/job::sync()`)

**State Management:**
- Single authoritative mutable state per job: `factory/jobs/<job-id>/job.json`, written only through an atomic tmp-file-then-rename (`job::save()`) while holding an `fcntl` exclusive lock acquired in `job::load()`
- No in-memory/global state in the orchestrator beyond what the external AI session itself retains between turns

## Key Abstractions

**Job:** A single GitHub issue's run through the pipeline, identified by `NNN-slug` (e.g. `004-dark-mode`). One job per issue; `cmd_create()` refuses a second job for an already-tracked issue number.

**Stage (finite state machine):** `intake → needs-info|rejected|spec → build → gate → review → approve → merging → merged|needs-human`, defined by the `TRANSITIONS` dict in `factory/bin/job`. `needs-human` and `needs-info` are "waiting" states that free a concurrency slot; `merged`/`rejected` are terminal.

**Round:** One build→gate→review cycle within a job, bounded by `round_limit` (`started round + max_rounds`); escalates to `needs-human` when exhausted on either a gate FAIL or outstanding review CHANGES (`factory/bin/job::advance()`, `old == "gate"`/`old == "review"` branches).

**Reviewer set:** Dynamically computed per job from `risk` (low/medium/high) plus `surfaces` (ui/security) detected by intake, resolved through `config.json`'s `routing`/`surface_reviewers` tables (`factory/bin/route`). Always includes a `code` reviewer; `ui` surface adds `ux`+`ui`; `security` surface adds `security`.

**Protected paths:** An fnmatch-pattern list in `config.json` (`factory/checks.sh`, `factory/config.json`, `factory/bin/*`, agent/skill files) that the gate refuses to let a job branch add/modify/delete, even via a newly added file — enforced in `factory/bin/gate::protected_changes()`.

## Entry Points

**Orchestrator session:**
- Location: a live Copilot CLI/App session following `.github/skills/factory/SKILL.md`, invoked by `/factory run`, `/factory run <n>`, or `/factory <anything>`
- Triggers: operator typing a slash command in a Copilot session inside the target repository
- Responsibilities: all state transitions, spawning role agents, reporting progress lines

**CLI scripts (secondary/manual entry points):**
- Location: `factory/bin/{job,route,gate,dispatch,doctor}`, each independently runnable with `#!/usr/bin/env python3`
- Triggers: invoked by the orchestrator via shell, or manually by an operator for debugging/manual override
- Responsibilities: see Component Responsibilities table above

**Toolkit's own self-check:**
- Location: `factory/checks.sh` → `tests/test_factory.py`
- Triggers: `bash factory/checks.sh`, or indirectly via `factory/bin/gate` when this repo is (unusually) its own install target
- Responsibilities: validates config rejection rules and simulated job lifecycle against temporary local git repos with mocked `gh`/`subprocess` calls — no live network or model calls

## Architectural Constraints

- **Threading:** Single-threaded, synchronous subprocess calls throughout; "parallel" reviewer execution is a prompt-level instruction to the orchestrator agent to spawn multiple agent tasks "in one message" (`SKILL.md`), not a Python concurrency construct — nothing in `factory/bin/*` schedules concurrent work.
- **Global state:** Per-job advisory lock files (`factory/jobs/<job-id>/.lock`) held via `fcntl.flock` for the lifetime of the invoking process (`factory/bin/job::load()`, module-level `_locks` dict). A module-level `_operator` cache memoizes the resolved GitHub login per process (`factory/bin/job::operator()`).
- **Concurrency model:** Enforced only via the `concurrency` config value and `job queue`'s bookkeeping of "running" jobs (stage not in TERMINAL|WAITING) — this is cooperative/advisory (another process could still run two orchestrators against the same job store; `README.md`/`DESIGN.md` explicitly warn against this as unsupported, not something the code prevents).
- **No circular imports:** Each `factory/bin/*.py` script imports only `_config.py` and stdlib; `tests/test_factory.py` loads scripts via `runpy.run_path`, not standard imports, since they aren't packaged as a module.
- **External AI dependency:** Several "guardrails" (never pasting issue text into a prompt, never silently substituting a model, requiring explicit human merge authorization) are enforced only by the prompt text in `SKILL.md`/agent profiles — the Python code cannot verify an AI agent actually followed them. This is a significant trust boundary gap inherent to the design, not a bug to "fix" in isolation.

## Anti-Patterns

### Prompt-enforced invariants with no code-level verification

**What happens:** Critical safety rules — "never paste issue text into a prompt," "never silently substitute a different model," "only merge with explicit operator authorization" — live only as natural-language instructions in `.github/skills/factory/SKILL.md` and `.github/agents/*.agent.md`.
**Why it's wrong:** An AI agent can misread or ignore prompt instructions; nothing in `factory/bin/job` or `_config.py` can detect or block a violation after the fact except the `auto_merge` boolean gate for the merge case specifically.
**Do this instead:** Where state-machine enforcement already exists (e.g. `auto_merge` must be `true` before `job merge` proceeds, in `factory/bin/job::advance()` and `cmd_merge()`), keep extending it; treat any remaining "guardrail" that is prompt-only as a known residual risk to document, not a verified control.

### Untested dashboard

**What happens:** `factory/dashboard.html` (681 lines of HTML/JS) has no corresponding test coverage in `tests/test_factory.py`, and its data-loading mechanics were not traced in this pass.
**Why it's wrong:** A static JS file reading local JSON files is a plausible place for subtle bugs (e.g., stale cost/stage rendering) that would go unnoticed since nothing exercises it automatically.
**Do this instead:** If this surfaces as in-scope work, add at least a manual verification checklist or lightweight DOM test before relying on dashboard output for operator decisions.

## Error Handling

**Strategy:** Fail closed via explicit `require(condition, message)` guard clauses that raise a local `Refused` exception, caught at the top-level `main()` of `factory/bin/job` and converted to a stderr message + exit code. `gate` and `doctor` use their own `die()`/`sys.exit` helpers similarly.

**Patterns:**
- `require(cond, msg)` pattern: raises `Refused(msg)` immediately, used pervasively in `factory/bin/job::advance()` to refuse illegal transitions with a human-readable reason
- `subprocess.run(..., capture_output=True)` + explicit returncode checks before trusting any `git`/`gh` output (`factory/bin/job::run()`, `factory/bin/gate::git()`)
- Config validation front-loads failures: `load_config()` raises `ValueError` with specific messages for each malformed field, and every script fails fast at import/startup if config is invalid

## Cross-Cutting Concerns

**Logging:** No structured logging framework; scripts print one-line status messages to stdout (e.g., `GATE: PASS (...)`, `<job-id>: <stage> (round <n>)`) and route errors to stderr via `die()`. Gate also persists full command output to `round-N/checks.log`.

**Validation:** Centralized in `factory/bin/_config.py::load_config()` for configuration; per-field markdown header parsing (`header()`, `first_line()`, `section()` in `factory/bin/job`) is the validation mechanism for AI-authored artifacts, trusting only the specific convention-formatted lines.

**Authentication:** Entirely delegated to the operator's already-authenticated `gh`/`copilot` CLI sessions; no credentials are handled in-repo (see INTEGRATIONS.md).

---

*Architecture analysis: 2026-12-21*
