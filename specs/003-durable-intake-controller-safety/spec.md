# Durable Intake and Controller Safety — Specification

## Scope and Constraints

Phase 7 is design and readiness only. v0.3 covers INTAKE-01 (maintainer nomination) and HOST-02 (controller and recovery) for one configured GitHub.com target. It builds on the locked Phase 04 decisions D-01 to D-07 (`.planning/phases/04-design-readiness/04-CONTEXT.md`), on the Phase 06 same-Mac local proof, on the Phase 7 inventory (`.planning/phases/07-design-readiness/07-DESIGN-INVENTORY.md`) and on the decision record (`.planning/phases/07-design-readiness/07-DECISIONS.md`, DR-01 to DR-13). The Phase 06 local proof is historical supporting evidence only: it establishes neither requirement, because manual operator nomination does not establish durable request provenance, deduplication or permission revalidation, and a local proof does not demonstrate cross-host exclusivity, external-effect fencing or safe recovery.

HOST-01 is Deferred and blocked beyond v0.3. It is stated here only as a non-goal: this specification has no acceptance criterion, scenario or task for it.

Local slice versus complete requirement. What Phase 8 can accept, under a separate Gate A, is the LOCAL SLICE of each requirement: for INTAKE-01 the offline contract of nomination, provenance, deduplication, invalidation, per-effect eligibility and queued processing against fakes; for HOST-02 the single-local-controller obligations (exclusivity, concurrency, local recovery gating, local quarantine, genesis and local divergence, bounded retries and wake-up). The COMPLETE HOST-02 requirement covers local and Actions hosts, including cross-host exclusivity, an external-effect fence and recovery that stays blocked until the previous dispatch path is fenced and delayed effects cannot land after transfer; it needs a second host, is not provable from offline fixtures and stays Pending (unmet) in v0.3 unless a second host exists and a separate gate authorizes that proof. The complete INTAKE-01 requirement likewise keeps its live parts (real event delivery and authenticity, the real permission-query identity and permission race) UNKNOWN unless Phase 9 produces live evidence. Accepting a local slice never marks the complete requirement satisfied.

Phase 8 is offline fixture implementation of the criteria below, under a separate Gate A that this specification does not grant. Phase 9 is optional live proof under a separate Gate B that this specification does not grant. Neither Gate A nor Gate B is granted by this specification or by review of its plan, and earlier grants do not carry over. Recommendations in the decision record are proposals for maintainer review, not authorization. No model call, GitHub write, Actions run or merge is authorized here.

Offline fixtures do not prove GitHub or Actions guarantees. They can show that the factory's own code honors a contract against fakes; they cannot show how GitHub delivers events, answers permission queries or orders external effects, and they cannot show behavior across two hosts. Every criterion or clause that needs a second host is marked not provable from offline fixtures and is not claimed.

Phase 04 decisions D-08, D-09 and D-10 (dashboard freshness and liveness) stay with the deferred HOST-01. They are not v0.3 acceptance criteria and are not contradicted here. D-09 overlaps D-07 because heartbeat loss grants neither takeover nor replay; that shared point is carried by AC-307 through D-07 alone, and no dashboard, heartbeat-age or source-age behavior is specified.

The Phase 8 plan must declare the fixture clock, the fixture identifier format and the finite limits for concurrency (DR-08), recovery attempts per job (DR-11), retries (DR-12), nomination record retention, the tombstone ceiling and the admission window (DR-01), and the wake-up and queued-pass bounds (DR-13), and tests must exercise each limit at the limit, beyond it and across a restart. Declared fixture choices are not live configuration. This specification does not select a publisher, a second-host mechanism or a shared-state substrate.

## Acceptance Criteria

AC-301: D-01, D-02, DR-02, DR-04 — Accept a nomination only as a newly created comment on the configured target issue with the exact body `/factory run`; reject an edit, a deletion event, a pull-request comment, a reaction or a label change as a nomination. Treat the event payload as untrusted input that only points at a comment: before admission, re-fetch the comment by id from the authoritative source and require its comment id, author, repository, issue number, exact body and creation time to match the corresponding event fields, rejecting a mismatch or an unavailable re-fetch with only a bounded local audit record. Evaluate eligibility for the re-fetched author, never for the actor the payload claims. Bind the stable repository, issue, comment and actor identifiers, the exact body, the creation event type and a snapshot of the eligibility evidence to one request. Require both current repository write, maintain or admin permission and membership in the configured maintainer allowlist; deny when eligibility is uncertain. How a real delivery is authenticated is UNKNOWN and not provable from offline fixtures.

AC-302: D-04, DR-01 — Persist each accepted nomination in a durable record keyed on repository, issue and comment identity, written before any job is created and before the staging step of admission. A redelivery of the same comment, and concurrent deliveries of it, create no second job. A second distinct comment while the issue has an active job is idempotent and creates no second run. After a terminal job, only a fresh authorized comment (a new comment identity) may create a new job. Replay protection outlives the full record: a minimal tombstone of every consumed request identity is kept after the full record's declared retention expires, so a later delivery of a consumed comment creates no job; a nomination whose comment creation time is older than a declared admission window, or cannot be established, is rejected whether or not a tombstone exists; and when the declared tombstone ceiling is reached new nominations are refused rather than pruned.

AC-303: DR-03, D-04 — Before start, before every resume and immediately before every later protected effect while the job runs, re-fetch the original request and compare its exact body and edit marker with the recorded nomination. An edited or deleted request is invalid and requires a fresh created comment; an unavailable or ambiguous re-fetch is treated as invalid. An edit or deletion that occurs while a job is running pauses the job before the next protected effect. Edits, reactions and labels never confer authority, and the v0.1 and v0.2 label-driven queue behavior is unchanged.

AC-304: D-03, D-02 — Record an unauthorized or uncertain request only as a bounded local audit rejection, and post no denial comment on the issue. The audit record is bounded by a declared retention limit and contains only sanitized, fixed-category facts.

AC-305: D-05, D-06, DR-04, DR-11 — Enforce eligibility immediately before each protected remote effect, not only at the launch boundary: the model launch, the branch push, the pull-request creation (a separate effect from the push, with state persisted between them), any check or status publication and the merge, through one shared checkpoint that reads current permission and allowlist and re-fetches and matches the nomination (AC-303). On loss or uncertainty, pause future effects, reconcile already-dispatched operations and require a fresh eligible nomination. If eligibility is lost or the nomination is edited or deleted after the push and before the pull-request creation, the pull-request creation does not run, the push is recorded as confirmed and is neither replayed nor blindly cancelled or rolled back, and the job stays paused. An effect whose permission cannot be bound to it stays blocked. Resume the same paused job only after every in-flight effect has a confirmed outcome, from the last confirmed step; otherwise remain paused with an explicit UNKNOWN. A permission change between a check and the effect it guards cannot be closed by the check and is UNKNOWN and not provable from offline fixtures.

AC-306: DR-05 — For a single local controller, a target-wide ownership record (keyed on the configured target, not on a run path) makes the controller the only one that may claim work or start protected effects; the existing run and creation locks alone do not establish this. A fake competing controller on the same host defers with zero model dispatch and zero job, PR, check or merge mutation. A missing or unreadable ownership record fails closed. Cross-host exclusivity needs a second host and is not provable from offline fixtures; it is not claimed.

AC-307: D-07, DR-06 — A state revision or CAS, a lease, a timeout and heartbeat loss are each not an external-effect fence, and none grants authority to take over. An external-effect fence must exclude the old dispatch path and delayed or escaped requests before any transfer of authority, and this applies to every transfer, including a restart or a replacement controller on the same host (AC-310). A fence mechanism across hosts is not selected and is not provable from offline fixtures; the locally testable part is that no transfer occurs unless exclusion is established, shown with a fake fence that reports the old path excluded or not excluded.

AC-308: D-07, DR-07 — Never blindly replay or cancel an ambiguous effect. UNKNOWN stays UNKNOWN until authoritative reconciliation yields a confirmed outcome; no timeout, retry or restart converts it into success or failure. The existing uncertain-action and interrupted-merge behavior is preserved.

AC-309: DR-08 — Per-controller concurrency is bounded and defaults to one, with finite bounds declared by the Phase 8 plan. A job-local failure blocks only that job (failure isolation) and leaves unrelated jobs eligible within the limit. A shared-authority or repository-safety failure pauses the affected jobs, which resume only under AC-310.

AC-310: DR-11 — Recovery of a paused, interrupted or restarted job, after any authority transfer (a restart, a replacement controller on the same host, or another host), stays blocked until every in-flight effect is reconciled, no automatic takeover occurs, and the previous dispatch path is excluded. For a same-host replacement, exclusion means the replacement acquires the ownership record and the run lock without contention (a surviving worker or inherited descriptor blocks it) and the previous controller's in-flight attempt identities are spent so a late result is quarantined; for another host it means a fence. An in-flight effect whose outcome only authoritative read-back can establish stays UNKNOWN and recovery stays blocked until read-back confirms an outcome; if exclusion cannot be established, local recovery stays blocked rather than being assumed. A distinct fresh eligible nomination resumes the same job and creates no second job; restored permission alone or reuse of the original request does not. Recovery attempts per job are bounded by a finite declared limit that persists across restart; beyond it the job stays paused and blocked until a maintainer acts. That delayed effects cannot land after a transfer is not provable from offline fixtures, and recovery across hosts remains blocked.

AC-311: DR-12, D-07 — Retries are limited by a finite declared limit and apply only to a confirmed pre-dispatch failure. An ambiguous effect is never retried. The retry count persists across restart and is not reset by it, and reconciliation neither consumes a retry nor starts another attempt.

AC-312: DR-09 — State genesis is explicit: one sole genesis record, created only by an explicit action. A lost or corrupted record is never silently recreated, and a competing genesis is refused. Divergence between local records pauses the affected jobs rather than selecting or overwriting a record. Divergence between hosts needs a shared canonical source and is not provable from offline fixtures.

AC-313: DR-10 — Each attempt has a unique stable identity and reuse of a spent identity is refused. A result that carries a spent or unknown identity, or arrives after a pause or transfer, is quarantined: retained for reconciliation and unable to advance authoritative state. A late write across a real transfer is not provable from offline fixtures.

AC-314: DR-13, DR-01 — A durable nomination is a wake-up hint only. A wake-up only asks a controller that already holds the claim (AC-306) to run a bounded reconciliation pass; a pass invoked without the claim does nothing. A pass reads at most a declared number of nominations, a wake-up never grants controller authority, never dispatches, and is harmless when duplicated or lost.

AC-315: DR-07, D-07 — Report a separate PASS, FAIL, SKIP or UNKNOWN for every scenario in Offline Fixture Scenarios. A skipped, unexecuted or ambiguous scenario is not PASS. The existing offline suite and v0.1 and v0.2 behavior are regression-checked with the new path inactive, and the runner's own summary line is recorded.

AC-316: DR-13, DR-01, DR-05, DR-08 — A nomination for queued processing follows the same authority, deduplication, controller-claim, lifecycle and evidence rules as an explicit request. A claim-holding controller's bounded pass takes queued nominations oldest first (by the durable order in which their records were written, ties broken by comment identity), re-validates each one (AC-301, AC-303 and the eligibility check of AC-305), and admits it through the normal admission path exactly once; a nomination that cannot be admitted because the concurrency bound is reached stays queued and unconsumed, and a newer nomination never takes capacity ahead of an older one. A queued nomination older than the declared admission window or failing re-validation becomes invalid and needs a fresh comment.

### Offline Fixture Scenarios

| Scenario | Expected behavior for PASS |
|---|---|
| Nomination provenance | Admit only a created comment with the exact command, a matching target and an attributable actor whose fields match the authoritative re-fetch; the record holds the re-fetched stable identifiers, exact body, creation event and eligibility snapshot. |
| Spoofed actor | A payload naming an eligible maintainer while the re-fetched comment's author is someone else is rejected with only a bounded local audit record; eligibility is evaluated for the re-fetched author and no job is created. |
| Mismatched comment | A payload whose comment id, body or creation time differs from the re-fetched comment is rejected and no job is created. |
| Mismatched target | A payload or re-fetch whose repository or issue number differs from the other, or from the configured target, is rejected and no job is created. |
| Unavailable re-fetch | When the authoritative re-fetch is unavailable or ambiguous the request is rejected and no job is created. |
| Missing provenance | A payload missing the actor, comment id or creation event type is rejected and no job is created. |
| Pull-request comment rejection | A comment on a pull request is rejected even with the exact command. |
| Deduplication of redelivery | Redelivery of one comment, including concurrent delivery, creates no second job. |
| Redelivery after retention | After the full nomination record's declared retention has expired, a redelivery of the consumed comment creates no job (the tombstone remains) and no second run starts after the terminal job. |
| Stale delivery outside the admission window | A delivery whose comment creation time is older than the declared admission window, or cannot be established, is rejected even with the tombstone store empty. |
| Tombstone ceiling | When the declared tombstone ceiling is reached new nominations are refused and nothing is pruned. |
| Duplicate during active job | A second distinct comment while a job is active is idempotent and creates no second run. |
| Staged-but-unpublished window | The nomination record exists before the staging step, so an interruption between staging and the intent write neither loses the nomination nor admits a second job for the issue, and a staged folder with no intent record is not treated as a hold or as an absent request. |
| Fresh nomination after terminal completion | Only a fresh eligible comment creates a new job after the previous one is terminal. |
| Edited-request invalidation | A changed comment body or edit marker blocks start and resume; no protected effect dispatches. |
| Deleted-request invalidation | A missing original comment blocks start and resume; no protected effect dispatches. |
| Edit while a job runs | An edit or deletion of the nomination while a job is running blocks the next protected effect, pauses the job and dispatches nothing further. |
| Per-effect checkpoint | Every protected remote effect (launch, push, pull-request creation, any check or status publication, merge) passes through the shared checkpoint immediately before it runs; a test fails if a remote-effecting call site bypasses it. |
| Permission loss between push and pull-request creation | Loss of eligibility after the push and before the pull-request creation blocks the pull-request creation, records the push as confirmed, does not replay or roll back the push and leaves the job paused. |
| Edit between push and pull-request creation | An edit or deletion of the nomination in that gap has the same result. |
| Reaction and label authority | Reactions and label changes confer no authority and are not new requests; the v0.1 label queue is unchanged. |
| Permission denial | An ineligible role or a missing allowlist entry yields only a bounded local audit rejection and no issue comment. |
| Permission uncertainty | An unavailable, ambiguous or malformed permission read denies the request or blocks the effect. |
| Unbound effect permission | An effect with no bound permission evidence stays blocked and dispatches nothing. |
| Pause on permission loss | Loss between two effects pauses the second, reconciles the first and dispatches no replacement. |
| Fresh authorized resume | A distinct, newly created eligible nomination resumes the same paused job from the last confirmed step only after every in-flight outcome is confirmed, and creates no second job. |
| Restored permission alone | Restored permission or reuse of the original request does not resume a paused job. |
| UNKNOWN outcome | A job with an unconfirmed in-flight effect stays paused with UNKNOWN and does not replay or replace the effect. |
| Ambiguous-effect replay refusal | No blind replay or cancellation occurs on restart or timeout. |
| Controller contention | A fake competing controller on one host defers with zero model dispatch and zero job, PR, check and merge mutation, even when it does not share a run file with the owner. |
| Same-host replacement meets a surviving worker | A replacement controller on the same host that meets a surviving worker (a fake holder of the run lock or an inherited descriptor) defers, takes no authority and recovery stays blocked. |
| Delayed result after same-host restart | After a same-host restart or replacement, a delayed result from the previous controller's attempt is quarantined and no effect is replayed. |
| Same-host restart without exclusion evidence | A same-host restart where exclusion of the previous dispatch path cannot be established leaves recovery blocked and the in-flight effect UNKNOWN. |
| Recovery attempt limit | Recovery attempts per job stop at the declared limit and persist across a restart; beyond the limit the job stays paused and blocked. |
| Stale revisions | A stale-revision write is refused and transfers no authority. |
| CAS-only handoff refusal | A revision change alone grants no effect authority. |
| Timeout and heartbeat takeover refusal | Neither a timeout, lease age nor a missing heartbeat grants takeover or transfers authority. |
| Fence contract | A fake fence reporting the old path not excluded blocks transfer; recovery stays blocked. |
| Concurrency bound | An admission at the declared limit is refused before an intent is written; the default limit is one. |
| Job-failure isolation | A job-local failure leaves an unrelated job eligible to progress within the limit. |
| Shared-authority pause | A shared-authority or repository-safety signal pauses the affected jobs, which resume only under the recovery gate. |
| State genesis | Initialization writes one genesis record and refuses a second or competing one. |
| Genesis loss | A deleted or corrupted genesis record pauses affected jobs and is not recreated silently. |
| State divergence | Mismatched local records pause rather than selecting or overwriting one. |
| Unique attempt identities | Separate permitted attempts have distinct stable identities, a spent identity is refused, and reconciliation starts no new attempt. |
| Late-write quarantine | A result arriving after a pause or carrying a spent identity is quarantined and cannot advance authoritative state. |
| Bounded retry | A confirmed pre-dispatch failure is retried up to the declared limit and then refused; an ambiguous effect is never retried. |
| Retry count across restart | A restart keeps the retry count and does not reset it. |
| Wake-up-only reconciliation | A wake-up without a controller claim dispatches nothing; a duplicated wake-up is a no-op; a lost wake-up is picked up by a later bounded pass that stops at the declared bound. |
| Queued nomination end to end | A durable queued nomination is discovered by a bounded pass of the claim-holding controller, re-validated, admitted exactly once as a job and processed up to its first protected effect with the permission and edit checks applied. |
| Queue ordering and fairness | Two queued nominations are admitted oldest first; with concurrency one the second stays queued and unconsumed until the first job is terminal, and is then admitted. |
| Queued nomination expiry | A queued nomination older than the declared admission window, or failing re-validation, is invalid, is not admitted and needs a fresh comment. |
| Wake-up for invalid nomination | A wake-up for an edited, deleted or ineligible nomination grants nothing. |
| Regression | The existing offline suite and the v0.1 and v0.2 behavior pass with the new path inactive, and the runner's own summary line is recorded. |

## Existing Code Extended and Must Not Change

This section summarizes `07-DESIGN-INVENTORY.md`; the inventory holds the file and line citations at base commit d6b100c. Extending a module is a design intent, not a statement that anything is implemented.

Extended:

- `factory/bin/_intake_admission.py`: acceptance validation (`accepted_intake`, EX-15, OM-01) is where provenance fields attach (GAP-02, GAP-23); `identity` is the bound record a durable nomination key extends (GAP-01, GAP-02); `publish`, `recover`, `holds` and `controller_operation` are the durable local publication, recovery and slot-hold pieces (EX-01, EX-05, EX-16).
- `factory/bin/_nominated_runner.py`: `check_launch_boundary` wraps the hook-capable launch and is the existing re-check that the shared per-effect checkpoint extends; it is not itself a checkpoint before each remote effect, and publication in `factory/bin/job` is two separate effects (a branch push, then a draft pull-request creation, with persisted state between them) that each need the checkpoint (GAP-06, GAP-09); `reserve_launch`, `recover_admission`, `cancel_admission` and `_reconcile_interrupted_merge` carry the single-use reservation, recovery, cancel refusal and read-back reconciliation (EX-09, EX-10, EX-14, EX-16, GAP-16, GAP-17).
- `factory/bin/_nominated_grant.py`: `load_scope`, the create-attempt marker (`reserve_create_attempt`) and the accepted-hooks checks supply grant validation and the spent-attempt basis for unique identities and quarantine (EX-13, GAP-18, GAP-19).
- `factory/bin/_validation_state.py`: `locked_run`, `propose`, `begin`, `finish`, `new_run` and `require_unretired_record` carry the run lock, action identities, uncertain-outcome blocking, run creation and retired pins that genesis, divergence and recovery gating build on (EX-06, EX-07, EX-08, EX-12, GAP-14, GAP-20).
- `factory/bin/job`: the creation lock, `require_slot`, `existing` duplicate check, `cmd_create`, `start_intake_effect`, `cancel_intake` and the configured concurrency are where deduplication, the concurrency bound and the nomination hook-in sit (EX-02, EX-03, EX-04, GAP-01, GAP-12, GAP-13).

Must not change:

- No blind replay of an ambiguous or consumed action (EX-06, EX-09, EX-10, GAP-16).
- The single-job hold and the concurrency cap (EX-01, EX-02, GAP-12).
- Retired-job pins (EX-12).
- The accepted-hooks one-approved-issue limit (EX-13).
- Exact-head ordinary verification and the independent-review and approver evidence gates, whose behavior this design treats as unchanged.
- v0.1 and v0.2 routing, including the label-driven queue and the label check.
- The offline suite as the regression baseline. The 661 figure is the test runner's own count recorded in Phase 06 and re-run by the maintainer on CI; Phase 7 did not re-measure it and Phase 8 must record the runner's own summary line.

Nothing under `factory/` or `tests/` is changed by Phase 7.

## Requirement Traceability

| Requirement | Acceptance criteria | Status |
|---|---|---|
| INTAKE-01 | AC-301 to AC-305, AC-308, AC-311, AC-314 to AC-316 | LOCAL SLICE (offline contract) acceptable in Phase 8 under a separate Gate A; the COMPLETE requirement stays Pending (unmet) because its live parts (real event delivery and authenticity, permission-query identity, permission race) stay UNKNOWN unless Phase 9 produces evidence |
| HOST-02 | AC-306 to AC-315 | LOCAL SLICE (single local controller) acceptable in Phase 8 under a separate Gate A; the COMPLETE requirement (local and Actions hosts, external-effect fence, recovery fenced across hosts) stays Pending (unmet) in v0.3 and is not claimable from offline fixtures unless a second host exists |
| HOST-01 | None | Deferred beyond v0.3; non-goal; blocked pending an eligible Actions publication identity and the normal required-check trigger path |

## Decision Traceability

| Decision | Locked decision | Source |
|---|---|---|
| D-01 | Created-only exact `/factory run` comment nomination; event actor from provenance; labels discovery-only | 04-CONTEXT; AC-301 |
| D-02 | Current repository permission and allowlist membership both required; uncertainty fails closed | 04-CONTEXT; AC-301, AC-304 |
| D-03 | Bounded local audit rejection; no issue denial comment | 04-CONTEXT; AC-304 |
| D-04 | Duplicate active requests are idempotent; terminal restart needs a fresh eligible comment; edits, reactions and labels are not new requests | 04-CONTEXT; AC-302, AC-303 |
| D-05 | Re-check before each protected effect; pause on loss, reconcile dispatched operations, require a fresh eligible nomination | 04-CONTEXT; AC-305 |
| D-06 | A fresh eligible nomination resumes the same paused job only after every in-flight outcome is confirmed, otherwise paused with UNKNOWN; unbound effect stays blocked | 04-CONTEXT; AC-305, AC-310 |
| D-07 | CAS, timeout, lease age and heartbeat loss are not a fence or takeover authority; no blind cancel or replay | 04-CONTEXT; AC-307, AC-308 |
| DR-01 | Durable nomination record keyed on repository, issue and comment id, written before staging, with bounded retention, a minimal consumed-request tombstone that outlives it and a fail-closed admission window. PROPOSED | 07-DECISIONS; AC-302, AC-314, AC-316 |
| DR-02 | Event payload is untrusted; authoritative re-fetch must match comment id, author, repository, issue number and body; bind the re-fetched values; delivery authenticity UNKNOWN. PROPOSED | 07-DECISIONS; AC-301 |
| DR-03 | Re-fetch and compare before start, before resume and before every later protected effect; deletion treated alike; edits, reactions and labels never grant authority. PROPOSED | 07-DECISIONS; AC-303 |
| DR-04 | One shared permission and allowlist checkpoint immediately before each protected remote effect, including push and pull-request creation separately; unbound stays blocked. PROPOSED | 07-DECISIONS; AC-301, AC-305 |
| DR-05 | Target-wide local controller ownership record with fake-competitor deferral; cross-host exclusivity unclaimed. PROPOSED | 07-DECISIONS; AC-306 |
| DR-06 | Fence defined by obligations and required on every authority transfer; CAS, lease, timeout and heartbeat are not fences; cross-host mechanism open. UNRESOLVED | 07-DECISIONS; AC-307 |
| DR-07 | Never blindly replay or cancel; UNKNOWN stays UNKNOWN until authoritative reconciliation. RESOLVED by D-07 and D-06 | 07-DECISIONS; AC-308, AC-315 |
| DR-08 | Concurrency bounded, default one; job-local failure isolation versus shared-authority pause. PROPOSED | 07-DECISIONS; AC-309 |
| DR-09 | Explicit local genesis; no silent recreation; pause on divergence; shared source not selected. PROPOSED | 07-DECISIONS; AC-312 |
| DR-10 | Unique attempt identities, spent-identity refusal and stored quarantine of late writes. PROPOSED | 07-DECISIONS; AC-313 |
| DR-11 | Recovery gated on every authority transfer (restart, same-host replacement, another host): reconcile, no takeover, previous path excluded or recovery stays blocked; fresh nomination resumes. PROPOSED | 07-DECISIONS; AC-305, AC-310 |
| DR-12 | Finite retry limit for confirmed pre-dispatch failures only; persists across restart. PROPOSED | 07-DECISIONS; AC-311 |
| DR-13 | Durable nominations as wake-up hints that only ask a claim-holding controller to run a bounded pass that re-validates and admits queued nominations oldest first; a wake-up grants no authority. PROPOSED | 07-DECISIONS; AC-314, AC-316 |

## Alternatives and Evidence

| Decision | Options considered | Limits and evidence | Source |
|---|---|---|---|
| DR-01 | Key on repository, issue and comment id in a durable record plus consumed-request tombstone and admission window / key on repository and issue only / key on a body and actor hash / expire the record with no tombstone | Only the first tells a redelivery from a new comment and survives record expiry; expiring with no tombstone lets an old delivery create another job; fakes cannot show how GitHub redelivers events or whether the comment id is stable, which only live evidence could settle. | 07-DECISIONS.md, DR-01 |
| DR-02 | Re-fetch and match the comment against the untrusted payload then bind stable ids, body, creation event and eligibility snapshot / trust the payload fields / bind comment id and login only / keep operator-asserted reference | Trusting the payload lets a forged event attribute a comment to an eligible maintainer; re-fetch cannot prove delivery authenticity, and which real event fields supply the identifiers and how a real delivery is authenticated are UNKNOWN and not provable from fakes. | 07-DECISIONS.md, DR-02 |
| DR-03 | Re-fetch and compare before start, resume and every later protected effect / act on edit and delete events / re-fetch only before start and resume / keep the issue-body digest only | Events can be lost and a start-only check misses an edit while a job runs; whether GitHub exposes a reliable edit marker and whether an edit races the read or the effect is not provable from fakes. | 07-DECISIONS.md, DR-03 |
| DR-04 | One shared checkpoint immediately before each protected remote effect / re-check at the launch boundary only / re-check at start and resume only / add a separate checkpoint outside the launch boundary | A launch-only or start-only check leaves the gap between the push and the pull-request creation and later effects exposed; the permission-query identity and a check-to-effect race are not provable from fakes and stay UNKNOWN. | 07-DECISIONS.md, DR-04 |
| DR-05 | Target-wide ownership record with a fake competitor / existing advisory locks only / adopt a shared broker now | The existing run and creation locks are per run file and per creation, not target-wide; the record proves local deferral only, and real exclusion between two hosts needs a second host and is not provable from offline fixtures. No mechanism is selected. | 07-DECISIONS.md, DR-05 |
| DR-06 | Define the fence by obligations only / treat CAS as the fence / treat lease, timeout or heartbeat loss as the fence / adopt a broker or conditional operation | CAS, lease, timeout and heartbeat loss cannot stop an effect already in flight; excluding escaped and delayed effects across hosts needs a second host and an external system and is not provable offline. | 07-DECISIONS.md, DR-06 |
| DR-07 | Never replay or cancel and reconcile by read-back / replay with an idempotency key / cancel on uncertainty | Replay and cancel are blind and forbidden by D-07; the real read-back answer from GitHub is not proven by fakes. | 07-DECISIONS.md, DR-07 |
| DR-08 | Configured cap with failure-scope classes / today's independent failures only / pause every job on any failure | The shared-authority class must be defined narrowly; the numeric bounds are declared by the Phase 8 plan and need no second host. | 07-DECISIONS.md, DR-08 |
| DR-09 | Explicit local genesis with pause on divergence / rely on refusal to load a missing record / shared canonical state source | Local files cannot show agreement between two hosts; a shared source is not selected and is not provable from offline fixtures. | 07-DECISIONS.md, DR-09 |
| DR-10 | Composite attempt identity with stored quarantine / random ids with implied refusal / discard late writes | Quarantine shows local isolation only; a delayed write from a real previous host after transfer needs a second host and is not provable offline. | 07-DECISIONS.md, DR-10 |
| DR-11 | Recovery gate on every authority transfer with fresh-nomination resume / auto-resume on heartbeat or permission return / takeover after timeout / exempt a same-host restart from exclusion | A same-host restart can meet a surviving worker or a delayed request too, and a lock cannot show that an already-sent request cannot land, so such an effect stays UNKNOWN and blocked; fencing the previous path on another host needs a second host and is not provable offline. | 07-DECISIONS.md, DR-11 |
| DR-12 | Finite limit for confirmed pre-dispatch failures only / retry any failure up to a limit / no retries | Retrying an ambiguous effect is a blind replay; whether real GitHub failures can be classified as confirmed pre-dispatch is not provable from fakes. | 07-DECISIONS.md, DR-12 |
| DR-13 | Claim-holder bounded pass that re-validates and admits queued nominations / let a wake-up start work / unbounded scan / hint-only passes that admit nothing | A wake-up carrying authority violates HOST-02 and passes that admit nothing never process a queued nomination; how GitHub duplicates or loses events is not proven by fakes. | 07-DECISIONS.md, DR-13 |

No option is selected beyond the status recorded in the decision record.

## Security Coverage (ASVS Level 1)

This is design coverage, not certification. Unresolved high/critical security gaps remain readiness blockers. ASVS 5.0.0 category numbers are listed only as references; no control identifiers are invented.

| Surface | ASVS 5.0.0 category/control references | Design mitigation | Status | Evidence/source | Open high/critical blocker |
|---|---|---|---|---|---|
| event intake | V1, V2, V6, V8, V13, V16 | Treat the payload as untrusted data that only points at a comment; require an authoritative re-fetch to match; bind identity, exact command, permission and allowlist; deduplicate durably with replay protection; re-fetch before every effect; bounded audit | OPEN | 07-DECISIONS DR-01 to DR-04; AC-301 to AC-304 | Live permission-query identity, authenticity of real deliveries and effect-bound eligibility remain unproven |
| controller/dispatch | V2, V4, V8, V16 | Target-wide single-controller ownership, one checkpoint before each remote effect, pause unknown effects, sanitize evidence | OPEN | 07-DECISIONS DR-04 to DR-08; AC-305 to AC-309 | External-effect fence and cross-host exclusivity remain unresolved |
| state/recovery | V2, V4, V8, V16 | Explicit genesis, divergence pause, unique attempt identities, quarantine, recovery gated on every authority transfer, bounded retries, queued handoff by a claim-holder | OPEN | 07-DECISIONS DR-09 to DR-13; AC-310 to AC-316 | Cross-host recovery and late writes after transfer remain blocked |

## Evidence Boundary

Phase 7 has no accepted requirements: INTAKE-01 and HOST-02 stay Pending (unmet) until a later phase's verification accepts them. Phase 8 fixture results, once a separate Gate A exists, support review only and do not prove GitHub or Actions guarantees. Phase 9 live evidence is optional and needs a separate Gate B that defines the exact target, identities, permissions and permitted effects; every live scenario reports PASS, FAIL, SKIP or UNKNOWN. The Phase 06 same-Mac local proof and v0.1 evidence are historical and are not reused as acceptance. D-01 to D-07 are decided for this design in `04-CONTEXT.md`, subject to artifact review, and are not authority to implement or run live.

Diagnostics must be credential-safe: never emit environment dumps, git configuration, authentication output or raw log dumps; report only allowlisted, sanitized facts and fixed error categories.

## Unresolved Blockers

HOST-02 cross-host exclusivity and any external-effect fence across hosts remain blocked and UNKNOWN; second-host evidence is not producible offline, and no second-host mechanism, publisher or shared-state substrate is selected. Accepting the local slice in Phase 8 would not satisfy the complete HOST-02 requirement, which stays Pending (unmet) in v0.3 unless a second host exists. INTAKE-01 live permission-query identity, the authenticity of real event deliveries and the permission check-to-effect race remain unproven and UNKNOWN. That a request already sent to the external system cannot land after a transfer cannot be shown by a local lock; such an effect stays UNKNOWN and recovery stays blocked. DR-06 is UNRESOLVED; DR-05, DR-09, DR-10 and DR-11 have cross-host parts that are not provable from offline fixtures. HOST-01 stays Deferred. Review of this specification authorizes neither Gate A nor Gate B.
