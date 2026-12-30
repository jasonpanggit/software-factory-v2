---
phase: 08-offline-intake-controller-safety
plan: "06"
subsystem: intake
tags: [v0.3, host-02, state-genesis, genesis-loss, state-divergence, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-04: controller claim, shared pause kinds 'genesis lost' and 'state divergence'; 08-05: attempt registry; 08-01..08-05 fixtures and rank table"
provides:
  - "factory/bin/_state_genesis.py: explicit sole genesis create (exclusive, never replaces), verify, check_loss, and check_consistency (injected read-only family readers, one injected pause call, writes nothing)"
  - "Optional genesis id header on every record family: store header.json, authority records, claim record, attempt registry file; each family module also exposes a read-only genesis_reading"
  - "NominationStore(genesis_check=...) refuses nomination-bound writes (admit, admit_resume, check_resume, record_resume) when the genesis is absent or unreadable or the store header differs; no genesis or header is ever created by an admission path"
  - "_validation_state.new_run(genesis_id=None) and require_genesis (Task 1); legacy run shape and retired pins unchanged"
  - "Fixture make_store and ensure_claim initialize and stamp genesis (test setup only)"
affects: [08-07, 08-08]
actuals:
  tokens: 17600
  tasks: 2
  commits: 4
plan_head_before: a1276214497b09e0c3d37956457dda663ecda594
plan_head_after: c5e42a2085b075791b744a4f595049e047bc4c30
tech-stack:
  added: []
  patterns:
    - "Strict-equality header rule: a record's genesis header must equal the expected id, where 'no header' equals 'no expected id'. A headerless record beside a genesis, or a headered record with no expectation, is refused, never silently accepted"
    - "The consistency check receives family readers as arguments, so the rank-1 genesis module imports none of the store, authority, claim or fence"
    - "Optional record keys are additive: STATE_KEYS, RECORD_KEYS and REGISTRY_KEYS are unchanged; the new *_OPTIONAL_KEYS sets admit exactly one extra key, genesis_id"
key-files:
  created: [factory/bin/_state_genesis.py, tests/test_state_genesis.py]
  modified: [factory/bin/_validation_state.py, factory/bin/_nomination_store.py, factory/bin/_nomination_authority.py, factory/bin/_controller_claim.py, factory/bin/_effect_fence.py, tests/nomination_fixtures.py, tests/test_effect_fence.py]
key-decisions:
  - "Absent and corrupt genesis are both refused and paused on; an absent record cannot tell 'never created' from 'deleted'. The consistency check tells them apart only through surviving families that reference the lost one."
  - "The nomination store has no header today, so it gets one small separate file (header.json) rather than a key in its strict record or audit shapes; entries ignore it."
  - "Per-job references are deliberately limited to records that normal operation never removes (attempt registry to authority). A nomination tombstone is pruned by design, so the store is not a per-job target; only a missing store family is divergence."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 06: State Genesis, Loss Detection and Divergence Summary

**Both tasks are complete and committed.** AC-312 and DR-09 are covered offline for the LOCAL single-checkout slice: one explicit sole genesis record, loss detection, and a genesis id header carried by every local record family, with a consistency check that pauses the affected jobs and touches nothing. No Gate B was granted or used; nothing was pushed, no model, sandbox, GitHub, Actions, merge, network or credential access occurred, and no package was installed.

**Scope stated honestly.** Genesis here is LOCAL-FILE only. Genesis agreement across hosts, divergence between hosts and a shared canonical state source are not provable offline and stay UNKNOWN (U-04; also U-01 to U-05). Complete HOST-02 stays unmet in v0.3; `requirements-completed` is empty and REQUIREMENTS.md was not touched. The in-checkout `factory/.local-state/` tree is lost by `git clean -fdx`: this plan DETECTS that (genesis absent, and a family that survives while another is gone) and pauses on it. It does not recover from it (P8-D3: nothing here recreates or abandons).

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify: `unittest -v test_state_genesis` | `Ran 3 tests in 0.194s` / `OK` (count exactly 3) | 0 |
| Full discovery after Task 1 | `Ran 745 tests in 191.161s` / `OK` | 0 |
| Task 2 verify command 1: `unittest -v test_state_genesis` | `Ran 6 tests in 0.632s` / `OK` (count exactly 6) | 0 |
| Task 2 verify command 2, part 1: the ten Phase 8 modules | `Ran 87 tests in 13.261s` / `OK` | 0 |
| Task 2 verify command 2, part 2: full discovery | `Ran 748 tests in 186.078s` / `OK` | 0 |

Command 2 as a whole exited 0 with baseline `B=661` (08-01-SUMMARY), new tests `a=87` and full `f=748 = 661 + 87`.

**Before / after `Ran N` (full suite):** before this plan `Ran 742 tests` (08-05); after Task 1 `Ran 745`; after Task 2 `Ran 748`; the baseline reference given for this resume was 745. 748 = 745 + 3 (the three Task 2 tests); no existing test was added, removed, skipped or loosened.

## Scenario-to-test mapping (3 owned scenarios, all covered)

| Scenario | Test | What it proves |
|---|---|---|
| State genesis | `test_scenario_state_genesis` | exclusive create; identical and competing creates refused; 8 racing creators, one winner; random id; verify never creates; invalid arguments create nothing |
| Genesis loss | `test_scenario_genesis_loss` | 9 damage variants, whole state tree removed as `git clean -fdx` would, nothing recreated or repaired, tree digest unchanged, real shared-failure pause |
| State divergence | `test_scenario_state_divergence` | every family carries the id (healthy case); 15 damage cases each pause exactly once with the shared kind `state divergence` and the exact affected jobs, and the tree digest and path listing are identical afterwards (none selected, none overwritten, none deleted, none created), including a lost tombstone store while authority records exist; a mismatching authority record is never used and its job cannot progress; an unreadable reader; a lost genesis; the real shared failure report; the 08-02 hazard (below); attempt-registry strict equality; stamp rules |
| (non-scenario) | `test_genesis_create_has_no_automatic_caller` | AST scan of every factory/bin module, six positive controls |
| (non-scenario) | `test_run_level_genesis_optional_keyword` | run key recorded only when supplied, invalid ids refused, run reader round-trips both shapes (leniency proven), `require_genesis` verifies, action dict key set unchanged |
| (non-scenario) | `test_legacy_run_shape_and_retired_pins_unchanged` | HEAD run key set; retired job and issue pins behave identically with and without a genesis; a nomination-bound request with no genesis (and with a mismatched store header) is refused and nothing is written, audited or created; a legacy store without the check admits as before |

## The known 08-02 hazard: does Task 2 now detect it?

The hazard: deleting the authority file of a job that never had a transition makes `NominationAuthority._initialise` re-create it from the marker (revision 1, unpaused, empty ledger), losing a pause and the effect ledger.

**Answer: detected in part, not in full, and only before anything loads the authority again.** A test proves each of the three facts:

1. **Detected** when another record still references the job and genesis survives: deleting `a-<job>.json` while the job's attempt registry exists gives the finding `missing job record` for exactly that job, one pause with `state divergence`, and the check re-creates nothing (the file stays absent). The attempt registry reference is the tested one; observation and quarantine files are also read as reference-only records by the registry reader, but no test deletes an authority file while only those exist. Deleting the whole authority directory while attempt registries exist gives `missing family`.
2. **Not detected** when nothing else references the job: a job with no attempt registry, observation or quarantine file whose authority file is deleted looks consistent (`ok: True`). The store still names the job, but a nomination record can be legitimately pruned, so the store is not used as a per-job reference. This is a real, remaining limit, asserted in the test as current behavior.
3. **Not detected late:** once any `load` has re-created the authority record from the marker, the registry no longer looks orphaned and the check passes. The check must run before any authority load. Nothing in Phase 8 wires that ordering into production (there is no production nomination path, P8-D1); a maintainer decision before use.

The lost pause and lost ledger of such a job are therefore NOT recovered by this plan; they are only flagged when something else still references the job.

## Guard mutations (FINAL code, throwaway copies under /tmp edited with the edit tool; all removed; nothing in the tree was mutated)

Task 2 mutations:

- **M1, check_consistency adopts the genesis id into the disagreeing claim and store header (overwrites):** `test_scenario_state_divergence` failed (subtests: claim carries another genesis, claim lost its header, claim record corrupt, store header names another genesis, real shared failure report). `FAILED (failures=4, errors=1)`.
- **M2, store `_require_genesis` returns at once (no genesis requirement for nomination-bound requests):** `test_legacy_run_shape_and_retired_pins_unchanged` failed (subtests: no genesis record refused; header mismatch refused). `FAILED (failures=2)`.
- **M3, authority accepts any header:** `test_scenario_state_divergence` failed (a mismatching authority record is never used). `FAILED (failures=1)`.
- **M4, attempt registry accepts any header:** failed (registry strict-equality subtests). `FAILED (failures=3)`.
- **M5, no per-job references:** failed (the 08-02 hazard case and its dedicated subtest). `FAILED (failures=2)`.
- **M6, no family references:** failed (claim directory lost, tombstone store lost while authority records exist, authority directory lost). `FAILED (failures=3)`.

Task 1 mutations re-run on the final code:

- **M7, verify recreates a missing record:** loss, divergence-legacy and no-caller tests failed (many subtests). Failed.
- **M8, create accepts identical content a second time:** `test_scenario_state_genesis` failed (a second create with IDENTICAL content is refused). `FAILED (failures=1)`.
- **M9, another module (`_controller_claim`) references create_genesis:** `test_genesis_create_has_no_automatic_caller` failed. `FAILED (failures=1)`.

Each mutated copy was produced from the final tree and then edited; the plan's two named Task 2 mutations map to M1 (overwrite on divergence) and M2 (drop the nomination-bound genesis requirement).

## Deviations from Plan

1. **Files-list amendment: `factory/bin/_effect_fence.py` and `tests/test_effect_fence.py` (For maintainer confirmation).** The plan's truth requires the attempt registry to carry the genesis id, but the registry file shape is closed in `_effect_fence.py` (`REGISTRY_KEYS`, validated strictly), and neither file was in `files_modified` or Task 2's `<files>`. The previous executor stopped and reported it; a docs commit (692a421) amended the plan to add both. This execution used exactly that amendment. Please confirm the amendment is what you intend.
2. **[Rule 1/2] One 08-05 test edited, in `tests/test_effect_fence.py`** (subtest "no key was added to any digest-bound dict, the authority record or the marker"). It asserted the exact authority-record key set. The fixture store is now genesis-stamped, so the record carries exactly one more key. The assertion stays an exact-set equality (the old set plus `genesis_id`) and gains a check that the value equals the store header. No assertion was loosened or removed. This is the only edit to that file.
3. **One Task 1 test edit, in `tests/test_state_genesis.py`** (`test_scenario_genesis_loss`, public-surface subtest): it pinned the exact public callables to `create_genesis, verify, check_loss, GenesisError`. The plan requires a new public `check_consistency`, so the exact list now includes it. Still an exact equality, subtest title reworded.
4. **Task 2 made no edit to `_validation_state.py`** (Task 1 did); `test_run_level_genesis_optional_keyword` confirms the run reader is lenient about the extra key.
5. **Beyond the plan wording:** a store `stamp_genesis`/`genesis_id`/`genesis_reading`, `genesis_check` construction argument, an optional `genesis_id` argument on `_controller_claim.initialize`, a `genesis_id` argument on `AttemptRegistry`, and `genesis_reading` on each family. These are what makes the header carry and the injected readers possible; the module count and the rank table are unchanged (genesis still imports only `_validation_state`).
6. **SUMMARY file replaced by removing the partial file with `rm` and creating the new one** (the create tool refuses an existing path). Bash wrote no file content. Bash also copied the tree into /tmp for mutations (removed) and printed test output only.
7. **State updates:** `gsd_run` is not available in this environment, as in 08-01 to 08-05, so STATE.md, ROADMAP.md and REQUIREMENTS.md were NOT updated; this documentation commit carries only this file. `commits: 4` is the measured `git rev-list --count` from the plan ledger: two `feat` commits (9a39684, c5e42a2), the partial-summary docs commit (3fe9dbf) and the plan-amendment docs commit (692a421). This SUMMARY's own commit follows and is not counted. `actuals.tokens` is chars/4 over the added lines of the realized code and test diff (70,564 chars).

## Interpretations (for maintainer confirmation)

1. **Header carriage:** the store gets a separate `header.json` (entries ignore it); authority, claim and registry carry an optional `genesis_id` key. Observation and quarantine files have closed shapes and carry no header; they are counted only as references.
2. **Strict equality, both directions:** `None` equals `None`; a record with a header beside no expectation, a headerless record beside a genesis and a different id are all refused or reported. The authority checks this on every read (`authority mismatch`, so `may_progress` is false); the registry checks it on every read (`registry unreadable`); the claim and store headers are compared by the consistency check.
3. **Explicit stamping:** `stamp_genesis` is the only writer of the store header, called only by test setup in Phase 8. No admission path stamps or creates anything, so a store that lost its header stays headerless and is reported.
4. **Genesis mandatory only where the store is built with `genesis_check`.** The default is the legacy behavior, so every earlier test is unchanged. Nothing in production builds a nomination store (P8-D1), so the requirement is not wired into any production caller; T-08-23 is mitigated in the store but wiring it is a maintainer decision before production use or Gate B.
5. **`pause(kind, jobs)`:** `check_consistency` hands one call the shared kind and the sorted affected jobs (every known job when the finding names no job, such as a claim or store mismatch). A real caller passes `_controller_claim.report_failure`, which pauses every active job anyway; the real-pause subtest does exactly that.

## Open items and limitations

- The two undetected shapes of the 08-02 hazard above, and that the consistency check must run before any authority load; neither is wired into production.
- No recovery: a lost genesis stays lost; Phase 8 builds no recreate or abandon path (P8-D3).
- **Pinning:** `_state_genesis.py` and the family `genesis_reading` functions are imported by nothing in production and are not pinned by any grant; a maintainer decision before production use or Gate B.
- Unknown by design: cross-host genesis agreement, divergence between hosts and a shared canonical state source (U-04, U-01 to U-05).

## Evidence rows (offline, fixture-based; not proof of multi-host behavior)

E-12 is now produced for the local slice: explicit genesis, loss detection, no automatic creation path, and divergence pause with byte-identical files.

## Known Stubs

None.

## Threat Flags

T-08-21 (silent recreation or overwrite): mitigated, sole explicit genesis plus AST no-caller guard with controls, pause on loss or mismatch, tree digest and path listing unchanged after divergence. T-08-22 (git clean): detected and paused on; no recovery built, flagged above. T-08-23 (genesis mandatory bypass): mitigated in the store when built with the check; not wired into any production caller (see Interpretations 4). T-08-SC: no package installed. New local file surface: `nominations/header.json` (owner-only, exclusive create) and an optional key in three existing record families; no network, model, sandbox, GitHub, Actions, merge or credential access; `.factory-credentials.env` was not read; nothing was pushed.

## Correction added 2026-12-29 (remediation C, D2; the text above is left as written)

`_state_genesis.py` and `_retry_budget.py` are in fact imported by nothing in production, as stated. The related statement that nothing in production builds a nomination store with a genesis check stays true. The broader reading that the Phase 8 modules are not reached by production is false for the claim, checkpoint, fence and recovery-gate modules (see 08-REMEDIATION-C.md, D2). The genesis check is still not run by every authority mutator (open item in 08-OPEN-ITEMS.md).

## Self-Check: PASSED

Files exist: factory/bin/_state_genesis.py, tests/test_state_genesis.py and every modified file; commits 9a39684 and c5e42a2 are ancestors of HEAD; the test counts above are the actual runner lines; `commits: 4` and the two heads are measured from the ledger (`git rev-list --count a127621..HEAD` at HEAD c5e42a2, before this commit).
