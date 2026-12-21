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
| PIPE-05 | T002 (Phase 2 implementation); T004 and T005 (Phase 3 validation) |
| DASH-01 | T003 |
| DASH-02 | T003, T004 |
| DASH-03 | T003 |
| MODEL-01 | T001 |
| TEST-01 | T004, T005 |
| TEST-02 | T004, T005 |
| TEST-03 | T004, T005 |

### T001 — Implement issue-to-specification/build/PR flow and model safeguards

Type: implementation  
ACs: AC-01, AC-02, AC-03, AC-04, AC-06, AC-07  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Carry only the maintainer-supplied issue through specification, build, and PR creation; refuse missing, closed, or otherwise ineligible issues without choosing another issue.
- Refuse repeat processing unless the maintainer explicitly requests a retry.
- Before any run, require authoritative non-invoking evidence identifying the active Copilot CLI account and organization and explicitly establishing candidate-model availability to that exact CLI context; record the source/reference. Do not infer availability from a model name, plan name, generic model catalog, or static doctor output. If the candidate is unavailable, stop before work and require explicit remapping and restart.
- Use one model across model-calling roles and report the selected model without claiming unverified equivalence.

### T002 — Implement checks, independent review, and conditional merge

Type: implementation  
ACs: AC-05, AC-08  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Run the authorized target repository's normal checks against the PR head SHA being merged and capture their actual result.
- Run one independent code review using the same model in a distinct fresh invocation and clean reviewer context. Record its invocation ID, input manifest, and head SHA; exclude builder transcripts, commentary, and self-assessment from reviewer inputs.
- Invalidate stale check/review results if the PR head changes. Permit merge only when current checks and review pass, all repository-required approvals are met, and authorized repository policy permits it; otherwise preserve a visible blocker.

### T003 — Persist pipeline evidence in the dashboard

Type: implementation  
ACs: AC-09  
Precondition: `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is GO only after plan review and the maintainer has explicitly resolved and authorized every listed readiness item.

- Display persisted job progress, current stage, source issue and PR links, latest activity, blockers, available artifacts, and actual check, review, and merge outcomes.
- Display usage only when a reliable per-job source exists; otherwise explicitly report “usage unavailable”.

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
- Use the future live entry point only after the complete readiness GO condition: `python3 tests/live_validation.py --issue N --scenario success`, then `python3 tests/live_validation.py --issue N --scenario failing-check --explicit-retry`. The second invocation explicitly retries the same issue.
- Confirm the failing path does not merge and is visibly reported by the dashboard.
- Record only observed results as PASS or FAIL; use SKIP or UNKNOWN where the live behavior could not be exercised or confirmed.

The two live-validation invocations above are future gated commands and must not be run as part of Phase 1 documentation work.
