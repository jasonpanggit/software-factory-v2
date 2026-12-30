BASELINE_COMMIT=0c96594c14c05de3f452646ae1a26c5b49c4c869
BASELINE_LEGACY_RAN=661

---
phase: 08-offline-intake-controller-safety
plan: "01"
subsystem: intake
tags: [v0.3, intake-01, nomination, durable-record, replay-protection, audit, offline, fixture-only, gate-a]
requires:
  - phase: 07-design-readiness
    provides: "AC-301, AC-302, AC-304; decisions D-01 to D-04, DR-01, DR-02; P-01 to P-07"
provides:
  - "Nomination CONTRACT against fakes: untrusted-event validation against a re-fetch, durable record plus disposition, dedup, tombstones, fail-closed window, bounded audit, job.json nomination marker"
  - "cmd_create(nomination=...) keyword-only gate on the admission path only"
  - "Structural guards: import direction, offline imports, no production acceptance source"
affects: [08-02, 08-03, 08-04, 08-05, 08-06, 08-07, 08-08]
actuals:
  tokens: 25900
  tasks: 3
  commits: 3
plan_head_before: 6f6e7b19ba1300ab22cfbf62f759b87065022891
plan_head_after: 8530563a544c861190e0c89459fb0ffc7349031a
tech-stack:
  added: []
  patterns: ["Gate context lives in a module that persists in sys.modules (configure_gate/gate_store/reset_gate) because with_job_intake re-executes the job script on every call", "One atomic file per nomination key holds record and disposition together"]
key-files:
  created: [factory/bin/_nomination_store.py, factory/bin/_nomination_provenance.py, tests/nomination_fixtures.py, tests/test_nomination_tracer.py, tests/test_nomination_store.py, tests/test_nomination_imports.py]
  modified: [factory/bin/job, .gitignore]
key-decisions:
  - "State-tree 'unchanged' comparison excludes only an empty regular file named .lock (legacy all_jobs()/load() creates one beside every existing job); a positive control shows real changes are detected."
  - "Retention starts at the terminal disposition and is strict (kept at exactly 300 s, tombstoned at 301)."
  - "Tombstone pruning is strict (kept at age 960, pruned at 961) measured from comment creation time."
requirements-completed: []
duration: "not measured (resumed after a stop in Task 1)"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 01: Nomination Tracer, Durable Record and Replay Protection Summary

**Phase 8 delivers the nomination CONTRACT against fakes. It is NOT a usable production nomination path:** a `/factory run` comment supplies none of the fields the admission path needs (decision, reference, risk, surfaces), no production acceptance source exists, the production executor never passes a nomination, and a production comment-to-acceptance mapping is a separate future maintainer decision (P8-D1). INTAKE-01 stays unmet; only the local slice is evidenced on offline fixtures. No Gate B was granted or used.

## Performance

- **Duration:** not measured. Task 1 was started by an earlier executor, stopped on the `.lock` assertion, and resumed here after the maintainer amended the plan (commit 6f6e7b1).
- **Tasks:** 3 of 3 complete, three task commits plus the documentation commit that carries this file.
- **Baseline vs after:** baseline `Ran 661 tests ... OK` at BASELINE_COMMIT (first two lines of this file); after `Ran 693 tests in 192.162s ... OK`; 693 = 661 + 32 new (10 tracer + 17 store + 5 import-guard). Legacy test files are byte-identical to the baseline commit (the plan's `git diff --quiet` gate exited 0).

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify 1: `unittest -v test_nomination_tracer` | `Ran 10 tests in 4.985s` / `OK` | 0 |
| Task 1 verify 2: tracer + test_capacity_safety + test_nominated_integration | `Ran 75 tests in 58.276s` / `OK` | 0 |
| Task 2 verify: store + tracer | `Ran 27 tests in 5.833s` / `OK` | 0 |
| Task 3 verify, new tests | `Ran 32 tests in 5.819s` / `OK` | 0 |
| Task 3 verify, full discovery | `Ran 693 tests in 192.162s` / `OK` (equals 661 + 32) | 0 (whole command exit 0) |

## Accomplishments

- **Task 1 (commit bcdbf32), tracer:** fake created-comment event, re-fetch, eligibility, durable record, dedup, then the admission-branch `cmd_create` under the existing fixture environment, so the REAL `publish` and REAL `require_slot` (hence `holds`) run. Spies on `_intake_admission.publish`/`holds` prove: ADMITTED = 1 publish and at least 1 holds; QUEUED = 0 publish and at least 1 holds; IGNORED_DUPLICATE = 0 publish and 0 holds, no job, jobs tree unchanged; legacy control = 0 publish, at least 1 holds, job.json has no `nomination` and no `admission` key. `cmd_create` gained keyword-only `nomination=None` plus three helper functions in `factory/bin/job`; `identity()`, `_valid_identity`, `publish`, `holds`, `_intake_admission.py`, the executor and the runner are untouched.
- **Task 2 (commit 597630e), T301 contract:** expiry into minimal tombstones, strict prune, ceiling with RESUME headroom, `mark_terminal`, `admit_resume`, `maintain`, `reconcile` under the creation-lock proof, bounded audit with fixed categories. 11 scenario tests, 5 limit tests (each limit at, beyond and across a restart) and the QUEUED-fills-the-ceiling test.
- **Task 3 (commit 8530563), guards:** `MODULE_RANKS` and AST scanners in `tests/nomination_fixtures.py`; `tests/test_nomination_imports.py` with five tests, each scan with a positive control.

## Amended `.lock` behavior (applied here)

`test_tracer_publish_and_holds_are_called` compares the jobs tree with `tree_digest` (tests/nomination_fixtures.py). It hashes every path and every file's content, and excludes ONLY an empty regular, non-symlink file named `.lock`, which legacy `load()` (reached through `all_jobs()`, which stays in `active_jobs`) creates beside every existing job. Positive control inside the same test, on a scratch copy of the jobs tree: a changed `job.json`, a new file, a new job directory, a non-empty `.lock` and a removed file each change the digest; an empty `.lock` alone does not, while a new directory beside it still does. Test count stayed at 10 because the control is `subTest`s inside the existing method.

## Scenario-to-test mapping (13 owned scenarios)

| Scenario | Test |
|---|---|
| Deduplication of redelivery | `test_nomination_tracer.test_scenario_deduplication_of_redelivery` (two forked contenders on one real lock file) |
| Duplicate during active job | `test_nomination_tracer.test_scenario_duplicate_during_active_job` (store level) and the real flow in `test_tracer_publish_and_holds_are_called` |
| Redelivery after retention | `test_nomination_store.test_scenario_redelivery_after_retention` |
| Stale delivery outside the admission window | `test_scenario_stale_delivery_outside_the_admission_window` |
| Tombstone ceiling | `test_scenario_tombstone_ceiling` |
| Ignored duplicate consumed | `test_scenario_ignored_duplicate_consumed` |
| Concurrent admission at the last tombstone slot | `test_scenario_concurrent_admission_at_the_last_tombstone_slot` |
| Crash at the ceiling | `test_scenario_crash_at_the_ceiling` |
| Unauthorized flood | `test_scenario_unauthorized_flood` |
| Tombstone pruning | `test_scenario_tombstone_pruning` |
| Staged-but-unpublished window | `test_scenario_staged_but_unpublished_window` (real flow with the intent write patched to fail) |
| Fresh nomination after terminal completion | `test_scenario_fresh_nomination_after_terminal_completion` (store level, see open items) |
| Audit retention limit | `test_scenario_audit_retention_limit` |

## Limit tests (all in tests/test_nomination_store.py, class StoreTestCase; each restarts by building a new store on the same directory)

| Limit | Test | At / beyond |
|---|---|---|
| Retention 300 | `test_limits_at_beyond_across_restart_retention` | 300 kept, 301 tombstone |
| Window 900 | `test_limits_at_beyond_across_restart_window` | 900 accepted, 901 refused |
| Margin 60 | `test_limits_at_beyond_across_restart_margin` | future 60 accepted, 61 refused; prune horizon window+margin shown with margin 10 (910 kept, 911 pruned) |
| Ceiling 6 / headroom 2 | `test_limits_at_beyond_across_restart_ceiling_with_headroom` (small ceiling 3 / headroom 1) plus `test_scenario_tombstone_ceiling` at the declared 6/2 | new work refused at ceiling minus headroom; RESUME up to the ceiling |
| Audit retention 8 | `test_limits_at_beyond_across_restart_audit_retention` (3) plus `test_scenario_audit_retention_limit` at 8 | at limit nothing dropped; beyond drops the oldest; sequence continues |

## Guard mutations (all in throwaway temp copies; nothing in the tree mutated; temp copies removed)

- **Task 1:** in a temp copy of factory/ and tests/, the admission publish branch in `cmd_create` was disabled (`if False:`), so a nomination went down the non-publishing path: `test_tracer_publish_and_holds_are_called` failed (`create did not start: nomination was not admitted: None`). Removing `_require_lock` from `admit` made `test_scenario_deduplication_of_redelivery` fail (`NominationStoreError not raised`). A first attempt errored for an unrelated reason (the copy lacked `.github/agents`); the copy was completed and re-run, the result above is from the corrected run.
- **Task 2:** inclusive prune comparison (`>=`): `test_scenario_tombstone_pruning` errored and `test_limits_at_beyond_across_restart_margin` failed. Ceiling counting only non-RESUME entries: `test_scenario_tombstone_ceiling` and `test_limits_at_beyond_across_restart_ceiling_with_headroom` failed. Retention expiring QUEUED entries: `test_ceiling_full_of_queued` failed (`0 != 4`).
- **Task 3 (gate shapes, in a temp git repo and temp modules):** the `git diff --quiet "$C" -- <legacy tests>` form exited 0 when unchanged, 1 after an edit and 1 after a deletion. The test-count shape exited 1 with one passing plus one failing module, and exited 1 with the failing module removed while the expected count stayed 2. (My first edit attempt raced the commit in a parallel call, so the baseline already contained the edit and the check wrongly exited 0; I re-did it in order and the correct result is the one recorded.)

## Deviations from Plan

1. **[Rule 1 - Bug in a test assertion] QUEUED listing.** After an ADMITTED job, the jobs directory legitimately contains that job's own published `.intake-intent-<action>.json`, so asserting the listing equals `[TARGET]` was wrong. The assertion is now stricter and exact: the listing before and after the QUEUED attempt is identical (no new intent, no new job directory) and the non-intent entries are `[TARGET]`. Same file, `tests/test_nomination_tracer.py`.
2. **[Rule 2] Operations the plan names only by behavior.** `mark_terminal`, `admit_resume` and `maintain` were added to the store because retention, the RESUME headroom and expiry cannot be exercised without them. They take the creation-lock proof like the other writers.
3. **SUMMARY layout.** The plan requires the two `BASELINE_` lines first in this file, so the YAML frontmatter follows them rather than starting the file. Tools that expect frontmatter on line 1 will need that handled; maintainer to confirm.
4. **Commits.** `commits: 3` in the frontmatter is measured from the ledger at write time (HEAD 8530563). The documentation commit that carries this file and the state updates follows and is not counted in it.

## Interpretations (for maintainer confirmation)

Accepted from the previous executor:
- The capacity callable reports `full` only for a `Refused` whose text starts with `concurrency `; any other `Refused` or exception propagates.
- `nominated_perform` patches `with_job_intake` around the real `perform`, so every non-create step is the real one.
- A distinct comment during an active job writes an IGNORED_DUPLICATE tombstone and counts against the ceiling.
- QUEUED or admitted-unpublished records for the same issue also make a distinct comment IGNORED_DUPLICATE.
- A comment dated more than 60 seconds in the future is refused as stale; a missing creation time is stale.
- The tombstone keeps digest and job id, with no body and no author.
- Fresh-nomination-after-terminal-completion is tested at store level because `cmd_create`'s existing-job refusal blocks any second job on the same issue (open item).

Added in this resumption:
- Retention runs from the terminal disposition (`mark_terminal`, or `terminal_at` at write for IGNORED_DUPLICATE and at reconcile for closed-unpublished) and is strict: a record is kept at exactly 300 s and becomes a tombstone at 301. QUEUED and admitted-unpublished records have no terminal time and are never expired or pruned.
- Pruning is strict (`age > window + margin`, i.e. kept at 960, pruned at 961) and applies to tombstones only, measured from comment creation time; it runs before counting and never to make room.
- The ceiling counts every entry on disk (full records and tombstones); new work is refused at ceiling minus headroom (4), RESUME at the ceiling (6). IGNORED_DUPLICATE tombstones also need a slot, so at a full ceiling a distinct duplicate is refused and audited instead of tombstoned.
- `reconcile` (under the creation-lock proof) also removes orphan `.validation-*` temporary files, rather than the constructor, because the constructor cannot prove no writer is active. Closed-unpublished is a nomination-record state only; it is not the P-03(b) job abandon. A job directory that exists with an unreadable or non-matching marker makes reconcile raise instead of guessing.
- The window check runs before the duplicate lookup, so a redelivery older than 900 s is refused as `stale` (audited) even if its tombstone still exists.
- Rank-0 foundation modules (`_validation_state`, `_intake_admission`) may import each other but no Phase 8 module; only `job` and `_nominated_runner` may import Phase 8 modules.

## Open items and limitations

- **Pinning.** Phase 8 modules are imported by `job` at run time but are not pinned by any grant (`_nominated_validation.py` lists unchanged). Pinning is a maintainer decision before production use or Gate B; repeat in 08-OFFLINE-REPORT.md.
- **State location.** `factory/.local-state/` is inside the checkout (gitignored). `git clean -fdx` or deleting the checkout removes replay protection; plan 08-06 turns that into a detected genesis loss. Flagged for the maintainer.
- **Fixture-only reach.** The tracer is reachable only through `nominated_perform` in tests/nomination_fixtures.py; the production executor never passes a nomination.
- **Disposition versus a real driver.** A returned QUEUED or IGNORED_DUPLICATE consumes the create action and leaves the run BLOCKED; how a real driver should handle that is not solved here.
- **Same-issue fresh nomination.** `cmd_create`'s existing-job refusal blocks a second job on the same issue even after the first is terminal, so a fresh nomination after terminal completion cannot be shown end to end through `cmd_create`; tested at store level only.
- **QUEUED fills the ceiling.** Four QUEUED entries fill the new-work ceiling and further new work is refused and audited; only RESUME still fits. This is the accepted fail-closed consequence of P-01 and P-06 (no queue-age cap), not a defect.
- **Unknown by design.** Real delivery authenticity, real permission query, the permission race and edit-marker reliability (U-06, U-07, U-10) stay UNKNOWN; P-08 (allowlist identity) is open and the allowlist is an injected fixture value.
- **Retention, window and similar values** are fixture declarations, not production configuration; there is no default for any.

## Evidence rows (offline, fixture-based; not proof of GitHub or Actions behavior)

E-01 and E-02 (single path), E-04 (audit retention part) and E-19 (declaration, retention, tombstone ceiling and headroom, margin, window, audit retention) are produced as far as the fixtures can; the rest of those rows belong to later plans.

## Known Stubs

None. `FixtureAcceptanceSupplier` is a deliberate tests-only fake with no production default (P8-D1); no production module references it.

## Threat Flags

None beyond the plan's threat model (T-08-01 to T-08-06, T-08-SC). No network, model, sandbox, GitHub, Actions, merge or credential access occurred; no package was installed; `.factory-credentials.env` was not read.
