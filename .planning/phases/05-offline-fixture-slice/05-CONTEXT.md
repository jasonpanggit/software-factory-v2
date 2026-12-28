# Phase 5: Offline Fixture Slice - Context

**Gathered:** 2026-12-23
**Status:** Ready for planning
**Source:** PRD Express Path (`specs/002-controlled-multi-host-proof/spec.md`)

<domain>
## Phase Boundary

Phase 05 implements and verifies the bounded v0.2 behavior using local fixtures only. It must not invoke models, access GitHub or Actions, write to a sandbox, merge, or alter the v0.1 execution path. Work may begin only after explicit Gate A approval following review of the Phase 05 plan. Gate A covers offline implementation and verification only. Optional live evidence is Phase 06, requires separate Gate B and evidenced readiness, and is not authorized by this phase context.

The deliverable is the offline fixture slice and its outcome reporting. Dashboard work is limited to sanitized projection and badge-state fixtures; no rendered UI is in scope. v0.1 remains the completed historical local proof; v1.0 remains the future fully working release.

</domain>

<decisions>
## Implementation Decisions

### Nomination and eligibility
- **D-01:** Accept only a newly created exact `/factory run` comment on the target issue, attributed to the actor from event provenance; labels are discovery-only. Reject a comment when `issue.pull_request` is present.
- **D-02:** Require both current repository write/maintain/admin permission and configured allowlist membership; uncertainty denies.
- **D-03:** Unauthorized attempts produce only a bounded local audit rejection, never an issue denial comment.
- **D-04:** Deduplicate active nominations by durable request identity. A terminal job requires a fresh eligible comment. Edits and deletions do not authorize a new request.

### Permission loss and controller recovery
- **D-05:** Re-check eligibility before every protected effect. On loss, pause future effects and reconcile dispatched operations.
- **D-06:** Resume the same job from its last confirmed step only after a fresh eligible nomination and confirmed outcomes for all in-flight operations. Otherwise remain paused with UNKNOWN; an effect whose permission cannot be bound stays blocked.
- **D-07:** State revision/CAS, timeout, lease age, heartbeat loss, and Actions concurrency are not external-effect fences or takeover authority. Do not blindly cancel or replay ambiguous effects. Enforce at-most-one controller, bounded concurrency defaulting to one, deferral without mutation, late-write quarantine, explicit genesis/divergence, and wake-up-only hints without authority.

### Projection and truthful fixture outcomes
- **D-08:** A heartbeat no more than five minutes old is live; older is STALE; absent is UNKNOWN.
- **D-09:** Preserve last-known stage; stale or missing heartbeat does not imply failure/completion or permit takeover/replay.
- **D-10:** Keep source-refresh age distinct from heartbeat age; source older than five minutes is stale even when cached heartbeat is recent.
- Each fixture scenario in the Phase 04 specification has its own PASS/FAIL/SKIP/UNKNOWN result; unrun, ambiguous, or skipped cases are never PASS.
- Phase 05 reports the v0.1 regression-isolation scenario as UNKNOWN; it does not run the suite or route probe because this phase is offline-only. Defer that regression and route verification to separately planned Phase 06 work. Any local sandbox preflight or write requires explicit Gate B approval and applicable readiness evidence; prior v0.1 approvals do not carry over.

### the agent's Discretion

The Phase 05 plan must choose and document finite fixture-only defaults for clock behavior, stable fixture ID formats, controller concurrency, retries, audit retention, and wake-up reconciliation bounds. Values must be asserted by fixtures and must not be presented as production or live configuration. The planner may organize code and test doubles according to repository patterns, provided the v0.1 path remains isolated and every specified scenario maps to a task and observable assertion.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope, requirements, and gates
- `.planning/PROJECT.md` — v0.2 boundary, historical v0.1 and separate Gate A/Gate B.
- `.planning/REQUIREMENTS.md` — HOST-01, HOST-02, and INTAKE-01; final acceptance and blocked status.
- `.planning/ROADMAP.md` — Phase 05 Gate A, offline success criteria, and Phase 06 Gate B boundary.

### Phase 04 design contract
- `specs/002-controlled-multi-host-proof/spec.md` — Phase 05 acceptance criteria and expected PASS behavior for each fixture scenario.
- `specs/002-controlled-multi-host-proof/tasks.md` — proposed task sequence and requirement/evidence mapping.
- `.planning/phases/04-design-readiness/04-READINESS.md` — unresolved live evidence and readiness boundaries.
- `.planning/phases/04-design-readiness/04-CONTEXT.md` — locked D-01 through D-10 decisions.

### Existing implementation and test patterns
- `.planning/codebase/ARCHITECTURE.md` — state ownership and local architecture.
- `.planning/codebase/STRUCTURE.md` — factory and dashboard locations.
- `.planning/codebase/TESTING.md` — offline test patterns and evidence limits.
- `.github/skills/factory/SKILL.md` — state/effect boundaries and factory operating constraints.
- `.github/copilot-instructions.md` — repository workflow and credential-safe diagnostics.
- `specs/001-single-issue-pipeline/spec.md` — v0.1 contract; preserve behavior and do not route issue comments as nominations.
- `specs/001-single-issue-pipeline/tasks.md` — v0.1 task and regression boundaries.
- `factory/dashboard.html` — existing UI reference only; this phase does not implement a rendered dashboard.

</canonical_refs>

<specifics>
## Specific Ideas

All integration boundaries must be synthetic/local fixtures. The scenarios and PASS expectations in the Phase 04 specification are the acceptance source; Phase 05 planning may refine task decomposition and finite fixture defaults, not weaken or omit scenarios.

</specifics>

<deferred>
## Deferred Ideas

Live GitHub/Actions/model behavior, hosted parity, exact-head publication path, production publisher/controller/collector identities, canonical shared-state source, and proof of an external-effect fence are Phase 06 or readiness matters. No live guarantee is established by fixtures. Rendered dashboard UI and v1.0 release criteria are out of scope.

</deferred>

---

*Phase: 05-offline-fixture-slice*
*Context gathered: 2026-12-23 via PRD Express Path*
