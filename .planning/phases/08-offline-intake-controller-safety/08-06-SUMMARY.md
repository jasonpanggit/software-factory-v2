---
phase: 08-offline-intake-controller-safety
plan: "06"
subsystem: intake
tags: [v0.3, host-02, state-genesis, genesis-loss, offline, fixture-only, gate-a, partial, blocked]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-04: controller claim, shared pause kind 'genesis lost'; 08-05: attempt registry; 08-01..08-05 fixtures and rank table"
provides:
  - "factory/bin/_state_genesis.py: explicit sole genesis create (exclusive, never replaces), verify, check_loss with an injected pause callable"
  - "_validation_state.new_run(genesis_id=None) and require_genesis; legacy run shape unchanged"
  - "Fixture ensure_genesis in the standard make_store setup (test setup only)"
affects: [08-07, 08-08]
actuals:
  tokens: 14000
  tasks: 1
  commits: 1
plan_head_before: a1276214497b09e0c3d37956457dda663ecda594
plan_head_after: 9a3968438203eaf0b9d179ed57d8fa25a50922fa
tech-stack:
  added: []
  patterns: ["Genesis is an explicit action: the only writer is create_genesis, an AST test proves no other factory/bin module references it, and a positive control shows the scan can fail", "The pause is an injected callable so the genesis module imports only _validation_state (rank 1)"]
key-files:
  created: [factory/bin/_state_genesis.py, tests/test_state_genesis.py]
  modified: [factory/bin/_validation_state.py, tests/nomination_fixtures.py]
key-decisions:
  - "Absent and corrupt genesis are both refused and paused on; an absent record cannot tell 'never created' from 'deleted'. Plan 08-06 task 2's consistency check is where surviving families would tell them apart."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: partial
---

# Phase 8 Plan 06: State Genesis, Loss Detection and Divergence Summary (PARTIAL: Task 1 done, Task 2 BLOCKED)

**This plan is NOT complete.** Task 1 (explicit sole genesis, loss detection, no automatic creation path) is committed and green. Task 2 (genesis header on every family, divergence pause) was NOT started because the plan needs a file its `files_modified` list does not name (see Blocker). Nothing in this file claims AC-312 divergence coverage. State updates were not made (STATE.md, ROADMAP.md, REQUIREMENTS.md untouched; `requirements-completed` empty; HOST-02 stays unmet). No Gate B was granted or used; nothing was pushed.

**Scope stated honestly:** genesis here is LOCAL-FILE only. Genesis agreement across hosts, divergence between hosts and a shared canonical state source are not provable offline and stay UNKNOWN (U-04; also U-01 to U-05). The in-checkout `factory/.local-state/` tree is lost by `git clean -fdx`; Task 1 DETECTS that as genesis loss and pauses on it, and does NOT recover from it (P8-D3: no way to recreate or abandon is built).

## Blocker (STOP, per the instruction to report a files-list conflict instead of editing)

Plan 08-06 must_have truth 3 and Task 2 require "a genesis id header ... carried by every local record family (claim, nomination store header, authority records, attempt registry)". The attempt registry is `AttemptRegistry` in `factory/bin/_effect_fence.py` (08-05), whose file shape is closed by `REGISTRY_KEYS = {version, counter, identities}` and validated strictly (`_effect_fence.py:316-327`). Carrying an id there needs an edit to `_effect_fence.py`. Neither the plan's `files_modified` nor Task 2's `<files>` names `_effect_fence.py` (it appears in the plan only inside a test command). I did not edit it. Options for the maintainer (not chosen by me):

1. Amend the plan's files list to add `factory/bin/_effect_fence.py` (and its tests if a test file there must change).
2. Narrow the plan to three families (store, authority, claim) and report the attempt registry as not covered.
3. Make the header a separate file stamped by the genesis module into each family directory (no change to any record shape and no edit to `_effect_fence.py`); this reinterprets "carries a header" and needs maintainer approval.

Related, verified while reading (not yet acted on): the three record shapes are strict key sets (`FULL_KEYS`/`TOMBSTONE_KEYS` in the store, `STATE_KEYS` in the authority, `RECORD_KEYS` in the claim), and the nomination store has no header file at all today (only `audit.json`, whose key set is also strict). The 08-02 hazard is real in the code: `NominationAuthority._initialise` re-creates a missing authority file from the marker unless a RESUME entry is attached (`_nomination_authority.py`, `_initialise`), losing a pause and the effect ledger. Detecting that is the Task 2 consistency work and is still open.

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify: `unittest -v test_state_genesis` | `Ran 3 tests in 0.194s` / `OK` | 0 (whole command, count exactly 3) |
| Full discovery after Task 1 | `Ran 745 tests in 191.161s` / `OK` | 0 |

**Before / after `Ran N`:** before `Ran 742 tests` (08-05 baseline, 08-05-SUMMARY.md); after `Ran 745 tests`; 745 = 742 + 3. Task 2's verify (6 tests, 87 new, full count baseline + 87) was NOT run: Task 2 did not start.

## Scenario-to-test mapping (3 owned scenarios; 2 covered)

| Scenario | Test | Status |
|---|---|---|
| State genesis | `test_state_genesis.test_scenario_state_genesis` | covered (exclusive create; identical and competing creates refused; 8 racing creators, one winner; random default id; verify never creates; invalid arguments create nothing) |
| Genesis loss | `test_scenario_genesis_loss` | covered (9 damage variants incl. deleted record, deleted directory, corrupt, wrong digest, extra key, readable by others, symlink, other target; whole state tree removed as `git clean -fdx` would; nothing recreated or repaired; whole-state-tree digest unchanged; pause through the real shared failure report pauses the active job's authority) |
| State divergence | (Task 2) | NOT DONE (blocked) |
| (non-scenario) | `test_genesis_create_has_no_automatic_caller` | covered (AST scan of every factory/bin module incl. `job`; six positive controls) |

## Guard mutations (final code of Task 1, throwaway copy under /tmp, edited with the edit tool; copy removed; nothing in the tree mutated)

- **M1, verify recreates a missing record:** `test_scenario_genesis_loss` failed (subtests: record deleted, genesis directory deleted, whole state tree gone, shared-failure pause, pause failure); `test_scenario_state_genesis` failed (verify never creates); the no-caller test also failed (the mutation adds a `create_genesis` call inside the module). `FAILED (failures=7)`.
- **M2, create accepts identical content a second time:** `test_scenario_state_genesis` failed (subtest "a second create with IDENTICAL content is refused"). `FAILED (failures=1)`.
- **M3, another module (`_controller_claim`) calls create:** `test_genesis_create_has_no_automatic_caller` failed. `FAILED (failures=1)`.
- Task 2 mutations (consistency check picking the newest family; dropping the nomination-bound genesis requirement) NOT run: Task 2 not started.

## Deviations from Plan

1. **Task 2 not started (blocker above).** Task 1 is complete as written; the plan's Task 1 files list was respected exactly (`_state_genesis.py`, `_validation_state.py`, `tests/nomination_fixtures.py`, `tests/test_state_genesis.py`).
2. **[Rule 2] Fixture initialization of genesis happens in Task 1.** The plan lists the fixtures file in Task 1 and says the standard store setup performs genesis initialization. `make_store` now calls `ensure_genesis` (an idempotent test helper that leaves an existing record alone) with an opt-out `genesis=False`. Nothing in production consumes genesis yet, so earlier modules are unaffected: the full suite passed (745). A test that wants genesis lost must not rebuild the store through `make_store` afterwards (it would re-initialize in the fixture only).
3. **[Rule 2] Extra surface beyond the plan wording:** fixed categories (`already exists`, `absent`, `unreadable`, `target mismatch`, `invalid argument`, `pause failed`), a record digest, an `id_source` argument for tests, and `check_loss` raising `pause failed` rather than swallowing a failing pause.
4. **SUMMARY layout and state updates.** Frontmatter first. `gsd_run` is not used in this environment as in 08-01 to 08-05; this documentation commit carries only this file.
5. **Bash use.** Bash wrote no repository file. It created the per-plan commit ledger in the git directory, a throwaway mutation copy under /tmp (removed) and one test log `/tmp/gsd0806-full1.log` (test output only).

## Interpretations (for maintainer confirmation)

1. **Where the record lives:** `<state root>/genesis/genesis.json`, owner-only, beside `nominations/`, `authority/`, `controller/` and `fence/`.
2. **What genesis names:** a random 32-hex id, the target repository id and name, the creation time and a sha256 digest of those fields. The digest detects accidental damage only; it is not an authentication of the writer.
3. **`check_loss` calls the injected `pause` once with the shared kind `genesis lost`** (a test pins the string equal to a member of `_controller_claim.SHARED_KINDS`). A real caller would hand in a function that calls `_controller_claim.report_failure`; the test does exactly that. Nothing in production calls `check_loss`.
4. **Absent is paused on, not distinguished from never-created.** A fresh checkout with no nomination-bound work therefore also reports absent; pausing zero jobs is harmless, but no code decides "this is a legitimate first start". Creating genesis is the explicit act.
5. **Run-level id** is added to a run dict only when `new_run(genesis_id=...)` supplies it; a run without it is byte-identical in shape to HEAD. Whether any run reader digest-binds extra top-level keys was not exercised beyond the unchanged full suite (Task 2's `test_run_level_genesis_optional_keyword` is where that is tested).

## Open items and limitations

- **Task 2 outstanding:** genesis header on store, authority, claim and (blocked) attempt registry; `check_consistency` with injected family readers; the divergence scenario; the nomination-bound-without-genesis refusal; `test_run_level_genesis_optional_keyword`; `test_legacy_run_shape_and_retired_pins_unchanged`; the 87-test and full-suite gate.
- **The 08-02 hazard is NOT detected yet** (a deleted authority file for a job that never had a transition is still re-created from the marker as revision 1, unpaused, empty ledger). Genesis loss detection here catches deletion of the genesis record, including a whole-tree `git clean`, but it does not catch deletion of a single authority file while genesis survives; that is Task 2's divergence work.
- **No recovery:** a lost genesis stays lost; Phase 8 builds no recreate or abandon path (P8-D3).
- **Pinning:** `_state_genesis.py` is imported by nothing in production and is not pinned by any grant; a maintainer decision before production use or Gate B (repeat in 08-OFFLINE-REPORT.md).
- **Unknown by design:** cross-host genesis agreement, divergence between hosts and a shared canonical state source (U-04, U-01 to U-05).

## Evidence rows (offline, fixture-based; not proof of multi-host behavior)

Part of E-12: explicit genesis, loss detection, no automatic creation path. The divergence part of E-12 is NOT produced.

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model. T-08-21 and T-08-22 partially mitigated (sole explicit genesis with AST-checked no-caller guard; loss of the state tree detected and paused on); T-08-23 (genesis mandatory for nomination-bound requests) is NOT yet mitigated (Task 2). New local file surface: `genesis/genesis.json` (owner-only, no-follow reads, exclusive create). No network, model, sandbox, GitHub, Actions, merge or credential access occurred; no package was installed; `.factory-credentials.env` was not read; nothing was pushed.

## Self-Check: PASSED (for Task 1 only)

Created files exist (factory/bin/_state_genesis.py, tests/test_state_genesis.py); commit 9a39684 is an ancestor of HEAD; `commits: 1` is measured from the ledger (`git rev-list --count a127621..HEAD` at HEAD 9a39684); the documentation commit that carries this file follows and is not counted.
