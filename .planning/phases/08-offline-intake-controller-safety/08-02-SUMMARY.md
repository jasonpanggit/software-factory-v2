---
phase: 08-offline-intake-controller-safety
plan: "02"
subsystem: intake
tags: [v0.3, intake-01, provenance, eligibility, nomination-authority, invalidation, authority-transition, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-01: nomination contract against fakes, job.json nomination marker, nomination_binding(job), _nomination_store, tree_digest, import-direction guards"
provides:
  - "AC-301 rejection matrix against fakes (14 provenance tests), with the closed rejection-category set"
  - "Per-job nomination authority: revision-checked writes, effect ledger, revalidation and pause, write-ahead supersede-and-install transition with roll-forward"
  - "Store helpers: check_resume, record_resume, audit_transition, now(); NominationLockError and NominationConsumed"
affects: [08-03, 08-05, 08-06, 08-07]
actuals:
  tokens: 21500
  tasks: 2
  commits: 2
plan_head_before: 09d48fe93aeec7f4de34d1ebce3baa8bb974d810
plan_head_after: 671e560970fdab236eab35872570c90f6dde6209
tech-stack:
  added: []
  patterns: ["Write-ahead intent file plus idempotent apply steps; recovery rolls forward or leaves the job paused", "Every authority write names the expected revision; the compare-and-swap runs under a per-job flock", "A pending transition intent blocks every ordinary read of that job's authority (fail closed)"]
key-files:
  created: [factory/bin/_nomination_authority.py, tests/test_nomination_provenance.py, tests/test_nomination_invalidation.py]
  modified: [factory/bin/_nomination_provenance.py, factory/bin/_nomination_store.py, tests/nomination_fixtures.py]
key-decisions:
  - "A transition requires a PAUSED authority, the expected revision and an injected confirmed-in-flight predicate that returns exactly True."
  - "The transition audit entry lives in the existing bounded audit store (category 'authority transition') and carries comment keys and author ids, never a body or a login."
  - "A missing authority file is re-created from the marker only when no RESUME entry is attached to the job; otherwise it fails closed."
requirements-completed: []
duration: "not measured"
completed: 2026-12-29
status: complete
---

# Phase 8 Plan 02: Provenance Matrix, Active Nomination Authority, Invalidation and Atomic Transition Summary

**Phase 8 delivers the nomination CONTRACT against fakes. It is NOT a usable production nomination path:** the production executor never passes a nomination, no module outside the tests calls the authority, and a production comment-to-acceptance mapping is a separate future maintainer decision (P8-D1). INTAKE-01 stays unmet; only the local slice is evidenced on offline fixtures. Every resume result below is labelled: **contract only (fake executor); real cmd_publish re-entry not changed** (P8-D2). No Gate B was granted or used.

## Test counts (actual runner lines)

| Command | Result | Exit |
|---|---|---|
| Task 1 verify: `unittest -v test_nomination_provenance` | `Ran 14 tests in 0.178s` / `OK` | 0 (first run failed, see Deviations 4) |
| Task 2 verify 1: invalidation + provenance | `Ran 23 tests in 0.298s` / `OK` (re-run on the final files: `Ran 23 tests in 0.318s` / `OK`) | 0 |
| Task 2 verify 2, new tests | `Ran 55 tests in 5.967s` / `OK` (32 from 08-01 plus 23) | 0 |
| Task 2 verify 2, full discovery | `Ran 716 tests in 206.473s` / `OK` | 0 (whole command exit 0) |

**Before/after `Ran N`:** before `Ran 693 tests in 192.162s` (end of 08-01, recorded in 08-01-SUMMARY.md); after `Ran 716 tests in 206.473s`; 716 = 693 + 23 = baseline 661 + 55. The plan's legacy-unchanged gate (`git diff --quiet $BASELINE_COMMIT -- <every baseline test file>`) passed inside command 2. The nomination suites alone (tracer, store, imports, provenance) were also run together before the Task 1 commit: `Ran 46 tests ... OK`.

## Accomplishments

- **Task 1 (commit eb8ec67):** 14 tests in tests/test_nomination_provenance.py. Two small fail-closed additions to `validate_event`: the re-fetched record must positively say it is an issue (`is_pull_request is False`; missing or ambiguous is `provenance unestablished`), and a payload may optionally CLAIM a body or creation time, which is only ever compared with the re-fetch (a difference is `comment mismatch`). Fixture additions: a spy on the permission reader (`asked`), `rejection_category` helper.
- **Task 2 (commit 671e560):** factory/bin/_nomination_authority.py and 9 tests in tests/test_nomination_invalidation.py; store helpers; fixture helpers (`bound_job`, `crash_after_writes`, `Crash`, a `requested` spy on the provider).

## Scenario-to-test mapping (19 owned scenarios)

| Scenario | Test |
|---|---|
| Nomination provenance | `test_nomination_provenance.test_scenario_nomination_provenance` |
| Spoofed actor | `test_scenario_spoofed_actor` |
| Mismatched comment | `test_scenario_mismatched_comment` |
| Mismatched target | `test_scenario_mismatched_target` |
| Unavailable re-fetch | `test_scenario_unavailable_re_fetch` |
| Forged created event | `test_scenario_forged_created_event` |
| Edit before admission | `test_scenario_edit_before_admission` |
| Unestablished creation provenance | `test_scenario_unestablished_creation_provenance` |
| Missing provenance | `test_scenario_missing_provenance` |
| Pull-request comment rejection | `test_scenario_pull_request_comment_rejection` |
| Reaction and label authority | `test_scenario_reaction_and_label_authority` (includes the `creation_issue` label pin) |
| Permission denial | `test_scenario_permission_denial` |
| Permission uncertainty | `test_scenario_permission_uncertainty` |
| Edited-request invalidation | `test_nomination_invalidation.test_scenario_edited_request_invalidation` |
| Deleted-request invalidation | `test_scenario_deleted_request_invalidation` |
| Resume after deletion | `test_scenario_resume_after_deletion` |
| Per-effect checks after transition | `test_scenario_per_effect_checks_after_transition` |
| Authority transition crash | `test_scenario_authority_transition_crash` |
| Invalid resume nomination | `test_scenario_invalid_resume_nomination` |

Non-scenario tests: `test_audit_never_contains_body_or_secret` (provenance); `test_authority_revalidate_pauses_on_edit`, `test_authority_stale_revision_refused`, `test_authority_inactive_and_fail_closed` (invalidation). Totals: 14 + 9 = 23.

## Final audit-category set

Provenance rejection categories (13, closed, `_nomination_provenance.CATEGORIES`): missing provenance; not a created event; not an issue; target mismatch; re-fetch unavailable; comment mismatch; actor mismatch; body not the exact command; edited or edit marker not equal to creation time; provenance unestablished; ineligible; permission uncertain; stale. Store audit categories add `tombstone ceiling` (08-01) and `authority transition` (new). `authority transition` can only be written by `audit_transition` (`audit()` refuses it) and its entry holds `from_key`, `from_author`, `to_key`, `to_author` (stable ids) besides seq, time and category.

AuthorityError categories (never free text): inactive; authority unreadable; authority mismatch; transition pending; stale revision; paused; not paused; in-flight unconfirmed; invalid resume nomination; consumed identity; effect already begun; effect not started; effect not refusable; invalid effect; transition conflict; and the pause reasons nomination edited, nomination deleted, re-fetch unavailable, re-fetch ambiguous, eligibility lost, transition conflict.

## Guard mutations (all in throwaway temp copies of factory/, tests/ and .github/agents; nothing in the tree mutated; copies removed)

- **A1** (Task 1, edit-marker comparison always passes): `test_scenario_forged_created_event` (both subtests) and `test_scenario_edit_before_admission` failed; `test_scenario_unestablished_creation_provenance` did NOT fail, because its inputs are rejected by the establishment check that runs before the comparison. **A2** (also disabling the marker-establishment check): all three failed, 17 failures in total. Interpretation recorded under Interpretations 3.
- **B** (Task 1, permission read error defaults to `write`): `test_scenario_permission_uncertainty` (three error subtests) and `test_audit_never_contains_body_or_secret` failed.
- **C** (Task 2, no write-ahead intent): `test_scenario_authority_transition_crash` failed its assertions at write counts 1, 2 and 4 and in the record-conflict variant, and errored at count 3 and in the corrupt-intent variant; three collateral tests also errored (`test_authority_inactive_and_fail_closed`, `test_scenario_per_effect_checks_after_transition`, `test_scenario_resume_after_deletion`), because the apply step unlinks an intent that was never written. The crude mutation therefore kills more than the crash test; the crash test fails on its own assertions.
- **C2** (store audit not idempotent): `test_scenario_authority_transition_crash` failed at write count 4 (the roll-forward after the audit was already written duplicated the entry).
- **D** (`revalidate` treats an unavailable re-fetch as valid): `test_scenario_deleted_request_invalidation` failed (subtest `unavailable`).
- **E** (extra, my own: remove the revision compare-and-swap inside `_commit`): SURVIVED the first test version because every public method also pre-checks the revision. I strengthened `test_authority_stale_revision_refused` with a read-then-write race (patching `_active_state` to return an old snapshot after a competing writer committed); the same mutation then failed that test. The original, un-strengthened test was not weakened.
- Command 2's legacy-unchanged and equality gates: their mutation (modified file in a temporary git repo, failing synthetic module) is recorded once in 08-01-SUMMARY.md and referenced here; not re-run.

## Deviations from Plan

1. **[Rule 2] Provenance hardening.** Positive issue check on the re-fetched record and the optional payload body/created_at claims (see Accomplishments). Both are stricter than HEAD; no 08-01 test changed or failed.
2. **[Rule 2] Store additions beyond "disposition update to RESUME and lookup by key".** `check_resume` (pre-intent refusal: window, consumed identity, ceiling), `record_resume` (idempotent RESUME entry bound to the job), `audit_transition`, `now()`, the `authority transition` audit category and schema, `NominationLockError`, `NominationConsumed`. `admit_resume` from 08-01 is unchanged. `lookup by key` already existed as `read_record`.
3. **[Rule 1] Test expectation I got wrong.** `ScriptedProvider({})` (an empty re-fetched dict) is rejected as `provenance unestablished` (the new positive issue check runs first), not `comment mismatch`. This was my own new test; the expectation was corrected and a `{"is_pull_request": False}` case added for `comment mismatch`.
4. **Task 1 verify, first run.** Failed on that one assertion (item 3); re-run passed. No check was loosened.
5. **Test strengthening after mutation E** (see above).
6. **Bash scratch use.** One scratch note file in /tmp (the temp-copy path) was written by shell redirection and removed; two no-op shell commands ran. No repository file was written from bash. Two of my own edits briefly damaged files (a deleted `if self.unavailable:` line in tests/nomination_fixtures.py, restored before any run; a dropped pair of lines in a temp mutation copy, re-copied from the real tree).
7. **State updates not done.** `gsd_run` is not available in this environment and, like the 08-01 documentation commit (which carried only its SUMMARY), this documentation commit carries only this file. STATE.md, ROADMAP.md and REQUIREMENTS.md were not modified; `requirements-completed` is empty (INTAKE-01 stays unmet).

## Interpretations (for maintainer confirmation)

1. **Transition requires a paused authority.** The spec says "resumes a paused job"; a healthy authority cannot be replaced by a later comment.
2. **Locks.** The plan says the transition is taken "under the job's run lock". That lock lives in the executor and is not reachable at this layer. The transition requires the creation-lock proof (the store demands it) plus a per-job authority flock. Whether 08-05 should add the run lock is open.
3. **Mutation A wording.** "Make the edit-marker comparison always true" was read as "the comparison always passes". That fails two of the three named tests; the third needs the establishment check disabled too (A2). Reported rather than altering the test.
4. **Spoofed actor.** The payload/author mismatch is rejected (`actor mismatch`) BEFORE any permission read, so the reader is never asked about the payload's actor. The plan's wording ("the actor it was asked about") is checked as: `asked` never contains the payload actor; the positive control shows `asked == [re-fetched author]`.
5. **Mismatched target** maps by where the mismatch is: payload versus configured target is `target mismatch` (before any re-fetch); payload versus re-fetched repository or issue is `comment mismatch`.
6. **Deletion signal.** The fake provider signals a deleted comment with `KeyError`; the authority treats a `LookupError` as `nomination deleted`, any other exception or a non-dict as `re-fetch unavailable`, and an id, repository, issue or author disagreement as `re-fetch ambiguous`. The real provider's deletion semantics are UNKNOWN.
7. **Revalidation compares** exact body and `updated_at == recorded created_at` (never edited), plus id, repository, issue and author. `begin_effect` revalidates itself; `confirm_effect`, `mark_unknown` and `refuse_effect` do not, so the outcome of an already started effect stays recordable while paused. `begin_effect` on a `refused` effect is allowed; on started, confirmed or unknown it is refused (no replay).
8. **The in-flight predicate** is the only in-flight check; the ledger's `started` or `unknown` entries do not by themselves block a transition (plan 08-07 supplies the real predicate).
9. **Pending intent blocks use.** While a `t-<job>.json` intent exists, `load` and every ordinary operation raise `transition pending`; only `recover` proceeds. When recovery cannot establish completion (the new identity became consumed, the authority revision moved, the intent is unreadable, the audit store is invalid) the authority is paused with reason `transition conflict` (one active, old or new), and the intent is kept as `t-<job>.conflict.json`. A second conflict overwrites the previous forensic file. There is no unlock tool.
10. **Marker after a transition.** job.json still names the original nomination (no schema change). `load` accepts a marker key that is the active key or appears in history, and rejects anything else (`authority mismatch`).
11. **Authority location.** `<state root>/authority/` beside the store directory, owner-only, files `a-<job>.json`, lock `.a-<job>.lock`, intent `t-<job>.json`.
12. **Test sandbox limits.** The invalidation sandbox uses tombstone ceiling 30 and headroom 2 (not the declared 6 and 2) so several jobs fit in one store; ceiling behavior is covered in 08-01 and at the declared values there.

## Open items and limitations

- **Not wired.** Nothing in `job`, the executor or the runner calls the authority; the shared per-effect checkpoint is plan 08-03, the real confirmed-in-flight predicate is plan 08-07, authority transfer semantics (AC-307) are plan 08-05.
- **Pinning** (from 08-01): the new module is imported by nothing in production and is not pinned by any grant; pinning is a maintainer decision before production use or Gate B.
- **State loss.** Authority files sit in the gitignored state tree. A deleted authority file for a job that never had a transition is re-created from the marker as revision 1, unpaused, with an empty ledger: this loses a pause and the effect ledger, so a replay becomes possible. After a transition the missing file is detected (a RESUME entry is attached to the job) and fails closed. Genesis and divergence detection belong to plan 08-06.
- **Size.** History is unbounded by count; the 64 KiB file limit makes an oversized authority fail closed (unreadable) rather than truncate.
- **Unknown by design.** Real delivery authenticity, the permission query, the check-to-effect race, deletion semantics and the edit marker's reliability (U-06, U-07, U-10). P-08 stays open and the allowlist is an injected fixture value.
- **Ceiling at transition.** A transition at a full ceiling is refused before the intent (`invalid resume nomination`, audited as `tombstone ceiling`); during a roll-forward the same refusal becomes a conflict.
- **Eligibility is not re-read at transition** except through full validation of the NEW nomination; loss of the original author's eligibility is the checkpoint's concern (plan 08-03).

## Evidence rows (offline, fixture-based; not proof of GitHub or Actions behavior)

E-01 and E-04 (provenance matrix, bounded audit, no body or secret in audit) and the reaction and label part of E-03 from Task 1; E-03 (invalidation) and E-21 (transition level) from Task 2. Both E-03 and E-21 carry the label: contract only (fake executor); real cmd_publish re-entry not changed.

## Known Stubs

None. `FixtureAcceptanceSupplier` remains a tests-only fake; no production module references it (guard test passes).

## Threat Flags

None beyond the plan's threat model (T-08-07 to T-08-10, T-08-SC). New local file surface: the `authority/` directory (owner-only, no-follow reads and atomic writes). No network, model, sandbox, GitHub, Actions, merge or credential access occurred; no package was installed; `.factory-credentials.env` was not read; no push.

## Correction added 2026-12-29 (remediation C, D2; the text above is left as written)

Statements in this summary that production never imports or calls the modules of this plan (P8-D1 wording: "imported by nothing in production", "nothing in production calls ...") are false as worded for `_nomination_authority`: `factory/bin/job` and `_nominated_runner.py` import it through `_effect_checkpoint` and `_nomination_store`, and the checkpoint hooks they call return immediately for a job without the `nomination` marker. Legacy inactivity is argued and tested, not proven. See 08-REMEDIATION-C.md and 08-OPEN-ITEMS.md.

## Self-Check: PASSED

Created files exist (factory/bin/_nomination_authority.py, tests/test_nomination_provenance.py, tests/test_nomination_invalidation.py); commits eb8ec67 and 671e560 are ancestors of HEAD; `commits: 2` is measured from the ledger (`git rev-list --count 09d48fe..HEAD` at HEAD 671e560); the documentation commit that carries this file follows and is not counted.
