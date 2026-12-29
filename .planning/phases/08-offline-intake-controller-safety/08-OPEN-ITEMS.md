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
