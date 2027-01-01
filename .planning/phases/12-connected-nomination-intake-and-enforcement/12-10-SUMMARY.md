---
phase: 12-connected-nomination-intake-and-enforcement
plan: 10
subsystem: infra
tags: [activation, refusals, safety-state, offline]
requires:
  - phase: 12-09
    provides: intake context, marked jobs, status view
provides:
  - refusals on every other command and script of an activated account
affects: [12-11, 12-12]
key-files:
  created: [tests/test_intake_enforcement.py]
  modified: [factory/bin/job, factory/bin/_nominated_runner.py, factory/bin/_proof.py, scripts/factory-loop.py, tests/intake_fixtures.py, tests/test_intake_merge.py]
key-decisions:
  - "_run_action refuses an active account itself; partial or unreadable state is refused by the lease's existing check, before the executor"
patterns-established:
  - "Job commands for activated accounts reach held_issues only behind an activation check, so AST-extracted tests are unaffected"
requirements-completed: []  # plan lists SAFE-01, INTAKE-02, INTAKE-03; acceptance is decided at verification
actuals:
  tokens: 8349
  tasks: 3
  commits: 4
plan_head_before: 19287911e547cc68be38712ef09954efbb0f8387
plan_head_after: ba178f767b8c85675d43d1955ef90064a4d51bfc
duration: 31min
completed: 2027-01-01
status: complete
---

# Phase 12 Plan 10: Refusals on every other path Summary

**On an activated temporary account the proof harness, grant runner, `nominate`, other `job` commands and the development loop refuse before any model call or write. Nothing can activate yet.**

## What was built

- `run_proof`, `bind_nomination` and `scripts/factory-loop.py` refuse every activation state other than inactive. The loop also requires an absolute `HOME`; without `_safety_state.py` beside it, any trace of safety state refuses.
- Grant runner: on an active account every non-`verify-` step is refused, also for grants bound earlier, and `cmd_create` creates no runner job.
- `job create <n>` and `job queue` leave out issues the intake holds. Label runs for other issues are unchanged.
- `job create --nominated` and `job retry` refuse. An unmarked nominated job is open only to `abandon`, `reconcile`, `record-verified-merge` and `runner-inputs`.

## Commits

- `f4e640c` test: new refusal cases
- `cdfe7fd` Task 1: proof harness, grant runner, `nominate`
- `eb0c759` Task 2: `job` commands
- `ba178f7` Task 3: development loop

## Verification

macOS, Python 3.14.7, offline, temporary HOME per shard (session runner `ptest.py -j 10`).

| Run | Result |
|-----|--------|
| New module against the base code, in a temporary copy | all 7 refusal classes failed (RED) |
| 35 affected modules, including `test_nomination_run` | 1153 tests, 3 shards failed (deviations 1 to 3), 1101 s |
| `test_intake_enforcement`, `RunnerStateTests`, `CreationRefusalTests`, `ConnectedJobTests` after the fix | 33 tests, OK, 82 s |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0 |
| Both `grep … activation_state` acceptance checks | 2 and 2 (expected at least 1) |

**NOT RUN:** `tests/real_home_guard.py`, full discovery, the plan's single-process `<verify>` commands as written, `test_nomination_run` again after the fix (the fix changes only non-inactive paths), Linux, Python 3.10, CI, real GitHub, any model call, any real HOME.

## Deviations from Plan

1. **[Rule 1] `_run_action` does not itself refuse partial or unreadable state.** The plan says "when not inactive". Doing that failed four cases in unchanged `test_safety_state.RunnerStateTests`, which remove the existence record mid-run and expect the recorded lost-state refusal. The lease's `confirm` already gives it before every non-`verify-` step and before the executor. Tested through the real lease for the preflight step.
2. **[Rule 1] Runner create on partial state says "safety state refused: partial"**, as unchanged `test_controller_enforcement.CreationRefusalTests` expects. It still refuses every non-inactive state.
3. **One Phase 12 expectation changed** (`test_intake_merge`): a job that lost its marker is now refused at `require_job`, before the "no nomination marker" guard. No file that existed at `5e7193c` changed.
4. **TDD order:** Task 1 code was written before its tests; RED was shown afterwards against the base code.

No item is stopped. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## For later plans

- **12-11:** the activation check is a single read. `run_proof` and the development loop hold no controller fence, so activation neither sees nor stops one already running. A development loop stops working on this account once activated.
- **12-11 (SKILL.md, README):** after activation use `job admit` for nominated jobs; there is no `retry`; label runs stay for issues the intake does not hold.
- The grant runner still creates no marked job and records no versions, as 12-04 and 12-05 asked.
- `job controller-check` with no job still passes on an activated account, and `runner-inputs` runs no controller check (unchanged).
- Proof-harness tests use the caller's HOME: run them with a temporary HOME on an activated account.

## Known Stubs

None.

## Self-Check: PASSED

`f4e640c`, `cdfe7fd`, `eb0c759` and `ba178f7` are ancestors of HEAD and `tests/test_intake_enforcement.py` exists.
