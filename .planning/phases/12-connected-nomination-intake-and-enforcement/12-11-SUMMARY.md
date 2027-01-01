---
phase: 12-connected-nomination-intake-and-enforcement
plan: 11
subsystem: infra
tags: [activation, safety-state, operator-instructions, inventory, offline]
requires:
  - phase: 12-10
    provides: refusals on every other command and script of an activated account
provides:
  - "`job activate APPROVAL`, the one account-wide switch"
  - "Acting-command inventory with named tests (`tests/test_intake_activation.py`)"
  - "SKILL.md operator steps and README section \"Connected nomination intake\" with the named limits"
affects: [12-12]
key-files:
  created: [tests/test_intake_activation.py]
  modified: [factory/bin/_safety_state.py, factory/bin/_nominated_runner.py, factory/bin/job, factory/bin/_proof.py, scripts/factory-loop.py, .github/skills/factory/SKILL.md, README.md]
key-decisions:
  - "No claim record counts as nobody holding the claim, so an account can be re-activated after a reset"
  - "The proof harness and the development loop hold the shared state lock while they run"
requirements-completed: []  # plan lists SAFE-01 and SAFE-02; acceptance is decided at verification
actuals:
  tokens: 17395
  tasks: 3
  commits: 5
commits: 5
plan_head_before: f370d816d0574596a76c51a72a6f2cf635c76908
plan_head_after: a251878b2d150fcd5936571c33a1acb91b00ba85
duration: 18min
completed: 2027-01-01
status: complete
---

# Phase 12 Plan 11: Activation, inventory and operator instructions Summary

**`job activate` switches connected intake on under one single-use approval and the exclusive state lock. It was run only on temporary HOMEs; no real account was activated.**

## What was built

- `job activate`: writes the witness, the store header and the version 2 record, in that order. A partial activation reads "partial" and a second approval completes it, also after a state reset.
- Inventory of every `job` command and other acting path, checked against `main()` and the README table; each "checks" or "refuses" row names an existing test.
- SKILL.md: `/factory single <n>` on an activated account (form, approval files, failed checks, second form and hold, pause and resume order, activating). README: activation, inventory, store limits, the Gate A disclosures (L1 and L2 as accepted, quoted) and other limits.

## Commits

- `4bca15b` test: tracer (RED)
- `994b85c` Task 1: `job activate`
- `465c2fd` Task 2: refusals, inventory, no activation beside a running harness or loop
- `930f674` Task 3: SKILL.md and README
- `a251878` test: unavailable ledger

## Verification

macOS, offline, temporary HOME per shard (session runner `ptest.py -j 10`).

| Modules | Result |
|---------|--------|
| Tracer before the code | 1 failed: no `activate` |
| `test_intake_activation test_intake_tracer test_state_genesis test_safety_state test_effect_callsites test_nomination_imports` | 93 of 93 |
| `test_intake_activation test_intake_enforcement test_phase_loop test_proof` | 96 of 96 |
| `test_nomination_run test_nominated_runner test_nominated_grant test_nominated_integration test_controller_enforcement test_safety_state test_effect_callsites test_nomination_tracer` | 259 of 259, 270 s |
| `test_intake_effects test_intake_activation test_factory test_controller_session test_phase_loop` | 287 of 287 |
| `test_controller_claim test_operator_exits test_controller_plumbing test_capacity_safety test_disposition_integration_offline test_disposition_marker_fixture test_retry_budget test_intake_sweep test_intake_admission test_state_genesis` | 340 of 340 |
| `test_intake_activation` at `a251878` | 20 of 20 |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0 |
| The six `grep -c` acceptance checks; `def cmd_activate` | all met; 1 |

**NOT RUN:** `tests/real_home_guard.py` as a full run, full discovery (12-12), Linux, Python 3.10, CI, real GitHub, any model call, any real HOME.

## Deviations from Plan

1. **[Rule 1] Re-activation after a reset.** Requiring a readable claim would have made it impossible: `controller-init` refuses the partial state. A missing claim record is accepted; a recorded holder must be this session.
2. **[Rule 2] Activation beside a running run.** The proof harness and development loop ran no controller command. Both now hold the shared state lock (`activation_held_off`), so `activate` and a state reset are refused "busy". The runner step also re-checks inside its lease. `_proof.py` and `factory-loop.py` are not in `files_modified`.
3. **[Rule 2] Ledger.** `activate` refuses, consuming nothing, when the replay ledger is unavailable, and confirms the whole state before it logs "done".
4. **TDD:** RED was observed for the tracer and the three running-run cases. The other refusal cases were written after the code.

No item is stopped. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Known gaps

- A failed required GitHub check on a nomination job leaves only abandon (found by reading; `feedback` and `retry` refuse it).
- A nominated job gets the code reviewer only; the confirmed surfaces add no reviewer (found by reading).
- A checkout without this code takes no state lock for its long runs (L1).
- `activate` writes no status view; the first intake command does.
- No orchestrator session has followed the new SKILL.md steps.
- Editing SKILL.md changes a recorded file; nothing is activated, so no job is paused by it.

## Known Stubs

None. `.planning/WINDOWS.md` does not exist, so nothing was appended.

## User Setup Required

None now. Activating a real account needs its own approval and an allowlist file.

## Self-Check: PASSED

The five commits are ancestors of HEAD, and the new test file and this SUMMARY exist.
