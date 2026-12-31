# Phase 12: Connected Nomination Intake and Enforcement - Context

**Gathered:** 2026-12-31
**Status:** Gathered, with four points open (Q-1 to Q-4). Settle them before planning. No Gate A or Gate B is open.

<domain>
## Phase Boundary

A maintainer's `/factory run` comment enters one durable, deduplicated intake on the path that runs, is re-checked
before every protected effect, and cannot be bypassed by another command or a changed module. Requirements:
INTAKE-02 to INTAKE-07, DASH-04, SAFE-01, SAFE-02. Open items: O-08, O-11, O-13, and O-10 (added by D-09).

</domain>

<decisions>
## Implementation Decisions

The maintainer's answers in forms on 2026-12-31. They are receipts, not proof of identity, and they are not Gate A.

### Run path
- **D-01:** Nomination comments go through the factory session with `dispatch`, `job publish` and
  `job merge-nominated` (the `/factory single` path), connected to the store, queue and checkpoint. —
  **Reversibility:** costly — the skill, job commands, approvals and test setup are built around it.
- **D-02:** Label runs stay. Every other path refuses an issue the nomination intake holds. Label runs apply no
  nomination checks, and the builder pushes inside its own process: a named SAFE-01 limit.
- **D-03:** One approval form per admitted job covers model calls, writes and publish. Merge follows `auto_merge`.
  **Consequence to show at plan review (not in the form):** the publish and merge approval files bind the exact
  candidate head, which does not exist when the form is answered, so the factory writes them for a head the
  maintainer did not see.
- **D-04:** The factory runs the project's checks. The builder gets no shell permission.

### Admission
- **D-05:** The factory proposes risk and surfaces; the maintainer confirms them in the per-job form. This settles
  P8-D1 for Phase 12.
- **D-06:** A comment older than 7 days when first received is refused. The age is not applied to time spent
  queued. Tombstone retention must outlive this window plus the clock-skew margin (AC-302).
- **D-07:** The oldest queued nomination is admitted automatically at session start and when a job finishes.
- **D-08:** Rejecting the per-job form closes that nomination. A new comment is needed to try again.

### Pauses and repeat nominations
- **D-09:** O-10 is added to Phase 12. The fixed pause reasons are: comment edited or deleted; author no longer
  permitted or allowlisted; GitHub check unavailable or unclear; an effect's outcome unconfirmed; shared safety
  pause; factory code changed.
- **D-10:** Resuming needs a fresh eligible comment and one approval form that shows the pause reason.
- **D-11:** A finished job without the nomination marker (a label job) allows a new job only when the maintainer
  approves it in the per-job form, which names the finished job. Without that approval the comment is ignored, so
  the existing MD-1 test stays.
- **D-12:** After enforcing code changes, an in-progress nominated job may resume with a fresh comment and
  approval; the run records the new version.

### Dashboard
- **D-13:** Factory commands write a status file that the existing page reads, shown with its "as of" time. It is a
  view only and never authority. No new server.
- **D-14:** A queued or paused entry shows the issue, comment link, requester, state, queue position or pause
  reason, and since when. Anything unreadable shows UNKNOWN.

### Carried forward, not re-asked
- One machine, account and target repository (Phase 11 D-06). Concurrency defaults to one; a paused job holds its
  slot (P-05).
- Queued nominations are admitted oldest first, never overtaken (so O-08 must be fixed) and never expire only
  because they waited (INTAKE-05, P-06).
- A job resumes only from a fresh eligible comment after every in-flight outcome is confirmed, with no second job
  or slot (INTAKE-07). Restored permission alone does not resume it.
- The allowlist is a maintainer-owned file of numeric GitHub user IDs outside the repository (P-08).
- Effects inside a role's own process are checked before and after the launch and otherwise stay UNKNOWN (P-04).
- Resume headroom is reserved at the tombstone ceiling (P-01).
- Automatic discovery of comments (webhook, polling, daemon) is out of scope.
- Operator actions are approved in a form and run for the maintainer. The maintainer does not run commands.

### Open — NOT decided by the maintainer
The maintainer was unavailable to the form for Q-1. Q-2 to Q-4 were found while writing this record and not asked.
Each "proposed" line is the agent's suggestion only. Ask in a form before planning.

- **Q-1: the sandbox-only grant runner (`factory/bin/nominate`).** Proposed: keep it sandbox-only and have it
  refuse issues the new intake holds. Risk: it could still run a comment the new intake never recorded, which may
  not meet SAFE-01 or success criterion 1. The alternative, retiring its comment route, changes existing tests and
  needs approval. Either way, a comment consumed on one route must never admit on the other.
- **Q-2: how a comment is received.** Proposed: the operator names the issue and the factory reads that issue's
  comments. It does not scan the repository.
- **Q-3: `job create --nominated` without a comment.** Existing tests use it. Proposed: unchanged for issues the
  intake does not hold, recorded under the D-02 limit.
- **Q-4: finishing a job when `auto_merge` is false (the default).** An admitted job merged by hand never becomes
  terminal (O-22), so abandon is its only exit today. No proposal; settle with D-03.

### the agent's Discretion
- Store limits (retention, tombstone ceiling and headroom, audit retention) and queue-pass bounds: declare them in
  the plan and show them at plan review.
- Command, file and status-file names and formats; how a session builds the admission `cmd_create` requires; how
  O-08 is fixed in the store.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope and requirements
- `.planning/ROADMAP.md` — Phase 12 goal, success criteria, notes and the existing-test conflicts
- `.planning/REQUIREMENTS.md` — INTAKE-02 to INTAKE-07, DASH-04, SAFE-01, SAFE-02, v0.4 accepted points and
  out-of-scope list
- `specs/003-durable-intake-controller-safety/spec.md` — AC-301 to AC-305, AC-314, AC-316, AC-317

### Earlier design and open items
- `.planning/phases/07-design-readiness/07-DECISIONS.md` — DR-01 to DR-04, DR-13, P-01 to P-08
- `.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md` — O-08, O-10, O-11, O-13, O-16, O-20,
  O-22, the Phase 08.2, 10 and 11 status sections and the 2026-12-31 handoff correction
- `.planning/phases/08.2-operator-run-nomination-path-and-dashboard-view/08.2-RUNBOOK.md` — the grant runner and
  its limits

### Phase 11 handoff
- `.planning/phases/11-single-host-controller-safety-and-operator-exits/11-CONTEXT.md` — controller session,
  takeover, abandon
- `.planning/phases/11-single-host-controller-safety-and-operator-exits/11-REVIEW.md` — finding 7 and the accepted
  limits
- `.planning/phases/11-single-host-controller-safety-and-operator-exits/11-VERIFICATION.md` — `gaps_found`;
  OPER-02 is not accepted before Phase 12
- `.planning/STATE.md` — gates, blockers, position

### Rules
- `.github/instructions/factory-python.instructions.md`
- `.github/instructions/planning.instructions.md`
- `.github/skills/factory/SKILL.md` — `/factory run`, `/factory single`, approvals and controller session

</canonical_refs>

<code_context>
## Existing Code Insights

Read on 2026-12-31 at `3992f18`; no test was run.

### Reusable Assets
- `_nomination_provenance.validate_event`, `_nominated_comment` (`Source`, `allowlisted`): comment re-fetch,
  permission and allowlist checks.
- `_nomination_store.NominationStore`, `_nomination_queue` (`receive`, `wake_up`), `_nomination_authority`,
  `_effect_checkpoint`, `_recovery_gate`: built, used only by tests.
- `job publish` and `job merge-nominated` already call `effect_checkpoint` around their effects.

### Constraints found in the code
- `cmd_create` refuses a nomination without the admission path (`active_action`: a grant-runner run, action and
  grant). `test_nomination_requires_admission_path` in `tests/test_nomination_tracer.py` pins the refusal. Path A
  must supply that admission or ask for a test change.
- Nothing calls `configure_gate` or the checkpoint's `configure`.
- `dispatch.role_launch_boundary` calls the launch checkpoint only under `git_guard_active()`, so a path A launch
  skips it (O-13).
- `store.admit` can admit a new arrival ahead of an older queued record (O-08).
- The authority records one generic pause reason (O-10).
- The dashboard page reads only under `factory/jobs/`; queued nominations have no job folder.
- `job candidate` accepts a `BLOCKED` builder report only with a runner check approved with
  `blocked_checks_only`. D-04 has to fit that guard.

### Handoff Phase 12 must carry out
- Create the store header by an explicit logged action, set production limits, build the store with
  `genesis_check` and the safety-state root, give the registry its genesis id and register the command lock for the
  store's claim check (`08-OPEN-ITEMS.md`, 2026-12-31 correction; O-16).
- Abandon must settle the store record of a pending admitted-unpublished attempt and start retention for a missing
  or unreadable job (O-22 Phase 11 entry; review finding 7).

### Existing tests to watch (none approved for change in Phase 12)
- `tests/test_nomination_tracer.py`: the admission-path refusal and MD-1.
- `tests/test_nomination_imports.py`: who may import Phase 8 modules, and no acceptance source inside them. Placing
  code where the scan does not look is not a way around it (ROADMAP).
- `tests/test_recovery_gate.py`: the resume write path has only the gate as caller.
- `tests/test_nomination_run.py`: pins the grant runner's re-check set and its dashboard text (matters for Q-1).

</code_context>

<specifics>
## Specific Ideas

The maintainer approves or rejects in forms.

`state-setup` has not been run against the real HOME. It still needs its own approval.

</specifics>

<deferred>
## Deferred Ideas

- Moving label-run push and pull-request creation into `job` commands (path C), which would remove the D-02 limit.

</deferred>

---

*Phase: 12-Connected Nomination Intake and Enforcement*
*Context gathered: 2026-12-31*
