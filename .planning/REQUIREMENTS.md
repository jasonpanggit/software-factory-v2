# Requirements: Copilot CLI Software Factory

**Defined:** 2026-12-21
**Core Value:** A maintainer can nominate a well-scoped issue and see it carried through implementation, verification, review, and an accurately reported merge outcome.

## v0.1 Requirements

### Factory Pipeline

- [x] **PIPE-01**: A repository maintainer can nominate one eligible issue in a designated target repository for a factory run.
- [x] **PIPE-02**: The factory can process the nominated issue through intake, specification, implementation, and pull request creation using a Copilot CLI model available to the user's subscription.
- [x] **PIPE-03**: The factory runs the target repository's normal checks and obtains one independent code review for the proposed change before delivery.
- [x] **PIPE-04**: When required checks and review pass and repository policy permits, the factory merges the pull request without a routine human approval step and records the confirmed GitHub result.
- [x] **PIPE-05**: A failed required check or review is surfaced as a blocker and cannot be reported as a successful merge.

### Dashboard

- [x] **DASH-01**: The dashboard shows each job's current stage and status, its source issue and pull request, and the latest observable activity.
- [x] **DASH-02**: The dashboard shows check, review, merge, blocker, and artifact information for the job.
- [x] **DASH-03**: The dashboard reflects persisted job state as the run progresses and shows usage only when a reliable per-job source is available; otherwise it says usage is unavailable.

### Automated Validation and Models

- [x] **TEST-01**: An automated end-to-end validation can exercise the local Copilot CLI pipeline against a separate disposable GitHub repository and record the actual PR, check, review, merge, and dashboard outcomes.
- [x] **TEST-02**: Automated validation includes a failing-check case that confirms the change is not merged and the dashboard exposes the failure.
- [x] **TEST-03**: Validation reports distinguish PASS, FAIL, SKIP, and UNKNOWN; an unexecuted live test is never presented as passed.
- [x] **MODEL-01**: The factory uses an explicitly selected Copilot CLI model that is available to the user's subscription, reports the actual model selected, and does not silently substitute another model.

## v0.2 Requirements

The v0.1 requirements above remain verified against the recorded local proof;
that evidence does not establish Actions execution, cross-host controller
ownership, durable queue nomination, or generalized recovery. v0.2 is a
controlled proof for one GitHub.com target repository, not a production-
readiness claim. GitHub Enterprise Server compatibility is not claimed.

### Additional Hosts and Intake

- [ ] **HOST-01 — Hosted pipeline parity:** For one configured GitHub.com
  target, the established factory pipeline can run locally or through GitHub
  Actions, manually or from an eligible nomination. Both hosts preserve the
  same observable lifecycle, exact-head checks, independent review, and
  repository-policy-compliant merge; neither path bypasses approval or
  repository-policy gates. A unified read-only dashboard identifies the
  host and projects sanitized shared state. It distinguishes a successful
  empty read from unavailable or stale data and separates collector sync age
  from active-job liveness. **Status: Deferred (unmet)** for the local-first
  Phase 06 scope; future hosted acceptance requires a compliant Actions
  publication identity and normal required-check trigger path.
  If prerequisites prevent the normal checks or pipeline from operating,
  hosted parity remains blocked rather than passed.
- [ ] **HOST-02 — Controller and recovery:** A target has at most one active
  controller across local and Actions hosts; only that controller may claim
  work or initiate protected effects, and a competing host defers without
  dispatching model work or changing job, PR, check, or merge state.
  Per-controller concurrency is bounded and defaults to one; job failures do
  not stop unrelated jobs, while shared authority or repository-safety
  failures pause affected jobs. State revision/CAS alone is not an
  external-effect fence. Timeout, lease age, or heartbeat loss does not
  authorize takeover; ambiguous effects are not blindly replayed. Recovery
  remains **BLOCKED** until the previous dispatch path is fenced, delayed
  effects cannot land after transfer, and in-flight effects are reconciled.
  Publication attempts have unique identities; late writes are quarantined,
  and state genesis is explicit and never silently recreated after
  divergence or loss. Durable nominations use bounded, wake-up-only
  reconciliation; wake-up never grants controller authority. **Status:
  Deferred (unmet)** for the local-first Phase 06 scope; future multi-host
  acceptance requires external-effect fencing and safe recovery evidence.
- [ ] **INTAKE-01 — Maintainer nomination:** An authorized maintainer can
  explicitly request an eligible issue or nominate it for queued processing
  through the same authority, deduplication, controller-claim, lifecycle, and
  evidence rules. Actor and event   provenance identify the requester and exact request; duplicate or concurrent
  deliveries do not create duplicate jobs. Queue labels may aid discovery but
  do not grant authority. Edited events invalidate the nomination and require
  a new request. Permission uncertainty fails closed. Phase 04 records the
  post-start permission-loss policy; it is a design decision, not an
  implementation authorization. Re-check eligibility before each protected
  effect; on loss, pause future effects, reconcile in-flight operations, and
  require a fresh eligible nomination. Resume the same job only after all
  in-flight outcomes are confirmed; otherwise remain paused with UNKNOWN.
  If permission evidence cannot be bound to a protected effect, that effect
  class remains blocked. **Status: Deferred (unmet)** for the local-first
  Phase 06 scope; manual operator nomination does not establish durable
  request provenance, deduplication, or permission revalidation.

### Proof obligations and boundaries

- Offline verification must cover contention, stale revisions, state genesis
  and divergence, durable nominations, provenance and deduplication,
  permission denial, ambiguous effects and wake-ups, bounded retries,
  unique attempt identities, late-write quarantine, job-failure isolation,
  stale-head evidence, dashboard empty/stale/unavailable states, and v0.1
  regression behavior. Local fakes do not prove GitHub or Actions guarantees.
- A later separately authorized Gate B proposal must define the exact target,
  identities, models, permissions, usage, triggers, and permitted effects.
  Every live scenario reports PASS, FAIL, SKIP, or UNKNOWN; skipped or
  ambiguous outcomes are never reported as passes.
- No live model call, target-repository write, Actions run, or merge is
  authorized by these requirements. Gate A and Gate B remain separate
  decisions; earlier pilot grants do not carry over.

## Out of Scope

| Feature | Reason |
|---------|--------|
| Copilot App as the execution runtime | CLI is the selected execution surface. |
| Mechanical port of every upstream feature | The first goal is to prove the essential pipeline and dashboard, not reproduce all reference behavior. |
| GitHub Enterprise Server, a multi-repository hosted service, and production-readiness claims | v0.2 is bounded to a controlled proof for one GitHub.com target. |
| Unbounded automatic cross-host takeover or replay of uncertain effects | No qualified external-effect fence or recovery mechanism has been established. |
| Multiple extra specialist reviewers, broad model benchmarks, and a large fault-injection matrix | Defer until evidence from the controlled proof demonstrates a need. |

## Traceability

Every v0.1 requirement is assigned to exactly one phase in the initial roadmap.
See the [pipeline and dashboard verification](phases/02-single-issue-pipeline-dashboard/02-VERIFICATION.md)
and [end-to-end validation evidence](phases/03-automated-end-to-end-validation/03-VERIFICATION.md).

| Requirement | Phase | Status |
|-------------|-------|--------|
| PIPE-01 | Phase 2 | Verified |
| PIPE-02 | Phase 2 | Verified |
| PIPE-03 | Phase 2 | Verified |
| PIPE-04 | Phase 2 | Verified |
| PIPE-05 | Phase 2 | Verified |
| DASH-01 | Phase 2 | Verified |
| DASH-02 | Phase 2 | Verified |
| DASH-03 | Phase 2 | Verified |
| TEST-01 | Phase 3 | Verified |
| TEST-02 | Phase 3 | Verified |
| TEST-03 | Phase 3 | Verified |
| MODEL-01 | Phase 2 | Verified |

**Coverage:**
- v0.1 requirements: 12 total
- Mapped to phases: 12
- Unmapped: 0

### v0.2 Traceability

The v0.2 requirements below were originally assigned to Phase 6. The approved
local-first Phase 6 rebaseline does not accept them; they remain unmet and
deferred to a future planned scope. Phase 5 offline fixtures and the local
Phase 6 proof do not satisfy hosted or multi-host guarantees. The v0.2
multi-host milestone remains open.

| Requirement | Phase | Status |
|-------------|-------|--------|
| HOST-01 | Deferred (future scope unplanned) | **Deferred (unmet)**; local proof does not demonstrate hosted pipeline parity, a compliant Actions publisher, or the normal required-check trigger path |
| HOST-02 | Deferred (future scope unplanned) | **Deferred (unmet)**; local proof does not demonstrate cross-host exclusivity, external-effect fencing, or safe recovery |
| INTAKE-01 | Deferred (future scope unplanned) | **Deferred (unmet)**; manual operator nomination does not demonstrate durable request provenance, deduplication, or permission revalidation |

**v0.2 coverage:** 3 requirements total; 0 accepted by the local-first Phase 6
scope; 3 carried forward as unmet when v0.2 closed.

### v0.3 Traceability

v0.2 closed with HOST-01, HOST-02 and INTAKE-01 carried forward. v0.3 takes
INTAKE-01 and HOST-02 and defers HOST-01. Statuses below stay unmet until a
phase's verification accepts them; Phase 7 is design only and accepts nothing.

| Requirement | Phase | Status |
|-------------|-------|--------|
| INTAKE-01 | Phase 8 (offline local slice); Phases 8.2 and 9 reduced operator-run path | **Carried forward (unmet)** at the v0.3 close, 2026-12-30: one live run of the reduced path and local replay protection; no queued processing, controller claim or per-effect check on the live path |
| HOST-02 | Phase 8 (offline local slice) | **Carried forward (unmet)** at the v0.3 close, 2026-12-30: offline modules exist and no production path uses them; the cross-host part needs a second host |
| HOST-01 | Deferred beyond v0.3 | **Deferred (unmet)**; blocked pending an eligible Actions publication identity and the normal required-check trigger path |

**v0.3 coverage:** 3 requirements carried; 2 mapped to v0.3 phases; 1 deferred; 0 unmapped.

Phase numbering continues after the completed v0.1 phases. Existing dirty Phase
01–03 records are preserved in place and are not archived or moved.

## v0.4 Requirements — Single-Host Intake and Controller Safety

Approved by the maintainer on 2026-12-30 (scope "A", then "approve" on this list). This is a receipt of the
decision, not proof of identity, and it grants neither Gate A nor Gate B.

v0.4 takes INTAKE-01 as read for one machine and account, and splits HOST-02: HOST-03 to HOST-06 are its
single-host part. The rest of HOST-02 (cross-host and Actions-host exclusivity) stays **Deferred (unmet)** with
HOST-01. The INTAKE-01 and HOST-02 texts above are unchanged.

### Nomination and Intake

- [ ] **INTAKE-02**: A maintainer can nominate an issue with a new, unedited `/factory run` comment. It is
  admitted only if the comment re-read from GitHub matches, its author currently has write, maintain or admin
  permission, and the author is on the allowlist. Uncertainty refuses. The job records the requester and the exact
  comment. Labels grant nothing.
- [ ] **INTAKE-03**: An issue has at most one active or queued job on one machine and account, from any checkout.
  A second or repeated comment creates no job, and a used comment never admits again.
- [ ] **INTAKE-04**: After an issue's job ends, a maintainer can nominate the issue again with a new comment.
- [ ] **INTAKE-05**: A nomination that finds no free slot is queued, then re-validated and admitted oldest first.
  It does not expire only because it waited.
- [ ] **INTAKE-06**: Before each protected effect the controller makes (model launch, push, pull-request
  creation, ready, merge, check or status publication), the comment and eligibility are re-checked. On loss or
  uncertainty nothing more is sent and the job pauses.
- [ ] **INTAKE-07**: A paused job resumes only from a fresh eligible comment after every in-flight outcome is
  confirmed, with no second job or slot.

### Single-Host Controller Safety

- [ ] **HOST-03**: Only one controller at a time acts on a target on one machine and account, covering every run,
  including ordinary runs without a nomination. A second one defers without launching a model or changing job,
  pull-request, check or merge state.
- [ ] **HOST-04**: Concurrency is bounded and defaults to one. A job-local failure does not stop other jobs; a
  shared-state or repository-safety failure pauses all affected jobs.
- [ ] **HOST-05**: After a crash, restart or replacement, nothing takes over until the previous process is ruled
  out, and elapsed time never authorizes it. Nothing is blindly replayed: each in-flight effect is confirmed by
  read-back or stays UNKNOWN, late results are quarantined, and retries of confirmed pre-dispatch failures have a
  limit that survives restart.
- [ ] **HOST-06**: Safety state lives outside the checkout, with a separate durable record that it exists. If it
  is lost or unreadable, or a failure cannot be recorded, the factory stays stopped and never starts afresh.

### Operator Control, Visibility and Enforcement

- [ ] **OPER-01**: The operator can clear a pause, including one covering several jobs, by a logged action once
  the effects of those jobs are confirmed.
- [ ] **OPER-02**: The operator can abandon a job that will never finish (failed, merged by hand, interrupted, or
  stuck UNKNOWN) by a logged action. The issue can then be nominated again under new job and branch identities.
- [ ] **DASH-04**: The dashboard shows each nominated job as running, queued, paused with its reason, or UNKNOWN.
- [ ] **SAFE-01**: Every command that can act on the target is listed, and each one applies these checks or
  refuses.
- [ ] **SAFE-02**: A run records the exact version of every module that enforces these checks, and refuses if one
  changed.

### v0.4 Accepted Points (maintainer, 2026-12-30)

- The allowlist is a file of numeric GitHub user IDs outside the repository, owned and edited by the maintainer
  (settles P-08).
- Under P-03, a request from an abandoned job could still land late on its old branch or pull request.
- Effects inside a model role's own process are checked only before and after the launch and stay UNKNOWN (P-04).
- INTAKE-01 is accepted only with offline evidence for INTAKE-02 to INTAKE-07 and the other requirements above,
  plus live evidence under a separate Gate B for what fakes cannot show. Without it, those parts close as UNKNOWN.

### v0.4 SAFE-01 Clarification (maintainer, 2027-01-02)

Approved by the maintainer ("approve the wording"). This is a receipt of the decision, not proof of identity. It
narrows what the SAFE-01 line above claims; that line is unchanged and this accepts nothing.

"Command" means a factory workflow entry point listed in README.md that changes GitHub, a job's source worktree or
Git refs, or launches a model or branch code. For a nomination job, the checks include its comment, author
eligibility and controller checks. For label jobs, controller checks apply; the queue excludes issues held by intake
and creation refuses them (D-02). Unmarked nominated-pipeline jobs are refused further launches and mutations,
except permitted read-back, reconciliation and approved abandon (D-17).

SAFE-01 does not cover local factory configuration, records, locks or diagnostic scratch files, even within the
checkout; direct use of `factory/checks.sh` or the general-purpose `scripts/factory-python.sh`; the orchestrator's
own GitHub writes and agent spawns; a role's own tools, including a label builder's push and pull request; branch
code run by checks; or Git and Copilot hooks. These limits and utility scripts must be listed in README.md. SAFE-01
applies only on activated accounts using checkouts containing Phase 12 (L1).

### v0.4 Out of Scope

| Feature | Reason |
|---------|--------|
| Cross-host and Actions-host exclusivity (rest of HOST-02), HOST-01 | No second host or eligible Actions publisher. |
| Automatic discovery of comments (webhook, polling, scheduled daemon) | The operator runs a command. |
| Protection against the same OS user, another HOME or another user | Outside a single-account proof. |
| Existing dashboard defects, subprocess error output | Not needed to meet these requirements. |
| Production-readiness claims | v0.4 is a controlled single-host proof. |

### v0.4 Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| INTAKE-02 | Phase 12 | Pending (unmet) |
| INTAKE-03 | Phase 12 | Pending (unmet) |
| INTAKE-04 | Phase 12 | Pending (unmet) |
| INTAKE-05 | Phase 12 | Pending (unmet) |
| INTAKE-06 | Phase 12 | Pending (unmet) |
| INTAKE-07 | Phase 12 | Pending (unmet) |
| HOST-03 | Phase 11 | Pending (unmet) |
| HOST-04 | Phase 11 | Pending (unmet) |
| HOST-05 | Phase 11 | Pending (unmet) |
| HOST-06 | Phase 10 | Pending (unmet) |
| OPER-01 | Phase 11 | Pending (unmet) |
| OPER-02 | Phase 11 | Pending (unmet) |
| DASH-04 | Phase 12 | Pending (unmet) |
| SAFE-01 | Phase 12 | Pending (unmet) |
| SAFE-02 | Phase 12 | Pending (unmet) |

**v0.4 coverage:** 15 requirements total; 15 mapped to Phases 10–12, each to exactly one; 0 unmapped. Phase 13 (conditional) maps none.

---
*Requirements defined: 2026-12-21*
*Last updated: 2026-12-30 with the v0.4 requirements*
