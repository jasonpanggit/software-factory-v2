---
phase: 08-offline-intake-controller-safety
plan: "OPEN-ITEMS"
subsystem: intake
tags: [v0.3, intake-01, host-02, open-items, not-fixed, maintainer-decision, offline, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-REMEDIATION-A, 08-REMEDIATION-B, 08-REMEDIATION-C and the plan summaries 08-01 to 08-08"
provides:
  - "The list of Phase 8 defects and gaps that were NOT fixed, each with evidence, the minimum change, the risk and a recommendation"
affects: [08-02, 08-03, 08-04, 08-05, 08-06, 08-07, 08-08]
status: complete
actuals:
  tokens: 0
  tasks: 1
  commits: 1
key-files:
  created: [.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md]
---

# Phase 8 open items (recorded 2026-12-29, end of remediation C)

Scope: this is a register, not a fix. Nothing here was changed in remediation C. Each item is a defect or gap that
two independent reviews (both REVISE) or my own reading found, that the maintainer did not approve for fixing in
the bounded remediation rounds. Phase 8 stays an offline, fixture-only contract (P8-D1). Complete INTAKE-01 and
HOST-02 stay unmet in v0.3. Gate B is neither granted nor implied.

How to read the evidence: "review" means a finding of the independent Rubber Duck reviews as relayed in the
maintainer's instruction for the remediation round; "read" means I read the cited code or document in this round;
"reviewer probe" means a probe the reviewer reported and I did NOT re-run. Risk is for production use or Gate B,
not for the offline suite. Recommendations are advice for the maintainer, not decisions.

## Summary table

| # | Item | Risk | Recommendation |
|---|------|------|----------------|
| O-01 | Fresh same-issue nomination blocked by legacy `cmd_create` (review blocker 8) | High | Fix before any production use |
| O-02 | `mark_terminal` is never called (review blocker 9) | High | Fix before any production use |
| O-03 | A multi-job shared pause cannot be cleared through the gate | Medium | Decide a coordinated-clearance design |
| O-04 | Authority directory loss removes the record and its marker together | High | Add an independent durable witness |
| O-05 | Takeover changes the claim epoch before escaped effects are terminal; a failed identity-spending step leaves the claim held | High | Reconciliation-only authority, then decide |
| O-06 | Authority mutators do not run the genesis check themselves | Medium | Fix with O-04 |
| O-07 | The callsite AST guard: swallowed failure, unreachable confirmation, rejected repeated condition | Medium | Strengthen the guard |
| O-08 | Arrival-time FIFO gap (08-08) | Medium | Decide, then change `store.admit` |
| O-09 | `recover_admission` reconciliation not wired | Medium | Wire when `job` may change |
| O-10 | No dedicated pause reasons | Low | Add reasons to the authority |
| O-11 | Phase 8 modules are not pinned by any grant | Medium | Pin before production use |
| O-12 | The state directory is inside the checkout | High | Decide the state location |
| O-13 | The launch checkpoint is reached only through `git_guard_active()` in dispatch | Medium | Review the guard reach |
| O-14 | Admission reads the shared pause once, then writes (check-then-write window) | Low | Recheck at the write |
| O-15 | The resume path (`admit_resume`, `record_resume`) does not consult the shared pause | Low | Confirm the gate is the only caller |
| O-16 | Fence `reconcile` and the attempt registry epoch use `require_held` without a root/target binding | Medium | Bind them like the checkpoint |
| O-17 | The claim ownership proof relies on flock re-request semantics: probed by hand on macOS only; the offline tests also pass on Linux CI (test evidence, not a proof of the semantics) | Medium | Verify on the target OS |
| O-18 | Blocked polls can count attempts past the limit under concurrency | Low | Cap `_record` at the limit |
| O-19 | `shared-pause.lock` and `claim.lock` creation modes and the recovery counters carry no genesis header | Low | Fold into O-04 and O-06 |
| O-20 | A refused creation leaves an admitted-unpublished record that blocks the issue for good (found during 8.1 planning, not fixed) | High | Fix before any production use |
| O-21 | After a terminal job's record is pruned, later ledger writes for that job fail closed (found during 8.1 planning, not fixed) | Low | Accept the fail-closed behavior; revisit if merge recovery covers ordinary runs |
| O-22 | An admitted job can end only as factory-merged or cancelled before start; otherwise it blocks the issue (found during 8.1 planning, not fixed) | High | Design an operator-led terminal outcome |

## O-01 Fresh same-issue nomination blocked by legacy `cmd_create` (review blocker 8)

- Evidence: review blocker 8. Read: 08-01-PLAN.md notes that both `cmd_create` branches share the prefix
  `acquire_creation_lock`, the existing-job refusal, `next_job_id` and `require_slot`; the 08-OFFLINE-REPORT row for
  "Fresh nomination after terminal completion" is "store level only, see open items" (the test exercises the store,
  not `cmd_create`).
- Minimum change: let the nomination branch of `cmd_create` proceed for an issue whose existing job is terminal
  (a change to `factory/bin/job`, which was out of the Gate A edit list).
- Risk: a maintainer cannot re-request a nomination for an issue that already has any job; the AC-302 fresh
  nomination behavior is only proven at the store.
- Recommendation: fix with an authorization for `job` edits; add an end-to-end test through `cmd_create`.

## O-02 `mark_terminal` is never called (review blocker 9)

- Evidence: review blocker 9. Read: a search of all of `factory/` finds the definition of `mark_terminal` in
  `_nomination_store.py` and no caller.
- Minimum change: call `mark_terminal` where a nomination-bound job reaches a terminal stage (in `job`).
- Risk: retention never starts, records stay full, `active_bound_jobs` keeps listing them and the tombstone ceiling
  eventually refuses new work.
- Recommendation: fix with O-01 in one authorized `job` change.

## O-03 A multi-job shared pause cannot be cleared through the gate

- Evidence: read: `RecoveryGate._clearable` requires `record["jobs"] == [job_id]`. A shared pause that names more
  than one job is never clearable by one job's resume; `request_resume` always refuses (08-04).
- Minimum change: a coordinated clearance (all named jobs recovered, then one clear) or an explicit maintainer
  reset. Both need a design; there is no reset by P8-D3.
- Risk: after a multi-job shared failure the controller stays paused until someone deletes the record by hand.
- Recommendation: decide the design with the maintainer before Gate B.

## O-04 Authority directory loss removes the record and its marker together

- Evidence: remediation A (F3 limitation): deleting both the authority file and its `m-<job>.json` marker is not
  detected by the marker; only the 08-06 consistency check sees it, and only while another record references the job.
- Minimum change: an independent durable witness (a record outside the authority directory) of each initialised
  authority.
- Risk: replay protection and pauses are lost silently.
- Recommendation: add the witness; it belongs with O-06, O-12 and O-19.

## O-05 Takeover changes the epoch before escaped effects are terminal

- Evidence: remediation A (F2, maintainer confirmation still pending). Read: `RecoveryGate._take` acquires the
  claim, and when spending the previous epochs' identities then fails it returns `established: False` while the claim
  stays held for the new epoch.
- Minimum change: a reconciliation-only authority state (the new epoch may read back and reconcile, and may not
  dispatch) that a later step upgrades, and a release or rollback of the claim on a failed spend.
- Risk: a held claim without established exclusion; dispatch is gated by the recovery gate, not by the claim.
- Recommendation: confirm the F2 interpretation; design the reconciliation-only state.

## O-06 Authority mutators do not run the genesis check themselves

- Evidence: remediation B (G6) made every public STORE mutator verify the genesis; the authority module writes its
  files with the header the store reports but does not itself call the check. Read: 08-06 summary (genesis is
  mandatory where the store is built with `genesis_check`).
- Minimum change: have the authority's own write paths call `store.verified_genesis_id()` first.
- Risk: an authority write can proceed after the genesis record was lost, if it does not pass through a store call.
- Recommendation: fix with O-04.

## O-07 The callsite AST guard accepts and rejects the wrong shapes

- Evidence: reviewer probes (tests/test_effect_callsites.py, `gate_violations`, about line 172), not re-run by me:
  a swallowed checkpoint failure (the checkpoint in a `try` whose handler discards the refusal) is accepted; a
  confirmation call that is unreachable is accepted (the `after` rule only checks that a call exists later in the
  source); a legitimate repeated condition (two separate `if` statements with the same test) is rejected because
  the conditional contexts must be the same node. Read: the code at that line matches the description.
- Minimum change: treat a `try` body with a swallowing handler as conditional; check reachability of the
  confirmation; compare conditions structurally.
- Risk: the guard can pass a site that does not gate, or fail a correct one.
- Recommendation: strengthen the guard before relying on it for production sites.

## O-08 Arrival-time FIFO gap (08-08)

- Evidence: 08-08-SUMMARY "New here: arrival-time FIFO gap": a new-work arrival handled by `store.admit` while
  capacity is free and an older QUEUED record waits for a pass is admitted ahead of it.
- Minimum change: make `store.admit` queue behind an existing QUEUED record (a change to the store).
- Risk: unfair ordering; not a safety defect.
- Recommendation: decide the ordering rule, then change the store.

## O-09 `recover_admission` reconciliation not wired

- Evidence: 08-07-SUMMARY item 1; read: `recover_admission` exists in `_nominated_runner.py` and the gate does
  not reconcile the nomination record with it.
- Minimum change: wire the reconciliation (needs `job`).
- Risk: an admitted-unpublished record after a crash is not reconciled by the recovery gate.
- Recommendation: wire it with O-01 and O-02.

## O-10 No dedicated pause reasons

- Evidence: read: `_controller_claim.py` uses `AUTHORITY_PAUSE_REASON = "transition conflict"` for every failure
  scope because the plan 08-02 pause-reason set is closed (08-04 flagged it, 08-08 repeats it).
- Minimum change: add failure-scope reasons to `_nomination_authority.py`.
- Risk: the authority file does not say why it is paused; only the shared record does.
- Recommendation: add the reasons when the authority is next changed.

## O-11 Phase 8 modules are not pinned by any grant

- Evidence: 08-02, 08-06 and 08-07 summaries ("not pinned by any grant").
- Minimum change: add the modules to the pinned set the grant checks.
- Risk: a changed module is not detected by the grant.
- Recommendation: pin before production use or Gate B.

## O-12 The state directory is inside the checkout

- Evidence: 08-OFFLINE-REPORT flag at the top: durable state lives under `factory/.local-state/`;
  `git clean -fdx` or a restore removes replay protection and pauses.
- Minimum change: choose a location outside the checkout and migrate.
- Risk: loss of state looks like a fresh start.
- Recommendation: decide the location first; it shapes O-04.

## O-13 The launch checkpoint is reached only through `git_guard_active()` in dispatch

- Evidence: read: `dispatch.role_launch_boundary` calls `_nominated_runner.check_launch_boundary`, which holds the
  launch `effect_checkpoint`, only `if git_guard_active()`.
- Minimum change: confirm (or change) that every nomination-bound launch has the guard active.
- Risk: a launch without the guard skips the checkpoint.
- Recommendation: review the guard's reach; this is `dispatch`, outside the Gate A edit list.

## O-14 Admission reads the shared pause once, then writes

- Evidence: found in remediation C (C1). The pause is read when the claim is verified at the start of `admit` and
  `promote_queued`; a pause recorded after that read and before the admission write is not blocked.
- Minimum change: recheck (call the claim check again) immediately before the write.
- Risk: one admission may land just after a pause begins. The effect checkpoint still refuses effects.
- Recommendation: recheck at the write; small change.

## O-15 The resume path does not consult the shared pause

- Evidence: read in remediation C: `admit_resume`, `check_resume` and `record_resume` do not call `_require_claim`.
  The recovery gate (the only intended caller) handles the shared pause itself.
- Minimum change: none if the gate stays the only caller; otherwise add the check.
- Risk: a direct caller could record a resume entry under a shared pause.
- Recommendation: confirm callers.

## O-16 Fence `reconcile` and the registry epoch use `require_held` without a root or target binding

- Evidence: found in remediation C (C4). Read: `_effect_fence.reconcile` calls `require_held()` and `_epoch()`
  returns `require_held()["epoch"]`; neither compares the claim's root and target with the authority or registry it
  acts on. C4 bound the effect checkpoint only.
- Minimum change: bind them the way the checkpoint now binds (`store.verify_claim_binding`).
- Risk: a claim for another root could reconcile or spend identities for this root's job.
- Recommendation: bind them next.

## O-17 The ownership proof relies on flock re-request semantics (hand-probed on macOS only)

- Evidence: remediation C (C3). The held descriptor re-requests its own exclusive lock and that must be a no-op.
  I checked it on this macOS machine (300 verifications while a competitor probed the lock; the competitor never
  got it). I did not check Linux or another OS. The description marker is the file offset, a convention.
- Update 2026-12-29 (new evidence): the offline suite passed on Linux CI on pull request 3, run 52451251939
  (`ubuntu-latest`, Python 3.14, head `4334ed5`, `Ran 809 tests`, plain `OK`, no skips). The suite includes the C3
  test. This is CI test evidence that the tests pass on that runner. It is not a proof of the `flock` semantics:
  it does not establish the behavior for other kernels, filesystems or the target host, and the item stays OPEN.
- Minimum change: keep the C3 test in CI; confirm the semantics on the intended target OS and filesystem.
- Risk: on an OS where re-requesting drops and retakes the lock, verification would open a window.
- Recommendation: verify on the target OS before Gate B.

## O-18 Blocked polls can count attempts past the limit under concurrency

- Evidence: read: `RecoveryGate._record` increments a counted blocked poll without the limit check that
  `_reserve` now has (C4). The earlier limit check makes this rare.
- Minimum change: cap counted blocked polls at the limit under the counter lock.
- Risk: the counter may exceed the limit by a small number; no dispatch results.
- Recommendation: cap it with the next recovery change.

## O-19 Some state files carry no genesis header

- Evidence: remediation A limitations: recovery counter files and retry counter files carry no genesis header.
  `shared-pause.lock` and `claim.lock` are empty lock files.
- Minimum change: stamp the counters and include them in the 08-06 check.
- Risk: a deleted counter resets a count when its history marker is also deleted.
- Recommendation: fold into O-04 and O-06.

## O-20 A refused creation permanently blocks the issue (found during 8.1 planning, not fixed)

- Evidence: reported by the independent check of the 08.1 plans and reproduced 2026-12-29 at `4334ed5` in a
  temporary fixture checkout (fakes; no repository file changed). A creation with a stale `target_job` was refused
  with "nominated job identity changed" (`factory/bin/job`, `cmd_create`, after `nomination_gate`). The record
  stayed `admitted-unpublished` with no job id; the run was `BLOCKED` with outcome `refused`;
  `recover_admission` refused with "only an interrupted local creation can be recovered"; the next fresh comment on
  the issue got `IGNORED_DUPLICATE` and no job existed. Read: a non-final record never expires, and `reconcile` has
  no other production caller. Read: the other refusals between the record write and publication (for example a
  `require_slot` refusal) take the same path; they were not reproduced.
- Minimum change: when `cmd_create` refuses after the gate admitted and before any intent or job exists, settle the
  record as closed-unpublished (or let `recover_admission` reconcile a refused creation).
- Risk: the issue can never be nominated again without editing state by hand. It fails closed (no second job).
- Recommendation: fix before any production use. Plan 08.1 does not fix it (MD-4, a proposed default awaiting
  Gate A).
- **Fixed 2026-12-30** (Gate A, replay protection): a creation refused before publication now settles its record
  as closed-unpublished, so a new comment is admitted. Offline test:
  `test_gap_o20_a_refused_creation_does_not_block_the_issue`. A crash or I/O error instead leaves an unconfirmed
  run, which admission recovery settles. Not covered: a settle that itself fails leaves the record as before.

## O-21 A pruned record makes later ledger writes fail closed (found during 8.1 planning, not fixed)

- Evidence: raised by the independent check of the 08.1 plans; checked 2026-12-29 at `4334ed5` in a temporary
  fixture checkout. After `mark_terminal`, the record became a tombstone past the retention time and still bound;
  it was pruned at the first maintenance after comment creation plus window plus skew had also passed. Then
  `nomination_binding` raised "record unavailable" and `_record_merge_ledger` failed with "do not replay". Read:
  interrupted-merge recovery runs only for `success` scenario runs, and nomination-bound jobs are created by
  ordinary runs, so that particular path does not reach such a job today. Nothing calls `mark_terminal` yet, so no
  record is pruned this way until plan 08.1-01 lands.
- Minimum change: none while fail closed is acceptable; otherwise keep the binding of a job until its ledger is
  settled (a change to retention, out of 8.1 scope).
- Risk: a late ledger write, result submission or authority read for a long-terminal job is refused.
- Recommendation: accept; pin it with a test (planned in 08.1-01) and revisit if merge recovery is extended to
  ordinary runs.

## O-22 An admitted job has only two terminal outcomes (found during 8.1 planning, not fixed)

- Evidence: raised by the independent check of the 08.1 plans; read 2026-12-29 at `4334ed5`. An admitted job starts
  at `accepted`. `cancel_intake` requires that no effect has started. The only allowed CLI operation that writes
  `merged` for an admitted job is `merge-nominated` (`resolve_for_effect` refuses `record-verified-merge`,
  `merge`, `reject` and an advance to `merged`). A failed job cannot legally be `needs-human`
  (`_intake_admission._lifecycle`). So a started job that fails, a job whose PR a person merges on GitHub, and an
  interrupted `merge-nominated` (no read-back recovery for ordinary runs) never become terminal.
- Minimum change: an operator-led terminal outcome for a started admitted job (a lifecycle change).
- Risk: the job keeps blocking the issue for new nominations and its nomination record is never retired.
- Recommendation: design it before any production use; out of 8.1 scope.

## Self-Check: PASSED

Every item above names its evidence; the items derived from the reviews are marked as relayed and the probes I
did not re-run are marked as such. O-20 to O-22 were added on 2026-12-29 during 8.1 planning.

## Phase 08.1 status (recorded 2026-12-29, after plans 08.1-01 to 08.1-03)

How far "closed" goes: every result below is offline, against fakes, on one macOS host, from local commits on
`planning/v0.3-milestone`. Phase 08.1 is executed and NOT verified: no verification run and no independent code
review of its changes is recorded, and no CI run on these commits is recorded. INTAKE-01 and HOST-02 stay unmet.
Gate B is neither granted nor implied. By search, no code in `factory/bin` or `scripts/` calls `configure_gate` or
constructs a `NominationStore`, so the nomination-store behavior below runs only where something configures a gate
(today, the offline tests).

Gates seen on the final code (`c72fa64`): full suite `Ran 827 tests`, `OK`, `ran 827 skipped 0` (824 after plan 02);
the 31 test files of `0c96594` byte-identical; changed files under `factory/` and `tests/` since `4334ed5` all on
the three plans' lists.

**The terminal-state limit.** An admitted job can become terminal only as merged by the factory or cancelled before
work starts. A started job that fails, or whose PR a person merges on GitHub, never becomes terminal and keeps
blocking the issue (O-22). So does an interrupted `merge-nominated`.

### O-01: closed for those two terminal outcomes only

- Commits: `63ca07a`, `bdfafeb`.
- Tests: `test_gap_o01_o02_fresh_nomination_after_a_terminal_job_creates_a_second_job`,
  `test_gap_o01_existing_job_refusal_is_kept`.
- Remains: a terminal job without the nomination marker still refuses a new nomination (`IGNORED_DUPLICATE`,
  MD-1). The second-job claim does not hold for an issue blocked under O-20 or O-22. After a second job exists,
  `job` commands given an issue number refuse with "multiple jobs for issue"; use the job id. The retry refusal is
  only a weak pin: it is refused at the controller binding, so `cmd_retry`'s own guard is not exercised.

### O-02: closed for those two terminal outcomes only

- Commits: `63ca07a`, `bdfafeb`.
- Tests: `test_gap_o02_a_factory_merge_starts_retention_through_the_durable_save`,
  `test_gap_o02_retention_starts_only_after_a_durable_terminal_save`,
  `test_gap_o02_mark_job_terminal_marks_every_record_of_the_job`,
  `test_gap_o02_the_sweep_marks_late_and_never_early`,
  `test_gap_o02_a_pruned_record_fails_closed_for_later_ledger_writes`.
- Remains: retention can start late, never early in the tested cases. On the merge path it waits for the next
  admission when no gate is configured in the process (a separate `job merge-nominated` process has none). A job
  folder deleted by hand is never marked. A pruned record makes later ledger writes fail closed (O-21).
- Correction 2026-12-29: "never early" did not cover a failed directory sync after the replace; retention then
  started early and a second job could be allowed (also O-01). Fixed in `5b52df7`; see "Review fixes" below.

### O-07: closed within a structural limit (not proof)

- Commit: `c72fa64` (test code only; no production file changed).
- Tests: `test_gap_o07_a_swallowed_checkpoint_refusal_is_reported`,
  `test_gap_o07_an_unreachable_confirmation_is_reported`,
  `test_gap_o07_a_repeated_stable_condition_is_accepted`, and the real-tree loop in
  `test_remediation_w_d_checkpoint_must_be_on_the_unconditional_path` (a swallowing `try`, `with suppress` and an
  early return before each confirmation, in memory, for all five registered gates).
- Remains: the guard reads one function body by call name. It does not follow helpers or prove control flow.
  Probed 2026-12-29, all ACCEPTED: a confirmation skipped by a conditional return; a return under `if True:`
  between effect and confirmation; a repeated condition whose value a helper or an alias changes; a custom context
  manager that discards the refusal.

### O-09: closed on the intake recovery path

- Commit: `1c55702` (`recover_intake` in `factory/bin/job` reconciles the record before `recover()`; the recovery
  gate module does not).
- Tests: `test_gap_o09_recover_admission_settles_the_nomination_record`,
  `test_gap_o09_legacy_and_unconfigured_recovery_is_unchanged`.
- Remains: a refused creation is not reconciled (O-20). A marker-less job never reaches the store. The message
  "nomination record cannot be reconciled" does not reach the caller: `with_job_intake` replaces it with its
  general refusal.
- Correction 2026-12-29: recovery could also close another interrupted nomination of the issue, and a legacy
  recovery could change the store. Fixed in `a3d24d2` and `1c1461c`; see "Review fixes" below.

### O-14: closed as a recheck; a check-then-write window remains

- Commit: `22f7c16`.
- Test: `test_gap_o14_a_pause_recorded_after_the_first_check_blocks_every_admission_write`.
- Remains: a pause recorded between the recheck and the atomic replace is not seen (MD-3: no lock is held across
  the two). Retention sweep, expiry and audit writes are not rechecked.

### O-15: closed in the recovery gate; a check-then-write window remains

- Commit: `890c8b5`.
- Tests: `test_gap_o15_a_pause_recorded_around_the_resume_write_dispatches_nothing`,
  `test_gap_o15_the_resume_write_path_has_only_the_gate_as_caller`.
- Remains: a pause recorded after the gate's second read is not seen by the gate (the effect checkpoint still
  refuses effects). The store's resume methods do not check the pause themselves; the caller scan is by name.
- Correction 2026-12-29: a clearable pause reported again, identically, after the decision was erased and the job
  dispatched. Fixed in `53e343d`; see "Review fixes" below.

### O-16: closed where the claim binding is passed

- Commit: `15154b0`.
- Tests: `test_gap_o16_reconcile_refuses_a_claim_for_another_root_or_target`,
  `test_gap_o16_registry_epoch_use_refuses_a_claim_for_another_root_or_target`.
- Remains: a registry built without `claim_binding` checks the root only. `spend`, `spend_epoch` and the read
  methods use no claim and are unchanged. A future production store must pass `claim_target`, or `reconcile`
  refuses.

### O-18: closed

- Commit: `890c8b5`.
- Test: `test_gap_o18_a_counted_blocked_poll_never_passes_the_limit`.
- Remains: shown by one deterministic interleaving of two polls in one process, not by a multi-process run.

### Not fixed

- O-20, O-21 and O-22 were found during 8.1 planning and are not fixed.
- O-03, O-04, O-05, O-06, O-08, O-10, O-11, O-12, O-13, O-17, O-19, O-20, O-21 and O-22 stay OPEN and their
  entries above are unchanged.

### What Gate A for Phase 08.1 decided (maintainer, 2026-12-29, `.planning/STATE.md`)

- MD-1 accepted: a finished legacy (unmarked) job is not reopened by a nomination (`IGNORED_DUPLICATE`).
- MD-2 accepted: the shared-pause recheck is added in the recovery gate.
- MD-3 accepted: O-14 is a recheck only; no lock is held across the write and the window remains.
- MD-4 accepted: O-20 is left open. O-20 and O-22 are accepted as known limits of 8.1.

## Review fixes (recorded 2026-12-29, after `1c1461c`)

A review found three blockers, and the maintainer approved fixing exactly those. Details, mutations and limits:
`../08.1-phase-8-gap-closure/08.1-REVIEW-FIXES.md`. Full suite on `1c1461c`: `Ran 835 tests`, `OK`. Offline and
against fakes; this is not a verification run or an independent review.

- B1 (O-01, O-02): a visible terminal `job.json` whose directory sync had failed started retention and could
  allow a second job. Fixed in `5b52df7`.
- B2 (O-15, remediation C item C2): an identical repeated shared-failure report could be erased by a recovery that
  had already decided. Fixed in `53e343d`.
- B3 (O-09): intake recovery could close another interrupted nomination of the same issue, including from a legacy
  recovery. Fixed in `a3d24d2` and `1c1461c`.

New, and NOT fixed:

- A nomination whose identity recovery cannot establish stays `admitted-unpublished` and blocks its issue (same
  effect as O-20): a record written without the action id (no production writer), or a recovery with no readable
  `job.json` that meets a store error or no configured gate.
- A report over an unreadable or invalid pause record replaces it and drops its kinds.
- A report that cannot write the pause record leaves the generation unchanged.
- No production path now removes orphan temporary files from the nomination store.
- Intake recovery takes the `job.json` at the target job id to decide "legacy or nomination", even one of another
  intake; it can then miss a record, but not settle another one.
- `.planning/STATE.md` still says 827 tests (not editable in this round).

## Re-check of the review fixes (recorded 2026-12-29)

The one approved re-check returned REVISE: B1, B2 and B3 are each PARTLY fixed. This supersedes "Fixed in" above.
No further code change was made (the maintainer approved one fix round and one re-check, then stop). All three are
open. No production code builds a nomination store, so none is exposed today.

## O-23 Capacity ignores unconfirmed terminal state (B1 remainder, not fixed)

- Evidence: admission of the same issue and retention check durability, but `capacity_busy` in `factory/bin/job`
  counts running jobs from the visible `job.json`. If the file sync fails while the directory sync succeeds, a
  nomination for another issue can take the released slot.
- Minimum change: apply the same durability check to capacity for marked jobs. Risk: legacy capacity behavior.
- Recommendation: fix before any production use or Gate B.

## O-24 A failed shared-failure report does not block recovery (B2 remainder, not fixed)

- Evidence: a report that cannot write the pause record leaves the generation unchanged, so a recovery under way
  can clear the old record and dispatch (`_controller_claim.py` report_failure; `_recovery_gate.py` clear).
- Minimum change: leave a fail-closed barrier when a report cannot be written. Risk: a pause that needs a
  maintainer to clear.
- Recommendation: the reviewer rates this a blocker; fix first, before any production use or Gate B.

## O-25 Unexpected store exceptions escape marker-less recovery (B3 remainder, not fixed; predates the fix)

- Evidence: an exception other than the handled store and filesystem errors (for example from the injected clock)
  escapes `reconcile_interrupted_nomination` when no `job.json` is readable.
- Minimum change: contain all ordinary store exceptions on the ambiguous path.
- Recommendation: fix with the next change to intake recovery.

## Phase 08.2 reduced slice (recorded 2026-12-29, plans 08.2-01 and 08.2-02)

The operator-run nomination path (`factory/bin/nominate`, the re-check before effectful actions, the dashboard
`nominator` block) does not use the store, claim, genesis, checkpoint, fence, queue or recovery gate. O-24 and the
other items above are therefore neither fixed nor exercised by it, and **all stay open**.

- O-11: pinning is applied only to the provenance module (`_nomination_provenance.py`) and the new code of
  nomination runs. The other Phase 8 modules are still not pinned by any grant.
- O-22 applies to these runs, and a refused re-check is a new way to reach it: if later work has started, the
  admitted job cannot be cancelled and keeps blocking its issue. Before that it can be cancelled, but the cancelled
  job still blocks a new job for the same issue in that checkout (`factory/bin/job:1098`).
- Future item, not designed: **refused-but-retryable** for a proven pre-dispatch transient outage of a nomination
  read. Today the refusal is terminal. It needs a separately reviewed state-machine design, because begun actions
  are consumed.
- Not claimed: INTAKE-01, HOST-02, or any per-effect permission check. The check runs once per action, and an
  action may contain several remote effects.
- Offline only; see `08.2-RUNBOOK.md` for the limits. The independent code review was shallow (`08.2-REVIEW.md`).
- The per-action re-check does not look at whether the issue is still open. Preflight, publish and merge do.

## Phase 10 status (recorded 2026-12-30, after plans 10-01 to 10-04)

These results are offline, against fakes, on one host (macOS; the lock check in O-17 uses the real `flock`). Phase
10 is **executed, not verified**, and has had no independent code review. HOST-06 is not accepted. Full suite at
`f501ddf`: 939 tests, OK, no skips. Python 3.10 and Linux were not run. The entries above are unchanged; items not
listed here are as they were.

### O-04: authority loss is refused through an external witness

- Changed: a witness under `witness/`, outside the authority directory, records each initialised authority. A lost
  record, marker or authority directory is refused and not recreated (`2c1d0cb`).
- Tests: `tests/test_safety_defects.py`, `AuthorityLossTests`.
- Remains: deleting `witness/` together with the directory it witnesses is not detected (loss of the whole state
  root is caught by genesis), and neither is a witness deleted together with its file. A record written before this
  change has no witness until it is next loaded or written.

### O-05: closed only for the new `take_over_or_release` wrapper

- Changed: `RecoveryGate.take_over_or_release` releases the claim after a failed takeover step (`8791fdb`). It has
  no caller.
- Tests: `tests/test_safety_defects.py`, `TakeoverTests`.
- Remains: a direct `take_over` with a failed spend still keeps the claim, because `tests/test_recovery_gate.py`
  requires it. Roadmap criterion 4 is met on "takeover stays disabled" plus the releasing entry. The wrapper keeps
  the new epoch; no reconciliation-only authority state was built. Nothing calls either on the live path.

### O-06: authority mutators check genesis

- Changed: no authority record is initialized, begun, settled or superseded after genesis loss; pause still works
  (`2c1d0cb`).
- Tests: `tests/test_safety_defects.py`, `GenesisLossTests`.
- Remains: after genesis loss a recorded transition intent is left in place, so that job reads
  `transition pending` and cannot be paused. It is already blocked.

### O-12: the Phase 8 state root is the safety-state directory

- Changed: account safety state is under HOME, created only by `job state-setup` (`e2f7705`, `32ebcd2`,
  `d98a535`). The declared Phase 8 state root is `_safety_state.state_directory()`, never `factory/.local-state`.
- Tests: `tests/test_safety_state.py`.
- Remains: no production code builds a Phase 8 module, so this is a declared root only. Nothing is migrated; setup
  refuses a checkout holding `factory/.local-state`. "Outside the checkout" is checked against the current checkout
  only. Another HOME, user or host is not covered. `state-setup` has not been run against the real HOME. Phase 11
  must:
  - pass that directory as the state root to the claim, authority, fence, recovery and retry modules, and its
    `nominations/` child to the store;
  - call `require_state` before building any of them, because their constructors create missing directories;
  - give the store its genesis check and the registry its genesis id;
  - create the claim record and store header by an explicit logged action (setup does neither);
  - add the operator clear for a barrier (OPER-01), covering both pending files and a mode 0 claim directory.

### O-17: lock check on the state filesystem: PASS

- Changed: `scripts/check-lock-semantics.py` repeats the `flock` probes (`25f6096`). Run once under the real HOME
  with the maintainer's approval: nine probes `PASS` on Darwin 27.3.0, apfs, Python 3.14.7. Result: **PASS**. Record:
  `../10-durable-safety-state-and-known-defects/10-LOCK-CHECK.md`.
- Tests: `tests/test_state_lock_semantics.py`, including a no-op `flock` control that reports `FAIL`.
- Remains: one host and one filesystem only. It does not cover another host, operating system, kernel or
  filesystem, or a state directory later moved to another one.

### O-19: lost counters and stamped registries are refused

- Changed: recovery and retry counters and stamped attempt registries are witnessed or carry a genesis header; a
  lost one is refused, not read as zero (`2c1d0cb`).
- Tests: `tests/test_safety_defects.py`, `RegistryLossTests` and `CounterLossTests`.
- Remains: these losses are not detected: `witness/` deleted together with the directory it witnesses; a witness
  deleted together with its file; a deleted nomination-store record or tombstone, so the store could admit that
  comment again; observation and quarantine files (evidence only); a headerless attempt registry, which has no
  witness. A record, counter or stamped registry written before this change has no witness until it is next loaded
  or written. Lock files carry no genesis header. `retry take` and the recovery counter's writer recreate their
  empty directory and lock file before refusing; the count is not recreated.

### O-23: an unconfirmed finish keeps its slot, for marked jobs only

- Changed: capacity counts a terminal job that has the `nomination` key until its finish is confirmed durable
  (`2618477`).
- Tests: `tests/test_safety_job_defects.py`, `CapacityTests`.
- Remains: live-path nomination jobs carry no `nomination` marker, so capacity for them is unchanged, and no
  production code creates a marked job. A lasting sync or read error on a finished marked job keeps the slot taken
  until it is fixed; no command overrides it.

### O-24: a failure that cannot be recorded leaves a barrier

- Changed: a pending file, or an inaccessible claim directory, blocks progress when a failure cannot be recorded,
  including a job-local failure whose job does not read back as paused (`85bde5f`).
- Tests: `tests/test_safety_defects.py`, `BarrierTests`.
- Remains: shown only against fakes; the job-local rule was not independently checked. There is **no operator
  clear**: no command removes a barrier, and `state-setup --reset` does not (it refuses healthy state; a reset made
  for another reason retires the barrier with the state). The limits:
  - restoring the claim directory's mode by hand, or deleting `shared-pause.json` or a pending file by hand,
    removes that barrier;
  - if neither the file nor the mode change can be made, or there is no claim directory yet, nothing durable
    blocks beyond the jobs that could be paused;
  - a transient failure to open the claim directory during a report leaves it at mode 0 until restored by hand;
  - mode 0 does not stop a process running as root;
  - a report that starts after a recovery's last read of the pause is not seen by that recovery, which may
    dispatch; the effect checkpoint stops it (the O-15 window);
  - a job-local failure writes its barrier only after the pause failed, so a crash in between leaves nothing;
  - while any report is in progress, readers briefly see the pause as `unreadable`.

### O-25: ordinary store errors are contained in intake recovery

- Changed: any ordinary exception in interrupted-intake recovery refuses a marked job and never reaches a legacy
  one (`2618477`).
- Tests: `tests/test_safety_job_defects.py`, `RecoveryTests`.
- Remains: `KeyboardInterrupt` and other `BaseException`s are not contained, by design. With no readable
  `job.json` the error is quiet, not a refusal.

## Phase 10 corrections (recorded 2026-12-30, after the independent code review)

The review returned REVISE. These add to the O-19 and O-24 entries above and do not replace them.

- O-24, fixed: an unexpected error from a job-local pause or read-back now leaves the barrier, and the mode 0
  fallback is synced where it can be.
- O-24, limit: the mode change may not survive a crash, and then no barrier is left, when its sync fails (the
  error is ignored) or when the claim directory cannot be opened (the change is made by path and cannot be synced).
- O-19, limit: a recovery, retry or attempt-registry record written before this phase gets a witness only when it
  is next issued or taken, not when it is read or spent; until then its deletion reads as never written. A search
  found no code in `factory/bin` or `scripts/` that calls `configure` or otherwise builds these records in
  production. That is a statement about the current code; it does not show that no such file exists anywhere.

Maintainer decision 2026-12-30: "fix_two_and_close" (a receipt, not proof of identity).

- Accepted as limits: the barrier can be lost in a crash (the two O-24 cases above); loading a Phase 8 authority
  record writes its witness, because "a read creates nothing" applies to the account safety state only.
- Fixed: a clock that raises or returns a non-integer now leaves the barrier and pauses the jobs; the refusal
  message says "the nomination path stays stopped".
- For Phase 11: the genesis-loss guard (O-06) works only when the store is built with `genesis_check`; the
  connecting code must require it.

## Phase 11 status (recorded 2026-12-31, after plans 11-01 to 11-08)

These results are offline, against fakes, on one host (macOS 27.3.1, arm64, Python 3.14.7). Phase 11 is **executed,
not verified**, and had no independent code review when this was written (plan 11-09 asks for one after it).
HOST-03, HOST-04, HOST-05, OPER-01 and OPER-02 are not accepted. The full suite at `4e05f21`, as recorded in
`11-08-SUMMARY.md` (not re-run for this record): 1179 tests, OK, `real-home fallbacks: 0`, 1216 s. That is longer
than the 20-minute limit of `offline-tests.yml`. Linux, Python 3.10 and CI were NOT RUN; no GitHub was used. The
claim limits are in `README.md`, "Safety state and the controller session". The entries above are unchanged; items
not listed here are as they were.

### O-03: a job-level clear covers several jobs; the gate's own clear is unchanged

- Changed: `job clear-pause`, on an approval naming the current pause generation, clears a pause or barrier once
  every job it names and every unfinished job is confirmed or abandoned.
- Tests: `tests/test_operator_exits.py`, `ClearPauseTests`.
- Remains: `RecoveryGate._clearable` still clears only a pause naming exactly one job. It is reached only through
  `RecoveryGate.resume`, which no command calls, and its clear (`clear_shared_pause`) does not wait for a failure
  report that is still pausing jobs. An unreadable pause record still needs the state reset.

### O-05: the releasing takeover entry now has a caller

- Changed: `job controller-takeover` calls `take_over_or_release` on a maintainer's approval, with no job
  identities to spend. This supersedes "It has no caller" and "Nothing calls either on the live path" in the
  Phase 10 entry.
- Tests: `tests/test_controller_session.py`, `TakeoverCommandTests`; `tests/test_safety_defects.py` (D-16).
- Remains: a direct `take_over` with a failed spend still keeps the claim. Nothing checks that the old session is
  stopped.

### O-22: a job can be abandoned

- Changed: `job abandon` on approval frees the slot and the hold on the issue and retires the job number and
  branch, for ordinary and admitted jobs, started or not; `job allow-new` permits a new job for the issue.
- Tests: `tests/test_operator_exits.py`, `AbandonTests` and `MissingJobTests`.
- Remains: a new **nomination** after an abandon is not shown before Phase 12 (OPER-02). A finished job cannot be
  abandoned. No nomination store is built, and whoever connects one must settle two cases: abandon does not settle
  the store record of a pending admitted-unpublished attempt, and the record of a missing or unreadable job never
  starts retention. Abandon writes nothing to GitHub.

### O-11: pinned by the claim and, for nomination runs, by the grant

- Changed: the session claim records one digest over the source files directly in `factory/bin`; every checked
  command compares it, except `controller-release` and `verify-*` steps. Grants of runs bound to a nomination
  also pin the connected Phase 8 modules.
- Tests: `tests/test_controller_plumbing.py`, `test_every_module_a_factory_command_imports_is_pinned`;
  `tests/test_controller_session.py`.
- Remains: SAFE-02 is open (Phase 12): a run does not record the version of each enforcing module. The claim
  digest does not cover files outside `factory/bin`, and a release and new claim records whatever is there then.

### O-13: open

- `dispatch.role_launch_boundary` still calls the launch checkpoint only under `git_guard_active()`. Phase 11 added
  the controller check for every launch by `dispatch`, outside that condition; it is not the launch checkpoint.

### O-16: not exercised

- No attempt registry or nomination store is built in production: nothing calls `configure_gate`, and the registry
  in `_effect_checkpoint.py` is reached only for a nomination-marked job, which no production path creates. The
  fence and registry binding is as it was.

### O-17: the controller lock inherits no descriptor; the re-request proof stays open

- Changed: a factory child of a running command is given the command nonce and takes its own shared child lock; no
  descriptor of the controller locks is passed to it.
- Evidence: `11-LOCK-CHECK.md` (commit `4d34f2f`, macOS 27.3.1, APFS, Python 3.14.7): the parent and child cases
  passed, also for a child that outlives a killed parent and for a stale nonce. That run was before plan 11-08
  connected the check.
- Remains: `require_held` still proves ownership by re-requesting its own `flock`, unchanged, and takeover uses it.
  It stays OPEN. Linux, another kernel, filesystem or host: NOT RUN.

### O-24: a barrier now has a clear

- Changed: `job clear-pause` removes pending report files, the pause record and the barrier marker; a mode-0 claim
  directory is first turned into the marker by `controller-takeover` without an approval or by a command that runs
  during a pause. This supersedes "There is **no operator clear**" in the Phase 10 entry.
- Tests: `tests/test_operator_exits.py`, `ClearPauseTests`; `tests/test_controller_session.py`, `ConvertTests` and
  `ClearBarrierTests`.
- Remains: the other limits of the Phase 10 entry and corrections stand.

### Correction 2026-12-31 to the 10-02 handoff

The handoff in `../10-durable-safety-state-and-known-defects/10-02-SUMMARY.md` asked Phase 11 to create the claim
record **and the nomination store header**. The claim record is created by `job controller-init`. The store header
and the store's production limits are deferred to Phase 12 (proposal Q10, confirmed by the Gate A record of
2026-12-30). So no store is built, its genesis check and the registry's genesis id are not wired, and the command
lock is not registered for a store claim check yet. The O-06 condition above still applies to whoever builds the
store.

### Phase 11 addition (2026-12-31, after verification)

Maintainer form answer `accept_limits`: three limits are accepted by name and stay open. (1) Retired jobs are keyed
by job id alone, so the second of two jobs with the same id and different issues cannot be abandoned. (2) A reset
does not carry a retired record it cannot read, so that identity can be used again. (3) Rerunning `job merge`
after an interrupted escalation can post a second comment. Also open, not part of that answer: the call-site scan
does not see `write_once`, and `tests/real_home_guard.py` does not cover child processes. A queued merge recorded
as confirmed was fixed in `1eeffa6` (1183 tests OK; not independently reviewed).

## Phase 12 status (recorded 2027-01-01, after plans 12-01 to 12-11 and review)

Offline, against fakes, on one macOS host. Phase 12 is **executed**; verification returned `gaps_found`
(`../12-connected-nomination-intake-and-enforcement/12-VERIFICATION.md`). Everything below applies only after
`job activate`, which has run only on temporary HOMEs. No requirement is accepted. The entries above are unchanged.

- **O-08:** the connected store queues a new arrival behind any waiting record.
- **O-10:** the six D-09 pause reasons are shown, and `UNKNOWN` when the cause is unreadable or unrecorded.
- **O-11:** a job records the digests of the files directly in `factory/bin`, the nominated profiles, the factory
  skill, `checks.sh` and the config without model ids; a directory in `factory/bin` counts as a change. Not
  covered: the interpreter, `git`, `gh`, `copilot` and modules outside `factory/bin`.
- **O-13:** a nomination job's launch is checked with or without the Git guard.
- **O-16:** the connected store is built with its genesis check, and resume and takeover build the attempt registry
  with the genesis id and claim binding.
- **O-20:** a refused connected admission settles its record; an interrupted one is settled by the next intake.
- **O-22:** `job abandon` settles the store record, also for a job whose checkout is gone (recorded UNKNOWN). A
  failed required check on a nomination job still leaves only abandon.
- **Limit L1** (accepted at Gate A): INTAKE-03, SAFE-01 and SAFE-02 hold only for checkouts containing Phase 12.
- **Limit L2** (accepted at Gate A as an operational risk): the orchestrator's own GitHub writes and agent spawns,
  a role's own tools, `checks.sh` and Git or Copilot hooks neither check nor refuse. This does **not** mark SAFE-01
  met; SAFE-01 is left to the maintainer.
- **Open for the maintainer:** the `ui` and `security` surfaces confirmed in the per-job form add no reviewer.
