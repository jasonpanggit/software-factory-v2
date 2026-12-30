---
phase: 10-durable-safety-state-and-known-defects
plan: 01
subsystem: infra
tags: [safety-state, replay-ledger, genesis, fail-closed, python]

requires:
  - phase: 08-offline-nomination-controls
    provides: _state_genesis (create_genesis, verify), _validation_state file primitives
  - phase: 08.2-operator-run-nomination
    provides: nomination admission path and replay ledger
provides:
  - "Account safety state under HOME, created only by `job state-setup`, replaced only by `--reset` with an approval file"
  - "A replay ledger that never creates itself; claim runs the full state check under a shared lock"
  - "Comment cutoff enforced at `job create`, at the claim and at the runner re-check"
affects: [10-02, 10-03, 10-04, phase-11]

actuals:
  tokens: 17805
  tasks: 3
  commits: 6
commits: 6
plan_head_before: 1e609fc6d946cda8be6c93b687ea60f7153bb894
plan_head_after: 8f93b5b5ba7e58c942ea71ba479fca6bda08d910

tech-stack:
  added: []
  patterns:
    - "Existence record written last, so an interrupted setup reads as partial"
    - "Reads never create, repair or sync state"

key-files:
  created:
    - factory/bin/_safety_state.py
    - tests/test_safety_state.py
  modified:
    - factory/bin/job
    - factory/bin/_nominated_ledger.py
    - factory/bin/_nominated_runner.py
    - factory/bin/_nominated_validation.py
    - factory/bin/_state_genesis.py
    - tests/test_nomination_run.py
    - tests/test_state_genesis.py

key-decisions:
  - "A ledger problem found before `create` is refused by claim(), not by the two earlier checks (see Deviations)"
  - "Approval deletion and the reset preconditions live in _safety_state.use_reset_approval; cmd_state_setup stays the one create_genesis caller"

requirements-completed: []  # HOST-06 is NOT accepted by this plan (plan prohibition); it is left open

coverage:
  - id: D1
    description: "State is created only by job state-setup; admission and claim refuse without it"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_state.py#SetupTests, SourceTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Loss and partial state refuse without repair; only an approved, logged reset restores"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_state.py#LossTests, ResetTests, InterruptedResetTests"
        status: pass
    human_judgment: true
    rationale: "The HOST-06 edge probe is unclassified and unresolved; the list of loss cases may be incomplete."
  - id: D3
    description: "A second checkout and the runner re-check honor the same state and cutoff"
    requirement: HOST-06
    verification:
      - kind: integration
        ref: "tests/test_safety_state.py#SecondCheckoutTests, RunnerStateTests"
        status: pass
    human_judgment: false

duration: 36min
completed: 2026-12-30
status: complete
---

# Phase 10 Plan 01: Durable Safety State Summary

**Safety state now lives under HOME, outside every checkout. It is created only by `job state-setup`, and the
nomination path refuses when it is lost, partial, unreadable or older than a reset.**

HOST-06 is **not accepted** by this plan, and the factory is **not** stopped for every command.

## Coverage, as it is

"The factory stays stopped" covers nomination admission (`job create` on a nomination grant) and the runner's
re-check before each effectful action of a nomination run. It does **not** cover labeled-queue runs, runs without a
nomination comment, or `job publish`, `job merge-nominated` and `dispatch` run by hand. Phase 11 connects those.

**Operational consequence:** with this code, the live nomination path refuses until the operator runs
`job state-setup ID OWNER/NAME`. Comments created at or before that moment are then refused. I did not run it
against the real HOME.

## Task commits

| Task | Commit | What |
|------|--------|------|
| 1 (tracer) | `e2f7705` feat | `_safety_state.py`, `job state-setup`, ledger never self-creates, D-07 and D-08 edits |
| 2 RED | `be2538f` test | Loss, partial state and reset tests |
| 2 GREEN | `32ebcd2` feat | `--reset APPROVAL`, `retire`, approval handling |
| 3 RED | `016211d` test | Second checkout and runner re-check tests |
| 3 GREEN | `d98a535` feat | Runner re-check, genesis docstring |
| follow-up | `8f93b5b` test | Retired directory keeps the original genesis record |

## Verify results, as observed

All test runs had `HOME` set to a new temporary directory. Python 3.14.7, macOS (Darwin 27.3.0).

| Check | Result |
|-------|--------|
| Task 1 verify | First run FAILED (22 tests, 1 error; deviation 1). Then 23 tests, OK |
| Task 2 verify | 33 tests, OK |
| Task 3 verify, test modules | First run FAILED (80 tests, 1 error; deviation 2). Then 82 tests, 0 skipped, exit 0 (555 s) |
| Task 3 verify, no other existing test changed since `4c7f72e` | exit 0, no files listed |
| Task 3 verify, numstat of the two approved edits | exit 0: `4 0` and `2 1`; the diff matches the approved hunks |
| After `8f93b5b` (test-only): `test_safety_state test_state_genesis test_nomination_imports` | 47 tests, 0 skipped, OK. The 82-test run was not repeated |
| Extra, at `d98a535`: the 13 modules listed below | 422 tests, OK (186 s) |
| Full offline suite | **NOT RUN** (plan 10-04) |
| Python 3.10, Linux | **NOT RUN** |

Extra modules: `test_capacity_safety`, `test_disposition_integration_offline`, `test_disposition_marker_fixture`,
`test_factory`, `test_controller_claim`, `test_nomination_tracer`, `test_nomination_queue`,
`test_nomination_invalidation`, `test_recovery_gate`, `test_effect_callsites`, `test_effect_checkpoint`,
`test_phase8_scenarios`, `test_phase8_report`.

## TDD Gate Compliance

Tasks 2 and 3 each have a `test(10-01)` commit before their `feat(10-01)` commit. Both RED records returned
`RED_EVIDENCE_OK` from `check tdd-red-evidence`.

- **Task 2 target** `ResetTests.test_a_reset_keeps_the_ledger_and_retires_the_old_state`: exit 1 because
  `--reset` did not exist. The assertion that failed is the planned one. The damage-detection tests already passed,
  because Task 1 provides that detection.
- **Task 3 target** `RunnerStateTests.test_a_job_whose_record_is_removed_dispatches_no_effect`: exit 1 because the
  runner dispatched without looking at state. Second-checkout, precedence and admission cases already passed.
- Faults in my own new tests were fixed along the way: a too-broad HOME assertion (macOS creates `~/Library`)
  before the Task 3 RED commit; and, in the Task 2 GREEN commit, one `Refused` class taken from a different module
  load and one expected category (a failed sync of the approval directory reports `approval invalid`).

The tracer gate after Task 1 rests on the Task 1 verify run on the tree that was committed; I did not repeat it.

## Deviations from Plan

### Mechanism changes that keep the required behaviour

**1. [Rule 3 - Blocking] `require_safety_state` leaves `ledger unavailable` to `claim`**
- **Found during:** Task 1
- **Issue:** With the full check as the first statement in `cmd_create`, a shared ledger is refused before
  `JOBS.mkdir`. The existing `test_a_used_comment_cannot_create_a_second_job` then fails at
  `shutil.rmtree(jobs)` (`test_nomination_run.py:1011`, `FileNotFoundError`).
- **Fix:** The early check passes on that one category. `claim` runs the same `require_state` under the lock and
  refuses with the pinned ledger text before anything is published.
- **Effect:** A ledger problem is detected once at admission, not twice. An empty `factory/jobs/` may be created
  first, as for any other claim refusal. On the Phase 8 `nomination` gate path, which no production caller uses,
  the gate admits and the claim refusal then settles it.
- **Commit:** `e2f7705`

**2. [Rule 3 - Blocking] The runner re-check does the same, for the `create` action only**
- **Found during:** Task 3
- **Issue:** The same test failed again: the re-check refused before `create` was dispatched.
- **Fix:** In `require_nomination`, `ledger unavailable` is left to `claim` only when the active operation is
  `create`. Every other effectful action is refused by the re-check. Both sides have a test.
- **Effect:** For that case the refusal text is the claim's, not `nomination check refused: ...`.
- **Commit:** `d98a535`

**Reviewer attention:** deviations 1 and 2 narrow two checks the plan wrote as unconditional. The alternative is a
change to the existing test, which is not approved.

### Other
- `use_reset_approval` is one function beyond the plan's artifact list.
- `requirements-completed` is left empty although the template says to copy the plan's IDs, because the plan
  forbids describing HOST-06 as accepted. REQUIREMENTS.md, STATE.md, ROADMAP.md and state.json were not edited.

## Limits

- An approval written but never run stays usable while the state it names is unchanged. A copy of a
  `replaces: null` approval would be accepted again if the record became unreadable again.
- The approval is a receipt, not proof of identity. `no_factory_process_running` is the maintainer's statement;
  nothing checks it. The state lock only excludes setup, reset and claim.
- The cutoff is the local clock at setup or reset. A wrong clock, edited files or code run as the same OS user can
  set it lower. Another HOME (`$HOME` decides it), another user or another host is not covered.
- "Outside the checkout" is checked against the current checkout only.
- `claim` maps every state refusal to `nomination ledger is unavailable; this comment may now be used up`, also
  when no entry was written (for example `busy` during a reset), as the plan specifies.
- A pre-existing ledger is adopted without reading its entries.
- A first setup interrupted before the record leaves partial state. Only a reset recovers it.
- Retired state directories are never deleted, so they accumulate.
- No production code builds a Phase 8 module; `state_directory()` is only their declared state root.
- The HOST-06 edge probe is **unclassified and unresolved**.

## Reset approval format (for plan 10-03)

`job state-setup ID OWNER/NAME --reset APPROVAL`, where `APPROVAL` is an owner-only file outside the checkout with
exactly: `approved: true`, `action: "state-reset"`, `repository_id`, `repository`, `replaces` (the current
record's `genesis_id`, or `null` when no valid record can be read), `reason` (1 to 500 characters) and
`no_factory_process_running: true`. A valid-shaped file is deleted when used, whatever the outcome.

## Still to do

The phase's independent review must include `factory/bin/_nominated_ledger.py` (its earlier final code was never
independently re-reviewed) and its call sites: `cmd_create`, `require_nomination` and the pins in
`_nominated_validation.py`.

## Known Stubs

None.

## Self-Check: PASSED

The six commits are ancestors of HEAD; `_safety_state.py`, `test_safety_state.py` and this summary exist. None of
the five state names this plan creates exists in the real HOME.
