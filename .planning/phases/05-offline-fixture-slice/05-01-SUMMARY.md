---
phase: 05-offline-fixture-slice
plan: "01"
subsystem: testing
tags: [python, unittest, offline-fixtures, admission, controller]
requires: []
provides:
  - "Synthetic nomination-to-recorded-effect tracer and sanitized projection seam"
  - "Durable fixture admission, deduplication, and original-request revalidation"
  - "Bounded controller reservations, recovery, and observation-only wake-up handling"
affects: [05-02, offline-fixtures, multi-host-proof]
actuals:
  tokens: 21929
  tasks: 3
  commits: 0
tech-stack:
  added: []
  patterns:
    - "Fixture-only state uses target-scoped file locking and atomic replacement."
    - "Expected negative behavior is distinct from FAIL, SKIP, and UNKNOWN evidence."
key-files:
  created:
    - offline_fixtures/phase05/_intake.py
    - offline_fixtures/phase05/_controller.py
    - offline_fixtures/phase05/_projection.py
    - offline_fixtures/phase05/_report.py
    - offline_fixtures/phase05/test_tracer.py
    - offline_fixtures/phase05/test_intake.py
    - offline_fixtures/phase05/test_controller.py
  modified: []
key-decisions:
  - "Only explicitly bound synthetic evidence may reach the recording stub; uncertain effects remain reserved and cannot be replayed."
  - "No implementation commit was created because Gate A excluded commits and the plans prohibit them absent separate authorization."
patterns-established:
  - "Named unittest selectors exercise fixture behavior without entering legacy test discovery."
  - "Wake-up cursors and quarantined observations are stored separately from authoritative fixture state."
requirements-completed: []
coverage:
  - id: D1
    description: "Synthetic nomination, confirmed stub effect, and sanitized projection tracer."
    verification:
      - kind: unit
        ref: "python3 -I -B -m unittest test_tracer.TracerTests.test_end_to_end_verdicts"
        status: pass
    human_judgment: false
  - id: D2
    description: "Created-only admission, durable deduplication, bounded audit, and request revalidation."
    verification:
      - kind: unit
        ref: "python3 -I -B -m unittest test_intake"
        status: pass
    human_judgment: false
  - id: D3
    description: "Bounded synthetic controller reservations, pauses, retries, and recovery refusals."
    verification:
      - kind: unit
        ref: "python3 -I -B -m unittest test_controller"
        status: pass
    human_judgment: false
duration: "not tracked"
completed: 2026-12-23
status: complete
---

# Phase 05: Offline Fixture Slice — Plan 01 Summary

**Synthetic nomination, durable admission, and controller recovery now run through isolated offline fixtures with typed outcomes.**

## Accomplishments

- Implemented the fixture-only durable store, exact nomination checks, deduplication, bounded audit, and original-request revalidation.
- Added controller fixtures for bound stub effects, exclusive reservations, one retry, explicit pause/recovery, late-result quarantine, and observation-only wake-ups.
- Added a tracer that verifies actual inner unittest execution and distinguishes a passing fixture case from a deliberately failing assertion.
- Verified the pinned 58-file baseline before implementation and left the legacy factory, dashboard, and regression files unchanged.

## Task Commits

No commits were created; commits were not authorized.

## Files Created

- `offline_fixtures/phase05/_intake.py` — synthetic admission and durable state.
- `offline_fixtures/phase05/_controller.py` — fixture controller and recorder boundary.
- `offline_fixtures/phase05/_projection.py` — exact-head predicate and sanitized projection seam.
- `offline_fixtures/phase05/_report.py` — typed fixture outcome classification.
- `offline_fixtures/phase05/test_tracer.py`, `test_intake.py`, `test_controller.py` — tracer and named T001/T002 assertions.

## Decisions Made

- Kept synthetic lifecycle, identities, permissions, and recorder calls local; these results do not establish HOST-01, HOST-02, or live INTAKE-01 guarantees.
- Preserved uncertain in-flight reservations across reopen and refused retry, cancellation, or takeover without confirmed outcomes.
- Kept observation cursors and quarantined late results outside the authoritative job record.

## Deviations from Plan

- No implementation commits were created, per the explicit Gate A scope and plan-level prohibition on commits without separate authorization.

## Issues Encountered

- macOS temporary-directory aliases were canonicalized in the fixture test helper; the store continues to require a canonical, owner-only directory.

## User Setup Required

None for T001/T002 fixture execution. The separate T004 legacy regression requires the maintainer-supplied Gate A record and approved temporary parent specified in the plan.

## Next Phase Readiness

- Wave 1 verification passed: the exact T001/T002 wrapper completed 28 tests with an unqualified `OK`.
- Plan 05-02 may proceed as the dependent Wave 2 plan. Its T004 legacy regression must not launch unless its approval-record, baseline, temporary-parent, and confinement preflight all pass.

---
*Phase: 05-offline-fixture-slice*
*Completed: 2026-12-23*
