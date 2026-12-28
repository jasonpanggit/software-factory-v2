# Phase 1: Planning & Validation Readiness - Context

**Gathered:** 2026-12-21
**Status:** Ready for planning

The original phase boundary below is historical. The adopted Gate A/Gate B
boundary and subsequent authorizations are recorded in `01-READINESS.md`.

<domain>
## Phase Boundary

Phase 1 produces the detailed Spec Kit feature specification and implementation tasks, plus an explicit readiness/authorization record for the planned proof. It does not authorize implementation, factory model calls, or writes to a test repository. The detailed plan must preserve the stop/go gate: implementation and live factory activity remain blocked until the user reviews the plan and resolves and explicitly authorizes the target repository, identities, permissions, repository policy, and usage limit. A separately requested basic CLI check is recorded in `01-READINESS.md`.

</domain>

<decisions>
## Implementation Decisions

### Issue input and re-runs
- **D-01:** For the first proof, the maintainer supplies a pre-created issue number from a repository configured in advance. Do not add reusable label-queue intake to v1; issue-queue intake remains deferred to v2.
- **D-02:** If the supplied issue is missing, closed, or otherwise ineligible, stop with a clear blocker. Do not silently select a different issue.
- **D-03:** Refuse repeat processing of an issue by default. An intentional retry requires an explicit retry action.

### Model selection and role mapping
- **D-04:** Use one model for every model-calling role in the first proof to reduce variables. `gpt-6.2-sol` is the named candidate, subject to confirming the account and model availability in the intended factory CLI context before a run. Applicable organization policies still apply; owner confirmation is not required by default.
- **D-05:** The independent code review uses the same model in a separate, clean reviewer context. Independence for this proof means a distinct review context, not a different model.
- **D-06:** If `gpt-6.2-sol` is unavailable, stop before work and require an explicit model remapping and restart. Do not automatically substitute another model.
- **D-07:** The model mapping is a candidate functional assignment, not a claim of equivalent quality, latency, context size, or cost. Before GO, record evidence of the account and model availability in the intended CLI context. A separately authorized basic CLI call succeeded, but factory workflow behavior remains unverified until authorized live validation.

### The agent's Discretion
No decisions were delegated to the agent during this discussion.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope, requirements, and authorization
- `.planning/ROADMAP.md` — phase boundaries, proof scope, and explicit execution gate.
- `.planning/REQUIREMENTS.md` — v1 pipeline, dashboard, validation, and model requirements; v2 queue-intake boundary.
- `.planning/PROJECT.md` — project constraints, model-claim policy, and unresolved target/usage authorization.
- `.planning/STATE.md` — current blockers and project decisions.

### Existing model and factory behavior
- `MODEL-MAPPING.md` — proposed role mappings and explicit entitlement/equivalence caveats.
- `factory/config.json` — current model assignments and risk/surface reviewer routing.
- `.planning/codebase/ARCHITECTURE.md` — state machine, dispatch, gating, evidence, and dashboard architecture.
- `.planning/codebase/STRUCTURE.md` — locations of CLI scripts, configuration, role prompts, tests, and dashboard.

### Validation and conventions
- `.planning/codebase/TESTING.md` — offline test patterns and the absence of live Copilot/GitHub end-to-end coverage.
- `.planning/codebase/CONVENTIONS.md` — existing Python CLI, error-handling, and test conventions.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `factory/bin/job` — existing file-backed job state machine and issue/job lifecycle; current state transitions and GitHub effects are deterministic CLI operations.
- `factory/bin/route` and `factory/bin/dispatch` — existing role/model routing and explicit model dispatch; relevant to the single-model candidate and independent reviewer context.
- `factory/bin/_config.py` — shared validation for configured models and routing.
- `factory/bin/doctor` — static prerequisite checks; it does not make a model call and therefore is not evidence of model entitlement.
- `factory/dashboard.html` — existing local dashboard for job state and outcomes.
- `tests/test_factory.py` — standard-library unittest coverage with temporary repositories and mocked GitHub calls.

### Established Patterns
- Python standard library scripts under `factory/bin/` own deterministic transitions; `factory/bin/job` is the sole writer of `job.json`.
- Tests use `unittest`, temporary Git repositories, actual local git operations, and mocked GitHub boundaries.
- Existing tests and static checks do not verify live Copilot model access, subscription entitlement, or GitHub end-to-end behavior.

### Integration Points
- The configured repository and issue number enter through factory job creation and are represented in persisted job state.
- Model choice is configured in `factory/config.json`, routed by `factory/bin/route`, and passed to Copilot by `factory/bin/dispatch`.
- Job state and generated artifacts feed the existing `factory/dashboard.html`.
- Automated validation should build on `tests/test_factory.py` patterns while keeping any live test behind the separate-target authorization gate.

</code_context>

<specifics>
## Specific Ideas

- The user selected `gpt-6.2-sol` as the single-model candidate for the first proof, conditional on verifying entitlement.
- The code review should use a separate clean reviewer context even though it uses the same model.

</specifics>

<deferred>
## Deferred Ideas

- Reusable issue-queue/label intake remains v2 scope, not part of this first proof.
- Role-specific model routing and broad model benchmarking remain outside the lean first proof unless later evidence shows they are needed.
- The disposable target repository, target identity and visibility, test identities, permissions, repository protections, and live usage limit remain unresolved authorization blockers.

</deferred>

---

*Phase: 1-planning-validation-readiness*
*Context gathered: 2026-12-21*
