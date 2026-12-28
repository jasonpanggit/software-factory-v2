# Durable Intake and Controller Safety — Sequenced Tasks

Phase 7 is documentation only. T301 onward are future work and no task is executed from this list. Phase 8 tasks (T301–T310) are offline fixture and local implementation tasks; they need a separate explicit maintainer Gate A decision after plan review, which this document does not grant. Phase 9 tasks (T311–T312) are optional and conditional on a separate exact Gate B decision and fresh readiness evidence, which this document does not grant. Review or approval of the Phase 7 plans is neither Gate A nor Gate B, and earlier grants (Phase 04, Phase 05, Phase 06) do not carry over. No model call, sandbox write, GitHub change, Actions run or merge is authorized by this document.

The tasks implement the acceptance criteria in `specs/003-durable-intake-controller-safety/spec.md` and the decisions in `.planning/phases/07-design-readiness/07-DECISIONS.md`. Offline fixtures show that the factory's own code honors a contract against fakes; they do not prove GitHub or Actions guarantees. Any second-host or cross-host exclusivity, fence, recovery, genesis or late-write evidence is not provable from offline fixtures, is not a Phase 8 deliverable and stays UNKNOWN. A wake-up or any other signal grants no controller authority.

## Acceptance-Criteria Traceability

| Acceptance criterion | Tasks | Decisions or evidence |
|---|---|---|
| AC-301 | T302, T311, T312 | D-01, D-02, DR-02, DR-04; E-01, E-04; live permission-query identity is U-06 |
| AC-302 | T301 | D-04, DR-01; E-02, E-19 |
| AC-303 | T302 | D-04, DR-03; E-03 |
| AC-304 | T301, T302 | D-02, D-03, DR-01; E-04, E-19 |
| AC-305 | T303, T307, T312 | D-05, D-06, DR-04, DR-11; E-05, E-06 |
| AC-306 | T304 | DR-05; E-07; cross-host part is U-01 |
| AC-307 | T305 | D-07, DR-06; E-09; cross-host fence is U-02 |
| AC-308 | T305 | D-07, DR-07; E-10 |
| AC-309 | T304 | DR-08; E-08, E-19 |
| AC-310 | T307 | D-05, D-06, DR-11; E-06, E-13; cross-host part is U-03 |
| AC-311 | T308 | D-07, DR-12; E-14, E-19 |
| AC-312 | T306 | DR-09; E-12; cross-host part is U-04 |
| AC-313 | T305 | DR-10; E-11; cross-host part is U-05 |
| AC-314 | T309 | D-07, DR-01, DR-13; E-15, E-19 |
| AC-315 | T310 | D-07, DR-07; E-16, E-17, E-18 |

## Requirement Traceability

Status refers to final acceptance in a later phase's verification, not to completion of any task here. Nothing is produced in Phase 7.

| Requirement | Tasks | Acceptance status |
|---|---|---|
| INTAKE-01 | T301, T302, T303, T307, T308, T309, T310, T311, T312 | Pending (unmet) until Phase 8 acceptance; live permission-query identity is not provable from offline fixtures |
| HOST-02 | T304, T305, T306, T307, T308, T309, T310, T311, T312 | Pending (unmet) until Phase 8 acceptance; the cross-host part is not provable from offline fixtures and stays UNKNOWN |
| HOST-01 | None | Deferred beyond v0.3; no tasks; blocked pending an eligible Actions publication identity and the normal required-check trigger path |

## Decision Traceability

| Decision | Locked decision | Source |
|---|---|---|
| D-01 | Created-only exact `/factory run` comment nomination; event actor from provenance; labels discovery-only | 04-CONTEXT; T302 |
| D-02 | Current repository permission and allowlist membership both required; uncertainty fails closed | 04-CONTEXT; T301, T302 |
| D-03 | Bounded local audit rejection; no issue denial comment | 04-CONTEXT; T301 |
| D-04 | Duplicate active requests are idempotent; terminal restart needs a fresh eligible comment; edits, reactions and labels are not new requests | 04-CONTEXT; T301, T302 |
| D-05 | Re-check before each protected effect; pause on loss, reconcile dispatched operations, require a fresh eligible nomination | 04-CONTEXT; T303, T307 |
| D-06 | A fresh eligible nomination resumes the same paused job only after every in-flight outcome is confirmed, otherwise paused with UNKNOWN; unbound effect stays blocked | 04-CONTEXT; T303, T307 |
| D-07 | CAS, timeout, lease age and heartbeat loss are not a fence or takeover authority; no blind cancel or replay | 04-CONTEXT; T305, T307, T308 |
| DR-01 | Durable nomination record keyed on repository, issue and comment id, with bounded retention. PROPOSED | 07-DECISIONS; T301, T309 |
| DR-02 | Bind stable ids, exact body, creation event and eligibility snapshot to one request. PROPOSED | 07-DECISIONS; T302 |
| DR-03 | Re-fetch and compare before start and resume; deletion treated alike. PROPOSED | 07-DECISIONS; T302 |
| DR-04 | Permission and allowlist re-check at the existing launch boundary; unbound stays blocked. PROPOSED | 07-DECISIONS; T303 |
| DR-05 | Local controller ownership record with fake-competitor deferral; cross-host exclusivity unclaimed. PROPOSED | 07-DECISIONS; T304 |
| DR-06 | Fence defined by obligations; CAS, lease, timeout and heartbeat are not fences; cross-host mechanism open. UNRESOLVED | 07-DECISIONS; T305 |
| DR-07 | Never blindly replay or cancel; UNKNOWN stays UNKNOWN until authoritative reconciliation. RESOLVED by D-07 and D-06 | 07-DECISIONS; T305 |
| DR-08 | Concurrency bounded, default one; job-local failure isolation versus shared-authority pause. PROPOSED | 07-DECISIONS; T304 |
| DR-09 | Explicit local genesis; no silent recreation; pause on divergence. PROPOSED | 07-DECISIONS; T306 |
| DR-10 | Unique attempt identities, spent-identity refusal and stored quarantine of late writes. PROPOSED | 07-DECISIONS; T305 |
| DR-11 | Recovery gated on reconciliation, no automatic takeover; fresh nomination resumes. PROPOSED | 07-DECISIONS; T307 |
| DR-12 | Finite retry limit for confirmed pre-dispatch failures only; persists across restart. PROPOSED | 07-DECISIONS; T308 |
| DR-13 | Durable nominations as bounded, hint-only wake-up that grants no authority. PROPOSED | 07-DECISIONS; T309 |

Phase 04 D-08, D-09 and D-10 (dashboard freshness and liveness) stay with the deferred HOST-01, get no task and are not contradicted. D-09 overlaps D-07 only in that heartbeat loss grants neither takeover nor replay, which T305 and T307 carry through D-07.

## Requirement-to-Task-and-Evidence Map

| Requirement | Acceptance criteria | Tasks | Evidence / readiness | Status |
|---|---|---|---|---|
| INTAKE-01 | AC-301, AC-302, AC-303, AC-304, AC-305, AC-308, AC-311, AC-314, AC-315 | T301, T302, T303, T305, T307, T308, T309, T310 (offline); T311, T312 (conditional live) | `07-READINESS.md` rows E-01 to E-06, E-10, E-14 to E-19; unprovable items U-06 to U-09 | Pending (unmet); every evidence row NOT YET PRODUCED |
| HOST-02 | AC-306, AC-307, AC-308, AC-309, AC-310, AC-311, AC-312, AC-313, AC-314, AC-315 | T304, T305, T306, T307, T308, T309, T310 (offline); T311, T312 (conditional live) | `07-READINESS.md` rows E-07 to E-19; unprovable items U-01 to U-05, U-07, U-08 | Pending (unmet); cross-host part not provable from offline fixtures and UNKNOWN |
| HOST-01 | None | None | None; Deferred and unmet | Deferred beyond v0.3 |

## Sequenced Tasks

| Task | Gate | Prerequisites | Work and observable exit |
|---|---|---|---|
| T301 | Gate A (Phase 8, offline) | A separate maintainer Gate A decision; declared fixture clock, identifier format and finite retention bound | Extend `factory/bin/_intake_admission.py` (`identity`, `publish`, `holds`) and `factory/bin/job` (`existing`, `cmd_create`, creation lock) with a durable nomination record keyed on repository, issue and comment identity beside the intent record, bounded retention (DR-01, D-04); add the bounded local audit rejection with sanitized fixed-category facts and no issue comment (D-03, D-02). Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-302 and AC-304 (redelivery, concurrent delivery, duplicate during active job, staged-but-unpublished window, fresh nomination after terminal job, denial audit). Must not change the inventory's Must Not Change behaviors (single-job hold, cap, retired pins). |
| T302 | Gate A (Phase 8, offline) | Gate A; T301 | Extend `accepted_intake` in `factory/bin/_intake_admission.py` and the creation path in `factory/bin/job` with request and actor provenance: stable repository, issue, comment and actor identifiers, exact body, creation event type and eligibility snapshot (D-01, DR-02); require current permission and allowlist membership through a fakeable reader that fails closed (D-02); re-fetch and compare body and edit marker before start and before every resume, treating edit, deletion and unavailable re-fetch as invalid (DR-03, D-04); reactions and labels grant nothing and the v0.1 label queue is unchanged. Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-301 and AC-303 (provenance, missing provenance, pull-request comment, edit, deletion, reaction and label, permission denial and uncertainty). Must not change the label-driven routing or the other Must Not Change behaviors. |
| T303 | Gate A (Phase 8, offline) | Gate A; T302 | Extend `check_launch_boundary` in `factory/bin/_nominated_runner.py` and `check_action` in `factory/bin/_intake_admission.py` with a per-effect permission and allowlist re-check at the existing boundary: pause future effects on loss or uncertainty, reconcile dispatched operations, keep an effect with unbound permission blocked, and fail closed (D-05, D-06, DR-04). Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-305 (unbound effect permission, pause on permission loss, UNKNOWN outcome stays paused). Live permission-query identity and the check-to-effect race are not provable from offline fixtures and stay UNKNOWN. Must not change exact-head verification or the evidence gates. |
| T304 | Gate A (Phase 8, offline) | Gate A; T301; declared finite concurrency bound | Add a local controller ownership record in `factory/bin/_validation_state.py` (`locked_run`) and `factory/bin/job` (`require_slot`, configured concurrency) so a fake competing controller on the same host defers with zero model dispatch and zero job, PR, check or merge mutation and a missing or unreadable record fails closed (DR-05); keep concurrency bounded with default one, refuse admission at the limit before an intent is written, isolate a job-local failure, and pause affected jobs on a shared-authority or repository-safety signal (DR-08). Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-306 and AC-309. Cross-host exclusivity needs a second host, is not provable from offline fixtures and is not claimed. Must not change the single-job hold or the cap. |
| T305 | Gate A (Phase 8, offline) | Gate A; T304 | Define the effect-fence contract against fake observations: a revision change, timeout, lease age or heartbeat loss grants no authority and a fake fence reporting the old path not excluded blocks transfer (D-07, DR-06); keep ambiguous effects never replayed or cancelled blindly and UNKNOWN until authoritative reconciliation (D-07, DR-07); give each attempt a unique stable identity with spent-identity refusal and quarantine late or unknown-identity results (DR-10), extending `reserve_create_attempt` in `factory/bin/_nominated_grant.py`, `propose` and `begin` in `factory/bin/_validation_state.py`, and `reserve_launch` in `factory/bin/_nominated_runner.py`. Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-307, AC-308 and AC-313 (stale revisions, CAS-only handoff refusal, timeout and heartbeat takeover refusal, fence contract, replay refusal, unique identities, late-write quarantine). The positive cross-host fence and a late write across a real transfer are not provable from offline fixtures and stay UNKNOWN. Must not change no-blind-replay behavior. |
| T306 | Gate A (Phase 8, offline) | Gate A; T305 | Record state genesis explicitly in `factory/bin/_validation_state.py` (`new_run`, `_read_run`): one sole genesis record written only by an explicit action, a lost or corrupted record never silently recreated, a competing genesis refused, and divergence between local records pauses affected jobs without selecting or overwriting one (DR-09). Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-312 (state genesis, genesis loss, state divergence). Divergence between hosts needs a shared canonical source, is not provable from offline fixtures and stays UNKNOWN. Must not change retired-job pins. |
| T307 | Gate A (Phase 8, offline) | Gate A; T303; T305; T306 | Gate recovery of a paused, interrupted or restarted job in `recover_admission`, `cancel_admission` and `_reconcile_interrupted_merge` of `factory/bin/_nominated_runner.py`: the job stays paused until every in-flight effect has a confirmed outcome, no automatic takeover occurs, a fake reporting the old path not fenced keeps recovery BLOCKED, and only a distinct fresh eligible nomination resumes the same job from the last confirmed step with no second job; restored permission alone or reuse of the original request does not (D-05, D-06, D-07, DR-11). Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-305 and AC-310 (fresh authorized resume, restored permission alone, UNKNOWN outcome). Recovery across hosts stays BLOCKED, not provable from offline fixtures. Must not change interrupted-merge read-back reconciliation. |
| T308 | Gate A (Phase 8, offline) | Gate A; T305; declared finite retry limit | Add bounded retries that apply only to a confirmed pre-dispatch failure, never to an ambiguous effect, persist the retry count so a restart does not reset it, and let reconciliation neither consume a retry nor start another attempt (DR-12, D-07), in `factory/bin/_nominated_runner.py` and `factory/bin/_validation_state.py`. Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-311 (bounded retry at and beyond the limit, retry count across restart). Whether real GitHub failures can be classified as confirmed pre-dispatch is not provable from offline fixtures and stays UNKNOWN. Must not change launch-reservation single use. |
| T309 | Gate A (Phase 8, offline) | Gate A; T301; T303; declared finite wake-up bound | Add a bounded, wake-up-only reconciliation pass over durable nominations that reads at most the declared number, only re-reads state, never claims the controller, never dispatches and is harmless when duplicated or lost (DR-13, DR-01), in `factory/bin/job` and `factory/bin/_intake_admission.py`; a wake-up for an edited, deleted or ineligible nomination grants nothing. Exit: PASS, FAIL, SKIP or UNKNOWN per scenario for AC-314 (wake-up-only reconciliation, wake-up for invalid nomination). How GitHub duplicates or loses events is not provable from offline fixtures and stays UNKNOWN. Must not change the v0.1 and v0.2 label queue. |
| T310 | Gate A (Phase 8, offline) | Gate A; T301 to T309 | Final offline report: enumerate every scenario in the specification's Offline Fixture Scenarios with its own PASS, FAIL, SKIP or UNKNOWN; run the existing offline suite as regression with the new path inactive and record the test runner's own summary line (the 661 figure in the ROADMAP is the runner-reported count from the repository CI rerun and Phase 06 verification, not a static count of test definitions, and Phase 8 must re-measure it); record any scenario not executed as SKIP or UNKNOWN; state that fixtures are not proof of GitHub or Actions guarantees and list the items that stay UNKNOWN. Exit: one report that reviewers can compare with `07-READINESS.md` rows E-01 to E-19; a skipped or ambiguous scenario is never PASS. Must not change the offline suite baseline. |
| T311 | Gate B (Phase 9, conditional) | A separate exact Gate B decision and fresh readiness evidence; T310 reported; this document does not grant Gate B | Evidence-only preflight: verify the selected target, identities, permissions, models, usage bound, triggers and permitted effects named by Gate B; write nothing and call no model; stop and record BLOCKED if any prerequisite is unmet. Exit: a sanitized fixed-category report; skipped if Gate B is absent. |
| T312 | Gate B (Phase 9, conditional) | A separate exact Gate B decision; T311 reported all prerequisites met | At most one live scenario for the local controller, chosen by Gate B from the scenarios in the specification, within the Gate B usage bound and permitted effects; report only observed outcomes. Exit: PASS, FAIL, SKIP or UNKNOWN; BLOCKED, SKIP or UNKNOWN when not authorized or not met. It makes no second-host claim and is not Gate A evidence. |

## Boundaries and Non-Goals

- Phase 8 and Phase 9 both stay closed until the maintainer decides: plan review is neither Gate A nor Gate B, and Gate B needs its own exact decision and fresh readiness.
- No task implements HOST-01, which stays Deferred beyond v0.3; no task selects a publisher, a second-host mechanism or a shared-state substrate.
- The Phase 8 plan must declare the fixture clock, the fixture identifier format and the finite limits for concurrency, retries, nomination retention and wake-up reconciliation, and tests must exercise those limits at and beyond the boundary.
- Credential safety: no task may dump the environment, git configuration, authentication output or raw session logs, or read the credentials file; report only allowlisted sanitized facts and fixed error categories, and keep account and credential verification with the operator.
- A task that names `factory/` or `tests/` paths does so as a plan for later Gate A work only; nothing under those directories changes in Phase 7.
