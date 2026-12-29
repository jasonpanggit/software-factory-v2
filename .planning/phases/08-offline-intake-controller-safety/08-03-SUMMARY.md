---
phase: 08-offline-intake-controller-safety
plan: "03"
subsystem: intake
tags: [v0.3, intake-01, per-effect-checkpoint, effect-ledger, call-site-coverage, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-01: nomination marker, nomination_binding, gate store, import ranks; 08-02: NominationAuthority (revalidate, pause, effect ledger)"
provides:
  - "One shared per-effect checkpoint (factory/bin/_effect_checkpoint.py): effect classes, bound evidence, fail-closed context, before / confirm / after phases"
  - "Wiring: check_launch_boundary (role launches), cmd_publish (push and pr_create as separate checkpoints), cmd_merge_nominated (pr_ready and merge)"
  - "Call-site registry (CALL_SITES) and an AST coverage and ordering guard with positive controls"
affects: [08-05, 08-06, 08-07]
actuals:
  tokens: 13300
  tasks: 2
  commits: 2
plan_head_before: eda956e32c1fbf51b08765e2de59ea94cf767c88
plan_head_after: 316a48b88cce888ed659e2e2dfc8f3cdd0757f36
tech-stack:
  added: []
  patterns: ["Checkpoint call sites import the checkpoint inside the function, so a function extracted by AST (as legacy tests do) still runs", "Ledger effect name = effect class plus the first 16 hex characters of the action digest", "Refusal carries only a fixed category and is a ValidationError, which job main and the runner already catch"]
key-files:
  created: [factory/bin/_effect_checkpoint.py, tests/test_effect_checkpoint.py, tests/test_effect_callsites.py]
  modified: [factory/bin/job, factory/bin/_nominated_runner.py]
key-decisions:
  - "The checkpoint is a no-op (returns None, zero reads) for a job without the nomination marker and refuses, never skips, for a marked job whose authority is unreadable or whose context is unconfigured."
  - "In cmd_publish the push checkpoint sits before the push-started assignment and the pr_create checkpoint before the pr-started assignment, so a refusal leaves the existing state value in place."
  - "An effect left started or unknown refuses the next effect and is recorded UNKNOWN; the authority pause flag is not changed by that refusal (no fitting pause reason exists)."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 03: Per-Effect Checkpoint, Publish/Merge Wiring and Call-Site Coverage Summary

**Phase 8 delivers the nomination CONTRACT against fakes. It is NOT a usable production nomination path:** nothing in production configures the checkpoint, the production executor never passes a nomination, and a production comment-to-acceptance mapping is a separate future maintainer decision (P8-D1). INTAKE-01 stays unmet; only the local slice is evidenced on offline fixtures. Every resume or publication result below is labelled: **contract only (fake executor); real cmd_publish re-entry not changed** (P8-D2). No Gate B was granted or used; nothing was pushed.

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify 1: `unittest -v test_effect_checkpoint` | `Ran 7 tests in 0.100s` / `OK` | 0 |
| Task 1 verify 2: checkpoint + runner + executor + integration | `Ran 115 tests in 53.232s` / `OK` (7 + 65 + 11 + 32) | 0 |
| Task 2 verify 1: `unittest -v test_effect_checkpoint test_effect_callsites` | `Ran 11 tests in 0.473s` / `OK` | 0 |
| Task 2 verify 2, new tests (7 Phase 8 modules) | `Ran 66 tests in 6.187s` / `OK` | 0 |
| Task 2 verify 2, full discovery (final code) | `Ran 727 tests in 181.053s` / `OK` | 0 (whole command exit 0) |
| Task 2 verify 2, first full run (before the fix in Deviations 1) | `Ran 727 tests in 177.895s` / `FAILED (errors=3)` | 1 |

**Before / after `Ran N`:** before `Ran 716 tests` (end of 08-02, in 08-02-SUMMARY.md); after `Ran 727 tests`; 727 = 716 + 11 = baseline 661 + 66. The plan's legacy-unchanged gate (`git diff --quiet $BASELINE_COMMIT -- <every baseline test file>`) exited 0 inside command 2, and again standalone at the end.

## Accomplishments

- **Task 1 (commit 46383bb):** `_effect_checkpoint.py` and `check_launch_boundary` wiring. `effect_checkpoint(job, effect_class, action_digest, phase)`:
  - **Inactive for a legacy job:** a job dict without the `nomination` key returns None before any store, provider or reader is touched.
  - **`before`:**
    1. refuse an invalid class or phase, then a missing, malformed or uppercase digest (`unbound effect`, no read), then an unconfigured context;
    2. load the authority record;
    3. refuse and record UNKNOWN for any ledger effect left started or unknown;
    4. refuse when paused;
    5. read current permission and allowlist for the active author through the single eligibility function of 08-02 (`_nomination_provenance._eligibility`), and pause with `eligibility lost` on a denial or an uncertain read;
    6. `begin_effect`, which re-fetches and compares the active nomination (pausing on an edit, deletion, unavailable or ambiguous re-fetch) and records the effect STARTED.
    The result is an `EffectEvidence` tied to the action digest.
  - **`confirm`:** ledger-only, records CONFIRMED; never re-fetches.
  - **`after`** (launch boundary): re-fetch and re-check, then CONFIRM the launch when intact; when the nomination was lost during the launch the pause is recorded, the launch (and every effect inside it) is left UNKNOWN, never CONFIRMED, and the checkpoint raises.
  - **Wiring:** `check_launch_boundary` (factory/bin/_nominated_runner.py:437) calls it for role operations at stages `before-role` and `after-role`.
- **Task 2 (commit 316a48b):** the call-site registry, `cmd_publish` and `cmd_merge_nominated` wiring, `tests/test_effect_callsites.py` and the two gap tests. Exact lines touched are in "For maintainer confirmation" below.

## Scenario-to-test mapping (7 owned scenarios)

| Scenario | Test |
|---|---|
| Per-effect checkpoint | `test_effect_callsites.test_scenario_per_effect_checkpoint` (AST coverage, ordering at every checkpointed site, launch-boundary wiring, five positive/negative controls); plus `test_checkpoint_ordering_in_cmd_publish` |
| Role subprocess boundary | `test_effect_checkpoint.test_scenario_role_subprocess_boundary` (fake launcher: intact launch CONFIRMED; loss before blocks it with zero launches; edit, deletion and permission loss during the launch pause and leave the launch UNKNOWN) |
| Permission loss between push and pull-request creation | `test_scenario_permission_loss_between_push_and_pull_request_creation` (real `cmd_publish` through runpy; subtests: no-loss control, eligibility lost, permission uncertain, unchanged re-entry refusal, legacy job with zero checkpoint reads) |
| Edit between push and pull-request creation | `test_scenario_edit_between_push_and_pull_request_creation` (edit, deletion, unavailable re-fetch) |
| Unbound effect permission | `test_scenario_unbound_effect_permission` |
| Pause on permission loss | `test_scenario_pause_on_permission_loss` |
| Edit while a job runs | `test_scenario_edit_while_a_job_runs` (edit, deletion, unavailable re-fetch, at checkpoint level) |

Non-scenario tests named by the plan: `test_pause_side_unknown_outcome`, `test_checkpoint_inactive_for_legacy_job`, `test_checkpoint_fails_closed_on_unreadable_authority`. Counts: 9 in test_effect_checkpoint (7 + 2 gap) and 2 in test_effect_callsites, exactly as the plan fixes; extra cases are `subTest`s, not extra methods.

In the gap tests the loss is injected from the fake `git push` (so it happens after the push and before the pr_create checkpoint). Each blocked case asserts: one push, zero `gh pr create`, the only state-changing git call is that push (no reset, checkout, clean or update-ref), `candidate.publication` stays `push-started`, only one intent save (`pr-started` never reached), the authority is paused, and the ledger holds exactly one entry, the push, CONFIRMED, with no pr_create entry (not started).

## Call-site table (scan: every function in factory/bin containing a gh write word, a git push or the copilot launch constant)

Checkpointed (3):

| Site | Effect classes | Where the checkpoint sits |
|---|---|---|
| `job:cmd_publish` | push, pr_create | before the push-started and pr-started assignments; confirm after the ls-remote read-back and after the PR list read-back |
| `job:cmd_merge_nominated` | pr_ready, merge | before `gh pr ready` (only when the PR is a draft) and before the `merge: started` assignment; confirm after each |
| `dispatch:main` | launch | `role_launch_boundary(..."before-role")` before the nominated `subprocess.run(argv, ..., **options)` and `"after-role"` in the finally after it; reaches the checkpoint through `check_launch_boundary` |

Excluded, each with a written reason in `_effect_checkpoint.CALL_SITES`, **all listed for maintainer review** (17: the 16 below plus `_proof_cli:publish`, described after the list):

`job:comment`, `job:label` (helpers, no job in scope; callers are legacy paths under a `pipeline != nominated` guard), `job:advance` (remote writes only in non-nominated branches), `job:cmd_merge` (refuses nominated jobs in its first statement), `job:cmd_candidate` (false positive: `merge` is a state key; git calls are local), `_nominated_executor:invoke` and `_nominated_validation:factory_operation` (run the local factory command line; remote effects happen in the checkpointed job commands), `_nominated_grant:provider_context` (path lookup only), `_nominated_preflight:preflight`, `_nominated_remote:verify_failure`, `_nominated_remote:verify_ordinary` (read-only requests), `_nominated_validation:context` (local git reads), `_proof_cli:role_argv`, `_proof_cli:acp_has_model` (validation harness), `dispatch:command` (builds argv only), `doctor:main` (version and auth-status reads).

**One excluded site deserves a specific look:** `_proof_cli:publish` is a real remote write (push, pull-request creation, merge through the API) with no per-effect nomination checkpoint. It is the validation proof harness, bound by the validation run's own action digest and not by a nomination, and has no job in scope; it is excluded with that reason and marked MAINTAINER REVIEW in the registry.

The effect class `check_status` exists, but no call site publishes a check or status at HEAD (verified by the scan and a search for write methods), so it has no wiring.

**Unbound launches (flag):** the preflight launch (`check_launch_boundary(where, "preflight", "before-acp")` in `_nominated_executor`) happens before any job exists and cannot be bound to a nomination. The ACP stages (`before-acp`, `after-acp`) of a role launch are also not gated: they are a hook-capable start that probes model availability, not the model run. See Interpretations 6.

## Guard mutations (all in throwaway temp copies; nothing in the tree mutated; copies removed)

- **Task 1.** Checkpoint skips when the authority is unreadable (and when a marker or store failure occurs): `test_checkpoint_fails_closed_on_unreadable_authority` failed in all five subtests (garbage, empty, wrong shape, malformed marker, store not configured). After-launch records the loss as CONFIRMED (gated) instead of UNKNOWN: `test_scenario_role_subprocess_boundary` failed in all three during-launch subtests.
- **Task 2, run twice** (once on my first wiring, once again on the final self-contained wiring):
  - pr_create checkpoint moved after the `pr-started` assignment: `test_checkpoint_ordering_in_cmd_publish` failed, plus the two gap tests (five subtests), because the push-to-PR gap no longer blocks.
  - Merge checkpoint call deleted in `cmd_merge_nominated`: `test_scenario_per_effect_checkpoint` failed (`cmd_merge_nominated/merge: no checkpoint call`).
- **Extra (mine):** a new unregistered function calling `gh("pr", "merge", ...)` added to a temp copy of job: `test_scenario_per_effect_checkpoint` failed with `unregistered remote-effect site job:sneaky_merge`.
- Command 2's legacy-unchanged and equality gates are true when no work has been done; their mutation is recorded in 08-01-SUMMARY.md and was not re-run.

## Deviations from Plan

1. **[Rule 1 - Bug in my first wiring] A legacy test failed on the first full run.** `test_disposition_integration_offline.DurableJobStateProbe.test_real_publish_stops_before_fake_push_when_intent_sync_fails` (and its two subtests) raised `NameError: name 'effect_gate' is not defined`: that test extracts `cmd_publish` alone by AST into a namespace that holds only a short list of names, and my first version called helper functions defined elsewhere in `job`. The test is unchanged and was right. The fix was in my code, not the test or plan: `cmd_publish` and `cmd_merge_nominated` import `bind_digest` and `effect_checkpoint` inside the function and call them directly, the module-level helper functions were removed, and `CheckpointRefused` is a `ValidationError` (which `job main` already catches) whose text is `effect checkpoint refused: <category>`. The previously failing test and the 12 tests of its class then passed, and the final full run is green. The first run's output is in the table above.
2. **[Rule 2] Extra categories and phases beyond the plan's wording.** The plan names the checkpoint and a `phase` argument without values; I defined `before`, `confirm` and `after`. New fixed categories: `unconfigured`, `unbound effect`, `permission uncertain`, `unconfirmed effect` (the others are the 08-02 authority categories).
3. **SUMMARY layout.** Frontmatter first, as in 08-02 (08-01 placed the two `BASELINE_` lines first).
4. **Test count discipline.** The plan fixes 7, 9 and 11 test methods; extra scenarios are `subTest`s inside those methods.
5. **State updates not done.** `gsd_run` is not available in this environment (`command -v gsd_run` finds nothing). Like the 08-01 and 08-02 documentation commits, this one carries only this file; STATE.md, ROADMAP.md and REQUIREMENTS.md were not modified and `requirements-completed` is empty (INTAKE-01 stays unmet).
6. **Bash use.** Bash wrote no repository file. It created the per-plan commit ledger in the git directory (protocol 0c) and the throwaway mutation copies and one test log under /tmp, all outside the repository tree; the copies were removed and the log (/tmp/gsd-full-0803.log, test output only) was left in /tmp.

## For maintainer confirmation: P8-D2 interpretation

Per DR-04, **checkpoint calls around the existing push and `gh pr create` effects inside `cmd_publish` were added.** **No candidate state was added** (the values `not-started`, `push-started`, `pr-started` and `confirmed` are the only ones, set where they were set before), **the `not-started` requirement is untouched, and re-entry is unchanged**: a second `cmd_publish` after a blocked first one still refuses with "publication already started or candidate is missing" (asserted in the gap test). A blocked pull-request creation leaves `candidate.publication` at `push-started`, which keeps the existing refusal to continue; the confirmed push is recorded in the authority effect ledger instead.

Exact lines touched in `cmd_publish` (factory/bin/job, line numbers at HEAD 316a48b; all are additions, no existing line was changed or removed):

| Lines | Addition |
|---|---|
| 1510 | `from _effect_checkpoint import bind_digest, effect_checkpoint` (first statement of the function) |
| 1562-1564 | `push_digest = bind_digest("push", ...)` and `effect_checkpoint(job, "push", push_digest, "before")`, after `body.write_text(...)` and before `candidate["publication"] = "push-started"` |
| 1572 | `effect_checkpoint(job, "push", push_digest, "confirm")`, after the existing `require(...)` that confirms the pushed head |
| 1574-1576 | inside the existing `if not previous_head:` block: `pr_digest = bind_digest("pr_create", ...)` and `effect_checkpoint(job, "pr_create", pr_digest, "before")`, before `candidate["publication"] = "pr-started"` |
| 1587-1588 | `if not previous_head:` and `effect_checkpoint(job, "pr_create", pr_digest, "confirm")`, after the existing PR list read-back `require(...)` |

Also touched, outside the D2 question: `cmd_merge_nominated` (1596 import; 1643-1645 and 1647 pr_ready before and confirm; 1650-1652 merge before, placed before `candidate["merge"] = "started"`; 1664 merge confirm). `cmd_merge_nominated`'s state machine and its refusal conditions are likewise unchanged. Please confirm both readings. The placement choice (checkpoint before, not after, the state assignment) is in Interpretations 1.

## Interpretations (for maintainer confirmation)

1. **Checkpoint position.** The plan says "immediately before each protected effect". The push and pr_create checkpoints sit before the state assignment and `save_intent`, not between `save_intent` and the effect, so a refusal leaves `not-started` (push) or `push-started` (pr_create) and nothing is half-announced. The merge checkpoint likewise sits before `merge: started`; the pr_ready checkpoint is before `gh pr ready`, after the existing `merge: ready-started` assignment (that assignment precedes the draft read and could not be moved without a state-machine change), so a refused ready leaves `ready-started`, which already blocks re-entry.
2. **Where the checkpoint is not reached.** `dispatch.role_launch_boundary` calls `check_launch_boundary` only `if git_guard_active()` (factory/bin/dispatch:48-50). Where the git guard is not active, a role launch performs no checkpoint call. I did not edit `dispatch` (it is not in this plan's file list). The call-site test therefore proves the launch boundary is wired and ordered, not that every launch path reaches it. **Maintainer decision wanted** before production use.
3. **The wiring of `check_launch_boundary` itself is tested structurally** (the call `effect_checkpoint(job, "launch", ...)` exists in that function, test_scenario_per_effect_checkpoint) **and semantically through a fake launcher** that follows the real before / launch / finally-after shape (test_scenario_role_subprocess_boundary). It is not exercised through the real `check_launch_boundary`, because that needs a full validation run with state files and a grant; the legacy runner tests exercise the no-marker path (115 tests green).
4. **Effects left started or unknown.** The checkpoint refuses the next effect with `unconfirmed effect` and records any `started` entry as UNKNOWN, but it does not set the authority pause flag, because the closed pause-reason set from 08-02 has no fitting reason and `_nomination_authority.py` is not in this plan's file list. The job is blocked (every later effect is refused) and any pause already present is left as it is; the resume side belongs to plan 08-07. Open item: add a pause reason such as "effect outcome unknown" there.
5. **In-launch effects.** A launch that finishes with the nomination intact is recorded CONFIRMED (the launch ran under a valid nomination at both boundaries); the effects inside it are still ungated and UNKNOWN by design (P-04), but are not entered as a ledger entry, because an UNKNOWN entry would block every later effect of every job. Only a loss detected at the after-launch check leaves the launch UNKNOWN and pauses. Maintainer to confirm.
6. **What counts as the launch.** Only the `before-role` and `after-role` stages are gated; the `before-acp` and `after-acp` stages (a hook-capable start that probes model availability and runs no role) and the preflight launch are not.
7. **Pause reason for permission denial and uncertainty.** Both pause with `eligibility lost` (the closest existing reason); the refusal category differs (`eligibility lost` versus `permission uncertain`).
8. **Action digest.** The digest of an effect is sha256 over its class, the job id and the exact parameters (head, branch, repository, base, pr, merge method), not a digest from the validation run's action. A missing or malformed digest is refused as `unbound effect`; no bound-permission snapshot exists without a configured context (`unconfigured`).
9. **Ledger naming.** Effect name is class plus the first 16 hex characters of the digest; the same effect with the same digest is never begun twice (replay refused as `effect already begun`).
10. **Unconfigured production context.** Nothing in production calls `_effect_checkpoint.configure`, so a nomination-bound job reaching any of these sites in production is refused (`unconfigured`). This is the intended fail-closed behavior for a contract-only phase and has no effect on legacy jobs.

## Open items and limitations

- **Production reach:** see Interpretations 2 and 10; no production path configures or reaches the checkpoint for nomination-bound jobs, and none exists to produce them (P8-D1).
- **Pinning (from 08-01 and 08-02):** `_effect_checkpoint.py` is imported by `job` and `_nominated_runner` at run time but is not pinned by any grant; the runner now imports it at module level, so it is on the runner's import path. Pinning is a maintainer decision before production use or Gate B.
- **Unknown by design:** the permission check-to-effect race, real permission-query identity, real delivery authenticity and in-launch effects stay UNKNOWN (U-06, U-07, U-10, U-12, P-04 accepted). The checkpoint reads permission immediately before an effect; it cannot close that race.
- **Static scan limits:** the coverage test finds functions by constants (gh write words, `push`, `copilot`) and by calls to a small set of runner helper names; an effect built from non-literal arguments would not be found. The exclusions are written reasons, not proofs.
- **Ledger growth:** each distinct effect adds one entry to the authority record, bounded by the 64 KiB record limit (a full record fails closed as unreadable).

## Evidence rows (offline, fixture-based; not proof of GitHub or Actions behavior)

E-05 (per-effect checkpoint, call-site coverage), E-03 (edit while a job runs, checkpoint level) and E-06 (pause side; resume side in 08-07). E-06 carries the label: **contract only (fake executor); real cmd_publish re-entry not changed.**

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model (T-08-11 to T-08-14, T-08-SC): T-08-11 mitigated by the coverage guard with positive controls, T-08-12 by the ledger and the absence of any replay or rollback path (asserted), T-08-13 accepted, T-08-14 by the fail-closed tests. No network, model, sandbox, GitHub, Actions, merge or credential access occurred; no package was installed; `.factory-credentials.env` was not read; nothing was pushed.

## Correction added 2026-12-29 (remediation C, D2; the text above is left as written)

"Nothing in production configures the checkpoint" is true (no production code calls `_effect_checkpoint.configure`), but the statement that production does not call the checkpoint is false as worded: `factory/bin/job` (`cmd_publish`, `cmd_merge_nominated`) and `_nominated_runner.py` (the launch boundary reached from `dispatch.role_launch_boundary` when `git_guard_active()`) DO import and call `effect_checkpoint`, which returns immediately for a job without the `nomination` marker. For a marked job in production it refuses as `claim not held` (no production code acquires the claim, so the claim check precedes the `unconfigured` check). Legacy inactivity is argued and tested, not proven. See 08-REMEDIATION-C.md and 08-OPEN-ITEMS.md.

## Self-Check: PASSED

Created files exist (factory/bin/_effect_checkpoint.py, tests/test_effect_checkpoint.py, tests/test_effect_callsites.py); commits 46383bb and 316a48b are ancestors of HEAD; `commits: 2` is measured from the ledger (`git rev-list --count eda956e..HEAD` at HEAD 316a48b); the documentation commit that carries this file follows and is not counted.
