---
phase: 07-design-readiness
plan: "03"
subsystem: documentation
tags: [v0.3, spec-kit-tasks, readiness, audit, intake-01, host-02, design-only]
requires:
  - phase: 07-design-readiness
    provides: "07-DESIGN-INVENTORY.md and the decision record DR-01 to DR-13"
  - phase: 07-design-readiness
    provides: "specs/003-durable-intake-controller-safety/spec.md (AC-301 to AC-317)"
provides:
  - "Sequenced Spec Kit tasks T301 to T312 (ten Phase 8 offline tasks under Gate A, two conditional Phase 9 tasks under Gate B) with AC, requirement and decision traceability"
  - "Readiness proposal: offline acceptance evidence E-01 to E-21 (all NOT YET PRODUCED), UNKNOWN and not-provable-offline items U-01 to U-12, unresolved decisions, maintainer policy choices P-01 to P-08, local-slice-versus-complete-requirement section, HOST-01 deferral, Stop/Go boundary, SC-1 to SC-4 crosswalk"
  - "Cross-document audit of the five Phase 7 documents"
affects: [08-offline-intake-and-controller-safety-slice, 09-optional-controlled-live-proof]
actuals:
  tokens: 8900
  tasks: 3
  commits: 3
plan_head_before: 9d62104050bb582c4811ebfcc75482af6b26bf6d
plan_head_after: 83d602e9d9cde3fb2a57c4f0dd49a440a6366251
tech-stack:
  added: []
  patterns: ["Every evidence row is NOT YET PRODUCED and traces to an AC and a task; every second-host aspect is marked NOT PROVABLE FROM OFFLINE FIXTURES and stays UNKNOWN."]
key-files:
  created: [specs/003-durable-intake-controller-safety/tasks.md, .planning/phases/07-design-readiness/07-READINESS.md, .planning/phases/07-design-readiness/07-03-SUMMARY.md]
  modified: []
key-decisions:
  - "Phase 8 tasks T301 to T310 are offline only and need a separate Gate A; T311 and T312 are conditional on a separate exact Gate B; plan review grants neither."
  - "HOST-01 stays Deferred with no task; Phase 04 D-08 to D-10 stay with it."
  - "The positive cross-host fence (AC-307) and the cross-host parts of AC-306, AC-310, AC-312 and AC-313 can only be UNKNOWN in Phase 8."
requirements-completed: []
duration: "not measured"
completed: 2026-12-28
status: complete
---

# Phase 7 Plan 03: Sequenced Tasks, Readiness Proposal and Audit Summary

**Twelve sequenced tasks covering every acceptance criterion (ten offline Phase 8 tasks under Gate A and two conditional Phase 9 tasks under Gate B), a readiness proposal listing 21 offline evidence items and 12 UNKNOWN or not-provable-offline items with HOST-01 kept Deferred, and an audit of the five Phase 7 documents. Revised after two independent review rounds; the figures describe the final documents.**

## Performance

- **Duration:** Not measured.
- **Tasks:** 3 (all auto).
- **Files:** two design documents plus this summary. Nothing under `factory/` or `tests/` changed.

## Accomplishments

- Task 1 wrote `specs/003-durable-intake-controller-safety/tasks.md`: boundary paragraph, Acceptance-Criteria Traceability (AC-301 to AC-317), Requirement Traceability (INTAKE-01 and HOST-02 Pending, HOST-01 Deferred with no tasks), Decision Traceability (D-01 to D-07, DR-01 to DR-13), Requirement-to-Task-and-Evidence Map, and Sequenced Tasks T301 to T312, each Phase 8 task naming the existing modules it extends and stating it must not change the inventory's Must Not Change behaviors.
- Task 2 wrote `07-READINESS.md`: Phase 8 Offline Acceptance Evidence (E-01 to E-21), Remains UNKNOWN or Not Provable Offline (U-01 to U-12), Unresolved Decisions (12 decisions, all except RESOLVED DR-07), Decisions Needed from the Maintainer (P-01 to P-08), Local Slice Versus Complete Requirement, HOST-01 (Deferred), Stop/Go Boundary with PASS, FAIL, SKIP and UNKNOWN definitions and the diagnostics sentence.
- Task 3 audited the five documents, completed the SC-1 to SC-4 crosswalk and recorded the audit outcome beneath it.

## Task Sequence

| Task | Gate | Subject | Acceptance criteria |
|------|------|---------|---------------------|
| T301 | Gate A | Durable nomination record, deduplication, bounded local audit | AC-302, AC-304 |
| T302 | Gate A | Provenance, edit and deletion invalidation, permission read, label-grants-nothing | AC-301, AC-303 |
| T303 | Gate A | Per-effect permission re-check, pause, fail closed | AC-305 |
| T304 | Gate A | Local controller exclusivity, bounded concurrency, failure isolation | AC-306, AC-309 |
| T305 | Gate A | Effect-fence contract, ambiguous effects, unique identities, quarantine | AC-307, AC-308, AC-313 |
| T306 | Gate A | State genesis and local divergence | AC-312 |
| T307 | Gate A | Recovery gating and fresh-nomination resume | AC-305, AC-310 |
| T308 | Gate A | Bounded retries | AC-311 |
| T309 | Gate A | Bounded wake-up-only reconciliation | AC-314 |
| T310 | Gate A | Final offline report with the runner's own summary line | AC-315 |
| T311 | Gate B (conditional) | Evidence-only preflight | AC-301, AC-305 (live) |
| T312 | Gate B (conditional) | At most one live local-controller scenario | AC-301, AC-305 (live) |

## Task Commits

1. **Task 1: Sequenced Spec Kit tasks** — `9056e19`
2. **Task 2: Readiness proposal** — `67b7629`
3. **Task 3: Audit and crosswalk** — `83d602e`

`commits: 3` is measured from the persisted plan ledger (`9d62104..83d602e`), before this summary commit. Later review-driven revisions are separate commits (`dddb080`, `ec15bab`, `1c7f220`, `94636c1`, `3ae9750` and `0c6701f`).

## Verification

All ten `<automated>` blocks of plan 07-03 were extracted unmodified from the plan file and run against the finished documents; all exit 0 on the final run. Task 1 blocks were also run before the Task 1 commit and Task 2 blocks before the Task 2 commit. Before the crosswalk existed, Task 3 block 1 failed as expected on the placeholder (zero SC rows); no check was edited or weakened.

| Block | Check | Result |
|-------|-------|--------|
| 1 (Task 1) | Headings, every AC row with a T3NN and a D or DR id, exact decision header, unique D and DR rows each cited by a task row, no D-08 to D-10 in task rows | PASS (exit 0) |
| 2 (Task 1) | At least eight tasks, gates on every row, at least two Gate B rows, no HOST-01 in task rows, not-provable-offline, neither and UNKNOWN statements, no trailing whitespace | PASS (exit 0) |
| 3 (Task 1) | `factory/` and `tests/` identical to base d6b100c, nothing untracked | PASS (exit 0) |
| 4 (Task 2) | Headings, 21 evidence rows and 12 UNKNOWN rows, every AC in a table, runner-count attribution, non-RESOLVED decisions listed, DR-08, DR-11, DR-12 and DR-13 named | PASS (exit 0) |
| 5 (Task 2) | HOST-01 Deferred with D-08 and D-10, neither-gate sentence, four outcome definitions, no trailing whitespace | PASS (exit 0) |
| 6 (Task 2) | `factory/` and `tests/` guard | PASS (exit 0) |
| 7 (Task 3) | Four SC rows citing existing artifact paths | PASS (exit 0) |
| 8 (Task 3) | DR statuses match between the specification and the decision record; no "ten decisions" or DR-01 to DR-10 wording; D-08 note present | PASS (exit 0) |
| 9 (Task 3) | No token-shaped strings, no trailing whitespace, no HOST-01 in task rows, neither-gate statement in all four non-inventory documents, inventory citations resolve | PASS (exit 0) |
| 10 (Task 3) | `factory/` and `tests/` guard | PASS (exit 0) |

Prior waves were re-run after the last edit: plan 07-01 (7 blocks) and plan 07-02 (8 blocks) all exit 0.

## Audit Findings

Checked: DR statuses across the decision record, specification, tasks and readiness; DR-08, DR-11, DR-12 and DR-13 named in the specification, tasks and readiness; D-08 to D-10 left with the deferred HOST-01; no "ten decisions" or DR-10-ending wording; every GAP-01 to GAP-24 cited or accounted for in the decision record; every AC-301 to AC-317 covered by a task and an evidence or UNKNOWN row; all 71 specification scenarios covered by an evidence row; every second-host item (DR-05, DR-06, DR-09, DR-10, DR-11) marked not provable from offline fixtures in the specification and readiness; no design described as implemented, no second-host mechanism selected, no gate grant implied; inventory citations resolve.

At the time of the original audit one inconsistency was corrected (the AC-314 traceability row listed D-07, which the specification's decision traceability does not map to AC-314). The later review rounds found real contradictions that this audit had missed (for example a stale cap-as-guard claim, a launch boundary described as a per-effect check, and HOST-02 traceability omitting AC-316); they were fixed in the later commits listed below, and the audit text above describes the final documents, not the original audit.

The earlier statement "no real contradiction was found" was wrong and has been withdrawn: the later review rounds found genuine contradictions across the documents, all fixed in the later commits (the decision record, specification, inventory, tasks and readiness were all edited after this plan).

## Deviations from Plan

- **STATE.md, ROADMAP.md and REQUIREMENTS.md were not updated, and no metadata commit of those files was made.** The maintainer-approved boundary limits writes to documents named in the plan, and the plan says the ROADMAP Plans line is maintained by the orchestrator. The orchestrator or maintainer should record plans 07-01 to 07-03 completion (the ROADMAP still shows 0/3).
- **Task ordering inside the Phase 8 list differs slightly from the order in the plan's prose:** the effect-fence contract and attempt-identity task (T305) and state genesis (T306) come before recovery gating (T307), because recovery gating uses the fake fence and the genesis record; retries (T308) and wake-up (T309) follow. All required topics are present and each decision is cited.
- The Phase 9 live task was left deliberately scenario-agnostic ("chosen by Gate B"); no live scenario is proposed.

## Issues Encountered

None. No plan instruction or verify check was found to be broken.

## Known Stubs

None.

## Threat Flags

None. The work is documents only and adds no endpoint, authentication path or file-access surface. No credentials file, environment dump or git configuration was read or printed.

## User Setup Required

None.

## Next Phase Readiness

The maintainer can now review the Phase 7 set and decide on Gate A. Before any Gate A request, review the Open Items and the policy choices P-01 to P-08 in `07-DECISIONS.md` (also listed in the readiness section "Decisions Needed from the Maintainer"): DR-01 to DR-05 and DR-08 to DR-13 (PROPOSED) and DR-06 (UNRESOLVED). Also confirm: the numeric bounds the Phase 8 plan must declare (concurrency, recovery attempts, retries, nomination retention, tombstone ceiling and headroom, admission window and skew margin, audit retention, wake-up bound, fixture clock and identifier format); the stable allowlist identity and owner (P-08, U-09); that cross-host exclusivity, the positive fence, cross-host recovery, genesis divergence and late writes stay UNKNOWN and unclaimed in v0.3 (U-01 to U-05); that live permission-query identity, event delivery and authenticity, the edit marker, the in-launch effects of role subprocesses and failure classification stay UNKNOWN unless a separate Gate B is decided (U-06 to U-08, U-10 to U-12); that accepting the local slice in Phase 8 does not satisfy the complete HOST-02 or INTAKE-01 requirements; that HOST-01 stays Deferred; and that the Phase 8 report records the test runner's own summary line instead of the 661 figure. This plan grants neither Gate A nor Gate B.

## Self-Check: PASSED

- FOUND: `specs/003-durable-intake-controller-safety/tasks.md`
- FOUND: `.planning/phases/07-design-readiness/07-READINESS.md`
- FOUND: commits `9056e19`, `67b7629` and `83d602e` (ancestors of HEAD)
- Nothing under `factory/` or `tests/` differs from base d6b100c.

---
*Phase: 07-design-readiness*
