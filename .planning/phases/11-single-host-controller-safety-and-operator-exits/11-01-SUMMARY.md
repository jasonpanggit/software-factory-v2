---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 01
subsystem: infra
tags: [python-stdlib, flock, controller-claim, safety-state, tdd]

requires:
  - phase: 08-offline-intake-controller-safety
    provides: target-wide claim record, shared pause and barrier in `_controller_claim.py`
  - phase: 10
    provides: account safety state, state lock and genesis check in `_safety_state.py`
provides:
  - session claim held by a token digest, per-command lock with nonce, shared child lock
  - composite check `controller_command`, job check `require_job`, origin check, runner lease
  - release, rebind, barrier conversion and clear, command state
  - operator approval reading and started/done action events
affects: [11-02, 11-03, 11-04, 11-05, 11-06, 11-07, 11-08, 11-09]

actuals:
  tokens: 32612
  tasks: 2
  commits: 4
commits: 4
plan_head_before: 11c273399e7b45c9b3e0a11c448d80a06cdadd0b
plan_head_after: 5a88508039ee1918bdf941f954e7c59fe4be9815

tech-stack:
  added: []
  patterns:
    - "Phase 8 modules are imported function-locally by `_nominated_runner`"
    - "One flock on the state root directory between reporters, conversion and clear"

key-files:
  created:
    - tests/test_controller_session.py
  modified:
    - factory/bin/_controller_claim.py
    - factory/bin/_safety_state.py
    - factory/bin/_nominated_runner.py

key-decisions:
  - "A factory child probes claim.lock with a shared, not exclusive, non-blocking flock"
  - "A report that cannot take the reporters' lock closes the claim directory before the job pauses and again after them"
  - "The runner lease refuses an unset HOME unless a session is adopted, for verify-* too"

requirements-completed: []

duration: 49min
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 01: Controller Session Core Summary

**A token-held session claim with a per-command flock, one composite check with a runner lease, and release, barrier clear, approval and event functions. No running command calls any of it yet.**

## Performance

- **Duration:** about 49 min
- **Started:** 2026-12-30T16:14Z
- **Completed:** 2026-12-30T17:03Z
- **Tasks:** 2
- **Files modified:** 4

## Platform

Lock cases ran with real child processes on macOS 27.3.1, arm64, Python 3.14.7, in temporary directories.
**Linux: NOT RUN. Python 3.10: NOT RUN.**

## Task Commits

1. **Task 1: one session holds the target** - `656e4c7` (test, RED), `7422383` (feat)
2. **Task 2: release, barrier, approvals, events** - `a771866` (test, RED), `5a88508` (feat)

## Verification

Every run had `HOME` set to a new temporary directory.

| Command | Observed |
|---------|----------|
| Task 1 verify 1 (`test_controller_session`, no skips) | at Task 1: 42 ran, 0 skipped, exit 0; at the end: 68 ran, 0 skipped, exit 0 |
| Task 1 verify 2 (`test_controller_claim test_nomination_imports test_safety_state`) | 53 ran, OK, exit 0 |
| Task 2 verify (six modules) | 188 ran, OK, exit 0 |
| `grep -c "def controller_command" factory/bin/_nominated_runner.py` | 1 |
| Every `tests/test_*.py` except `test_phase_loop`, at `5a88508`, under a `pwd.getpwuid` guard | 49 modules, 987 ran, 0 failures, 0 errors, 0 skipped |

`test_phase_loop` was left out: it starts a shell without `HOME`, which an in-process guard cannot cover. It does
not import the changed modules. The full suite is still owed in 11-08.

The guard recorded 4 account-home lookups without `HOME`, all from existing `_proof_cli.py` code, and redirected
them to a path that does not exist. It recorded none from the safety state or claim modules. It covers the test
process only, not subprocesses.

No existing test file was edited.

## TDD Gate Compliance

RED then GREEN commits exist for both tasks. Task 1 RED failed at import (the names did not exist), so it showed no
per-assertion failures. Task 2 RED ran 68 tests with 8 failures and 38 errors.

## Review of the unchecked plan edit `3f33140`

**Job-worktree origin check: agrees with the source.** `job merge` and `job publish` push to `origin` with the job
worktree as working directory. A worktree without `.git` resolves to the checkout. Both are tested. If
`rev-parse --git-dir` fails, the check is skipped; a push from there would also fail.

**Lock failure in `report_failure`: two statements needed care.**

1. "The mode-0 fallback, which a clear never undoes" holds only for a direct clear. `convert_barrier` plus an
   approved `clear_barrier` removes it, and a report that failed to lock does not exclude that. A barrier applied
   only as written could therefore be cleared while the report was still pausing jobs. Handled by applying mode 0
   before the job pauses and again after them (tested). **Residual:** if the process crashes after such a
   convert-and-clear and before the second apply, only the job pauses already made hold.
2. "The report fails closed" versus the existing contract "an unknown job id writes nothing": the existing
   contract was kept. An unknown job raises `unknown job` and leaves no barrier.

Also: a missing state root is not treated as a lock failure, because no claim directory can exist there.

`clear_shared_pause` still does not take the reporters' lock, as the plan says. No `factory/bin` code constructs
`RecoveryGate` or calls `resume`, so no command reaches it.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Shared probe of `claim.lock` in a factory child**
- **Found during:** Task 1
- **Issue:** the plan asks for a `LOCK_EX|LOCK_NB` probe that must fail. Two sibling children of a dead owner
  probing at once could each read the other's probe as a living owner.
- **Fix:** probe with `LOCK_SH|LOCK_NB`. Only an exclusive holder refuses it.
- **Verification:** `test_a_shared_probe_of_another_child_is_not_the_owner`
- **Committed in:** `7422383`

**2. [Rule 2 - Missing critical] Barrier applied again after the job pauses**
- **Found during:** Task 2. Described in the review above.
- **Committed in:** `5a88508`

**Total deviations:** 2 auto-fixed. No scope added beyond the items below.

## Choices the plan did not fix

- Two helpers not in the artifact list: `claim_recorded`, `started_before`.
- A malformed token is refused as `no controller session`; an adopted session for another target as
  `target mismatch`.
- `require_job` refuses an `issue_url` that is present but `None`.
- `start_session` and `bind_session` refuse a record too large to read back (a long non-ASCII checkout path).
- Action events carry a `sequence` number, because `at` has whole seconds and "later done" needs an order. Events
  are read with a 65536-byte limit, not 4096.
- `start_action` refuses `fields` without a non-empty `reason`.
- The marker is checked with `lstat`, so a dangling link at its name also blocks.

## Concerns for later plans

- **11-02, 11-03:** `read_approval` does not compare `repository_id` or `repository` with the state (it is given
  neither). Each caller must, or an approval for another target is accepted.
- **11-03:** `clear_barrier` turns an exception from `may_clear` into `False`. Keep the refusal reason inside
  `may_clear`, as takeover's `confirm` does.
- **11-05:** an adopted session holds only the digest, so it cannot give a factory child the token.
- **11-06, 11-07:** the lease refuses `home not set` when `HOME` is absent and nothing is adopted. Tests that
  remove `HOME` around runner calls need an adopted session; children they start need the token.
- **11-08 (D-17):** the planned assertion expects `safety state refused: not set up`. That needs an adopted session
  or a token in that test. Without one, `confirm` refuses with `no controller session` first.
- **11-09 limit:** the origin check reads URL settings only. It does not look at `remote.origin.vcs` or
  `core.sshCommand`.

## Known Stubs

None.

## User Setup Required

None. `job state-setup` was not run against the real HOME.

## Next Phase Readiness

11-02 can connect the session commands to these functions. HOST-03 and HOST-05 stay open: nothing calls the check
from a running command until 11-08.

## Self-Check: PASSED

The four files listed under key-files exist, and commits `656e4c7`, `7422383`, `a771866` and `5a88508` are
ancestors of HEAD.

---
*Phase: 11-single-host-controller-safety-and-operator-exits*
*Completed: 2026-12-31*
