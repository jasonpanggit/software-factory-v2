---
phase: 04-design-readiness
plan: "04"
subsystem: documentation
tags: [v0.2, d-06, resume-authorization, readiness]
requires:
  - phase: 04-design-readiness
    provides: "Locked D-04/D-05/D-06 decisions and the Phase 04 verification gap"
provides:
  - "Normative fresh-nomination requirement for resuming a paused job"
  - "Consistent spec, task, and readiness wording preserving active-job deduplication"
affects: [05-offline-fixture-slice, 06-controlled-live-proof]
actuals:
  tasks: 2
  commits: 0
tech-stack:
  added: []
  patterns: ["A fresh eligible nomination authorizes the existing paused job; it does not create another job."]
key-files:
  created: [.planning/phases/04-design-readiness/04-04-SUMMARY.md]
  modified:
    - .planning/phases/04-design-readiness/04-04-PLAN.md
    - .planning/phases/04-design-readiness/04-VERIFICATION.md
    - specs/002-controlled-multi-host-proof/spec.md
    - specs/002-controlled-multi-host-proof/tasks.md
    - .planning/phases/04-design-readiness/04-READINESS.md
key-decisions:
  - "A newly created eligible resume nomination is distinct from the original request and authorizes continuation of the same paused job, not a second job."
  - "Restored permissions alone or reuse of the original request is insufficient; every in-flight outcome must be confirmed or the job remains paused with UNKNOWN and no replay."
requirements-completed: []
duration: "not measured"
completed: 2026-12-23
status: complete
---

# Phase 04 Plan 04: Fresh Resume Nomination Summary

**The D-06 verification gap is closed: a fresh eligible nomination is required to resume the existing paused job, and uncertainty remains fail-closed.**

## Accomplishments

- Clarified AC-02, D-06 traceability, and the Fresh authorized resume scenario.
- Aligned T002 evidence and readiness criteria with the new resume-authorization requirement while preserving D-04 active-job deduplication.
- Kept original-request validation, per-effect eligibility checks, confirmed in-flight outcomes, and the UNKNOWN/no-replay branch.
- Corrected the gap plan's reserved threat-ID entry and aligned its source assertions with the roadmap criterion wording.
- All four plan assertions passed; Phase 04 verification now reports 10/10 must-haves verified.

## Task Commits

No commits were made; committing was not authorized.

## Files Created/Modified

- `.planning/phases/04-design-readiness/04-04-SUMMARY.md` — execution record.
- `.planning/phases/04-design-readiness/04-04-PLAN.md` — corrected plan metadata and verification assertions.
- `.planning/phases/04-design-readiness/04-VERIFICATION.md` — updated Phase 04 verification result.
- `specs/002-controlled-multi-host-proof/spec.md` — aligned AC-02, D-06, and resume scenario.
- `specs/002-controlled-multi-host-proof/tasks.md` — aligned D-06 and T002 evidence.
- `.planning/phases/04-design-readiness/04-READINESS.md` — aligned durable-nomination and D-06 evidence.

## Deviations and Boundaries

- This gap-closure execution changed no product code, STATE.md, or ROADMAP.md. A separate approved follow-up reconciled only the Phase 04 ROADMAP status and added a Phase 06 decision proposal.
- No GitHub, credential, Actions, model, or live-system activity occurred.
- HOST-01 and HOST-02 remain blocked on their outstanding readiness evidence; this documentation closure does not grant Gate A or Gate B.
