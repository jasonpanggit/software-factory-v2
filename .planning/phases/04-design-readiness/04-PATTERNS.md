# Phase 04: Design & Readiness - Pattern Map

**Mapped:** 2026-12-23  
**Files analyzed:** 3 design/readiness deliverables  
**Analogs found:** 3 / 3 (documentation analogs; no implementation analogs)

> Phase 04 is planning-only. These patterns apply to documents, not product
> code. They authorize no Gate A implementation, Gate B activity, model call,
> Actions run, or GitHub mutation. HOST-01 and HOST-02 remain blocked where
> evidence is insufficient; Gate A and Gate B remain separate.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `specs/002-controlled-multi-host-proof/spec.md` (inferred path) | utility (feature specification) | transform: decisions/requirements → acceptance criteria | `specs/001-single-issue-pipeline/spec.md` | exact document-role match |
| `specs/002-controlled-multi-host-proof/tasks.md` (inferred path) | utility (sequenced task document) | batch: criteria → ordered tasks | `specs/001-single-issue-pipeline/tasks.md` | exact document-role match |
| `.planning/phases/04-design-readiness/04-READINESS.md` (inferred filename) | utility (readiness proposal) | transform: evidence/decisions → readiness items and blockers | `.planning/phases/01-planning-validation-readiness/01-READINESS.md` | role match; legacy gate proposal |

The roadmap specifies a Spec Kit specification, sequenced tasks, and a Phase 04
readiness proposal but does not lock the new Spec Kit slug or readiness
filename. The paths above follow existing naming conventions; planner may
adjust them without changing the deliverable set. “Utility” is the closest
available role in the requested taxonomy for documentation artifacts.

## Pattern Assignments

### `specs/002-controlled-multi-host-proof/spec.md` (utility, transform)

**Analog:** `specs/001-single-issue-pipeline/spec.md`  
**Tracked source:** yes

**Document boundary pattern** (lines 1-5):
```markdown
# Single-Issue Copilot CLI Pipeline

**Status:** Draft for maintainer review
**Project phase:** Phase 2 implementation and Phase 3 validation
**Execution boundary:** This specification documents future work. It does not
authorize implementation, model calls, or GitHub activity.
```

Copy the explicit status/phase/execution-boundary framing, but state Phase 04's
actual planning-only boundary. Do not copy the old phase numbers or treat its
authorization wording as a current approval.

**Scope and evidence pattern** (lines 18-25, 67-69):
```markdown
## Scope and Constraints

- The first proof uses a maintainer-supplied issue number in a repository
  configured in advance.
- The target is a separate disposable repository, not this factory repository.
...
## Evidence Boundary

Local tests can establish deterministic behavior; mocks do not prove a live
reviewer launch. ... Never report an unexecuted live scenario as passed.
Documentation does not authorize either gate.
```

Translate this structure into the one-target v0.2 boundary, but keep the
Phase 04 user decisions authoritative. In particular, keep the exact
`/factory run` created-comment trigger, both permission and allowlist checks,
permission-loss pause/reconciliation policy, the separate five-minute source
and heartbeat indicators, and explicit HOST-01/HOST-02 blockers.

**Acceptance and traceability pattern** (lines 30-50):
```markdown
## Acceptance Criteria

AC-01: ...
...
## Requirement Traceability

| Requirement | Phase | Spec coverage |
|-------------|-------|---------------|
```

Write observable criteria with explicit outcomes and evidence conditions.
Trace HOST-01, HOST-02, and INTAKE-01 to criteria, while stating that Phase 04
design/planning is not final acceptance. Fixtures must not be described as
proof of hosted identity, permission provenance, or external-effect fencing.

---

### `specs/002-controlled-multi-host-proof/tasks.md` (utility, batch)

**Analog:** `specs/001-single-issue-pipeline/tasks.md`  
**Tracked source:** yes

**Traceability tables** (lines 9-38):
```markdown
## Acceptance-Criteria Traceability

| Acceptance criterion | Spec Kit task IDs |
|----------------------|-------------------|
| AC-01 | T001 |
...
## Requirement Traceability

| Existing requirement | Spec Kit task IDs |
|----------------------|-------------------|
```

Use the two maps to make every acceptance criterion and requirement
discoverable from the sequenced work. Include criteria for the design and
readiness deliverables themselves; do not silently assign a live acceptance
obligation to an offline task.

**Task contract pattern** (lines 41-48 and 85-96):
```markdown
### T001 — Implement issue-to-specification/build/PR flow and model safeguards

Type: implementation
ACs: AC-01, AC-02, ...
Precondition: Gate A ... is explicitly authorized. Implement and test offline only.
```

Retain the task heading, type, AC links, and explicit precondition layout.
Replace implementation-specific tasks with bounded documentation/planning
actions and review checkpoints. Keep Gate A as a later, separately approved
offline implementation gate; Gate B remains a different optional live-proof
gate. No Phase 04 task is authorization to execute either gate.

---

### `.planning/phases/04-design-readiness/04-READINESS.md` (utility, transform)

**Analog:** `.planning/phases/01-planning-validation-readiness/01-READINESS.md`  
**Tracked source:** yes

**Readiness and gate sections** (lines 1, 17, 152-154):
```markdown
# Phase 1 Readiness and Authorization Gate

## Readiness Items

## Stop/Go Boundary

**Gate A — offline implementation:** ... when explicitly authorized.
```

Reuse the scannable readiness-items and stop/go-boundary organization, not the
historical v0.1 readiness content or approvals. For Phase 04, enumerate the
identities, permission boundaries, selected-or-unresolved check/trigger path,
effect-recovery proof, shared-state source, collector permissions, genesis and
divergence handling, and required evidence. Mark unresolved items as blockers
and keep HOST-01/HOST-02 blocked until their required evidence exists.

State plainly that Phase 04 review authorizes neither Gate A nor Gate B. Keep
the future offline fixture scope under Gate A separate from optional live
validation under Gate B, and do not imply that a recommendation, plan review,
mock, or local test clears a live blocker.

## Shared Patterns

### Explicit scope and authorization boundary

**Sources:** `specs/001-single-issue-pipeline/spec.md` lines 1-5, 67-69;
`specs/001-single-issue-pipeline/tasks.md` lines 41-48; and
`.planning/phases/01-planning-validation-readiness/01-READINESS.md` lines
152-158.  
**Apply to:** all three deliverables.

Each artifact should distinguish proposed design from verified evidence and
authorization. Preserve the separate Gate A/Gate B boundary; do not copy
historical approval status or readiness evidence forward.

### Traceability and explicit blockers

**Sources:** `specs/001-single-issue-pipeline/spec.md` lines 30-50 and
`specs/001-single-issue-pipeline/tasks.md` lines 9-38.  
**Apply to:** the specification and tasks; summarize blockers in the readiness
proposal.

Trace requirements → observable acceptance criteria → tasks → evidence.
Represent unresolved or ambiguous live behavior as blocked/unknown rather than
turning a proposal or fixture result into a pass.

### Keep the v0.1 path and evidence intact

**Source:** `specs/001-single-issue-pipeline/spec.md` lines 18-25.  
**Apply to:** all deliverables.

Describe v0.2 as isolated design work; don't imply that the local v0.1
implementation, its records, or historical approvals are a shared-state source
or authorization for new behavior.

## No Implementation Analog Found

The repository analogs above are planning documents only. No existing hosted
workflow/event-intake implementation or cross-host effect-fencing implementation
was identified as a code pattern to copy. Use the Phase 04 research for those
proposed surfaces, preserve its assumptions and open questions, and do not
present documentation or offline fixtures as proof of GitHub-hosted guarantees.

## Metadata

**Analog search scope:** `specs/001-single-issue-pipeline/`,
`.planning/phases/01-planning-validation-readiness/`, Phase 04 context/research,
and project roadmap/requirements.  
**Tracked-source gate:** all named analog paths were verified tracked with
`git ls-files`; no install/runtime mirror paths are used.  
**Pattern extraction date:** 2026-12-23
