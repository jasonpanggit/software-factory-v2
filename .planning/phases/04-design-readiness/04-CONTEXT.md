# Phase 4: Design & Readiness - Context

**Gathered:** 2026-12-23
**Status:** Ready for planning

<domain>
## Phase Boundary

Phase 4 produces a reviewable, bounded v0.2 design for one GitHub.com target:
a Spec Kit specification and sequenced tasks, plus a readiness proposal that
resolves design decisions or explicitly records blockers. It preserves the
separation between a future offline implementation under a new Gate A and any
optional live proof under a separate Gate B. This phase authorizes no product
implementation, model call, Actions run, sandbox write, GitHub mutation, or
live validation. HOST-01 and HOST-02 remain blocked until their required
identity, check-path, effect-fencing, and recovery evidence exists. v0.1
approvals do not carry forward; v1.0 remains the future fully working release.

</domain>

<decisions>
## Implementation Decisions

### Nomination interaction
- **D-01:** Use a newly created comment containing the exact `/factory run` command on the target issue as the explicit nomination trigger. The event actor must be attributed from GitHub event provenance and currently eligible; labels remain discovery-only.
- **D-02:** Eligibility requires both current GitHub repository `write`, `maintain`, or `admin` permission and membership in the configured maintainer allowlist. Permission uncertainty fails closed.
- **D-03:** Record an unauthorized request as a bounded local audit rejection; do not post a denial comment on the issue.
- **D-04:** A duplicate nomination while an issue has an active job is idempotent and creates no second run. After a terminal job, another run requires a fresh authorized `/factory run` comment. Edits, reactions, and label changes are not new requests.

### Permission loss and recovery
- **D-05:** Re-check eligibility before each protected external effect. If eligibility is lost, pause future effects, reconcile already-dispatched operations, and require a fresh eligible nomination before work resumes.
- **D-06:** A fresh eligible nomination authorizes resuming the same paused job only after every in-flight external operation has a confirmed outcome. Continue from the last confirmed step; if reconciliation cannot establish an outcome, remain paused with an explicit `UNKNOWN` outcome. Any effect whose permission cannot be bound remains blocked.
- **D-07:** Do not treat a state revision/CAS, timeout, lease age, or heartbeat loss as an external-effect fence or authority to take over. Do not blindly cancel or replay an ambiguous operation.

### Dashboard freshness and liveness
- **D-08:** Treat a job as live only when its latest heartbeat is no more than five minutes old. Show `STALE` for a previously observed heartbeat older than five minutes and `UNKNOWN` when no heartbeat has been observed.
- **D-09:** Keep the last reported job stage visible as last known. A stale or missing heartbeat does not imply failure or completion and does not permit takeover or replay.
- **D-10:** Keep canonical source-refresh age and job-heartbeat age as separate signals. Show a stale-source badge when the latest successful source refresh is older than five minutes; old source data must not be presented as current even if its cached heartbeat was recent.

### the agent's Discretion
No design choices were delegated. Research and planning may compare evidence-backed options for unresolved technical questions, but must preserve blockers where evidence is insufficient and must not treat a recommendation or plan review as authorization.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope, requirements, and gates
- `.planning/PROJECT.md` — v0.2 scope, accepted design baseline, and separate Gate A/Gate B boundaries.
- `.planning/REQUIREMENTS.md` — HOST-01, HOST-02, and INTAKE-01 obligations and blocked status.
- `.planning/ROADMAP.md` — Phase 4 deliverables and boundaries, and Phase 5/6 dependencies and gates.

### Prior proof decisions and contracts
- `.planning/phases/01-planning-validation-readiness/01-CONTEXT.md` — original one-issue proof decisions; historical approvals do not authorize v0.2.
- `.planning/phases/03-automated-end-to-end-validation/03-CONTEXT.md` — PASS/FAIL/SKIP/UNKNOWN and PAUSED distinctions, evidence handling, and safe treatment of uncertain actions.
- `specs/001-single-issue-pipeline/spec.md` — v0.1 pipeline acceptance contract that the v0.2 path must not misrepresent or weaken.
- `specs/001-single-issue-pipeline/tasks.md` — v0.1 implementation task boundaries.
- `specs/001-single-issue-pipeline/automation-plan.md` — v0.1 validation, authorization-pause, and recovery conventions.

### Existing architecture and validation patterns
- `.planning/codebase/ARCHITECTURE.md` — current mapped state ownership, CLI boundaries, and local-only architecture.
- `.planning/codebase/INTEGRATIONS.md` — mapped GitHub/Copilot integration points; this snapshot predates the v0.1 live proof and is not current proof evidence.
- `.planning/codebase/STRUCTURE.md` — locations and responsibilities of factory, dashboard, and test assets.
- `.planning/codebase/STACK.md` — runtime and dependency constraints; this snapshot predates the v0.1 live proof and is not current proof evidence.
- `.planning/codebase/TESTING.md` — standard-library offline test patterns and evidence limits.
- `factory/bin/job` — existing local job state machine and GitHub side-effect entry points.
- `factory/bin/_config.py` — existing configuration validation.
- `factory/dashboard.html` — existing local read-only dashboard.
- `tests/test_factory.py` — v0.1 regression suite and local fixture patterns.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `factory/bin/job` owns deterministic local job transitions and writes `job.json`; preserve this v0.1 behavior rather than letting new components mutate its state directly.
- `factory/bin/_config.py` is the existing shared configuration validator.
- `factory/dashboard.html` is a static local read-only viewer; it is a presentation reference, not the v0.2 shared-state source.
- `tests/test_factory.py` exercises local lifecycle behavior with temporary repositories and mocked GitHub boundaries.

### Established Patterns
- The current toolkit is a standard-library Python CLI with file-backed job records, Git worktrees, and GitHub operations through `gh`.
- Local advisory locks and state revision checks protect local state transitions but do not fence external effects across hosts.
- Offline tests use `unittest`, temporary Git repositories, and mocked GitHub calls. They cannot establish GitHub Actions identity, permission, or effect-fencing guarantees.
- The dashboard is local and read-only; v0.2 must not silently merge v0.1 local job files as a second source for its shared-state projection.

### Integration Points
- The v0.2 intake boundary must bind the new issue-comment event, actor, exact request, eligibility evidence, and deduplication to one durable job.
- A future Actions path, publication identity, and normal required-check trigger are new design surfaces; the repository currently has no hosted workflow implementation.
- The dashboard will need a sanitized shared-state projection with independently observable source freshness and job liveness.
- Any v0.2 implementation must remain isolated from the v0.1 path and retain its regression coverage.

</code_context>

<specifics>
## Specific Ideas

- The exact nomination syntax is `/factory run` as a newly created comment on the issue.
- A five-minute source freshness threshold and a separate five-minute heartbeat threshold were selected; these are distinct indicators, not a single combined status.
- No additional constraints were added after discussing nomination, permission loss, and dashboard liveness.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within Phase 4 scope.

</deferred>

---

*Phase: 4-design-readiness*
*Context gathered: 2026-12-23*
