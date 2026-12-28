---
phase: 07-design-readiness
plan: "02"
subsystem: documentation
tags: [v0.3, decision-record, spec-kit, intake-01, host-02, design-only]
requires:
  - phase: 07-design-readiness
    provides: "07-DESIGN-INVENTORY.md (EX, OM, GAP and PROP rows)"
  - phase: 04-design-readiness
    provides: "Locked decisions D-01 to D-07"
provides:
  - "Decision record DR-01 to DR-13 with alternatives, recommendation, evidence needed, status and second-host flag"
  - "Spec Kit specification 003 for INTAKE-01 and HOST-02 with AC-301 to AC-315"
affects: [07-03, 08-offline-intake-and-controller-safety-slice]
actuals:
  tokens: 16977
  tasks: 2
  commits: 2
plan_head_before: 863e193b5d4299f3f050a7fb677d007c8e16b7a1
plan_head_after: f088720ea94a97b830f4213e15d9f446bfa29e7e
tech-stack:
  added: []
  patterns: ["Each decision carries a status that names its settled and open parts; second-host aspects are flagged NOT PROVABLE FROM OFFLINE FIXTURES and no mechanism is selected."]
key-files:
  created: [.planning/phases/07-design-readiness/07-DECISIONS.md, specs/003-durable-intake-controller-safety/spec.md, .planning/phases/07-design-readiness/07-02-SUMMARY.md]
  modified: []
key-decisions:
  - "D-01 to D-07 carried as locked; D-08 to D-10 left with deferred HOST-01; D-09 overlap with D-07 noted."
  - "DR-07 RESOLVED by D-07 and D-06; DR-06 UNRESOLVED; the other eleven PROPOSED."
requirements-completed: []
duration: "not measured"
completed: 2026-12-28
status: complete
---

# Phase 7 Plan 02: Decision Record and Specification Summary

**A thirteen-decision record (one RESOLVED, eleven PROPOSED, one UNRESOLVED) and a Spec Kit specification with fifteen acceptance criteria, each tracing to Phase 04 D-01 to D-07 and DR-01 to DR-13, with every second-host aspect marked not provable from offline fixtures.**

## Performance

- **Duration:** Not measured.
- **Tasks:** 2 (both auto).
- **Files:** two design documents plus this summary. Nothing under `factory/` or `tests/` changed.

## Accomplishments

- Task 1 wrote `07-DECISIONS.md`: boundary statement, summary table, DR-01 to DR-13 each with Question, Owns, Existing code (inventory EX, OM and GAP rows), Alternatives with trade-offs, Recommendation, Evidence needed (offline versus live or second-host), Status and Second host, and an Open Items table.
- Task 2 wrote `specs/003-durable-intake-controller-safety/spec.md`: scope, AC-301 to AC-315, 36 offline fixture scenarios, existing code extended and must-not-change list, requirement, decision and alternatives traceability, ASVS Level 1 design coverage, evidence boundary and unresolved blockers.

## Decision Table

| ID | Title | Status | Recommendation |
|----|-------|--------|----------------|
| DR-01 | Durable nomination storage and deduplication key | PROPOSED | Durable record keyed on repository, issue and comment id beside the intent record, bounded retention |
| DR-02 | Request and actor provenance binding | PROPOSED | Bind stable ids, exact body, creation event and eligibility snapshot into the record and admission identity |
| DR-03 | Edited-nomination invalidation | PROPOSED | Re-fetch and compare before start and resume; deletion alike; edits, reactions and labels never grant authority |
| DR-04 | Permission re-check before each protected effect | PROPOSED | Add permission and allowlist re-check to the existing launch boundary; unbound effect stays blocked |
| DR-05 | Controller exclusivity | PROPOSED | Local ownership record with fake-competitor deferral; cross-host exclusivity not claimed (not provable offline) |
| DR-06 | External-effect fence | UNRESOLVED | Define fence by obligations only; CAS, lease, timeout and heartbeat are not fences (D-07); cross-host mechanism open |
| DR-07 | Ambiguous-effect handling | RESOLVED | Never blindly replay or cancel; UNKNOWN stays UNKNOWN until authoritative reconciliation (D-07, D-06) |
| DR-08 | Bounded concurrency and failure isolation | PROPOSED | Default one; job-local failure isolated, shared-authority or repository-safety failure pauses affected jobs; numbers declared in Phase 8 |
| DR-09 | State genesis and divergence | PROPOSED | Explicit local genesis, no silent recreation, pause on divergence; shared source not selected (not provable offline) |
| DR-10 | Late-write quarantine and unique attempt identities | PROPOSED | Composite attempt identity, spent-identity refusal, stored quarantine state; cross-host late writes not provable offline |
| DR-11 | Recovery gating | PROPOSED | Reconcile all in-flight effects, no automatic takeover, fresh nomination resumes same job; cross-host fence part not provable offline |
| DR-12 | Bounded retries | PROPOSED | Finite declared limit for confirmed pre-dispatch failures only, persisted across restart, never for ambiguous effects |
| DR-13 | Bounded wake-up-only reconciliation | PROPOSED | Durable nominations are hints; bounded pass; wake-up never grants authority or dispatches |

## Task Commits

1. **Task 1: Decision record DR-01 to DR-13** — `69b70e6`
2. **Task 2: Spec Kit specification** — `f088720`

`commits: 2` is measured from the persisted plan ledger (`863e193..f088720`), before this summary commit.

## Verification

All eight `<automated>` blocks were extracted unmodified from the plan file and run against the finished documents.

| Block | Check | Result |
|-------|-------|--------|
| 1 (Task 1) | DR sections, required fields, status values, second-host values, summary-table status match, DR-05/06/11 not-provable text | PASS (exit 0) |
| 2 (Task 1) | Topic literals, CAS/lease/heartbeat non-fence text, Owns lines, D-07/D-08/D-09/D-10/HOST-01 paragraph | PASS (exit 0) |
| 3 (Task 1) | No token-shaped strings, no trailing whitespace | PASS (exit 0) |
| 4 (Task 1) | `factory/` and `tests/` identical to base d6b100c, nothing untracked | PASS (exit 0) |
| 5 (Task 2) | Headings, 15 unique AC paragraphs each citing D or DR, no D-08/09/10 in criteria, all DR cited, at least 20 scenarios, traceability and alternatives table shape | PASS (exit 0) |
| 6 (Task 2) | ASVS header, three surface rows, categories, Status, blocker rule | PASS (exit 0) |
| 7 (Task 2) | Gate separation, second-host and file-name literals, no HOST-01 in a criterion, no trailing whitespace | PASS (exit 0) |
| 8 (Task 2) | `factory/` and `tests/` identical to base d6b100c | PASS (exit 0) |

Every block passed on its first run; no check was weakened or edited. The Task 1 blocks were run before the Task 1 commit and the Task 2 blocks before the Task 2 commit.

## Deviations from Plan

- **STATE.md, ROADMAP.md and REQUIREMENTS.md were not updated, and no metadata commit of those files was made.** The maintainer-approved boundary limits writes to documents named in the plan, so the standard state, roadmap-progress and requirements updates were skipped, as in plan 07-01. The orchestrator or maintainer should record plan 07-02 completion.
- `specs/003-durable-intake-controller-safety/` did not exist; the directory was created with `mkdir` before writing the specification, as the plan's "directory content" wording implies. No other file was created.
- The reading was limited to the documents the plan names plus a one-line search of `factory/bin/job` and the first lines of `factory/config.json` to confirm that the concurrency value comes from configuration (see Notes on the inventory).

## Notes on the inventory (no inventory row was edited)

I found no inventory row that I believe is wrong. One wording point for the maintainer: GAP-12 is marked MET for "defaults to one". The code reads `CONCURRENCY = CONFIG["concurrency"]` (`factory/bin/job:88`) and the checked-in value is 1 (`factory/config.json:2`), so the clause is met by the configured value; I did not check whether a missing key has a code-level default. DR-08 therefore says "configured cap with default one" and makes no claim beyond the configured value. The inventory's inferred (not exercised) staged-but-unpublished duplicate-check window is carried into DR-01 and a fixture scenario as stated, not as a confirmed defect.

## Issues Encountered

None. No plan instruction or verify check was found to be broken.

## Known Stubs

None.

## Threat Flags

None. The work is documents only and adds no endpoint, authentication path or file-access surface.

## User Setup Required

None.

## Next Phase Readiness

Plan 07-03 can cite AC-301 to AC-315 and DR-01 to DR-13. The maintainer should answer the Open Items in `07-DECISIONS.md`; DR-06 and the cross-host parts of DR-05, DR-09, DR-10 and DR-11 stay open and not provable from offline fixtures. This plan grants neither Gate A nor Gate B.

## Self-Check: PASSED

- FOUND: `.planning/phases/07-design-readiness/07-DECISIONS.md`
- FOUND: `specs/003-durable-intake-controller-safety/spec.md`
- FOUND: commit `69b70e6` and commit `f088720` (ancestors of HEAD)
- Nothing under `factory/` or `tests/` differs from base d6b100c.

---
*Phase: 07-design-readiness*
