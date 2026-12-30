# Phase 8 Offline Report

Generated from the real output of `PYTHONPATH=tests python3 -B tests/phase8_report.py --scenarios --full` (exit 0, `RESULT: every scenario PASS; full suite OK`) on the final Phase 8 code, then arranged for review. The statuses below are copied from what the generator printed, not from memory. Re-run the command to regenerate them; the generator prints only allowlisted fields (scenario names, statuses, test ids, acceptance-criterion ids and the runner's own `Ran N` and `OK` lines).

## Correction added 2026-12-29 (remediation C, D2 and D3; the report below is left as generated)

- **"71 of 71 PASS" means that the tests mapped to the 71 scenarios passed.** It does not close the open items in
  08-OPEN-ITEMS.md, it is not evidence beyond what the fakes exercise, and the independent reviews of Phase 8
  returned REVISE with findings that those mapped tests did not catch. Remediation A, B and C fixed the findings
  the maintainer approved; the rest are recorded as open.
- **The `784` figure below is the full-suite count at plan 08-08, not the current count.** The suite has grown with
  each remediation (801 after remediation B; the final count is in 08-REMEDIATION-C.md). `tests/phase8_report.py` now
  prints the number of Phase 8 tests it measured at run time and states that the full-suite total is measured only
  with `--full`; it never carries a hard-coded count.
- **"The production executor never passes a nomination" and "nothing in production calls these modules" are
  false or incomplete as worded.** Legacy production code (`cmd_publish`, `cmd_merge_nominated`, the launch
  boundary, `_reconcile_interrupted_merge`) imports and calls the checkpoint and ledger hooks, which return
  immediately for a job without the nomination marker. That legacy inactivity is argued and tested, not proven. See
  08-REMEDIATION-C.md (D2).

## Statements (binding on this report)

- **Phase 8 delivers the nomination contract against fakes and is NOT a usable production nomination path.** A production comment-to-acceptance mapping is a separate future decision (P8-D1). No production admitter and no production acceptance source exist; the production executor never passes a nomination.
- **Every resume line carries: contract only (fake executor); real cmd_publish re-entry not changed** (P8-D2). E-06, E-21 and the resume part of E-20 never print as plain PRODUCED.
- **E-14 is NOT PRODUCED (UNKNOWN):** the retry budget is unwired and no abandon exists (P8-D3). The retry scenarios print the suffix `standalone API, unwired` even though their tests pass.
- **Fakes are offline evidence and not proof of GitHub or Actions guarantees.**
- **U-01 to U-12 stay UNKNOWN.** No second-host and no live claim is made. P-08 (allowlist identity) stays open. No cross-host guarantee exists. The DR-06 positive fence stays UNRESOLVED.
- **INTAKE-01 and HOST-02 stay Pending (unmet) in v0.3.** Only the local slice is evidenced. This report accepts no requirement, does not edit REQUIREMENTS.md, ROADMAP.md or STATE.md, and neither grants nor implies Gate B.

## Flag at the top: the state directory is inside the checkout

Phase 8 keeps its durable state (nominations, authority, claim, fence, recovery, retry and genesis files) under `factory/.local-state/`, which is **inside the checkout** (gitignored). `git clean -fdx`, deleting the checkout or restoring a backup removes replay protection and every pause. Plan 08-06 turns the loss of the genesis record, and of a whole family while another survives, into a detected pause; it does **not** recover from it (P8-D3: nothing recreates or abandons). The recovery-attempt counter files and the retry counter files carry no genesis header and are not covered by that check, so deleting them resets those counts. The maintainer should decide the state location before any production use.

## Regression: before and after

| | Runner's own line | Source |
|---|---|---|
| Baseline (legacy suite, before Phase 8) | `Ran 661 tests` | `BASELINE_LEGACY_RAN` in 08-01-SUMMARY.md, commit `0c96594c` |
| After plan 08-08 (full discovery) | `Ran 784 tests in 186.957s` / `OK` | generator `--full`, and verify command 3 (`Ran 784 tests in 187.961s` / `OK`) |
| New Phase 8 tests | 123 (106 from plans 08-01 to 08-07, plus 7 queue tests and 10 scenario and report tests) | verify command 3 |

784 = 661 + 123. Every test file recorded at the baseline commit is byte-identical to it now (`git diff --quiet` over the baseline test list exited 0; the generator printed `legacy test files byte-identical: True`). The progression of full-suite counts across the plans was 693 (08-01), 716, 727, 734, 742, 748, 767 (08-07), 784 (08-08).

## Per-scenario status (71 of 71 PASS)

Totals printed by the generator: `PASS 71, FAIL 0, SKIP 0, UNKNOWN 0`. A scenario with no test would print UNKNOWN and a skipped one SKIP; none occurred. Resume-labelled rows carry **R** = contract only (fake executor); real cmd_publish re-entry not changed. Unwired rows carry **U** = standalone API, unwired.

| # | Scenario | Status | Label | AC | Test (module.method) |
|---|---|---|---|---|---|
| 1 | Nomination provenance | PASS | | AC-301 | test_nomination_provenance.test_scenario_nomination_provenance |
| 2 | Spoofed actor | PASS | | AC-301 | test_nomination_provenance.test_scenario_spoofed_actor |
| 3 | Mismatched comment | PASS | | AC-301 | test_nomination_provenance.test_scenario_mismatched_comment |
| 4 | Mismatched target | PASS | | AC-301 | test_nomination_provenance.test_scenario_mismatched_target |
| 5 | Unavailable re-fetch | PASS | | AC-301 | test_nomination_provenance.test_scenario_unavailable_re_fetch |
| 6 | Forged created event | PASS | | AC-301 | test_nomination_provenance.test_scenario_forged_created_event |
| 7 | Edit before admission | PASS | | AC-301 | test_nomination_provenance.test_scenario_edit_before_admission |
| 8 | Unestablished creation provenance | PASS | | AC-301 | test_nomination_provenance.test_scenario_unestablished_creation_provenance |
| 9 | Missing provenance | PASS | | AC-301 | test_nomination_provenance.test_scenario_missing_provenance |
| 10 | Pull-request comment rejection | PASS | | AC-301 | test_nomination_provenance.test_scenario_pull_request_comment_rejection |
| 11 | Deduplication of redelivery | PASS | | AC-302 | test_nomination_tracer.test_scenario_deduplication_of_redelivery |
| 12 | Redelivery after retention | PASS | | AC-302 | test_nomination_store.test_scenario_redelivery_after_retention |
| 13 | Stale delivery outside the admission window | PASS | | AC-302 | test_nomination_store.test_scenario_stale_delivery_outside_the_admission_window |
| 14 | Tombstone ceiling | PASS | | AC-302 | test_nomination_store.test_scenario_tombstone_ceiling |
| 15 | Ignored duplicate consumed | PASS | | AC-302 | test_nomination_store.test_scenario_ignored_duplicate_consumed |
| 16 | Concurrent admission at the last tombstone slot | PASS | | AC-302 | test_nomination_store.test_scenario_concurrent_admission_at_the_last_tombstone_slot |
| 17 | Crash at the ceiling | PASS | | AC-302 | test_nomination_store.test_scenario_crash_at_the_ceiling |
| 18 | Unauthorized flood | PASS | | AC-304 | test_nomination_store.test_scenario_unauthorized_flood |
| 19 | Tombstone pruning | PASS | | AC-302 | test_nomination_store.test_scenario_tombstone_pruning |
| 20 | Duplicate during active job | PASS | | AC-302 | test_nomination_tracer.test_scenario_duplicate_during_active_job |
| 21 | Staged-but-unpublished window | PASS | | AC-302 | test_nomination_store.test_scenario_staged_but_unpublished_window |
| 22 | Fresh nomination after terminal completion | PASS | | AC-302 | test_nomination_store.test_scenario_fresh_nomination_after_terminal_completion (store level only, see open items) |
| 23 | Edited-request invalidation | PASS | | AC-303 | test_nomination_invalidation.test_scenario_edited_request_invalidation |
| 24 | Deleted-request invalidation | PASS | | AC-303 | test_nomination_invalidation.test_scenario_deleted_request_invalidation |
| 25 | Resume after deletion | PASS | R | AC-317 | test_nomination_invalidation.test_scenario_resume_after_deletion |
| 26 | Per-effect checks after transition | PASS | | AC-317 | test_nomination_invalidation.test_scenario_per_effect_checks_after_transition |
| 27 | Authority transition crash | PASS | | AC-317 | test_nomination_invalidation.test_scenario_authority_transition_crash |
| 28 | Invalid resume nomination | PASS | R | AC-317 | test_nomination_invalidation.test_scenario_invalid_resume_nomination |
| 29 | Edit while a job runs | PASS | | AC-303 | test_effect_checkpoint.test_scenario_edit_while_a_job_runs |
| 30 | Per-effect checkpoint | PASS | | AC-305 | test_effect_callsites.test_scenario_per_effect_checkpoint |
| 31 | Role subprocess boundary | PASS | | AC-305 | test_effect_checkpoint.test_scenario_role_subprocess_boundary |
| 32 | Permission loss between push and pull-request creation | PASS | | AC-305 | test_effect_checkpoint.test_scenario_permission_loss_between_push_and_pull_request_creation |
| 33 | Edit between push and pull-request creation | PASS | | AC-305 | test_effect_checkpoint.test_scenario_edit_between_push_and_pull_request_creation |
| 34 | Reaction and label authority | PASS | | AC-301 | test_nomination_provenance.test_scenario_reaction_and_label_authority |
| 35 | Permission denial | PASS | | AC-304 | test_nomination_provenance.test_scenario_permission_denial |
| 36 | Audit retention limit | PASS | | AC-304 | test_nomination_store.test_scenario_audit_retention_limit |
| 37 | Permission uncertainty | PASS | | AC-304 | test_nomination_provenance.test_scenario_permission_uncertainty |
| 38 | Unbound effect permission | PASS | | AC-305 | test_effect_checkpoint.test_scenario_unbound_effect_permission |
| 39 | Pause on permission loss | PASS | | AC-305 | test_effect_checkpoint.test_scenario_pause_on_permission_loss |
| 40 | Fresh authorized resume | PASS | R | AC-305, AC-310, AC-317 | test_recovery_gate.test_scenario_fresh_authorized_resume |
| 41 | Restored permission alone | PASS | R | AC-305, AC-310 | test_recovery_gate.test_scenario_restored_permission_alone |
| 42 | UNKNOWN outcome | PASS | R | AC-305, AC-308, AC-310 | test_recovery_gate.test_scenario_unknown_outcome |
| 43 | Ambiguous-effect replay refusal | PASS | | AC-308 | test_effect_fence.test_scenario_ambiguous_effect_replay_refusal |
| 44 | Controller contention | PASS | | AC-306 | test_controller_claim.test_scenario_controller_contention |
| 45 | Same-host replacement meets a surviving worker | PASS | | AC-310 | test_recovery_gate.test_scenario_same_host_replacement_meets_a_surviving_worker |
| 46 | Delayed result after same-host restart | PASS | | AC-310 | test_recovery_gate.test_scenario_delayed_result_after_same_host_restart |
| 47 | Same-host restart without exclusion evidence | PASS | | AC-310 | test_recovery_gate.test_scenario_same_host_restart_without_exclusion_evidence |
| 48 | Escaped effect read back absent | PASS | | AC-310 | test_recovery_gate.test_scenario_escaped_effect_read_back_absent |
| 49 | Escaped effect read back completed | PASS | | AC-310 | test_recovery_gate.test_scenario_escaped_effect_read_back_completed |
| 50 | Recovery attempt limit | PASS | | AC-310 | test_recovery_gate.test_scenario_recovery_attempt_limit |
| 51 | Stale revisions | PASS | | AC-307 | test_effect_fence.test_scenario_stale_revisions |
| 52 | CAS-only handoff refusal | PASS | | AC-307 | test_effect_fence.test_scenario_cas_only_handoff_refusal |
| 53 | Timeout and heartbeat takeover refusal | PASS | | AC-307 | test_effect_fence.test_scenario_timeout_and_heartbeat_takeover_refusal |
| 54 | Fence contract | PASS | | AC-307 | test_effect_fence.test_scenario_fence_contract |
| 55 | Concurrency bound | PASS | | AC-309 | test_controller_claim.test_scenario_concurrency_bound |
| 56 | Job-failure isolation | PASS | | AC-309 | test_controller_claim.test_scenario_job_failure_isolation |
| 57 | Shared-authority pause | PASS | | AC-309 | test_controller_claim.test_scenario_shared_authority_pause |
| 58 | State genesis | PASS | | AC-312 | test_state_genesis.test_scenario_state_genesis |
| 59 | Genesis loss | PASS | | AC-312 | test_state_genesis.test_scenario_genesis_loss |
| 60 | State divergence | PASS | | AC-312 | test_state_genesis.test_scenario_state_divergence |
| 61 | Unique attempt identities | PASS | | AC-313 | test_effect_fence.test_scenario_unique_attempt_identities |
| 62 | Late-write quarantine | PASS | | AC-313 | test_effect_fence.test_scenario_late_write_quarantine |
| 63 | Bounded retry | PASS | U | AC-311 | test_retry_budget.test_scenario_bounded_retry |
| 64 | Retry count across restart | PASS | U | AC-311 | test_retry_budget.test_scenario_retry_count_across_restart |
| 65 | Wake-up-only reconciliation | PASS | | AC-314 | test_nomination_queue.test_scenario_wake_up_only_reconciliation |
| 66 | Queued nomination end to end | PASS | | AC-316 | test_nomination_queue.test_scenario_queued_nomination_end_to_end |
| 67 | Queue ordering and fairness | PASS | | AC-316 | test_nomination_queue.test_scenario_queue_ordering_and_fairness |
| 68 | Resume nomination at the concurrency limit | PASS | R | AC-316, AC-317 | test_nomination_queue.test_scenario_resume_nomination_at_the_concurrency_limit |
| 69 | Queued nomination expiry | PASS | | AC-316 | test_nomination_queue.test_scenario_queued_nomination_expiry |
| 70 | Wake-up for invalid nomination | PASS | | AC-314 | test_nomination_queue.test_scenario_wake_up_for_invalid_nomination |
| 71 | Regression | PASS | | AC-315 | test_phase8_scenarios.test_scenario_regression_new_path_inactive_{identity, create_and_jobs, checkpoint} and the full-suite line above |

## Evidence rows E-01 to E-21 (status as printed)

The Status and Title columns are the generator's output. In the Note column, "every mapped scenario passed", the E-14 reason and the E-16, E-17 and E-18 notes are the generator's own text; the other notes are reviewer annotations added here.

| Row | Status | Title (from 07-READINESS.md) | Note |
|---|---|---|---|
| E-01 | PRODUCED (offline fixture) | Nomination provenance and rejection | every mapped scenario passed |
| E-02 | PRODUCED (offline fixture) | Durable deduplication and replay protection | every mapped scenario passed |
| E-03 | PRODUCED (offline fixture) | Edit, deletion, reaction and label handling | every mapped scenario passed |
| E-04 | PRODUCED (offline fixture) | Bounded local audit rejection and permission denial | every mapped scenario passed |
| E-05 | PRODUCED (offline fixture) | Per-effect permission checkpoint (DR-04) | every mapped scenario passed; in-launch effects stay UNKNOWN (U-12) |
| E-06 | PRODUCED (offline fixture) **\| contract only (fake executor); real cmd_publish re-entry not changed** | Fresh authorized resume and UNKNOWN outcome | every mapped scenario passed |
| E-07 | PRODUCED (offline fixture) | Local controller exclusivity | local same-host only; cross-host is U-01 |
| E-08 | PRODUCED (offline fixture) | Bounded concurrency and failure isolation (DR-08) | every mapped scenario passed |
| E-09 | PRODUCED (offline fixture) | Effect-fence contract | a fake fence only; DR-06 stays UNRESOLVED |
| E-10 | PRODUCED (offline fixture) | Ambiguous-effect handling | every mapped scenario passed |
| E-11 | PRODUCED (offline fixture) | Unique attempt identities and late-write quarantine | every mapped scenario passed |
| E-12 | PRODUCED (offline fixture) | State genesis and local divergence | local files only; U-04 |
| E-13 | PRODUCED (offline fixture) | Recovery gating (DR-11) | no abandon, no reset (P8-D3) |
| E-14 | **NOT PRODUCED (UNKNOWN)** | Bounded retries (DR-12) | the retry budget is unwired and no abandon exists (P8-D3) |
| E-15 | PRODUCED (offline fixture) | Wake-up-only reconciliation (DR-13) | every mapped scenario passed |
| E-16 | PRODUCED (offline fixture) | Per-scenario report | 71 of 71 scenarios reported |
| E-17 | PRODUCED (offline fixture) | Existing offline suite as regression | `Ran 784 tests` / `OK`; baseline 661 + 123 new = 784; legacy test files byte-identical: True; Regression scenario PASS |
| E-18 | PRODUCED (offline fixture) | Fixture-versus-live reporting rule | 12 of 12 UNKNOWN items listed |
| E-19 | PRODUCED (offline fixture) **\| retry limit part: standalone API, unwired** | Declared limits exercised at, beyond and across a restart | every declared limit's named tests passed |
| E-20 | PRODUCED (offline fixture) **\| resume part: contract only (fake executor); real cmd_publish re-entry not changed** | Queued nomination processed end to end (DR-13) | every mapped scenario passed |
| E-21 | PRODUCED (offline fixture) **\| contract only (fake executor); real cmd_publish re-entry not changed** | Authority transition and resume (DR-03, DR-11) | every mapped scenario passed |

"PRODUCED (offline fixture)" means the mapped fixture tests passed. It is not proof of any GitHub or Actions behavior and it accepts no requirement.

## Declared limits (each exercised at, beyond and across a restart)

| Limit | Status | Named tests |
|---|---|---|
| concurrency (1 and 2) | PASS | test_controller_claim.test_scenario_concurrency_bound |
| recovery attempts per job (3) | PASS | test_recovery_gate.test_scenario_recovery_attempt_limit, test_recovery_blocked_polls_do_not_exhaust_limit |
| retries (2) | PASS, **standalone API, unwired** | test_retry_budget.test_scenario_bounded_retry, test_scenario_retry_count_across_restart |
| nomination record retention (300) | PASS | test_nomination_store.test_limits_at_beyond_across_restart_retention |
| tombstone ceiling with headroom (6 / 2) | PASS | test_nomination_store.test_limits_at_beyond_across_restart_ceiling_with_headroom, test_scenario_tombstone_ceiling |
| clock-skew margin (60) | PASS | test_nomination_store.test_limits_at_beyond_across_restart_margin |
| admission window (900) | PASS | test_nomination_store.test_limits_at_beyond_across_restart_window |
| audit retention (8) | PASS | test_nomination_store.test_limits_at_beyond_across_restart_audit_retention |
| wake-up pass size (3) and scan deadline (30) | PASS | test_nomination_queue.test_scenario_wake_up_only_reconciliation (pass bound at, beyond and across a restart; deadline at steps 10, 20, 29 and 30) |
| queued-wait audit (600), no queue-age cap | PASS | test_nomination_queue.test_scenario_queued_nomination_expiry (599 none, 600 one, 9000 still admitted), test_ceiling_full_of_queued_drains_after_terminal |

All limit values are fixture declarations (plan 08-01); no limit has a production default.

## Stays UNKNOWN (U-01 to U-12), each listed UNKNOWN by the generator

| Item | Subject | Reason (from 07-READINESS.md) |
|---|---|---|
| U-01 | Cross-host controller exclusivity (AC-306, DR-05) | Not provable from offline fixtures: two real hosts cannot be exercised by a fake competitor on one host; no mechanism is selected |
| U-02 | External-effect fence across hosts (AC-307, DR-06 UNRESOLVED) | Not provable offline: needs a second host and an external system |
| U-03 | Cross-host recovery (AC-310, DR-11) | Not provable offline: needs a second host; recovery across hosts stays BLOCKED |
| U-04 | Divergence and genesis between hosts (AC-312, DR-09) | Not provable offline: local files cannot show agreement between two hosts |
| U-05 | Late write across a real transfer (AC-313, DR-10) | Not provable offline: quarantine shows local isolation only |
| U-06 | Live permission-query identity and the check-to-effect race (AC-301, AC-305, DR-04) | Fakes cannot show which identity can read the permission or how a change races an effect |
| U-07 | GitHub event delivery and edit behavior (AC-302, AC-303, AC-314) | Fakes cannot show how GitHub redelivers, duplicates or loses events, nor whether comment ids and the edit marker are reliable |
| U-08 | Real failure classification and read-back (AC-308, AC-311) | Real failure classification and real read-back answers are not proven by fakes |
| U-09 | Allowlist stable identity format and ownership (AC-301, AC-304) | Unresolved (P-08 open); the fixtures use a declared fixture format only |
| U-10 | Authenticity of real deliveries and the edit marker's reliability (AC-301, DR-02) | Live-only; cannot be shown by fakes |
| U-11 | A request already sent cannot land after a transfer (AC-310, DR-11) | Neither a local lock nor an absent read-back can show it; recovery stays blocked with the effect UNKNOWN |
| U-12 | Effects inside a launched role subprocess (AC-305, DR-04) | Only the launch before and after is checked; in-launch effects are ungated and UNKNOWN (P-04) |

## Open items, limitations and interpretations collected from plans 08-01 to 08-08

### Needs a maintainer decision before any production use or Gate B

1. **Pinning.** No Phase 8 module is pinned by any grant on the real executor path (`_nominated_validation.py` lists are unchanged). `job` and `_nominated_runner` import them at run time. A pinning decision is required before production use or Gate B.
2. **P8-D2 interpretation (checkpoint and ledger calls around `cmd_publish`'s existing effects).** Per DR-04, checkpoint calls were added around the existing push and `gh pr create` effects inside `cmd_publish` (and around `gh pr ready` and the merge in `cmd_merge_nominated`). No candidate state was added, the `not-started` requirement is untouched and re-entry is unchanged (a second `cmd_publish` after a blocked first one still refuses). Please confirm both readings. The exact lines touched are listed in 08-03-SUMMARY.md.
3. **Excluded remote call sites (17, each with a written reason in `_effect_checkpoint.CALL_SITES`).** `job:comment`, `job:label`, `job:advance`, `job:cmd_merge`, `job:cmd_candidate`, `_nominated_executor:invoke`, `_nominated_validation:factory_operation`, `_nominated_grant:provider_context`, `_nominated_preflight:preflight`, `_nominated_remote:verify_failure`, `_nominated_remote:verify_ordinary`, `_nominated_validation:context`, `_proof_cli:role_argv`, `_proof_cli:acp_has_model`, `dispatch:command`, `doctor:main` and `_proof_cli:publish`. `_proof_cli:publish` is a real remote write (push, pull-request creation, merge) with no per-effect nomination checkpoint; it is excluded as the validation harness and is marked for maintainer review. The `check_status` effect class has no call site at HEAD.
4. **Launch boundary reach.** `dispatch.role_launch_boundary` calls the launch checkpoint only when the git guard is active; where it is not, a role launch performs no checkpoint. The preflight launch and the ACP stages are not gated. In-launch effects stay UNKNOWN (U-12, P-04).
5. **No dedicated pause reasons.** The closed pause-reason set in `_nomination_authority.PAUSE_REASONS` has no `effect outcome unknown`, `job failure` or `shared failure`. Failure-scope pauses and permission pauses use existing generic reasons (`transition conflict`, `eligibility lost`), so the authority file does not say why a job paused. Adding reasons needs a plan that lists that module and updates the tests that assert the closed set.
6. **`recover_admission` nomination-record reconciliation is not wired** (08-07, deviation 1). `NominationStore.reconcile` needs the creation-lock proof, which only `recover_intake` in `job` takes; `job` was not in plan 08-07's file list. Decision: extend a plan's file list to `job` for the creation-lock part, or leave reconciliation as a separate step.
7. **Abandon and counter reset (P8-D3, P-03(b) open).** A paused job at the recovery-attempt limit stays paused and keeps its slot; there is no abandon and no reset. The retry budget is unwired, so E-14 is NOT PRODUCED (UNKNOWN). The v0.2 `abandon_create_attempt` exists outside the Phase 8 modules and is unrelated.
8. **cmd_publish re-entry (P8-D2).** Resume is exercised only against a fake executor. Real re-entry at the pull-request step would need a change to `cmd_publish`, which requires publication to be not-started.
9. **Disposition versus a real driver.** A returned QUEUED or IGNORED_DUPLICATE consumes the create action and leaves the run BLOCKED. How a real driver should handle that is not solved.
10. **Same-issue fresh nomination.** `cmd_create`'s existing-job refusal blocks a second job on the same issue even after the first is terminal, so "fresh nomination after terminal completion" is shown at store level only, not end to end through `cmd_create`.
11. **QUEUED fills the ceiling (accepted, P-01 and P-06).** Four QUEUED entries fill the new-work ceiling (6 minus headroom 2); further new work is refused and audited. Capacity returns only after the queued nominations are admitted, their jobs are terminal, retention (300 s) passes and the tombstones are pruned (window plus margin, 960 s). Tested in `test_ceiling_full_of_queued_drains_after_terminal`.
12. **Disposition and consumed create action** (see 9) and **state loss** (see the flag at the top).
13. **Local exclusion only.** The controller claim is an advisory `flock` plus an ownership record on one host. There is no cross-host guarantee, no fence of any external effect, no lease or heartbeat, and the epoch is not a fence token. Two hosts sharing a copy of the state, a restored backup, a deleted state directory or a network filesystem without working `flock` can each believe they hold the claim.
14. **Genesis detection limits.** The 08-02 hazard (an authority file deleted for a job with no other reference) is detected only when another record still references the job, and only before any authority load re-creates it. The check is not wired before any load in production (no production path exists).

### New in plan 08-08

15. **Arrival-time FIFO gap.** Inside the claim-holder pass a newer queued nomination never takes capacity ahead of an older one (tested). A *new-work arrival* handled by the existing `store.admit` consults only capacity: if capacity is free while an older QUEUED record is still waiting for a pass, that arrival is admitted ahead of it. Closing this means changing `admit` to treat any existing QUEUED record as "full"; it was not done because it changes the plan 08-01 admission contract and is not in the plan. Maintainer decision.
16. **No trigger mechanism.** `wake_up` is a plain callable. No daemon, scheduler, timer or host mechanism is added or selected; how a real deployment would trigger it, and how GitHub duplicates or loses events, stays UNKNOWN (U-07).
17. **Admitter is injected and fixture-only.** No production admitter exists. The pass token travels on a `PassNomination`; the store accepts it only against a nonce that `_nomination_queue` registers for the duration of one pass. This is a structural guard (a test asserts that no other module references the nonce registration or builds a token), not a security boundary against hostile in-process code.
18. **Three-way job answer lives at the arrival layer.** `receive` classifies NO_JOB, ACTIVE_JOB or PAUSED_JOB from an injected `job_state` callable; `store.admit` and its callable are unchanged, so no earlier test changed. A real `job_state` is not built.
19. **Undecidable revalidation stops the pass.** If the re-fetch or the permission read cannot be decided, the nomination stays QUEUED and the pass stops (nothing is skipped, nothing consumed). A nomination found edited, deleted (`LookupError`), mismatching or no longer eligible becomes INVALID and consumed. Real deletion semantics are UNKNOWN (U-06, U-07).
20. **A queued nomination whose issue gained an active job** is consumed as IGNORED_DUPLICATE at promotion.
21. **Long-wait audit.** One bounded record (category `long wait`, the nomination key, no body) is written when the wait reaches 600 fixture seconds. "Once" holds while the entry stays inside the bounded audit window (retention 8); after it is dropped a later pass can write it again.
22. **No queue-age cap (P-06 choice a)**, so a valid nomination can wait indefinitely; tested at 9000 fixture seconds.
23. **Reuse of private helpers.** The queue reuses `NominationAuthority._compare` for the edit/match comparison (a private static method, same package) and re-implements the small eligibility check with the public role constants; the 08-07 gate similarly reads `AttemptRegistry._peek`.
24. **Fixture shapes.** `finish_job` writes the only job shape the real lifecycle validator accepts as terminal (`merged` with a started effect, a confirmed candidate and a pull-request number); `FixtureAdmitter` drives the real create step per nomination. Both are tests-only.
25. **Report generator is not a test.** `tests/phase8_report.py` is a script; a coverage test fails if any of the 71 scenarios has no test, and a scenario with no test, or a mapped test that produced no result, prints UNKNOWN.

### Interpretations carried from earlier plans (for maintainer confirmation)

- 08-01: capacity refusal is detected only from a `Refused` whose text starts with `concurrency `; a distinct comment during an active job writes an IGNORED_DUPLICATE tombstone that counts against the ceiling; a comment dated more than 60 s in the future, or with no creation time, is stale; retention starts at the terminal disposition and is strict (kept at 300 s, tombstoned at 301); pruning is strict (kept at 960, pruned at 961); the `.lock` exclusion in the state-tree comparison.
- 08-02: a transition requires a paused authority; the transition needs the creation-lock proof plus a per-job flock (the executor's run lock is not reachable at that layer); the in-flight predicate is injected; a refused read-back re-opens the effect.
- 08-03: checkpoints sit before the state assignment; a launch that finishes intact is recorded CONFIRMED; effects left started or unknown are refused as `unconfirmed effect` but do not set the pause flag; the action digest is built from the effect class, job id and parameters.
- 08-04: the first ownership record is created only by an explicit `initialize`; any later acquire is a transfer and needs an authorizer; the store is strict by default (no claim check means defer) with construction-time defaults that only fixtures use; `Limits` gained a required `concurrency` field.
- 08-05: same-host exclusion evidence is a placeholder shape defined by 08-07; evidence naming a different epoch grants nothing; identities live in one registry file per job.
- 08-06: genesis is local-file only; the genesis amendment to `_effect_fence.py` and `tests/test_effect_fence.py` was applied per a plan amendment; two earlier tests were extended with an exact-equality key (never loosened).
- 08-07: the resume point is the class after the last CONFIRMED class; a fake fence makes an in-flight effect terminal for the decision only; a shared pause is cleared only by a successful resume that names this one job (that branch has no test); the counted-attempt rule.

## What this report does not say

It does not accept INTAKE-01 or HOST-02, which remain Pending (unmet) in v0.3 with only the local slice evidenced. It does not grant or imply Gate B, claim any second-host or live behavior, resolve P-08 or DR-06, or claim that Phase 8 is a usable production path.
