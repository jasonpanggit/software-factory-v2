---
phase: 08-offline-intake-controller-safety
plan: "07"
subsystem: intake
tags: [v0.3, intake-01, host-02, recovery-gate, resume-contract, recovery-attempt-bound, retry-budget, unwired, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-02: NominationAuthority, effect ledger, supersede_and_install; 08-04: controller claim, shared pause record; 08-05: transfer authorizer, reconcile, attempt registry; 08-06: genesis; 08-01..08-06 fixtures and rank table"
provides:
  - "factory/bin/_recovery_gate.py: RecoveryGate (take_over, evaluate, resume, attempts), closed blocker categories, persisted counted-attempt rule, resume_point from the ledger, record_merge_read_back"
  - "factory/bin/_retry_budget.py: standalone, UNWIRED bounded retry budget (classify, RetryBudget.take, used)"
  - "_nominated_runner._reconcile_interrupted_merge records the read-back in the effect ledger for nomination-bound jobs only (_record_merge_ledger)"
  - "tests/nomination_fixtures.py: FakeEffectExecutor (counts only)"
affects: [08-08]
actuals:
  tokens: 20900
  tasks: 2
  commits: 2
plan_head_before: d7221f049289d5a2cd736e1efa22c04d12774700
plan_head_after: f2e3c205c184e93d19949c3978dc88b9fd48fcdf
tech-stack:
  added: []
  patterns:
    - "The gate takes every collaborator as an argument and consults no clock for any decision; the clock only stamps read-back observations"
    - "A counted attempt is decided inside a per-job flock on the gate's own counter file, comparing the snapshot digest with the persisted last-counted one"
    - "The retry budget persists its count BEFORE taking the new attempt identity, and refuses (spending nothing) on an ambiguous effect, a missing claim or the limit"
key-files:
  created: [factory/bin/_recovery_gate.py, factory/bin/_retry_budget.py, tests/test_recovery_gate.py, tests/test_retry_budget.py]
  modified: [factory/bin/_nominated_runner.py, tests/nomination_fixtures.py]
key-decisions:
  - "Resume point = the effect class AFTER the last CONFIRMED class in the order launch, push, pr_create, check_status, merge (first class when none is confirmed; None when merge is confirmed)."
  - "The attempt limit and the retry limit are required constructor arguments with no default."
  - "A shared pause is cleared only by a successful resume, and only when it names this one job and no state-loss kind (genesis lost, state divergence)."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 07: Recovery Gating, Resume Contract, Recovery-Attempt Bound and Unwired Retry Budget Summary

**Both tasks are complete and committed. This is a recovery CONTRACT against fakes, not a usable production recovery path.** Nothing in production calls the gate (P8-D1). **Resume labels, as the maintainer required: every resume test and report line here is: contract only (fake executor); real cmd_publish re-entry not changed (P8-D2).** `cmd_publish` was not touched and no real executor is called; the "executor" in the tests is `FakeEffectExecutor`, which only counts the effect classes it would run.

**Scope stated honestly.** Exclusion is LOCAL SAME-HOST only: a run lock, the controller claim and spent attempt identities. There is no cross-host guarantee; recovery across hosts is BLOCKED and not claimed. DR-06's positive fence stays UNRESOLVED (the one "fence" used in tests is a fake description). Delayed effects landing after a real transfer, cross-host recovery and the classification of real GitHub failures stay UNKNOWN (U-03, U-08, U-11). Complete INTAKE-01 and HOST-02 stay unmet in v0.3; `requirements-completed` is empty and REQUIREMENTS.md was not touched. **P8-D3:** no abandon and no counter reset exist (P-03(b) stays open; recovery stays blocked by default); the retry budget is **UNWIRED** and **E-14 is NOT PRODUCED (UNKNOWN)**. No Gate B was granted or used; nothing was pushed; no model, sandbox, GitHub, Actions, merge, network or credential access occurred; no package was installed.

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify 1: `unittest -v test_recovery_gate` | `Ran 14 tests in 0.729s` / `OK` (count exactly 14) | 0 (first run: 1 failure in my own new test, see Deviations 5) |
| Task 1 verify 2: test_recovery_gate + test_nominated_runner + test_nominated_grant + test_validation_state + test_nominated_integration | `Ran 160 tests in 71.924s` / `OK` (count exactly 160) | 0 |
| Task 2 verify 1: `unittest -v test_retry_budget` | `Ran 5 tests in 0.248s` / `OK` (count exactly 5) | 0 |
| Task 2 verify 2, part 1: the twelve Phase 8 modules | `Ran 106 tests in 14.206s` / `OK` | 0 |
| Task 2 verify 2, part 2: full discovery | `Ran 767 tests in 181.378s` / `OK` | 0 (whole command exit 0, `B=661 a=106 f=767`) |

**Before / after `Ran N` (full suite):** before `Ran 748 tests` (08-06); after `Ran 767 tests`; 767 = 748 + 14 + 5 = baseline 661 + 106. The legacy-unchanged gate (`git diff --quiet $BASELINE_COMMIT -- <every baseline test file>`) exited 0 inside command 2. **No test from an earlier plan was edited.**

## Scenario-to-test mapping (the 11 owned scenarios)

All resume tests: contract only (fake executor); real cmd_publish re-entry not changed. Tests are in `tests/test_recovery_gate.py` (class `RecoveryTestCase`) and `tests/test_retry_budget.py`.

| Scenario | Test |
|---|---|
| Fresh authorized resume | `test_scenario_fresh_authorized_resume` (push confirmed, pr_create not started: resume point `pr_create`, push count 0, one job, `store.admit` spy never called, authority moved through the transition) |
| Restored permission alone | `test_scenario_restored_permission_alone` (job stays paused; the original request presented again is refused as consumed; nothing authoritative changed) |
| UNKNOWN outcome | `test_scenario_unknown_outcome` (no read-back, then an unavailable read-back: blocked, effect UNKNOWN, zero dispatch) |
| Same-host replacement meets a surviving worker | `test_scenario_same_host_replacement_meets_a_surviving_worker` (a second descriptor, and a forked child holding an inherited descriptor, each hold the run lock; no epoch is taken; a positive control succeeds once the survivor is gone) |
| Delayed result after same-host restart | `test_scenario_delayed_result_after_same_host_restart` (previous epoch's identity spent; the delayed result is quarantined as `spent identity`; authoritative files identical) |
| Same-host restart without exclusion evidence | `test_scenario_same_host_restart_without_exclusion_evidence` (run record unreadable, run directory missing: the authorizer refuses, claim bytes unchanged, effect UNKNOWN) |
| Escaped effect read back absent | `test_scenario_escaped_effect_read_back_absent` (stays UNKNOWN across two read-backs and a clock advance; a later result is quarantined as `after pause`, all authoritative files byte-identical) |
| Escaped effect read back completed | `test_scenario_escaped_effect_read_back_completed` (completed: terminal, resume point `pr_create`; a recorded refusal: terminal, resume point `push`; plus a FAKE fence variant) |
| Recovery attempt limit | `test_scenario_recovery_attempt_limit` (table below) |
| Bounded retry | `test_scenario_bounded_retry` (unwired API contract) |
| Retry count across restart | `test_scenario_retry_count_across_restart` (a forked child takes the retry and exits abruptly) |

Non-scenario tests named by the plan: `test_recovery_blocked_polls_do_not_exhaust_limit`, `test_recovery_at_limit_stays_blocked_and_holds_slot` (includes the AST scan: no function named abandon, reset_attempt, reset_counter or release_slot in any Phase 8 module, three positive controls), `test_recovery_no_takeover_by_clock`, `test_recovery_resume_uses_headroom_not_capacity`, `test_reconcile_interrupted_merge_records_ledger_for_nominated_job`, `test_retry_reconcile_consumes_nothing`, `test_retry_never_applies_to_create_pin`, `test_retry_budget_is_unwired`. Counts: 14 + 5 as the plan fixes; extra cases are `subTest`s.

## Limit tests (recovery attempts 3, retries 2)

| Limit | Below / at | Beyond | Across a restart |
|---|---|---|---|
| Recovery attempts 3 (`test_scenario_recovery_attempt_limit`) | attempts 1, 2, 3 each resume, each counted (counter 1, 2, 3) | the 4th (every other condition holding) is `recovery limit reached`, no dispatch, job stays paused | counter 2 read back after a new store, authority and gate; counter 3 read back after another restart, still refused |
| Recovery attempts, blocked polls (`test_recovery_blocked_polls_do_not_exhaust_limit`) | 50 polls with an unavailable read-back: counter 0, only the last-poll marker moves | 50 polls with an identical determinate snapshot: counter exactly 1; 5 polls without the claim: still 1 | a changed snapshot (a fresh nomination presented) with all reads available: 2, repeated: still 2 |
| Recovery attempts at the limit via blocked evaluations (`test_recovery_at_limit_stays_blocked_and_holds_slot`) | three distinct-snapshot blocked evaluations reach 3 | the next evaluation is `recovery limit reached`, executor never called | job paused, still listed by `active_bound_jobs` (holds its slot) |
| Retries 2 (`test_scenario_bounded_retry`) | retry 1 and 2 each take a NEW identity (counter and registry counter 2) | the 3rd is `retry limit reached`, nothing spent | `test_scenario_retry_count_across_restart`: after a restart 1; a forked child takes #2 and exits abruptly: 2 in new objects; beyond: refused; after another restart: still 2 |
| Tombstone ceiling 6 / headroom 2 (`test_recovery_resume_uses_headroom_not_capacity`) | at 4 entries new work is refused (`tombstone ceiling`), resume 1 and 2 are accepted (5, 6 entries) | the third resume is refused (ceiling) and reported as `no fresh nomination` | (restart across the store is covered in 08-01's limit tests) |

## Guard mutations (FINAL code, throwaway copy of factory/, tests/ and .github/agents under /tmp edited with the edit tool; copy verified identical to the tree with `diff -r` before mutating; each mutation applied alone and undone, with `diff` confirming the restored file; copy removed; nothing in the tree mutated)

- **M1, an absent read-back is treated as terminal** (the plan's first named mutation): `test_scenario_escaped_effect_read_back_absent` failed (read_back=1, read_back=2, the observations subtest and the quarantine subtest), plus `test_recovery_no_takeover_by_clock` and two subtests of `test_recovery_blocked_polls_do_not_exhaust_limit`. `FAILED (failures=6, errors=1)`.
- **M2, the previous epoch's identities are not spent** (`spent += 0` in `take_over`): `test_scenario_delayed_result_after_same_host_restart` failed, and the positive-control subtest of the surviving-worker test failed. `FAILED (failures=2)`.
- **M3, a timeout clears the escaped-effect blocker** (the read-back blocker is skipped when the claim is older than 600 s): `test_recovery_no_takeover_by_clock` failed (large clock advance) and `test_scenario_escaped_effect_read_back_absent` failed (read_back=2, after the 1000 s advance). `FAILED (failures=2)`. (A first, contrived form of this mutation based on a file mtime was discarded before it ran; the recorded result is for the claim-age form.)
- **M4, every blocked poll is counted** (`counted = True`): four subtests of `test_recovery_blocked_polls_do_not_exhaust_limit` failed. `FAILED (failures=4)`.
- **M5 (mine), the runner no longer calls `_record_merge_ledger`**: the call-site subtest of `test_reconcile_interrupted_merge_records_ledger_for_nominated_job` failed. `FAILED (failures=1)`.
- **M6 (mine), the attempt limit is not enforced**: four subtests across `test_scenario_recovery_attempt_limit` and `test_recovery_at_limit_stays_blocked_and_holds_slot` failed. `FAILED (failures=4)`.
- **M7, `classify` treats every ValidationError as retry-eligible** (plan mutation): `test_scenario_bounded_retry` failed for UncertainAction and for a generic ValidationError. `FAILED (failures=2)`.
- **M8, the retry counter resets on open** (plan mutation; `_read` returns an empty budget for an existing file): `test_scenario_bounded_retry` and `test_scenario_retry_count_across_restart` failed (ten subtests in all, the restart one included). Failed.
- **M9, another factory module (`_merge_recovery`) imports `_retry_budget`** (plan mutation): `test_retry_budget_is_unwired` failed. `FAILED (failures=1)`.
- Command 2's legacy-unchanged and equality gates are true when no work has been done; their mutation is recorded once in 08-01-SUMMARY.md and was not re-run.

## Deviations from Plan

1. **recover_admission nomination-record reconciliation NOT wired (For maintainer decision).** The action text asks for "the nomination-record reconciliation into recover_admission". I did not do it, with evidence: `NominationStore.reconcile` needs a creation-lock proof (`_require_lock`, factory/bin/_nomination_store.py:271), and the only code that takes that lock for the recovery path is `recover_intake` in factory/bin/job (`acquire_creation_lock()` at the top of `recover_intake`), which is not in this plan's files list. `recover_admission` (factory/bin/_nominated_runner.py:697) holds no creation lock; acquiring one in the runner would be a new lock acquisition in a function whose behaviour must be preserved, and (by flock semantics, not tested here) could contend with the lock `job` takes in the same process. The plan's `<behavior>`, `key_links` and `done` name only the `_reconcile_interrupted_merge` hook, which is done. A maintainer can decide whether to extend this plan's file list to `job` for the creation-lock part.
2. **Files not in this plan's list were not edited, with consequences.** `_nomination_authority.py`, `_controller_claim.py`, `_effect_fence.py`, `_effect_checkpoint.py` and `job` are not listed, so: (a) **the closed pause-reason set is unchanged** (no dedicated `effect outcome unknown`, `job failure` or `shared failure` reasons; this is the open item carried from 08-03, 08-04 and 08-05, and the gate neither adds nor needs one: a resumed job is paused with whatever reason it already had); (b) the gate reads `AttemptRegistry._peek` (a private method) because the registry exposes no public listing of identities; (c) the gate builds a ledger-only `NominationAuthority(gate_store(), None, None, None)` in `record_merge_read_back`, which is safe because the ledger hooks (`load`, `reconcile_effect`) never use the provider, reader or allowlist; (d) the shared pause record is cleared by the gate itself through the claim module's public constants (`CLAIM_DIRECTORY`, `SHARED_PAUSE_NAME`), because `_controller_claim.request_resume` always refuses and there is no clearing function there.
3. **`tests/nomination_fixtures.py`: only `FakeEffectExecutor` was added.** The rank table already contained `_recovery_gate` (8) and `_retry_budget` (9) and the name pattern already matched both (verified by reading the file); `tests/test_nomination_imports.py` passes with the new modules and was not edited.
4. **State updates not done.** `gsd_run` is not available in this environment (`command -v gsd_run` finds nothing), as in 08-01 to 08-06, so STATE.md, ROADMAP.md and REQUIREMENTS.md were NOT modified; the documentation commit carries only this file. `commits: 2` is the measured `git rev-list --count d7221f0..HEAD` from the plan ledger at HEAD f2e3c20; this SUMMARY's own commit follows and is not counted. `actuals.tokens` is chars/4 over the added lines of the realized code and test diff (83,689 chars).
5. **My own test bug, fixed before commit (no check loosened).** The first run of Task 1 verify 1 had one failure in my new call-site subtest: it used `ast.walk` (breadth-first) to order calls; it now sorts by source position. The code was right.
6. **Bash use.** Bash wrote no repository file. It created the per-plan commit ledger in the git directory (protocol 0c) and the throwaway mutation copy under /tmp (removed). One earlier heredoc probe printed a string and wrote nothing.

## Interpretations (for maintainer confirmation)

1. **Resume point = the class after the LAST confirmed class** in launch, push, pr_create, check_status, merge (the plan's "last-confirmed resume point"). A class that is not confirmed but precedes a confirmed one (for example launch never recorded) does not hold the point back. `pr_ready` is a ledger effect class but is not in the plan's order, so it never moves the point.
2. **A fake fence makes an in-flight effect terminal for the decision only.** With a `FenceDescription` reporting the previous epoch excluded, a started or unknown effect no longer blocks, but its ledger entry stays UNKNOWN (never silently confirmed), and `resume_point` can name that effect's class. A replay would still be refused by `begin_effect` ("effect already begun"), so a resume after a fence leaves that effect to be resolved, not replayed. Whether a fence should ever make an unknown effect resumable is a maintainer decision with DR-06.
3. **Evidence names.** "Refused" read-back = a recorded definitive refusal. The runner cannot tell a definitive absence from an unavailable read, so `record_merge_read_back` records `completed` only for a verified or acknowledged merge and `unavailable` otherwise; it never records `refused`.
4. **Blocker order and limit precedence.** Blockers are reported in the order of `BLOCKERS`. The attempt counter is read first: at the limit the decision is `recovery limit reached` regardless of every other condition, with no reads and no writes.
5. **Counting.** The first all-available blocked evaluation counts as attempt 1 (its snapshot differs from "no last counted"), so 50 identical polls leave the counter at 1, not 0; polls with an unavailable read-back or without the claim never count. The plan's sentence "50 repeated blocked polls ... leave the counter unchanged" is read as "unchanged after the first counted one". The snapshot covers the job, claim epoch, run-lock state, shared-pause flag, ledger, per-effect read-backs, unspent-previous flag and whether a fresh nomination was presented; it excludes the authority revision.
6. **Same-host exclusion evidence** = the run lock acquired non-blocking through `locked_run` (a contended lock is determinate non-exclusion; any other failure to probe is unknown), the claim taken for a new epoch through the 08-05 authorizer, and every previous epoch's identity spent. The evidence epoch is taken from the very record the claim is replacing, so 08-05's "stale evidence" check is satisfied by construction here. For epoch 0 the claim has no previous holder and takes no authorizer, as in 08-04.
7. **Run lock = the validation run's `<run>.lock`**, the existing `locked_run` semantics, which also read the run record; a missing or corrupt run record is reported as an unavailable probe.
8. **Shared pause.** It blocks every resume (`shared pause active`) unless it names exactly this one job and no state-loss kind; in that case a successful resume removes it. This is an interpretation of "clear a shared pause only through this path"; no test exercises the clearing branch (see limitations).
9. **Retry budget details.** The count is per job and per effect name; a confirmed effect is "effect not retryable"; a refused or never-started effect is retry-eligible; the claim is required (a retry takes an identity, which needs the claim); `classify` uses `isinstance(error, PreDispatchRefused)`.

## Open items and limitations

- **No abandon, no reset (P8-D3).** A maintainer at the limit can only inspect the job outside the factory; the paused job keeps its slot (P-05). Clearing the limit is a separate future decision about P-03(b). Note that `_nominated_grant.abandon_create_attempt` exists from v0.2 and is outside the Phase 8 modules the scan covers; it is unrelated.
- **cmd_publish re-entry not changed (P8-D2).** The resume contract is exercised only against a fake executor; real re-entry at the pull-request step would need a change to `cmd_publish`, which requires publication to be not-started.
- **Retry unwired, E-14 NOT PRODUCED (UNKNOWN).** The failure-recording path was re-read before relying on the plan's finding: `_run_action` records a refused action and `finish` sets BLOCKED; no narrow consult point exists. The scenario tests are evidence of an API contract only.
- **Retry versus create (DR-12 tension, flagged not solved).** `require_first_creation` forbids replaying a recorded create, so a create is never retried. `test_retry_never_applies_to_create_pin` pins this existing behaviour; `classify` still calls a PreDispatchRefused retry-eligible, which is eligibility and not permission.
- **Untested branches.** (a) The shared-pause clearing branch and the `shared pause active` blocker have no test; the code was written and exercised only through the "no shared pause" path. (b) The fake-fence "terminal" branch is tested; a fence for a different epoch is not. (c) `recover_admission` is not wired (Deviation 1).
- **The runner hook is tested at the unit level.** `_record_merge_ledger` runs against a real authority and ledger, and an AST test pins its single call after `save_run` and `_publish` in `_reconcile_interrupted_merge`. No test drives `_reconcile_interrupted_merge` end to end with a nomination marker, because the existing end-to-end fixtures use real subprocesses; the legacy path is covered by the 160-test command, which passed.
- **State loss and consistency.** The recovery counter files (`<state root>/recovery/c-<job>.json`) and retry files (`<state root>/retry/b-<job>.json`) carry no genesis header and are not covered by 08-06's consistency check; deleting them resets the counts. Plan 08-06's detection does not reach them.
- **Pinning.** `_recovery_gate.py` and `_retry_budget.py` are imported by nothing in production and are not pinned by any grant; the runner imports `_recovery_gate` lazily only for nomination-bound jobs. A maintainer decision before production use or Gate B (repeat in 08-OFFLINE-REPORT.md).
- **Not wired.** Nothing in production constructs `RecoveryGate`, calls `take_over`, or feeds a read-back function or a fence; the real read-back of a push, pull request or merge and real fence evidence are UNKNOWN (U-02, U-03, U-08, U-11).

## Evidence rows (offline, fixture-based; not proof of GitHub, Actions or multi-host behavior)

E-13 and E-19 (recovery attempts) are produced for the local slice. With the label **contract only (fake executor); real cmd_publish re-entry not changed**: E-06 and E-21 (resume wiring) are reported, never as plain PRODUCED. **E-14 is NOT PRODUCED (UNKNOWN).** U-02, U-03, U-08 and U-11 are reported UNKNOWN.

## Known Stubs

None. `FakeEffectExecutor`, `ReadBack` and the fake fence description are tests-only with no production reference.

## Threat Flags

T-08-24 (blind replay or cancel): mitigated, UNKNOWN stays UNKNOWN, an absent read-back is not terminal, the budget is unwired and never applies to an ambiguous effect. T-08-25 (takeover without exclusion): mitigated, claim plus run lock plus spent identities, no clock input. T-08-26 (unbounded loops or polls exhausting the limit): mitigated, finite persisted limit and the counted-attempt rule. T-08-27 (restored permission or the original request resuming): mitigated, resume only through a distinct fresh nomination and the atomic transition. T-08-28 (overstated report): mitigated, contract-only label on every resume line, E-14 NOT PRODUCED, the unwired AST guard. T-08-SC: no package installed. New local file surface: `recovery/c-<job>.json` and `retry/b-<job>.json` with their lock files (owner-only, no-follow reads, atomic writes); one new unlink of `controller/shared-pause.json` in the gate's resume path (untested, see limitations). No network, model, sandbox, GitHub, Actions, merge or credential access; `.factory-credentials.env` was not read; nothing was pushed.

## Correction added 2026-12-29 (remediation C, D2; the text above is left as written)

"Nothing in production calls the gate" is true for `RecoveryGate`, `take_over` and `resume`, and `_retry_budget.py` is imported by nothing. It is false that production never imports `_recovery_gate`: `_nominated_runner.py` (`_reconcile_interrupted_merge` through `_record_merge_ledger`) lazily imports `_recovery_gate.record_merge_read_back` and calls it for a job WITH the nomination marker; for a job without it the call is a no-op that imports nothing. Legacy inactivity is argued and tested, not proven. See 08-REMEDIATION-C.md and 08-OPEN-ITEMS.md.

## Self-Check: PASSED

Created files exist (factory/bin/_recovery_gate.py, factory/bin/_retry_budget.py, tests/test_recovery_gate.py, tests/test_retry_budget.py); commits b36f1ee and f2e3c20 are ancestors of HEAD; the test counts above are the actual runner lines; `commits: 2` and the two heads are measured from the ledger (`git rev-list --count d7221f0..HEAD` at HEAD f2e3c20, before this commit).
