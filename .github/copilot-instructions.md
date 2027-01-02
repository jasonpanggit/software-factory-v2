# Copilot CLI Software Factory

A GitHub Copilot CLI software factory: a maintainer nominates an issue and it is implemented, checked,
independently reviewed and merged, with the outcome shown on a local dashboard. Python 3.10+ standard library,
Bash and one static HTML page. No third-party packages.

## Where to look (read on demand, do not paste into prompts)

- Current phase, gates and blockers: `.planning/STATE.md`
- Requirements and roadmap: `.planning/REQUIREMENTS.md`, `.planning/ROADMAP.md`
- Architecture and stack maps: `.planning/codebase/ARCHITECTURE.md`, `.planning/codebase/STACK.md`
  (verify against the code; they can lag)
- Factory operation: `README.md`, `.github/skills/factory/SKILL.md`
- Source: `factory/bin/` (CLIs and modules), tests: `tests/`

## Sessions

- One top-level session per milestone. It runs `/gsd-new-milestone` and is the parent of that milestone's phase sessions.
- One session per phase, created directly under the milestone session: not under an earlier phase session and not detached.
- A phase session carries its phase from discussion to merge. Do not open new sessions for each plan, task or review round unless the maintainer asks.
- Before switching sessions, commit the records the next one needs and name the branch or commit that holds them.
- Start the next milestone's session after the previous milestone's closing records are merged into `master`.

## Commands

- Full offline suite: `python3 -B scripts/run-tests-parallel.py` (each shard gets its own temporary HOME;
  about 12 to 17 minutes on macOS, so use a timeout of at least 1800 s). Serial:
  `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B tests/real_home_guard.py` (about 31 minutes).
- While developing, run only the affected modules: `python3 -B scripts/run-tests-parallel.py <module> ...` or
  `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -q <module>`
- CI runs the full suite on every pull request (`.github/workflows/offline-tests.yml`).

## Gates

- Implementation needs the maintainer's explicit Gate A approval after plan review, and permits only local code
  and offline verification. Model calls by the factory, sandbox writes and live validation need a separate Gate B
  and every live item in the current phase's readiness record resolved. `.planning/STATE.md` records which gates
  are granted.
- Before implementing, confirm requirements from the approved spec or the maintainer and verify the facts the
  change depends on. If either is unresolved, stop the affected change. Approval does not turn an unverified
  claim into a fact.
- Do not treat a proposal, peer recommendation or earlier approval as authority for new scope or a live action.
- Use only models available through the user's Copilot subscription; treat model equivalence as unproven.
- Change files through a GSD command (`/gsd-fast`, `/gsd-quick`, `/gsd-debug`, `/gsd-execute-phase`) unless the
  maintainer says otherwise. Read-only work and audits need none.
- `factory/jobs/**/job.json` is written only by `factory/bin/job`.
- Existing test files are evidence: do not edit or weaken them to make a change pass.

## Credential-safe reviews and diagnostics

- Never dump the environment, git configuration, authentication output or raw session logs, even filtered by
  token name. Copilot can store credentials under keys without `TOKEN` in the name.
- Repeat this restriction in every review or diagnostic handoff, including reviewers that do not load
  repository instructions. Give them only the files and sanitized evidence they need.
- Capture a command's output before it reaches the tool result and emit only allowlisted facts; on failure emit
  a fixed category. Never fabricate credentials, environment values, test inputs or command output to test or
  bypass a diagnostic. Use an authorized real input or report the check as blocked.
- Credential and account verification stays with the operator or designated runner.
- If a credential appears in output: stop using it, keep live work paused, do not quote or reopen it and do not
  delete the active transcript. Report its type and location without the value, and get targeted revocation and
  fresh account verification before resuming.

## Evidence and blockers

- Separate verified facts, inferences and unknowns. Treat summaries, handoffs and plans as leads to verify.
- Trace material requirements to the user, approved requirements, policy, established contract or a necessary
  technical constraint. Plans and reviewer recommendations do not authorize additional scope.
- Distinguish requirements, engineering decisions, assumptions, optional recommendations and unknowns. Verify
  material assumptions; search current source for existing capability before proposing implementation.
- An explicit user correction supersedes an earlier assumption within its stated scope; re-read it after
  context recovery.
- Before saying something is missing or recoverable, inspect the exact checkout it refers to. An escrowed or
  archived item is not missing.
- Track a job's outcome, queue membership, activity and effect on future work separately. `UNKNOWN` is neither
  "still running" nor "safe to repeat".
- A blocker must be verified, affect an authorized action and name the required prerequisite and missing
  evidence. Check whether the prerequisite exists, consider supported alternatives, attempt authorized
  remediation and continue unaffected work. A precaution or agent recommendation is not a prerequisite.

## Continuation and decisions

- Continue authorized work through verification and review without asking to continue.
- Make routine reversible engineering decisions autonomously. Ask only for a genuine material ambiguity or
  missing authority; do not add process or artifacts unless required by the approved objective.
- When a decision is needed, present it in the client's question form in the same turn: recommended choice,
  scope, exclusions, consequences and a reject option. One decision field; no comment field. An unanswered or
  declined form is not approval; with no form available, ask in text and do not act.
- One bounded proposal may cover related work. Gate A, Gate B and action-specific approvals stay separate.
- Factory jobs follow the factory's routed reviewers and configured rounds. Other development gets one
  independent review and one re-check. Unresolved blocking findings mean the work is not complete: report them.
- After context recovery, inspect the exact checkout, current state and working tree before relying on prior
  summaries. Report only checks actually run; model-reported verification is not deterministic evidence.
