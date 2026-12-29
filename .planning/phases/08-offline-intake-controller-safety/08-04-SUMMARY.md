---
phase: 08-offline-intake-controller-safety
plan: "04"
subsystem: intake
tags: [v0.3, host-02, controller-claim, concurrency-bound, failure-scope, shared-pause, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-01: marker, gate store, import ranks, tree_digest; 08-02: NominationAuthority (pause, load); 08-03: effect checkpoint"
provides:
  - "Target-wide local controller ownership claim (factory/bin/_controller_claim.py): explicit initialization, non-blocking flock, durable epoch, transfer authorizer, pid-checked require_held"
  - "Store admit takes claim_check and configured_concurrency as call arguments; Limits gains a concurrency field; cmd_create passes both"
  - "Checkpoint requires the claim for nomination-bound effects (category 'claim not held')"
  - "Closed failure-kind sets, classify, report_failure (job-local pause vs shared pause record), may_progress, request_resume (always refuses)"
affects: [08-05, 08-06, 08-07, 08-08]
actuals:
  tokens: 21000
  tasks: 2
  commits: 2
plan_head_before: 457ca9c3f3536b1c7bd96d53c251067977b30ff8
plan_head_after: 5c2c46830b4aced29f607d2b6be29508a71995d1
tech-stack:
  added: []
  patterns: ["The held claim lives in _controller_claim module state (persists in sys.modules; job is re-executed on every call), verified against the record and the lock file on every require_held", "The store ranks below the claim, so the claim is handed in as a call argument (claim_check=require_held), never imported", "A forked child that only inherited the lock descriptor does not hold the claim (pid check)"]
key-files:
  created: [factory/bin/_controller_claim.py, tests/test_controller_claim.py]
  modified: [factory/bin/_nomination_store.py, factory/bin/_effect_checkpoint.py, factory/bin/job, tests/nomination_fixtures.py]
key-decisions:
  - "The first ownership record is created only by an explicit initialize action; an absent, unreadable, corrupt or other-target record is a refusal, never a creation."
  - "Acquiring over a prior epoch is a transfer and needs an authorizer callable that returns exactly True; the first acquire (epoch 0 to 1) needs none."
  - "A shared failure writes the shared pause record BEFORE pausing any authority, and still pauses every job when the record cannot be written."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 04: Target-Wide Controller Claim, Concurrency Bound and Failure Scopes Summary

**LOCAL SAME-HOST EXCLUSION ONLY. There is no cross-host guarantee.** The claim is an advisory `flock` on a local file plus a durable ownership record. It excludes another controller process that opens the same file on this machine. It says nothing about a second host (U-01), it is not a fence of any external effect, and no fence, scheduler or second-host mechanism was selected or built (DR-06 stays UNRESOLVED). Complete HOST-02 stays UNMET in v0.3 and INTAKE-01 stays unmet; only the single-controller local slice is evidenced on offline fixtures, and nothing in production configures or reaches any of this (P8-D1). No Gate B was granted or used; nothing was pushed.

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify 1: `unittest -v test_controller_claim` | `Ran 4 tests in 5.859s` / `OK` | 0 |
| Task 1 verify 2: test_capacity_safety + test_nomination_tracer + test_nomination_store | `Ran 60 tests in 5.988s` / `OK` | 0 |
| Task 2 verify 1: `unittest -v test_controller_claim` | `Ran 7 tests in 6.085s` / `OK` | 0 |
| Task 2 verify 2, new tests (8 Phase 8 modules) | `Ran 73 tests in 12.611s` / `OK` | 0 |
| Task 2 verify 2, full discovery | `Ran 734 tests in 188.441s` / `OK` | 0 (whole command exit 0) |

**Before / after `Ran N`:** before `Ran 727 tests` (end of 08-03, 08-03-SUMMARY.md); after `Ran 734 tests`; 734 = 727 + 7 = baseline 661 + 73. The plan's legacy-unchanged gate (`git diff --quiet $BASELINE_COMMIT -- <every baseline test file>`) exited 0 inside command 2. An unscripted run of the seven earlier Phase 8 modules after the Task 1 wiring and before the new tests were written gave `Ran 66 tests ... OK` (the 08-03 number), so the claim requirement did not regress them. No test file other than the two named by the plan (tests/nomination_fixtures.py and tests/test_controller_claim.py) was touched, and no existing test was changed, weakened, skipped or deleted.

## Accomplishments

- **Task 1 (commit 9a583e7):**
  - `_controller_claim.py`: `initialize` (the only creator of the record, epoch 0), `acquire` (record check, non-blocking `flock` on `claim.lock`, re-read under the lock, transfer authorizer when a prior epoch exists, durable epoch increment through the existing no-follow owner-only `write_private`), `require_held` (pid, record, target, epoch, controller and lock-file identity checked on every call), `reset_claim`, `held_state_root`. Nothing is created by a refusal.
  - Store: `admit(..., claim_check=None, configured_concurrency=None)`; `Limits` gained a required `concurrency` field.
  - `cmd_create`'s nomination branch (`nomination_gate` in factory/bin/job:968-972) imports `require_held` inside the branch and passes `claim_check=require_held, configured_concurrency=CONCURRENCY` as call arguments.
  - The checkpoint (factory/bin/_effect_checkpoint.py:188) calls `require_held()` right after the marker check and before any read; a missing claim is `CheckpointRefused("claim not held")`.
  - Fixtures: `ensure_claim`, `make_store` injection, `bound_job` and `CheckoutMixin.configure_gate` acquire the claim.
- **Task 2 (commit 5c2c468):** `classify` over the declared closed sets, `report_failure`, the shared pause record (`controller/shared-pause.json`), `may_progress`, `request_resume`; store helper `active_bound_jobs()` (ADMITTED records bound to a job with no terminal time).

## Scenario-to-test mapping (the 4 owned scenarios)

| Scenario | Test |
|---|---|
| Controller contention | `test_controller_claim.test_scenario_controller_contention` (a real second open file description, a same-process contender with its own run-state path, a real fork, a before/after tree hash over jobs, nominations, authority and claim, seven record-damage variants, holder-side tampering) |
| Concurrency bound | `test_scenario_concurrency_bound` (real `cmd_create` through the fixture wrapper) |
| Job-failure isolation | `test_scenario_job_failure_isolation` |
| Shared-authority pause | `test_scenario_shared_authority_pause` |

Non-scenario tests named by the plan: `test_claim_acquire_epoch_and_transfer_authorizer`, `test_claim_enforced_for_nominated_requests_only`, `test_failure_kind_unclassified_refused`. Counts: 4 + 3 = 7, as the plan fixes; extra cases are `subTest`s.

## Limit-test table (concurrency; all in `test_scenario_concurrency_bound`, through the real `cmd_create`, `require_slot` and `holds`)

| Limit | At | Beyond | Across a restart |
|---|---|---|---|
| 1 (the default; config and FixtureLimits both 1, asserted) | first nomination admitted (1 publish); the second is QUEUED, 0 publish, jobs-tree digest and listing unchanged, only job 001 exists | (same, the QUEUED one) | not separately exercised at limit 1; the restart is shown at limit 2 |
| 2 (checkout config committed as 2, store Limits 2) | second nomination admitted (2 publishes, jobs 001 and 002) | third is QUEUED, 0 publish, tree digest and listing unchanged | a new store built on the same directory: the earlier QUEUED record is read back as QUEUED, a fourth is QUEUED, tree and listing unchanged |
| Mismatch (Limits 2 or 3 against config 1) | refused before any write: `nomination store refused: nomination concurrency limit does not match the configured concurrency`; entries, audit and jobs tree unchanged | | |

`require_slot`, `capacity_busy`, `holds` and the single-job hold are untouched (`git diff` of factory/bin/job shows only `nomination_gate`); the 33 legacy capacity tests passed inside the 60-test command.

## Guard mutations (throwaway copy under /tmp, edited with the edit tool; nothing in the tree mutated; copy removed)

Task 1 mutations were run on the code at commit 9a583e7. Task 2 only appended code to `_controller_claim.py`, added `active_bound_jobs` to the store and changed one import line, so the mutated lines are the same in the final tree; I did NOT re-run the Task 1 mutations on the final tree because the full suite did not fail on my code. Task 2 mutations were run on the final code.

- **M1a, claim keyed per controller instead of per target** (the flock file named `claim-<controller_id>.lock`, created on demand; the nearest equivalent of "keyed on a run path", since the claim has no run-path parameter): `test_scenario_controller_contention` failed on the different-run-path contender (`'transfer not authorized' != 'contended'`), the fork subtest, the raw second-open subtest and the tree-hash assertion; `test_claim_acquire_epoch_and_transfer_authorizer` also failed (3 subtests). My first, cruder version of this mutation also broke the holder's own identity check and failed unrelated tests, so I restored the file and used the sharper version.
- **M1b, M1a plus the transfer requirement removed:** the contender actually starts work (`'worked' != 'deferred'`), the fork subtest and the tree-hash assertion fail.
- **M2, a missing record is created silently:** the "record removed" variant fails (`'worked' != 'deferred'`) and the holder-tampering subtests fail (collateral).
- **M3, the nomination path ignores a Limits concurrency mismatch:** `test_scenario_concurrency_bound` fails on the mismatch subtest (`['QUEUED'] != []`).
- **M4 (mine), `job` stops passing `claim_check` and `configured_concurrency`:** `test_claim_enforced_for_nominated_requests_only` fails at "cmd_create defers a nomination when the claim is not held" and the positive control; the mismatch subtest of the concurrency test fails too. (Without this test the fixture's constructor-level check would hide a broken call site.)
- **M5 (mine), the checkpoint no longer requires the claim:** `test_claim_enforced_for_nominated_requests_only` fails (`CheckpointRefused not raised`) and the contention fork subtest fails.
- **M6 (mine), `require_held` ignores the pid check:** the forked child's `require_held` no longer refuses (`18 != 31`) and the tree-hash assertion fails.
- **M7, a job-local kind pauses every job:** `test_scenario_job_failure_isolation` fails (4 subtests, one per kind); `test_failure_kind_unclassified_refused` also fails (10 subtests), because its setup uses a job-local pause.
- **M8, an unlisted kind defaults to job-local:** `test_failure_kind_unclassified_refused` fails (10 subtests, one per unlisted kind).
- **Process note, stated because it affected one result:** while doing M7 and M8 I issued a restore command and an edit in parallel, so the first M8 attempt ran against an unclear file state and its output was identical to M7's. I discarded that run, restored the copy from the repository, verified it was byte-identical (`diff`), and redid M7 and M8 one at a time; the results above are from the clean runs. Earlier Task 1 mutations were run strictly one after another.
- The legacy-unchanged and equality gates of command 2 are true when no work has been done; their mutation is recorded once in 08-01-SUMMARY.md and was not re-run.

## Deviations from Plan

1. **[Rule 3, design conflict] Store-level "absent claim check defers".**
   - The plan says `admit` defers when the claim check is absent for a nomination-bound request. The earlier Phase 8 tests (tests/test_nomination_store.py, test_nomination_tracer.py, test_nomination_invalidation.py) call `store.admit(...)` directly, without the new arguments, and expect ordinary results (for example `NominationRefused` at the ceiling). Those files are not in this plan's `files_modified`, and I did not edit them.
   - Resolution: the store is strict by default (no check means `NominationDeferred`, nothing written). `NominationStore.__init__` gained optional keyword arguments `claim_check` and `configured_concurrency` as construction-time defaults for the call arguments; the fixture `make_store` passes a store-level test double (`fixture_claim_check`, always passes) and the Limits concurrency. A store built any other way defers every admission, and the production caller (`cmd_create`) always passes the real `require_held` and `CONCURRENCY` explicitly as call arguments, which override the defaults. Flagged for maintainer confirmation.
2. **[Rule 2] `Limits` gained a required `concurrency` field** (`LIMIT_FIELDS`, `FixtureLimits.STORE_FIELDS`), because the plan says admit refuses when "its Limits concurrency differs from configured_concurrency" and the class had no such field. No earlier test constructs `Limits` with explicit field names except through `FixtureLimits.store_values()`, so none changed; the six existing limit-validation subtests still pass.
3. **[Rule 2] New fixed categories and names beyond the plan's wording:** claim categories (`not initialized`, `already initialized`, `record unreadable`, `target mismatch`, `contended`, `transfer not authorized`, `not held`, `claim lost`, `invalid argument`, `unclassified`, `unknown job`, `recovery gate required`), the checkpoint category `claim not held`, `NominationDeferred`, `ensure_claim`, `held_state_root`.
4. **Pause reason (interpretation, see below).**
5. **SUMMARY layout.** Frontmatter first, as in 08-02 and 08-03.
6. **State updates not done.** `gsd_run` is not available in this environment (`command -v gsd_run` finds nothing), so as in 08-01 to 08-03 the documentation commit carries only this file; STATE.md, ROADMAP.md and REQUIREMENTS.md were not modified and `requirements-completed` is empty (HOST-02 stays unmet).
7. **Bash use.** Bash wrote no repository file. It created the per-plan commit ledger in the git directory (protocol 0c) and the throwaway mutation copies under /tmp (removed).

## Interpretations (for maintainer confirmation)

1. **Claim creation.** The spec does not say how the first record is created. This plan makes it an explicit `initialize` action (parallel to genesis in plan 08-06). `acquire` never creates the record or the lock file; a missing, unreadable, corrupt, wrong-shape or other-target record, and a missing lock file, is a refusal that changes nothing (asserted by a before/after tree hash).
2. **Epoch and transfer.** A fresh record has epoch 0 and no controller. The first acquire takes epoch 1. Any later acquire, including by the same controller after a restart or `reset_claim`, finds epoch above 0, is a transfer, and needs `authorizer(previous_record, new_controller_id)` returning exactly `True`; anything else (False, None, a truthy non-True, an exception, a non-callable) is `transfer not authorized` and changes nothing. The authorizer is a contract only: plan 08-05 supplies the real one. The fixtures pass an always-true authorizer when a state root is re-claimed.
3. **Lock before authorizer.** A contender is refused as `contended` before its authorizer is even consulted; the authorizer only matters after the lock is won.
4. **What counts as holding.** `require_held` is true only for the process that acquired the claim: the held state records the pid, so a forked child that merely inherited the descriptor is refused (`not held`). It also re-reads the record every call (a deleted, corrupt or other-target record, or an epoch or controller that no longer matches, fails closed) and compares the held descriptor with the lock file on disk (a replaced file is `claim lost`).
5. **Where the claim is required.** Only for nomination-bound requests: the store admit (through the call argument) and the checkpoint (after its marker check, so a legacy job returns None with zero reads and a legacy `cmd_create` never imports the claim). The label queue and legacy jobs are unaffected (asserted).
6. **Defer versus refuse.** A missing claim at admit is a defer (`NominationDeferred`, no audit, no write, surfaced by `cmd_create` as `nomination store refused: nomination deferred: controller claim not held`). A Limits concurrency different from the configured concurrency is a refusal with no write and no audit record.
7. **Failure kinds** are exactly as declared: shared = claim lost, ownership record unreadable, genesis lost, state divergence, repository-safety signal; job-local = check failed, review failed, build blocked, action uncertain. Matching is exact and case-sensitive on strings. An unlisted kind (including non-strings) is `unclassified`, refused before anything is read or written. A job-local report must name one known active job; a shared report must not name a job.
8. **Pause reason (flagged).** The closed pause-reason set of plan 08-02 has no failure-scope reason, and `_nomination_authority.py` is not in this plan's file list, so I did not edit it. Both scopes pause each affected authority with the existing generic fail-closed reason `transition conflict` (constant `AUTHORITY_PAUSE_REASON`). The authority file therefore does not say why a job was paused; the real kind is in the shared pause record for shared failures, and the caller knows it for job-local ones. A dedicated reason would be a small change to the authority module (see open items).
9. **Shared pause.** The shared pause record (`controller/shared-pause.json`: version, kinds, first pause time, affected job ids) is written first, then every active nomination-bound job's authority is paused, so a crash part-way still fails closed. A second shared kind merges into the record and keeps the first time. While the record exists, `may_progress` is false for EVERY nomination-bound job (not only the listed ones); an unreadable or invalid record counts as paused and is replaced by a valid one on the next shared report. A job whose authority cannot be paused (unreadable, a transition pending) is listed as `unreachable`; `may_progress` is already false for it. When the controller directory itself is missing the jobs are still paused and the failure is then reported as an error. A shared report needs no claim (the claim may be what was lost).
10. **Active job.** The store helper treats an ADMITTED, job-bound record with no terminal time as an active nomination-bound job; each item carries the original marker (`job.json` still names the original nomination, plan 08-02 interpretation 10). A job the store has marked terminal is not paused.
11. **Resume.** `request_resume` always raises `recovery gate required` and reads and writes nothing. The only clearance will come from plan 08-07; no clearing function exists here.
12. **Fixtures.** `bound_job` and `CheckoutMixin.configure_gate` acquire a real claim (so every earlier test that reaches the checkpoint or `cmd_create` holds one). `bound_job` has no test case to register cleanup with, so it registers `unittest.addModuleCleanup(reset_claim)` and a later `ensure_claim` on a different root first resets the stale one; `configure_gate` registers `addCleanup(reset_claim)`. A test that needs the claim absent calls `reset_claim` first.

## Open items and limitations

- **NEW: cross-host and fence claims.** The claim is local same-host exclusion only. There is no cross-host guarantee (U-01 UNKNOWN), no fence of any external effect (DR-06 UNRESOLVED), no lease, heartbeat or takeover, and the epoch is not a fence token that any external system checks ("state revision or epoch alone is not a fence"). Two hosts sharing a copy of the state, a restored backup, a deleted or recreated state directory or a network filesystem without working `flock` can each believe they hold a claim. Complete HOST-02 stays unmet.
- **Pause reason.** Add dedicated reasons (for example `job failure`, `shared failure`, and the 08-03 open item `effect outcome unknown`) to `_nomination_authority.PAUSE_REASONS` in a plan that lists that file; until then every failure pause reads `transition conflict`.
- **Not wired.** Nothing in production calls `initialize`, `acquire` or `report_failure`, nothing feeds failures into `report_failure`, and no scheduler consults `may_progress`; the production executor never passes a nomination (P8-D1). The claim is enforced only where `cmd_create` and the checkpoint already run. The real transfer authorizer is plan 08-05; clearing a pause is plan 08-07; genesis loss detection is plan 08-06 (the failure kind `genesis lost` is only classified here).
- **State loss.** The claim directory sits beside the nomination store in the gitignored state tree (`factory/.local-state/controller/` in production). Deleting it removes the claim record; a new `initialize` would restart the epoch at 0. Plan 08-06's genesis detection is meant to catch that; it is not done here.
- **Pinning.** `_controller_claim.py` is imported by `job` (inside the nomination branch) and `_effect_checkpoint` at run time and is not pinned by any grant; this repeats the 08-01 to 08-03 item and is a maintainer decision before production use or Gate B (repeat in 08-OFFLINE-REPORT.md).
- **Checkpoint startup.** `_effect_checkpoint` now imports `_controller_claim` at module level, and the claim module imports the authority and store modules (lower ranks); the rank guard test passes.
- **Process exit.** A claim held by a test process is released at module cleanup or by `reset_claim`; a crash leaves the record at its last epoch, so the next acquire is a transfer that needs an authorizer.
- **Task 1 mutations not re-run on the final tree** (see Guard mutations).

## Evidence rows (offline, fixture-based; not proof of GitHub, Actions or multi-host behavior)

E-07 (controller exclusion, local same-host only), E-08 (concurrency part and failure isolation and shared pause) and E-19 (concurrency limit at, beyond and across a restart). Cross-host exclusivity is reported UNKNOWN (U-01) and is not claimed.

## Known Stubs

None. `fixture_claim_check` and `fixture_authorizer` are tests-only doubles with no production reference (the existing acceptance-source guard still passes).

## Threat Flags

None beyond the plan's threat model (T-08-15 to T-08-17, T-08-SC): T-08-15 mitigated by the claim, with contention, fork and damage-variant tests; T-08-16 by the closed classification and the unclassified refusal; T-08-17 by explicit initialization, `acquire` never creating, and the transfer authorizer. New local file surface: `controller/claim.json`, `controller/claim.lock`, `controller/shared-pause.json` (owner-only, no-follow reads, atomic writes). No network, model, sandbox, GitHub, Actions, merge or credential access occurred; no package was installed; `.factory-credentials.env` was not read; nothing was pushed.

## Correction added 2026-12-29 (remediation C, D1 and D2; the text above is left as written)

"Nothing in production calls `initialize`, `acquire` or `report_failure`" is true, but `_controller_claim` IS imported and called by production: `factory/bin/job` (`cmd_create`, nomination branch) passes `require_held` to the store, and `_effect_checkpoint`, `_effect_fence` and `_recovery_gate` (reached from `job` and `_nominated_runner.py`) import it. The calls that production makes return or refuse without the `nomination` marker; legacy inactivity is argued and tested, not proven. Also, the shared pause was not a barrier at admission when this plan completed; it became one in remediation C (item C1). See 08-REMEDIATION-A.md, 08-REMEDIATION-C.md and 08-OPEN-ITEMS.md.

## Self-Check: PASSED

Created files exist (factory/bin/_controller_claim.py, tests/test_controller_claim.py); commits 9a583e7 and 5c2c468 are ancestors of HEAD; `commits: 2` is measured from the ledger (`git rev-list --count 457ca9c..HEAD` at HEAD 5c2c468); the documentation commit that carries this file follows and is not counted.
