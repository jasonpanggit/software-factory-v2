---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 06
subsystem: testing
tags: [python-stdlib, unittest, test-fixtures, controller-session, ast-gate, lock-check]

requires:
  - phase: 11-01
    provides: controller session, adoption, `controller_command`, the runner lease
  - phase: 11-02
    provides: "`controller_state` in `job` and the session commands"
  - phase: 11-05
    provides: factory children get the session, role processes do not
provides:
  - "`tests/controller_fixtures.py`: the one D-10 setup step (`github_origin`, `hold_controller`, `claim_after`)"
  - "`tests/real_home_guard.py`: suite runner that fails on a real-home fallback from a state reader"
  - exact-text gate for every existing-test edit of the phase
  - a test of job creation's own lost-state refusal
  - the dated macOS lock record
affects: [11-07, 11-08, 11-09]

actuals:
  tokens: 8211
  tasks: 3
  commits: 3
commits: 3
plan_head_before: 523e7be0a24e641c9c80bbd7f1afc7a78ff526db
plan_head_after: e41d05e86e992de9fe831f21b8f53e851a6f4d14

tech-stack:
  added: []
  patterns:
    - "Tests take a real session in a temporary HOME; no check is patched"
    - "Existing-test edits are pinned by line, placement and AST against base 0fd18d1"

key-files:
  created:
    - tests/controller_fixtures.py
    - tests/real_home_guard.py
    - tests/test_controller_enforcement.py
    - .planning/phases/11-single-host-controller-safety-and-operator-exits/11-test-edit-gate.py
    - .planning/phases/11-single-host-controller-safety-and-operator-exits/11-LOCK-CHECK.md
  modified:
    - tests/test_factory.py
    - tests/test_capacity_safety.py

key-decisions:
  - "The gate checks the approved place (end of method, or before/after a named statement) and compares ASTs, not only class and method"
  - "The enforcement test holds its session in a HOME of its own, so it stays valid after 11-07 adds item 5"
  - "The guard refuses to run the suite when HOME is unset or is the account's home"

requirements-completed: []

coverage:
  - id: D1
    description: "Two existing modules run with a temporary session and pass"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "tests/test_factory.py, tests/test_capacity_safety.py, tests/test_disposition_marker_fixture.py"
        status: pass
    human_judgment: false
  - id: D2
    description: "The gate accepts the approved edits and refuses other ones"
    verification:
      - kind: unit
        ref: "11-test-edit-gate.py --self-test"
        status: pass
    human_judgment: false
  - id: D3
    description: "Job creation itself refuses safety state lost after the runner's checks"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "tests/test_controller_enforcement.py#CreationRefusalTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "No state reader of the test process falls back to the account's home"
    verification:
      - kind: other
        ref: "tests/real_home_guard.py --self-test, and the suite at e41d05e"
        status: pass
    human_judgment: false
  - id: D5
    description: "Parent and child lock behaviour on macOS is recorded"
    verification:
      - kind: other
        ref: "11-LOCK-CHECK.md"
        status: pass
    human_judgment: false

duration: "not measured reliably (see Performance)"
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 06: Test Setup, Gate and Lock Record Summary

**Existing tests now have one helper that takes a real controller session in a temporary HOME, two modules use it, an exact-text gate pins every existing-test edit of the phase, and the macOS lock result is recorded. Nothing is enforced yet. Plan 11-08 cannot pass as written: two Phase 11 test modules will fail when enforcement goes on (see below).**

## Performance

- **Started:** 2026-12-30T19:26:50Z
- **Completed:** 2026-12-31T01:59Z
- **Duration:** the wall clock between these includes a gap of several hours between two commands, so no work
  duration is claimed.
- **Tasks:** 3
- **Files:** 5 created, 2 modified, and this summary

## Platform

macOS 27.3.1, arm64, Python 3.14.7. Offline. **Linux: NOT RUN. Python 3.10: NOT RUN. CI: NOT RUN** (not pushed).

## Task Commits

1. **Task 1: helper, guard, `test_factory`, `test_capacity_safety`** - `059fdea` (test)
2. **Task 2: gate and creation refusal test** - `4d34f2f` (test)
3. **Task 3: lock record** - `e41d05e` (docs)

## Verification

Every test and factory command had `HOME` set to a new temporary directory, with the one exception named under
Issues Encountered.

| Command | Observed |
|---------|----------|
| `real_home_guard.py --self-test` | `tests: 0; real-home fallbacks: 1`, exit 0 |
| `unittest test_factory test_capacity_safety test_disposition_marker_fixture` | 189 ran, OK, exit 0 |
| `11-test-edit-gate.py --self-test` | `self-test: 5 of 5 refused`, exit 0 |
| `11-test-edit-gate.py` | `approved test edits: ok, 4 of 14 files changed`, exit 0 |
| `unittest test_controller_enforcement test_safety_state` | 35 ran, OK, exit 0 |
| `unittest test_controller_session test_controller_plumbing test_controller_claim test_recovery_gate` | 169 ran, OK, no skips, exit 0 |
| Full discovery at `e41d05e` through the guard, without `test_python_launcher_skips_python39` | 1144 ran, OK, 0 skipped, `real-home fallbacks: 0` |

Also checked:

- The diff of the two existing test files is 6 added lines, none with `assert`.
- With the `require_safety_state` call removed from `cmd_create` in a temporary copy, the new test failed: the
  message became the ledger claim's `nomination ledger is unavailable`.
- A holder made by the helper passes the real `controller_command` with `verify_origin=True`.

## TDD Gate Compliance

Task 2 is marked `tdd="true"` but changes no product code, so there is no RED then GREEN pair. The refusal it
tests already existed. The mutation run above is the evidence that the test can fail.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] The gate is stricter than the plan text**
- **Issue:** "class and method" alone would accept a statement moved within the method, and whitespace removal
  alone would accept a changed string literal.
- **Fix:** it also checks the approved place in the method and compares the AST without the approved statements
  to the base AST. Wrapped statements and added blank lines outside strings are still accepted.
- **Committed in:** `4d34f2f`

**2. [Rule 2 - Missing critical] The guard checks HOME before running the suite**
- **Issue:** run without a temporary HOME, the suite would use the real one; the fallback guard does not see that.
- **Fix:** exit 2 when HOME is unset or is the account's home.
- **Committed in:** `059fdea`

**Total deviations:** 2 auto-fixed. No existing-test edit beyond items 1 and 2.

## Choices the plan did not fix

- To keep its product imports to `_controller_claim` and `job`, the helper reads the state root, target and genesis
  id from `job`'s `controller_state`, and looks for the existence record by its literal file name.

## Probe for 11-07 and 11-08

Done in a throwaway copy of the tree (now deleted), to test whether the approved setup text is enough. The copy had
items 3 to 11 and D-17 exactly as approved (the gate accepted 14 of 14) and a rough 11-08 wiring around the real
`controller_command` and `controller_run_lease`. It is not the product code.

- **Full suite with the wiring:** 1145 ran, 12 failures, 0 real-home fallbacks.
- **One failure was the probe's own fault** (`test_safety_state`, lost ledger): its re-entry before `begin` was
  strict. With `ledger_later=True` there, as a lease re-entry is, the runner modules ran 145 tests, OK.
- **With `dispatch` holding the command for the whole launch:** `test_factory`, `test_nominated_runner`,
  `test_nominated_grant` and `test_effect_callsites` passed; only the launch tests below failed.
- **Result for D-10 and D-17:** no test that exists at `0fd18d1` needed any change beyond the approved text.

**Needs a decision before 11-08.** These tests were added by this phase, are not in 11-08's `files_modified`, and
failed in the probe. 11-08 says to stop if any other existing test fails.

1. `tests/test_controller_plumbing.py`, `LaunchEnvironmentTests` (from 11-05): 10 of the 12 failures. It gives
   `dispatch.main` a made-up token and nonce and no session. Adding a session is **not** enough; in the probe it
   still failed because:
   - the made-up nonce makes `dispatch` a factory child, refused `claim lost`;
   - a held command removes the token from `os.environ`, so `dispatch` passes `env=None` for an ordinary job, and
     the assertions read `call.kwargs["env"]`;
   - `GH_REPO` is now in the role's environment.
   Its assertion lines have to change.
2. `tests/test_operator_exits.py`, `AbandonTests.test_advance_cannot_reach_abandoned` (from 11-03): it calls
   `job main` without the token and gets `no controller session`. It needs the token for that one call.

**Not measured by the probe:** `write_once` on the ordinary `advance` and `merge` paths (D-08), the refused-gate
handling in `cmd_merge`, the new subcommands, the reset changes, and `gate` holding its command.

## Concerns for later plans

- **11-07:** several approved statements are long; the gate accepts them wrapped.
- **11-07, 11-08:** items 6 and 9 to 11 use the helper's default `repository_id` 990001, while
  `nomination_fixtures.REPOSITORY_ID` is 9001. Nothing compared them in the probe.
- **11-08:** the guarded full suite takes about 15 to 16 minutes here.

## Issues Encountered

- `test_phase_loop.PhaseLoopTests.test_python_launcher_skips_python39` starts `bash
  scripts/factory-python.sh -c "print('supported')"` with no `HOME`. My probe's full-suite run included it, so one
  short process ran without a temporary `HOME`. It runs no factory command and no state reader. The run at
  `e41d05e` left it out. The guard command in 11-08 and 11-09 includes it, and the guard does not cover
  subprocesses.
- The lock record shows that reset is excluded through the account state lock; no `state-setup --reset` command was
  run beside a running command.

## Known Stubs

None.

## User Setup Required

None. `job state-setup`, a reset and the lock check were not run against the real HOME.

## Next Phase Readiness

11-07 can start: the helper supported all of items 3 to 11 in the probe. 11-08 needs the decision above first.
HOST-03 stays open.

## Self-Check: PASSED

The five created files exist, and commits `059fdea`, `4d34f2f` and `e41d05e` are ancestors of HEAD.

---
*Phase: 11-single-host-controller-safety-and-operator-exits*
*Completed: 2026-12-31*
