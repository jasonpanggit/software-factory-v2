# Roadmap: Copilot CLI Software Factory

## Overview

The v1.0 milestone proves one maintainer-nominated issue through a local Copilot CLI factory run against a separate disposable GitHub repository, with the target repository's checks, one independent code review, policy-permitted automatic merge, and a dashboard that reports persisted progress and actual outcomes. The current prototype and mocked tests are not proof of live behavior. The first phase is planning, specification, and validation-readiness only; implementation and all live model or target-repository activity are gated on explicit user review and authorization. GitHub Actions, issue-queue intake, and multi-controller/multi-job coordination remain v2 scope and are not phases in this roadmap.

## Milestone: v1.0

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [ ] **Phase 1: Planning & Validation Readiness** - Produce the detailed Spec Kit plan and an explicit authorization/readiness gate; no implementation or live activity.
- [ ] **Phase 2: Single-Issue Pipeline & Dashboard** - Deliver one issue end to end with dashboard visibility of the pipeline and its outcomes.
- [ ] **Phase 3: Automated End-to-End Validation** - Verify the real success and failing-check paths against the disposable repository.

## Phase Details

### Phase 1: Planning & Validation Readiness
**Goal**: As a maintainer, I want to review a detailed run plan and readiness gate, so that execution waits for my authorization.
**Artifacts**: The feature specification is `specs/001-single-issue-pipeline/spec.md`; its sequenced implementation and validation tasks are in `specs/001-single-issue-pipeline/tasks.md`.
**Mode**: mvp
**Depends on**: Nothing (first phase)
**Requirements**: None — this is a planning and readiness prerequisite, not a product implementation phase.
**Success Criteria** (what must be TRUE):
  1. The maintainer can review a Spec Kit feature specification and implementation tasks covering the approved one-issue local pipeline, repository checks, one independent review, conditional merge, model selection, dashboard evidence, and failure validation.
  2. The maintainer can inspect a readiness record that identifies the separate disposable repository, target identity and visibility, test identities, permissions and repository protections, subscription-available Copilot CLI model, and authorized usage limit; unresolved items are visibly marked as blockers.
  3. The plan makes the stop/go boundary explicit: no implementation, live model call, or test-repository write starts until the detailed plan has been reviewed and the target, identities, permissions, repository policy, and usage limit are resolved and explicitly authorized.
**Plans**: 1/1 plans executed

Plans:
- [x] 01-01-PLAN.md — Create Spec Kit pipeline spec/tasks and explicit readiness gate

### Phase 2: Single-Issue Pipeline & Dashboard
**Goal**: As a maintainer, I want one eligible issue processed through the pipeline with dashboard visibility, so that I can observe a verified change before it is merged.
**Mode**: mvp
**Depends on**: Phase 1
**Execution gate**: Do not begin implementation or live execution until Phase 1's detailed plan has been reviewed; every item in `.planning/phases/01-planning-validation-readiness/01-READINESS.md` has been resolved; authoritative, non-invoking evidence identifies the active Copilot CLI account and organization and explicitly confirms candidate-model availability to that exact CLI context; and the user has explicitly authorized the target repository, identities, permissions, repository policy, usage limit, and work. A model name, plan name, generic model catalog, or static doctor output is not entitlement evidence. Until all conditions are met, Phase 2 remains blocked and unauthorized.
**Requirements**: PIPE-01, PIPE-02, PIPE-03, PIPE-04, PIPE-05, DASH-01, DASH-02, DASH-03, MODEL-01
**Success Criteria** (what must be TRUE):
  1. A maintainer can nominate one eligible issue in the authorized target repository and identify the resulting factory job in the dashboard.
  2. The job uses an explicitly selected Copilot CLI model available to the user's subscription, reports the actual selected model, and does not silently substitute another model.
  3. The nominated issue can proceed through intake, specification, implementation, and pull request creation, with the target repository's normal checks and one independent code review recorded before delivery.
  4. During the run, the dashboard reflects persisted stage/status and latest activity, and shows issue/PR links, check/review/merge outcomes, blockers, artifacts, and usage availability honestly.
  5. When required checks and review pass and repository policy permits, the factory automatically merges the pull request and records the confirmed GitHub outcome; a failed check or review is surfaced as a blocker, not success.
**Plans**: TBD

### Phase 3: Automated End-to-End Validation
**Goal**: As a maintainer, I want automated evidence from the local end-to-end run, so that I can assess whether the factory works against GitHub.
**Mode**: mvp
**Depends on**: Phase 2
**Requirements**: TEST-01, TEST-02, TEST-03
**Success Criteria** (what must be TRUE):
  1. Automated local validation against the authorized separate disposable GitHub repository exercises the actual PR, target checks, independent review, permitted merge, and dashboard outcome.
  2. The validation report distinguishes PASS, FAIL, SKIP, and UNKNOWN and never presents an unexecuted live test as passed.
  3. A failing-required-check case confirms that the change is not merged and that the dashboard exposes the failure.
**Plans**: TBD

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3. Phase 2 is held behind the explicit authorization gate above.

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Planning & Validation Readiness | 1/1 | In Progress | - |
| 2. Single-Issue Pipeline & Dashboard | 0/TBD | Not started | - |
| 3. Automated End-to-End Validation | 0/TBD | Not started | - |
