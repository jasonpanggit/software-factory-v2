---
phase: 10-durable-safety-state-and-known-defects
plan: 02
subsystem: infra
tags: [safety-state, fail-closed, witness, barrier, recovery, python]

requires:
  - phase: 10-durable-safety-state-and-known-defects
    provides: "plan 10-01: the safety-state directory that is the declared Phase 8 state root"
  - phase: 08-offline-intake-controller-safety
    provides: "authority, claim, fence, recovery and retry modules (unconnected)"
provides:
  - "External witness `witness/` for authority records, recovery and retry counters and stamped attempt registries"
  - "No authority record initialized, begun, settled or superseded after genesis loss; pause still works"
  - "Report barrier: pending file, or an inaccessible claim directory, when a failure cannot be recorded"
  - "`RecoveryGate.take_over_or_release`, the only sanctioned takeover entry (no caller)"
affects: [10-03, 10-04, phase-11]

actuals:
  tokens: 19022
  tasks: 3
  commits: 6
commits: 6
plan_head_before: 1940e7926092b7bc22f07741cd4415897fc100a4
plan_head_after: 8791fdbb2ef2089513896945b755bcfcb332b257

tech-stack:
  added: []
  patterns:
    - "Witness outside the directory it protects, synced on every use"
    - "Durable 'unrecorded' marker written before the record it guards"

key-files:
  created:
    - tests/test_safety_defects.py
  modified:
    - factory/bin/_nomination_authority.py
    - factory/bin/_recovery_gate.py
    - factory/bin/_retry_budget.py
    - factory/bin/_effect_fence.py
    - factory/bin/_controller_claim.py

key-decisions:
  - "take_over_or_release also releases a claim it took when take_over returns no epoch (see Deviations)"
  - "O-05 is met on the 'takeover stays disabled' option plus a releasing entry; direct take_over is unchanged"

requirements-completed: []  # HOST-06 support only; 10-01 left it open and this plan does not accept it

coverage:
  - id: D1
    description: "Lost authority records, counters and stamped registries are refused; no authority effect after genesis loss (O-04, O-06, O-19)"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_defects.py#AuthorityLossTests, RegistryLossTests, GenesisLossTests, CounterLossTests"
        status: pass
    human_judgment: true
    rationale: "Shown only against fakes; the stated limits list losses that are not detected."
  - id: D2
    description: "A failure that cannot be recorded leaves a barrier against progress (O-24)"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_defects.py#BarrierTests"
        status: pass
    human_judgment: true
    rationale: "O-24 is rated a blocker before production use; the job-local rule was not independently checked."
  - id: D3
    description: "A failed takeover through the sanctioned entry does not leave the claim held; nothing live uses takeover (O-05)"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_safety_defects.py#TakeoverTests"
        status: pass
    human_judgment: false

duration: 21min
completed: 2026-12-30
status: complete
---

# Phase 10 Plan 02: Known Defects in the Unconnected Phase 8 Modules Summary

**A lost authority record, counter or registry is now refused, a failure that cannot be recorded leaves a barrier,
and one takeover entry releases the claim after a failed step.**

No production code builds these modules, so every result below is shown **only against fakes**. HOST-06 is not
accepted by this plan.

## The two items added after the last independent check

Both are implemented as written and tested. Neither has been independently reviewed.

1. **A job-local failure report leaves the barrier unless the job's authority reads back as paused.**
   `report_failure` in `_controller_claim.py`: when the jobs cannot be listed, or the named job cannot be paused
   and `_reads_paused` is not true, it creates a pending file through `_barrier` and raises `record unreadable`.
   Tests: `test_a_job_local_pause_that_cannot_be_written_leaves_a_barrier` (authority write failure; witness sync
   failure that blocks both the pause and the read back; jobs not listable), each asserting that `may_progress`
   stays False after the fault is cleared; and `test_a_job_local_job_that_reads_back_as_paused_needs_no_barrier`.
2. **`record_witness` is called on every successful load and syncs `witness/` and the state root each time.**
   `NominationAuthority.load` calls it after `_require_bound`, whether or not the witness is there; the function
   syncs `witness/`, then the state root, and a failed sync raises. Test:
   `test_every_load_syncs_the_witness_directory_and_the_state_root_and_a_failed_sync_is_retried` (each sync
   failing, a second load after a failed sync, and both syncs on two successful loads).

## Task commits

| Task | Commit | What |
|------|--------|------|
| 1 RED | `0479449` test | Lost records, counters, registry, genesis loss |
| 1 GREEN | `2c1d0cb` feat | Witness, genesis guards, counter headers |
| 2 RED | `ab10e52` test | Unrecordable failure |
| 2 GREEN | `85bde5f` feat | Barrier |
| 3 RED | `1fd02a4` test | Releasing takeover entry |
| 3 GREEN | `8791fdb` feat | `take_over_or_release` |

## Verify results, as observed

All test runs had `HOME` set to a new temporary directory. Python 3.14.7, macOS. Run at `8791fdb`.

| Check | Result |
|-------|--------|
| Task 1 verify (7 modules) | 107 tests, OK |
| Task 2 verify (5 modules) | 97 tests, OK |
| Task 3 verify (2 modules) | 64 tests, OK |
| Full offline suite | 924 tests, OK, exit 0 (813 s) |
| Existing test files changed since `1940e79` | none; only `tests/test_safety_defects.py` added |
| `_state_genesis.py` (`FAMILIES`) | unchanged |
| Python 3.10, Linux | **NOT RUN** |

## TDD Gate Compliance

Each task has a `test(10-02)` commit before its `feat(10-02)` commit, and each RED record returned
`RED_EVIDENCE_OK` from `check tdd-red-evidence` (records under `.gsd/tdd-evidence/10-02/`, ignored by git).

| Task | RED target | Failed on |
|------|-----------|-----------|
| 1 | `GenesisLossTests.test_no_authority_is_initialized_after_genesis_loss` | load after genesis loss was not refused |
| 2 | `BarrierTests.test_an_interrupted_report_leaves_a_barrier` | no pending file after the interruption |
| 3 | `TakeoverTests.test_takeover_has_no_caller_on_the_live_path` | the releasing entry did not exist |

Each was read as failing on the planned assertion, with no import or fixture fault. Some new tests passed before
implementation because they are controls for behaviour that already held (for example a successful report
leaving no pending file).

## Deviations from Plan

**1. [Rule 1 - Bug] The releasing entry also releases when `take_over` returns no epoch**
- **Found during:** Task 3
- **Issue:** `take_over` treats an `OSError` raised while spending as a run lock problem and calls `_take` again.
  The claim it has just taken makes that second attempt `contended` with `epoch` None, while the claim stays held.
  The plan's rule (release only when `epoch` is not None) would have left it held.
- **Fix:** `take_over_or_release` also releases when the result is not established and this process now holds the
  claim for this root but did not before the call. `take_over` and `_take` are unchanged.
- **Test:** `test_a_filesystem_error_while_spending_releases_the_claim`. **Commit:** `8791fdb`

Mechanism additions that keep the required behaviour:

- `AttemptRegistry._locked` refuses before it would recreate a lost `fence/` directory (`2c1d0cb`).
- `_apply` checks genesis before its conflict handler, not inside it: the handler would have written the authority
  and renamed the intent after genesis loss (`2c1d0cb`).
- `supersede_and_install` checks genesis before validating the event, so a refusal writes no audit entry.
- `report_failure` also turns a raw `OSError` on the shared path into `record unreadable`, so the jobs are still
  paused (`85bde5f`).

## Limits

Detection:
- Deleting `witness/` together with the directory it witnesses is not detected (loss of the whole state root is
  caught by genesis). A witness deleted together with its file is not detected either.
- A deleted nomination-store record or tombstone is not detected, so the store could admit that comment again.
  Observation and quarantine files are evidence only; their loss is not detected. A headerless attempt registry
  has no witness. No store method or consistency family was added for these.
- A record, counter or stamped registry written before this change has no witness until it is next loaded or
  written. A headerless counter beside a stamped store is now refused.
- Lock files carry no state and no genesis header: losing `claim.lock` already refuses in `acquire`, and
  `shared-pause.lock` is only a lock.
- `retry take` and the recovery counter's writer recreate their empty directory and lock file before refusing;
  the count is not recreated.
- After genesis loss a recorded transition intent is left in place, so that job reads `transition pending` and
  cannot be paused. It is already blocked.

Barrier:
- No command clears a barrier in this phase, and `state-setup --reset` does not: it refuses healthy state and
  never looks at `controller/`. A reset made for another reason retires the whole state directory, barrier
  included.
- Restoring the claim directory's mode by hand removes the inaccessible-directory barrier. Deleting
  `shared-pause.json` or a pending file by hand removes that barrier; jobs already paused stay paused.
- If neither the file nor the mode change can be made (read-only filesystem, I/O error on the directory), or there
  is no claim directory yet, nothing durable blocks beyond the jobs that could be paused.
- A transient failure to open the claim directory during a report (for example too many open files) leaves it at
  mode 0 until someone restores it by hand.
- Mode 0 does not stop a process running as root. The mode tests assume a non-root user.
- A recovery that has not made its last read of the pause when the barrier appears dispatches nothing. A report
  that starts after that read is not seen by that recovery, which may dispatch (existing test `c2-lock` requires
  this); the effect checkpoint stops it (the O-15 window).
- A job-local failure writes its barrier only after the pause failed, so a crash in between leaves nothing.
- While any report is in progress, readers briefly see the pause as `unreadable` instead of `active`.

Takeover (the O-05 residual, as it is):
- A direct `take_over` with a failed spend still keeps the claim, because
  `tests/test_recovery_gate.py` requires it. Roadmap criterion 4 is met on "takeover stays disabled" plus the
  releasing entry. Nothing calls either on the live path.

## Phase 11 handoff

The Phase 8 state root is the safety-state directory `_safety_state.state_directory()`, never
`factory/.local-state`. This plan adds no wiring. Phase 11 must:

- pass that directory as the state root to the claim, authority, fence, recovery and retry modules, and its
  `nominations/` child to the store;
- call `require_state` before building any of them, because their constructors create missing directories;
- give the store its genesis check and the registry its genesis id;
- create the claim record and store header by an explicit logged action (setup does neither);
- add the operator clear for a barrier (OPER-01), covering both pending files and a mode 0 claim directory.

## Not changed

STATE.md, ROADMAP.md, state.json and REQUIREMENTS.md were not edited (the orchestrator owns state). No push,
model call, GitHub or network use; nothing was written under the real HOME by the test runs.

## Known Stubs

None.

## Self-Check: PASSED

The six commits are ancestors of HEAD; `tests/test_safety_defects.py` and this summary exist.
