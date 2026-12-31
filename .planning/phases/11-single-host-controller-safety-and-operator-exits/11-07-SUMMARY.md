---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 07
subsystem: testing
tags: [python-stdlib, unittest, test-fixtures, controller-session, ast-gate]

requires:
  - phase: 11-06
    provides: "`tests/controller_fixtures.py`, the real-HOME guard, the exact-text gate and D-10 items 1 and 2"
provides:
  - "D-10 items 3 to 11: the nine remaining listed test modules set up safety state and a session in a temporary HOME"
affects: [11-08, 11-09]

actuals:
  tokens: 2581
  tasks: 3
  commits: 3
commits: 3
plan_head_before: 1a707ed4b13d50b94b1dd48b359291161b486512
plan_head_after: e2788e22cb6445b02ebb0b4767f70baab810d62d

tech-stack:
  added: []
  patterns: []

key-files:
  created: []
  modified:
    - tests/test_disposition_integration_offline.py
    - tests/test_nominated_integration.py
    - tests/test_nomination_run.py
    - tests/test_nomination_tracer.py
    - tests/test_nominated_runner.py
    - tests/test_nominated_grant.py
    - tests/test_controller_claim.py
    - tests/test_nomination_queue.py
    - tests/test_nomination_store.py

key-decisions:
  - "Item 5's statement is wrapped across two lines, which the gate accepts; every other statement is on one line"

requirements-completed: []

coverage:
  - id: D1
    description: "The nine listed modules have the approved setup steps and pass"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "the three task verify commands (233, 104 and 45 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "No existing-test edit beyond the approved text"
    verification:
      - kind: other
        ref: "11-test-edit-gate.py (13 of 14) and --self-test (5 of 5)"
        status: pass
    human_judgment: false
  - id: D3
    description: "The suite still passes with the setup steps present and no real-home fallback"
    verification:
      - kind: integration
        ref: "full discovery at e2788e2 through tests/real_home_guard.py, one test left out"
        status: pass
    human_judgment: false

duration: "about 40 min"
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 07: Remaining Test Setup Steps Summary

**The nine remaining D-10 test modules now take a controller session in a temporary HOME, as 26 added lines, with no line removed and no assertion touched. Nothing is enforced yet. Plan 11-08 still needs a decision about two test modules this phase added (see below).**

## Performance

- **Started:** 2026-12-31T02:00Z
- **Completed:** 2026-12-31T02:40Z
- **Tasks:** 3
- **Files:** 9 modified, and this summary

## Platform

macOS 27.3.1, arm64, Python 3.14.7. Offline. **Linux: NOT RUN. Python 3.10: NOT RUN. CI: NOT RUN** (not pushed).

## Task Commits

1. **Task 1: items 3 to 6** (disposition integration, nominated integration, nomination run, tracer) - `1d7b6ac` (test)
2. **Task 2: items 7 and 8** (nominated runner, grant) - `52ae701` (test)
3. **Task 3: items 9 to 11** (controller claim, queue, store) - `e2788e2` (test)

## Verification

Every test run had `HOME` set to a new temporary directory. `G` is `11-test-edit-gate.py`.

| Command | Observed |
|---------|----------|
| `unittest test_disposition_integration_offline test_nominated_integration test_nomination_run test_nomination_tracer test_safety_state` | 233 ran, OK, exit 0 |
| `unittest test_nominated_runner test_nominated_grant` | 104 ran, OK |
| `unittest test_controller_claim test_nomination_queue test_nomination_store` | 45 ran, OK |
| `G` after task 3 | `approved test edits: ok, 13 of 14 files changed`, exit 0 (8 of 14 after task 1, 10 of 14 after task 2) |
| `G --self-test` | `self-test: 5 of 5 refused`, exit 0 |
| `git diff --stat 0fd18d1 -- tests/test_effect_checkpoint.py tests/test_recovery_gate.py tests/test_safety_state.py` | empty |
| Full discovery at `e2788e2` through the guard, without `test_python_launcher_skips_python39` | 1145 discovered, 1144 ran, OK, 0 skipped, `real-home fallbacks: 0`, exit 0 |

Also checked:

- `git diff 1a707ed..e2788e2`: 26 added lines, 0 removed, none of the added lines contains `assert`.
- The five methods named in task 3 each took at least one session (counted by wrapping the helper in a throwaway
  process): `test_scenario_concurrency_bound` two, the other four one each.

The full suite is not one of this plan's verify commands. It was run because `test_controller_enforcement` borrows
the `setUp` changed by item 5 and `nomination_fixtures` imports the changed `test_nominated_integration`. The test
left out starts a shell with no `HOME`.

## Deviations from Plan

No auto-fixed issue, and no existing-test change beyond items 3 to 11. No check is patched or stubbed.

Process: on the orchestrator's instruction, STATE.md, ROADMAP.md and REQUIREMENTS.md are not updated. No commit
ledger or sentinel file was written into the git directory; `plan_head_before` is the starting HEAD.

## Issues Encountered

None.

## Known Stubs

None.

## User Setup Required

None. `job state-setup`, a reset and a lock check were not run against the real HOME.

## Concerns for 11-08

1. **Still open from 11-06: two test modules added by this phase are expected to fail under enforcement.**
   `test_controller_plumbing.LaunchEnvironmentTests` (assertion lines have to change) and
   `test_operator_exits.AbandonTests.test_advance_cannot_reach_abandoned` (needs the token for one call). Neither
   file is in 11-08's `files_modified`, 11-08 says to stop on any other failing existing test, and its own verify
   command runs `test_controller_plumbing`. STATE.md records no decision. Details are in 11-06-SUMMARY.md.
2. **Repository ids differ in items 6 and 9 to 11.** The approved text uses the helper's default 990001 for the
   state record, while `nomination_fixtures.REPOSITORY_ID` is 9001. Nothing compares them today. If 11-08 compares
   a nomination's repository id with the state's, those tests will be refused.
3. **That these setup steps are enough under enforcement is not shown by this plan.** The evidence is 11-06's
   probe with a rough wiring, not the product code.
4. **Run time.** The guarded full suite took 1328 s here, longer than the 15 to 16 minutes noted in 11-06.

## Next Phase Readiness

Every approved D-10 step is in place; only the D-17 edit of 11-08 is left in the gate's list. HOST-03 stays open.

## Self-Check: PASSED

The nine modified files are in commits `1d7b6ac`, `52ae701` and `e2788e2`, which are ancestors of HEAD.
