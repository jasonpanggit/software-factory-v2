# Phase 7 — Durable Intake and Controller Safety Readiness

Documentation-only readiness proposal for v0.3 (INTAKE-01 and HOST-02 for one configured GitHub.com target). Phase 7 review grants neither implementation (Gate A) nor live (Gate B) authority: approval or review of the Phase 7 plans is neither Gate A nor Gate B, and each needs its own separate explicit maintainer decision. Phase 04 and Phase 06 evidence and grants are historical and do not carry over. No second-host claim is made. Nothing in this proposal is evidence: every row below is NOT YET PRODUCED, and recommendations in `07-DECISIONS.md` are proposals for review, not authorization.

The rows name the acceptance criteria in `specs/003-durable-intake-controller-safety/spec.md` (AC-301 to AC-315) and the tasks in `specs/003-durable-intake-controller-safety/tasks.md` (T301 to T312) that would produce them.

## Phase 8 Offline Acceptance Evidence

If a separate Gate A is granted, a reviewer could accept INTAKE-01 and HOST-02 for the local controller in Phase 8 only on this offline evidence. Local fakes and fixtures are offline evidence and not proof of GitHub or Actions guarantees, and no row here covers a second host.

| ID | Evidence item | Authoritative artifact or observation required | Requirement / AC / task | Condition |
|---|---|---|---|---|
| E-01 | Nomination provenance and rejection | A recorded PASS for the nomination provenance, missing provenance and pull-request comment scenarios: only a created comment with the exact `/factory run` body and an attributable actor is admitted, the record holds the stable identifiers, exact body, creation event and eligibility snapshot, and a payload missing the actor, comment id or creation event type creates no job | INTAKE-01, AC-301, T302 | NOT YET PRODUCED |
| E-02 | Durable deduplication | A recorded PASS for redelivery, concurrent delivery, duplicate-during-active-job, staged-but-unpublished-window and fresh-nomination-after-terminal-completion scenarios, showing zero additional job records for a duplicate and a new job only for a fresh eligible comment | INTAKE-01, AC-302, T301 | NOT YET PRODUCED |
| E-03 | Edit, deletion, reaction and label handling | A recorded PASS for the edited-request, deleted-request and reaction-and-label scenarios: a changed body or edit marker, a missing original or an unavailable re-fetch blocks start and resume with no protected effect dispatched, and reactions and labels confer no authority while the v0.1 label queue is unchanged | INTAKE-01, AC-303, T302 | NOT YET PRODUCED |
| E-04 | Bounded local audit rejection and permission denial | A recorded PASS for the permission denial and permission uncertainty scenarios: an ineligible role, a missing allowlist entry or an unavailable, ambiguous or malformed permission read yields only a bounded local audit record of sanitized fixed-category facts and no issue comment | INTAKE-01, AC-301, AC-304, T301, T302 | NOT YET PRODUCED |
| E-05 | Per-effect permission re-check (DR-04) | A recorded PASS for the unbound effect permission and pause-on-permission-loss scenarios: an effect with no bound permission evidence stays blocked, and loss between two effects pauses the second, reconciles the first and dispatches no replacement | INTAKE-01, AC-305, T303 | NOT YET PRODUCED |
| E-06 | Fresh authorized resume and UNKNOWN outcome | A recorded PASS for the fresh-authorized-resume, restored-permission-alone and UNKNOWN-outcome scenarios: a distinct newly created eligible nomination resumes the same paused job only after every in-flight outcome is confirmed and creates no second job; restored permission or reuse of the original request does not resume it; an unconfirmed effect stays paused with UNKNOWN | INTAKE-01, HOST-02, AC-305, AC-310, T303, T307 | NOT YET PRODUCED |
| E-07 | Local controller exclusivity | A recorded PASS for the controller contention scenario: a fake competing controller on the same host defers with zero model dispatch and zero job, PR, check and merge mutation, and a missing or unreadable ownership record fails closed | HOST-02, AC-306, T304 | NOT YET PRODUCED |
| E-08 | Bounded concurrency and failure isolation (DR-08) | A recorded PASS for the concurrency bound, job-failure isolation and shared-authority pause scenarios: an admission at the declared limit is refused before an intent is written with default one, a job-local failure leaves an unrelated job eligible, and a shared-authority or repository-safety signal pauses the affected jobs, which resume only under the recovery gate | HOST-02, AC-309, T304 | NOT YET PRODUCED |
| E-09 | Effect-fence contract | A recorded PASS for the stale-revisions, CAS-only handoff refusal, timeout-and-heartbeat takeover refusal and fence-contract scenarios: a revision change, timeout, lease age or missing heartbeat grants no authority, and a fake fence reporting the old path not excluded blocks transfer | HOST-02, AC-307, T305 | NOT YET PRODUCED |
| E-10 | Ambiguous-effect handling | A recorded PASS for the UNKNOWN-outcome and ambiguous-effect-replay-refusal scenarios: no blind replay or cancellation on restart or timeout, UNKNOWN stays UNKNOWN until authoritative reconciliation, and the existing uncertain-action and interrupted-merge behavior is preserved | INTAKE-01, HOST-02, AC-308, T305 | NOT YET PRODUCED |
| E-11 | Unique attempt identities and late-write quarantine | A recorded PASS for the unique-attempt-identities and late-write-quarantine scenarios: separate attempts have distinct stable identities, a spent identity is refused, reconciliation starts no new attempt, and a late or spent-identity result is quarantined and cannot advance authoritative state | HOST-02, AC-313, T305 | NOT YET PRODUCED |
| E-12 | State genesis and local divergence | A recorded PASS for the state-genesis, genesis-loss and state-divergence scenarios: one genesis record, a second or competing one refused, a lost or corrupted record not recreated silently, and mismatched local records pause rather than being selected or overwritten | HOST-02, AC-312, T306 | NOT YET PRODUCED |
| E-13 | Recovery gating (DR-11) | A recorded PASS showing a paused or interrupted job does not continue while any in-flight outcome is UNKNOWN, that a fake reporting the old path not fenced keeps recovery BLOCKED, and that no code path takes over automatically | HOST-02, AC-310, T307 | NOT YET PRODUCED |
| E-14 | Bounded retries (DR-12) | A recorded PASS for the bounded-retry and retry-count-across-restart scenarios: a confirmed pre-dispatch failure is retried up to the declared limit and then refused, an ambiguous effect is never retried, and a restart does not reset the count | INTAKE-01, HOST-02, AC-311, T308 | NOT YET PRODUCED |
| E-15 | Wake-up-only reconciliation (DR-13) | A recorded PASS for the wake-up-only reconciliation and wake-up-for-invalid-nomination scenarios: a wake-up without a controller claim dispatches nothing, a duplicated wake-up is a no-op, a lost one is picked up by a later pass that stops at the declared bound, and an edited, deleted or ineligible nomination grants nothing | INTAKE-01, HOST-02, AC-314, T309 | NOT YET PRODUCED |
| E-16 | Per-scenario report | One report with a separate PASS, FAIL, SKIP or UNKNOWN for every scenario in the specification's Offline Fixture Scenarios table; any scenario not executed is recorded as SKIP or UNKNOWN and never as PASS | INTAKE-01, HOST-02, AC-315, T310 | NOT YET PRODUCED |
| E-17 | Existing offline suite as regression | The existing offline suite and v0.1 and v0.2 behavior pass with the new path inactive, with the count taken from the test runner's own summary line at Phase 8 time. The maintainer-reported repository CI rerun on master printed "Ran 661 tests" and Phase 06 verification also records 661 passing; Phase 7 did not re-measure it, and the figure is not a static count of test definitions | INTAKE-01, HOST-02, AC-315, T310 | NOT YET PRODUCED |
| E-18 | Fixture-versus-live reporting rule | The Phase 8 report states that local fakes are offline evidence and not proof of GitHub or Actions guarantees, lists every item that stays UNKNOWN, and makes no claim from fixtures about a second host | INTAKE-01, HOST-02, AC-315, T310 | NOT YET PRODUCED |
| E-19 | Declared limits exercised at and beyond the boundary | The Phase 8 plan declares the fixture clock, identifier format and finite limits for concurrency (DR-08), recovery attempts (DR-11), retries (DR-12), nomination retention and the wake-up bound (DR-13), and tests exercise each limit at and beyond the boundary | INTAKE-01, HOST-02, AC-302, AC-304, AC-309, AC-311, AC-314, T301, T304, T308, T309 | NOT YET PRODUCED |

## Remains UNKNOWN or Not Provable Offline

Nothing below can be settled by offline fixtures. Each item stays UNKNOWN in Phase 8 and is not claimed. Anything needing a second host is NOT PROVABLE FROM OFFLINE FIXTURES and is not a Phase 8 deliverable.

| ID | Item | Why it stays UNKNOWN or unprovable | What would settle it |
|---|---|---|---|
| U-01 | Cross-host controller exclusivity (AC-306, DR-05) | NOT PROVABLE FROM OFFLINE FIXTURES: two real hosts cannot be exercised by a fake competitor on one host; no mechanism is selected | A second host, a shared ownership source both hosts update atomically and a separately authorized proof; not planned in v0.3 |
| U-02 | External-effect fence across hosts (AC-307, DR-06 UNRESOLVED) | NOT PROVABLE FROM OFFLINE FIXTURES: excluding escaped and delayed effects needs a second host and an external system; only the non-fence statements are settled by D-07 | A qualified mechanism and proof on two hosts; maintainer decision on DR-06 |
| U-03 | Cross-host recovery (AC-310, DR-11) | NOT PROVABLE FROM OFFLINE FIXTURES: fencing a previous dispatch path and preventing delayed effects after a real transfer needs a second host; recovery across hosts stays BLOCKED | The same second-host evidence as U-02 |
| U-04 | Divergence and genesis between hosts (AC-312, DR-09) | NOT PROVABLE FROM OFFLINE FIXTURES: local files cannot show agreement between two hosts; no shared canonical source is selected | A selected shared canonical source and a two-host proof |
| U-05 | Late write across a real transfer (AC-313, DR-10) | NOT PROVABLE FROM OFFLINE FIXTURES: quarantine shows local isolation only | A second host and a delayed write from a real previous host |
| U-06 | Live permission-query identity and the permission check-to-effect race (AC-301, AC-305, DR-04) | Fakes cannot show which GitHub identity can read the permission or how a permission change races an effect; uncertainty denies in the fixtures | A Gate B live scenario with an exact identity and permitted effects, if ever authorized |
| U-07 | GitHub event delivery and edit behavior (AC-302, AC-303, AC-314; DR-01, DR-02, DR-03, DR-13) | Fakes cannot show how GitHub redelivers, duplicates or loses events, whether comment identifiers are stable or whether an edit marker is reliable | Live observation under Gate B; offline fixtures only honor the contract |
| U-08 | Real failure classification and read-back (AC-308, AC-311; DR-07, DR-12) | Whether real GitHub failures can be classified as confirmed pre-dispatch, and the real read-back answer for an ambiguous effect, are not proven by fakes | Live observation under Gate B |
| U-09 | Allowlist stable identity format and ownership (AC-301, AC-304; D-02, DR-04) | Phase 04 left the stable allowlist identity and its owner unresolved; the fixtures use a declared fixture format only | A maintainer decision on the identity format, owner and change process |

AC-307 can reach PASS only for the locally testable non-fence and fake-fence contract; its positive cross-host fence clause can only be UNKNOWN in Phase 8. The cross-host clauses of AC-306, AC-310, AC-312 and AC-313 likewise stay UNKNOWN while their local parts are testable (E-07, E-13, E-12, E-11). AC-301 and AC-305 reach PASS only against fake permission readers; their live parts stay UNKNOWN (U-06).

## Unresolved Decisions

These decisions in `07-DECISIONS.md` are PROPOSED or UNRESOLVED and await maintainer review. Answering them is not an approval and grants neither Gate A nor Gate B. DR-07 is RESOLVED by D-07 and D-06 and needs confirmation of wording only.

| ID | Status | Maintainer question | Related rows |
|---|---|---|---|
| DR-01 | PROPOSED | Accept a durable nomination record keyed on repository, issue and comment id, kept beside the intent record, with bounded retention? | E-02, E-19, U-07 |
| DR-02 | PROPOSED | Accept binding stable ids, exact body, creation event and an eligibility snapshot into the nomination and the admission identity? | E-01, U-07 |
| DR-03 | PROPOSED | Accept re-fetch and compare before start and resume (deletion treated the same) instead of relying on edit events? | E-03, U-07 |
| DR-04 | PROPOSED | Accept adding the permission and allowlist re-check to the existing launch boundary for the listed protected effect classes? | E-05, U-06, U-09 |
| DR-05 | PROPOSED | Accept a local controller ownership record with fake-competitor deferral, with cross-host exclusivity explicitly left unclaimed? | E-07, U-01 |
| DR-06 | UNRESOLVED | Accept that only the non-fence statements are settled and the positive fence stays open, with no mechanism selected, until a second host and evidence exist? | E-09, U-02 |
| DR-08 | PROPOSED | Accept default one with job-local versus shared-authority or repository-safety failure classes, with the numeric bounds declared by the Phase 8 plan? | E-08, E-19 |
| DR-09 | PROPOSED | Accept an explicit local genesis record with pause on loss or divergence, leaving a shared canonical source out of scope? | E-12, U-04 |
| DR-10 | PROPOSED | Accept explicit attempt identities and a stored quarantine state for late writes, with cross-host late writes left unclaimed? | E-11, U-05 |
| DR-11 | PROPOSED | Accept the three-part recovery gate, with local reconcile-and-resume provable offline and cross-host recovery staying BLOCKED? | E-06, E-13, E-19, U-03 |
| DR-12 | PROPOSED | Accept a finite retry limit applying only to confirmed pre-dispatch failures and persisting across restart, with the number declared in Phase 8? | E-14, E-19, U-08 |
| DR-13 | PROPOSED | Accept wake-up as a bounded, hint-only pass that grants no authority, with the bound declared in Phase 8? | E-15, E-19, U-07 |

## HOST-01 (Deferred)

HOST-01 stays Deferred and unmet beyond v0.3. It is blocked pending an eligible Actions publication identity and the normal required-check trigger path. Nothing in v0.3 plans, evidences or accepts it: no task, evidence row or acceptance criterion concerns it, and no publisher, collector or shared-state source is selected. Phase 04 D-08, D-09 and D-10 (dashboard freshness and liveness) stay with HOST-01 and are not contradicted here; the one overlap, that heartbeat loss grants neither takeover nor replay, is carried by D-07 alone. INTAKE-01 and HOST-02 remain Pending (unmet) until a later phase's verification accepts them.

## Stop/Go Boundary

Gate A is a separate explicit maintainer approval after plan review. It would permit local implementation and offline verification only (the Phase 8 tasks T301 to T310): no model call, sandbox write, GitHub change, Actions run or merge.

Gate B is a separate exact maintainer approval that must define the target, identities, models, permissions, usage bound, triggers and permitted effects before any Phase 9 task (T311, T312) runs, with fresh readiness evidence. Stop on any unmet prerequisite.

Approval or review of the Phase 7 plans is neither Gate A nor Gate B, and no earlier grant, review or fixture result substitutes for either. Go means only that the maintainer has recorded a separate decision for the named gate; absent that decision, the answer is Stop.

- PASS: the named scenario ran and met the assertion with appropriate evidence.
- FAIL: the scenario ran and showed a violated assertion.
- SKIP: the scenario was not run; record why.
- UNKNOWN: the outcome or evidence is ambiguous; do not promote it to PASS or replay blindly.

A skipped or ambiguous outcome is never PASS.

Diagnostics: emit only allowlisted sanitized facts and fixed error categories; never dump the environment, git configuration, authentication output or raw logs; never read the credentials file; keep account and credential verification with the operator.

## Phase 7 Success-Criteria Crosswalk

The four ROADMAP Phase 7 success criteria and the artifact sections that satisfy them:

| Criterion | Requirement | Satisfied by (artifact and section) |
|---|---|---|
| SC-1 | A reviewable Spec Kit specification and sequenced tasks for INTAKE-01 and HOST-02 that build on Phase 04 and Phase 06, with offline implementation and optional live proof clearly separated | `specs/003-durable-intake-controller-safety/spec.md` (Scope and Constraints, Acceptance Criteria, Offline Fixture Scenarios, Requirement Traceability, Decision Traceability) and `specs/003-durable-intake-controller-safety/tasks.md` (Acceptance-Criteria Traceability, Sequenced Tasks: Phase 8 offline T301 to T310 under Gate A, Phase 9 conditional T311 and T312 under Gate B) |
| SC-2 | A decision record that resolves or marks unresolved durable nomination storage, provenance, controller exclusivity, the external-effect fence, ambiguous-effect handling, bounded concurrency and recovery, and state genesis and divergence, with second-host items marked and not claimed | `07-DECISIONS.md` (Decision Summary with the Second host column, sections DR-01 to DR-13 each with Status and Second host, Open Items for Maintainer Review) |
| SC-3 | The design states which existing code it extends and which behaviors it must not change | `07-DESIGN-INVENTORY.md` (Extension Points, Must Not Change) and `specs/003-durable-intake-controller-safety/spec.md` (Existing Code Extended and Must Not Change) |
| SC-4 | A readiness proposal listing the evidence needed to accept INTAKE-01 and HOST-02, keeping HOST-01 deferred, and stating plan review authorizes neither Gate A nor Gate B | `07-READINESS.md` (Phase 8 Offline Acceptance Evidence, Remains UNKNOWN or Not Provable Offline, Unresolved Decisions, HOST-01 (Deferred), Stop/Go Boundary) |

Audit outcome: the five Phase 7 documents were checked against each other and against SC-1 to SC-4. Decision statuses for DR-01 to DR-13 match between the decision record, the specification and this proposal; every AC-301 to AC-315 maps to a task and to an evidence or UNKNOWN row; every second-host item (DR-05, DR-06, DR-09, DR-10, DR-11) is marked not provable from offline fixtures; HOST-01 and Phase 04 D-08 to D-10 are untouched; no document claims implementation or a gate grant. Discrepancy corrected: the tasks traceability row for AC-314 listed D-07, which the specification's decision traceability does not map to AC-314, so D-07 was removed from that row. No other discrepancy was found.
