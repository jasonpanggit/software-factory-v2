# Single-Issue Pipeline — Implementation and Validation Tasks

These are future Phase 2/3 tasks, not Phase 1 execution work. A task marked `implementation` or `live validation` may start only after its own readiness precondition is met. Do not treat this task list or the Phase 1 plan as authorization.

Downstream task authors must follow the existing code and test conventions in `.planning/codebase/STRUCTURE.md` and `.planning/codebase/TESTING.md`. Phase 1 schedules no product-code changes.

No package is added in Phase 1. If a later implementation task proposes an external dependency, require the package-legitimacy audit and blocking maintainer verification for every `[ASSUMED]` or `[SUS]` package.

## Acceptance-Criteria Traceability

| Acceptance criterion | Spec Kit task IDs |
|-----------------------|-------------------|
| AC-01 | T001 |
| AC-02 | T001 |
| AC-03 | T001 |
| AC-04 | T001 |
| AC-05 | T002 |
| AC-06 | T001 |
| AC-07 | T001 |
| AC-08 | T002, T005 |
| AC-09 | T003 |
| AC-10 | T004, T005 |

## Requirement Traceability

| Existing requirement | Spec Kit task IDs |
|----------------------|-------------------|
| PIPE-01 | T001 |
| PIPE-02 | T001 |
| PIPE-03 | T002 |
| PIPE-04 | T002, T005 |
| PIPE-05 | T004, T005 |
| DASH-01 | T003 |
| DASH-02 | T003, T004 |
| DASH-03 | T003 |
| MODEL-01 | T001 |
| TEST-01 | T004, T005 |
| TEST-02 | T004, T005 |
| TEST-03 | T004, T005 |

### T001 — Implement single-issue intake and model safeguards

Type: implementation  
ACs: AC-01, AC-02, AC-03, AC-04, AC-06, AC-07  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Use only the maintainer-supplied issue number; refuse missing, closed, or otherwise ineligible issues without choosing another issue.
- Refuse repeat processing unless the maintainer explicitly requests a retry.
- Before any run, confirm the selected candidate model is actually entitled for the account and organization; stop before work if unavailable and require explicit remapping and restart.
- Use one model across model-calling roles and report the selected model without claiming unverified equivalence.

### T002 — Implement checks, independent review, and conditional merge

Type: implementation  
ACs: AC-05, AC-08  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Run the authorized target repository's normal checks and capture their actual result.
- Run one independent code review using the same model in a separate, clean reviewer context.
- Permit merge only when checks and review pass and the authorized repository policy permits it; otherwise preserve a visible blocker.

### T003 — Persist pipeline evidence in the dashboard

Type: implementation  
ACs: AC-09  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Display persisted job progress, current stage, blockers, available artifacts, and actual check, review, and merge outcomes.
- Do not display usage as available unless a reliable per-job source exists.

### T004 — Automate local success and failure-path checks

Type: implementation  
ACs: AC-10  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Extend deterministic offline tests for successful progression and required-check failure blocking merge.
- Ensure output distinguishes PASS, FAIL, SKIP, and UNKNOWN; label mock/static results as offline evidence, not live validation.

### T005 — Validate both live outcomes on the authorized disposable repository

Type: live validation  
ACs: AC-08, AC-10  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- On the authorized disposable target, observe one successful issue-to-PR/check/review/conditional-merge path and one failing-required-check path.
- Confirm the failing path does not merge and is visibly reported by the dashboard.
- Record only observed results as PASS or FAIL; use SKIP or UNKNOWN where the live behavior could not be exercised or confirmed.
