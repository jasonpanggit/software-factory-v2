---
phase: 10-durable-safety-state-and-known-defects
verified: 2026-12-30T07:27:13Z
status: passed
score: 45/45 must-haves verified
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
  - ".planning/phases/10-durable-safety-state-and-known-defects/10-LOCK-CHECK.md"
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
covered_digest: "v4:sha256:9b8687e9fe9e26a6ddd039a25c1b1de7fb7c3a181f4792e6194ff0249f5b3465"
behavior_unverified: 0
overrides_applied: 1
overrides:
  - must_have: "When the state or its existence record is lost or unreadable, or a failure cannot be recorded, every operation that uses it stops with a reason and nothing recreates it. Absent state never initializes itself: a partial initialization, or the loss of state and existence record together, also stops until an explicit, logged operator action. This covers the replay ledger, which today is recreated silently when missing, and the loss of an authority record with its marker or of a counter file (O-04, O-06, O-19)."
    reason: "The report barrier can be lost in a crash (failed or impossible sync of the mode 0 change, review CR-03; a crash between a failed job-local pause and its barrier). Accepted as written limits (form item 1)."
    accepted_by: "maintainer (form decision 'fix_two_and_close'; a receipt, not proof of identity)"
    accepted_at: "2026-12-30"
  - must_have: "Must not create, recreate or repair any safety state as a side effect of an admission, a re-check or a read"
    reason: "Applies to the account safety state only. Loading a Phase 8 authority record writes its witness, which is accepted (form item 4). Not counted in the score: prohibitions are not scored."
    accepted_by: "maintainer (form decision 'fix_two_and_close'; a receipt, not proof of identity)"
    accepted_at: "2026-12-30"
re_verification:
  previous_status: human_needed
  previous_score: 43/45
  gaps_closed:
    - "A raising or non-integer clock now leaves the barrier and pauses the jobs (814535f)"
    - "The refusal text says 'the nomination path stays stopped' (814535f)"
    - "Barrier durability limits, including CR-03, accepted by the maintainer"
    - "Read-creates-nothing scope (account safety state only) accepted by the maintainer"
    - "Full offline suite on HEAD reported by the orchestrator: 942 tests OK"
    - "Ledger-entry prohibition judged on test evidence (not a maintainer answer)"
  gaps_remaining: []
  regressions: []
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
    harden: "The guard does nothing unless the store is built with genesis_check. Only test fixtures supply it. 08-OPEN-ITEMS.md now records for Phase 11 that the connecting code must require it."
---

# Phase 10: Durable Safety State and Known Defects Verification Report

**Phase Goal:** The maintainer can rely on safety state that lives outside every checkout and is never silently lost
or started afresh, and the known safety defects are closed before any Phase 8 module is connected.
**Verified:** 2026-12-30T07:27:13Z, at HEAD `814535f` (only `10-SECURITY.md` uncommitted before this report)
**Status:** passed
**Re-verification:** Yes. The earlier report (`human_needed`, 43/45, at `2280a4a`) was stale after `814535f`.

**Short answer:** passed, for the offline Phase 10 scope and with the accepted limits above. Both fixes work. The
score relies on one maintainer override (crash durability). One prohibition, on ledger entries, was settled by me
from test evidence and not by the maintainer. HOST-06 is **not** accepted. This is not live evidence.

## Goal Achievement

### Roadmap success criteria

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| SC1 | State is created only by an explicit action, outside every checkout, with a separate record; other checkouts keep it and used comments stay refused | ✓ VERIFIED | `_safety_state.py` keeps everything at fixed names under HOME. Regression: `SetupTests`, `SecondCheckoutTests` passed. |
| SC2 | Lost, unreadable or unrecordable stops every operation that uses it, and nothing recreates it | PASSED (override) | Lost, partial and unreadable state, authority records and counters are refused (`LossTests`, `ResetTests`, `AuthorityLossTests`, `CounterLossTests`, `RegistryLossTests` passed). An unrecordable failure leaves a barrier, now also with a failing clock. Crash loss of the barrier: accepted limit. |
| SC3 | An unwritable shared report, an unconfirmed terminal state or a store error never lets recovery dispatch or frees a slot | ✓ VERIFIED, within recorded scope | `BarrierTests`, `CapacityTests`, `RecoveryTests` passed. Recorded exceptions: a report after the recovery's last pause read is stopped only by the effect checkpoint; capacity for unmarked (live-path) jobs is unchanged (O-23). |
| SC4 | Takeover stays disabled and a failed step does not leave the claim held | ✓ VERIFIED | Regression: `TakeoverTests` passed. Residual: a direct `take_over` with a failed spend still keeps the claim, as an existing test requires. |
| SC5 | Recorded, repeatable lock check; no new way to act on the target | ✓ VERIFIED | `10-LOCK-CHECK.md` records PASS under HOME (a receipt, not rerun). `test_state_lock_semantics` passed. |

### Plan must-haves

The code under these changed only in `_controller_claim.py` (clock) and one message string. Passed items were
re-checked by the targeted test run and `verify.artifacts` (7/7). One 10-01 truth that only restates SC1 is counted
under SC1.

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
| 01 | `test_nomination_run.py` gains only the setup step | ✓ VERIFIED |
| 01 | Interrupted setup or reset leaves the stated result | ✓ VERIFIED |
| 01 | A run without a nomination needs no state | ✓ VERIFIED |
| 02 | Deleted authority record, marker or directory is refused | ✓ VERIFIED |
| 02 | No authority write after genesis loss; pause still works | ✓ VERIFIED (coincidental-reliance) |
| 02 | A lost recovery or retry counter is refused | ✓ VERIFIED (pre-phase records: see Recorded limits) |
| 02 | A lost stamped registry is refused | ✓ VERIFIED |
| 02 | A shared report that cannot write its record leaves a barrier | ✓ VERIFIED |
| 02 | Stated limit: reset or a hand mode change removes the barrier | ✓ VERIFIED |
| 02 | A recovery that has not made its last pause read dispatches nothing | ✓ VERIFIED |
| 02 | An unrecordable job-local failure uses the same barrier | ✓ VERIFIED |
| 02 | Stated limit: hand deletion of pause or pending file | ✓ VERIFIED |
| 02 | Stated limit: undetected record losses | ✓ VERIFIED |
| 02 | Stated limit: nothing writable or no claim directory | ✓ VERIFIED |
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
| 04 | Full suite passes with no skips; only D-07 and D-08 edits to existing tests | ✓ VERIFIED: orchestrator's run on `814535f` (942 OK, no skips, exit 0), not re-run by me |
| 04 | Open items have dated status and limits; earlier text unchanged | ✓ VERIFIED (`814535f` only appends) |

**Score:** 45/45, one of them by override (0 present, behavior-unverified).

### Prohibitions

The three plan prohibitions declare no verification tier.

| Prohibition | Status | Basis |
|-------------|--------|-------|
| No create, recreate or repair on an admission, re-check or read | Resolved by maintainer (override) | Account state: `read_record` and `require_state` only read; `LossTests` compare HOME before and after. The Phase 8 witness write is accepted. The missing-marker repair on load (older than this phase) is also Phase 8 state, so it is outside the rule as the maintainer scoped it. |
| No delete, rewrite or expiry of a replay ledger entry | ✓ VERIFIED on test evidence, **not** put to the maintainer | See below. |
| Do not describe HOST-06 as accepted, or the factory as stopped for every command | ✓ VERIFIED | The maintainer chose to fix the wording; message and README now say "nomination path". README says HOST-06 is not accepted. `RunnerStateTests` asserts the exact message. |

**Ledger entries.** I judged this on evidence, as asked. I treated it as test-verifiable because it is a plain file
property; the plan did not declare that tier.

- Code: no code removes a `c-*.json` entry. Entries are written with `replace=False` (`os.link`, which cannot
  overwrite). Reset unlinks only the marker `state.json` and renames only the state directory. Nothing expires.
- Tests: entries are compared byte for byte after reset, interrupted reset, adoption at setup and a refused claim.
- Fail-first check (faults injected in memory, temporary HOMEs, no file changed): deleting or rewriting entries
  during reset, deleting them during setup, and deleting them during a refused plain setup each made a test fail.
  `test_second_setup_is_refused_and_changes_nothing` holds no entry and does not catch this; the interrupted-reset
  test does.

If this one should be answered by the maintainer instead, read this report as `human_needed` for that single item.

### Check of `814535f`

| Item | Result |
|------|--------|
| Shared report, clock raises, returns a string or returns 0 | `record unreadable`; one pending file; pause reads `unreadable`; job paused |
| Same, with an earlier pause record present | `record unreadable`; pending file stays; pause reads `unreadable` |
| Job-local report, clock raises | job paused; no barrier needed |
| New test against the old `_controller_claim.py` (temporary copy) | 1 failure, 1 error; it passes on HEAD |
| Old wording left in code, tests, README or skill | none found |

A clock that is not callable still gives `invalid argument` with no barrier. That is an argument check, not a
failing clock.

### Required Artifacts

| Artifact | Status | Details |
|----------|--------|---------|
| `factory/bin/_safety_state.py` | ✓ VERIFIED | Used by `job`, the ledger and the runner |
| `tests/test_safety_state.py` | ✓ VERIFIED | Passed |
| `tests/test_safety_defects.py` | ✓ VERIFIED | Passed, against fakes |
| `tests/test_safety_job_defects.py` | ✓ VERIFIED | Passed |
| `scripts/check-lock-semantics.py` | ✓ VERIFIED | Exercised by its tests on a temporary directory |
| `tests/test_state_lock_semantics.py` | ✓ VERIFIED | Passed |
| `10-LOCK-CHECK.md` | ✓ VERIFIED | Command, output and one result line |

### Key Link Verification

Regression basis: no import or call site named below changed in `814535f`. The tool matches file paths, not Python
module names, so these were read by hand in the initial verification.

| From | To | Status |
|------|----|--------|
| `job` | `_safety_state`, `_nominated_ledger`, `_nomination_store` | WIRED |
| `_nominated_ledger`, `_nominated_runner` | `_safety_state` | WIRED |
| `_recovery_gate`, `_retry_budget`, `_effect_fence` | witness functions in `_nomination_authority` | WIRED |
| `_recovery_gate` | `_controller_claim` | WIRED |
| lock test | probe script | WIRED |

The Phase 8 modules themselves remain unconnected, as intended.

### Data-Flow Trace (Level 4)

No rendered data. The genesis id flows from `create_genesis` to the record, the ledger marker and each entry, and
`require_state` compares them.

### Behavioral Spot-Checks

All with HOME set to a fresh temporary directory.

| Check | Result | Status |
|-------|--------|--------|
| `test_safety_state test_safety_defects test_safety_job_defects test_state_lock_semantics test_state_genesis test_nomination_imports` | 99 tests, OK | ✓ PASS |
| `test_recovery_gate test_controller_claim test_retry_budget test_effect_fence test_effect_checkpoint test_nomination_invalidation test_nomination_tracer test_capacity_safety test_nomination_run` | 157 tests, OK | ✓ PASS |
| Failing-clock probe and old-code run | see "Check of `814535f`" | ✓ PASS |
| Ledger-entry fail-first check | see "Prohibitions" | ✓ PASS |

Probe Execution: no `probe-*.sh` is declared or present. Not run by me: full suite, Python 3.10, Linux, crash or
power-loss tests, anything under the real HOME, live use.

### Requirements Coverage

| Requirement | Plans | Status | Evidence |
|-------------|-------|--------|----------|
| HOST-06 | 10-01 to 10-04 | **Not accepted** (by design) | `REQUIREMENTS.md` shows it unchecked, "Pending (unmet)". Phase 10 covers nomination admission and the runner re-check only; other commands are Phase 11. |

No other requirement is mapped to Phase 10, so none is orphaned. The 10-01 plan records the HOST-06 edge probe as
unclassified, so the list of loss cases may be incomplete.

### Test Quality Audit

No skipped or expected-failure tests were added. No circular expected values found. Assertions check categories,
unchanged file trees and dispatch counts. The only edits to tests that existed before the phase are the two
approved ones.

### Anti-Patterns Found

No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK` or skip marker in the lines the phase added. No blocker.

### Advisory (New Scope, Unevidenced)

None.

### Recorded limits that remain

These are not gaps for this phase.

- No operator command clears a barrier (Phase 11).
- A recovery, retry or attempt-registry record written before this phase gets a witness only when next issued or
  taken; until then its deletion reads as never written. A search found no production code that builds these
  records. The maintainer was not asked about this one separately.
- `ledger unavailable` is left to `claim` by the early admission check; tests show nothing is published.
- Nothing covers the same OS user, another HOME, another user or another host.

### Other observations

- No independent code review of `814535f` is recorded. The reviewer did not re-check the `CR-03` and `WR-02` record
  text.
- `10-SECURITY.md` (uncommitted) reports 23 of 23 threats closed. I read it and did not re-audit it.
- `ROADMAP.md` and `STATE.md` still say `human_needed`; the orchestrator owns that update.
- According to the summaries `state-setup` has not been run against the real HOME (not checked here), so live
  nomination runs refuse until that is separately approved.

### Decision Coverage

All trackable CONTEXT.md decisions are honored by shipped artifacts (8/8).

### Human Verification Required

None. The earlier items are settled by the maintainer's decision, the orchestrator's suite run, or, for the
ledger-entry prohibition, the test evidence above.

### Gaps Summary

No gaps. The phase goal is met for the offline scope, with the accepted and recorded limits listed above.

---

_Verified: 2026-12-30T07:27:13Z_
_Verifier: the agent (gsd-verifier)_
