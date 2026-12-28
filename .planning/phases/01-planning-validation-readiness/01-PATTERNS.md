# Phase 1: Planning & Validation Readiness - Pattern Map

**Mapped:** 2026-12-21  
**Files analyzed:** 3 anticipated planning artifacts  
**Analogs found:** 3 / 3 for planning content; 0 implementation-file analogs eligible

## Scope Check

`.planning/STATE.md` places the project in Phase 1, status `planning`, with no plans completed. The active phase is planning and validation readiness only. Per the phase boundary in `01-CONTEXT.md:7-9` and `.planning/ROADMAP.md:21-29`, there are **no product implementation files in scope**: this phase produces a detailed Spec Kit feature specification, implementation tasks, and an authorization/readiness record. It does not authorize implementation, live Copilot calls, or writes to a test repository.

The paths below are proposed destinations to make the mapping actionable; CONTEXT.md does not lock a Spec Kit feature slug or directory. The planner should preserve the repository's existing Spec Kit location if one is selected/established, and keep the readiness record in this phase directory.

## File Classification

| New/Modified File (proposed) | Role | Data Flow | Closest Analog | Match Quality |
|-------------------------------|------|-----------|----------------|---------------|
| `specs/001-single-issue-pipeline/spec.md` | utility (feature specification) | transform: phase decisions/requirements → feature spec | `.planning/REQUIREMENTS.md`, `.planning/ROADMAP.md`, `01-CONTEXT.md` | role-match; no existing Spec Kit feature scaffold |
| `specs/001-single-issue-pipeline/tasks.md` | utility (implementation task list) | transform: accepted spec → ordered implementation/validation tasks | `.planning/REQUIREMENTS.md` traceability table; `.planning/codebase/STRUCTURE.md` extension/testing guidance | partial; no existing Spec Kit tasks file |
| `.planning/phases/01-planning-validation-readiness/01-READINESS.md` | utility (authorization/readiness record) | batch: authorization inputs → blocker/readiness status | `.planning/STATE.md`, `01-CONTEXT.md` | role-match |

These are planning artifacts, not runtime components; their data-flow labels describe how planning information is transformed or recorded, not runtime traffic.

## Pattern Assignments

### `specs/001-single-issue-pipeline/spec.md` (utility, transform)

**Analogs:** `.planning/REQUIREMENTS.md` and `.planning/ROADMAP.md` (tracked planning artifacts).

**Scope and requirement pattern** (`.planning/PROJECT.md:41`; `.planning/REQUIREMENTS.md:8-29`):

```markdown
- Use GSD for project context, phase sequencing, and verification. Use Spec Kit for detailed feature specifications and implementation tasks; keep them at different levels rather than maintaining duplicate authoritative backlogs.

### Factory Pipeline
- [ ] **PIPE-01**: A repository maintainer can nominate one eligible issue in a designated target repository for a factory run.
- [ ] **PIPE-02**: The factory can process the nominated issue through intake, specification, implementation, and pull request creation using a Copilot CLI model available to the user's subscription.
```

Copy the separation of concerns: use GSD's roadmap/phase docs for milestone boundaries and Spec Kit for feature-level detail. Preserve requirement IDs and convert each in-scope behavior into testable acceptance criteria. The Phase 1 spec should cover only the approved single-issue proof and plan for a separate authorized target; do not promote deferred queue intake or v2 coordination to v1.

**Acceptance-criteria and execution-gate pattern** (`.planning/ROADMAP.md:21-29`):

```markdown
**Requirements**: None — this is a planning and readiness prerequisite, not a product implementation phase.
**Success Criteria** (what must be TRUE):
  1. The maintainer can review a Spec Kit feature specification and implementation tasks covering the approved one-issue local pipeline, repository checks, one independent review, conditional merge, model selection, dashboard evidence, and failure validation.
  2. The maintainer can inspect a readiness record ...; unresolved items are visibly marked as blockers.
  3. The plan makes the stop/go boundary explicit ...
```

For the detailed spec, retain this measurable “can review / can inspect / remains blocked” framing, and ensure success means documented evidence and explicit approval—not that any live activity has already happened.

**Decision and model-claim pattern** (`01-CONTEXT.md:17-25`):

```markdown
- **D-01:** For the first proof, the maintainer supplies a pre-created issue number from a repository configured in advance. Do not add reusable label-queue intake to v1; issue-queue intake remains deferred to v2.
- **D-04:** Use one model for every model-calling role in the first proof to reduce variables. `gpt-6.2-sol` is the named candidate, subject to confirming actual account and organization entitlement before any run.
- **D-05:** The independent code review uses the same model in a separate, clean reviewer context.
- **D-06:** If `gpt-6.2-sol` is unavailable, stop before work and require an explicit model remapping and restart.
- **D-07:** The model mapping is a candidate functional assignment, not a claim of equivalent quality, latency, context size, or cost.
```

Copy these as locked decisions and caveats rather than rephrasing them into stronger claims. Distinguish candidate assignment from verified entitlement and observed behavior.

### `specs/001-single-issue-pipeline/tasks.md` (utility, transform)

**Analogs:** `.planning/REQUIREMENTS.md` traceability and `.planning/codebase/STRUCTURE.md` guidance (tracked planning artifacts).

**Requirement-to-phase traceability pattern** (`.planning/REQUIREMENTS.md:49-66`):

```markdown
## Traceability
Every v1 requirement is assigned to exactly one phase in the initial roadmap.

| Requirement | Phase | Status |
|-------------|-------|--------|
| PIPE-01 | Phase 2 | Pending |
| PIPE-02 | Phase 2 | Pending |
| TEST-01 | Phase 3 | Pending |
```

Turn the approved spec into sequenced, independently verifiable tasks; retain requirement IDs on tasks so implementation and validation remain traceable. Separate offline validation from any live test, and make the latter dependent on the explicit authorization gate. Do not turn Phase 1 tasks into implementation or live execution tasks.

**Testing-convention pointer** (`.planning/codebase/STRUCTURE.md:122-123`; `.planning/codebase/TESTING.md:51-72, 182-186`):

The tracked codebase map describes a single state-transition authority and standard-library `unittest` coverage using temporary repositories and mocked GitHub boundaries. Point Phase 2/3 task authors there for established constraints and offline test conventions; this does not mean Phase 1 should change or test product code.

### `.planning/phases/01-planning-validation-readiness/01-READINESS.md` (utility, batch)

**Analogs:** `.planning/STATE.md` and `01-CONTEXT.md` (tracked, authoritative planning artifacts).

**Blocker-first pattern** (`01-CONTEXT.md:7-9, 92`):

```markdown
Phase 1 produces ... an explicit readiness/authorization record for the planned proof.
It does not authorize implementation, live Copilot model calls, or writes to a test repository.
... implementation and live activity remain blocked until the user reviews the plan and resolves and explicitly authorizes the target repository, identities, permissions, repository policy, and usage limit.

- The disposable target repository, target identity and visibility, test identities, permissions, repository protections, and live usage limit remain unresolved authorization blockers.
```

Make each authorization item a separate status with evidence/owner or decision needed, and default unresolved items to `BLOCKED`. Cover the separate disposable repository, target identity and visibility, test identities, permissions, repository protections/policy, available Copilot CLI model, and explicit usage limit. A readiness record must not imply authorization on the user's behalf.

Use explicit status for each readiness item, and use the locked decisions in `01-CONTEXT.md` as the authority for issue eligibility, retry behavior, model choice, and reviewer independence.

## Shared Patterns

### Planning authority and artifact separation

**Source:** `.planning/PROJECT.md:41`, `.planning/STATE.md:58-62`, `.planning/ROADMAP.md:21-29`  
**Apply to:** Spec, task list, and readiness record.

Keep GSD phase/milestone scope separate from Spec Kit feature detail. Keep the readiness record as an authorization inventory, not a second requirements backlog.

### Stop/go and fail-closed authorization

**Source:** `01-CONTEXT.md:7-9, 92`; `.planning/ROADMAP.md:21-29`  
**Apply to:** All three artifacts.

```markdown
Implementation and live activity remain blocked until the user reviews the plan and resolves and explicitly authorizes the target repository, identities, permissions, repository policy, and usage limit.
```

Carry the gate into spec assumptions, task dependencies, and readiness status. No plan wording should authorize or schedule live activity before the user resolves the blockers.

### Candidate model and honest evidence

**Source:** `01-CONTEXT.md:22-25`; `.planning/REQUIREMENTS.md:22-29`  
**Apply to:** Spec, tasks, and readiness record.

State `gpt-6.2-sol` as a candidate contingent on account/organization entitlement. Require explicit remapping and restart if unavailable; never describe model equivalence, entitlement, or live behavior as verified in advance.

### Offline tests versus live validation

**Source:** `.planning/codebase/TESTING.md:182-186`; `.planning/codebase/ARCHITECTURE.md:51-55, 178-189`  
**Apply to:** Spec and tasks.

Existing tests and static prerequisite checks are offline evidence only. Keep live Copilot/GitHub validation visibly separate and behind readiness authorization; never count a mock/static check as proof of entitlement or a live run.

## Reusable Factory References (Scope Pointers, Not Code Analogs)

`01-CONTEXT.md:59-75` identifies reusable project capabilities for later implementation planning: deterministic file-backed job lifecycle/state transitions; role/model routing and explicit dispatch; static prerequisite checks; a local dashboard; and standard-library tests with temporary repositories and mocked GitHub boundaries. Map those capabilities to their implementation only in later, authorized phases.

**Tracked-source gate:** The repository worktree lists the factory implementation tree and test suite as untracked. They do not pass `git ls-files`, so this pattern map does **not** name those source files as analogs or copy source excerpts from them. The tracked `.planning/codebase/` documents are the permitted descriptions of those references. The discovered runtime skill is not a tracked analog and is not relevant to this planning-only assignment.

## No Analog Found

| File / pattern | Reason |
|----------------|--------|
| Spec Kit feature directory/template and exact `spec.md` / `tasks.md` structure | No existing `specs/` feature artifacts or Spec Kit scaffold is present in the tracked tree. Planner should use the project's installed/selected Spec Kit convention without creating a duplicate GSD backlog. |
| Direct implementation code excerpts | Product source files are untracked in this checkout and fail the tracked-source gate. Use tracked `.planning/codebase/` documentation as descriptive guidance only. |

## Metadata

**Analog search scope:** `.planning/` project, phase, and codebase docs; repo root for Spec Kit references; `.github/skills/` for project-skill discovery.  
**Tracked files inspected for analogs:** `PROJECT.md`, `REQUIREMENTS.md`, `ROADMAP.md`, `STATE.md`, phase `CONTEXT.md`, and codebase `ARCHITECTURE.md`, `STRUCTURE.md`, `TESTING.md`, `CONVENTIONS.md`.  
**Pattern extraction date:** 2026-12-21
