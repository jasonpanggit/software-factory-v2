<!-- GSD:project-start source:PROJECT.md -->

## Project

**Copilot CLI Software Factory**

This project is a GitHub Copilot CLI-native software factory for maintainers who want eligible repository work implemented, checked, independently reviewed, and merged without a routine human approval step. The first milestone is to validate one complete job locally against a separate disposable GitHub repository and make its progress and outcome visible in the existing dashboard.

**Core Value:** A maintainer can nominate a well-scoped issue and see it carried through implementation, verification, review, and an accurately reported merge outcome.

### Constraints

- **Execution surface**: GitHub Copilot CLI — the user selected CLI over the App for this project.
- **Initial validation**: Local runner and a separate disposable GitHub repository — a real PR, repository checks, review, merge, and dashboard outcome are required to establish feasibility.
- **Planning boundary**: Offline implementation requires explicit Gate A approval after plan review and permits only local code and offline verification. Factory model calls, sandbox writes, and live validation require separate Gate B approval and resolution of all live readiness items in `01-READINESS.md`.
- **Scope**: Keep the initial proof to one issue, one code review, the target repository's normal checks, automatic merge, and dashboard visibility; add complexity only when the evidence requires it.
- **Model claims**: Use only models actually available through the user's Copilot subscription, and treat model equivalence as unproven until measured.

### Credential-safe reviews and diagnostics

- Apply this to every review, delegated task, and troubleshooting command. Do not dump the environment, Git configuration, authentication output, or raw session logs, even through a token-name filter. Copilot can store OAuth credentials under account-specific keys without `TOKEN` in the name.
- Include this restriction in every review or diagnostic handoff, including external reviewers that may not load repository instructions. Give them only the files and sanitized evidence they need. Keep credential and account verification with the operator or designated runner.
- Inspect only the specific input required for the check. Capture stdout and stderr before either reaches the tool result, then emit only explicitly allowlisted facts (for example, whether a helper is configured or whether an account check matched). Emit only a fixed error category on failure, not the raw error. Never pass raw output to another tool, agent, or transcript. Use fabricated credentials to test diagnostics.
- If a credential appears in tool output, stop using it and keep live work paused. Do not quote it, reopen the raw result, or delete the active transcript. Report the affected credential type and location without the value, and obtain targeted revocation and fresh account verification before resuming.

<!-- GSD:project-end -->

<!-- GSD:stack-start source:codebase/STACK.md -->

## Technology Stack

## Languages

- Python 3 (stdlib only, no third-party packages) - `factory/bin/job`, `factory/bin/route`, `factory/bin/gate`, `factory/bin/dispatch`, `factory/bin/doctor`, `factory/bin/_config.py`, `tests/test_factory.py`
- Bash - `factory/checks.sh` (toolkit's own self-check entrypoint)
- Static HTML/CSS/JS - `factory/dashboard.html` (681 lines; a local, read-only job viewer, not inspected line-by-line in this pass)
- Markdown with YAML frontmatter - `.github/agents/*.agent.md` (8 role profiles + 1 orchestrator profile), `.github/skills/factory/SKILL.md` (these are prompt/config artifacts consumed by Copilot, not executed code)
- JSON - `factory/config.json` (toolkit configuration), `factory/jobs/<id>/job.json` (runtime state, gitignored)

## Runtime

- Python 3.10+ is explicitly required and checked at runtime (`factory/bin/doctor` calls `sys.version_info < (3, 10)`)
- No `requirements.txt`, `pyproject.toml`, `package.json`, or any dependency manifest exists anywhere in the repo — confirmed by absence of these files at the root and in `factory/`
- Imports used across `factory/bin/*.py` are stdlib-only: `json`, `fcntl`, `re`, `subprocess`, `sys`, `fnmatch`, `time`, `argparse`, `shutil`, `pathlib`, `datetime` — no pip install step is needed or present
- None. No lockfile of any kind is present.

## Frameworks

- None (no web framework, no application framework). The "application" is a set of CLI scripts invoked by an external AI coding agent (GitHub Copilot CLI/App) and by a human operator.
- Python `unittest` (stdlib), run via `python3 -m unittest discover -s tests -v` — see `factory/checks.sh`
- Single test file: `tests/test_factory.py`, uses `runpy.run_path` to load `factory/bin/*` scripts into dict namespaces for testing without packaging them as importable modules, plus `unittest.mock.patch`/`Mock` for `gh`/`subprocess` boundaries and real temporary git repos for integration-style checks
- None. No bundler, transpiler, or build step. `factory/bin/*` scripts are run directly as executables (`#!/usr/bin/env python3` shebangs).

## Key Dependencies

- `git` - worktree creation/removal, branch management, diffing, commit inspection (`factory/bin/job`, `factory/bin/gate`)
- `gh` (GitHub CLI) - issue/PR read-write, labels, comments, auth status (`factory/bin/job`, `factory/bin/doctor`); the code assumes `gh` is already authenticated interactively — no token handling exists in-repo
- `copilot` (GitHub Copilot CLI) - launches one role's interactive session (`factory/bin/dispatch`); existence checked via `shutil.which("copilot")` but never invoked by the toolkit's own tests
- None (no database, no queue, no cache). All state is flat files under `factory/jobs/<job-id>/` (gitignored) plus a `.lock` file per job for advisory locking via `fcntl.flock` (`factory/bin/job`).

## Configuration

- No `.env` or environment-variable-driven config was found; configuration is entirely `factory/config.json`, validated by `factory/bin/_config.py::load_config`
- `_config.py` enforces: `concurrency`/`max_rounds` positive ints, `auto_merge` must be explicit bool, `merge_method` in {merge, squash, rebase}, `models` must cover exactly {intake, spec-writer, builder, approver}, `routing` must cover exactly {low, medium, high} each requiring a `code` reviewer, `surface_reviewers` must cover exactly {ui, security}, model IDs must be non-blank/non-whitespace-padded and not Claude aliases (`fable`/`opus`/`sonnet`/`haiku` explicitly rejected), `labels` must have 3 distinct nonempty names, `protected_paths` nonempty list, `ports` positive int base/step
- None; `factory/checks.sh` is the only "build" artifact and it just runs the test suite. The comment in that file explicitly states a consuming project must replace it with its own real checks — the toolkit's own tests are not meant to be the gate for an installed target project.

## Platform Requirements

- macOS/Linux assumed (uses `fcntl`, POSIX paths, `bash` shebang); no Windows-specific handling observed
- Local git-backed checkout with a pushed `origin` remote is required before the factory can run jobs (`INSTALL.md`, `.github/skills/factory/SKILL.md` guardrails section)
- GitHub Copilot CLI ≥ roughly `1.0.126-4` is the version the port was developed/validated against (per `PORTING-GAPS.md`); no stricter version check is enforced in code beyond existence of the `copilot` binary
- There is no "production" deployment of this toolkit itself. Per `DESIGN.md`: "There is no direct SDK, Anthropic credential, background daemon, GitHub Actions runner or deployment." It is meant to be copied (`INSTALL.md`'s copy script) into a target repository and run locally by a human operator through Copilot CLI/App sessions.
- State is explicitly local-machine only (`DESIGN.md`: "State is local to the machine running the factory... it does not recover running agents across process exits").

<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->

## Conventions

## Naming Patterns

- Executables (command entry points): lowercase with dash, no extension
- Internal modules: lowercase with underscore prefix
- Test files: `test_*.py`
- snake_case for all functions
- Private/internal helpers: leading underscore (e.g., `_locks`)
- Command handlers: `cmd_*` prefix
- Helper functions: descriptive names matching their responsibility
- snake_case for all local and module variables
- Module-level constants: UPPERCASE
- Job tracking: `job_id` for identifiers, `job` for dictionaries
- Classes: PascalCase
- No type hints observed; dynamic typing throughout

## Code Style

- No `.prettierrc` or similar formatter detected
- Python 3.10+ required (enforced in `factory/bin/doctor`)
- Spaces for indentation (4 spaces standard Python)
- Docstrings used for module-level documentation (triple-quoted strings at top of scripts)
- No `.eslintrc` or `pylint` configuration found
- No formatting linter configuration present
- Code relies on conventions and manual review

## Import Organization

- None detected; uses absolute Path from project root via `Path(__file__).resolve().parents[2]`

## Error Handling

- Custom `Refused` exception class for domain-specific errors
- `require(cond, msg)` enforces preconditions
- `die(msg)` for fatal errors from CLI context
- Wraps config loading and command execution
- Catches `(OSError, ValueError, KeyError, TypeError)` as broad category
- Example from `factory/bin/job` lines 46-48:
- `run()` function in `factory/bin/job` lines 76-79:

## Logging

- Status output: `print(f"{job_id}: merged PR #{job['pr']}")` — imperative messages
- Error output: `print(f"gate: {msg}", file=sys.stderr)` — module-prefixed messages
- JSON output for data: `print(json.dumps(argv))` in dispatch --print mode
- File-based audit: Job state written to JSON files, not logged

## Comments

- Module-level docstring required for each script
- Docstrings for public/important functions
- Sparse; prefer self-documenting code names
- Section dividers for major regions: `# ---- Section Name ----`
- Not applicable (Python codebase)

## Function Design

- Most functions 10-30 lines
- Some state-transition functions reach 50-80 lines (e.g., `advance()` in `factory/bin/job`)
- Longer functions use helper functions and clear logic sections
- Explicit positional parameters (no *args heavy usage)
- Example: `run(cmd, cwd=REPO, check=True)` with keyword defaults
- Path objects and simple strings preferred; minimal complex structures passed to functions
- Functions either modify state (return None) or return structured data
- State modification: `save(job)` modifies JSON file and returns nothing
- Data return: `load(job_id)` returns dict, `all_jobs()` returns list
- Errors returned as exceptions, not error codes (except subprocess return codes checked explicitly)

## Module Design

- Scripts run `if __name__ == "__main__": main()` pattern
- Internal module `_config.py` exports `load_config()` function only
- Not used; each script/module is standalone
- Module-level singletons: `_locks = {}` in `factory/bin/job`
- Lazy initialization: `_operator = None` initialized to None, then cached on first call

<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->

## Architecture

## System Overview

```text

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

- Single source of truth for state is `factory/jobs/<job-id>/job.json`, mutated only by `factory/bin/job` (`job::save()`), never by the AI agents or by hand (explicitly forbidden in `SKILL.md`)
- Legality of every stage change is enforced centrally via the `TRANSITIONS` adjacency dict and per-transition `require(...)` guard clauses in `job::advance()` (`factory/bin/job` lines ~44-55 and ~325-460), not by the calling agent's judgment
- All AI-authored artifacts are plain markdown files with a convention-based first line (`STATUS: READY`/`STATUS: BLOCKED`, `DECISION: ACCEPT|NEEDS-INFO|REJECT`, `VERDICT: PASS|CHANGES`, `APPROVE|ESCALATE`) that the deterministic scripts parse via `header()`/`first_line()` helpers — the scripts trust only that one line's exact format, not free-text content
- Evidence is commit-bound: gate/review/approval records embed `COMMIT: <sha>` headers, and `advance()`/`check_reviews_done()` reject stale evidence written for a different HEAD
- Each job runs in an isolated `git worktree` on its own branch so concurrent/parallel jobs never collide in the main checkout

## Layers

- Purpose: Tells the external AI agent what to do at each pipeline stage and how to call the deterministic scripts
- Location: `.github/skills/factory/SKILL.md`, `.github/agents/*.agent.md`
- Contains: Markdown instructions, guardrails, pipeline stage walkthrough
- Depends on: Nothing in-repo (interpreted by Copilot)
- Used by: The orchestrator session and each spawned role agent
- Purpose: State transitions, validation, GitHub/git side effects, gating
- Location: `factory/bin/{job,route,gate,dispatch,doctor,_config.py}`
- Contains: Stdlib-only Python scripts, each independently invocable
- Depends on: `git`, `gh`, `copilot` binaries via `subprocess`; `factory/config.json`
- Used by: The orchestrator (via shell), `tests/test_factory.py`
- Purpose: Durable, file-based record of each job's progress and evidence
- Location: `factory/jobs/<job-id>/` (gitignored, created at runtime)
- Contains: JSON state (`job.json`), markdown artifacts per stage/round
- Depends on: Being written by the CLI layer (job.json) or by role agents (markdown files)
- Used by: `job sync`/`job summary`, the dashboard, resumed orchestrator sessions
- GitHub (issues/PRs/labels) via `gh`
- Target repository's own git history/worktrees
- GitHub Copilot CLI/App (the actual model execution surface)

## Data Flow

### Primary Request Path (one factory job, intended/observed-in-code)

### Resume Flow

- State lives entirely in files, so a new orchestrator session can resume any job from its current `stage` field without replaying earlier stages (`SKILL.md` "Resuming" section; `factory/bin/job::cmd_queue()` emits `resume` rows for in-flight jobs)
- `job sync <job-id>` recomputes `intake`/`gate`/`reviews`/`cost_usd` fields from on-disk markdown files without changing `stage` (`factory/bin/job::sync()`)
- Single authoritative mutable state per job: `factory/jobs/<job-id>/job.json`, written only through an atomic tmp-file-then-rename (`job::save()`) while holding an `fcntl` exclusive lock acquired in `job::load()`
- No in-memory/global state in the orchestrator beyond what the external AI session itself retains between turns

## Key Abstractions

## Entry Points

- Location: a live Copilot CLI/App session following `.github/skills/factory/SKILL.md`, invoked by `/factory run`, `/factory run <n>`, or `/factory <anything>`
- Triggers: operator typing a slash command in a Copilot session inside the target repository
- Responsibilities: all state transitions, spawning role agents, reporting progress lines
- Location: `factory/bin/{job,route,gate,dispatch,doctor}`, each independently runnable with `#!/usr/bin/env python3`
- Triggers: invoked by the orchestrator via shell, or manually by an operator for debugging/manual override
- Responsibilities: see Component Responsibilities table above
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

### Untested dashboard

## Error Handling

- `require(cond, msg)` pattern: raises `Refused(msg)` immediately, used pervasively in `factory/bin/job::advance()` to refuse illegal transitions with a human-readable reason
- `subprocess.run(..., capture_output=True)` + explicit returncode checks before trusting any `git`/`gh` output (`factory/bin/job::run()`, `factory/bin/gate::git()`)
- Config validation front-loads failures: `load_config()` raises `ValueError` with specific messages for each malformed field, and every script fails fast at import/startup if config is invalid

## Cross-Cutting Concerns

<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->

## Project Skills

| Skill | Description | Path |
|-------|-------------|------|
| factory | Run the software factory on GitHub issues. Use when the user types /factory run, /factory run <n>, or /factory followed by anything else (a question, feedback on a job, or a new feature). The session that runs it becomes the one orchestrator for every job. | `.github/skills/factory/SKILL.md` |
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->

## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-fast` for a trivial task inline, with no subagents and no PLAN.md
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->

## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->

## Evidence and blockers

- Separate verified facts, inferences, and unknowns. State what a check
  actually observed and its scope. Do not report an action, result, or
  approval that the evidence does not confirm.
- Do not implement based on assumptions. Before implementing, confirm the
  requirements from the approved spec or the maintainer, and verify the facts
  the change depends on against the code, configuration, or observed results.
  If either is unresolved, stop the affected change. Approval does not turn
  an unverified technical claim into a fact.
- Treat conversation summaries, handoffs, prior assistant statements, and
  plans as leads to verify, not primary evidence. Before claiming a file,
  command, or capability is missing, lost, restored, or recoverable, inspect
  the exact relevant checkout or artifact and establish which workspace it
  describes. Distinguish an intentionally escrowed or archived item from a
  missing one. If the relevant state or authorized access cannot be verified,
  say what was checked and leave the conclusion unknown; do not infer a cause,
  blocker, or solution.
- Track a job's historical outcome, queue membership, current activity, and
  ability to affect future work separately. An archived job can have an
  `UNKNOWN` outcome. That uncertainty is neither evidence that it is still
  running nor proof that it is safe to start another run.
- Before declaring a blocker, name the specific action it blocks, cite the
  existing requirement or operator decision, and identify the missing
  evidence. Label a new precaution as a proposal, not a prerequisite.
- Continue independent authorized work using the simplest verifiable local
  path. Contact an external party only if it is a credible source for a
  specific missing fact required for the next action and the operator
  approves the contact. Do not invent requirements or bypass existing gates.

## Continuation and operator decisions

- Continue the current authorized work through verification and independent
  review without asking for a routine "continue" prompt. Do not treat a
  proposal, peer recommendation, or earlier approval as authority for a new
  scope or live action.
- If the next action requires an operator decision, prepare the bounded
  proposal and present the decision in the client's structured question or
  approval form in the same turn. Lead with the recommended choice, why,
  exact scope, exclusions, and consequences; provide a way to comment or
  reject. Do not end with only a statement that approval is needed.
- After approval, execute only the approved scope and continue until the next
  real boundary. An unanswered, declined, or unavailable form is not approval.
  If the client has no structured question capability, state the limitation
  and ask for the explicit decision without attempting the protected action.
- Do not multiply checkpoints merely because work has been divided into
  smaller tasks. Where appropriate, present one bounded proposal covering the
  related work; retain separate Gate A, Gate B, and action-specific approvals
  whenever those boundaries apply.
