# Requirements: Copilot CLI Software Factory

**Defined:** 2026-12-21
**Core Value:** A maintainer can nominate a well-scoped issue and see it carried through implementation, verification, review, and an accurately reported merge outcome.

## v1 Requirements

### Factory Pipeline

- [ ] **PIPE-01**: A repository maintainer can nominate one eligible issue in a designated target repository for a factory run.
- [ ] **PIPE-02**: The factory can process the nominated issue through intake, specification, implementation, and pull request creation using a Copilot CLI model available to the user's subscription.
- [ ] **PIPE-03**: The factory runs the target repository's normal checks and obtains one independent code review for the proposed change before delivery.
- [ ] **PIPE-04**: When required checks and review pass and repository policy permits, the factory merges the pull request without a routine human approval step and records the confirmed GitHub result.
- [ ] **PIPE-05**: A failed required check or review is surfaced as a blocker and cannot be reported as a successful merge.

### Dashboard

- [ ] **DASH-01**: The dashboard shows each job's current stage and status, its source issue and pull request, and the latest observable activity.
- [ ] **DASH-02**: The dashboard shows check, review, merge, blocker, and artifact information for the job.
- [ ] **DASH-03**: The dashboard reflects persisted job state as the run progresses and shows usage only when a reliable per-job source is available; otherwise it says usage is unavailable.

### Automated Validation and Models

- [ ] **TEST-01**: An automated end-to-end validation can exercise the local Copilot CLI pipeline against a separate disposable GitHub repository and record the actual PR, check, review, merge, and dashboard outcomes.
- [ ] **TEST-02**: Automated validation includes a failing-check case that confirms the change is not merged and the dashboard exposes the failure.
- [ ] **TEST-03**: Validation reports distinguish PASS, FAIL, SKIP, and UNKNOWN; an unexecuted live test is never presented as passed.
- [ ] **MODEL-01**: The factory uses an explicitly selected Copilot CLI model that is available to the user's subscription, reports the actual model selected, and does not silently substitute another model.

## v2 Requirements

### Additional Hosts and Intake

- **HOST-01**: The same verified pipeline can run through GitHub Actions as well as locally.
- **HOST-02**: Each installation has at most one active controller per target repository; that controller can coordinate multiple jobs, while a competing host defers safely.
- **INTAKE-01**: The factory supports explicit job requests and a maintainer-nominated issue queue for one target repository.

## Out of Scope

| Feature | Reason |
|---------|--------|
| Copilot App as the execution runtime | CLI is the selected execution surface. |
| Mechanical port of every upstream feature | The first goal is to prove the essential pipeline and dashboard, not reproduce all reference behavior. |
| Multiple specialist reviewers, broad model benchmarks, and a large fault-injection matrix | Defer until the lean end-to-end proof provides evidence of need. |
| GitHub Actions execution in the first proof | Validate the local pipeline first; Actions remains a later requirement. |
| A multi-repository hosted service | Each eventual installation targets one repository. |

## Traceability

Every v1 requirement is assigned to exactly one phase in the initial roadmap.

| Requirement | Phase | Status |
|-------------|-------|--------|
| PIPE-01 | Phase 2 | Pending |
| PIPE-02 | Phase 2 | Pending |
| PIPE-03 | Phase 2 | Pending |
| PIPE-04 | Phase 2 | Pending |
| PIPE-05 | Phase 2 | Pending |
| DASH-01 | Phase 2 | Pending |
| DASH-02 | Phase 2 | Pending |
| DASH-03 | Phase 2 | Pending |
| TEST-01 | Phase 3 | Pending |
| TEST-02 | Phase 3 | Pending |
| TEST-03 | Phase 3 | Pending |
| MODEL-01 | Phase 2 | Pending |

**Coverage:**
- v1 requirements: 12 total
- Mapped to phases: 12
- Unmapped: 0

The v2 requirements (HOST-01, HOST-02, INTAKE-01) remain deferred and are intentionally not included in the v1.0 roadmap.

---
*Requirements defined: 2026-12-21*
*Last updated: 2026-12-21 after vertical-MVP roadmap revision*
