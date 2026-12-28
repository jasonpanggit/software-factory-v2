# Phase 06 Readiness Decision Proposal

**Status:** Planning proposal only. No readiness item is cleared, no decision is made on the maintainer's behalf, and this document grants no Gate A or Gate B authority.

## Purpose

Identify the maintainer decisions and target-bound evidence needed before the optional Phase 06 proof can become eligible. Phase 04 is verified complete as a design/readiness prerequisite; HOST-01 and HOST-02 remain blocked until their own evidence exists. Planning, offline fixtures, and this proposal do not establish live guarantees.

## Decisions and Evidence Required

| Area | Maintainer decision required | Evidence needed before live proof | Current status |
|---|---|---|---|
| Target and repository policy | Confirm the exact GitHub.com repository, visibility, default branch, required checks, and applicable branch policy. The sandbox named in planning remains a candidate, not a verified target. | Current target identity and policy facts, plus a normal check-trigger observation tied to the exact PR head. | BLOCKED |
| Publisher and check path (HOST-01) | Select the publisher identity and decide how it satisfies the target's publication and required-check policy. | Operator-verified target permissions and a policy-accepted PR/check path whose run head, check name, source, and trigger match the exact expected head. No token material belongs in this document. | BLOCKED |
| Controller and external-effect fence (HOST-02) | Select the single trusted dispatch boundary and the mechanism that excludes old and competing dispatch paths. | Evidence that queued and delayed effects cannot execute after closure or handoff; started effects have independent, matching outcomes before resume; otherwise the job remains paused with UNKNOWN and no replay. CAS, Actions concurrency, timeout, lease age, and heartbeat are not fences. | BLOCKED |
| Canonical shared state | Select the authoritative state source and define its genesis and divergence rules. | Evidence of approved genesis, one authoritative writer, and fail-closed behavior on missing state, rollback, mutation, or divergence across hosts. | BLOCKED |
| Read-only collector (HOST-01) | Select the collector identity and its supported read path. | Evidence the collector cannot admit work or mutate jobs, PRs, checks, or merges; sanitized projections distinguish empty, stale, and unavailable reads and keep source freshness separate from job liveness. | BLOCKED |
| Intake identity and eligibility (INTAKE-01) | Decide the stable maintainer allowlist identity/owner and the permission-query authority. | Evidence of created-comment provenance, current role plus allowlist eligibility, and revalidation at each protected effect. The fresh-resume rule in Phase 04 requires a distinct eligible nomination for the same paused job; it does not create another job. | PENDING CONTROLLED ACCEPTANCE |
| Model and usage | Confirm the exact Copilot CLI model path available to the operator and the permitted usage scope for any authorized live work. | Operator-verified account/model/usage facts and observed behavior under a separate exact Gate B grant. Do not infer access or model equivalence from configuration or a PAT. | UNVERIFIED |

## Authorization Sequence

1. The maintainer resolves the identity, policy, source, and fence decisions above; unknown facts remain blockers.
2. Applicable evidence is collected only under a separately reviewed, exact Gate B authorization. No prior grant, fixture result, plan review, or Phase 04 completion substitutes.
3. T005 remains evidence-only and requires its own exact authorization plus its fixed prerequisite evidence. T006 requires a passing T005, its own exact authorization, and applicable readiness evidence.

The `06-01-PLAN.md` local-reporting path is not authorized by this proposal and requires its own explicit scope authorization. The `06-02-PLAN.draft.md` remains `DRAFT`, `NOT_AUTHORIZED`, and non-dispatchable. Its optional offline Gate A modeling cannot prove publisher/check-trigger behavior, an external-effect fence, or clear HOST-01/HOST-02.

## Boundaries

- This proposal selects no identity, credential, publisher, controller, state source, collector, or fence.
- No GitHub, Actions, credential, model, sandbox, or live-system access is authorized.
- No product code, workflow, readiness status, or external resource may be changed under this proposal.
- Keep diagnostics to allowlisted sanitized facts and fixed error categories; never include environment or Git configuration dumps, authentication output, tokens, or raw logs.

## Source Artifacts

- `.planning/phases/04-design-readiness/04-READINESS.md`
- `.planning/phases/04-design-readiness/04-VERIFICATION.md`
- `.planning/phases/04-design-readiness/04-CONTEXT.md`
- `.planning/phases/06-optional-controlled-live-proof/06-01-PLAN.md`
- `.planning/phases/06-optional-controlled-live-proof/06-02-PLAN.draft.md`
- `.planning/ROADMAP.md`
