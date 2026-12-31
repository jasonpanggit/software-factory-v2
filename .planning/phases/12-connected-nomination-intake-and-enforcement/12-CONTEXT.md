# Phase 12: Connected Nomination Intake and Enforcement - Context

**Gathered:** 2026-12-31
**Status:** Ready for planning. Q-1 to Q-4 were settled later the same day (D-15 to D-18). No Gate A or Gate B is open.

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

### Decided 2026-12-31, later (delegated) — supersedes "Open" above
Maintainer instruction: "recommend and use rubber-duck review agent to review to decide for me". The agent drafted
recommendations; an independent rubber-duck agent returned CHANGE on all four; its rules are adopted below. These
are delegated design decisions: not Gate A, not approval of any test edit, not live authority. No test was run.

- **D-15 (Q-1, activation and the grant runner):**
  - Phase 12 has one explicit, account-wide activation, under an exclusive controller fence, with a durable
    activation witness and store genesis. All affected commands switch together.
  - Before activation the Phase 12 path is inactive and its safety criteria are unmet; behavior is as today. It is
    not a protected mode, and tests that never activate are no evidence that the activated path is safe.
  - After activation, missing, partial or unreadable activation state refuses and never falls back.
  - Comments created at or before the activation cutoff, including the skew margin, are refused.
  - After activation, `nominate` and every protected step of a nomination-bound grant refuse, including grants
    bound earlier. The new path keeps an equivalent admission and action binding without reopening that runner.
  - Ordinary grants then cannot create or advance an unmarked nominated-pipeline job, so **the sandbox grant
    runner can no longer create jobs**. Label runs keep the D-02 limit.
- **D-16 (Q-2, receiving comments):**
  - `/factory single <n>` reads only that issue's comments, with complete, bounded pagination; an incomplete or
    ambiguous read refuses. No repository scan.
  - Candidates are processed by creation time, then comment ID. The listing is only a pointer: each comment is
    re-fetched and validated (exact, unedited, author, issue, current eligibility).
  - Authorized dispositions are recorded atomically. Invalid, unauthorized, stale and uncertain requests get a
    bounded audit rejection and no tombstone.
  - Durable, skew-aware cutoffs apply for activation, the previous job's confirmed end or abandonment, a rejected
    form and the current pause. A comment before, or ambiguous against, the relevant cutoff never starts or
    resumes work. An otherwise authorized in-window obsolete or duplicate request is consumed as
    `IGNORED_DUPLICATE`.
  - A fresh eligible comment on a paused job takes the resume path, outside the queue and with no new slot.
  - Queue order is durable receipt order. O-08 is fixed so an arrival cannot overtake a queued entry.
- **D-17 (Q-3, work without a comment, after activation):**
  - `job create --nominated` and the grant runner's non-comment create refuse unless they enter the connected,
    durable admission path.
  - `job retry` cannot create a second nomination-bound attempt: abandon and nominate again.
  - Existing unmarked nominated-pipeline jobs get no further model launch or mutation (including candidate,
    sandbox injection, runner check, publish and merge). Read-only inspection, outcome reconciliation and approved
    abandon remain. No marker is manufactured for them.
  - Marked jobs can still recover under D-12.
- **D-18 (Q-4, finishing a job):**
  - After an exact-head `APPROVE` with `auto_merge` true, the factory writes the bound merge approval and runs
    `merge-nominated`; the per-job form must then say explicitly that it authorizes unattended ready and merge.
  - With `auto_merge` false, a second form shows the PR, exact head, checks, review and decision; only approval
    runs `merge-nominated`. Evidence and nomination authority are re-checked before each effect.
  - Rejecting that form leaves the job held and offers abandon. It neither merges nor abandons by itself.
  - `ESCALATE` never authorizes a merge: the job is held for the operator or abandoned.
  - A held job keeps its slot, so at concurrency 1 queued work waits.
  - A PR merged by hand stays merged; abandon closes the job and does not record a factory merge.

**Correction to D-11 (2026-12-31):** an unmarked job is not necessarily a label job; the grant runner also creates
nominated-pipeline jobs without the marker. D-11 applies to any finished unmarked job.

**For the plan to close or bound, and show at plan review:**
- Older code in another checkout does not know about activation, and a new controller claim there re-pins its own
  code. This limits "from any checkout" (INTAKE-03, SAFE-01, SAFE-02). Agent's unverified idea: activation raises
  the existence record's `version`, which Phase 10 and 11 code reads as unreadable and stops on; code older than
  Phase 10 would still not. If the plan can only narrow a requirement, ask the maintainer.
- Until activation, none of the Phase 12 protections apply. Requiring them without activation would need approval
  to change existing tests (at least `tests/test_nomination_run.py` and `tests/test_factory.py`; full set unknown).
- A job held for a merge decision or after `ESCALATE` has no reason in the D-09 set, and a started admitted job
  cannot move to `needs-human`. DASH-04 must not show it as running.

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
