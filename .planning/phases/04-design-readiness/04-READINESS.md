# Phase 04 — Controlled Multi-Host Readiness

Documentation-only proposal for v0.2. Phase 04 review grants neither implementation nor live authority. v0.1 evidence and grants are historical; v1.0 remains the future full release. D-05 and D-06 are decided for this baseline in `04-CONTEXT.md`, subject to artifact review; this clarifies earlier unresolved wording in `STATE.md` without rewriting its history or granting authority.

## Readiness Items

| Evidence item | Authoritative artifact or target observation required | Requirement / criterion / task | Current condition |
|---|---|---|---|
| Target identity and branch policy | Exact configured GitHub.com repository and protected target branch, with accepted check policy; no fallback to another target | HOST-01, AC-04, T005 | BLOCKED until target and policy are verified |
| Publication principal | Identify and verify the eligible publisher and its narrowly scoped permissions for normal publication | HOST-01, AC-04, T005 | BLOCKED: unresolved publication identity |
| Exact-head check and normal trigger | Observe automatic normal trigger for a publication, exact PR-head SHA, required check name/source, independent review and policy-compliant merge on both hosts | HOST-01, AC-04, T005/T006 | BLOCKED until observed on target; synthetic merge-commit evidence is insufficient |
| Event provenance and permission query | Verify stable repository, issue, comment and actor IDs, created-only provenance, exact body and `issue.pull_request` rejection; bind current permission at each effect despite access races | INTAKE-01, AC-01/02, T001/T002/T006, D-01/D-02/D-05 | BLOCKED until permission query identity and access revalidation are evidenced; uncertainty denies |
| Allowlist stable identity | Name the stable identity format, owner and audited change process; attest current membership alongside repository permission | INTAKE-01, AC-01, T001/T006, D-02 | BLOCKED: unresolved stable identity and ownership |
| Durable nomination and revalidation | Observe bounded local rejection audit without issue comments, durable dedup, edited/deleted request rejection, fresh terminal nomination, and a distinct newly created eligible `/factory run` resume authorization, separate from the original request, for the existing paused job; no second job is created. Confirm every in-flight outcome before resume; UNKNOWN remains paused with no replay | INTAKE-01, AC-01/02, T001/T002/T006, D-03–D-06 | BLOCKED until observed; a wake-up, permission restoration alone, prior-request reuse, or edit grants no authority |
| Controller identity | Identify the narrowly scoped controller and demonstrate only one may dispatch, with bounded concurrency default one; competing host defers without model dispatch or job/PR/check/merge mutation | HOST-02, AC-03, T002/T005/T006, D-07 | BLOCKED: unresolved controller identity and enforcement |
| Shared-state genesis and divergence | Demonstrate sole genesis, authoritative revisions, divergence refusal, isolated job-failure continuation, shared-authority/repository-safety pause and bounded wake-up-only reconciliation | HOST-02, AC-03, T002/T005/T006, D-07 | BLOCKED until canonical source and authority are evidenced |
| External-effect fence and recovery | Show old-dispatch exclusion including delayed requests, unique attempts, late-write quarantine, in-flight reconciliation, and no resume/replay on UNKNOWN or unbound eligibility | HOST-02, INTAKE-01, AC-02/03, T002/T005/T006, D-05/D-06/D-07 | BLOCKED: CAS, Actions concurrency, timeout, lease age and heartbeat are not an effect fence |
| Projection state source | Identify the canonical shared-state source and sanitized, host-identified projection; prove successful-empty, stale and unavailable reads are distinguishable | HOST-01, AC-04, T003/T005/T006, D-10 | BLOCKED until source is selected and evidenced |
| Collector identity | Identify a read-only collector with no controller, publication, check or merge authority | HOST-01, AC-04, T005/T006 | BLOCKED: unresolved access and permissions |
| Dashboard freshness | Show successful-empty versus stale or unavailable; collector sync age is separate from job liveness. D-08: heartbeat live through five minutes, then STALE, no heartbeat UNKNOWN. D-09: keep last-known stage; no inferred failure or completion and no takeover or replay. D-10: stale-source badge after five minutes since the latest successful source refresh, separately from heartbeat | HOST-01, AC-04–07, T003/T006, D-08/D-09/D-10 | BLOCKED for live evidence; fixture clock results cannot prove source freshness |

For every item, documentation, mocks, and local fixtures are not live evidence. Actions concurrency, CAS, timeout, lease age, and heartbeat alone do not confer effect authority.

## Decision Traceability

| Decision | Locked decision | Source |
|---|---|---|
| D-01 | Created-only exact nomination with event actor | 04-CONTEXT; event provenance |
| D-02 | Eligible current role and stable allowlist; fail closed | 04-CONTEXT; permission and allowlist rows |
| D-03 | Bounded local rejection audit only | 04-CONTEXT; durable nomination |
| D-04 | Durable dedup and fresh post-terminal request | 04-CONTEXT; durable nomination |
| D-05 | Re-check effects and pause on lost eligibility | 04-CONTEXT; recovery evidence |
| D-06 | A distinct newly created eligible resume nomination, submitted as an exact `/factory run` comment separate from the original request, authorizes resuming the same paused job; no second job is created. Require every in-flight outcome confirmed, otherwise stay paused with UNKNOWN and no replay | 04-CONTEXT; recovery evidence |
| D-07 | CAS and timing are not effect fences; no blind replay or cancellation | 04-CONTEXT; controller and fence evidence |
| D-08 | Five-minute heartbeat threshold; older STALE; missing UNKNOWN | 04-CONTEXT; dashboard freshness |
| D-09 | Keep last-known stage without inferring completion, failure or authority | 04-CONTEXT; dashboard freshness |
| D-10 | Separate source refresh and heartbeat; badge stale source | 04-CONTEXT; dashboard freshness |

## Unresolved Blockers

HOST-01 is BLOCKED on the publication principal, exact-head and normal-trigger evidence, canonical source and collector identity. HOST-02 is BLOCKED on controller identity, exclusion of already-dispatched effects, and safe recovery or explicit UNKNOWN. The allowlist stable identity and permission-query authority remain unproven. INTAKE-01 is pending controlled acceptance. No recommendation selects a publisher, source, collector, or effect fence.

## Security Coverage (ASVS Level 1)

This is design coverage, not certification. Unresolved high/critical security gaps remain readiness blockers.

| Surface | ASVS 5.0.0 category/control references | Design mitigation | Status | Evidence/source | Open high/critical blocker |
|---|---|---|---|---|---|
| event intake | V1, V2, V6, V8, V13, V16 | Parse untrusted data, bind actor and authorization, bound audit | OPEN | 04-RESEARCH; provenance, permission, allowlist and request rows | Permission-query and effect-eligibility evidence |
| controller/dispatch | V2, V4, V8, V16 | Validate target, fence effects, reconcile uncertain operations without replay | OPEN | 04-RESEARCH; controller, genesis and recovery rows | Proven effect fence |
| collector/projection | V1, V2, V4, V8, V16 | Sanitize output, validate source, scope read authority and represent freshness | OPEN | 04-RESEARCH; collector, source and freshness rows | Validated canonical source and read-only identity |

## Stop/Go Boundary

Gate A: Requires explicit maintainer approval after Phase 05 plan review; offline fixtures and local implementation only, no live model, GitHub, Actions, sandbox or merge activity.

Gate B: Separate explicit maintainer approval and applicable readiness evidence are required for optional live Phase 06 work; stop on any unresolved prerequisite. No earlier grant, review, or fixture result substitutes.

- PASS: The named scenario ran and met the assertion with appropriate evidence.
- FAIL: The scenario ran and showed a violated assertion.
- SKIP: The scenario was not run; record why.
- UNKNOWN: Outcome or evidence is ambiguous; do not promote to PASS or replay blindly.

Diagnostics: emit only allowlisted sanitized facts and fixed error categories. Never emit environment or Git configuration dumps, authentication output, or raw logs. Keep account and credential verification with the operator or designated runner.
