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

---
*Requirements defined: 2026-12-21*
*Last updated: 2026-12-23 after v0.2 roadmap creation*
