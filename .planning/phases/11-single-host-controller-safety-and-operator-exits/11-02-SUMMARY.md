---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 02
subsystem: infra
tags: [python-stdlib, flock, controller-claim, takeover, approval-file, tdd]

requires:
  - phase: 11-single-host-controller-safety-and-operator-exits
    provides: session claim, command lock, composite check, approvals and events (plan 11-01)
  - phase: 08-offline-intake-controller-safety
    provides: RecoveryGate takeover entry
provides:
  - "`job` functions cmd_controller_init, _status, _claim, _check, _release and _takeover (main() dispatches none)"
  - "`require_previous_checkout` and `unfinished_jobs` (D-04)"
  - "`confirm=` on take_over_or_release, take_over and _take; one caller of the takeover entry (D-16)"
  - "job field resume_check (at, round, passed), set by takeover on ordinary jobs in build"
affects: [11-03, 11-04, 11-05, 11-06, 11-07, 11-08, 11-09]

actuals:
  tokens: 15804
  tasks: 2
  commits: 4
commits: 4
plan_head_before: 9dd89b2a8483694bd1793dc19d0c443118243935
plan_head_after: 18efd36788c9d66468f24b59a0042de3cc05de17

tech-stack:
  added: []
  patterns:
    - "Session commands import the Phase 8 modules function-locally and turn their errors into Refused"
    - "A check that allows a claim or transfer runs under claim.lock on the record read there"

key-files:
  created:
    - .planning/phases/11-single-host-controller-safety-and-operator-exits/11-02-SUMMARY.md
  modified:
    - factory/bin/job
    - factory/bin/_recovery_gate.py
    - factory/bin/_controller_claim.py
    - tests/test_controller_session.py
    - tests/test_safety_defects.py

key-decisions:
  - "require_previous_checkout takes the target, so the override approval's repository is compared"
  - "Takeover reports a job record it cannot read and goes on; refusing would leave no way to abandon it"
  - "A previous checkout that cannot be inspected is refused, not treated as gone"
  - "controller-status reads the pause generation also behind a barrier marker or pending report"

requirements-completed: []

duration: 30min
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 02: Controller Session Commands Summary

**`job` can create, claim, check, release and take over the session claim, with the previous-checkout rule and single-use approval files. No running command dispatches any of it yet.**

## Performance

- **Duration:** about 30 min
- **Started:** 2026-12-30T17:05Z
- **Tasks:** 2
- **Files modified:** 5

## Platform

macOS 27.3.1, arm64, Python 3.14.7, in temporary directories. **Linux: NOT RUN. Python 3.10: NOT RUN.**

## Task Commits

1. **Task 1: claim, check, release** - `2a5abb9` (test, RED), `fc2c45e` (feat)
2. **Task 2: approved takeover** - `01defa8` (test, RED), `18efd36` (feat)

## Verification

Every run had `HOME` set to a new temporary directory.

| Command | Observed |
|---------|----------|
| Task 1 verify (six modules) | at Task 1: 269 ran, OK; at `18efd36`: 288 ran, OK |
| Task 2 verify 1 (five modules) | 192 ran, OK |
| Task 2 verify 2 (`git diff --exit-code ... 0fd18d1 -- tests` without `test_safety_defects.py`) | exit 0, no output |
| `grep -c '"job": \[("cmd_controller_takeover", "take_over_or_release")\]' tests/test_safety_defects.py` | 1 |
| Every `tests/test_*.py` except `test_phase_loop`, with the Task 2 code, under the guard below | 49 modules, 1033 ran, 0 failures, 0 errors, 0 skipped |

**Guard for the wide run:** `pwd.getpwuid` returned a missing home, and a child process started without `HOME` got
that missing path. It redirected 4 lookups in the test process and 13 child processes. So those children were not
run with `HOME` truly unset. `test_phase_loop` was NOT RUN (it starts a shell without `HOME`). Plan 11-08 still owes
the full suite.

**Do the tests catch a removed check?** In a temporary copy, ten checks were removed one at a time: both approval
repository comparisons, the holder and checkout comparisons, passing `confirm` on, evidence before `confirm`,
`no_children`, the resume flags, counting an unreadable intake state, and skipping abandoned jobs on release. Each
made tests fail.

`main()` is unchanged. `test_effect_callsites` passes with no new registry entry.

## TDD Gate Compliance

RED then GREEN commits exist for both tasks. Most RED failures were `KeyError` because the functions did not exist,
so they are not per-assertion failures. The D-16 assertion failed on its own values.

## Existing-test edits

Only D-16 in `tests/test_safety_defects.py`, exactly as written in the plan.

## Deviations from Plan

**1. [Rule 2 - Missing critical] `require_previous_checkout(recorded, override, target)`**
- The plan's two-argument form cannot compare the override approval's repository, and `read_approval` does not
  compare it (carried from 11-01). Both takeover and override approvals are compared and tested.
- **Commits:** `fc2c45e`, `18efd36`

**2. [Rule 2 - Missing critical] `barrier_report` added to `_controller_claim.py` (not in `files_modified`)**
- `shared_pause_record` answers "unreadable" behind a marker. `clear_barrier` still passes the pause record to
  `may_clear`, so an approval naming the status output could never match its generation.
- The plan says status reports an unreadable pause record as needing the reset. That is applied to the record
  itself only. A marker or pending report is shown as `barrier:` with the record's values.
- **Commit:** `fc2c45e`

**3. [Rule 1 - Bug] Takeover does not use `all_jobs()` to set `resume_check`**
- After the transfer, one unreadable record would refuse the takeover before the token is printed, every time.
  Abandon needs a session, so only a reset would be left.
- Takeover now reports such a folder and goes on. A job in use, or a jobs directory that cannot be listed, still
  stops it.
- **Commit:** `18efd36`

**4. [Rule 2] `controller-check` also refuses a job with an intended `writes` entry**
- `require_confirmed_outcome` does not look at `writes` until 11-04 extends `unconfirmed_operation`.
- **Commit:** `fc2c45e`

**5. Smaller choices**
- Stage `abandoned` counts as finished in `unfinished_jobs` and release now; 11-03 adds it to `TERMINAL`.
- Release refuses an intended write or unconfirmed operation also on a finished job (D-03, "nothing is
  unconfirmed").
- The `controller-claim` event is written under `claim.lock` before the record, so a log that cannot be written
  leaves no claim with an unprinted token.
- A takeover with a gone checkout logs one event, with the override approval under `claim_override`.
- The `_recovery_gate.py` module docstring was corrected as well as the method's.

## Limits

- Nothing checks that the old session is stopped (D-02).
- D-04 reads local, gitignored job records. A checkout at the recorded path is "this checkout" even when it was
  cloned again, and a deleted `factory/jobs` reads as no jobs.
- A job record that takeover could not read, and that is later repaired by hand, has no `resume_check`.
- If logging `done` fails after a claim or a transfer, no token is printed. An approved takeover is the way out,
  and `controller-status` lists the started event.
- Release counts `running` jobs and intake holds, as the plan says. It does not add
  `protected_capacity_subjects`, which `require_slot` does.

## Concerns for later plans

- **11-08:** `main()` passes `args[0]` of most commands to `require_unprotected_effect` as a job id. In a checkout
  with protected bindings an approval path is refused there ("protected job subject is invalid"). Exclude
  `controller-claim`, `controller-takeover` and the other approval-file commands from that pre-check. This was read
  from the source; no probe ran in a protected checkout.
- **11-03:** a clear approval takes `generation` from `controller-status`, also behind a marker.
- **11-04:** `resume_check` is `{at, round, passed}`; `at` is the `now()` string. The explicit intended-write checks
  overlap with the planned `unconfirmed_operation` extension.

## Known Stubs

None.

## User Setup Required

None. `job state-setup`, a reset and the lock check were not run against the real HOME.

## Next Phase Readiness

11-03 can use the session commands. HOST-03 and HOST-05 stay open: nothing dispatches these commands until 11-08.

## Self-Check: PASSED

The files listed under key-files exist, and commits `2a5abb9`, `fc2c45e`, `01defa8` and `18efd36` are ancestors of
HEAD.
