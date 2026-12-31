---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 03
subsystem: infra
tags: [python-stdlib, operator-exits, abandon, approval-file, safety-state, dashboard, tdd]

requires:
  - phase: 11-single-host-controller-safety-and-operator-exits
    provides: session claim, composite check, approvals, events, barrier clear (11-01) and session commands (11-02)
provides:
  - "`job` functions cmd_abandon, cmd_allow_new and cmd_clear_pause (main() dispatches none)"
  - "stage `abandoned`: terminal, outside holds and capacity, skipped by the queue, kept by the dashboard"
  - "retired job records in safety state, `require_intact` and `carry_retired` for the reset"
  - "intake intent status `abandoned`, `live_intent`, `close_intents`"
affects: [11-04, 11-05, 11-06, 11-07, 11-08, 11-09]

actuals:
  tokens: 26219
  tasks: 2
  commits: 5
commits: 5
plan_head_before: 4c286cc3614cdd9a183661e0663c0c1d688faa31
plan_head_after: 7ec47f04ee0c7ebfa1521398ed6709f5e459935c

tech-stack:
  added: []
  patterns:
    - "An operator action logs a started event, consumes its approval, then runs only repeatable steps"
    - "Retired identities live in safety state (witness, record, allowance), not in the job folder"

key-files:
  created:
    - tests/test_operator_exits.py
    - .planning/phases/11-single-host-controller-safety-and-operator-exits/11-03-SUMMARY.md
  modified:
    - factory/bin/job
    - factory/bin/_controller_claim.py
    - factory/bin/_intake_admission.py
    - factory/bin/_nomination_store.py
    - factory/bin/_dashboard_proof.py
    - factory/dashboard.html

key-decisions:
  - "An abandoned job of another repository holds no issue: create, queue and the nomination gate pass over it"
  - "An interrupted abandon keeps the retired record it already wrote, if that names the same issue"
  - "release counts protected capacity subjects, as require_slot does, without abandoned ones"

requirements-completed: []

duration: 50min
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 03: Operator Exits Summary

**A maintainer's approval file can now abandon a stuck job, allow a new one for its issue, and clear a shared pause or barrier, with the holds kept in safety state. No running command dispatches any of it yet.**

## Performance

- **Duration:** about 50 min, of which three full-suite runs overlap most of the second half
- **Started:** about 2026-12-30T17:35Z
- **Completed:** 2026-12-30T18:25Z
- **Tasks:** 2
- **Files modified:** 7

## Platform

macOS 27.3.1, arm64, Python 3.14.7, node v24.24.0 (dashboard page test), in temporary directories.
**Linux: NOT RUN. Python 3.10: NOT RUN.**

## Accomplishments

- `cmd_abandon` retires a job: readable, missing or unreadable record, and admitted or pending intake.
- `cmd_allow_new` is the only way to a new job for an abandoned issue, also without the folder and in another
  checkout. A retired number is not reused.
- `cmd_clear_pause` removes a pause or barrier only when every named and unfinished job is confirmed or abandoned.
- `require_intact` and `carry_retired` are ready for the reset in 11-08.
- D-14 queue rows: abandoned, retired-state ("abandon it") and intended-write jobs are not advanced.

## Task Commits

1. **Task 1: abandon and allow-new** - `8cd35c2` (test, RED), `343f4f6` (feat)
2. **Task 2: clear a pause, dashboard** - `4aafb9c` (test, RED), `6a16c8f` (feat)
3. **Refinement** - `7ec47f0` (fix: queue holds back every unapproved retired job; nomination-marked abandon test)

## Verification

Every run had `HOME` set to a new temporary directory.

| Command | Observed |
|---------|----------|
| Task 1 verify (nine modules), at `7ec47f0` | 387 ran, OK |
| Task 2 verify (five modules), at `7ec47f0` | 128 ran, OK |
| `grep -c "abandoned" factory/dashboard.html` | 7 |
| Every `tests/test_*.py` except `test_phase_loop`, at `7ec47f0`, under the guard below | 50 modules, 1079 ran, OK, none skipped |

**Guard for the wide run:** `pwd.getpwuid` returned a missing home, and a child process started without `HOME` got
that missing path. It redirected 4 lookups in the test process and 13 child processes; the missing path was never
created. So those children were not run with `HOME` truly unset. `test_phase_loop` was NOT RUN (it starts a shell
without `HOME`). Plan 11-08 still owes the full suite.

`main()` is unchanged. No existing test file was edited. No function in `_controller_claim.py` contains "abandon".
The structural test on who may set a terminal stage passes unchanged.

Removed-check (mutation) runs were not done for this plan.

## TDD Gate Compliance

RED then GREEN commits exist for both tasks. Task 1 RED: 32 tests, 2 failures and 60 errors, mostly names that did
not exist, so not per-assertion failures; the protected-release test failed on its own assertion ("Refused not
raised"). Task 2 RED: errors on the missing `cmd_clear_pause`, and the page script failed on the unknown intent
status.

The GREEN commits also corrected errors in my own new tests: job records without `agents`, `pr` and `reviews`; an
"old" start time that was later than the test state's creation; duplicate keyword arguments in two helpers; a
`holds` helper that parsed an unreadable record; the row stage of an interrupted abandon; and a DOM stub without
`addEventListener`. No expected behaviour was weakened.

## Deviations from Plan

### Plan text that was wrong or incomplete

**1. [Rule 1 - Bug] A foreign abandoned job must not block this repository's issue**
- The plan says `cmd_create` ignores an abandoned job "only when that job's record is allowed", and also that a
  record with `repository_id` None "holds no issue of the current repository". Following the first alone, issue N
  would stay blocked by another repository's job N.
- `cmd_create`, the queue and the nomination gate also pass over a record that holds no issue here.
  `active_retired_records` therefore returns every record, with `issue` None for another repository, not only the
  current repository's (numbers stay retired either way).
- **Commit:** `343f4f6`

**2. [Rule 1 - Bug] The nomination gate counted an approved abandoned job without the marker**
- `blocks_new_nomination` is True for it, so an allowed new nomination would be consumed as a duplicate.
  `nomination_gate.active_jobs` now passes over it.
- **Commit:** `343f4f6`

**3. [Rule 1 - Bug] A crash between witness and record would have left abandon unable to finish**
- `retired_records` refuses a witnessed but missing record. For its own job id, `cmd_abandon` treats that as "not
  written yet" and writes it again, which needs a new approval. A readable record for the same issue is kept; one
  for another issue is refused before the approval is consumed.
- Extra helpers not in the artifact list: `retired_record`, `retired_known`.
- **Commit:** `343f4f6`

### Auto-fixed additions

**4. [Orchestrator gap (d), D-03] Release counts protected subjects**
- `cmd_controller_release` now adds `protected_capacity_subjects`, without abandoned jobs. One test patches
  `PROTECTED_JOB_BINDINGS`. The binding list is empty today, so behaviour is otherwise unchanged.
- **Commit:** `343f4f6`

**5. [Rule 2] `recover` names an abandoned intent**
- It refuses with "intake job was abandoned" instead of "published intake job is missing".
- **Commit:** `343f4f6`

**6. Small choices**
- A job mid-abandon (retired record, stage not yet `abandoned`) is a `skip` row and is not advanced.
- The dashboard shows "abandoned", and also "outcome unconfirmed" when a push or merge was in progress; "the same
  handling as cancelled" alone would have hidden that.

The design hook reported two findings in `dashboard.html` (one font family, a glow shadow). Both are in existing
styles that this plan did not touch; left unchanged.

**Total deviations:** 6. No package was installed and no scope was added beyond the above.

## Unverified

- The CLI path: `main()` dispatches none of the new commands, so they were only called inside a controller command
  from tests.
- The dashboard page was run in node with a stubbed DOM, not in a browser.
- Pause records in the clear tests were written directly, not through `report_failure`.
- The `::1` probe was exercised on macOS only.

## Limits

- Nothing detects a process that holds no factory lock and listens on no job port; that rests on the approval.
- For a missing or unreadable record the issue number comes from the approval and cannot be checked.
- A clear follows the plan: an unnamed job that is finished with an open effect, and an unnamed pending intake
  attempt, do not stop it (release still refuses the former and the latter).
- Retired records deleted by hand together with their witness read as never retired.

## Concerns for later plans

- **11-08, wiring:** run `abandon` and `allow-new` inside `controller_command` with those command names;
  `clear-pause` opens its own. `allow-new` is not in `PAUSE_EXEMPT`, so it is refused during a pause; I left that.
  The approval-path argument must stay out of `require_unprotected_effect` (11-02 concern). Callers of
  `require_intact` and `carry_retired` must turn `ClaimError` into `Refused`.
- **11-08, intake runner:** a run whose intake was abandoned cannot be recovered; `recover` refuses, so that run
  stays unsettled.
- **Nomination store:** no production code calls `configure_gate`. Abandon does not settle the record of a pending
  attempt (it stays admitted-unpublished until a store reconcile, and would ignore a new nomination of that issue),
  and a missing or unreadable job's admitted record never starts retention. Whoever connects the store should
  settle both.
- **Job ids across checkouts:** two checkouts that made jobs before any retirement can hold the same id. After one
  is abandoned, abandoning the other for a different issue is refused ("names another issue"), and a reset carries
  the record over. This needs a decision if such checkouts exist.
- **Queue:** nominated issues are left out of the queue as before, so an abandoned nominated job has no row while
  its folder exists.
- **Interrupted abandon:** if it stops after closing the intent and before saving the job, `queue` and `create`
  refuse ("intake intent is missing") until the abandon is run again.

## Known Stubs

None.

## User Setup Required

None. `job state-setup`, a reset and the lock check were not run against the real HOME.

## Next Phase Readiness

11-04 can build on `unknown_outcomes` and the queue's intended-write rows. OPER-01 and OPER-02 are not accepted:
nothing dispatches these commands until 11-08, and OPER-02 waits for Phase 12.

## Self-Check: PASSED

The seven source and test files listed under key-files exist, and commits `8cd35c2`, `343f4f6`, `4aafb9c`,
`6a16c8f` and `7ec47f0` are ancestors of HEAD.
