---
phase: 10-durable-safety-state-and-known-defects
verified: 2026-12-30T06:53:48Z
status: human_needed
score: 43/45 must-haves verified
covered_files:
  - ".github/skills/factory/SKILL.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-01-PLAN.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-01-SUMMARY.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-02-PLAN.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-02-SUMMARY.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-03-PLAN.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-03-SUMMARY.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-04-PLAN.md"
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-04-SUMMARY.md"
  - "README.md"
  - "factory/bin/_controller_claim.py"
  - "factory/bin/_effect_fence.py"
  - "factory/bin/_nominated_ledger.py"
  - "factory/bin/_nominated_runner.py"
  - "factory/bin/_nominated_validation.py"
  - "factory/bin/_nomination_authority.py"
  - "factory/bin/_recovery_gate.py"
  - "factory/bin/_retry_budget.py"
  - "factory/bin/_safety_state.py"
  - "factory/bin/_state_genesis.py"
  - "factory/bin/job"
  - "scripts/check-lock-semantics.py"
  - "tests/test_nomination_run.py"
  - "tests/test_safety_defects.py"
  - "tests/test_safety_job_defects.py"
  - "tests/test_safety_state.py"
  - "tests/test_state_genesis.py"
  - "tests/test_state_lock_semantics.py"
covered_digest: "v4:sha256:084a86e5bd310dd4a9b7f118b3683a95728e9711ffa3a89f9bc8be6386c8e2a8"
behavior_unverified: 0
overrides_applied: 0
deferred:
  - truth: "HOST-06 in full: the factory stays stopped for every acting command when safety state is lost or unreadable"
    addressed_in: "Phase 11"
    evidence: "Phase 11 success criterion 1: 'with safety state lost or unreadable, every acting command stops'"
  - truth: "A logged operator action clears a report barrier or pause"
    addressed_in: "Phase 11"
    evidence: "Phase 11 success criterion 4: 'The operator can clear a pause, including one covering several jobs, by a logged action'"
coincidental_reliance_items:
  - truth: "After genesis loss no authority record is initialized, begun, settled or superseded (O-06)"
    reason: fixture-only
    harden: "The guard does nothing unless the store is built with genesis_check. Test fixtures supply it; no production code builds a store. Phase 11 must require it (listed in the 10-02 handoff, not in the O-06 'Remains' line)."
human_verification:
  - test: "Decide on the barrier durability limits, including CR-03 from the code re-check (rated BLOCKER, recorded as a limit, not fixed, not re-checked)."
    expected: "Either accept the limits explicitly (an override entry), or order a fix before Phase 11 connects the module. Limits: the mode-0 change may not survive a crash (failed sync ignored, or changed by path and never synced); a job-local failure writes its barrier only after the pause failed; with no claim directory, or when nothing can be written, nothing durable blocks."
    why_human: "Accepting an open blocking review finding is a maintainer decision. No acceptance is recorded in the files read."
  - test: "Decide on the failing-clock case found by this verification: report_failure checks clock() before arming any barrier."
    expected: "Fix it, or record it as an O-24 limit. Observed: with a clock that raises, or returns a non-int, a shared report leaves no pending file, shared_pause_state is None and may_progress is True."
    why_human: "Narrow (injected clock, unconnected module) and not in any recorded limit; whether it must be closed is a scope decision."
  - test: "Resolve prohibition: 'Must not create, recreate or repair any safety state as a side effect of an admission, a re-check or a read'."
    expected: "Confirm it covers the HOME account state only. Non-authoritative verdict: holds for that state. It does not hold for Phase 8 files: NominationAuthority.load records a witness on every load, and repairs a missing marker (the latter predates this phase)."
    why_human: "Unresolved prohibition with no verification tier; interactive mode needs an explicit answer."
  - test: "Resolve prohibition: 'Must not delete, rewrite or expire a replay ledger entry during setup, reset or any refusal'."
    expected: "Confirm. Non-authoritative verdict: holds. Reset removes only state.json; entries are written with replace=False; tests compare entries byte for byte."
    why_human: "Unresolved prohibition with no verification tier."
  - test: "Resolve prohibition: 'Must not describe HOST-06 as accepted, or the factory as stopped for every command, after this phase'."
    expected: "Confirm or reword. Non-authoritative verdict: README and REQUIREMENTS.md comply. The plan-specified refusal text 'the factory stays stopped' could be read as every command, although labeled-queue runs and hand-run publish, merge and dispatch still work."
    why_human: "Judgment about how an operator reads the message."
  - test: "Read the result of the orchestrator's full offline suite run on HEAD 2280a4a."
    expected: "All tests pass with no skips. The recorded 939-test run was at f501ddf, before ee73758 changed _controller_claim.py and test_safety_defects.py."
    why_human: "The verifier was told to run targeted modules only."
---

# Phase 10: Durable Safety State and Known Defects Verification Report

**Phase Goal:** The maintainer can rely on safety state that lives outside every checkout and is never silently lost
or started afresh, and the known safety defects are closed before any Phase 8 module is connected.
**Verified:** 2026-12-30T06:53:48Z, at HEAD `2280a4a`, clean tree
**Status:** human_needed
**Re-verification:** No (initial)

**Short answer:** the core of the goal is in the code and behaves as claimed. No must-have failed. It cannot be
marked passed: an open blocking review finding, one new unrecorded gap, three unresolved prohibitions and the full
suite on HEAD are still outstanding. HOST-06 is **not** accepted.

## Goal Achievement

### Roadmap success criteria

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| SC1 | State is created only by an explicit action, outside every checkout, with a separate record; other checkouts keep it and used comments stay refused | ✓ VERIFIED | `_safety_state.py` keeps everything at fixed names under HOME. `create_genesis` has one caller, `cmd_state_setup`. `claim` no longer creates the ledger. `SecondCheckoutTests` passed, including after the first checkout is deleted. |
| SC2 | Lost, unreadable or unrecordable stops every operation that uses it, and nothing recreates it | ? UNCERTAIN | Verified: lost, partial and unreadable state, partial setup or reset, authority records and counters (`LossTests`, `ResetTests`, `AuthorityLossTests`, `CounterLossTests`, `RegistryLossTests` passed). The "failure cannot be recorded" clause holds for record-write and pending-file failures (`BarrierTests`), but not in the cases in human items 1 and 2. |
| SC3 | An unwritable shared report, an unconfirmed terminal state or a store error never lets recovery dispatch or frees a slot | ✓ VERIFIED, within recorded scope | `running` counts unconfirmed marked terminal jobs; both handlers take `Exception`; the barrier blocks recovery. Stated exceptions: a report after the recovery's last pause read is stopped only by the effect checkpoint; capacity for unmarked (all live-path) jobs is unchanged, which is O-23's recorded minimum. See also human item 2. |
| SC4 | Takeover stays disabled and a failed step does not leave the claim held | ✓ VERIFIED | Nothing in `factory/bin` calls either takeover entry outside the wrapper. `TakeoverTests` passed. Residual: a direct `take_over` with a failed spend still keeps the claim, as an existing test requires. |
| SC5 | Recorded, repeatable lock check; no new way to act on the target | ✓ VERIFIED | `10-LOCK-CHECK.md` records PASS under HOME (receipt, not rerun). The probe gave nine PASS on a temporary directory; its no-op `flock` control test passed. The one new command, `state-setup`, calls no `gh`, `git` or `run`. |

### Plan must-haves

One 10-01 truth that only restates SC1 (second checkout) is counted under SC1.

| Plan | Truth (short) | Status |
|------|---------------|--------|
| 01 | Fixed owner-only `~/.factory-safety-state`; no factory flag or variable moves it (location follows HOME) | ✓ VERIFIED |
| 01 | Ledger stays in place, is covered by the record, and a lost, shared or replaced ledger refuses | ✓ VERIFIED |
| 01 | Separate record; absent, partial or unreadable refuses; nothing initializes itself | ✓ VERIFIED |
| 01 | No GitHub witness; a total wipe stays refused and cannot say why | ✓ VERIFIED |
| 01 | Only an owner-only approval starts a reset; logged, keeps entries, cutoff at admission and re-check | ✓ VERIFIED |
| 01 | Approval names the state it replaces and is deleted on use | ✓ VERIFIED |
| 01 | No claim writes an entry before HOME is synced | ✓ VERIFIED |
| 01 | Setup and reset set the cutoff to now; nothing else sets it | ✓ VERIFIED |
| 01 | After a reset has begun, plain setup is refused | ✓ VERIFIED |
| 01 | `claim` runs the full state check under the shared lock | ✓ VERIFIED |
| 01 | Phase 8 state root is `state_directory()`; no production code builds a module | ✓ VERIFIED |
| 01 | One account, one repository until reset | ✓ VERIFIED |
| 01 | Never starts afresh on its own | ✓ VERIFIED |
| 01 | `create_genesis` imported and called once, in `cmd_state_setup` | ✓ VERIFIED |
| 01 | `test_nomination_run.py` gains only the setup step | ✓ VERIFIED (numstat `4 0`) |
| 01 | Interrupted setup or reset leaves the stated result | ✓ VERIFIED |
| 01 | A run without a nomination needs no state | ✓ VERIFIED |
| 02 | Deleted authority record, marker or directory is refused | ✓ VERIFIED |
| 02 | No authority write after genesis loss; pause still works | ✓ VERIFIED (coincidental-reliance) |
| 02 | A lost recovery or retry counter is refused | ✓ VERIFIED |
| 02 | A lost stamped registry is refused | ✓ VERIFIED |
| 02 | A shared report that cannot write its record leaves a barrier | ✓ VERIFIED for write failures (see human items 1, 2) |
| 02 | Stated limit: reset or a hand mode change removes the barrier | ✓ VERIFIED |
| 02 | A recovery that has not made its last pause read dispatches nothing | ✓ VERIFIED |
| 02 | An unrecordable job-local failure uses the same barrier | ✓ VERIFIED |
| 02 | Stated limit: hand deletion of pause or pending file | ✓ VERIFIED |
| 02 | Stated limit: undetected record losses | ✓ VERIFIED |
| 02 | Stated limit: nothing writable or no claim directory | ✓ VERIFIED (the list is narrower than CR-03) |
| 02 | No live takeover caller; the wrapper releases after any failed step | ✓ VERIFIED |
| 02 | Unmarked jobs cause no new read or write | ✓ VERIFIED |
| 03 | An unconfirmed marked terminal job keeps its slot | ✓ VERIFIED |
| 03 | A store error refuses a marked job and never reaches a legacy one | ✓ VERIFIED |
| 03 | README and skill describe refusal, reset and uncovered paths | ✓ VERIFIED |
| 03 | No option lowers the cutoff; skill forbids other means | ✓ VERIFIED |
| 03 | A total wipe cannot be told from first installation | ✓ VERIFIED |
| 04 | A repeatable command that can report FAIL (O-17) | ✓ VERIFIED |
| 04 | PASS, FAIL or UNKNOWN recorded, not inferred from another filesystem | ✓ VERIFIED |
| 04 | Nothing written under HOME without the maintainer's answer | ✓ VERIFIED on the recorded receipt |
| 04 | Full suite passes with no skips; only D-07 and D-08 edits | ? UNCERTAIN: the edits are confirmed; the full suite on HEAD is not (human item 6) |
| 04 | Open items have dated status and limits; earlier text unchanged | ✓ VERIFIED (prefix check exit 0) |

**Score:** 43/45 (0 present, behavior-unverified).

### Required Artifacts

| Artifact | Status | Details |
|----------|--------|---------|
| `factory/bin/_safety_state.py` | ✓ VERIFIED | Substantive; used by `job`, the ledger and the runner |
| `tests/test_safety_state.py` | ✓ VERIFIED | Passed |
| `tests/test_safety_defects.py` | ✓ VERIFIED | Passed, against fakes |
| `tests/test_safety_job_defects.py` | ✓ VERIFIED | Passed |
| `scripts/check-lock-semantics.py` | ✓ VERIFIED | Run on a temporary directory |
| `tests/test_state_lock_semantics.py` | ✓ VERIFIED | Passed |
| `10-LOCK-CHECK.md` | ✓ VERIFIED | Command, output and one result line |

### Key Link Verification

`verify.key-links` reported nine of ten links as "Target not referenced in source" because it looks for the file
path and Python imports use module names. Those nine were checked by reading the imports and call sites.

| From | To | Status | Details |
|------|----|--------|---------|
| `job` | `_safety_state` | WIRED | `cmd_state_setup`; `require_safety_state` called in `cmd_create` |
| `_nominated_ledger` | `_safety_state` | WIRED | `require_state` and `require_newer` under `locked` |
| `job` | `_nominated_ledger` | WIRED | `claim(..., verify_genesis=verify)` before `publish` |
| `_nominated_runner` | `_safety_state` | WIRED | `require_nomination` |
| `_recovery_gate`, `_retry_budget`, `_effect_fence` | `_nomination_authority` witness functions | WIRED | Imported and used |
| `_recovery_gate` | `_controller_claim` | WIRED | `shared_pause_record`, `reset_claim` |
| `job` | `_nomination_store` | WIRED | `running` → `blocks_new_nomination` → `read_durable_job` |
| lock test | probe script | WIRED | Tool verified |

The Phase 8 modules themselves remain unconnected, as intended.

### Data-Flow Trace (Level 4)

No rendered data. The genesis id flows from `create_genesis` to the record, the ledger marker and each ledger
entry (`state`), and `require_state` compares them.

### Behavioral Spot-Checks

All with HOME set to a fresh temporary directory.

| Check | Result | Status |
|-------|--------|--------|
| `test_safety_state test_safety_defects test_safety_job_defects test_state_lock_semantics test_state_genesis test_nomination_imports` | 98 tests, OK | ✓ PASS |
| `test_recovery_gate test_controller_claim test_retry_budget test_effect_fence test_effect_checkpoint test_nomination_invalidation test_nomination_tracer test_capacity_safety` | 134 tests, OK | ✓ PASS |
| `test_nomination_run` | 23 tests, OK | ✓ PASS |
| CLI: setup, second setup, `--comment-cutoff`, setup after record removal | exit 0; "already set up"; bad arguments; "partial", record not recreated | ✓ PASS |
| Lock probe on a temporary directory | nine PASS, exit 0, no check directory left | ✓ PASS |
| Inline probe: shared report with a raising or non-int clock | no barrier, `may_progress` True | ✗ gap (human item 2) |

Probe Execution: no `probe-*.sh` is declared or present. Not run: full suite, Python 3.10, Linux, crash or
power-loss tests, anything under the real HOME, live use.

### Requirements Coverage

| Requirement | Plans | Status | Evidence |
|-------------|-------|--------|----------|
| HOST-06 | 10-01 to 10-04 | **Not accepted** (by design) | `REQUIREMENTS.md` still shows it unchecked, "Pending (unmet)". Phase 10 covers nomination admission and the runner re-check only; other commands are Phase 11. |

No other requirement is mapped to Phase 10, so none is orphaned. The 10-01 plan records the HOST-06 edge probe as
unclassified, so the list of loss cases may be incomplete.

### Test Quality Audit

No skipped or expected-failure tests in the four new files. No circular expected values found. Assertions check
categories, unchanged file trees and dispatch counts. The only existing-test changes since `4c7f72e` are the two
approved ones.

### Anti-Patterns Found

No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK` or placeholder text in `factory/bin`, `scripts` or the four new test files.

| Item | Severity | Impact |
|------|----------|--------|
| CR-03 open (recorded, not fixed, not re-checked) | ⚠️ Warning, needs decision | A crash could lose the barrier; the project rule is to report unresolved blocking findings |
| Clock check precedes the barrier in `report_failure` | ⚠️ Warning | Unrecorded O-24 limit |
| WR-02 wording change not re-checked | ℹ️ Info | Documentation only |
| `ledger unavailable` is left to `claim` by the early admission check and by the re-check for `create` | ℹ️ Info | Recorded deviation; tests show nothing is published |

### Decision Coverage

All trackable CONTEXT.md decisions are honored by shipped artifacts (8/8).

### Human Verification Required

1. **Barrier durability limits and CR-03.** Accept explicitly, or order a fix before Phase 11. To accept, add an
   `overrides:` entry with `must_have`, `reason`, `accepted_by` and `accepted_at`.
2. **Failing clock leaves no barrier.** Fix or record. A fix would arm the barrier before calling the clock.
3. **Prohibition: no create or repair on a read.** Confirm it means HOME account state only.
4. **Prohibition: ledger entries never removed or rewritten.** Confirm.
5. **Prohibition: never describe the factory as stopped for every command.** Confirm the refusal wording is acceptable.
6. **Full suite on HEAD.** Take it from the orchestrator's run.

### Gaps Summary

No blocking gap was established. What is open is a decision on recorded and newly found limits of the unconnected
report barrier, the three prohibitions, and the full-suite result. `state-setup` has not been run against the real
HOME according to the summaries (not checked here), so live nomination runs refuse until it is separately approved.

---

_Verified: 2026-12-30T06:53:48Z_
_Verifier: the agent (gsd-verifier)_
