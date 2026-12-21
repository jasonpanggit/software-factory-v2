# External Integrations

**Analysis Date:** 2026-12-21

> **Status note:** Per `PORTING-GAPS.md` and `MODEL-MAPPING.md`, no live model
> call or GitHub mutation has actually been executed from this toolkit as
> shipped — all integration points below are **coded call sites**, confirmed
> by reading source, not observed network traffic. Treat "integration"
> claims as "this code is written to call X," not "X has been validated end
> to end."

## APIs & External Services

**Source control / issue tracking:**
- GitHub (via `gh` CLI, not a REST/GraphQL SDK) - issue fetch/comment/label, PR create/view/merge/close
  - Call sites: `factory/bin/job` functions `gh()`/`gh_json()` wrap `subprocess.run(["gh", ...])`; also `factory/bin/doctor --repo` (`gh auth status`, `gh repo view`)
  - Auth: relies on the operator's already-authenticated `gh` session; no token or credential is read/stored by this code
  - Scopes used: `issue view/list/edit/comment`, `pr view/list/create/merge/close/ready`, `api user`, `repo view`

**AI model execution:**
- GitHub Copilot CLI (`copilot` binary) - the actual code-generation/reasoning backend for every pipeline role (intake, spec-writer, builder, approver, 4 reviewer types)
  - Call site: `factory/bin/dispatch::command()` builds `["copilot", "--agent", f"factory-{role}", "--model", model, "--usage-output-file", str(usage), "-i", prompt]`
  - This is the only script that actually shells out to `copilot`; the primary pipeline path described in `SKILL.md` assumes the orchestrator (a live Copilot session) spawns role agents through an in-client "custom agent task" tool, not through `dispatch`. `dispatch` is an explicit CLI-only single-role fallback.
  - Model IDs are configured in `factory/config.json` (`gpt-6.2-sol`, `claude-sonnet-5.5`, `claude-haiku-5.5`); `_config.py` rejects legacy Claude aliases (`fable`/`opus`/`sonnet`/`haiku`) to prevent accidental upstream-era config leaking through.
  - No account/entitlement check is performed — `doctor` explicitly prints "Model access is NOT verified; check /model."

## Data Storage

**Databases:**
- None.

**File Storage:**
- Local filesystem only. All job state lives under `factory/jobs/<job-id>/` (gitignored — see `.gitignore`: `/factory/jobs/`), including `job.json`, `issue.md`, `intake.md`, `spec.md`, `build.md`, `round-<N>/checks.md`, `round-<N>/review-<r>.md`, `decision.md`, `feedback-<k>.md`, `rejection.md`, `usage/*.json`.
- Git worktrees under `.worktrees/<job-id>/` (also gitignored) hold the actual code checkout per job branch (`factory/bin/job` `advance()`, stage `intake → spec`: `git worktree add -b <branch> <worktree> origin/<base>`).

**Caching:**
- None.

## Authentication & Identity

**Auth Provider:**
- Delegated entirely to the operator's local `gh` CLI session and local Copilot CLI/App login. No custom auth code exists.
- `factory/bin/job::operator()` resolves "the GitHub user running the factory" via `gh api user --jq .login` — used to attribute feedback/rejection authorship and to distinguish trusted issue commenters (author + operator) from untrusted ones when building `issue.md`.

## Monitoring & Observability

**Error Tracking:**
- None. Errors are raised as Python exceptions (`Refused`, `ValueError`) and printed to stderr with a `die()` helper, then `sys.exit`.

**Logs:**
- Gate run output is captured and written to `round-<N>/checks.log` (full) and summarized into `round-<N>/checks.md` (last 80 lines + verdict) by `factory/bin/gate`.
- Per-role Copilot usage exports are written to `factory/jobs/<job-id>/usage/<timestamp>-<role>-round-<N>.json` via `copilot --usage-output-file` (`factory/bin/dispatch`), but nothing in the codebase parses or aggregates these files; `job.json["cost_usd"]` is hardcoded `None` with a comment explaining no cross-client per-job dollar figure is derivable (`factory/bin/job::sync()`).

## CI/CD & Deployment

**Hosting:**
- None — this toolkit is not deployed anywhere; it runs locally inside the target repository's own working copy.

**CI Pipeline:**
- None detected in this repo (no `.github/workflows/` directory present). `factory/checks.sh` is a local-only self-check (`python3 -m unittest discover`), explicitly documented as a placeholder to be replaced by the installing project's real CI-equivalent checks.

## Environment Configuration

**Required env vars:**
- None read directly by the Python scripts (no `os.environ` usage found in `factory/bin/*`). All configuration is file-based (`factory/config.json`).
- Indirect requirement: `gh` and `copilot` CLIs must already be authenticated in the shell environment that invokes these scripts (not configured by this repo).

**Secrets location:**
- Not applicable — no secrets are stored, read, or templated by this codebase. `.gitignore` excludes only runtime job data and worktrees, not credentials.

## Webhooks & Callbacks

**Incoming:**
- None.

**Outgoing:**
- None (no webhook posting). All GitHub interaction is synchronous `gh` CLI calls initiated by the local orchestrator loop, not event-driven callbacks.

## Local Dashboard (not a service integration, included for completeness)

- `factory/dashboard.html` (681 lines, static HTML/JS) is intended to be served locally and read `factory/jobs/*/job.json` files directly from disk/via a local HTTP server (per `README.md`: `python3 -m http.server 8000 --bind 127.0.0.1`). It is explicitly documented as never to be exposed publicly. Its internal data-loading mechanics were not traced line-by-line in this pass.

---

*Integration audit: 2026-12-21*
