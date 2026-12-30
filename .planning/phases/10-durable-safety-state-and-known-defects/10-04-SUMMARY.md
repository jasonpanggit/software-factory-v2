---
phase: 10-durable-safety-state-and-known-defects
plan: 04
subsystem: testing
tags: [flock, locks, safety-state, phase-gates, open-items, python]

requires:
  - phase: 10-durable-safety-state-and-known-defects
    provides: "plans 10-01 to 10-03: the state lock, the barrier, the job fixes and their recorded limits"
provides:
  - "`scripts/check-lock-semantics.py DIRECTORY`, a repeatable `flock` probe with a failing control"
  - "O-17 result for the state filesystem of this host: PASS"
  - "Dated Phase 10 status for O-04, O-05, O-06, O-12, O-17, O-19, O-23, O-24 and O-25"
affects: [phase-10-review, phase-11]

actuals:
  tokens: 5996
  tasks: 3
  commits: 4
commits: 4
plan_head_before: 6c8767a3a857a0a89c8f2476c35f3d1265ad3600
plan_head_after: 7f8f39c6a334861ad5a8ea277aea3f28786aebe5

tech-stack:
  added: []
  patterns:
    - "A probe is trusted only with a control that shows it can report FAIL"

key-files:
  created:
    - scripts/check-lock-semantics.py
    - tests/test_state_lock_semantics.py
    - .planning/phases/10-durable-safety-state-and-known-defects/10-LOCK-CHECK.md
  modified:
    - .planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md

key-decisions:
  - "O-17 is recorded as PASS for one host and one filesystem only (maintainer approved one run under HOME)"

requirements-completed: []  # HOST-06 support only; it is not accepted by this plan

coverage:
  - id: D1
    description: "Repeatable lock probes that report FAIL when flock does not exclude (O-17)"
    requirement: HOST-06
    verification:
      - kind: unit
        ref: "tests/test_state_lock_semantics.py#LockSemanticsProbeTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Lock behaviour on the state filesystem recorded as observed"
    requirement: HOST-06
    verification:
      - kind: other
        ref: "10-LOCK-CHECK.md: one run under the real HOME, nine probes PASS, exit 0"
        status: pass
    human_judgment: true
    rationale: "One run on one host and filesystem."
  - id: D3
    description: "Full offline suite, test-integrity gates and dated open-item status"
    requirement: HOST-06
    verification:
      - kind: integration
        ref: "PYTHONPATH=tests python3 -B -m unittest discover -s tests -q (939 tests, OK)"
        status: pass
    human_judgment: true
    rationale: "Phase 10 is executed, not verified; the independent review is still to be done."

duration: "about 18 min for Tasks 2-3 continuation; Task 1 not recorded"
completed: 2026-12-30
status: complete
---

# Phase 10 Plan 04: Lock Check and Phase Gates Summary

**The nine `flock` probes passed under the real HOME (apfs, one host), the full offline suite passed with 939 tests
and no skips, and the nine open items now have a dated status with their remaining limits.**

Phase 10 is **executed, not verified**. HOST-06 is not accepted by this plan.

## Lock check

`python3 -B scripts/check-lock-semantics.py "$HOME"`, run once, after the maintainer answered "approve" (a receipt
of the decision). Exit 0:

```
operating system: Darwin 27.3.0
python: 3.14.7
filesystem: apfs
second-descriptor-refused: PASS
holder-rerequest-stays-exclusive: PASS
non-holder-refused: PASS
other-close-keeps-lock: PASS
inherited-descriptor-keeps-lock: PASS
killed-holder-releases: PASS
shared-locks-coexist: PASS
exclusive-refused-under-shared: PASS
shared-refused-under-exclusive: PASS
```

State filesystem result: **PASS**. The run on the temporary directory gave the same lines, exit 0, and left no
check directory (counted: 0). Under HOME I did not list the directory afterwards; the script exits non-zero if it
cannot remove its check directory.

## Task commits

| Task | Commit | What |
|------|--------|------|
| 1 RED | `92b5f50` test | Failing tests for the probe command |
| 1 GREEN | `25f6096` feat | `scripts/check-lock-semantics.py` |
| 2 | none | Checkpoint decision: "approve" |
| 3 | `7f8f39c` docs | `10-LOCK-CHECK.md` and the open-items status |

The measured count of 4 also includes `f501ddf`, a one-line `STATE.md` correction made between Task 1 and this
continuation, not by this executor.

## Verify results, as observed

Python 3.14.7, macOS. The test runs had `HOME` set to a new temporary directory.

| Check | Result |
|-------|--------|
| `test_state_lock_semantics` | 6 tests, OK |
| Probe on the temporary directory | exit 0, nine `PASS` |
| Full offline suite at `f501ddf`, plus the untracked lock record | 939 tests, OK, exit 0 (851 s), no skips |
| No other existing test file changed since `4c7f72e` | exit 0, no files listed |
| Numstat of the two approved edits | exit 0: `4 0 tests/test_nomination_run.py`, `2 1 tests/test_state_genesis.py`; the hunks are the D-07 and D-08 edits |
| Test files added since `4c7f72e` | `test_safety_defects.py`, `test_safety_job_defects.py`, `test_safety_state.py`, `test_state_lock_semantics.py` |
| Lock record has one result line | exit 0 |
| Nine `### O-NN:` headings, each with a `Remains:` line | present |
| Earlier text of `08-OPEN-ITEMS.md` unchanged (prefix of `4c7f72e`) | exit 0; 106 lines added, 0 removed |
| Python 3.10, Linux | **NOT RUN** |

## TDD Gate Compliance

Task 1 has `test(10-04)` `92b5f50` before `feat(10-04)` `25f6096`. The RED record
(`.gsd/tdd-evidence/10-04/task1.json`, ignored by git) returned `RED_EVIDENCE_OK` when I checked it again. Target:
`LockSemanticsProbeTests.test_every_probe_passes_and_only_fixed_fields_are_printed`, exit 1, failing on its own
assertion that the command is missing. That RED does not show a probe assertion failing; the no-op `flock` control
shows that the script can report `FAIL`.

## Deviations from Plan

No auto-fixes in Task 3.

- The full suite ran with a temporary `HOME`, as in plans 10-01 to 10-03, although the plan's verify command does
  not set one.
- Task 1 (earlier executor) goes a little beyond the plan text: `state device: UNKNOWN` when the state entry cannot
  be examined, a fixed refusal for an unusable argument, and tests for both.

## Unresolved

- The plan's phase-level independent review is **not done**. It must include `factory/bin/_nominated_ledger.py` and
  its call sites in `factory/bin/job`, `_nominated_runner.py` and `_nominated_validation.py`, and the two 10-02
  fixes that no one has independently checked.
- O-24 has no operator clear for a barrier. The other limits are in the `Remains:` lines of `08-OPEN-ITEMS.md`.
- `state-setup` has not been run against the real HOME, so the live nomination path refuses until the maintainer
  separately approves it.
- The ignored RED record holds an expanded local path in its captured traceback. It is untracked; do not copy it
  into a committed file.
- `STATE.md`, `ROADMAP.md`, `state.json` and `REQUIREMENTS.md` were not edited here (the orchestrator owns state).

## Known Stubs

None.

## Self-Check: PASSED

`92b5f50`, `25f6096`, `f501ddf` and `7f8f39c` are ancestors of HEAD; the probe script, its test, `10-LOCK-CHECK.md`
and this summary exist.
