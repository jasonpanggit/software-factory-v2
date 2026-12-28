# Phase 06: Optional Controlled Live Proof — Research

**Researched:** 2026-12-23  
**Domain:** Conditional, one-repository GitHub.com live acceptance and readiness gates  
**Confidence:** HIGH for the planning contract; live readiness remains unproven

## Current Plan Scope Reconciliation — 2026-12-27

This additive note narrows how the historical recommendations below apply. The
multi-host/live recommendations and the live-scenario validation architecture in
this research remain historical guidance for any future Gate B/live-readiness
work; they are superseded **only for the current rebaselined local/offline
06-02 plan** by the current Phase 06 direction in `ROADMAP.md` and `STATE.md`.
The current 06-02 plan covers local implementation and offline fixture tests
under its own explicit Gate A checkpoint. It adds no live scenario, network
validation, or readiness claim.

All six questions in `## Open Questions` remain unanswered Gate B/live-readiness
blockers. They are out of scope for the current Gate A plan, not resolved facts,
approved platform decisions, or evidence that HOST-01, HOST-02, or INTAKE-01 is
met. The historical questions, evidence, and prior multi-host scope below are
retained unchanged. Gate A remains a separate human decision; Gate B remains
ungranted and requires fresh readiness and exact authorization.

## User Constraints

- Planning/readiness only. Do not implement, run tests, perform GitHub/Actions/sandbox/model/network activity, or execute Gate B.
- Use only the repository-local evidence named in the request.
- Do not inspect credentials/authentication output, Git configuration, raw logs, or unrelated runtime state.
- Do not select or invent identities, check triggers, state stores, collector principals, fences, or permissions.
- Keep the legacy regression and route probe `UNKNOWN`/unrun unless a future plan receives separate appropriate authorization.
- Write only this Phase 06 research artifact; do not edit code, tests, STATE, or ROADMAP, and do not commit.

## Summary

Phase 06 is an optional live-acceptance phase, not an authorization to act. A future plan may describe a conditional path for HOST-01, HOST-02, and INTAKE-01, but its live tasks must remain disabled until a separate, exact Gate B decision and applicable target-specific readiness evidence exist. The roadmap explicitly requires the corresponding requirement to remain blocked when a prerequisite is unresolved; missing prerequisites produce `SKIP` or `UNKNOWN`, not an implied PASS. [VERIFIED: `.planning/ROADMAP.md:133-143`; `.planning/phases/04-design-readiness/04-READINESS.md:57-62`]

Phase 05 provides supporting offline fixture evidence only. The report states verbatim: “32 `PASS/ASSERTIONS_MET` and one `UNKNOWN/LEGACY_SCOPE_UNCONFIRMED` ... `live_acceptance=false`.” Its UAT and verification do not establish hosted identity, real permission, exact-head trigger, or cross-host fencing guarantees. The unchanged legacy suite and route probe remain unrun and `UNKNOWN`. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md:10,24,40`; `.planning/phases/05-offline-fixture-slice/05-UAT.md:18-51`; `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:27-32,67-70,145-153`]

**Primary recommendation:** Structure Phase 06 as local readiness/reporting with conditional T005 preflight and then conditional live T006 acceptance. Do not let T005 discover or decide missing identities/architecture; it checks already selected, authorized, target-bound evidence. If a T005 prerequisite remains unresolved, stop protected work before live T006 and still report the blocked outcome. Neither current research authorization nor Phase 05 evidence is Gate B. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:59-60`; `.planning/ROADMAP.md:137-143`; `.planning/phases/04-design-readiness/04-READINESS.md:41,57`]

<phase_requirements>
## Phase Requirements

| ID | Description | Research support |
|---|---|---|
| HOST-01 | Hosted/local parity and exact-head checks; the readiness record says “HOST-01 is BLOCKED” pending target evidence. [VERIFIED: `specs/002-controlled-multi-host-proof/spec.md:67-75`; `.planning/phases/04-design-readiness/04-READINESS.md:9-11,18-20,41`] | Readiness checklist, T005/T006 sequence, and conditional live evidence for normal trigger, exact PR-head check, review/merge policy, canonical source, collector, and freshness. |
| HOST-02 | One active cross-host controller and safe external-effect recovery; the readiness record says “HOST-02 is BLOCKED” pending fencing and recovery evidence. [VERIFIED: `specs/002-controlled-multi-host-proof/spec.md:67-75`; `.planning/phases/04-design-readiness/04-READINESS.md:15-17,41`] | Readiness checklist and conditional live evidence for deferral, genesis/divergence, old-dispatch exclusion, late-write quarantine, reconciliation, and no blind replay. |
| INTAKE-01 | Attributable, deduplicated, currently eligible maintainer request; controlled acceptance is pending. [VERIFIED: `specs/002-controlled-multi-host-proof/spec.md:67-75`] | Readiness checklist for event/permission provenance, stable allowlist identity, durable request revalidation, permission-loss handling, and fresh eligible resume. |
</phase_requirements>

## Architectural Responsibility Map

| Capability | Primary tier | Secondary tier | Rationale |
|---|---|---|---|
| Target policy, publication and exact-head checks | GitHub.com repository / Actions boundary | Controller | Acceptance must observe the normal target trigger, exact PR-head SHA, required check source, review, and repository-policy-compliant merge. Do not infer this from synthetic fixture inputs. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:9-11`; `specs/002-controlled-multi-host-proof/spec.md:19,96`] |
| Nomination, current eligibility, and durable deduplication | Event/controller boundary | Shared state | The event actor, stable request identity, current permission and allowlist evidence must be bound before work/effects; stable permission-query and allowlist details remain unresolved. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:12-14`; `specs/002-controlled-multi-host-proof/spec.md:13-15`] |
| Cross-host dispatch and recovery | Controller/effect boundary | Authoritative shared state | Controller exclusivity, old-dispatch fencing, reconciliation, and divergence handling are HOST-02 proof obligations; state revision/CAS is not itself an effect fence. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:15-17`; `specs/002-controlled-multi-host-proof/spec.md:17,97`] |
| Shared-state projection and freshness | Read-only collector/projection boundary | Dashboard | Live evidence must identify the host, distinguish successful-empty/stale/unavailable reads, and separate source refresh age from job heartbeat/liveness. The source and collector identity are unselected. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:18-20`; `specs/002-controlled-multi-host-proof/spec.md:19,21-25`] |

## Standard Stack

No external package or new runtime stack is recommended for this planning/readiness phase. The controlled proof concerns the existing GitHub.com/Actions and local/Actions behavior described by the Spec Kit artifacts; they do not choose a publication identity, trigger implementation, shared-state backend, collector principal, or fence. No package installation is in scope. [VERIFIED: `specs/002-controlled-multi-host-proof/spec.md:1-9,93-98`; `specs/002-controlled-multi-host-proof/tasks.md:59-60`]

## Phase 04 Locked Decisions to Preserve

The following are copied verbatim from the Phase 04 decision record; they are constraints on any future live acceptance, not authority to execute it:

- **D-01:** Use a newly created comment containing the exact `/factory run` command on the target issue as the explicit nomination trigger. The event actor must be attributed from GitHub event provenance and currently eligible; labels remain discovery-only. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:24-25`]
- **D-02:** Eligibility requires both current GitHub repository `write`, `maintain`, or `admin` permission and membership in the configured maintainer allowlist. Permission uncertainty fails closed. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:26`]
- **D-03:** Record an unauthorized request as a bounded local audit rejection; do not post a denial comment on the issue. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:27`]
- **D-04:** A duplicate nomination while an issue has an active job is idempotent and creates no second run. After a terminal job, another run requires a fresh authorized `/factory run` comment. Edits, reactions, and label changes are not new requests. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:28`]
- **D-05:** Re-check eligibility before each protected external effect. If eligibility is lost, pause future effects, reconcile already-dispatched operations, and require a fresh eligible nomination before work resumes. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:30-31`]
- **D-06:** A fresh eligible nomination authorizes resuming the same paused job only after every in-flight external operation has a confirmed outcome. Continue from the last confirmed step; if reconciliation cannot establish an outcome, remain paused with an explicit `UNKNOWN` outcome. Any effect whose permission cannot be bound remains blocked. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:32`]
- **D-07:** Do not treat a state revision/CAS, timeout, lease age, or heartbeat loss as an external-effect fence or authority to take over. Do not blindly cancel or replay an ambiguous operation. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:33`]
- **D-08:** Treat a job as live only when its latest heartbeat is no more than five minutes old. Show `STALE` for a previously observed heartbeat older than five minutes and `UNKNOWN` when no heartbeat has been observed. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:35-36`]
- **D-09:** Keep the last reported job stage visible as last known. A stale or missing heartbeat does not imply failure or completion and does not permit takeover or replay. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:37`]
- **D-10:** Keep canonical source-refresh age and job-heartbeat age as separate signals. Show a stale-source badge when the latest successful source refresh is older than five minutes; old source data must not be presented as current even if its cached heartbeat was recent. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:38`]

No design choices were delegated in Phase 04; unresolved options must remain blockers absent evidence, and a recommendation or plan review is not authorization. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md:40-41`]

## Readiness Prerequisites and Required Evidence

| Readiness area | Required evidence before the corresponding live scenario | Do not infer/select |
|---|---|---|
| Target and repository policy | Exact configured GitHub.com repository, protected target branch, and accepted check policy; no fallback target. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:9`] | Do not choose a target or branch in research/planning. |
| Publication and check trigger | Eligible publisher and narrowly scoped permissions; observed normal automatic trigger, exact PR-head SHA, required check name/source, independent review, and policy-compliant merge on both hosts. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:10-11`] | Do not choose publisher or trigger. Synthetic merge-commit evidence is expressly insufficient. |
| Intake attribution and permission | Stable repository/issue/comment/actor IDs, created-only provenance, exact request and PR-comment rejection; identity for the permission query; current permission bound at each effect; stable allowlist identity, owner, and audited change process. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:12-13`] | Do not invent identity formats, principals, allowlist members, or permissions. Uncertainty denies. |
| Durable request and permission-loss behavior | Evidence for durable dedup, edited/deleted request rejection, fresh terminal nomination, fresh eligible resume, pausing future effects on lost eligibility, and reconciliation of dispatched operations. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:14`; `.planning/phases/04-design-readiness/04-CONTEXT.md:28,31-32`] | D-05/D-06 are selected design decisions; this does not prove live behavior or authorize an effect. |
| Controller and shared authority | Identified/enforced controller; competing-host deferral without model dispatch or job/PR/check/merge mutation; sole genesis, divergence refusal, job-failure isolation, authority/safety pause, and bounded wake-up-only reconciliation. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:15-16`] | Do not choose controller principal or state store. |
| External-effect fence and recovery | Proof old dispatch, including delayed requests, is excluded before transfer; unique attempts, late-write quarantine, in-flight outcome reconciliation, and no resume/replay on UNKNOWN or unbound eligibility. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:17`] | CAS, Actions concurrency, timeout, lease age, and heartbeat alone are explicitly not a fence. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:17`; `.planning/phases/04-design-readiness/04-CONTEXT.md:33`] |
| Projection and collector | Identified canonical shared-state source; sanitized host-identified projection; successful-empty, stale, and unavailable reads distinguished; read-only collector without controller/publication/check/merge authority; source-refresh age distinct from job liveness. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:18-20`] | Do not choose state source or collector principal. Fixture clocks do not prove live source freshness. |
| Gate B authorization binding | Separate explicit maintainer decision for the exact target, identities, permissions, model/usage, triggers, repository policies, and permitted effects. Any local sandbox preflight/write, including `sandbox-exec`, also needs Gate B and resolved readiness. Prior v0.1 Gate B grants do not carry forward. [VERIFIED: `.planning/ROADMAP.md:137`] | No Phase 04 review, Phase 05 result, or current planning-only authorization substitutes. |

Phase 04 explicitly keeps HOST-01 blocked on publication principal, exact-head/normal-trigger evidence, canonical source, and collector identity; HOST-02 is blocked on controller identity, exclusion of dispatched effects, and safe recovery or explicit UNKNOWN; INTAKE-01 is pending controlled acceptance. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:41`]

## Recommended Conditional Plan Sequence

This sequence is for a future plan only. No task below is authorized to run by this research.

| Order | Task | Gate and entry condition | Planning action / exit |
|---|---|---|---|
| 0 | Readiness decision (pre-T005) | Planning/readiness only; no live Gate B action. | List each missing target-bound decision/evidence item from the readiness table. Keep unresolved requirements blocked. T005 must not invent or select missing identities, trigger, state source, collector, fence, or permissions. This separation follows the Phase 04 unresolved-blocker record and T005's prerequisite of applicable readiness evidence. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:9-20,41`; `specs/002-controlled-multi-host-proof/tasks.md:59`] |
| 1 | T005 — evidence-only preflight | Only after T004, separate Gate B, and applicable readiness evidence. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:59`] | Verify already selected target publisher, branch policy/check source/trigger, controller fence, and collector. If any prerequisite remains unresolved, stop and do not proceed to T006. Any local sandbox preflight/write is also Gate-B-gated. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:59`] |
| 2 | T006 — optional controlled acceptance | Only after T005 and applicable exact Gate B authorization for the live branch. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:60`] | Run only explicitly authorized live scenarios. Local reporting still proceeds if T005 is blocked, denied or non-PASS. Consider the unchanged suite/route closure independently of live eligibility, only against the reconciled T004 baseline and under its own exact Gate B authorization. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:60`; `.planning/ROADMAP.md:139-143`; planned routing: `06-01-PLAN.md`] |

Do not treat T005 as a general discovery task that can fill missing design decisions: its declared work is evidence-only preflight and requires “applicable readiness evidence” as an entry condition. If evidence cannot be gathered without additional authorization, return to the maintainer with the missing evidence and leave T006 gated. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:59`; `.planning/phases/04-design-readiness/04-READINESS.md:41,57`]

## Evidence Classes: Fixtures, Readiness, and Live Acceptance

| Evidence class | What it establishes | What it does not establish |
|---|---|---|
| Phase 05 fixture results | Offline behavior exercised against synthetic observations, including typed per-scenario results and fixture projections. The accepted report records 32 `PASS/ASSERTIONS_MET`, one `UNKNOWN/LEGACY_SCOPE_UNCONFIRMED`, and `live_acceptance=false`. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md:10,24`; `.planning/phases/05-offline-fixture-slice/05-UAT.md:18-51`] | No real target identity/permission, Actions check trigger, policy-compliant merge, shared-state freshness, cross-host fence, live intake guarantee, or regression-suite success. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:27-32,67-70,145-153`] |
| Phase 04 readiness/design records | Defines the target observations and evidence needed; records which prerequisites are blocked/unproven. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:9-20,41`] | Does not itself supply target observations or grant Gate A/Gate B. The summaries state “No Gate A or Gate B authority was created,” “both gates remain blocked,” and “Phase 04 review and documentation do not authorize Gate A or Gate B.” [VERIFIED: `.planning/phases/04-design-readiness/04-01-SUMMARY.md:77`; `.planning/phases/04-design-readiness/04-02-SUMMARY.md:78`; `.planning/phases/04-design-readiness/04-03-SUMMARY.md:24`] |
| T005 target-bound preflight | Under its own declared prerequisites, verifies evidence about the selected target/publisher/check path, controller fence, and collector. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:59`] | Does not authorize T006, fill unresolved identity/design choices, or replace its required exact Gate B authorization. [VERIFIED: `specs/002-controlled-multi-host-proof/tasks.md:59-60`] |
| T006 live acceptance | Only actual, authorized scenario observations may support the corresponding HOST-01, HOST-02, or INTAKE-01 claim. Acceptance is conditional on the roadmap's listed prerequisites and success criteria. [VERIFIED: `.planning/ROADMAP.md:137-143`; `specs/002-controlled-multi-host-proof/spec.md:67-75`] | Does not promote unrun, blocked, ambiguous, synthetic, or stale-head evidence to PASS. [VERIFIED: `.planning/ROADMAP.md:139-143`; `specs/002-controlled-multi-host-proof/spec.md:19,27`] |

The Phase 05 `BASELINE_MATCH` only confirms its adopted file baseline; the verifier explicitly says it is not legacy regression-suite evidence. Phase 05's legacy suite and route probe remain UNKNOWN/unrun, not passed. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:59,116,148`; `.planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md:40`]

## Scenario Outcomes When Prerequisites Are Unresolved

Phase 04 defines the result vocabulary verbatim: “PASS: The named scenario ran and met the assertion with appropriate evidence.” “FAIL: The scenario ran and showed a violated assertion.” “SKIP: The scenario was not run; record why.” “UNKNOWN: Outcome or evidence is ambiguous; do not promote to PASS or replay blindly.” [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:59-62`]

| Condition | Required planning/report treatment |
|---|---|
| A known prerequisite is missing, so its live scenario is not run | Record that scenario as `SKIP`, name the missing evidence, and keep the affected requirement `BLOCKED`; do not imply authorization or feasibility. [VERIFIED: `.planning/ROADMAP.md:137-143`] |
| Evidence is conflicting, ambiguous, or cannot establish an in-flight outcome | Record `UNKNOWN`; preserve pause/blocking and do not replay, transfer authority, or promote to PASS. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:17,62`; `.planning/phases/04-design-readiness/04-CONTEXT.md:32-33`] |
| An authorized scenario runs and its assertion is violated | Record `FAIL` with its observed evidence; do not relabel an unrun prerequisite as a failure. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:60`] |
| A scenario runs with appropriate evidence and meets its assertion | Record `PASS` only for that named scenario. Phase-level statements must retain separate results for every proposed scenario. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:59`; `.planning/ROADMAP.md:139`] |
| Legacy regression/route probe in this authorization | Keep `UNKNOWN`/unrun. Phase 05 recorded the fixed legacy-isolation result as `UNKNOWN/LEGACY_SCOPE_UNCONFIRMED` and no suite or route probe ran. A future plan may include it only with separate appropriate scope and Gate B authorization; otherwise the roadmap says `SKIP` or `UNKNOWN`. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md:10,40`; `.planning/ROADMAP.md:143`] |

Do not issue an aggregate live PASS if any proposed scenario is unrun, blocked, or ambiguous; the roadmap requires an explicit outcome for every proposed live scenario. [VERIFIED: `.planning/ROADMAP.md:139`]

## Minimal Safe Stop Conditions

1. **No exact Gate B decision or incomplete authorization binding:** stop before T005/T006 and keep live acceptance unstarted. [VERIFIED: `.planning/ROADMAP.md:137`; `specs/002-controlled-multi-host-proof/tasks.md:59-60`]
2. **Any applicable readiness item unresolved at preflight:** stop T005 and do not enter T006; keep its requirement blocked and record the affected unrun scenario as `SKIP`, or `UNKNOWN` if evidence is ambiguous. [VERIFIED: `.planning/ROADMAP.md:137`; `specs/002-controlled-multi-host-proof/tasks.md:59`; `.planning/phases/04-design-readiness/04-READINESS.md:57-62`]
3. **Identity/permission cannot be bound, source/policy evidence is stale or mismatched, or controller/fence/recovery evidence is inconclusive:** block the affected effect/acceptance; do not widen permissions, transfer control, or replay. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:11-20`; `.planning/phases/04-design-readiness/04-CONTEXT.md:32-33`]
4. **An external effect has ambiguous outcome:** pause; reconcile from authoritative evidence only. If outcome remains unknown, remain paused as `UNKNOWN`; do not cancel/replay or take over based on CAS, timeout, lease age, heartbeat loss, or Actions concurrency. [VERIFIED: `.planning/phases/04-design-readiness/04-CONTEXT.md:32-33`; `specs/002-controlled-multi-host-proof/spec.md:17`]
5. **Legacy regression/route probe is not separately included and authorized:** do not run it; preserve its current `UNKNOWN`/unrun status. [VERIFIED: `.planning/ROADMAP.md:143`; `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:27-32,145-153`]

## Common Pitfalls

- **Treating fixture PASS as live acceptance:** fixtures exercise synthetic/local behavior only; keep HOST-01/HOST-02/INTAKE-01 acceptance conditional on target-bound live evidence. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:67-70,145-153`]
- **Treating readiness documentation or plan review as authorization:** Phase 04 explicitly says review creates no gate authority; Phase 06 requires separate Gate B. [VERIFIED: `.planning/phases/04-design-readiness/04-01-SUMMARY.md:77`; `.planning/phases/04-design-readiness/04-03-SUMMARY.md:24`; `.planning/ROADMAP.md:137`]
- **Treating concurrency or state versioning as a fence:** CAS, Actions concurrency, timeout, lease age, and heartbeat are not external-effect fences. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:17`; `.planning/phases/04-design-readiness/04-CONTEXT.md:33`]
- **Collapsing source freshness and job liveness:** keep their separate signals and preserve the last-known stage without inferring completion, failure, or authority. [VERIFIED: `.planning/phases/04-design-readiness/04-CONTEXT.md:35-38`; `.planning/phases/04-design-readiness/04-READINESS.md:20`]
- **Promoting UNKNOWN or unrun work to PASS:** every scenario has an individual evidence-backed result; unrun, blocked, and ambiguous are not passes. [VERIFIED: `.planning/ROADMAP.md:139-143`; `.planning/phases/04-design-readiness/04-READINESS.md:59-62`]

## Don't Hand-Roll

No new package or bespoke implementation is recommended by this research phase. Do not design a substitute fence, authorization principal, check publisher/trigger, shared-state store, or collector to fill readiness gaps; those decisions are explicitly unresolved and must remain blocked pending maintainer selection and target evidence. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:9-20,41`; `specs/002-controlled-multi-host-proof/spec.md:93-98`]

## Validation Architecture

This is a research/planning artifact, not permission to run validation. The future plan should express validation as evidence-bound live scenarios, not local test commands, in this scope. Phase 05's tests and UAT are already recorded as offline fixture evidence and do not replace the target observations below. [VERIFIED: `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:27-32,145-153`; `specs/002-controlled-multi-host-proof/tasks.md:59-60`]

| Requirement | Evidence scenario | Acceptance boundary |
|---|---|---|
| HOST-01 | One configured target: normal Actions trigger, exact PR-head required check, independent review, policy-compliant merge, host-identified sanitized projection, separate collector freshness/job liveness. [VERIFIED: `.planning/ROADMAP.md:141`; `.planning/phases/04-design-readiness/04-READINESS.md:9-11,18-20`] | Only after publication, check-trigger, repository policy, source, collector, and exact Gate B evidence are resolved. |
| HOST-02 | Active controller exclusivity, competing-host deferral without protected effects, safe recovery after old path is fenced, no blind replay, genesis/divergence handling, late-write quarantine. [VERIFIED: `.planning/ROADMAP.md:142`; `.planning/phases/04-design-readiness/04-READINESS.md:15-17`] | Only after controller identity/enforcement, fence, and recovery are proven. |
| INTAKE-01 | Attributable authorized request, deduplication, fail-closed permission uncertainty, and Phase 04 permission-loss behavior. [VERIFIED: `.planning/ROADMAP.md:143`; `specs/002-controlled-multi-host-proof/spec.md:13-15`] | Only after permission-query and allowlist identity/evidence are resolved and Gate B covers the exact effects. |
| v0.1 regression isolation | Unchanged suite and route verification only if explicitly included in the future Phase 06 plan and separately authorized under Gate B. [VERIFIED: `.planning/ROADMAP.md:143`] | Otherwise retain `UNKNOWN`/unrun or the roadmap-permitted `SKIP`; no Phase 05 fixture or baseline result implies regression success. |

No tests, route probe, sandbox preflight, or live validation were executed for this research. [VERIFIED: current session activity]

## Security Domain

Phase 04 records ASVS Level 1 design coverage, not certification, and treats unresolved high/critical security gaps as readiness blockers. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:43-52`]

| Surface | Applicable categories and readiness control |
|---|---|
| Event intake | ASVS categories verbatim: “V1, V2, V6, V8, V13, V16.” Bind actor/authorization, permission and allowlist evidence, and bounded rejection audit. Permission-query and effect-eligibility evidence remain blockers. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:47-48`] |
| Controller/dispatch | ASVS categories verbatim: “V2, V4, V8, V16.” Validate target, prove effect fence, reconcile uncertain operations without replay. Proven fence remains a blocker. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:49`] |
| Collector/projection | ASVS categories verbatim: “V1, V2, V4, V8, V16.” Validate source, sanitize projection, scope read authority, represent freshness. Canonical source and read-only identity remain blockers. [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:50`] |

No security verification or live identity/credential checks were performed or authorized by this research.

## Assumptions Log

Empty. Recommendations are scoped to the repository-local design and verification records above; any missing target fact is left as unresolved evidence rather than assumed.

## Open Questions

These are readiness blockers, not decisions for the researcher or planner to fill:

1. Which exact target repository/branch and policy are authorized? What target observation proves the expected normal required-check trigger and exact-head SHA? [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:9-11`]
2. Which publication principal and permission-query identity are eligible, and what stable identity/owner/change process defines the maintainer allowlist? [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:10,12-13`]
3. Which controller and enforcement evidence prove sole dispatch and exclusion of delayed old effects? What authoritative source permits bounded reconciliation and recovery? [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:15-17`]
4. Which canonical shared-state source and read-only collector identity support the required sanitized projection and freshness observations? [VERIFIED: `.planning/phases/04-design-readiness/04-READINESS.md:18-20`]
5. What exact Gate B decision, model/usage limit, triggers, repository policies, and permitted effects will an authorized maintainer approve? This cannot be answered or authorized in this planning-only task. [VERIFIED: `.planning/ROADMAP.md:137`]
6. Will a future Phase 06 plan separately include the legacy regression/route probe and receive appropriate Gate B scope? Until then it remains UNKNOWN/unrun. [VERIFIED: `.planning/ROADMAP.md:143`; `.planning/phases/05-offline-fixture-slice/05-VERIFICATION.md:27-32,145-153`]

### Planning Dispositions

The plan resolves how to handle each question, not the target facts or authorization. No observation or execution is implied.

| Question | Disposition in `06-01-PLAN.md` |
|---|---|
| 1. Target/branch/policy and exact-head normal trigger | Block on exact target, branch and selected policy/check bindings; T005 checks only the selected path under exact authority. No target or trigger was chosen. |
| 2. Publisher, permission-query identity and allowlist | Block the applicable live branch on independently evidenced selected identities, permissions and allowlist ownership/change process. No principal or permission was selected. |
| 3. Controller, old-effect exclusion and recovery | Block on target-bound shared authority, fence and reconciliation evidence. No backend, fence, or authority-transfer procedure was selected; uncertainty stays paused without replay. |
| 4. Canonical source and collector | Block on selected canonical source, read-only collector/observer bindings and applicable evidence. No source or collector was selected. |
| 5. Exact Gate B, model/usage and permitted scope | Only the current, real blocking human decision for each eligible branch can authorize its exact frozen scope and limits. T005 is zero-model-call; T006 budget and entitlement remain unevidenced until supplied. No authority or live feasibility was established. |
| 6. Legacy suite and route probe | The plan describes a distinct optional local `T006-AC08-CLOSURE`; historical T004 remains INCOMPLETE. Both operations remain UNKNOWN/unrun absent the reconciled T004 baseline, independently reviewed exact source inventory and checkout-wide no-write proof, and separate exact human authorization. This path neither requires T005 PASS nor clears any live blocker. |

## Sources

### Primary — repository-local

- `.planning/ROADMAP.md:133-150` — Phase 06 gate, success criteria, conditional legacy regression, stop/no-replay boundary.
- `.planning/phases/04-design-readiness/04-CONTEXT.md:24-41` — locked D-01–D-10 decisions and no delegated design choices.
- `.planning/phases/04-design-readiness/04-READINESS.md:9-62` — evidence matrix, blockers, security coverage, outcome definitions, Gate B stop boundary.
- `.planning/phases/04-design-readiness/04-01-SUMMARY.md`, `04-02-SUMMARY.md`, `04-03-SUMMARY.md` — design review outcomes and explicit no-authorization boundary.
- `specs/002-controlled-multi-host-proof/spec.md:11-112` — acceptance criteria, scenario contracts, requirement status, evidence boundary.
- `specs/002-controlled-multi-host-proof/tasks.md:51-60` — T001–T006 sequence and conditional T005/T006 prerequisites.
- `.planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md`, `05-UAT.md`, `05-VERIFICATION.md` — offline-only report, accepted fixture scope, and deferred UNKNOWN legacy/live evidence.

### External sources

None consulted, per scope.

## Metadata

**Confidence breakdown:**
- Planning/gate boundary: HIGH — directly grounded in roadmap, readiness, Spec Kit task and summary records.
- Fixture-versus-live evidence distinction: HIGH — Phase 05 report/UAT/verification consistently limit fixture conclusions.
- Live readiness: UNRESOLVED — repository-local evidence explicitly leaves target identities, check path, shared-state source, collector, and fence unproven.

**Research date:** 2026-12-23  
**Valid until:** Reconfirm against the current roadmap/readiness record before any later Gate B plan; no live environment claims are made here.
