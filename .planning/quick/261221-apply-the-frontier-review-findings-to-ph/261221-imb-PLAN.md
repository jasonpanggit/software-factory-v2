---
quick_id: 261221-imb
slug: apply-the-frontier-review-findings-to-ph
description: Apply the Frontier review findings to Phase 1 planning artifacts
status: planned
autonomous: true
files_modified:
  - specs/001-single-issue-pipeline/spec.md
  - specs/001-single-issue-pipeline/tasks.md
  - .planning/phases/01-planning-validation-readiness/01-READINESS.md
  - .planning/ROADMAP.md
  - .planning/phases/01-planning-validation-readiness/01-VERIFICATION.md
  - .planning/phases/01-planning-validation-readiness/01-01-SUMMARY.md
estimate:
  tokens: 14000
  raw_tokens: 14000
  tasks: 2
  confidence: low
must_haves:
  truths:
    - "Model readiness requires authoritative, non-invoking evidence for the active Copilot CLI account/organization and candidate availability in that exact context; absent evidence leaves the item BLOCKED."
    - "The spec and tasks cover issue-to-specification/build/PR, automated live success/failure validation with explicit retry, and check/review evidence bound to the exact PR head."
    - "Dashboard acceptance includes issue/PR links, latest activity, and explicit unavailable usage reporting; reviewer-context independence is measurable."
    - "The roadmap and verification record reflect the revised criteria without authorizing Phase 2 or approving user UAT; pending UAT checkpoints remain intact."
  artifacts:
    - path: "specs/001-single-issue-pipeline/spec.md"
      provides: "Revised acceptance criteria and requirement coverage"
    - path: "specs/001-single-issue-pipeline/tasks.md"
      provides: "Gated future implementation and validation tasks"
    - path: ".planning/phases/01-planning-validation-readiness/01-READINESS.md"
      provides: "Fail-closed non-invoking model-evidence rule and remaining blockers"
    - path: ".planning/ROADMAP.md"
      provides: "Phase 2 gate consistent with readiness"
    - path: ".planning/phases/01-planning-validation-readiness/01-VERIFICATION.md"
      provides: "Document-only verification without UAT approval"
    - path: ".planning/phases/01-planning-validation-readiness/01-01-SUMMARY.md"
      provides: "Historical summary with a separate follow-up note"
  key_links:
    - from: "specs/001-single-issue-pipeline/spec.md"
      to: "specs/001-single-issue-pipeline/tasks.md"
      via: "Acceptance criteria and requirement traceability map to future tasks"
    - from: ".planning/phases/01-planning-validation-readiness/01-READINESS.md"
      to: ".planning/ROADMAP.md"
      via: "Phase 2 gate requires the readiness record's full GO condition"
    - from: ".planning/phases/01-planning-validation-readiness/01-VERIFICATION.md"
      to: ".planning/phases/01-planning-validation-readiness/01-UAT.md"
      via: "Document verification keeps UAT pending and untouched"
---

<objective>
Correct the five identified planning gaps while preserving the explicit stop/go boundary.

Purpose: Make the Phase 1 planning artifacts internally consistent without treating document checks as entitlement evidence, user acceptance, or authorization.
Output: Updated spec, tasks, readiness record, roadmap gate, verification record, and phase-summary follow-up.
</objective>

<context>
@.planning/STATE.md
@.planning/ROADMAP.md
@.planning/REQUIREMENTS.md
@.planning/phases/01-planning-validation-readiness/01-CONTEXT.md
@.planning/phases/01-planning-validation-readiness/01-READINESS.md
@.planning/phases/01-planning-validation-readiness/01-VERIFICATION.md
@.planning/phases/01-planning-validation-readiness/01-UAT.md
@.planning/phases/01-planning-validation-readiness/01-01-SUMMARY.md
@specs/001-single-issue-pipeline/spec.md
@specs/001-single-issue-pipeline/tasks.md
</context>

<execution_boundary>
Documentation only. Do not implement product code, invoke Copilot or any model, probe live entitlement, access or write to a test repository, run the future live-validation entry point, or begin Phase 2. Preserve unrelated untracked files. Do not modify `01-UAT.md`; its checkpoints must remain pending.
</execution_boundary>

<tasks>

<task type="auto">
  <name>Task 1: Align the feature contract, tasks, and readiness evidence rule</name>
  <files>specs/001-single-issue-pipeline/spec.md, specs/001-single-issue-pipeline/tasks.md, .planning/phases/01-planning-validation-readiness/01-READINESS.md</files>
  <action>Revise only these artifacts, preserve D-01 through D-07 and existing Phase 2/3 requirement IDs. Require authoritative non-invoking evidence that identifies the active Copilot CLI account and organization and explicitly establishes candidate-model availability to that exact CLI context; record the source/reference. Do not infer access from a model name, plan name, generic model catalog, or static doctor output. Since no evidence is recorded and this task performs no entitlement check, keep that readiness item BLOCKED and retain every other unresolved readiness item as a separate BLOCKED row. Cover the nominated issue through specification, build, and PR creation. Define one future automated live entry point with these two invocations: `python3 tests/live_validation.py --issue N --scenario success` followed by `python3 tests/live_validation.py --issue N --scenario failing-check --explicit-retry`; the second invocation explicitly retries the same issue. Keep both behind the complete readiness GO condition. Bind checks and independent review to the PR head SHA being merged, invalidate stale results if the head changes, and block merge if repository-required approvals are unmet. Make the clean reviewer context measurable: distinct fresh invocation, recorded invocation ID, input manifest and head SHA, and no builder transcript, commentary, or self-assessment in reviewer inputs; preserve D-05's same-model decision. Specify dashboard issue/PR links, latest activity, and explicit “usage unavailable” reporting when no reliable per-job source exists. Correct requirement/task traceability, including assigning PIPE-05 to Phase 2 as in REQUIREMENTS.md and covering Phase 3 validation separately. Preserve D-01's single maintainer-supplied issue and deferred queue boundary, D-03's explicit retry, and D-06/D-07's stop/remap and candidate-only caveats.</action>
  <verify>
    <automated>python3 -c 'from pathlib import Path; import re; s=Path("specs/001-single-issue-pipeline/spec.md").read_text().lower(); t=Path("specs/001-single-issue-pipeline/tasks.md").read_text().lower(); r=Path(".planning/phases/01-planning-validation-readiness/01-READINESS.md").read_text().lower(); assert all(re.search(r"(?m)^ac-%02d:" % n,s) for n in range(1,11)), "AC-01..AC-10 missing"; required=("specification","build","pr","head sha","stale","invocation id","input manifest","builder transcript","latest activity","issue","pr","usage unavailable","python3 tests/live_validation.py --issue n --scenario success","python3 tests/live_validation.py --issue n --scenario failing-check --explicit-retry"); assert all(x in s+t for x in required), "a pipeline, review, dashboard, or live-entry contract is missing"; assert re.search(r"\|\s*pipe-05\s*\|\s*phase 2\s*\|",s), "PIPE-05 phase traceability is incorrect"; assert all(x in r for x in ("non-invoking","active copilot cli account","organization","exact cli context","generic model catalog","blocked")), "context-specific fail-closed readiness rule missing"; assert all("d-%02d" % n in s+t+r for n in range(1,8)), "locked decision citation missing"; print("Spec/task contracts and fail-closed readiness evidence rule verified")'</automated>
  </verify>
  <done>The spec, tasks, and readiness record express every requested contract; requirement mappings are consistent; model evidence remains BLOCKED absent authoritative non-invoking evidence; remaining unresolved blockers and the full authorization gate remain intact.</done>
</task>

<task type="auto">
  <name>Task 2: Update the Phase 2 gate and document-only verification history</name>
  <files>.planning/ROADMAP.md, .planning/phases/01-planning-validation-readiness/01-VERIFICATION.md, .planning/phases/01-planning-validation-readiness/01-01-SUMMARY.md</files>
  <action>Update only these artifacts after Task 1. Add the non-invoking account/organization/exact-CLI-context evidence condition to the ROADMAP Phase 2 gate, alongside plan review, explicit authorization, and every remaining readiness item; do not mark Phase 2 ready. Rework verification to assess corrected documentation criteria using local document checks only, distinguish corrected documentation gaps from still-BLOCKED readiness items, and report no live entitlement, model, GitHub, or merge result as passed. Keep UAT pending: do not modify `01-UAT.md`, retain both pending checkpoints, and state that verification is not user acceptance or authorization. Append a dated follow-up to the existing phase summary without rewriting historical accomplishments. Record corrections, local checks, remaining blockers, and that Phase 2 is not authorized. Do not change roadmap phase progress or any other file.</action>
  <verify>
    <automated>python3 -c 'from pathlib import Path; import hashlib; roadmap=Path(".planning/ROADMAP.md").read_text(); verify=Path(".planning/phases/01-planning-validation-readiness/01-VERIFICATION.md").read_text().lower(); summary=Path(".planning/phases/01-planning-validation-readiness/01-01-SUMMARY.md").read_text().lower(); uat=Path(".planning/phases/01-planning-validation-readiness/01-UAT.md"); section=roadmap.split("### Phase 2:",1)[1].split("### Phase 3:",1)[0].lower(); assert all(x in section for x in ("non-invoking","account","organization","readiness","authorized")), "Phase 2 gate is incomplete"; assert all(x in verify for x in ("pending","uat","blocked","not user acceptance","not authorization")), "verification overstates readiness or UAT"; assert "status: testing" in uat.read_text() and "result: pending" in uat.read_text(), "UAT checkpoints are not pending"; assert hashlib.sha256(uat.read_bytes()).hexdigest()=="0d94edcde4bc3ccc7909939d0b0e1b7eab3aa4dd144c80dc565d5d10666d52da", "UAT file changed"; assert "follow-up" in summary and "phase 2 is not authorized" in summary, "summary follow-up missing"; assert "explicitly" in section, "authorization gate missing"; print("Roadmap gate, document-only verification, pending UAT checksum, and summary follow-up verified")'</automated>
  </verify>
  <done>The roadmap gate does not open Phase 2; verification records only locally established facts; the historical summary has a separate follow-up; UAT is pending and unchanged.</done>
</task>

</tasks>

<threat_model>
## ASVS and blocking threshold

- ASVS level: 1
- Blocking threshold: high

## Trust boundaries

| Boundary | Description |
|----------|-------------|
| Planning artifacts → future executor | A revised specification could be mistaken for authorization to perform live model or repository actions. |
| Entitlement evidence → readiness status | Generic or mismatched account evidence could incorrectly promote the candidate model from BLOCKED. |
| PR checks/review → merge decision | Results for an earlier PR head could be reused after the head changes. |

## STRIDE Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation Plan |
|-----------|----------|-----------|----------|-------------|-----------------|
| T-Q-01 | E | Phase 2 readiness gate | high | mitigate | Keep Phase 2 blocked until exact-context non-invoking evidence exists, every readiness item is resolved, and the maintainer explicitly authorizes work. |
| T-Q-02 | S | Model entitlement evidence | high | mitigate | Reject static model catalogs and plan-name inference; identify the active CLI account and organization and candidate availability in that exact context. |
| T-Q-03 | E | PR validation and merge gate | high | mitigate | Bind checks and independent review to the PR head SHA being merged, invalidate results after head changes, and enforce required approvals. |
</threat_model>

<success_criteria>
- Only the six listed documentation artifacts change; UAT, product code, and unrelated untracked files remain untouched.
- Readiness remains fail-closed, and no live entitlement or target-repository activity occurs.
- Local document checks pass; no record claims UAT approval or Phase 2 authorization.
</success_criteria>

<output>
Create `.planning/quick/261221-apply-the-frontier-review-findings-to-ph/261221-imb-SUMMARY.md` after execution. Do not execute this plan as part of planning.
</output>
