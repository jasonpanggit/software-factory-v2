---
phase: 08-offline-intake-controller-safety
plan: "08"
subsystem: intake
tags: [v0.3, intake-01, host-02, queue, wake-up, resume-bypass, report, regression, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-01..08-07: nomination store, provenance, authority, checkpoint, claim, fence, genesis, recovery gate, retry budget, fixtures and the module rank table"
provides:
  - "factory/bin/_nomination_queue.py: claim-gated wake_up, bounded oldest-first pass with an INJECTED admitter, arrival classification (RESUME bypasses the queue)"
  - "Store: queued(), promote_queued (pass-token gated), mark_invalid, audit_long_wait, pass-nonce context; job nomination gate accepts a pass token only through promote_queued"
  - "tests/phase8_report.py: per-scenario PASS/FAIL/SKIP/UNKNOWN report generator with mechanical honesty labels"
  - "08-OFFLINE-REPORT.md: the Phase 8 offline report for reviewers"
affects: []
actuals:
  tokens: 27500
  tasks: 2
  commits: 2
plan_head_before: 58ebee8455a1b5a2a5ad6402caa0612adff1cbfe
plan_head_after: b3b1d63250a03dad165074d5f16c7e2477a7f4a0
tech-stack:
  added: []
  patterns: ["The pass token rides on the Nomination object (a PassNomination subclass); the store accepts it only against a nonce the queue registers for the duration of one pass, in the module that persists across job re-execution", "The pass never holds the creation lock while the admitter runs (cmd_create takes it itself); it takes it only to mark a record INVALID", "The report generator is a script, not a test; labels are constants appended in one place so no line can print without them"]
key-files:
  created: [factory/bin/_nomination_queue.py, tests/test_nomination_queue.py, tests/test_phase8_scenarios.py, tests/phase8_report.py, tests/test_phase8_report.py, .planning/phases/08-offline-intake-controller-safety/08-OFFLINE-REPORT.md]
  modified: [factory/bin/_nomination_store.py, factory/bin/job, tests/nomination_fixtures.py]
key-decisions:
  - "A QUEUED record is promoted only by the claim-holder pass; an undecidable re-validation leaves it queued and stops the pass; a failed one becomes INVALID and consumed."
  - "A scenario with no test, or a mapped test with no result, is UNKNOWN; a skipped part makes the scenario SKIP, never PASS."
  - "E-14 is fixed at NOT PRODUCED (UNKNOWN) in the generator regardless of test results (P8-D3)."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 08: Durable Queued Nominations, Per-Scenario Report and the Exact-Count Regression Summary

**Phase 8 delivers the nomination CONTRACT against fakes. It is NOT a usable production nomination path:** no production admitter exists (the pass receives its admitter by injection and the only one is a test fixture), the production executor never passes a nomination, and a production comment-to-acceptance mapping is a separate future maintainer decision (P8-D1). **Every resume line carries: contract only (fake executor); real cmd_publish re-entry not changed** (P8-D2). **E-14 is NOT PRODUCED (UNKNOWN)**: the retry budget is unwired and no abandon exists (P8-D3). **INTAKE-01 and HOST-02 stay Pending (unmet) in v0.3**: only the local slice is evidenced on offline fixtures. U-01 to U-12 stay UNKNOWN, P-08 stays open, there is no cross-host guarantee and the DR-06 positive fence stays UNRESOLVED. No Gate B was granted, used or implied; nothing was pushed; no model, sandbox, GitHub, Actions, merge, network or credential access occurred.

## Flag at the top: the state directory is inside the checkout

Durable state lives under `factory/.local-state/` (gitignored, in the checkout). `git clean -fdx`, deleting the checkout or restoring a backup removes replay protection and pauses. Plan 08-06 detects the loss of genesis (and of a whole family while another survives) and pauses; it does not recover (P8-D3). The recovery and retry counter files carry no genesis header and are not covered by that check. The maintainer should decide the location before any production use. Full detail in 08-OFFLINE-REPORT.md.

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify: `unittest -v test_nomination_queue` | `Ran 7 tests in 5.756s` / `OK` (count exactly 7) | 0 (earlier runs failed while I was developing it, see Deviations) |
| Earlier Phase 8 modules plus the queue, before Task 2 | `Ran 113 tests in 19.774s` / `OK` (106 + 7) | 0 |
| Task 2 verify 1: `unittest -v test_phase8_scenarios test_phase8_report` | `Ran 10 tests in 0.333s` / `OK` (count exactly 10) | 0 (first run: 2 failures from a parser bug, see Deviations) |
| Task 2 verify 2: `phase8_report.py --scenarios` | `Scenario totals: PASS 71, FAIL 0, SKIP 0, UNKNOWN 0` / `RESULT: every scenario PASS` | 0 |
| Task 2 verify 3, new Phase 8 tests | `Ran 123 tests in 20.346s` / `OK` | 0 |
| Task 2 verify 3, full discovery | `Ran 784 tests in 187.961s` / `OK` | 0 (whole command exit 0) |
| Generator `--scenarios --full` (the report's source) | `Ran 784 tests in 186.957s` / `OK`, `RESULT: every scenario PASS; full suite OK` | 0 |

**Before / after `Ran N` (full suite):** before this plan `Ran 767 tests` (08-07-SUMMARY.md); after `Ran 784 tests`. 784 = 767 + 17 = baseline 661 + 123 new tests (the gate's equality `f = B + a` with `B=661`, `a=123`). The legacy-unchanged gate (`git diff --quiet $BASELINE_COMMIT -- <every baseline test file>`) exited 0 inside command 3, and the generator printed `legacy test files byte-identical: True`.

## Accomplishments

- **Task 1 (commit ab2f2fd), T309:**
  - `_nomination_queue.py`: `wake_up` checks the real `require_held` first (no claim returns the fixed `NO_CLAIM` result having read and written nothing); the pass reads at most `pass_size` QUEUED records oldest first (durable sequence, then comment id), stops at the scan deadline, re-validates each (fresh re-fetch compared with the recorded nomination via the authority's comparison, never edited, author still eligible), admits through the injected admitter, stops at the first capacity refusal, and marks failed ones INVALID. `receive` classifies an arrival as RESUME (paused job: routed to the injected resume, never into the queue, no capacity request), NEW or REJECTED.
  - Store: `queued`, `promote_queued` (pass token plus claim, genesis and creation-lock checks, no window check, `QUEUED` back on a capacity refusal and the record untouched), `mark_invalid`, `audit_long_wait` (new fixed category `long wait`, key only), and the pass-nonce context. `job`: the nomination gate passes a nomination carrying a pass token to `promote_queued` and everything else to `admit` (a 7-line change; no module state on `job`).
  - Tests: `tests/test_nomination_queue.py` with exactly 7 tests; fixtures gained `FixtureAdmitter` and `finish_job`.
- **Task 2 (commit b3b1d63), T310:** `tests/phase8_report.py` (script), `tests/test_phase8_scenarios.py` (5), `tests/test_phase8_report.py` (5), and `08-OFFLINE-REPORT.md` built from the generator's real output.

## Scenario-to-test mapping (the 7 owned scenarios)

All in `tests/test_nomination_queue.py`. Resume lines: contract only (fake executor); real cmd_publish re-entry not changed.

| Scenario | Test |
|---|---|
| Wake-up-only reconciliation | `QueueStoreTests.test_scenario_wake_up_only_reconciliation` (no-claim wake-up with a state-tree hash and zero reads, zero dispatch, with a positive control; a duplicated and a lost wake-up; pass bound at, beyond and across a restart; scan deadline at steps 10, 20, 29 and 30; no authority-conferring parameter; direct, forged and in-pass forged promotion refused; only the store and the queue touch the pass nonce) |
| Queued nomination end to end | `QueueCheckoutTests.test_scenario_queued_nomination_end_to_end` (real `cmd_create` in a temporary checkout through the fixture admitter: queued at capacity, left unconsumed at capacity, admitted exactly once after the earlier job is terminal through `promote_queued` and never `admit`, then the shared checkpoint's edit and permission checks and one fake launch) |
| Queue ordering and fairness | `QueueCheckoutTests.test_scenario_queue_ordering_and_fairness` (oldest first; pass stops at the first capacity refusal and never reads the newer one; second stays queued and unchanged until the first is terminal; equal sequence orders by comment id) |
| Resume nomination at the concurrency limit | `QueueStoreTests.test_scenario_resume_nomination_at_the_concurrency_limit` (RESUME at arrival, zero `admit`, zero queue access, the older queued record byte-equal; admitted by the next pass once the job is terminal) |
| Queued nomination expiry | `QueueStoreTests.test_scenario_queued_nomination_expiry` (window at 900 accepted and 901 refused at receipt; long-wait audit at 599 none, at 600 one, once; admitted after 9000 fixture seconds; INVALID stays consumed and only a fresh comment works) |
| Wake-up for invalid nomination | `QueueStoreTests.test_scenario_wake_up_for_invalid_nomination` (edited, deleted, ineligible become INVALID with no job and no effect; undecidable cases stay queued and stop the pass) |
| (non-scenario) | `QueueStoreTests.test_ceiling_full_of_queued_drains_after_terminal` |

## Guard mutations (throwaway copies under /tmp edited with the edit tool; nothing in the tree mutated; copies removed)

Task 1, on the final Task 1 code (no later change to factory/ was made, and the full suite passed afterwards):

- **Wake-up runs a pass without checking the claim:** `test_scenario_wake_up_only_reconciliation` failed (`PassResult(ran=True, ..., read=2, admitted=(...))` instead of `NO_CLAIM`).
- **Skip past a capacity refusal to a newer nomination:** `test_scenario_queue_ordering_and_fairness` failed in both subtests (`(None, 2, ())` instead of `('capacity', 1, ())`).
- **Resume arrival routed into the queue / new-work path:** my first form (an always-false condition) made `receive` raise the unrelated "job state is not one of the three answers" error, so the test errored for an incidental reason; I discarded it and used a sharper form (a paused arrival goes to the admit path), which failed `test_scenario_resume_nomination_at_the_concurrency_limit` in three subtests (`'NEW' != 'RESUME'`, the admit path was taken, the active-job count).
- **Extra (mine): the store accepts any pass token:** `test_scenario_wake_up_only_reconciliation` failed in the no-token and the forged-token subtests (the queued record became `admitted-unpublished`).

Task 2, on the final code:

- **A scenario test renamed so its slug no longer matches** (`test_scenario_stale_revisionz`): `test_every_spec_scenario_has_a_test` failed (`['Stale revisions'] != []`); the generator printed `51. Stale revisions | UNKNOWN | ... tests: (none)`, `Scenario totals: PASS 70, ..., UNKNOWN 1`, E-09 `NOT PRODUCED`, and exited 1.
- **Skipped counted as PASS in the aggregation:** four subtests of `test_report_status_aggregation` failed (`'PASS' != 'SKIP'`). On the final code the same inputs print SKIP.
- **Resume label removed** (first `ROW_LABELS` without E-06, E-20 and E-21, then `RESUME_LABEL = ""`): `test_report_resume_label_on_resume_scenarios_and_E06_E21` failed in all three outcome subtests (and the repeated-statements subtest in the second form).
- Command 3's legacy-unchanged and equality gates are true when no work has been done; their mutation is recorded once in 08-01-SUMMARY.md and was not re-run.

## Deviations from Plan

1. **[Rule 1, my own bug, found by the new guard] The generator's table parser read the `|---|---|` separator row as a scenario name.** `test_every_spec_scenario_has_a_test` and `test_report_parser_control` failed on the first Task 2 run (`'---|---'`). I fixed the generator (separator rows are skipped); no check was loosened. The control subtest with a synthetic table now passes.
2. **[Rule 1, my own bugs in the first Task 1 runs]** The checkout tests first failed because (a) the fixture admitter caught only `PreDispatchRefused` while the real runner raises another `ValidationError` for a blocked create (now it swallows a `ValidationError` only when `cmd_create` returned a disposition, and re-raises anything else); (b) `finish_job` wrote a terminal stage the real lifecycle validator rejects (it now writes the only accepted terminal shape); (c) a provider fake had no `reset`. No earlier test or production check changed.
3. **No test from an earlier plan was edited.** `tests/nomination_fixtures.py` (in this plan's file list) gained `FixtureAdmitter` and `finish_job` and one import name (`ValidationError`); the diff removes only the old import line.
4. **E-17 in a `--scenarios`-only run prints NOT PRODUCED** ("the full suite was not run in this invocation"); the report's E-17 line comes from the `--scenarios --full` run.
5. **State updates not done.** `gsd_run` is not available in this environment (`command -v` finds nothing), as in 08-01 to 08-07. As the plan says, STATE.md, ROADMAP.md and REQUIREMENTS.md were NOT modified; `requirements-completed` is empty; this documentation commit carries only this file.
6. **Bash use.** Bash wrote no repository file. It wrote scratch output files under /tmp (generator output, removed or left outside the tree), made throwaway copies for mutations (removed), created the plan commit ledger in the git directory, and ran read-only diagnostics (one stdin Python snippet that printed an exception and wrote nothing). I also ran `git init` inside a /tmp copy by mistake while preparing the second mutation copy; it affected only that throwaway directory, which was then removed.
7. **`commits: 2`** is measured from the ledger (`git rev-list --count 58ebee8..HEAD` at HEAD b3b1d63); this SUMMARY's own commit follows and is not counted. `actuals.tokens` is chars/4 over the added lines of code and tests (110,019 chars; the report document is not counted).

## Interpretations (for maintainer confirmation)

1. **Three-way job answer at the arrival layer.** The plan says to extend "the store with ... the three-way active-job callable". I put the NO_JOB, ACTIVE_JOB, PAUSED_JOB classification in `_nomination_queue.receive` (an injected `job_state`) and left `store.admit` and its callable unchanged, so no plan 08-01 contract or test changed.
2. **Undecidable versus invalid.** A re-fetch that raises `LookupError` is a deleted comment (INVALID); any other exception, or a permission read that fails or returns an unknown role, cannot be decided: the nomination stays QUEUED and the pass stops. A mismatching re-fetch, an edit marker moved, or a no longer eligible author is INVALID. Real deletion semantics are UNKNOWN.
3. **A queued nomination whose issue gained an active job** is consumed as IGNORED_DUPLICATE at promotion rather than left queued behind a job that may never end.
4. **Long-wait "once"** is idempotent on the key while its entry is still in the bounded audit window (retention 8).
5. **Pass token as a structural guard.** The nonce is per pass and held in the store module that persists across job re-execution; this stops legacy or direct calls and a forged token (tested), not hostile in-process code.
6. **Private helpers reused:** the pass uses `NominationAuthority._compare` for the comparison and a small local eligibility check; the gate (08-07) already read `AttemptRegistry._peek`.
7. **A skipped part of a scenario makes it SKIP**, even if its other tests passed; a mapped test with no result makes it UNKNOWN. The plan names only the all-skipped case.
8. **Evidence-row mapping** (`ROW_SCENARIOS`) was authored from the 07-READINESS.md row text: for example E-04 also covers Audit retention limit, E-05 covers Role subprocess boundary, E-13 covers Fence contract, E-17 is the Regression scenario plus the full-suite line, and E-19 is derived from the named limit tests.
9. **E-19** prints a `retry limit part: standalone API, unwired` label because its retries part rests on the unwired budget.

## Open items and limitations

All eight plans' open items are consolidated in 08-OFFLINE-REPORT.md (items 1 to 25). The ones that need a maintainer decision before production use or Gate B:

- **State directory in the checkout (flag at the top)** and the unprotected counter files.
- **Pinning:** no Phase 8 module is pinned by any grant on the real executor path.
- **The P8-D2 interpretation** (checkpoint and ledger calls around `cmd_publish`'s existing effects; no candidate state added; re-entry unchanged) and the 17 excluded remote call sites (including `_proof_cli:publish`).
- **Dedicated pause reasons** are missing in `_nomination_authority.PAUSE_REASONS` (gap noted in 08-03, 08-04, 08-05, 08-07).
- **`recover_admission` nomination-record reconciliation is unwired** (08-07 deviation 1; needs `job`'s creation lock).
- **New here: arrival-time FIFO gap.** Inside the pass a newer queued nomination never takes capacity ahead of an older one, but a new-work arrival handled by `store.admit` while capacity is free and an older QUEUED record is waiting for a pass is admitted ahead of it. Fixing it would change the plan 08-01 admit contract (not in this plan).
- **No trigger mechanism** for `wake_up` (no daemon, scheduler or host mechanism); U-07 stays UNKNOWN.
- **No abandon and no reset** (P-03(b) open); retry budget unwired.
- Unwired claim, genesis ordering and recovery gate: nothing in production calls them (P8-D1).

## Phase 8 outcome for the maintainer

Derived from what `tests/phase8_report.py --scenarios --full` actually printed (exit 0). The generator prints per-scenario statuses with the acceptance-criterion column and the E-row statuses; the per-AC status below is the aggregation of the printed statuses of the scenarios in each AC's map (all 71 scenarios printed PASS). "PRODUCED" means the mapped fixture tests passed against fakes; it accepts no requirement and proves nothing about GitHub or Actions.

Vocabulary: **PRODUCED** (offline fixture, local slice); **PRODUCED with label** (the same, and the printed line carries a mandatory label); **NOT PRODUCED**; **UNKNOWN** (not provable offline). R = contract only (fake executor); real cmd_publish re-entry not changed. U = standalone API, unwired.

### Acceptance criteria AC-301 to AC-317

| AC | Printed scenario statuses | Outcome |
|---|---|---|
| AC-301 | 11 scenarios, all PASS | PRODUCED. Real delivery authenticity, permission query identity and the edit marker stay UNKNOWN (U-06, U-10); P-08 open |
| AC-302 | 11 scenarios, all PASS (Fresh nomination after terminal completion at store level only) | PRODUCED. GitHub redelivery behavior UNKNOWN (U-07) |
| AC-303 | 3 scenarios, all PASS | PRODUCED. Real edit and deletion semantics UNKNOWN (U-07) |
| AC-304 | 4 scenarios, all PASS | PRODUCED |
| AC-305 | 9 scenarios, all PASS; Fresh authorized resume, Restored permission alone and UNKNOWN outcome carry R | PRODUCED with label (R) for the resume parts; in-launch effects UNKNOWN (U-12) |
| AC-306 | Controller contention PASS | PRODUCED, same-host only; cross-host UNKNOWN (U-01) |
| AC-307 | 4 scenarios, all PASS | PRODUCED against a fake fence only; DR-06 UNRESOLVED (U-02) |
| AC-308 | Ambiguous-effect replay refusal PASS; UNKNOWN outcome PASS with R | PRODUCED with label (R) for the UNKNOWN-outcome part |
| AC-309 | 3 scenarios, all PASS | PRODUCED |
| AC-310 | 9 scenarios, all PASS; the three resume scenarios carry R | PRODUCED with label (R); cross-host recovery UNKNOWN (U-03, U-11) |
| AC-311 | Bounded retry PASS with U; Retry count across restart PASS with U; E-14 printed NOT PRODUCED (UNKNOWN) | NOT PRODUCED (UNKNOWN): the scenario tests pass only as a standalone API, unwired (P8-D3); real failure classification UNKNOWN (U-08) |
| AC-312 | 3 scenarios, all PASS | PRODUCED, local files only; between hosts UNKNOWN (U-04) |
| AC-313 | 2 scenarios, both PASS | PRODUCED, local isolation only; across a real transfer UNKNOWN (U-05) |
| AC-314 | 2 scenarios, both PASS | PRODUCED. Real wake-up delivery and loss UNKNOWN (U-07); no trigger mechanism exists |
| AC-315 | Regression PASS; E-16, E-17, E-18 PRODUCED | PRODUCED (`Ran 784 tests` / `OK`, baseline 661 + 123, legacy files byte-identical) |
| AC-316 | 4 scenarios, all PASS; Resume nomination at the concurrency limit carries R | PRODUCED with label (R) for the resume part; arrival-time FIFO gap is an open item |
| AC-317 | 6 scenarios, all PASS; Resume after deletion, Invalid resume nomination, Fresh authorized resume and Resume nomination at the concurrency limit carry R | PRODUCED with label (R) |

### Evidence rows E-01 to E-21 (as printed)

| Row | Printed status | Outcome |
|---|---|---|
| E-01 | PRODUCED (offline fixture) | PRODUCED |
| E-02 | PRODUCED (offline fixture) | PRODUCED |
| E-03 | PRODUCED (offline fixture) | PRODUCED |
| E-04 | PRODUCED (offline fixture) | PRODUCED |
| E-05 | PRODUCED (offline fixture) | PRODUCED (in-launch effects UNKNOWN, U-12) |
| E-06 | PRODUCED (offline fixture) \| contract only (fake executor); real cmd_publish re-entry not changed | PRODUCED with label |
| E-07 | PRODUCED (offline fixture) | PRODUCED (same-host only) |
| E-08 | PRODUCED (offline fixture) | PRODUCED |
| E-09 | PRODUCED (offline fixture) | PRODUCED (fake fence only) |
| E-10 | PRODUCED (offline fixture) | PRODUCED |
| E-11 | PRODUCED (offline fixture) | PRODUCED |
| E-12 | PRODUCED (offline fixture) | PRODUCED (local files only) |
| E-13 | PRODUCED (offline fixture) | PRODUCED (no abandon, no reset) |
| E-14 | NOT PRODUCED (UNKNOWN) | NOT PRODUCED (UNKNOWN): retry budget unwired, no abandon (P8-D3) |
| E-15 | PRODUCED (offline fixture) | PRODUCED |
| E-16 | PRODUCED (offline fixture) | PRODUCED (71 of 71 scenarios reported) |
| E-17 | PRODUCED (offline fixture) | PRODUCED (`Ran 784 tests` / `OK`; 661 + 123; legacy byte-identical) |
| E-18 | PRODUCED (offline fixture) | PRODUCED (12 of 12 UNKNOWN items listed) |
| E-19 | PRODUCED (offline fixture) \| retry limit part: standalone API, unwired | PRODUCED with label (retry limit part unwired) |
| E-20 | PRODUCED (offline fixture) \| resume part: contract only (fake executor); real cmd_publish re-entry not changed | PRODUCED with label (resume part) |
| E-21 | PRODUCED (offline fixture) \| contract only (fake executor); real cmd_publish re-entry not changed | PRODUCED with label |

Counts: 16 rows print plain PRODUCED (E-01 to E-05, E-07 to E-13, E-15 to E-18); 4 rows print PRODUCED with a label (E-06, E-19, E-20, E-21); 1 row prints NOT PRODUCED (UNKNOWN) (E-14); 21 in total.

### UNKNOWN items

U-01 to U-12 are each printed UNKNOWN by the generator with the 07-READINESS.md reason (cross-host exclusivity, cross-host fence, cross-host recovery, divergence between hosts, late write across a real transfer, live permission identity and race, GitHub event delivery and edit behavior, real failure classification and read-back, allowlist identity, delivery authenticity, a request already sent landing after a transfer, effects inside a launched role subprocess). P-08 (allowlist identity) is open; DR-06's positive fence is UNRESOLVED.

### Requirement and gate status

INTAKE-01 and HOST-02 stay **Pending (unmet)** in v0.3; only the local slice is evidenced. HOST-01 is deferred. No requirement was accepted, no Gate B was granted or implied, and Phase 9 is not started. Acceptance is a later verification decision for the maintainer.

## Items for maintainer confirmation

1. The P8-D2 reading: checkpoint and ledger calls around `cmd_publish`'s existing effects, no candidate state added, re-entry unchanged.
2. The pinning decision for the Phase 8 modules on the real executor path.
3. The state location (the in-checkout `factory/.local-state/` and its `git clean` risk) and the unprotected counter files.
4. Whether to close the arrival-time FIFO gap (a change to `store.admit`), to add dedicated pause reasons, and to wire the `recover_admission` reconciliation (needs `job`).
5. The three-way job answer at the arrival layer (interpretation 1), the undecidable-versus-invalid split (2) and the SKIP-for-partial-skip rule (7).
6. The 17 excluded remote call sites, in particular `_proof_cli:publish`.

## Known Stubs

None. `FixtureAdmitter`, `StoreAdmitter`, `finish_job` and `AdvancingProvider` are tests-only; the existing acceptance-source and import-direction guards still pass over `_nomination_queue` (it ranks 10 in the module table).

## Threat Flags

T-08-29 (a wake-up authorizing work): mitigated, no claim means a fixed no-effect result, tested with a state-tree hash and a positive control. T-08-30 (unbounded scan, starvation, ceiling full of QUEUED): mitigated, bounded pass, oldest first, stop at the first capacity refusal, accepted consequence tested. T-08-31 (an unexecuted scenario or a contract-only item reported as produced): mitigated mechanically, UNKNOWN and SKIP statuses, constant labels, E-14 fixed, the coverage test with a parser control. T-08-32 (credentials or raw logs in the report): mitigated, allowlisted output only, tests run with the output swallowed and a fabricated secret that must never appear. T-08-33 (a production admitter or acceptance source through the queue): mitigated, the admitter is injected and fixture-only, and the acceptance-source guard still passes. T-08-SC: no package installed. No new network, model, sandbox, GitHub, Actions or credential surface; `.factory-credentials.env` was not read; nothing was pushed.

## Correction added 2026-12-29 (remediation C, D2 and D3; the text above is left as written)

"Nothing in production calls them (P8-D1)" for the claim, genesis ordering and recovery gate is false as worded for the claim, checkpoint, fence and the merge read-back hook, which legacy production code imports and calls as no-ops for jobs without the nomination marker (argued and tested, not proven); the queue, retry budget and genesis modules are imported by nothing in production. The `784` test count in this summary and in 08-OFFLINE-REPORT.md is the figure at this plan, not the current count, and "71 of 71 PASS" means the mapped tests pass; it does not close the open items in 08-OPEN-ITEMS.md. See 08-REMEDIATION-C.md.

## Self-Check: PASSED

Created files exist (factory/bin/_nomination_queue.py, tests/test_nomination_queue.py, tests/test_phase8_scenarios.py, tests/phase8_report.py, tests/test_phase8_report.py, 08-OFFLINE-REPORT.md); commits ab2f2fd and b3b1d63 are ancestors of HEAD; the test counts above are the actual runner lines; `commits: 2` and the two heads are measured from the ledger (`git rev-list --count 58ebee8..HEAD` at HEAD b3b1d63, before this commit).
