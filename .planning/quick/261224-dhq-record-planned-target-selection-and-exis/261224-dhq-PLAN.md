---
quick_id: 261224-dhq
slug: record-planned-target-selection-and-exis
description: Record the maintainer-selected planned v0.2 proof target and latest read-only check evidence
phase: quick-261224-dhq
plan: 1
type: execute
wave: 1
depends_on: []
status: planned
autonomous: true
requirements: []
files_modified:
  - .planning/phases/06-optional-controlled-live-proof/06-READINESS.md
  - .planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md
  - .planning/STATE.md
  - .planning/quick/261224-dhq-record-planned-target-selection-and-exis/261224-dhq-SUMMARY.md
  - .planning/quick/261224-dhq-record-planned-target-selection-and-exis/261224-dhq-PLAN.md
estimate:
  tokens: 18000
  raw_tokens: 18000
  tasks: 1
  confidence: low
must_haves:
  truths:
    - "The maintainer-selected planned target is recorded as jasonpanggit/software-factory-v2-sandbox@main, distinct from the frozen pre-T005 snapshot."
    - "The supplied PR-head check evidence is recorded accurately as a completed failure, never as a successful check or proof acceptance."
    - "The frozen readiness JSON block, including target_selection.v2_target_ref null, and both T005/T006 reports remain byte-for-byte unchanged."
    - "Readiness remains BLOCKED, Gate B remains NOT_GRANTED, HOST-01/HOST-02 remain BLOCKED, INTAKE-01 remains PENDING_CONTROLLED_ACCEPTANCE, AC-08 remains INCOMPLETE, and the legacy suite and route probe remain UNKNOWN/unrun."
    - "A new reviewed readiness snapshot is required before T005 may consume the planned selection."
  artifacts:
    - path: .planning/phases/06-optional-controlled-live-proof/06-READINESS.md
      provides: "Additive prose record of the planned target, current check evidence, limits, and frozen-snapshot caveat"
    - path: .planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md
      provides: "Additive prose record of the maintainer's selection without changing structured dispositions"
    - path: .planning/STATE.md
      provides: "Exactly one Quick Tasks row for 261224-dhq"
    - path: .planning/quick/261224-dhq-record-planned-target-selection-and-exis/261224-dhq-SUMMARY.md
      provides: "Execution record, preserved statuses, and local validation outcomes"
  key_links:
    - from: .planning/phases/06-optional-controlled-live-proof/06-READINESS.md
      to: .planning/phases/06-optional-controlled-live-proof/06-T005-REPORT.md
      via: "The prose addendum distinguishes the new planned selection from the frozen readiness digest consumed by T005."
    - from: .planning/phases/06-optional-controlled-live-proof/06-READINESS.md
      to: .planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md
      via: "Both prose addenda report the same planned target and evidence while preserving their existing structured status fields."
---

<objective>
Record the user's `select_and_record` decision and the supplied latest read-only check evidence as additive Phase 06 prose, without altering the frozen readiness JSON or any digest-bound report.

Purpose: Keep the maintainer's planned v0.2 target decision visible while maintaining the distinction between planning, readiness, Gate B authority, and proof acceptance.
Output: Prose-only additions to the Phase 06 readiness and Gate B records, one Quick Tasks row, and this quick task's SUMMARY.md.
</objective>

<execution_context>
@~/.copilot/gsd-core/workflows/execute-plan.md
@~/.copilot/gsd-core/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@.planning/phases/06-optional-controlled-live-proof/06-01-PLAN.md
@.planning/phases/06-optional-controlled-live-proof/06-READINESS.md
@.planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md
@.planning/phases/06-optional-controlled-live-proof/06-T005-REPORT.md
@.planning/phases/06-optional-controlled-live-proof/06-T006-REPORT.md

The current STATE.md scope authorizes Phase 06 planning/readiness work only. This quick task records a user-supplied planning selection and already authorized sanitized read-only evidence; it does not authorize another external check or protected operation.

The exact frozen readiness JSON block currently includes `"target_selection": {"v2_target_ref": null, ...}`. Its canonical digest is `c9165638477c3f8344ee286da9e99d9f738316aaac27f30165beda9aa397b1a8`, embedded in `06-T005-REPORT.md` and `06-T006-REPORT.md`. Preserve the entire fenced JSON block in `06-READINESS.md` byte-for-byte, preserve both reports byte-for-byte, and retain the prior snapshot as a historical pre-T005 record. A new reviewed readiness snapshot is required before T005 can consume the planned selection.

Use only the supplied latest authorized evidence: repository `jasonpanggit/software-factory-v2-sandbox@main`; workflow blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, workflow `Factory fixture`, event `push`, job ID `fixture`, job display name `factory-required-check`; one existing open, non-draft same-repository PR `#3` targeting `main`; its exact head SHA is `1e4682ce2a949f39716fb1031002e7dbfeb4216e`; and a completed check run on that exact head named `factory-required-check`, from Actions app ID `15368`, with conclusion `failure`. No logs or failure details were inspected. The exact check name/source and attachment to one actual PR head are evidenced; a successful check is not. The `push`-only event is not by itself disqualifying because it can run on a same-repository PR branch push.

No further external access, credentials, permissions, GitHub writes, Actions/model runs, sandbox activity, T005/T006, Gate B, product-code changes, commit, or push.
</context>

<source_audit>
| Source | Item | Plan coverage | Status |
|---|---|---|---|
| GOAL | Record planned target selection and latest check evidence without changing frozen records or authorization | Task 1 | COVERED |
| REQ | No ROADMAP requirement IDs are assigned to this ad-hoc quick task | — | N/A |
| RESEARCH | Preserve the Phase 06 readiness and T005/Gate B consistency validation contracts | Task 1 pre-edit inspection and verification | COVERED |
| CONTEXT | User chose `select_and_record`; preserve JSON and T005/T006 reports byte-for-byte, status values, no external activity, and no commit/push | Task 1 | COVERED |
</source_audit>

<tasks>

<task type="auto">
  <name>Record the planned target and check evidence without changing frozen readiness</name>
  <read_first>.planning/STATE.md; .planning/phases/06-optional-controlled-live-proof/06-01-PLAN.md; .planning/phases/06-optional-controlled-live-proof/06-READINESS.md; .planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md; .planning/phases/06-optional-controlled-live-proof/06-T005-REPORT.md; .planning/phases/06-optional-controlled-live-proof/06-T006-REPORT.md</read_first>
  <files>.planning/phases/06-optional-controlled-live-proof/06-READINESS.md, .planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md, .planning/STATE.md, .planning/quick/261224-dhq-record-planned-target-selection-and-exis/261224-dhq-SUMMARY.md</files>
  <action>
    Before any edit, inspect the exact Task 1 readiness validator and Task 2 T005/Gate B consistency validator in `.planning/phases/06-optional-controlled-live-proof/06-01-PLAN.md`. Inspect each complete `<automated>` command and its XML-decoded-once SHA-256. Require the readiness command hash `6bdae3f93c4d8c58d579bad88aa89a0d979a21069fc4c3c2bb60b47cfae1897a` and the T005/Gate B consistency command hash `b4fe58ce740b88c098f83554c9e8d2ced51f28729c1d01e283bbd6012fce0b49`; halt before editing if either command is absent or mismatched. Run only these exact local validators after editing. Capture output internally and expose only exit status and fixed validator outcome, never raw output.

    Before editing, capture a byte-level comparison baseline for the complete fenced JSON block in `06-READINESS.md` and file-byte hashes for `06-T005-REPORT.md` and `06-T006-REPORT.md`; keep these values in execution-local notes, not in new repository files. Verify the canonical readiness JSON digest remains `c9165638477c3f8344ee286da9e99d9f738316aaac27f30165beda9aa397b1a8`. If the snapshot or reports differ from the expected pre-edit state, stop without editing and report the fixed integrity failure category. Do not regenerate, reformat, relocate, or edit the frozen JSON block.

    Append a clearly dated prose addendum to `06-READINESS.md`, after the existing fenced JSON block, labeling the choice as the maintainer-selected planned v0.2 proof target and explicitly stating that the addendum is outside the frozen pre-T005 machine-readable snapshot. Record `jasonpanggit/software-factory-v2-sandbox@main` as the planned target. Record the supplied workflow identity and PR-head evidence exactly: workflow `Factory fixture`, blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, event `push`, job ID `fixture`, display name `factory-required-check`; existing same-repository open non-draft PR `#3` targeting `main`; exact PR head SHA `1e4682ce2a949f39716fb1031002e7dbfeb4216e`; completed `factory-required-check` run from Actions app ID `15368`, conclusion `failure`. State that no check logs or failure details were inspected; exact check name/source and attachment to this actual PR head are evidenced, but success is not. Clarify that push-triggered workflow metadata is not by itself disqualifying because it can run on a same-repository PR branch push.

    State in that addendum that this is a planning selection and evidence record only: no proof acceptance, successful check, readiness clearance, or Gate B authority is implied. The frozen JSON must retain `target_selection.v2_target_ref: null` and all its bytes; the old snapshot remains pre-T005 and cannot consume the new selection. Require a new reviewed readiness snapshot before T005 can consume the planned target. Preserve readiness `BLOCKED`, Gate B `NOT_GRANTED`, HOST-01/HOST-02 `BLOCKED`, INTAKE-01 `PENDING_CONTROLLED_ACCEPTANCE`, AC-08 `INCOMPLETE`, legacy suite/route probe `UNKNOWN/unrun`, and every other readiness status.

    Append a corresponding prose-only record to `06-GATEB-DECISIONS.md`, explicitly distinguishing the maintainer's planned-target selection from any Gate B response or structured disposition. Record the same supplied evidence and failure interpretation. Do not alter the JSON dispositions or any existing authorization. Do not edit either T005/T006 report.

    In `.planning/STATE.md`, add exactly one row to the existing Quick Tasks Completed table: ID `261224-dhq`, a concise description of the planned target and check evidence record, date `2026-12-24`, commit `—`, and link to `./quick/261224-dhq-record-planned-target-selection-and-exis/`. Leave every other STATE.md byte unchanged.

    Create `.planning/quick/261224-dhq-record-planned-target-selection-and-exis/261224-dhq-SUMMARY.md` with `status: complete`, `completed: 2026-12-24`, `commit: null`, the four implementation paths plus this PLAN path, the recorded facts, the frozen-snapshot caveat, unchanged readiness/Gate B statuses, validator outcomes, and confirmation that no external access, protected operation, commit, or push occurred. No other path may be created or modified.
  </action>
  <verify>
    <automated>Inspect the exact Task 1 readiness and Task 2 T005/Gate B consistency `<automated>` commands in `.planning/phases/06-optional-controlled-live-proof/06-01-PLAN.md`, verify their XML-decoded-once SHA-256 values are respectively `6bdae3f93c4d8c58d579bad88aa89a0d979a21069fc4c3c2bb60b47cfae1897a` and `b4fe58ce740b88c098f83554c9e8d2ced51f28729c1d01e283bbd6012fce0b49`, then run those exact commands unchanged against the updated local readiness/Gate B records. Both must exit 0. Compare the fenced readiness JSON block byte-for-byte to the captured pre-edit block; confirm its canonical digest remains `c9165638477c3f8344ee286da9e99d9f738316aaac27f30165beda9aa397b1a8`; compare full-file bytes of both T005/T006 reports to their pre-edit baselines; and confirm only the two allowed prose edits, one STATE row, and SUMMARY were made. Capture validator streams internally and report only fixed PASS/FAIL outcomes.</automated>
  </verify>
  <done>The prose records the selected planned target and supplied completed-failure PR check evidence with no success or acceptance claim; the readiness JSON block remains byte-identical with target_selection.v2_target_ref null; the readiness and Gate B states remain blocked/not granted and every other specified status is unchanged; both digest-bound reports remain byte-identical; the new reviewed snapshot prerequisite is explicit; STATE.md has only its one new Quick Tasks row; SUMMARY.md exists; both pinned local validators pass; no external or protected action, commit, or push occurred.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|---|---|
| Supplied read-only evidence → Phase 06 prose | A planned selection or failed check could be overstated as readiness, successful proof, or authorization. |
| Frozen readiness snapshot → T005/T006 reports | Editing or reformatting the JSON could invalidate digest-bound reports. |

## STRIDE Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation Plan |
|---|---|---|---|---|---|
| T-Q-DHQ-01 | Tampering | `06-READINESS.md` frozen JSON block | high | mitigate | Append only prose after the fenced JSON; compare the entire block byte-for-byte and confirm the canonical digest remains the pinned value. |
| T-Q-DHQ-02 | Tampering | `06-T005-REPORT.md` and `06-T006-REPORT.md` | high | mitigate | Capture pre-edit file-byte baselines and verify both reports remain byte-for-byte identical; never include them in the write set. |
| T-Q-DHQ-03 | Elevation of Privilege | Readiness and Gate B interpretation | high | mitigate | Label target selection as planning-only; preserve all blocked/not-granted fields and require a new reviewed readiness snapshot before T005. |
| T-Q-DHQ-SC | Tampering | Package-manager installs | low | accept | No package installation or dependency changes are part of this documentation-only task. |
</threat_model>

<verification>
- Confirm the planned target and supplied check evidence are recorded only in additive prose, with the completed failure and lack of success evidence stated explicitly.
- Confirm the readiness JSON fenced block is byte-identical to the pre-edit block, its canonical digest is unchanged, and `target_selection.v2_target_ref` remains null.
- Confirm the T005 and T006 report files are byte-for-byte unchanged.
- Confirm all required readiness, requirement, Gate B, AC-08, and legacy status values remain unchanged.
- Confirm both exact pinned local validators were inspected and passed.
- Confirm only the approved four implementation paths changed and no external or protected operation, commit, or push occurred.
</verification>

<success_criteria>
- Only `.planning/phases/06-optional-controlled-live-proof/06-READINESS.md` prose, `.planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md` prose, one `.planning/STATE.md` Quick Tasks row, and this task's SUMMARY.md are implementation changes; this PLAN.md may be corrected if needed.
- The target selection is recorded as planned only, and the check run is accurately reported as completed with conclusion `failure`.
- The frozen readiness JSON block and T005/T006 reports remain byte-for-byte unchanged.
- A new reviewed readiness snapshot is required before T005 can consume the selection; no T005/T006, Gate B, or acceptance is authorized.
- Both exact pinned validators pass, and no external activity, commit, or push occurs.
</success_criteria>

<output>
Create `.planning/quick/261224-dhq-record-planned-target-selection-and-exis/261224-dhq-SUMMARY.md` when this quick task is executed. Do not create a commit.
</output>
