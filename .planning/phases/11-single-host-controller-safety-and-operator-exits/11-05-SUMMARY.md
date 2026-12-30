---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 05
subsystem: infra
tags: [python-stdlib, subprocess-environment, controller-session, pins, tdd]

requires:
  - phase: 11-01
    provides: command lock and nonce, kept session values in `_nominated_runner`, adopted sessions
provides:
  - "`controller_child_environment`: a factory child of a running command gets the token and nonce"
  - both values removed for role and model-probe processes on every `dispatch` path
  - seven more modules pinned for a run whose grant binds a nomination
affects: [11-06, 11-07, 11-08, 11-09]

actuals:
  tokens: 7164
  tasks: 2
  commits: 4
commits: 4
plan_head_before: a0e0bd76df7e78644b8067be74cdc827721cbc72
plan_head_after: d9d55914465230d2a7e3c658eef2fa3927677f72

tech-stack:
  added: []
  patterns:
    - "Launch environments drop the two variables by literal name at the launch site"

key-files:
  created:
    - tests/test_controller_plumbing.py
  modified:
    - factory/bin/_nominated_runner.py
    - factory/bin/_nominated_executor.py
    - factory/bin/_nominated_validation.py
    - factory/bin/job
    - factory/bin/dispatch
    - factory/bin/_nominated_git_guard.py
    - factory/bin/_proof_cli.py

key-decisions:
  - "`job runner-inputs` gets neither value: it runs no check and starts git in the builder's worktree"
  - "An adopted session without a given token forwards nothing, so the child is refused"

requirements-completed: []

coverage:
  - id: D1
    description: "A factory command started by a command that holds the lock passes the check; no lock descriptor is added"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "tests/test_controller_plumbing.py#FactoryChildTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Role and model-probe processes receive neither the token nor the nonce through dispatch"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "tests/test_controller_plumbing.py#LaunchEnvironmentTests (fake copilot)"
        status: pass
    human_judgment: false
  - id: D3
    description: "A grant with a nomination pins the connected modules; a run without one pins what it did"
    verification:
      - kind: unit
        ref: "tests/test_controller_plumbing.py#PinTests"
        status: pass
      - kind: unit
        ref: "tests/test_nomination_run.py#test_runs_without_nomination_read_no_comment"
        status: pass
    human_judgment: false

duration: 24min
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 05: Controller Plumbing Summary

**A factory child of a running command now gets the session token and nonce, role and model-probe processes started by `dispatch` get neither, and a nomination grant pins seven more modules. No command refuses anything new.**

## Performance

- **Duration:** about 24 min
- **Started:** 2026-12-30T19:00Z
- **Completed:** 2026-12-30T19:24Z
- **Tasks:** 2
- **Files modified:** 8

## Platform

macOS 27.3.1, arm64, Python 3.14.7. Offline, with a fake `copilot`. **Linux: NOT RUN. Python 3.10: NOT RUN.**

## Task Commits

1. **Task 1: a nested factory command belongs to the running command** - `6a36606` (test, RED), `64784cc` (feat)
2. **Task 2: strip the session on every launch path, pin the modules** - `a7b5fef` (test, RED), `d9d5591` (feat)

RED runs: 6 tests with 6 failures (Task 1), 11 tests with 15 failing cases (Task 2).

## Verification

Every run had `HOME` set to a new temporary directory.

| Command | Observed |
|---------|----------|
| Task 1 verify (six modules) plus `test_effect_callsites`, at Task 1 | 271 ran, OK |
| Task 2 verify (ten modules), at `d9d5591` | 346 ran, OK |
| Every other `tests/test_*.py` except `test_phase_loop`, under a `pwd.getpwuid` guard | 42 modules, 775 ran, 0 failures, 0 errors, 0 skipped, 0 guard hits |
| `test_phase_loop` without `test_python_launcher_skips_python39` | 22 ran, 0 failures, 0 errors |
| `grep -c controller_child_environment factory/bin/_nominated_executor.py` | 2 |
| `grep -c _controller_claim factory/bin/_nominated_validation.py` | 1 |

**Not run:** `test_python_launcher_skips_python39`. It starts a shell without `HOME`.

No existing test file was edited.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] `job runner-inputs` gets neither value**
- **Found during:** Task 1
- **Issue:** the runner starts `runner-inputs` while it holds the lock, so the plan's rule (any script under
  `factory/bin`) would give it both values. It runs no check, so nothing removes them again, and it runs `git` in
  the builder's worktree. The plan's prohibition names `git`. Its statement that commands without a check "start no
  model-controlled code" does not cover git configuration in that worktree.
- **Fix:** `controller_child_environment` leaves `job runner-inputs` unchanged. It needs no session.
- **Verification:** `test_nothing_else_gets_them`
- **Committed in:** `64784cc`

**Total deviations:** 1 auto-fixed.

## Choices the plan did not fix

- The program is `argv[0]`, or `argv[1]` after `sys.executable`. It must be an absolute path directly in
  `root/factory/bin`. A factory path later in the arguments does not count.
- `acp_has_model` also removes both when it is given `env=None`.

## Concerns for later plans

- **Adopted sessions (11-06, 11-07, 11-08):** an adopted session holds only the digest. With
  `FACTORY_CONTROLLER` also set, as the planned `hold_controller` does, children receive the token and pass (tested with a
  hand-made adopted session). Adopted
  alone, they receive nothing and are refused `no controller session` (tested). A test that clears `os.environ`
  after `hold_controller` and then starts factory children needs to keep the variable.
- **Same setups:** a child reads safety state from the `HOME` in its environment, not from the adopted `home`.
  A setup that passes `home=` must run with that `HOME`. `test_nomination_run` already does.
- **11-08:** if the skill prefixes every factory command with the token, a `runner-inputs`, `summary` or
  `state-setup` run from the session's shell passes it on to its `git` and `gh` calls. This plan only stops the
  factory adding it. Either do not prefix those three, or remove the variables in `job` for them.
- **11-09 limit:** `CopilotRoles.invoke` in `_proof_cli.py` (only `tests/live_validation.py` uses it) and
  `doctor` (`copilot --version`) do not remove the values. Neither is a launch path of `dispatch` or of a checked
  command.
- **Later phases:** `test_every_module_a_factory_command_imports_is_pinned` fails when a new module is connected
  without being pinned.

## Known Stubs

None.

## User Setup Required

None. `job state-setup` was not run against the real HOME.

## Next Phase Readiness

11-06 can start. HOST-03 stays open: no factory command refuses for lack of a session until 11-08.

## Self-Check: PASSED

`tests/test_controller_plumbing.py` exists, and commits `6a36606`, `64784cc`, `a7b5fef` and `d9d5591` are
ancestors of HEAD.

---
*Phase: 11-single-host-controller-safety-and-operator-exits*
*Completed: 2026-12-31*
