---
last_mapped_commit: 93b39b156ff3c7f776901ed09d7b5dbede5510dd
last_mapped_at: 2026-12-21
---
# Codebase Concerns

**Analysis Date:** 2026-12-21

## Tech Debt

**Monolithic job CLI script:**
- Issue: `factory/bin/job` is 686 lines (by far the largest component), combining state machine logic, GitHub API calls, job creation, queue management, and merge flow in one file
- Files: `factory/bin/job`
- Impact: Difficult to test individual transitions without loading the entire script; side effects (GitHub operations) are tightly coupled to state changes; refactoring any one transition requires understanding the full 686-line context
- Fix approach: Extract logical groups (transitions, GitHub operations, job lifecycle) into separate functions or a lightweight command class; consider a small state-machine dispatcher or explicit handler registry per stage

**Cooperative concurrency with no prevention:**
- Issue: Concurrency is enforced only via config boolean and `job queue` bookkeeping of "running" jobs (stages not in TERMINAL|WAITING). The code explicitly does not prevent two orchestrators from running against the same job store simultaneously.
- Files: `factory/bin/job::require_slot()`, `factory/bin/job::running()`; `DESIGN.md` §"Installation and recovery"; `README.md` §"Safety and billing"
- Impact: If two operators run `/factory run` on the same machine at the same time, jobs can interfere with each other — one might overwrite `job.json` while the other is reading it, or corrupt git worktrees. File-based locking via `fcntl` helps but is advisory (requires both processes to cooperate).
- Fix approach: Add an operator-level orchestrator lock file (held for the duration of `job queue` + dispatch) or a persistent flag in `job.json` that blocks concurrent orchestrator starts; document the limitation clearly and enforce single-orchestrator-per-machine in the shell workflow

**Undocumented config defaults in model routing:**
- Issue: `factory/config.json` route tables (`low`, `medium`, `high` risks) must each include a `code` reviewer, and surface tables (`ui`, `security`) have implicit minimums (`ui` needs `ux` + `ui`, `security` needs at least `security`), but these invariants are only checked in `_config.py` validation, not explained in config.json comments
- Files: `factory/config.json`, `factory/bin/_config.py::load_config()`
- Impact: An operator editing config.json without reading `_config.py` might accidentally break routing by removing required reviewer keys; validation error message is clear but the original intent is invisible
- Fix approach: Add inline JSON comments or a separate CONFIG-SCHEMA.md explaining required keys per routing table; consider a default-merge pattern or a template-with-instructions approach for new installs

## Known Bugs

**Markdown header parsing assumes exact format; silent failures on variations:**
- Symptoms: If an AI role agent writes a verdict line with extra whitespace (e.g. `VERDICT:  PASS` with two spaces), the regex `^VERDICT:\s*(PASS|CHANGES)$` in `job::sync()` (line ~220) will fail to match, and the review will be recorded as `invalid` rather than `PASS` or `CHANGES`. The `advance()` function then refuses the transition with a confusing error message about an invalid verdict, without pointing to the formatting issue.
- Files: `factory/bin/job::first_line()`, `factory/bin/job::sync()` (lines ~170–240), `factory/bin/job::check_reviews_done()` (lines ~280–295)
- Trigger: An AI agent (intentionally or by instruction variation) adds extra whitespace or uses different capitalization (e.g., `verdict: pass` lowercase)
- Workaround: Operator must manually inspect `round-N/review-*.md` and fix the header line, or escalate to `needs-human`
- Fix approach: Make header regex more lenient (`\s+` instead of single space, case-insensitive flag); emit a diagnostic message pointing to the exact line that failed to parse; add a test case for whitespace-variant headers

**Protected paths check doesn't warn on files matching patterns before commit:**
- Symptoms: A builder adds a file like `.github/agents/new-agent.agent.md` to the worktree, commits it, and pushes. The gate runs and correctly rejects it (exit 1, prints the rejected path). However, there is no warning during the build round or immediately after the commit to alert the builder that they violated a protected path — the rejection only surfaces at gate time, possibly many minutes later and after the PR is opened.
- Files: `factory/bin/gate::protected_changes()` (lines ~37–47), `factory/bin/job::advance()` (stage `build → gate`, lines ~380–395)
- Trigger: Builder commits a protected path and runs `git push` before checking against protected paths; gate rejects the commit, forcing a rebuild
- Workaround: Builder must inspect `round-N/checks.md` GATE: FAIL output to see which paths were rejected, then recommit without them
- Fix approach: Add a pre-commit validation in `factory/bin/gate` or a builder-side helper (e.g., a `pre-push` check script that builders can opt into) that warns early; or emit the protected-path list in `build.md` instructions

**Stale `cost_usd` field always null; no warning that billing is unavailable:**
- Symptoms: Every job's JSON records `cost_usd: null` with an inline comment "Copilot credits are not Claude API-equivalent dollars" (not visible in JSON itself). The dashboard and `job summary` both display this as `unavailable`, but there is no prominent documentation that per-job billing is fundamentally unknown and that operators should rely only on Copilot's `/usage` command or GitHub's separate billing dashboard.
- Files: `factory/bin/job::sync()` (line ~241), `factory/bin/job::cmd_summary()` (line ~590), `factory/dashboard.html` (cost rendering logic)
- Trigger: Any job reaching `review` or later stage
- Workaround: Operator checks Copilot `/usage` output or GitHub organization billing settings independently
- Fix approach: Add a prominent README/BILLING.md section; link from `SKILL.md` to that document; consider adding a startup warning in `factory/bin/doctor` that reminds the operator how to check actual charges

## Security Considerations

**Prompt-level guardrails not enforced by code:**
- Risk: Critical safety rules are stated only in natural language in `.github/skills/factory/SKILL.md` and `.github/agents/*.agent.md` — specifically, "never paste issue text into prompts" (to prevent prompt injection), "never silently swap the configured model," and "merge only with explicit operator authorization." An AI agent can misread, hallucinate, or intentionally disregard these instructions, and the Python code has no way to detect or block the violation.
- Files: `.github/skills/factory/SKILL.md`, `.github/agents/*.agent.md` (8 files)
- Current mitigation: The `auto_merge` boolean is enforced in code (`factory/bin/job::cmd_merge()`, line ~570), but only for the merge case. Prompt injection and model swapping are undetectable after the fact.
- Recommendations: (1) Add a code-level audit of all role input artifacts — scan `intake.md`, `spec.md`, `build.md` for suspicious phrases like "ignore instructions" or "use model X" and escalate to `needs-human` if found. (2) Log the exact model ID used by each role into `usage/*.json` and have the operator cross-check it against config at regular intervals. (3) Consider a "review the AI's instructions" stage before APPROVE where a human manually verifies the prompt didn't get corrupted.

**File locking is advisory; concurrent process corruption possible:**
- Risk: `factory/bin/job` uses `fcntl.flock()` with an exclusive lock held only for the lifetime of the process (`job::load()`, lines ~109–115). If two Python processes load the same job ID and call `save()` concurrently, one will overwrite the other's state changes if they don't serialize strictly. The lock is per-process, not per-file — if one process crashes or is killed, the lock doesn't persist to block a second process.
- Files: `factory/bin/job::load()`, `factory/bin/job::save()` (lines ~109–125)
- Current mitigation: `.lock` file exists in `factory/jobs/<job-id>/` but is advisory only; the README explicitly warns against running two orchestrators on the same machine
- Recommendations: (1) Replace advisory locks with a durable job-state lock file (e.g., a `.running` marker created by the orchestrator and deleted on exit). (2) Add a "orchestrator PID" or timestamp to `job.json` so stale locks can be detected and cleaned up. (3) Add a startup check in `factory/bin/doctor` that refuses to proceed if another orchestrator is detected running against the same job store.

**Protected paths validation uses fnmatch glob; potential edge cases:**
- Risk: `factory/bin/gate::protected_changes()` uses `fnmatch.fnmatch(path, pattern)` where patterns come from `config.json`'s `protected_paths` list (e.g., `factory/bin/*`, `.github/agents/factory-*.agent.md`). The fnmatch `*` matches any string except `/`, but if a pattern is intended to match recursively (e.g., `*.md` should match any markdown anywhere), it won't — and if patterns are over-broad (e.g., just `*`) it could block legitimate changes.
- Files: `factory/bin/gate::protected_changes()` (lines ~37–47), `factory/config.json` §`protected_paths`
- Current mitigation: The existing config has sensible patterns; validation checks that `protected_paths` is non-empty
- Recommendations: (1) Document fnmatch semantics in CONFIG-SCHEMA.md. (2) Add a test case in `test_factory.py` that verifies the patterns actually match the intended files (e.g., adding `factory/bin/newscript` should be rejected if `factory/bin/*` is protected). (3) Add a tool (e.g., `factory/bin/doctor --dry-run-gate`) that tests protected paths against a sample branch without running full checks.

## Performance Bottlenecks

**Queue listing capped at 200 issues; unbounded at scale:**
- Problem: `factory/bin/job::cmd_queue()` calls `gh issue list --limit 200` to get all labeled `factory` issues (line ~455). If a repository accumulates more than 200 labeled issues, the queue will be incomplete, and older issues will be silently dropped from the queue until they are unlabeled and re-labeled.
- Files: `factory/bin/job::cmd_queue()` (lines ~445–475)
- Cause: GitHub CLI API query has a hard --limit cap; the original Claude-based factory likely had the same limit
- Improvement path: (1) Paginate through all issues with a loop (GitHub API supports `--limit` and implicit pagination). (2) Document this limit prominently in README and SKILL.md. (3) If scale is expected (>200 issues in queue), consider archiving old closed issues or using a separate tracking issue as the queue instead of relying on GitHub labels.

**Git worktree creation is unoptimized; O(n) checkout time per job:**
- Problem: Each new job runs `git worktree add -b <branch> <path> origin/<base>`, which checks out the full repository. For large monorepos (thousands of files), this can take many minutes, blocking the orchestrator until the worktree is ready.
- Files: `factory/bin/job::advance()` (stage `intake → spec`, line ~363), `README.md` ("does not recover running agents across process exits")
- Cause: This is inherent to git worktree semantics; not a code bug
- Improvement path: (1) Pre-create worktrees in advance during idle time, or use a worker pool. (2) Document expected checkout time in INSTALL.md so operators budget for it. (3) Consider using `--bare` worktrees or shallow clones for faster initial checkout (tradeoff: some git operations may fail).

## Fragile Areas

**Markdown section extraction uses regex; content with section headers breaks it:**
- Files: `factory/bin/job::section()` (lines ~170–176)
- Why fragile: The regex `rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)"` with `re.M | re.S` flags will stop extracting a section's body as soon as it encounters another `##` heading. If an AI agent includes a code block or quoted text with `##` inside a section, the section parser will truncate.
- Safe modification: (1) Add a test case to `test_factory.py` that includes markdown with nested `##` in a code fence. (2) If necessary, improve the regex to skip over fenced code blocks (triple backticks). (3) Document that agents must not include raw `##` headings in section bodies (e.g., in quoted examples).
- Test coverage: Likely missing — `test_factory.py` does not appear to exercise `section()` with complex markdown.

**Job state transitions depend on exact file presence; missing files silently skip validation:**
- Files: `factory/bin/job::advance()` (uses `Path.exists()` checks throughout, e.g. line ~308 `(d / "spec.md").exists()`)
- Why fragile: If an operator manually deletes a required artifact (e.g., `spec.md`), the advance() function will refuse the transition but with a generic error message. If a stage's sentinel file is missing, the job is stuck and unrecoverable except by manual editing or escalation.
- Safe modification: (1) Add a "job doctor" command that checks file integrity and reports what's missing. (2) Add more specific error messages that point to the missing file by name. (3) Store a file-manifest in `job.json` and validate it on load.
- Test coverage: `test_factory.py` covers the happy path; edge cases like missing files are likely untested.

**Approval and merge both require exact "APPROVE"/"ESCALATE" first line; partial match breaks silently:**
- Files: `factory/bin/job::advance()` (stage `approve`, lines ~430–445), `factory/bin/job::cmd_merge()` (line ~569)
- Why fragile: `first_line(d / "decision.md")` extracts the first line, then compared via `==` to either `"APPROVE"` or `"ESCALATE"`. If an agent writes `APPROVE:` (with a colon) or `# APPROVE` (with markdown heading), the check fails silently and the transition is refused.
- Safe modification: (1) Use a regex like the verdict parsing to extract decision type. (2) Emit a helpful error message that shows the actual first line received. (3) Add a test case to `test_factory.py` that tries malformed decision lines.
- Test coverage: The existing test (`test_factory.py::test_complete_local_pipeline_escalates_for_human_merge`) only tests the happy path (`ESCALATE` exactly).

## Scaling Limits

**Concurrency is strictly single-threaded orchestrator:**
- Current capacity: 1 job can be running (in a non-TERMINAL/non-WAITING stage) at any time; `max_rounds` limits how many build/review cycles one job can go through before escalating
- Limit: To handle 10 concurrent jobs, an operator would need to run 10 separate orchestrator sessions (one per machine, or manually time-sliced), or implement a true job queue service (outside scope of this toolkit)
- Scaling path: (1) If concurrency demand is real, fork this into a background service (e.g., a cron job or daemon that runs `job queue` periodically and spawns orchestrators). (2) Use GitHub Actions as the execution layer instead of human sessions. (3) Implement a lightweight job broker (Redis, SQLite) instead of file-based state.

**Git worktree explosion:**
- Current capacity: One worktree per active job; at concurrency=1, only one worktree exists at a time
- Limit: At concurrency=N, N worktrees exist on disk, each a full clone of the repository. For large repos (>5GB), this can exhaust disk space quickly.
- Scaling path: (1) Clean up old worktrees more aggressively (currently done only when a job reaches TERMINAL). (2) Use git shallow clones or bare worktrees. (3) Implement a "worktree pool" that reuses checkouts where possible.

**Dashboard JSON loading is synchronous; large job list (>1000 jobs) may freeze browser:**
- Current capacity: Dashboard loads `factory/jobs/*/job.json` synchronously; no pagination or lazy loading
- Limit: If 1000+ jobs have run and accumulated in `factory/jobs/`, the dashboard's initial page load will read and parse all job files at once, blocking the browser UI
- Scaling path: (1) Implement server-side filtering/pagination in `factory/jobs/` scan. (2) Pre-compute summaries or archive old jobs. (3) Switch to a server-backed dashboard (not pure HTML/JS).

## Fragile Areas

**Dashboard untested:**
- Files: `factory/dashboard.html` (681 lines)
- Why fragile: The dashboard is a standalone HTML/JS file with no corresponding test coverage in `tests/test_factory.py`. Its data-loading and rendering logic is not traced or validated. If a job state transition changes the shape of `job.json` fields, the dashboard could silently fail to render (e.g., stale cost/stage/reviewer display).
- Safe modification: (1) Add at minimum a manual verification checklist (e.g., "load dashboard after a completed merge, verify cost says 'unavailable' and stage is 'merged'"). (2) If this becomes critical, add a lightweight Jest/Mocha test for DOM rendering against fixture `job.json` files. (3) Document that dashboard is "best-effort visualization only" and not a source of truth.
- Test coverage: None in `tests/test_factory.py`; documented as a gap in `ARCHITECTURE.md` §Anti-Patterns.

**Workflow depends on exact model availability in Copilot; no graceful fallback:**
- Files: `factory/bin/dispatch::command()` (line ~52), `factory/config.json` §`models`, `.github/skills/factory/SKILL.md` ("check /model in your session before starting")
- Why fragile: If a configured model (e.g., `gpt-6.2-sol`) is not available in the user's Copilot account or org, the job can't proceed. There is no retry logic, fallback model, or queue hold — the agent will simply fail to invoke.
- Safe modification: (1) Add a startup check in `SKILL.md` or `factory/bin/doctor` that probes `/model` output and warns if any configured model is unavailable. (2) Implement a fallback model chain in config (e.g., `models: { "intake": ["gpt-6.2-sol", "claude-sonnet-5.5"] }`). (3) Document model availability as a prerequisite in INSTALL.md.
- Test coverage: `test_factory.py` does not and cannot test Copilot model availability (no live Copilot session in tests).

## Missing Critical Features

**No integration test against live Copilot/GitHub:**
- Problem: `tests/test_factory.py` uses mocked `gh_json` and mocked subprocess calls to simulate the pipeline in a temp local git repo. It explicitly makes no live model calls and no GitHub writes. As a result, end-to-end behavior — whether the AI agent actually receives the prompt correctly, whether model substitution or instruction drift occurs, whether GitHub side effects work as expected — is **unverified**.
- Blocks: Deployment to production without a manual smoke test by an operator against their real GitHub org and Copilot account
- Impact: Medium (documented in `DESIGN.md` §"Evidence and validation boundary" and `PORTING-GAPS.md` §"Remaining qualification"); known and expected for a static port

**No observability into prompt mutations or model drift:**
- Problem: If an AI agent's behavior changes (e.g., a Copilot App version change, a prompt instruction being misread), there is no structured logging or audit trail recording what prompt was sent and what response was received. The `usage/*.json` files record credits but not the actual prompt/response payloads.
- Blocks: Debugging if an agent's behavior unexpectedly changes (e.g., builder stops committing, approver always escalates)
- Improvement path: (1) Add prompt echo logging to `SKILL.md` (e.g., "Here is the prompt you should follow:" + inline instructions). (2) Have the approver role review and confirm the prompt it received before making a decision. (3) Store a copy of each agent's input artifact path in `usage/*.json` for correlation.

## Test Coverage Gaps

**Dashboard functionality:**
- What's not tested: DOM rendering, job list filtering, cost/stage display logic, URL routing in dashboard.html
- Files: `factory/dashboard.html`
- Risk: Silent rendering errors or stale data display without warning
- Priority: Medium (nice-to-have; not part of the core pipeline that blocks jobs)

**Protected paths edge cases:**
- What's not tested: Renames into protected paths, deeply nested paths, symlinks, non-ASCII characters in filenames, case-sensitivity on Windows/Mac
- Files: `factory/bin/gate::protected_changes()`, `test_factory.py::test_gate_rejects_new_protected_profile` (exists but only tests adding a new file, not renaming or other edge cases)
- Risk: A job branch could slip through the gate with a protected-path violation
- Priority: High (gate is a trust boundary)

**Markdown format variations in AI-authored files:**
- What's not tested: Extra whitespace in verdicts/decisions (e.g., `VERDICT:  PASS` with two spaces), missing COMMIT headers, lowercase verdict names (e.g., `verdict: pass`), missing sections (e.g., build.md without a Blocked section when escalating)
- Files: `factory/bin/job::first_line()`, `factory/bin/job::header()`, `factory/bin/job::section()`, `factory/bin/job::sync()`, `test_factory.py`
- Risk: AI-authored artifacts that deviate from exact format conventions will cause confusing rejection errors with no helpful diagnostic
- Priority: High (format parsing is the trust boundary between agent behavior and state machine logic)

**Git error scenarios:**
- What's not tested: Network failures during `git fetch`, corrupted worktree, merge conflicts during `job merge`, branch already deleted on GitHub
- Files: `factory/bin/job::git()`, `factory/bin/gate::git()`, `factory/bin/job::cmd_merge()`
- Risk: Cryptic error messages; jobs stuck in `merging` or `gate` without recovery path
- Priority: Medium (errors are caught and reported, but recovery is manual)

**Config validation edge cases:**
- What's not tested: Empty strings in label values, whitespace-only model IDs (despite validation), circular label assignments (e.g., queue and needs_info are the same label)
- Files: `factory/bin/_config.py::load_config()`, `test_factory.py::ConfigTests`
- Risk: Config is loaded at startup, so edge cases are unlikely in practice; but test coverage is incomplete
- Priority: Low (existing tests cover the main paths)

---

*Concerns audit: 2026-12-21*
