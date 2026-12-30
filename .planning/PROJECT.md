# Copilot CLI Software Factory

## What This Is

This project is a GitHub Copilot CLI-native software factory for maintainers who want eligible repository work implemented, checked, independently reviewed, and merged without a routine human approval step. The completed v0.1 proof validated one local job against a separate disposable GitHub repository and made its progress and outcome visible in the dashboard.

## Core Value

A maintainer can nominate a well-scoped issue and see it carried through implementation, verification, review, and an accurately reported merge outcome.

## Requirements

### Validated

- One separately authorized, supervised CLI sandbox retry reached an exact-head
  passing required check, independent review and confirmed GitHub merge; the
  first attempt's intentionally failing required check blocked merge. This is
  evidence of feasibility, not of unattended or automated end-to-end operation.

### Active

- [ ] (v0.4) An explicitly nominated, eligible issue can enter one auditable intake path; labels may route work but do not grant authority.
- [ ] (v0.4) On one machine and account, at most one controller acts on a target, and recovery never blindly replays an ambiguous effect.
- [ ] Local and Actions-hosted execution can share a verified pipeline contract for one GitHub.com repository. **Blocked** until the Actions publication identity and normal required-check trigger path are selected and verified.
- [ ] Shared job state has one trusted persistence boundary, with nomination, state mutation, and external-effect authority separated and auditable.
- [ ] Cross-host concurrency, takeover, and recovery are safe against stale workers and already-dispatched effects. **Blocked** until a qualified effect-fencing and recovery mechanism is selected and proven; state-ref compare-and-swap alone is insufficient.
- [ ] A read-only local dashboard projects sanitized shared job state and distinguishes source freshness from active-job liveness; it does not merge a second local-job source.
- [ ] The v0.2 proof is controlled and limited to one GitHub.com target repository; it does not claim production readiness, GHES support, or unbounded autonomous recovery.

### Out of Scope

- Copilot App as an execution runtime — the selected target is Copilot CLI.
- A mechanical port of every upstream Zazencodes feature — retain only what the validated pipeline needs.
- GHES, multi-repository service operation, production-readiness claims, and unbounded automatic takeover.
- Broad model benchmarks, a large fault-injection matrix, and extra specialist reviewer roles beyond what the controlled proof needs.

## Context

- This brownfield workspace has a Python standard-library prototype, file-backed job state, Copilot role prompts, and a static dashboard. A supervised live sandbox run supplements, but does not replace, offline tests.
- The dashboard presents job stages, links, gate and review outcomes, artifacts, and reported usage where available. Partial or unavailable usage is identified explicitly.
- The authorized disposable target was `jasonpanggit/software-factory-v2-sandbox`. The real-code retry used `gpt-6-luna`; builder test execution was denied, so separately approved runner checks were used. Future model calls and GitHub changes need their own authorization.
- The v0.1 local proof is complete; v0.2 evaluates a controlled one-repository contract across local and Actions-hosted execution without claiming production readiness.
- v1.0 is reserved for the future fully working release; neither the v0.1 proof nor the v0.2 planning milestone claims that status.
- The v0.2 design baseline separates the trusted persistence boundary, wake-up-only dispatcher, controller, publication principal, read-only collector, and model/candidate roles. The dedicated state-writer identity is a proposal, not a selected or installed principal.
- HOST-01 remains blocked pending an eligible Actions publication identity and required-check trigger path. HOST-02 remains blocked pending proven fencing of already-dispatched effects and recovery; state-ref compare-and-swap alone does not provide this.
- Phase 04 selected an explicit `/factory run` comment on the target issue as the nomination trigger. Only a newly created command comment by a currently eligible maintainer counts; eligibility requires both current repository write/maintain/admin permission and the configured maintainer allowlist. Unauthorized requests are recorded locally without an issue reply. Active-job duplicates are idempotent; another run after a terminal job requires a fresh authorized comment. Labels remain discovery-only.
- Phase 04 selected re-checking eligibility before each protected effect. If eligibility is lost, future effects pause and in-flight operations are reconciled; a fresh eligible nomination may resume the same job only after every in-flight outcome is confirmed. Unknown outcomes remain paused, and effects without bound permission remain blocked.
- Proposed dashboard source is sanitized shared state collected read-only into a credential-free local projection. Phase 04 selected separate five-minute stale thresholds for source refresh and job heartbeat. Keep source age and heartbeat age distinct; show the last-known stage with STALE for an old heartbeat and UNKNOWN when none is observed. Neither stale source nor stale/missing heartbeat implies failure or completion. v0.1 local job files are not a second v0.2 data source.
- Proposed recovery uses a scheduled one-pass reconciler; confirmed dispatch failures are bounded, ambiguous delivery stays unknown until authoritative reconciliation, and wake-up grants no controller authority. Unique attempt refs, active-attempt identity, and expected head gate readiness; late PRs are quarantined.
- Use GSD for project context, phase sequencing, and verification. Use Spec Kit for detailed feature specifications and implementation tasks; keep them at different levels rather than maintaining duplicate authoritative backlogs.

## Current Milestone: v0.4 — Single-Host Intake and Controller Safety

**Goal:** Design and plan how the nomination path that actually runs gets durable maintainer intake (INTAKE-01) and safe single-controller operation on one machine and account.

**Target features:**
- INTAKE-01 on one host, including queued processing: authorized, deduplicated, provenance-bound nomination with permission re-checks before each protected effect.
- One job per issue across checkouts, with no older command that bypasses the checks.
- Single-controller safety on one host (the single-host part of HOST-02): one active controller, effect fencing, and recovery that never blindly replays an ambiguous effect.
- The open Phase 8 items that block connecting the offline modules: O-03, O-04, O-06, O-11, O-12, O-13, O-19, O-22 to O-25, and O-05 if takeover is enabled.

**Not in this milestone:** cross-host and Actions-host exclusivity (the rest of HOST-02) and HOST-01. Both stay unmet and deferred. No production-readiness claim.

**Boundary:** design and planning first. No product code until explicit Gate A approval after plan review; any model call, sandbox write, or live GitHub validation separately requires Gate B and its readiness items.

## Previous Milestone: v0.3 — Durable Intake and Controller Safety

**Closed 2026-12-30 by the maintainer, not fully verified.** Delivered: an offline Phase 8 slice with open items
(unwired), the reduced operator-run nomination path with one passing live sandbox run, a dashboard view and local
replay protection. INTAKE-01 and HOST-02 are carried forward as unmet. No next milestone is defined.

**Goal:** Design and plan a bounded proof of durable maintainer nomination (INTAKE-01) and single-controller safety with external-effect fencing and safe recovery (HOST-02), building on the v0.2 Phase 04 design decisions and the Phase 06 local proof.

**Target features:**
- INTAKE-01: authorized, deduplicated, provenance-bound nomination with permission re-checks before each protected effect.
- HOST-02: at most one active controller per target, with external-effect fencing, bounded concurrency, and recovery that never blindly replays ambiguous effects.

**Deferred (not in this milestone):** HOST-01 (hosted pipeline parity through GitHub Actions) stays unmet and blocked until an eligible Actions publication identity and the normal required-check trigger path exist; its blocked/Deferred status is unchanged.

**Boundary:** design and planning first. No product code until explicit Gate A approval after plan review; any model call, sandbox write, or live GitHub validation separately requires Gate B and its readiness items. v0.2 closed as complete with HOST-01, HOST-02 and INTAKE-01 carried forward as unmet; v0.3 does not claim them until accepted.

## Constraints

- **Execution surface**: GitHub Copilot CLI — the user selected CLI over the App for this project.
- **Initial validation**: Local runner and a separate disposable GitHub repository — a real PR, repository checks, review, merge, and dashboard outcome are required to establish feasibility.
- **Planning boundary**: Offline implementation requires explicit Gate A approval after plan review and permits only local code and offline verification. Factory model calls, sandbox writes, and live validation require separate Gate B approval and resolution of applicable items in the v0.2 Phase 04 readiness proposal. The v0.1 `01-READINESS.md` remains historical and does not authorize this milestone.
- **Scope**: Keep the initial proof to one issue, one code review, the target repository's normal checks, automatic merge, and dashboard visibility; add complexity only when the evidence requires it.
- **Model claims**: Use only models actually available through the user's Copilot subscription, and treat model equivalence as unproven until measured.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Focus the first proof on one complete local factory job plus dashboard observability. | Validates the central behavior without broadening into platform coverage or production hardening. | — Pending |
| Keep the first pipeline to one independent code review and the target repository's normal checks. | These are the minimum stated conditions for an automatically merged, verified change. | — Pending |
| Defer GitHub Actions, specialized reviewer sets, model benchmarking, cross-host failover, and broad fault testing. | They are not required to prove the local end-to-end path and can be revisited using evidence. | — Pending |
| Use GSD and Spec Kit at complementary planning levels. | GSD manages project context and phases; Spec Kit defines feature-level specifications and tasks. | — Pending |
| Bound v0.2 to a controlled proof for one GitHub.com target, without production-readiness claims. | Keeps the milestone tied to the accepted v0.1 evidence and limits new platform assumptions. | — Accepted |
| Treat HOST-01 and HOST-02 as blocked requirements until their explicit proof obligations are met. | A state writer or state-ref CAS does not by itself establish a compliant Actions publication path or fence in-flight external effects. | — Accepted baseline |
| Close v0.2 with HOST-01, HOST-02 and INTAKE-01 carried forward; start v0.3 scoped to INTAKE-01 and HOST-02 and defer HOST-01. | INTAKE-01 and HOST-02 can be designed and proven offline; HOST-01 depends on external prerequisites (Actions publication identity, required-check trigger path) that do not yet exist. | — Accepted (maintainer, 2026-12-28) |
| Scope v0.4 to one machine and account: prove INTAKE-01 there and split HOST-02 into a single-host part (in scope) and a cross-host part (deferred with HOST-01, unmet). | There is no second host and no Actions publisher, so HOST-02 as written cannot be accepted; the offline modules change nothing until they are connected to the path that runs. | — Accepted (maintainer, 2026-12-30: "A") |
| Keep Gate A (offline implementation) separate from Gate B (live validation). | Planning approval is not authorization for code changes, model calls, sandbox writes, or GitHub/Actions effects. | — Accepted |
| Close v0.3 with INTAKE-01 and HOST-02 carried forward as unmet. | The planned phases were executed; the remaining work is new scope and, for cross-host safety, needs a second host. | — Accepted (maintainer, 2026-12-30) |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition**:
1. Move validated requirements to Validated and explain the evidence.
2. Move invalidated requirements to Out of Scope with a reason.
3. Add newly discovered requirements and decisions.
4. Recheck that the project description and core value remain accurate.

**After each milestone**:
1. Review the project scope and core value.
2. Reassess deferred work and constraints using observed results.
3. Update context with current evidence, user feedback, and known gaps.

---
*Last updated: 2026-12-30 at the start of milestone v0.4*
