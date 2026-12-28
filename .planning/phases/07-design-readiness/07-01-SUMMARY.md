---
phase: 07-design-readiness
plan: "01"
subsystem: documentation
tags: [v0.3, design-inventory, intake-01, host-02, read-only]
requires:
  - phase: 06-optional-controlled-live-proof
    provides: "Local ordinary-run proof, admission code and the 661-test offline suite record"
provides:
  - "Cited inventory of existing, operator-manual and gap behavior for INTAKE-01 and HOST-02"
  - "Extension points, must-not-change list and labelled PROP proposals for plans 07-02 and 07-03"
affects: [07-02, 07-03, 08-offline-intake-and-controller-safety-slice]
actuals:
  tokens: 7846
  tasks: 2
  commits: 2
plan_head_before: c28d1fd0a80cb804aaae24a3fedeee72e165ae8b
plan_head_after: 63823ce9e460153b6596f6382a80c86c4d0966d9
tech-stack:
  added: []
  patterns: ["Every inventory claim carries a file:line citation anchored by a backticked symbol; absences are re-runnable ABSENT(term, scope) search records."]
key-files:
  created: [.planning/phases/07-design-readiness/07-DESIGN-INVENTORY.md, .planning/phases/07-design-readiness/07-01-SUMMARY.md]
  modified: []
key-decisions:
  - "No design choice was made; the inventory records facts and labelled proposals only, and the decision record (plan 07-02) decides."
requirements-completed: []
duration: "not measured"
completed: 2026-12-28
status: complete
---

# Phase 7 Plan 01: Design Inventory Summary

**A cited inventory separates what the current code already does for INTAKE-01 and HOST-02 (16 existing behaviors, 4 operator-manual practices) from 24 gap rows, and names the code the v0.3 design extends and must not change.**

## Performance

- **Duration:** Not measured.
- **Completed:** 2026-12-28
- **Tasks:** 2 (one tracer, one auto)
- **Files:** 1 design document created, plus this summary. Nothing under `factory/` or `tests/` changed.

## Accomplishments

- Task 1 traced one thread (a second nomination for an issue that already has a job) through the admission hold, the intent record, the creation and per-job locks and the concurrency cap, with each step cited and classified.
- Task 2 completed the inventory: 16 existing-behavior rows each with a code and a test citation, 4 operator-manual rows, 24 gap rows (every sentence-level INTAKE-01 and HOST-02 obligation, plus bounded retries, plus effects inside a launched role subprocess added after review), extension points, a must-not-change list and 9 PROP proposals.
- All seven plan verify blocks pass (see Verification).

## Key Findings

Existing behavior (local, single checkout, single host): a second request for an issue with a published job is refused under the creation lock; a pending intent consumes capacity and a published or cancelled intent without its job makes admission refuse (two separate cases); the cap is read from configuration and is 1 in the checked-in configuration; consumed, interrupted and uncertain actions are not replayed; a launch can be reserved once; an interrupted merge is reconciled by read-back; the check poll is bounded; retired jobs are pinned; accepted-hooks is limited to maintainer intake and one approved issue; cancellation is refused once later work may have started.

Operator-manual only: the maintainer acceptance is a field the operator writes into the grant, the acting identity is the runner's local GitHub login, each protected action needs an operator-supplied decision reference, and nomination is a manual controller run. No code read ties any of these to a GitHub actor or event.

Real gaps (INTAKE-01): there is no delivery, event or request identity (deduplication keys on the local issue number or job id); no field for the nominating actor; no edit-event handling (only an issue-body digest binding); no lookup of the nominator's permission and no permission evidence to bind to an effect; the per-effect re-check covers run, grant and issue digest but not current permission; no comment-style request path; no wake-up reconciliation.

Real gaps (HOST-02): exclusivity is same-host advisory locking only; no controller identity, cross-host deferral, fencing, transfer-safe recovery, late-write quarantine, explicit state genesis or divergence handling; no classification of job-local versus shared-authority failures. Clauses met by the current code: bounded concurrency defaulting to one, and no takeover on timeout (met by the absence of any takeover, lease or heartbeat path); ambiguous effects are not blindly replayed locally.

Second-host items (GAP-10, GAP-11, GAP-14, GAP-17, GAP-19) are marked as not provable from offline fixtures; no second-host mechanism is selected. A gap found by the review of this inventory and confirmed against the code: `publish` creates the staged folder before it writes the intent record, so in that step no hold exists, the duplicate check skips the staged folder and the cap does not guard it (`tests/test_nominated_integration.py:301` shows no hold and an available slot when the intent write fails); the earlier statement that the cap was the guard in that window was wrong. Also noted after review: the run lock is keyed by the run path and the creation lock only serializes creation, so neither is target-wide exclusivity; the launch boundary wraps the model launch and is not a check before each remote effect (publication is a push and a separate pull-request creation); and effects inside a launched role subprocess are not intercepted by a controller-side check (GAP-24).

## Task Commits

1. **Task 1: Trace one nomination thread** — `24ea9b7`
2. **Task 2: Complete the inventory** — `63823ce`

`commits: 2` is measured from the persisted plan ledger (`c28d1fd..63823ce`), before the summary commit.

## Verification

All seven `<automated>` blocks of the plan were extracted from the plan file and run unmodified.

| Block | Check | Result |
|-------|-------|--------|
| 1 (Task 1) | Headings, tracer thread of at least four citations across two files, anchored citations | PASS (exit 0) |
| 2 (Task 1) | `factory/` and `tests/` identical to base d6b100c, nothing untracked | PASS (exit 0) |
| 3 (Task 2) | EX/OM/GAP table shape, kinds, anchored citations, second-host flag | PASS (exit 0) |
| 4 (Task 2) | ABSENT search records re-run read-only; zero hits | PASS (exit 0) |
| 5 (Task 2) | Obligation coverage, Must Not Change sources, PROP rows, anchoring | PASS (exit 0) |
| 6 (Task 2) | No trailing whitespace | PASS (exit 0) |
| 7 (Task 2) | `factory/` and `tests/` identical to base d6b100c | PASS (exit 0) |

Two runs failed first and were fixed in the document, not in the check: a citation anchored only by a four-character symbol (`load`) was re-anchored on `fcntl.flock`, and the proposals paragraph did not contain the required "not block" statement.

## Deviations from Plan

- **STATE.md, ROADMAP.md and REQUIREMENTS.md were not updated.** The maintainer-approved boundary limits writes to the documents named in the plan, so the standard GSD state, roadmap-progress and requirements updates and the metadata commit were skipped; only this summary was added. The orchestrator or maintainer should record plan 07-01 completion.
- Absence searches ran over all of `factory/bin` (term-level hit lists), and short excerpts of `factory/bin/doctor` and `factory/bin/_nominated_executor.py` were seen only through those searches, although the plan names only the files in its read list. Claims about them are limited to the cited lines; the inventory records this in its Method section.
- Several test citations are by test name only (bodies not read); the inventory marks them as such.
- The 661-test figure was not re-measured. The "Ran 661 tests" CI rerun is recorded as maintainer-reported, as the plan instructs.

## Revised After Review

This summary was revised after two independent review rounds. The inventory was corrected (staging-window claim, EX-01 split into a capacity-hold case and a refusal case, GAP-01, GAP-06, GAP-10, GAP-13 slot counting, the launch-boundary extension-point wording and PROP-05) and gained GAP-24 (effects inside a launched role subprocess). The original task commits are unchanged; The corrections are in the later commits `dddb080` and `3ae9750`. All seven plan verify blocks were re-run after the corrections and pass.

## Issues Encountered

None. No plan instruction or verify check was found to be broken.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, authentication path or file-access surface was introduced; the work is a document only.

## User Setup Required

None.

## Next Phase Readiness

Plan 07-02 (decision record and specification) can cite GAP-NN, EX-NN and PROP-NN identifiers. This plan creates neither Gate A nor Gate B authority.

## Self-Check: PASSED

- FOUND: `.planning/phases/07-design-readiness/07-DESIGN-INVENTORY.md`
- FOUND: commit `24ea9b7` and commit `63823ce` (ancestors of HEAD)
- Nothing under `factory/` or `tests/` differs from base d6b100c.

---
*Phase: 07-design-readiness*
