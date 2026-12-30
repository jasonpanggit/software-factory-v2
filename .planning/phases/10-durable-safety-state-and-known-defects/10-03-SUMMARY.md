---
phase: 10-durable-safety-state-and-known-defects
plan: 03
subsystem: infra
tags: [capacity, intake-recovery, fail-closed, documentation, safety-state, python]

requires:
  - phase: 10-durable-safety-state-and-known-defects
    provides: "plan 10-01: `job state-setup`, the reset approval format and the refusal categories"
  - phase: 08-offline-intake-controller-safety
    provides: "blocks_new_nomination, read_durable_job, the interrupted-intake reconcile step (open items O-23, O-25)"
provides:
  - "A finished nomination-bound job holds its capacity slot until its finish is confirmed durable (O-23)"
  - "Any ordinary store error in interrupted-intake recovery refuses a marked job and never reaches a legacy one (O-25)"
  - "README subsection and four factory skill rules for setup, refusal, reset and limits"
affects: [10-04, phase-11]

actuals:
  tokens: 4109
  tasks: 2
  commits: 3
commits: 3
plan_head_before: adc80c72187e205d5e5d808198c827553c1af6a1
plan_head_after: b9cb20a9c71926bd0e68cc1a9d891c2208c860c1

tech-stack:
  added: []
  patterns:
    - "An unconfirmed finish counts as not finished, for capacity as for admission"

key-files:
  created:
    - tests/test_safety_job_defects.py
  modified:
    - factory/bin/job
    - README.md
    - .github/skills/factory/SKILL.md

key-decisions:
  - "`running` reuses blocks_new_nomination, so capacity and admission use one definition of a confirmed finish"

requirements-completed: []  # HOST-06 support only; it is not accepted by this plan

coverage:
  - id: D1
    description: "An unconfirmed terminal state of a marked job keeps its slot; unmarked jobs are never read (O-23)"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_job_defects.py#CapacityTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "An unexpected store error refuses a marked job and stays quiet without a readable job.json (O-25)"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_job_defects.py#RecoveryTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Operator documentation for setup, refusal, reset and the uncovered paths"
    requirement: HOST-06
    verification:
      - kind: other
        ref: "grep for state-setup in README.md and SKILL.md, HOST-06 in README.md"
        status: pass
    human_judgment: true
    rationale: "The greps show only that the text exists, not that it is correct or complete."

duration: 9min
completed: 2026-12-30
status: complete
---

# Phase 10 Plan 03: Capacity, Intake Recovery and Operator Documentation Summary

**An unconfirmed finish no longer frees a capacity slot, a surprising store error no longer slips through intake
recovery, and the README and factory skill now say that nomination runs need `state-setup`.**

HOST-06 is **not accepted** by this plan.

## What changed in `factory/bin/job`

- `running` also counts a job in a terminal stage that has the `nomination` key and for which
  `blocks_new_nomination` is true. The key test comes first, so unmarked jobs never call it.
- `blocks_new_nomination` and `reconcile_interrupted_nomination` now handle `Exception`, not a fixed list.
  `BaseException` is still not caught. The unused `NominationStoreError` import in the reconcile step is gone.

## Task commits

| Task | Commit | What |
|------|--------|------|
| 1 RED | `28f8f0b` test | Capacity and intake recovery tests |
| 1 GREEN | `2618477` fix | The two fixes |
| 2 | `b9cb20a` docs | README subsection, four skill rules |

## Verify results, as observed

All test runs had `HOME` set to a new temporary directory. Python 3.14.7, macOS.

| Check | Result |
|-------|--------|
| New tests before the fix | 9 tests: 3 failures, 6 errors (the errors are the injected `RuntimeError` escaping) |
| Task 1 verify (4 modules) | 186 tests, OK, exit 0 |
| Extra: the 13 modules listed below | 314 tests, OK, exit 0 (249 s) |
| Task 2 verify (3 greps) | exit 0 each |
| `git diff --check` on the documentation | exit 0 |
| Existing test files changed | none |
| Full offline suite | **NOT RUN** (plan 10-04) |
| Python 3.10, Linux | **NOT RUN** |

Extra modules: `test_factory`, `test_disposition_marker_fixture`, `test_nominated_integration`,
`test_nomination_store`, `test_nomination_queue`, `test_nomination_provenance`, `test_effect_checkpoint`,
`test_phase8_scenarios`, `test_controller_claim`, `test_safety_state`, `test_effect_callsites`,
`test_state_genesis`, `test_nomination_imports`.

The acceptance line "the failed-sync test fails when the new condition in `running` is removed" rests on the RED
run, made before the condition existed. I did not remove it again afterwards.

## TDD Gate Compliance

Task 1 has a `test(10-03)` commit before its `fix(10-03)` commit. The RED record
(`.gsd/tdd-evidence/10-03/task1.json`, ignored by git) returned `RED_EVIDENCE_OK`. Target:
`CapacityTests.test_a_marked_terminal_job_whose_file_sync_fails_still_holds_its_slot`; it failed on the planned
assertion (`running` returned no job), with no import or fixture fault. The durable-terminal, unmarked-job and
interrupt tests passed before the fix; they are controls.

## Deviations from Plan

None in code behaviour. The documentation says more than the plan's action list where the implementation requires
it:

- A ledger problem is refused by `claim`, not by the first admission check, with
  `nomination ledger is unavailable; this comment may now be used up` (10-01 deviations 1 and 2). The README
  describes this, and the third skill rule covers that message as well as `safety state refused`.
- The README also says that setup refuses a checkout holding `factory/.local-state`, that a ledger from before
  this change is adopted without reading its entries, that an interrupted setup or reset needs a reset, and that
  another HOME, user or host is not covered.

## Limits

- Live-path nomination jobs carry no `nomination` marker, so capacity for them is unchanged. The recorded minimum
  change for O-23 is "for marked jobs". No production code creates a marked job.
- For a finished marked job, every capacity check (including `job queue`) now syncs and reads its `job.json`
  through `_nomination_store`. A lasting sync or read error keeps the slot taken until it is fixed; no command
  overrides it.
- A `job.json` that cannot be read at all still refuses enumeration, as before; that is not new.
- `KeyboardInterrupt` and other `BaseException`s are not contained, by design.
- The documentation was not independently reviewed, and no setup or reset command was run against a real account.

## Not changed

STATE.md, ROADMAP.md, state.json and REQUIREMENTS.md were not edited (the orchestrator owns state).
`08-OPEN-ITEMS.md` still lists O-23 and O-25 as open; this plan does not include updating it. No push, model call,
GitHub or network use. After the runs, none of the five safety-state names exists in the real HOME.

## Known Stubs

None.

## Self-Check: PASSED

The three commits are ancestors of HEAD; `tests/test_safety_job_defects.py` and this summary exist.
