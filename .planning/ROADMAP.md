# Roadmap: Copilot CLI Software Factory

## Overview

The v0.1 milestone targets one maintainer-nominated issue through a local Copilot CLI factory run against a separate disposable GitHub repository, with checks, one independent review, policy-permitted automatic merge, and dashboard visibility. The [scoped unattended pilots](phases/03-automated-end-to-end-validation/03-VERIFICATION.md) verified the failing-check and successful retry paths, including both rendered dashboard checkpoints, with zero mid-run receipts. New live model or target-repository activity remains separately gated. GitHub Actions, issue-queue intake, and multi-controller/multi-job coordination remain v0.2 scope and are not phases in this historical roadmap.

The current v0.2 milestone adds a controlled, one-GitHub.com-repository design and proof path. Phase 4 is design/readiness only; Phase 5 is an offline, fixture-based implementation slice gated by explicit Gate A; Phase 6 is optional and requires separate Gate B plus evidenced readiness. HOST-01 and HOST-02 remain blocked until their identity/check-trigger and external-effect-fencing/recovery prerequisites are proven. The v0.1 record below remains historical evidence and is not replaced by this roadmap. v1.0 is reserved for the future fully working release; no v1.0 release criteria are defined here.

## Milestones

- ✅ **v0.1 — Local Factory Proof** — Phases 1–3 completed; evidence retained below.
- ✅ **v0.2 — Controlled Multi-Host Proof** — Phases 4–6 completed (Phase 6 passed, qualified). Closed with HOST-01, HOST-02 and INTAKE-01 carried forward as unmet.
- ⚠️ **v0.3 — Durable Intake and Controller Safety** — Phases 7–9 executed; closed 2026-12-30 by the maintainer, **not fully verified**. INTAKE-01 and HOST-02 carried forward as unmet; HOST-01 stays deferred. Open items: `phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md`.
- 🚧 **v0.4 Single-Host Intake and Controller Safety** — Phases 10–13 (13 is conditional). Roadmap created 2026-12-30; design and planning only; no Gate A or Gate B granted.

## v0.1 — Local Factory Proof

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [x] **Phase 1: Planning & Validation Readiness** - Produce the detailed Spec Kit plan and an explicit authorization/readiness gate; no implementation or live factory activity.
- [x] **Phase 2: Single-Issue Pipeline & Dashboard** - Deliver one issue end to end with dashboard visibility of the pipeline and its outcomes.
- [x] **Phase 3: Automated End-to-End Validation** - Verify the real success and failing-check paths against the disposable repository.

## v0.2 — Controlled Multi-Host Proof

- [x] **Phase 4: Design & Readiness** - Resolve or explicitly disposition cross-host design questions and produce reviewable Spec Kit planning plus a readiness proposal; no implementation or live activity.
- [x] **Phase 5: Offline Fixture Slice** - Offline implementation and verification passed; the legacy regression remains UNKNOWN/unrun and is deferred to Phase 6.
- [x] **Phase 6: Optional Controlled Live Proof** - Passed (qualified) on 2026-12-28: one operator-nominated issue completed on the same-Mac runner under a separate exact Gate B, with independent re-review; HOST-01, HOST-02 and INTAKE-01 remain unaccepted.

## v0.3 — Durable Intake and Controller Safety

- [x] **Phase 7: Design & Readiness** - Complete 2026-12-28: reviewable v0.3 design, Spec Kit specification and tasks, and a readiness proposal; maintainer accepted P-01 to P-07; P-08 (allowlist identity) open. No implementation or live activity.
- [~] **Phase 8: Offline Intake and Controller-Safety Slice** - EXECUTED WITH OPEN ITEMS 2026-12-28 (not verified; two independent code reviews returned REVISE; see 08-OPEN-ITEMS.md). Offline, fixture-based implementation and verification of the local slice of durable nomination and single-controller safety; requires explicit Gate A after plan review.
- [~] **Phase 08.1: Nomination Lifecycle and Controller-Safety Gap Closure** - EXECUTED, NOT VERIFIED (2026-12-29, Gate A). Closes eight Phase 8 open items (O-01, O-02, O-07, O-09, O-14, O-15, O-16, O-18), each only within the limits in 08-OPEN-ITEMS.md, offline against fakes. INTAKE-01 and HOST-02 stay unmet.
- [ ] **Phase 08.2: Operator-Run Nomination Path and Dashboard View** - EXECUTED, NOT VERIFIED (reduced slice; Gate A granted 2026-12-29; both plans executed; code review shallow, see 08.2-REVIEW.md). One operator command binds one issue's `/factory run` comment into the existing grant and job, the runner re-checks it before each effectful action, and the dashboard shows nominator, comment and "pause protection: unavailable". Offline against fakes; INTAKE-01 and HOST-02 stay unmet.
- [ ] **Phase 9: Optional Controlled Live Proof** - Conditional. One separately authorized live scenario under an exact Gate B; otherwise recorded BLOCKED, SKIP, or UNKNOWN.

## v0.4 — Single-Host Intake and Controller Safety

- [x] **Phase 10: Durable Safety State and Known Defects** - Put safety state outside every checkout and close the known safety defects while the Phase 8 modules are still unconnected. (completed 2026-12-30)
- [ ] **Phase 11: Single-Host Controller Safety and Operator Exits** - One controller per target for every run, recovery without replay, and logged operator actions to clear a pause or abandon a job.
- [ ] **Phase 12: Connected Nomination Intake and Enforcement** - Connect durable intake and per-effect checks to the path that runs, with no command that bypasses them, and show job state on the dashboard.
- [ ] **Phase 13: Conditional Live Proof** - Only under a separate Gate B. Maps no requirement; INTAKE-01 cannot be accepted without its live evidence.

## v0.1 — Local Factory Proof (Phase Details)

### Phase 1: Planning & Validation Readiness
**Goal**: As a maintainer, I want to review a detailed run plan and readiness gate, so that execution waits for my authorization.
**Artifacts**: The feature specification is `specs/001-single-issue-pipeline/spec.md`; its sequenced implementation and validation tasks are in `specs/001-single-issue-pipeline/tasks.md`.
**Mode**: mvp
**Depends on**: Nothing (first phase)
**Requirements**: None — this is a planning and readiness prerequisite, not a product implementation phase.
**Success Criteria** (what must be TRUE):
  1. The maintainer can review a Spec Kit feature specification and implementation tasks covering the approved one-issue local pipeline, repository checks, one independent review, conditional merge, model selection, dashboard evidence, and failure validation.
  2. The maintainer can inspect a readiness record that identifies the separate disposable repository, target identity and visibility, test identities, permissions and repository protections, subscription-available Copilot CLI model, and authorized usage limit; unresolved items are visibly marked as blockers.
  3. The plan distinguishes explicit offline implementation approval (Gate A) from live proof approval (Gate B). Gate B preserves every target, identity, permission, repository policy, model, and usage prerequisite.
**Plans**: 1/1 plans executed

Plans:
- [x] 01-01-PLAN.md — Create Spec Kit pipeline spec/tasks and explicit readiness gate

### Phase 2: Single-Issue Pipeline & Dashboard
**Goal**: As a maintainer, I want one eligible issue processed through the pipeline with dashboard visibility, so that I can observe a verified change before it is merged.
**Mode**: mvp
**Depends on**: Phase 1
**Execution gate (A)**: Phase 2 is offline only. Obtain explicit maintainer approval for local implementation and offline tests under `.planning/phases/01-planning-validation-readiness/01-READINESS.md`. Gate A permits no live model calls or sandbox writes. Gate B governs all live factory work.
**Requirements**: PIPE-01, PIPE-02, PIPE-03, PIPE-04, PIPE-05, DASH-01, DASH-02, DASH-03, MODEL-01
**Success Criteria** (what must be TRUE):
  1. A maintainer can nominate one eligible issue in the authorized target repository and identify the resulting factory job in the dashboard.
  2. The job uses an explicitly selected Copilot CLI model available to the user's subscription, reports the actual selected model, and does not silently substitute another model.
  3. The nominated issue can proceed through intake, specification, implementation, and pull request creation, with the target repository's normal checks and one independent code review recorded before delivery.
  4. During the run, the dashboard reflects persisted stage/status and latest activity, and shows issue/PR links, check/review/merge outcomes, blockers, artifacts, and usage availability honestly.
  5. When required checks and review pass and repository policy permits, the factory automatically merges the pull request and records the confirmed GitHub outcome; a failed check or review is surfaced as a blocker, not success.
**Plans**: 1/1 executed offline

Plans:
- [x] 02-01-PLAN.md — Implement T001–T004 under Gate A and verify offline

### Phase 3: Automated End-to-End Validation
**Goal**: As a maintainer, I want automated evidence from the local end-to-end run, so that I can assess whether the factory works against GitHub.
**Mode**: mvp
**Depends on**: Phase 2
**Requirements**: TEST-01, TEST-02, TEST-03
**Success Criteria** (what must be TRUE):
  1. Automated local validation against the authorized separate disposable GitHub repository exercises the actual PR, target checks, independent review, permitted merge, and dashboard outcome.
  2. The validation report distinguishes PASS, FAIL, SKIP, and UNKNOWN and never presents an unexecuted live test as passed.
  3. A failing-required-check case confirms that the change is not merged and that the dashboard exposes the failure.
**Plans**: 3 (separate authorizations)

**Wave 1 — offline only, verified under maintainer Gate A**
- [x] [03-01-PLAN.md](phases/03-automated-end-to-end-validation/03-01-PLAN.md) — Nominated report and browser evidence verified with local fixtures; see the [offline summary and readiness proposal](phases/03-automated-end-to-end-validation/03-01-SUMMARY.md) (AV-T06/AV-T07).

**Wave 2 — scoped live proof verified under separate Gate B authorization**
- [x] [03-02-PLAN.md](phases/03-automated-end-to-end-validation/03-02-PLAN.md) — Independently verified both outcomes of a new, explicitly authorized live proof (AV-T08); see [live evidence](phases/03-automated-end-to-end-validation/03-02-SUMMARY.md).

**Scoped offline amendment — verified under a separate maintainer Gate A**
- [x] [03-03-PLAN.md](phases/03-automated-end-to-end-validation/03-03-PLAN.md) — The opt-in bounded driver passed offline restart, authority and browser fixtures; see the [offline proof](phases/03-automated-end-to-end-validation/03-03-SUMMARY.md) (BA-01–BA-06). No live proof or authorization.

## v0.2 — Controlled Multi-Host Proof (Phase Details)

### Phase 4: Design & Readiness
**Goal**: The maintainer can review a bounded v0.2 design and know exactly which decisions and evidence are required before implementation or live proof.
**Depends on**: Phase 3
**Requirements**: None — this is a planning/readiness prerequisite; v0.2 requirements have a single final acceptance phase in Phase 6.
**Success Criteria** (what must be TRUE):
  1. The maintainer can review a Spec Kit specification and sequenced tasks for one GitHub.com target, with offline implementation and optional live proof clearly separated.
  2. A reviewable decision record explicitly resolves or marks unresolved authorization boundaries, publication and collector identities, the normal required-check trigger, controller fencing and recovery, nomination permission-race handling, dashboard source/freshness/liveness, state genesis/divergence, and wake-up-only dispatch.
  3. The maintainer can review the post-start permission-loss policy and its alternatives. Phase 04 selects re-checking eligibility before each protected effect, pausing future effects on loss, reconciling in-flight operations, and requiring a fresh eligible nomination; the same job resumes only after in-flight outcomes are confirmed, otherwise it remains paused with UNKNOWN. Effect classes without bound permission remain blocked.
  4. The readiness proposal names the evidence needed to clear HOST-01 and HOST-02, preserves their blocked status until evidence exists, and states that plan review alone authorizes neither Gate A nor Gate B.
**Plans**: 4 plans (3 original plans plus 1 verification-gap closure)

Plans:
**Wave 1**
- [x] 04-01-PLAN.md — Trace the nomination path across the v0.2 design artifacts

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 04-02-PLAN.md — Record technical alternatives, evidence, and unresolved blockers

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 04-03-PLAN.md — Audit source coverage, credential safety, and readiness boundaries

**Wave 4 — Verification gap closure**
- [x] 04-04-PLAN.md — Require a fresh eligible nomination to resume the same paused job; Phase 04 verification passed.

**Cross-cutting constraints:** <!-- gsd-generated -->
- The design requires ASVS Level 1 coverage of future event, controller, and collector surfaces without claiming certification, and treats unresolved high/critical security gaps as readiness blockers.

**UI hint**: yes
**Artifacts**: Reviewable Spec Kit specification/tasks and a Phase 04 readiness proposal; no product-code changes or live actions.

### Phase 5: Offline Fixture Slice
**Goal**: The maintainer can verify the bounded v0.2 implementation behavior locally without invoking models or affecting GitHub, Actions, or the v0.1 execution path.
**Depends on**: Phase 4
**Requirements**: None — this offline slice supports, but is not final acceptance for, the v0.2 requirements; in particular, fixtures do not satisfy HOST-01 or HOST-02 live guarantees.
**Execution gate (A)**: Requires explicit maintainer approval after review of the Phase 05 plan. Earlier v0.1 Gate A approvals do not authorize or satisfy this Phase 05 Gate A. Gate A permits local implementation and offline verification only: no model calls, sandbox writes, GitHub/Actions runs, or merges. Keep the v0.2 path isolated from v0.1.
**Success Criteria** (what must be TRUE):
  1. An offline fixture run reports PASS, FAIL, SKIP, or UNKNOWN for each scenario enumerated in the reviewed Phase 04 specification; skipped, ambiguous, or unexecuted behavior is never represented as PASS.
  2. Fixtures exercise durable nomination provenance and deduplication, edited-request invalidation, permission denial/uncertainty, controller contention, stale revisions, state genesis/divergence, bounded retry, unique attempt identities, late-write quarantine, job-failure isolation, stale-head evidence, and wake-up-only reconciliation.
  3. Fixtures show that CAS/revision changes alone do not authorize an external-effect handoff, ambiguous effects are not blindly replayed, and timeout/heartbeat loss does not trigger automatic takeover.
  4. Offline dashboard fixtures distinguish successful-empty, stale, and unavailable shared-state reads from active-job liveness. The v0.1 regression-isolation scenario remains UNKNOWN in Phase 05 because the legacy suite and route probe are not run under this offline boundary.
**Plans**: 2/2 plans executed
- [x] 05-01-PLAN.md
- [x] 05-02-PLAN.md
**Supplemental gap closure**: 05-03-PLAN.md — G-05-2 closed within offline fixture scope; UAT accepted and Phase 05 verification passed.
**UI hint**: yes

### Phase 6: Optional Controlled Live Proof
**Goal**: The maintainer can extend and use the existing same-Mac v1 runner for one ordinary, operator-nominated issue, with exact path scope, normal target checks, one independent review, policy-permitted merge, and a truthful dashboard outcome. Shared runner credentials are an accepted local residual risk, not isolation. This local-first proof makes no hosted-parity, multi-host recovery, or automated-intake claim.
**Depends on**: Phase 5. Reporting-only work is independent of live readiness; a proposed separately gated prerequisite would fill the missing setup path before any protected T005.
**Requirements**: None — the local-first proof does not satisfy HOST-01, HOST-02, or INTAKE-01; those remain deferred and unmet in `REQUIREMENTS.md`. The v0.2 multi-host milestone remains open.
**Execution gates (A/B)**: Gate A requires explicit maintainer approval after review of the local implementation plan and permits local code changes and offline verification only. It permits no model calls, sandbox writes, GitHub/Actions access, or live factory run. A new live issue run requires a separate exact Gate B decision and fresh readiness for the selected target, issue, identities, permissions, model/usage, checks, repository policy, and permitted effects. Prior v0.1 authorizations do not transfer. Use the existing same-Mac v1 runner; do not select a replacement host or publisher. Shared credentials are an accepted local residual risk, not an isolation guarantee. If Gate B is absent or a prerequisite remains unmet, record BLOCKED, SKIP, or UNKNOWN; do not imply live acceptance.
**Success Criteria** (what must be TRUE):
  1. After Gate A, the local runner supports one grant-bound ordinary operator nomination and exact repository-relative path scope while preserving existing issue-14/21 runner behavior.
  2. Offline tests verify the new local scope and preserve existing exact-head checks, independent review, merge safeguards, dashboard outcomes, and no-blind-replay behavior; fixture results are not live acceptance.
  3. If a separate exact Gate B and fresh readiness are later approved, one selected issue runs through the existing local runner and its check, independent review, policy-permitted merge, issue outcome, and dashboard evidence bind to the same candidate head.
  4. Without that Gate B or with any unmet prerequisite, the live scenario is recorded as BLOCKED, SKIP, or UNKNOWN and is never represented as passed.
  5. HOST-01, HOST-02, and INTAKE-01 remain deferred and unmet; no hosted parity, cross-host recovery, or automated-intake guarantee is claimed.
**Plans**: 2/2 plan scopes complete; one operator-nominated live attempt (issue 31) completed under a separate exact Gate B and is recorded in `06-03-LIVE-REPORT-R4.md`
**Verification**: `passed` (5/5 truths; truth 3 qualified) as of 2026-12-28. History: `gaps_found` (4/5) on 2026-12-27, before the live attempt. Two independent credential-safe reviews corroborated the GitHub-side facts, the code behavior and the readiness inputs; the open review items were resolved by inspection. Caveats stand: hook effects uncontained, reviewer separation not isolation, private receipts rest on operator attestation, one issue on one Mac

Plans:
- [x] 06-01-PLAN.md — Record readiness and conditionally gate T005/T006 evidence
- [x] 06-02-PLAN.md — Implement and verify the local-first single-issue scope under Gate A; any later live run remains under a separate Gate B
**UI hint**: yes

**Deferred v0.2 acceptance:** The local-first plan is supporting evidence only. HOST-01, HOST-02, and INTAKE-01 remain unmet and deferred; this phase does not close the v0.2 multi-host milestone or alter historical reports, T004 evidence, or legacy closure conditions.

## v0.3 — Durable Intake and Controller Safety (Phase Details)

### Phase 7: Design & Readiness
**Goal**: The maintainer can review a bounded v0.3 design for durable nomination and single-controller safety, and know exactly which decisions and evidence are required before implementation or any live proof.
**Depends on**: Phase 6
**Requirements**: None — this is a planning/readiness prerequisite. Phase 8 can accept only the local slice of INTAKE-01 and HOST-02 on offline evidence; the complete requirements stay unmet in v0.3 (the cross-host and live-only parts are not provable offline), with optional live evidence in Phase 9.
**Success Criteria** (what must be TRUE):
  1. The maintainer can review a Spec Kit specification and sequenced tasks for INTAKE-01 and HOST-02 that build on the Phase 04 decisions (the `/factory run` comment trigger, eligibility re-check before each protected effect) and the Phase 06 local proof, with offline implementation and optional live proof clearly separated.
  2. A reviewable decision record resolves or explicitly marks unresolved: durable nomination storage and deduplication, request/actor provenance, controller exclusivity, the external-effect fence, ambiguous-effect handling, bounded concurrency and recovery, and state genesis/divergence. Anything that depends on a second host is marked as such and not claimed.
  3. The design states which existing code it extends (for example the maintainer-intake admission and the nominated runner) and which behaviors it must not change.
  4. The readiness proposal lists the evidence needed to accept INTAKE-01 and HOST-02, keeps HOST-01 deferred, and states that plan review alone authorizes neither Gate A nor Gate B.
**Plans**: 3/3 plans executed

Plans:
- [x] 07-01-PLAN.md — Ground the design in the existing code: cited inventory of existing, operator-manual and gap behaviors for INTAKE-01 and HOST-02
- [x] 07-02-PLAN.md — Decision record (DR-01 to DR-13) and Spec Kit specification in specs/003-durable-intake-controller-safety/
- [x] 07-03-PLAN.md — Sequenced Spec Kit tasks, Phase 7 readiness proposal, and cross-document audit

**Artifacts**: Reviewable Spec Kit specification/tasks and a Phase 7 readiness proposal; no product-code changes or live actions.

### Phase 8: Offline Intake and Controller-Safety Slice
**Goal**: A maintainer nomination and the controller's claim and recovery behavior are proven offline against fixtures, so the local slice of INTAKE-01 and HOST-02 can be accepted on offline evidence for the local controller, within stated limits. The complete requirements stay unmet: the cross-host and live-only parts are not provable offline.
**Depends on**: Phase 7
**Execution gate (A)**: Offline only. Requires explicit maintainer approval for local implementation and offline tests after plan review. Gate A permits no model call, sandbox write, GitHub change, Actions run, or merge.
**Requirements**: INTAKE-01, HOST-02
**Success Criteria** (what must be TRUE) *(provisional; Phase 7 may refine)*:
  1. Duplicate or concurrent nominations do not create duplicate jobs; an edited nomination is invalidated; labels never grant authority; uncertain permission fails closed.
  2. A competing controller defers without dispatching model work or changing job, PR, check, or merge state; an ambiguous effect is never blindly replayed.
  3. Stale revisions, late writes, and divergence are quarantined or refused, and a failed job does not stop unrelated jobs.
  4. The existing offline suite (661 tests) and v0.1/v0.2 behavior still pass; local fakes are reported as offline evidence and not as proof of GitHub or Actions guarantees.
**Plans**: 8/8 plans executed under Gate A (2026-12-28), plus remediation rounds A, B and C; verification not run — executed with open items (08-OPEN-ITEMS.md, 19 items)

Plans:
- [x] 08-01-PLAN.md — Baseline, then tracer (nomination through durable record, dedup, provenance re-fetch, the real publish and holds path with fixtures only), the durable-record, tombstone and audit contract (T301), and structural guards (wave 1)
- [x] 08-02-PLAN.md — Provenance and eligibility matrix, active-nomination invalidation and the atomic authority transition (T302; wave 2)
- [x] 08-03-PLAN.md — Shared per-effect checkpoint with call-site coverage guard (T303; wave 3)
- [x] 08-04-PLAN.md — Target-wide controller claim, concurrency bound, failure scope and shared pause (T304; wave 4)
- [x] 08-05-PLAN.md — Fence contract, ambiguous-effect handling, unique attempt identities and quarantine (T305; wave 5)
- [x] 08-06-PLAN.md — Explicit sole state genesis, loss detection and local divergence pause (T306; wave 6)
- [x] 08-07-PLAN.md — Recovery gating and resume contract against a fake executor, recovery-attempt bound, retry budget as an unwired standalone API (T307, T308; wave 7)
- [x] 08-08-PLAN.md — Wake-up-only bounded queue pass with resume bypass, per-scenario report and exact-count full-suite regression (T309, T310; wave 8)

**UI hint**: yes

### Phase 08.1: Nomination Lifecycle and Controller-Safety Gap Closure (INSERTED)

**Goal**: A nomination-bound job has a local lifecycle for its reachable terminal states (a terminal state starts retention, a fresh authorized nomination can then start a new job unless a known blocking case applies (O-20, O-22), and an interrupted admission is reconciled), and the remaining small gaps in the shared pause, claim binding, attempt accounting and call-site guard are closed, all shown offline against fakes. This is gap closure of the local slice; it accepts no requirement.
**Depends on**: Phase 8
**Requirements**: INTAKE-01, HOST-02 (traceability only; both stay unmet)
**Execution gate (A)**: A NEW explicit maintainer Gate A after plan review. The Phase 8 Gate A covered only plans 08-01 to 08-08 and does not carry over. It permits local code under `factory/` and `tests/` and offline tests only: no model call, GitHub write, Actions run, live runner, merge, network access or push.
**Source of scope**: `.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md`, items O-01, O-02, O-07, O-09, O-14, O-15, O-16, O-18.
**Success Criteria** (what must be TRUE):
  1. After a nomination-bound job is terminal, a fresh authorized nomination for the same issue creates a second job, unless an earlier refusal between the nomination record write and publication left a blocking record (O-20, not fixed). An admitted job can become terminal only as merged by the factory or cancelled before work starts; a started job that fails, or whose PR a person merges on GitHub, keeps blocking the issue (O-22, not fixed). Legacy creation, an active job and a terminal job without a nomination marker still block (the last is the proposed default MD-1).
  2. A durably saved terminal job starts retention for every nomination record of that job, never earlier; a missed start is recovered at a later admission; after the record is pruned, later ledger writes for that job fail closed (O-21).
  3. Intake recovery settles the interrupted nomination record; jobs without the nomination marker behave as before, with legacy test files byte-identical to commit `0c96594`.
  4. A shared pause recorded before an admission write or during a resume write stops it, within the stated check-then-write limit; fence reconciliation and attempt-identity use refuse a claim for another root or target; counted blocked polls never pass the attempt limit.
  5. The call-site guard reports a swallowed checkpoint refusal and an unreachable confirmation, and accepts a repeated identical condition.
  6. The full offline suite passes with the exact expected test count and no skips.
**Out of scope (stay open)**: O-03, O-04, O-05, O-06, O-08, O-10, O-11, O-12, O-13, O-17 (CI evidence recorded only), O-19, and O-20, O-21, O-22 (found during 8.1 planning); Phase 9; Gate B; HOST-01; any cross-host claim.
**Maintainer decisions (accepted with Gate A, 2026-12-29)**: MD-1 a legacy terminal job still blocks (IGNORED_DUPLICATE); MD-2 add the recovery-gate pause recheck; MD-3 recheck only for O-14; MD-4 leave the refusal window open as O-20.
**Plans**: 3 plans, strictly ordered, all executed

Plans:
**Wave 1**
- [x] 08.1-01-PLAN.md — Nomination job lifecycle: terminal retention, fresh same-issue nomination, intake reconciliation (O-01, O-02, O-09)

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 08.1-02-PLAN.md — Shared pause at the write, claim binding in the fence, attempt cap (O-14, O-15, O-16, O-18)

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 08.1-03-PLAN.md — Call-site guard shapes and the close-out record (O-07)

### Phase 08.2: Operator-Run Nomination Path and Dashboard View (INSERTED)

**Goal**: An operator runs one command for one issue: the `/factory run` comment is read with `gh` (read-only GET), validated with the existing provenance and eligibility code, and bound into the operator's draft grant, whose computed pins the same command fills; the operator writes the receipt; the existing init, preflight and separately approved create action admit the job into the EXISTING runner flow, the comment and eligibility are re-checked before each effectful action, and the dashboard shows who nominated, which comment, whether the job record matches the admission record, and "pause protection: unavailable". Operator-run, single host, shown offline against fakes.
**Requirements**: INTAKE-01 (traceability only; stays unmet). HOST-02 is not addressed and stays unmet.
**Depends on**: Phase 08.1
**Execution gate (A)**: A NEW explicit maintainer Gate A after plan review. Earlier Gate A approvals do not carry over. It permits local code under `factory/` and `tests/`, offline tests, and the planning documents listed in the plans' files: no model call, GitHub write, Actions run, live runner, merge, network access or push.
**Execution gate (B)**: Any live run needs a separate exact Gate B. This phase grants none.
**Success Criteria** (what must be TRUE):
  1. Against a fake `gh`, one command binds the validated comment into a draft grant and fills its pins; the unpatched init, drive and resume commands admit a job carrying that provenance and no Phase 8 `nomination` marker; grant, operator-written receipt, preflight and per-action approvals stay required.
  2. A rendered dashboard shows the nominator's numeric id and observed login, the comment link, agreement with the admission record as of the snapshot (never "verified") and "pause protection: unavailable"; the read path writes nothing.
  3. Before each effectful action the comment, permission and allowlist are re-checked; a failed or unavailable check does not dispatch the transition and cannot be replayed. Read-only recording of work already done, including verification of a confirmed merge, is not blocked by the re-check. A binding removed or altered after init refuses.
  4. Runs with no nomination block or reference behave as before, legacy test files stay byte-identical to commit `0c96594`, and the full suite passes with the exact expected count and no skips.
**Not used and left open**: the Phase 8 store, controller claim, genesis, effect checkpoint, fence, queue and recovery gate; O-24 and every other open item. No permission-checked-per-effect claim.
**Approved defaults**: acceptance fields written by the operator into `intake_acceptance`, reference tied to the comment id; allowlist of numeric GitHub user ids in an owner-only file outside the repository, read at every check.
**Limits**: the re-check is per action, not per remote effect, with a check-then-act window; it was added by the planning orchestrator; the revised plans were not re-reviewed and the code review was shallow (08.2-REVIEW.md). A failed check, including a transient outage, blocks the run for good (future item: a separately designed retryable refusal). A total `gh` outage still stops final verification. A grant written with neither the nomination block nor the reference is an ordinary run by definition. Offline stage tests substitute real role, publish and merge.
**Live limit**: completing this phase does not make a live run possible by itself. Gate B also needs a Copilot environment with no configured hooks (the only hooks exception is limited to issue 31 and is not changed), a runner checkout with these files, a sandbox issue and declared live limits.
**Plans**: 2 plans, strictly ordered

Plans:
**Wave 1**
- [x] 08.2-01-PLAN.md — Tracer: comment to admitted job to dashboard against a fake gh, then fail-closed binding cases

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 08.2-02-PLAN.md — Re-check of effectful actions, post-merge, tamper and pin cases, dashboard read path, runbook and open-items record

**UI hint**: yes

### Phase 9: Optional Controlled Live Proof
**Goal**: If separately authorized, one live scenario exercises the reduced operator-run nomination path built by Phase 08.2 (one comment bound into a grant, admission, per-action re-check, dashboard view; no controller claim or pause protection) on the real target; otherwise the result is recorded accurately as not run.
**Depends on**: Phase 08.2
**Execution gate (B)**: Separate exact approval defining the target, identities, models, permissions, usage bound, triggers, and permitted effects. Phase 8 or earlier grants do not carry over.
**Requirements**: None — live evidence supplements the Phase 8 acceptance and does not replace it.
**Success Criteria** (what must be TRUE):
  1. Every live scenario reports PASS, FAIL, SKIP, or UNKNOWN; skipped or ambiguous outcomes are never reported as passes.
  2. Without a Gate B, or with any unmet prerequisite, the scenario is recorded BLOCKED, SKIP, or UNKNOWN.
  3. No hosted parity (HOST-01) or cross-host guarantee is claimed.
  4. No scenario expects behavior that the live path does not have: webhook or scheduled delivery, delivery authentication, queued processing, controller claim, pause, resume or recovery protection, per-effect permission checks, or cross-host behavior.
**Plans**: 0/0 — not yet planned

## v0.4 — Single-Host Intake and Controller Safety (Phase Details)

**Boundaries (every v0.4 phase):**
- Design and planning only now. Implementation needs an explicit maintainer Gate A after plan review; earlier Gate A grants do not carry over.
- Any model call, sandbox write or live GitHub validation needs a separate exact Gate B.
- One machine and account only. The rest of HOST-02 (cross-host and Actions-host) and HOST-01 stay deferred and unmet. No production-readiness claim.

**Proof obligations (every v0.4 phase):**
- Offline evidence against fakes, reported PASS, FAIL, SKIP or UNKNOWN. Fakes do not prove GitHub behaviour.
- Existing test files are never edited or weakened. A plan that cannot meet a requirement without doing so stops and asks the maintainer. Moving code to a file that an existing structural test does not scan is not an accepted way around it.
- One independent review per phase. "Executed" is not "verified".
- Lock semantics are verified on macOS before any claim is relied on (O-17).

**Ordering rule:** state location and known safety defects first (Phase 10), then refusal-only controller safety (Phase 11), then intake (Phase 12). Phases 11 and 12 each switch their new behaviour on for all affected commands together, in their last plan; no partly connected path is left runnable.

**Existing tests that may conflict** (read 2026-12-30, not run; settle with the maintainer before the affected phase is planned). Each forbids or assumes particular wiring, not every possible design; keep them unless the maintainer approves a change:
- `tests/test_state_genesis.py` forbids any caller of `create_genesis` in `factory/bin` modules and `job`; HOST-06 needs an explicit operator action that creates state (Phase 10).
- `tests/test_retry_budget.py` requires `_retry_budget` to have no consumer; HOST-05 needs a retry limit that survives restart (Phase 11).
- HOST-03, HOST-04 and HOST-06 change ordinary runs. Existing tests run ordinary creation in temporary checkouts with no safety state, and require the effect checkpoint to do nothing for unmarked jobs (Phase 11).
- `tests/test_recovery_gate.py` expects takeover to succeed once the old process is gone. "Takeover disabled" can only mean not enabled on the live path, not removed from the module (Phases 10 and 11).
- `tests/test_nomination_tracer.py` expects a nomination against a finished job without the marker to be ignored (MD-1, accepted 2026-12-29). Jobs made by today's live path have no marker, so settle whether INTAKE-04 and OPER-02 cover them (Phase 12).
- `tests/test_nomination_imports.py` lets only `job` and `_nominated_runner` import Phase 8 modules among the files it scans, and requires every module with a Phase 8 style name to be ranked in a test support file (Phases 11 and 12).
- Added 2026-12-30: `tests/test_nomination_run.py` admits a job in a fresh HOME with no setup step and pins the replay ledger path, so never self-initializing state (HOST-06) conflicts with it (Phase 10). The maintainer allowed the Phase 10 plan to narrow the genesis-caller test and add the setup step here, with no assertion changes; see `phases/10-durable-safety-state-and-known-defects/10-CONTEXT.md`.

### Phase 10: Durable Safety State and Known Defects
**Goal**: The maintainer can rely on safety state that lives outside every checkout and is never silently lost or started afresh, and the known safety defects are closed before any Phase 8 module is connected.
**Depends on**: Phase 9
**Requirements**: HOST-06
**Open items**: O-04, O-05, O-06, O-12, O-19, O-23, O-24, O-25 (O-17 as a proof obligation)
**Success Criteria** (what must be TRUE):
  1. Safety state is created only by an explicit operator action and lives outside every checkout, with a separate durable record that it exists. Cleaning, deleting or replacing a checkout, or using a second one, leaves it intact, and comments already recorded in the replay ledger stay refused (O-12).
  2. When the state or its existence record is lost or unreadable, or a failure cannot be recorded, every operation that uses it stops with a reason and nothing recreates it. Absent state never initializes itself: a partial initialization, or the loss of state and existence record together, also stops until an explicit, logged operator action. This covers the replay ledger, which today is recreated silently when missing, and the loss of an authority record with its marker or of a counter file (O-04, O-06, O-19).
  3. A shared-failure report that cannot be written, an unconfirmed terminal job state or an unexpected store error never lets recovery dispatch or frees a capacity slot (O-23, O-24, O-25).
  4. Takeover stays disabled, or a new claim holder can only read back and reconcile until a separate upgrade, and a failed step does not leave the claim held (O-05).
  5. A recorded, repeatable check on macOS and on the chosen state filesystem shows the lock behaviour the claim depends on, and no command has gained a new way to act on the target (O-17).
**Notes**: HOST-06 is mapped here, but "the factory stays stopped" covers every command only once Phase 11 connects it; HOST-06 is not accepted before that is shown. The design must settle how total loss is told apart from a first installation, and the recovery procedure; if it cannot be, that limit is stated before HOST-06 is accepted. The final replay-ledger code was not independently re-reviewed (`quick/20261230-nomination-replay-ledger/SUMMARY.md`), so this phase's review includes it.
**Plans**: 4/4 plans complete (Gate A granted 2026-12-30)

Plans:
**Wave 1**
- [x] 10-01-PLAN.md — Safety state under HOME: explicit setup and reset, ledger never creates itself, re-check honors the cutoff (O-12)

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 10-02-PLAN.md — Phase 8 module defects: witness and genesis guards, report barrier, releasing takeover entry (O-04, O-05, O-06, O-19, O-24)
- [x] 10-03-PLAN.md — Capacity and intake recovery fail closed; operator documentation (O-23, O-25)

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 10-04-PLAN.md — Lock semantics check and phase gates (O-17)

### Phase 11: Single-Host Controller Safety and Operator Exits
**Goal**: Only one controller at a time acts on a target on this machine and account, an interruption never leads to a blind replay, and the operator has a logged way out of every pause or stuck job.
**Depends on**: Phase 10
**Requirements**: HOST-03, HOST-04, HOST-05, OPER-01, OPER-02
**Open items**: O-03, O-22
**Success Criteria** (what must be TRUE):
  1. While one controller acts on a target, a second one from any checkout, on an ordinary or a nominated run, defers without launching a model or changing job, pull-request, check or merge state; with safety state lost or unreadable, every acting command stops.
  2. Concurrency is bounded and defaults to one; a job-local failure leaves other jobs able to run, and a shared-state or repository-safety failure pauses all affected jobs.
  3. After a crash, restart or replacement nothing takes over until the previous process is ruled out, however long it has been; each in-flight effect is confirmed by read-back or stays UNKNOWN, late results are quarantined, nothing is replayed blindly, and the retry limit for confirmed pre-dispatch failures survives restart.
  4. The operator can clear a pause, including one covering several jobs, by a logged action that is refused while any of those jobs has an unconfirmed effect (O-03).
  5. The operator can abandon a failed, hand-merged, interrupted or stuck-UNKNOWN job by a logged action, which frees its slot and its hold on the issue and retires its job and branch identities; a late result from the old job cannot advance any other job, though it may still land on the old branch or pull request (accepted under P-03) (O-22).
**Notes**: OPER-02 is mapped here, but its "nominate again" part needs the connected intake and is shown in Phase 12; OPER-02 is not accepted before that. Before planning, settle what "a controller" is when work is a series of short-lived commands, and how HOST-04 and HOST-05 apply to ordinary (unmarked) runs. The claim must not sit behind `git_guard_active()`, which ordinary launches do not set. Takeover may be enabled only if O-05 closed in Phase 10. Every module connected here is pinned as it is connected (O-11; SAFE-02 is accepted in Phase 12), and the claim binding left open by O-16 is passed. Durable nomination intake is not connected in this phase; the reduced operator-run path keeps its current checks.
**Plans**: 9/9 plans executed (planned 2026-12-30; revised twice after plan review; Gate A granted 2026-12-30; executed offline 2026-12-31, not verified)

Plans:
**Wave 1**
- [x] 11-01-PLAN.md — Controller session core: claim, command lock, composite check, runner lease (not yet connected)

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 11-02-PLAN.md — Session commands: claim, check, release, approved takeover, checkout rules (not yet connected)

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 11-03-PLAN.md — Abandon, approved replacement, clear, retired records (not yet connected)

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 11-04-PLAN.md — Write intents and read-back, takeover builder check, retry limit (not yet connected)

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 11-05-PLAN.md — Nested factory commands, stripped role environments, pins (nothing enforced)

**Wave 6** *(blocked on Wave 5 completion)*
- [x] 11-06-PLAN.md — Test setup helper, real-HOME guard, exact-text test-edit gate, lock record (nothing enforced)

**Wave 7** *(blocked on Wave 6 completion)*
- [x] 11-07-PLAN.md — Remaining approved setup-only test steps (nothing enforced)

**Wave 8** *(blocked on Wave 7 completion)*
- [x] 11-08-PLAN.md — Switch on every affected command together, operator instructions, full suite

**Wave 9** *(blocked on Wave 8 completion)*
- [x] 11-09-PLAN.md — README limits, open-item records, independent review

### Phase 12: Connected Nomination Intake and Enforcement
**Goal**: A maintainer's `/factory run` comment enters one durable, deduplicated intake on the path that runs, is re-checked before every protected effect, and cannot be bypassed by another command or a changed module.
**Depends on**: Phase 11
**Requirements**: INTAKE-02, INTAKE-03, INTAKE-04, INTAKE-05, INTAKE-06, INTAKE-07, DASH-04, SAFE-01, SAFE-02
**Open items**: O-08, O-11, O-13
**Success Criteria** (what must be TRUE):
  1. Only a new, unedited comment that still matches when re-read, from an allowlisted author with current write, maintain or admin permission, admits a job that records the requester and comment; uncertainty refuses and labels grant nothing. An issue has at most one active or queued job from any checkout, a used comment never admits again, and a new comment can nominate the issue again after its job ends or is abandoned, under new job and branch identities.
  2. A nomination with no free slot is queued, then re-validated and admitted oldest first, is never overtaken by a later one, and does not expire only because it waited (O-08).
  3. Comment and eligibility are re-checked before model launch, push, pull-request creation, ready, merge and check or status publication; on loss or uncertainty nothing more is sent and the job pauses, resuming only from a fresh eligible comment after every in-flight outcome is confirmed, with no second job or slot. Effects inside a model role's process are checked only before and after and stay UNKNOWN (O-13).
  4. The dashboard shows each nominated job as running, queued, paused with its reason, or UNKNOWN.
  5. Every command that can act on the target is listed and each applies these checks or refuses; a run records the exact version of every enforcing module and refuses if one changed (O-11).
     (2027-01-02: "command" and "these checks" are as defined in `REQUIREMENTS.md`, "v0.4 SAFE-01 Clarification".)
**Notes**: Before planning, settle how queued admission fits the operator's grant and receipt steps, where the production acceptance record comes from (Phase 8 had a fixture-only one, P8-D1), and how the store's admission window applies to an operator-run command. "Paused with its reason" likely needs O-10 (not in the carried list): the authority records one generic reason today. The allowlist is a maintainer-owned file of numeric GitHub user IDs outside the repository (P-08).
**Plans**: 12/12 plans executed offline 2027-01-01, not verified (verification `gaps_found`; plan history in `12-PLAN-REVIEW.md`, code review in `12-REVIEW.md`; O-10 added by D-09)

Plans:
**Wave 1**
- [x] 12-01-PLAN.md — Activated temporary-HOME tracer: one comment to a queued record (inert; Gate A disclosures)

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 12-02-PLAN.md — Per-job approval to marked job, interrupted and two-checkout admission

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 12-03-PLAN.md — Intake rules: cutoffs, queue order, form rejection, reopening, abandon

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 12-04-PLAN.md — Marked launch check and fixed pause reasons

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 12-05-PLAN.md — Pause before any later action: outstanding effects and changed code

**Wave 6** *(blocked on Wave 5 completion)*
- [x] 12-06-PLAN.md — Build to draft PR: no builder shell, factory checks with a bound

**Wave 7** *(blocked on Wave 6 completion)*
- [x] 12-07-PLAN.md — Merge approvals and hold state

**Wave 8** *(blocked on Wave 7 completion)*
- [x] 12-08-PLAN.md — Resume from a fresh comment without replay

**Wave 9** *(blocked on Wave 8 completion)*
- [x] 12-09-PLAN.md — Status file and dashboard

**Wave 10** *(blocked on Wave 9 completion)*
- [x] 12-10-PLAN.md — Refusals on every other command and script

**Wave 11** *(blocked on Wave 10 completion)*
- [x] 12-11-PLAN.md — The activation command, inventory, operator instructions and limits

**Wave 12** *(blocked on Wave 11 completion)*
- [x] 12-12-PLAN.md — Full suite, CI limit, independent review, open-item records

**UI hint**: yes

### Phase 13: Conditional Live Proof
**Goal**: If separately authorized, live evidence shows what fakes cannot for the connected path; otherwise it is recorded accurately as not run.
**Depends on**: Phase 12
**Execution gate (B)**: Separate exact approval of target, identities, models, permissions, usage bound, triggers and permitted effects. No earlier grant carries over.
**Requirements**: None — live evidence supports acceptance of INTAKE-01; it maps none of the 15 v0.4 requirements.
**Success Criteria** (what must be TRUE):
  1. Every live scenario reports PASS, FAIL, SKIP or UNKNOWN; skipped or ambiguous outcomes are never reported as passes.
  2. Without a Gate B, or with a prerequisite unmet, the scenario is recorded BLOCKED, SKIP or UNKNOWN, the parts needing live evidence close as UNKNOWN, and INTAKE-01 is not accepted.
  3. No cross-host, hosted-parity (HOST-01) or production-readiness guarantee is claimed.
**Plans**: TBD

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3 → 4 → 5 → 6. Phases 1–3 are completed v0.1 history. Phase 4 is design/readiness only. Phase 5 required explicit Gate A after plan review and was offline-only. Phase 6 requires explicit Gate A after local-first plan review and is offline-only; any later live proof requires a separate exact Gate B and fresh readiness. HOST-01/HOST-02 guarantees remain deferred and unmet. Phase 6 may not replay ambiguous effects or infer takeover from timeout, lease age, heartbeat loss, or state-ref CAS alone.

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Planning & Validation Readiness | 1/1 | Planning and authorization gates documented and accepted | 2026-12-21 |
| 2. Single-Issue Pipeline & Dashboard | 1/1 | Pipeline and dashboard verified for the scoped one-issue CLI flow | 2026-12-22 |
| 3. Automated End-to-End Validation | 3/3 | Scoped bounded live proof and both rendered checkpoints verified | 2026-12-22 |
| 4. Design & Readiness | 4/4 | Verified complete (10/10 must-haves); HOST-01/HOST-02 remain blocked pending evidence | 2026-12-23 |
| 5. Offline Fixture Slice | 2/2 | Offline verification passed (6/6); UAT accepted (6/6). Legacy regression remains UNKNOWN/unrun and deferred to Phase 06; no live acceptance. | 2026-12-23 |
| 6. Optional Controlled Live Proof | 2/2 | Passed (qualified) 2026-12-28: one operator-nominated live attempt (issue 31, same-Mac runner, hooks intact) completed PASS and was independently re-reviewed; verification `passed` (5/5, truth 3 qualified). HOST-01, HOST-02 and INTAKE-01 remain unaccepted | 2026-12-28 |
| 7. Design & Readiness (v0.3) | 3/3 | Complete: design documents written and independently reviewed; P-01 to P-07 accepted by the maintainer, P-08 open; no product code, no gate granted | 2026-12-28 |
| 8. Offline Intake and Controller-Safety Slice (v0.3) | 8/8 | Executed with open items 2026-12-28 (not verified): 809 tests OK (661 baseline + 148 Phase 8), legacy tests byte-identical, two independent reviews returned REVISE, 19 open items in 08-OPEN-ITEMS.md; INTAKE-01 and HOST-02 remain unmet; Gate A used, Gate B not granted | - |
| 08.1. Nomination Lifecycle and Controller-Safety Gap Closure (v0.3) | 3/3 | Executed, not verified (2026-12-29, offline against fakes): 827 tests OK; see the "Phase 08.1 status" section of 08-OPEN-ITEMS.md; INTAKE-01 and HOST-02 remain unmet; Gate A used, Gate B not granted | - |
| 08.2. Operator-Run Nomination Path and Dashboard View (v0.3) | 2/2 | Executed, not verified (reduced slice, 2026-12-29, offline against fakes): 854 tests OK, legacy tests byte-identical; code review shallow (08.2-REVIEW.md); runbook not executed live; INTAKE-01 and HOST-02 remain unmet; Gate A used, Gate B not granted | - |
| 9. Optional Controlled Live Proof (v0.3) | 0/0 | Run 2026-12-29 (09-RUN.md): attempt 1 BLOCKED by an operator setup error; attempt 2 COMPLETE, PASS for the reduced operator-run path. Refusal cases not exercised live; INTAKE-01 and HOST-02 remain unmet | 2026-12-29 |
| 10. Durable Safety State and Known Defects (v0.4) | 4/4 | Complete offline (verification passed, one override): 942 tests OK; Gate A used, no Gate B; HOST-06 not accepted until Phase 11 | 2026-12-30 |
| 11. Single-Host Controller Safety and Operator Exits (v0.4) | 9/9 | Executed offline, not verified (2026-12-31): 1183 tests OK; verification returned gaps_found, three limits then accepted and the queued-merge gap fixed without re-verification; Gate A used, no Gate B; no requirement accepted | - |
| 12. Connected Nomination Intake and Enforcement (v0.4) | 12/12 | Executed offline, not verified (2027-01-01): 1531 tests OK; verification returned gaps_found, SAFE-01 open; Gate A used, no Gate B; nothing activated | - |
| 13. Conditional Live Proof (v0.4) | 0/TBD | Not started; needs a separate Gate B | - |

**v0.4 execution order (2026-12-30):** 10 → 11 → 12 → 13. Phases 10–12 each need plan review and an explicit Gate A before implementation; Phase 13 needs a separate Gate B.
