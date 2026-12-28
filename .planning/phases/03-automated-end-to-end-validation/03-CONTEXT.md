# Phase 3: Automated End-to-End Validation - Context

**Gathered:** 2026-12-22
**Status:** Ready for planning

<domain>
## Phase Boundary

Phase 3 defines and verifies automated evidence for the local real-code factory flow against the separate disposable GitHub repository: the intentional failing-check attempt, its explicitly authorized fresh retry, and the resulting dashboard states. It must preserve the existing synthetic validation contract and distinguish PASS, FAIL, SKIP, UNKNOWN, and the non-final PAUSED operation status. No additional model call, sandbox write, GitHub mutation, or live validation is authorized by this discussion. Any future live action remains blocked until all applicable Gate B readiness items are resolved and the operator separately authorizes that action.

</domain>

<decisions>
## Implementation Decisions

### Existing contracts to preserve
- **D-01:** Keep real-code nominated validation distinct from the existing synthetic `tests/live_validation.py` interface. Use the existing nominated factory path and preserve factory-owned job state; do not repeat or modify prior proof evidence.
- **D-02:** Preserve the planned one failing-check attempt followed only by an explicitly authorized fresh retry of the same still-eligible issue. Do not automatically replay uncertain actions or infer authorization from a plan, technical verdict, or prior approval. Keep `PAUSED` distinct from scenario verdicts.
- **D-03:** Preserve the project's live-operation boundary. This Phase 3 context does not clear Gate B, authorize a model invocation, or authorize a target-repository operation. Treat the latest `.planning/STATE.md` chronology as current; readiness-table statuses and older summaries are historical unless reconciled with that chronology.

### Validation report
- **D-04:** Create a human-readable Markdown report from the machine-readable run record and provide a concise CLI summary.
- **D-05:** Keep the report concise and evidence-oriented: show each scenario's verdict, exact PR and head, check/review/merge evidence, blockers, and usage availability.
- **D-06:** Surface the report once as a run-level dashboard summary link and print its path in the CLI; do not duplicate the run-level report link on each scenario job card.
- **D-07:** Refresh the report after each confirmed action or pause. Show `PAUSED` as operation status, not as a scenario verdict.

### Dashboard proof
- **D-08:** Browser DOM assertions for both outcomes are the decisive dashboard pass criteria. Retain screenshots as supporting evidence; persisted JSON alone is not rendered proof.
- **D-09:** Verify and retain dashboard evidence after the failing-check attempt and again after the retry, so both the failure and success states are observed.
- **D-10:** If DOM assertions pass but screenshot capture fails, the dashboard may still PASS; record the missing screenshot as a warning.
- **D-11:** Passing pipeline scenarios with unavailable or unverified dashboard evidence must produce an overall `UNKNOWN`, not `PASS`. Preserve any known `FAIL` or `SKIP` outcome rather than rewriting it as `UNKNOWN`.

### the agent's Discretion
No decisions were delegated. For details not settled here, follow the existing acceptance criteria and automation plan without widening scope or relaxing the live-operation gate.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope, requirements, and authorization
- `.planning/ROADMAP.md` — Phase 3 boundary, dependencies, and success criteria.
- `.planning/PROJECT.md` — project scope, Gate A/Gate B boundary, and model claims.
- `.planning/REQUIREMENTS.md` — TEST-01, TEST-02, and TEST-03.
- `.planning/STATE.md` — latest project status, proof chronology, and current blockers; reconcile older records against this file.
- `.planning/phases/01-planning-validation-readiness/01-READINESS.md` — live readiness evidence and explicit authorization boundary; the current proof does not authorize another run.
- `.planning/phases/01-planning-validation-readiness/01-CONTEXT.md` — prior locked decisions on issue selection, model use, and reviewer role.

### Validation specification and decisions
- `specs/001-single-issue-pipeline/automation-plan.md` — nominated real-code validation contract, authorization pauses, retry evidence, report envelope, and recovery rules.
- `specs/001-single-issue-pipeline/spec.md` — AC-10 and the broader pipeline acceptance criteria.
- `specs/001-single-issue-pipeline/tasks.md` — prior T004/T005 and real-code validation task boundaries.

### Code and test conventions
- `.planning/codebase/TESTING.md` — standard-library unittest patterns and live/offline evidence boundary.
- `.planning/codebase/CONVENTIONS.md` — CLI, error-handling, and test conventions.
- `.planning/codebase/STRUCTURE.md` — factory and dashboard locations and job-state ownership.
- `tests/nominated_validation.py` — current real-code validation CLI and JSON result envelope.
- `factory/bin/_nominated_validation.py` — ordered factory operations and exact evidence checks.
- `factory/bin/_validation_state.py` — durable PAUSED/active/pending action and scenario state.
- `factory/dashboard.html` — local read-only dashboard currently loading per-job `job.json`; it does not yet surface the run-level validation manifest/report.
- `tests/live_validation.py` — existing synthetic validation interface that must remain unchanged.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `tests/nominated_validation.py` — local real-code validation CLI with `init`, `prepare`, `status`, and `resume`, emitting machine-readable state and action approvals.
- `factory/bin/_nominated_validation.py` — ordered first-attempt and retry operations that call the existing nominated job, dispatch, gate, and merge interfaces.
- `factory/bin/_validation_state.py` — durable validation-run state, one-use matching approvals, and explicit handling of uncertain actions.
- `factory/dashboard.html` — existing read-only dashboard for per-job records and their evidence; the requested run-level report link is a new presentation gap.
- `tests/test_nominated_validation.py`, `tests/test_validation_state.py`, and `tests/test_nominated_integration.py` — focused offline tests for the real-code validator and persisted state.

### Established Patterns
- The toolkit uses Python standard-library `unittest`, temporary local repositories, and mocked external boundaries for offline validation.
- `factory/bin/job` owns `job.json`; the separate validation manifest links to job records and must not replace or mutate their state.
- The validator emits scenario and dashboard verdicts separately; live calls and GitHub writes are guarded by per-action approvals, and uncertain actions require inspection rather than replay.
- The dashboard is local and read-only; rendered browser evidence is separate from persisted JSON evidence.

### Integration Points
- The Markdown report should derive from the machine-readable run record so displayed outcomes do not become a second source of truth.
- The dashboard currently discovers per-job records only; a run-level summary/link must be connected without changing job-state ownership.
- Browser verification must bind both scenario rows to their actual job/PR/head/check/review/merge evidence and preserve a screenshot after each scenario observation.

</code_context>

<specifics>
## Specific Ideas

- The user selected a concise Markdown report derived from the run manifest, linked once from the run-level dashboard summary and refreshed after confirmed actions or pauses.
- The dashboard's DOM assertions are decisive; screenshots support those checks and are retained after both the failure and retry observations.
- Screenshot capture failure alone is a warning when DOM assertions pass, but missing dashboard verification keeps the overall validation `UNKNOWN`.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within Phase 3 scope.

</deferred>

---

*Phase: 3-automated-end-to-end-validation*
*Context gathered: 2026-12-22*
