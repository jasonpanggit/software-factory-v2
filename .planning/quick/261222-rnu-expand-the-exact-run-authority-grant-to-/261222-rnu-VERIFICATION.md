---
phase: quick-261222-rnu
verified: 2026-12-22T12:20:19Z
status: passed
score: 6/6 must-haves verified
covered_files:
  - .planning/quick/261222-rnu-expand-the-exact-run-authority-grant-to-/261222-rnu-PLAN.md
  - .planning/quick/261222-rnu-expand-the-exact-run-authority-grant-to-/261222-rnu-SUMMARY.md
  - README.md
  - factory/bin/_nominated_grant.py
  - factory/bin/_nominated_runner.py
  - specs/001-single-issue-pipeline/bounded-autonomy.md
  - tests/test_factory.py
  - tests/test_nominated_evidence.py
  - tests/test_nominated_grant.py
covered_digest: "v4:sha256:802ea78f6df1e4aa77963d46d812ad98497c2fd95565ffa6c533515653fc5951"
behavior_unverified: 0
overrides_applied: 0
re_verification:
  previous_status: passed
  previous_score: 6/6
  gaps_closed: []
  gaps_remaining: []
  regressions: []
---

# Quick Task 261222-rnu Verification Report

**Phase Goal:** Expand the version-3 nominated validator's exact, one-use run grant to cover only safe publication, eligible retry, and exact-head ready/merge operations when existing safeguards pass.
**Verified:** 2026-12-22T12:20:19Z
**Status:** passed
**Re-verification:** Existing report refreshed after plan completion and state-index recording. The previous report had no `gaps:` section, so this pass re-evaluated all plan truths in initial-mode scope.

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|---|---|---|
| 1 | The exact, claimed run grant authorizes publication only for its pinned candidate and consumes that operation slot once. | ✓ VERIFIED | `_nominated_grant.py` binds the grant and Gate B receipt to the exact run, restricts operations to closed scenario steps, and `check_slot()` rejects a cursor already present in history. Grant-driven publication gets only `{"publish": true}`; `_run_action()` checks the slot and pinned candidate immediately before persisting intent and dispatch. The factory publish command rechecks issue, clean candidate, branch/head/base and remote state. `test_both_scenarios_drive_grantable_protected_operations_without_receipts`, `test_new_process_resumes_after_confirmed_effect`, and `test_new_process_never_replays_an_unconfirmed_effect` cover grant execution, slot uniqueness and no replay. |
| 2 | Retry is grant-authorized only for the same still-eligible issue after confirmed failed-PR evidence and an acceptable recorded first dashboard checkpoint. | ✓ VERIFIED | `_retry_binding()` requires a confirmed first attempt, a recorded checkpoint bound to the action and current history sequence, and matching `PASS` or diagnostic-only `UNKNOWN` disposition. The fixed executor targets the first attempt's job; `cmd_retry()` independently requires that job still be the eligible nominated failure, confirms its exact remote failed check, re-fetches/rechecks issue and state before creating the retry. Evidence includes the full scoped-flow grant test, `test_first_dom_fail_blocks_retry`, `test_explicit_retry_preserves_first_failed_attempt`, and `test_retry_rejects_a_check_that_no_longer_fails`. |
| 3 | Ready/merge is grant-authorized only for the exact unchanged head after required checks, independent review, technical approval, and repository policy pass. | ✓ VERIFIED | `merge` is one exact grant slot and supplies both `ready` and `merge` capabilities; there is no separate `ready` slot. Candidate identity/head/base/branch/cleanliness is checked before dispatch. `cmd_merge_nominated()` requires passing reviews, exact-head approver evidence, unchanged retry evidence and current nominated remote/check evidence, then calls the normal GitHub ready/merge flow with `--match-head-commit` and no `--admin` bypass, followed by exact-head confirmation. Tests include `test_changed_heads_base_or_pr_state_cannot_pass`, `test_nominated_merge_requires_approval_and_confirms_exact_head`, `test_nominated_merge_rejects_modified_technical_decision`, and uncertain ready/merge no-reissue cases. The offline fixtures do not establish actual remote branch-protection behavior. |
| 4 | Mismatched or failed evidence, changed pinned inputs or policy, uncertain remote outcomes, and exhausted authority stop execution without replay or protection bypass. | ✓ VERIFIED | `check_context()` rechecks pinned inputs/provider/base; candidate, retry and remote evidence are validated before effects; active/uncertain operations are not replayed; claims and history prevent state-loss or consumed-slot authority restoration. Tests cover grant digest/base/provider/role-flag mismatch, candidate path/head drift, exhausted slots/usage, failed or changed checks, uncertain effects and no replay after restart. Merge uses GitHub's ordinary protected operation and exact-head match. |
| 5 | The bounded-autonomy specification describes the expanded grant partition and its fail-closed limits without opening Gate B. | ✓ VERIFIED | The spec's amendment, BA-07 and Authority partition identify only guarded publication, eligible retry and exact-head ready/merge as newly grantable, retain the manual receipt route and no-replay constraints, and explicitly state Gate B remains separate. Current STATE.md also records no further live run authorized. |
| 6 | Scoped drive documentation matches grant-covered execution while the manual one-use receipt path remains available for operations outside the grant. | ✓ VERIFIED | README's scoped-pilot section matches the allowlisted operations and their guards, sends other protected operations to fresh receipts, preserves `resume --approval`, and requires separate Gate B/live authorization. `test_manual_execute_receipt_still_authorizes_grantable_publish` exercises the retained manual path. |

**Score:** 6/6 truths verified (0 present, behavior-unverified)

## Required Artifacts

| Artifact | Expected | Status | Details |
|---|---|---|---|
| `factory/bin/_nominated_grant.py` | Exact per-operation grant allowlist and narrowly scoped capabilities | ✓ VERIFIED | Substantive run/claim binding, closed scenario authority, one-use slot check, capability selection and candidate validation; imported and used by the runner. |
| `factory/bin/_nominated_runner.py` | Fail-closed grant dispatch with candidate/head checks before protected effects | ✓ VERIFIED | `drive` limits protected effects to `GRANTABLE`; `_run_action` checks exact slot, context, candidate and authorization, persists intent, and blocks uncertain replay. Wired to the validator and fixed executor. |
| `tests/test_nominated_grant.py` | Offline exact-grant, one-use, eligibility, drift and no-replay coverage | ✓ VERIFIED | Temporary repository/fake-effect cases exercise both scenario sequences, manual receipt, drift, claim/slot checks and restart/no-replay behavior. |
| `tests/test_nominated_evidence.py` | Offline exact-head, required-check, independent-review and approval regression coverage | ✓ VERIFIED | Substantive evidence predicates reject changed PR/head/base/check state and require complete review, approval and retry evidence. |
| `specs/001-single-issue-pipeline/bounded-autonomy.md` | Updated offline authority partition and acceptance boundaries | ✓ VERIFIED | BA-07 and Authority partition define bounded authority, guards, receipt fallback and the live boundary. |
| `README.md` | Accurate distinction between scoped grant-driven execution and manual receipts | ✓ VERIFIED | Scoped-pilot documentation reflects the implementation and separate Gate B requirement. |
| `tests/test_factory.py` | Existing operation-level safeguards used as evidence | ✓ VERIFIED | Existing tests cover exact-head merge, normal protected merge invocation, retry preflight and refusal on changed/failed remote evidence. |

## Key Link Verification

| From | To | Via | Status | Details |
|---|---|---|---|---|
| `_nominated_grant.py` | `_nominated_runner.py` | `GRANTED`, `PROTECTED`, `GRANTABLE`, capabilities and `check_slot` | ✓ WIRED | Imported and used in `drive`, `_run_action`, and authorization validation. |
| `_nominated_runner.py` | `_nominated_grant.py` | Grant validation and candidate checks before effects | ✓ WIRED | `drive` calls `read_scope`/`check_slot`; `_run_action` rechecks context, slot and candidate. |
| `_nominated_runner.py` | `_nominated_validation.py` / `_nominated_executor.py` | Grant-driven dispatch vs manual authorization | ✓ WIRED | Grant authority enters the same authorization layer; manual execute retains receipt validation; executor maps operations to fixed job commands. |
| `_nominated_executor.py` | `factory/bin/job` | Fixed publish/retry/merge commands | ✓ WIRED | Retry targets the first job; publish and merge call existing job handlers with their eligibility, evidence and confirmation checks. |
| `factory/bin/job` | GitHub / candidate evidence | Existing publish/retry/merge safeguards | ✓ WIRED | Code revalidates remote PR/check/issue and review/approval state; merge uses exact-head matching without bypass flags. Offline tests mock the external boundary. |
| `bounded-autonomy.md` | `tests/test_nominated_grant.py` / `tests/test_factory.py` | Offline checks for grant partition and operation safeguards | ✓ WIRED | Tests assert the grant flow, manual route, drift/no-replay behavior and command-level guards described by the contract. |

## Data-Flow Trace (Level 4)

N/A — artifacts are control/authority logic, test fixtures and documentation; they do not render dynamic application data.

## Behavioral Spot-Checks

Tests were not rerun, per user instruction. The user-provided offline-suite result remains **265 tests passed**; it is recorded as supplied evidence, not an independently rerun result.

| Behavior | Command / evidence | Result | Status |
|---|---|---|---|
| Full offline suite | `bash factory/checks.sh` (user-provided result) | 265 tests passed; not rerun | ✓ PASS (supplied) |
| Grant partition, manual receipt and no-replay | `tests/test_nominated_grant.py` source review | Named tests and assertions inspected; not executed | ? SKIP (no rerun) |
| Exact-head, checks, review/approval and retry evidence | `tests/test_nominated_evidence.py`, `tests/test_factory.py` source review | Named tests and assertions inspected; not executed | ? SKIP (no rerun) |

No live model or GitHub operations were performed.

## Probe Execution

N/A — this quick task declares no probes and is not a migration/tooling phase requiring conventional probes.

## Requirements Coverage

N/A — the plan/source audit assigns no requirement IDs to this quick task.

## Test Quality Audit

| Test File | Linked Must-have | Disabled / circular scan | Assertion quality | Verdict |
|---|---|---|---|---|
| `tests/test_nominated_grant.py` | Grant slot, pinned candidate, manual receipt, drift and no-replay | No disabled tests or circular expected-value generation found | Multi-step flow, exact authority and refusal-before-effect assertions | ✓ Adequate |
| `tests/test_nominated_evidence.py` | Exact head, required checks, review/approval and unchanged retry evidence | No disabled tests or circular expected-value generation found | Explicit mismatched and incomplete evidence assertions | ✓ Adequate |
| `tests/test_factory.py` | Existing retry/publish/merge safeguards | Fork-specific tests use platform-gated `skipUnless`; no matching requirement-only test is gated | Exact-head, policy refusal, confirmation and uncertainty assertions | ✓ Adequate |

**Disabled tests on must-haves:** None identified in the focused grant/evidence tests; platform-gated fork tests are not the sole evidence for these must-haves.  
**Circular patterns detected:** None.  
**Insufficient assertions:** None identified in the reviewed must-have coverage.  
**Execution note:** Source-level test review only; the reported 265-test run was not repeated.

## Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|---|---:|---|---|---|
| `factory/bin/_nominated_grant.py` | 215 | `return {}` | ℹ️ Info | Intentional empty capability map for operations that need no specialized grant capability; not an empty implementation or user-facing stub. |

No unreferenced `TBD`, `FIXME`, or `XXX` debt markers or user-visible placeholder stubs were found in the scoped files. `os._exit()` in grant tests is used for subprocess crash/restart fault injection, not a production stub.

## Human Verification Required

None. This is offline control logic and documentation; actual remote branch-protection behavior remains outside this task's authorized scope. Gate B remains closed.

## Gaps Summary

No blocking gaps found. The plan is marked complete, the summary is recorded, and the quick-task entry is present in STATE.md. Code and wiring implement the specified grant partition while retaining existing operation checks, manual receipts and no-replay behavior. The bounded-autonomy spec and README describe that same boundary. The 265-test result is user-supplied and was not rerun as requested; no live operations occurred.

---
_Verified: 2026-12-22T12:20:19Z_  
_Verifier: the agent (gsd-verifier)_
