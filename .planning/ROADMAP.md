# Roadmap: Copilot CLI Software Factory

## Overview

The v1.0 milestone proves one maintainer-nominated issue through a local Copilot CLI factory run against a separate disposable GitHub repository, with the target repository's checks, one independent code review, policy-permitted automatic merge, and a dashboard that reports persisted progress and actual outcomes. The current prototype and mocked tests are not proof of live behavior. The first phase is planning, specification, and validation-readiness only; implementation and all live model or target-repository activity are gated on explicit user review and authorization. GitHub Actions, issue-queue intake, and multi-controller/multi-job coordination remain v2 scope and are not phases in this roadmap.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [ ] **Phase 1: Planning & Validation Readiness** - Produce the detailed Spec Kit plan and an explicit authorization/readiness gate; no implementation or live activity.
- [ ] **Phase 2: Single-Issue Local Pipeline** - Deliver one issue through Copilot CLI intake, build, target checks, independent review, and conditional automatic merge.
- [ ] **Phase 3: Observable End-to-End Proof** - Show persisted real outcomes in the dashboard and validate the success and failing-check paths against the disposable repository.

## Phase Details

### Phase 1: Planning & Validation Readiness
**Goal**: As a maintainer, I want a run plan and readiness gate, so that execution waits for my authorization.
**Mode**: mvp
**Depends on**: Nothing (first phase)
**Requirements**: None — this is a planning and readiness prerequisite, not a product implementation phase.
**Success Criteria** (what must be TRUE):
  1. The maintainer can review a Spec Kit feature specification and implementation tasks covering the approved one-issue local pipeline, repository checks, one independent review, conditional merge, model selection, dashboard evidence, and failure validation.
  2. The maintainer can inspect a readiness record that identifies the separate disposable repository, target identity and visibility, test identities, permissions and repository protections, subscription-available Copilot CLI model, and authorized usage limit; unresolved items are visibly marked as blockers.
  3. The plan makes the stop/go boundary explicit: no implementation, live model call, or test-repository write starts until the detailed plan has been reviewed and the target, identities, permissions, repository policy, and usage limit are resolved and explicitly authorized.
**Plans**: TBD
**UI hint**: yes

### Phase 2: Single-Issue Local Pipeline
**Goal**: As a maintainer, I want one eligible issue safely built and delivered, so that a verified change can be merged.
**Mode**: mvp
**Depends on**: Phase 1
**Execution gate**: Do not begin implementation or live execution until Phase 1's detailed plan has been reviewed and the separate target repository, identities, permissions, repository policy, and usage limit have been resolved and explicitly authorized by the user.
**Requirements**: PIPE-01, PIPE-02, PIPE-03, PIPE-04, PIPE-05, MODEL-01
**Success Criteria** (what must be TRUE):
  1. A maintainer can nominate one eligible issue in the authorized target repository and identify the resulting factory job.
  2. The job uses an explicitly selected Copilot CLI model available to the user's subscription, reports the actual selected model, and does not silently substitute another model.
  3. The nominated issue can proceed through intake, specification, implementation, and pull request creation, with the target repository's normal checks and one independent code review recorded before delivery.
  4. When required checks and review pass and repository policy permits, the factory automatically merges the pull request and records the confirmed GitHub outcome.
  5. A failed required check or review is surfaced as a blocker and is never reported as a successful merge.
**Plans**: TBD

### Phase 3: Observable End-to-End Proof
**Goal**: As a maintainer, I want to see a job's actual progress and outcomes, so that I can trust the local proof.
**Mode**: mvp
**Depends on**: Phase 2
**Requirements**: DASH-01, DASH-02, DASH-03, TEST-01, TEST-02, TEST-03
**Success Criteria** (what must be TRUE):
  1. During a run, the dashboard shows persisted job stage and status, source issue, pull request, and latest observable activity.
  2. The dashboard shows check, review, merge, blocker, and available artifact information; it displays per-job usage only when a reliable source exists and otherwise states that usage is unavailable.
  3. Automated local end-to-end validation against the authorized separate disposable GitHub repository records actual pull request, check, review, merge, and dashboard outcomes, and labels results PASS, FAIL, SKIP, or UNKNOWN without presenting an unexecuted live test as passed.
  4. A failing-required-check validation confirms that the change is not merged and that the dashboard exposes the failure.
**Plans**: TBD
**UI hint**: yes

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3. Phase 2 is held behind the explicit authorization gate above.

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Planning & Validation Readiness | 0/TBD | Not started | - |
| 2. Single-Issue Local Pipeline | 0/TBD | Not started | - |
| 3. Observable End-to-End Proof | 0/TBD | Not started | - |
