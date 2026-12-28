# Phase 7 Decision Record: Durable Intake and Controller Safety (DR-01 to DR-13)

## Boundary Statement

This record is documentation only. It changes no code, calls no model, writes nothing to GitHub, runs no Actions workflow and merges nothing. Recommendations are proposals for maintainer review, not authorization, and nothing here is described as implemented. This record and the review of its plan grant neither Gate A nor Gate B: Phase 8 offline implementation and Phase 9 optional live proof each need their own separate decision, and earlier grants do not carry over.

Phase 04 decisions D-01 to D-07 are carried forward as locked and are not reopened or softened by anything below:

- D-01: the nomination is a newly created comment containing the exact `/factory run` command, with the event actor attributed from GitHub event provenance; labels stay discovery-only.
- D-02: eligibility needs both current repository `write`, `maintain` or `admin` permission and membership in the configured maintainer allowlist; permission uncertainty fails closed.
- D-03: an unauthorized request is a bounded local audit rejection, with no denial comment on the issue.
- D-04: a duplicate nomination while an issue has an active job is idempotent and creates no second run; after a terminal job a fresh authorized comment is needed; edits, reactions and label changes are not new requests.
- D-05: eligibility is re-checked before each protected external effect; on loss, future effects pause, dispatched operations are reconciled and a fresh eligible nomination is required.
- D-06: a fresh eligible nomination resumes the same paused job only after every in-flight operation has a confirmed outcome; otherwise the job stays paused with an explicit `UNKNOWN`; an effect whose permission cannot be bound stays blocked.
- D-07: a state revision or CAS, a timeout, lease age or heartbeat loss is not an external-effect fence and is not authority to take over; an ambiguous operation is never blindly cancelled or replayed.

The decisions below add detail and never weaken these. Phase 04 D-08, D-09 and D-10 (dashboard freshness and liveness: five-minute heartbeat, last-known stage, separate source-refresh age) belong to the deferred HOST-01 and are not carried into v0.3, but nothing in this record contradicts them; D-09 (a stale or missing heartbeat implies no failure and permits no takeover or replay) overlaps D-07 (heartbeat loss is not authority), and DR-06 and DR-11 rely on that shared point only.

Status vocabulary: RESOLVED means settled by a named Phase 04 locked decision; PROPOSED means a recommendation awaiting maintainer review; UNRESOLVED means evidence is missing and the gap is stated. Where one decision has a settled part and an open part, the Status line gives the status of the decision as a whole and the text names the parts. Evidence identifiers (EX, OM, GAP, PROP) refer to `07-DESIGN-INVENTORY.md`; citations are at its base commit d6b100c and this record does not re-assert anything the inventory does not support. Requirement scope is INTAKE-01 and HOST-02 only for one GitHub.com target; HOST-01 is not specified here.

## Decision Summary

| ID | Decision | Status | Second host |
|----|----------|--------|-------------|
| DR-01 | Durable nomination storage and deduplication key | PROPOSED | NONE |
| DR-02 | Request and actor provenance binding | PROPOSED | NONE |
| DR-03 | Edited-nomination invalidation | PROPOSED | NONE |
| DR-04 | Permission re-check before each protected effect, fail closed | PROPOSED | NONE |
| DR-05 | Controller exclusivity (single local controller) | PROPOSED | NOT PROVABLE FROM OFFLINE FIXTURES |
| DR-06 | External-effect fence | UNRESOLVED | NOT PROVABLE FROM OFFLINE FIXTURES |
| DR-07 | Ambiguous-effect handling | RESOLVED | NONE |
| DR-08 | Bounded concurrency and failure isolation | PROPOSED | NONE |
| DR-09 | State genesis and divergence | PROPOSED | NOT PROVABLE FROM OFFLINE FIXTURES |
| DR-10 | Late-write quarantine and unique attempt identities | PROPOSED | NOT PROVABLE FROM OFFLINE FIXTURES |
| DR-11 | Recovery gating | PROPOSED | NOT PROVABLE FROM OFFLINE FIXTURES |
| DR-12 | Bounded retries | PROPOSED | NONE |
| DR-13 | Bounded wake-up-only reconciliation | PROPOSED | NONE |

### DR-01 Durable nomination storage and deduplication key

**Question**: What identity makes a nomination durable and deduplicated, where does that record live relative to the existing job and intent records, how long is it kept, and how is a redelivery of the same comment told apart from a genuinely new comment?

**Owns**: INTAKE-01 "duplicate or concurrent deliveries do not create duplicate jobs" and "durable nominations" (the storage and deduplication key).

**Existing code**: Today the key is the local issue number or job id, not a request identity (GAP-01). `_live_intents` refuses two live intents for one job id (`factory/bin/_intake_admission.py:375-384`), `existing` refuses a second job for an issue with a published job under the creation lock (`factory/bin/job:987-990`, EX-03), and a pending intent consumes capacity while a published or cancelled intent without its job refuses admission (EX-01, two separate cases). `publish` creates the staged folder before it writes the intent, and the inventory (tracer Step 4, citing `tests/test_nominated_integration.py:301`) records that in that step no hold exists, the staged folder is skipped by the `existing` check and the cap does not guard it; this record therefore does not rely on the cap for that window. No delivery, event or comment identity exists (ABSENT webhook, issue_comment in GAP-01).

**Alternatives**:
1. Key on repository id, issue number and the created comment's stable id, in a new durable nomination record kept beside the existing intent record. Trade-off: exact redelivery is a no-op and a new comment is distinguishable, but a new record type is added and must be kept consistent with intents (PROP-01).
2. Key on repository and issue number only (extend today's key). Trade-off: smallest change, but a redelivery cannot be told from a second comment, so D-04's "fresh comment after a terminal job" cannot be enforced as a request-level rule.
3. Key on a hash of the exact comment body plus actor. Trade-off: no reliance on a GitHub id, but two genuinely separate identical comments collapse and the key is not an event identity.
4. Expire the full record after bounded retention and keep nothing else. Trade-off: bounded storage, but after expiry an old delivery of an already-consumed comment is indistinguishable from a fresh comment, so it could create another job after a terminal job; this violates D-04 and is rejected.
5. Keep a minimal tombstone of every consumed request identity (repository id, issue number, comment id, outcome, no body) that outlives the full record, plus a fail-closed freshness rule: a nomination is admissible only within a declared admission window after the comment's creation time as read back from the authoritative source, and is otherwise rejected. Trade-off: closes the replay hole two ways (identity and age), but the tombstone store grows by one small record per consumed nomination and needs a declared ceiling, and the freshness window also expires a queued nomination that waited too long (see DR-13).

**Recommendation**: Alternatives 1 and 5 together. The durable nomination record lives under the same local state root as the job and intent records and is written before any job is created, read before the `existing` check, and written before the staging step of `publish`, so the staged-but-intent-not-yet-written window is covered by the nomination record and not by the cap. The full record has bounded retention declared by Phase 8; the tombstone is never pruned automatically, and when the Phase-8-declared tombstone ceiling is reached the controller refuses new nominations (fail closed) rather than pruning. The admission window is also declared by Phase 8; a delivery older than the window, or whose comment creation time cannot be established, is rejected whether or not a tombstone exists. Loss or corruption of the tombstone store is a divergence and pauses under DR-09. D-04 fixes the behavior: a repeat while a job is active is idempotent and creates no second run; after a terminal job only a fresh authorized comment (a new comment id) starts another. This is a proposal; it is not implemented.

**Evidence needed**: Offline fixtures (Phase 8): redelivery of one comment id creates no second job; two concurrent deliveries of one comment create one job; a second distinct comment during an active job creates no second run; a distinct comment after a terminal job is admitted; the nomination record exists before staging so an interruption between staging and the intent write neither loses the nomination nor admits a second job; redelivery of a consumed comment after the full record's retention has expired creates no job (tombstone); a delivery older than the admission window is rejected with the tombstone store empty; a full tombstone store refuses new nominations; retention bounds, the admission window and the tombstone ceiling are declared and exercised at and beyond the boundary. Only live evidence (Gate B, not requested here) could settle how GitHub actually redelivers events and whether the comment id is stable across them; fakes do not prove that.

**Status**: PROPOSED

**Second host**: NONE. The record is single-host local state; shared storage between hosts is not proposed here (see DR-05 and DR-09).

### DR-02 Request and actor provenance binding

**Question**: What exactly is bound to one request so that "who asked for what" is unambiguous and cannot be re-attributed later, and what makes the event that supplies those fields trustworthy?

**Owns**: INTAKE-01 "actor and event provenance identify the requester and exact request".

**Existing code**: The admission identity binds run, grant, action, job, issue digest, repository, checkout and the runner's local login; there is no nominating actor or request reference (GAP-02, `factory/bin/_intake_admission.py:45-50`). The acting identity is the local `gh` login of the person running the factory (OM-02, `factory/bin/job:124-129`), and the maintainer acceptance is an operator-written field not tied to a GitHub actor (OM-01, `factory/bin/_intake_admission.py:26-38`). Nomination is a manual controller run (OM-04, `factory/bin/job:947-948`, GAP-23).

**Alternatives**:
1. Bind stable repository id, issue number, comment id, actor id (not only login), the exact comment body, the creation event type and a snapshot of the eligibility evidence used (permission value and allowlist entry), into the nomination record and carry the record's digest into the admission identity (PROP-02). Trade-off: strongest attribution and tamper evidence, but a larger record and a new field in `identity`.
2. Bind only the comment id and actor login. Trade-off: small, but logins can be renamed and the body and eligibility basis are not frozen, so DR-03 and DR-04 have nothing exact to compare against.
3. Keep operator-asserted acceptance and add only a free-text reference. Trade-off: no code change to the identity, but it leaves OM-01 to OM-04 as honor-system and does not meet the provenance obligation.
4. Trust the event payload's actor and comment fields as supplied. Trade-off: no extra read, but the payload is untrusted data; a forged or replayed payload could attribute a comment to an eligible maintainer, so this is rejected.
5. Authenticate the delivery itself (for example a signature or the trusted event context of the delivery path). Trade-off: the right control for the transport, but which delivery path exists is not selected, nothing here can show it works, and it does not by itself establish that the named comment exists with that author and body.

**Recommendation**: Alternative 1, with an explicit trust boundary: the event payload is untrusted input and is only a pointer. Before admission the controller re-fetches the comment by id from the authoritative source through a fakeable reader and requires the re-fetched comment id, author (stable actor id), repository, issue number (and that it is an issue, not a pull request), exact body and creation time to match the corresponding event fields; any mismatch or an unavailable re-fetch rejects the request with a bounded local audit record (D-03) and creates no job. Eligibility under D-02 is evaluated for the re-fetched author, never for the actor the payload claims. The record binds the re-fetched values. Consistent with D-01 (actor from event provenance, created comment only) and D-02 (eligibility basis recorded); the eligibility snapshot is evidence of what was decided at admission, never an ongoing grant (DR-04). Proposal only. Alternative 5 is not rejected: it is complementary, but its mechanism is not selected here, and authenticating real deliveries stays UNKNOWN until live evidence exists.

**Evidence needed**: Offline fixtures: a fake event and a matching fake re-fetch yield a record that round-trips and whose digest changes if any field changes; a payload missing the actor, the comment id or the creation event type is rejected; a pull-request comment payload is rejected; a spoofed actor (payload names an eligible maintainer, the re-fetched author is someone else) is rejected and evaluated against the re-fetched author; a mismatched comment (the re-fetched body, author or creation time differs from the payload) is rejected; a mismatched target (repository or issue number differs between payload and re-fetch, or from the configured target) is rejected; an unavailable re-fetch is rejected. Only live evidence could confirm which real GitHub event fields supply these identifiers, how a real delivery is authenticated, and the permission-query identity; the authenticity of real deliveries is UNKNOWN and live-only, not provable from fakes, and is not requested here.

**Status**: PROPOSED

**Second host**: NONE. Identity binding is local data; which host receives the event is outside this decision.

### DR-03 Edited-nomination invalidation

**Question**: How is a nomination invalidated when its comment is edited or deleted, and what must never count as authority?

**Owns**: INTAKE-01 "Edited events invalidate the nomination and require a new request" and "Queue labels may aid discovery but do not grant authority".

**Existing code**: Creation is refused when the issue title or body digest differs from the digest bound in the grant (`factory/bin/job:968-976`, `factory/bin/_nominated_grant.py:807-811`), but that is an issue-body digest, not an edit event or a request revision (GAP-03; ABSENT edited). A nominated creation skips the label check, while the v0.1 queue path still uses the label as eligibility for non-nominated issues (GAP-04, `factory/bin/job:966-967`, `factory/bin/job:939-940`); that v0.1 path must not change.

**Alternatives**:
1. Re-fetch the original comment and compare its exact body and its updated-at marker against the recorded nomination before start, before every resume, and immediately before every later protected effect while the job runs (the same per-effect checkpoint as DR-04); treat a missing (deleted) comment identically; any difference invalidates the nomination (PROP-03). Trade-off: no dependence on receiving an edit event and an edit during a long run is caught before the next effect, but it costs one read per effect and depends on the read being authoritative.
2. Subscribe to edit and delete events and invalidate on receipt. Trade-off: prompt, but a lost or late event leaves a stale valid nomination, so it is not fail-closed.
3. Keep only the issue-body digest. Trade-off: no new mechanism, but an edited command comment is not detected.
4. Re-fetch only before start and resume. Trade-off: cheaper, but an edit or deletion that happens while the job is running is not seen until the next resume, so later effects would run on an invalidated nomination; rejected.

**Recommendation**: Alternative 1, with Alternative 2 only as an optional hint that triggers the same re-fetch. The invalidation check runs before start, before every resume and before every later protected effect, so an edit or deletion that occurs while a job runs invalidates the nomination before the next effect: the job pauses, in-flight effects are reconciled and a fresh created comment is required (D-05, D-06). An edit between two effects of one publication is handled as in DR-04. Edits, reactions and label changes never grant authority and are never a new request (D-04); a changed or deleted request requires a fresh created comment. If the re-fetch fails or is ambiguous the nomination is treated as invalid (fail closed, D-02 spirit). v0.1 and v0.2 label routing is left unchanged.

**Evidence needed**: Offline fixtures: an edited body, a deleted comment, a changed updated-at marker and a failed re-fetch each block start and resume with no protected effect dispatched; an edit or deletion while a job runs blocks the next protected effect, pauses the job and dispatches nothing further; reactions and label changes leave authority unchanged; the existing label-driven queue behavior is unchanged under the regression suite. Whether GitHub reliably exposes an edit marker on the comment read, and whether an edit can race a read or the effect itself, can only be settled by live evidence, which is not provable from fakes.

**Status**: PROPOSED

**Second host**: NONE.

### DR-04 Permission re-check before each protected effect and fail-closed behavior

**Question**: Which protected effects must carry a fresh permission binding, what does "unbound" mean, and what happens to an effect whose permission cannot be bound?

**Owns**: INTAKE-01 "Permission uncertainty fails closed", "Re-check eligibility before each protected effect" and "If permission evidence cannot be bound to a protected effect, that effect class remains blocked".

**Existing code**: A malformed or missing acceptance fails closed (EX-15, GAP-05). The launch-boundary re-check (`factory/bin/_nominated_runner.py:349-433`) wraps the hook-capable launch and `check_action` (`factory/bin/_intake_admission.py:283-322`) binds each controller operation to its persisted action, grant, provider pins, issue digest and run state (GAP-06); neither includes the nominator's current permission, and neither is a checkpoint before each remote effect. Publication is two separate remote effects in `cmd_publish`: a branch push (`factory/bin/job:1507`) and then a separate draft pull-request creation (`factory/bin/job:1515`), with a persisted state between them (`push-started`, `pr-started`) and no eligibility check found between them in the lines the inventory read (GAP-06). There is no permission evidence to bind, so no effect class is blocked for lack of it (GAP-09). The only permission read found is the runner account's own check in the prerequisite script (`factory/bin/doctor:57-59`).

**Alternatives**:
1. Enforce one shared checkpoint function immediately before each protected remote effect, not only at the launch boundary: the hook-capable model launch (the existing boundary), the branch push, the pull-request creation (separately from the push), any check or status publication, and the merge, plus any other remote-effecting call site Phase 8 finds (the Phase 8 plan enumerates them from the code; this record does not claim the list is complete). Each checkpoint reads current permission and allowlist through a fakeable reader, re-fetches and matches the nomination (DR-02, DR-03) and binds the result to that effect's action digest (PROP-04, PROP-05). Trade-off: closes the gap between two effects of one publication and between launch and later effects, at the cost of more reads and an obligation that no new remote call site may bypass the checkpoint.
2. Re-check only at the launch boundary (the single launch-time check). Trade-off: no new code path, but it leaves the push-to-PR-creation gap and later effects exposed and contradicts D-05; rejected.
3. Re-check only at start and at resume. Trade-off: cheap, but it leaves later effects exposed and contradicts D-05; rejected.
4. Add a separate permission checkpoint outside the launch boundary only. Trade-off: independent, but two checkpoints can drift and an effect could pass one and skip the other.

**Recommendation**: Alternative 1. Unbound means that no current permission and allowlist evidence, read immediately before that effect and bound to that effect's action digest, is available; the effect then stays blocked and the job pauses (D-05, D-06). Per D-02 an unavailable or ambiguous permission read is a denial, not a pass. If eligibility is lost or the nomination is edited or deleted after the push and before the pull-request creation, the pull-request creation does not run; the push is a confirmed in-flight effect that is reconciled and recorded (the job stays paused with the push confirmed and the pull request not started), and it is neither replayed nor blindly cancelled or rolled back (D-07). Resume needs a fresh eligible nomination (D-06). Per D-05 and D-06 the policy is already settled; what is proposed here is the enumeration of effect classes and the per-effect checkpoint. The permission can still change between a checkpoint and the effect it guards, and a check cannot close that race; that live check-to-effect race stays UNKNOWN and is not claimed closed.

**Evidence needed**: Offline fixtures: a permission reader returning ineligible, unavailable, ambiguous or malformed data blocks each enumerated effect class and dispatches nothing; permission loss between two effects pauses the second and reconciles the first; permission loss between the push and the pull-request creation blocks the pull-request creation, leaves the push recorded as confirmed and does not replay or roll it back; an edit or deletion of the nomination between the push and the pull-request creation does the same; an effect class with no binding remains blocked; a test that fails if a remote-effecting call site is added without passing the checkpoint; the existing launch-boundary behavior is unchanged when permission is eligible. The identity under which GitHub answers the permission query and any permission race between a check and its effect are not provable from fakes; they stay UNKNOWN until live evidence exists.

**Status**: PROPOSED

**Second host**: NONE.

### DR-05 Controller exclusivity

**Question**: How is a single local controller made exclusive, and what would a second host additionally need?

**Owns**: HOST-02 "A target has at most one active controller across local and Actions hosts; only that controller may claim work or initiate protected effects, and a competing host defers without dispatching model work or changing job, PR, check, or merge state".

**Existing code**: The existing locks are narrower than target-wide exclusivity. The run lock is an advisory lock on a file named from the run path (`factory/bin/_validation_state.py:437-462`), so it excludes another holder of that same run file only; the creation lock serializes job creation only (`factory/bin/job:143-171`, EX-03, EX-04). A competing local process on the same run file is refused before dispatch (GAP-11, `factory/bin/_validation_state.py:449-451`). There is no controller identity or ownership record, nothing keys exclusivity to the target, and nothing spans hosts (GAP-10; ABSENT controller_id).

**Alternatives**:
1. Define a target-wide controller ownership record held under the local state root (keyed on the configured target, not on a run path) and test competing-controller deferral with a fake second controller on one host (PROP-06). Trade-off: proves local deferral and the shape of the record, but proves nothing across hosts.
2. Rely on the existing advisory locks only. Trade-off: no change, but those locks are per run file and per creation, so they do not establish that one controller is the only one acting on the target, there is no controller identity to defer to or to report, and no claim about a competing controller beyond "refused" is possible.
3. Adopt a shared broker or conditional-operation mechanism now. Trade-off: could address a second host, but it selects a mechanism that no evidence supports, so this record does not choose it.

**Recommendation**: Alternative 1 for the single local controller only. A competing controller defers with no model dispatch and no job, PR, check or merge mutation, shown with a fake second controller on one host. What a second host would additionally need is a second host, a shared ownership source that both hosts can read and update atomically, and a way to prevent an old controller's delayed effects (DR-06); none of that is selected. The cross-host part is NOT PROVABLE FROM OFFLINE FIXTURES and remains blocked and UNKNOWN. Status reflects the local part only.

**Evidence needed**: Offline fixtures: a fake competing controller on one host defers with zero model dispatch and zero job, PR, check and merge mutation; the ownership record cannot be claimed twice; an unowned or unreadable ownership record fails closed. Evidence that only a second host could supply: that two real hosts cannot both act, which requires two hosts and cannot be produced offline.

**Status**: PROPOSED

**Second host**: NOT PROVABLE FROM OFFLINE FIXTURES. Cross-host exclusivity needs a second host, so it is not claimed and no mechanism is selected.

### DR-06 External-effect fence

**Question**: What must an external-effect fence do, and which candidate mechanisms are explicitly not one?

**Owns**: HOST-02 "State revision/CAS alone is not an external-effect fence" and "Timeout, lease age, or heartbeat loss does not authorize takeover".

**Existing code**: No revision compare-and-set was found; an effect is ordered behind a durable reservation under a same-host lock, which is not an external fence (GAP-14, `factory/bin/_nominated_runner.py:321-336`, EX-09; ABSENT compare-and-swap). No lease, heartbeat or takeover path exists and an expired poll deadline ends BLOCKED rather than transferring authority (GAP-15, MET by absence, `factory/bin/_nominated_runner.py:801-806`); Phase 8 must keep it so. There is no fencing of a previous dispatch path (GAP-17; ABSENT fencing).

**Alternatives**:
1. Define the fence by its obligations only: before any transfer of authority (to another host, or to a restarted or replacement controller on the same host) it must exclude the old dispatch path and delayed or escaped requests from landing, and be observable to the reconciler; leave the mechanism open. Trade-off: honest and testable as a contract, but selects nothing.
2. Treat a state revision or CAS as the fence. Trade-off: simple, but a revision protects the state record and not an effect already in flight at an external system, so a delayed request can still land.
3. Treat a lease, a timeout or heartbeat loss as the fence. Trade-off: time-based and easy, but a slow or partitioned controller may still act, so expiry proves nothing about the old path.
4. Adopt a broker, a sole executor or a provider-conditional operation. Trade-off: could provide real exclusion, but no evidence qualifies any of them here and selecting one is outside this phase.

**Recommendation**: Alternative 1 for the contract, with Alternatives 2 and 3 rejected as fences. By D-07 a state revision or CAS is not an external-effect fence, a lease is not an external-effect fence, a timeout is not an external-effect fence and heartbeat loss is not an external-effect fence; none of them is authority to take over. That negative part is RESOLVED by D-07. The positive part, a mechanism that excludes the old dispatch path and delayed requests across hosts, is UNRESOLVED and Alternative 4 is not selected. Locally, the contract can be exercised with a fake: no transfer happens unless the fake reports the old path excluded, and this applies to every authority transfer, including a same-host restart or replacement controller (see DR-11); a local replacement is not exempt. Where exclusion cannot be established, the transfer does not happen and recovery stays blocked.

**Evidence needed**: Offline fixtures: a revision change alone grants no effect authority; neither a timeout nor lease age nor missing heartbeat transfers authority or permits replay; a fake fence reporting "not excluded" blocks transfer. Evidence missing: a qualified mechanism and proof that an escaped or delayed effect cannot land after transfer, which needs a second host and the external system; this is not provable from fakes.

**Status**: UNRESOLVED. The positive cross-host fence has no evidence; only the non-fence statements are settled (by D-07).

**Second host**: NOT PROVABLE FROM OFFLINE FIXTURES. Any cross-host fence is not claimed and stays UNKNOWN.

### DR-07 Ambiguous-effect handling

**Question**: What happens to an effect whose outcome is not confirmed?

**Owns**: HOST-02 "ambiguous effects are not blindly replayed" and the INTAKE-01 rule to remain paused with UNKNOWN when in-flight outcomes are not confirmed.

**Existing code**: Locally, a recorded create, an interrupted action, a reserved launch and an interrupted merge are refused or reconciled by read-back and not replayed (GAP-16 MET, EX-06, EX-09, EX-10); an uncertain outcome moves the run to BLOCKED and refuses further proposals (EX-08, `factory/bin/_validation_state.py:335-344`); a scenario result starts as UNKNOWN (`factory/bin/_validation_state.py:245-246`, GAP-08); cancellation is refused once later work may have started (EX-14). The inventory limits these to a local, single host, and the grant test for merge replay is cited by name only.

**Alternatives**:
1. Never replay or cancel an ambiguous effect; UNKNOWN stays UNKNOWN until authoritative reconciliation by read-back produces a confirmed outcome; keep the existing local behavior as the contract. Trade-off: safest and already how the code behaves locally, but the job can stay paused until a human or an authoritative read resolves it.
2. Replay with an idempotency key after a timeout. Trade-off: faster recovery, but it is a blind replay and violates D-07.
3. Cancel the in-flight operation on uncertainty. Trade-off: appears safe, but a blind cancel is also forbidden by D-07 and may itself be ambiguous.

**Recommendation**: Alternative 1. The no-blind-replay, no-blind-cancel and UNKNOWN-stays-UNKNOWN policy is settled by D-07 (no blind cancel or replay) and D-06 (remain paused with an explicit UNKNOWN when reconciliation cannot establish an outcome): no timeout, retry or restart converts UNKNOWN to success or failure. That policy is what this decision's RESOLVED status covers. Using authoritative read-back as the way a confirmed outcome is established is not settled by D-06 or D-07; it is the existing local practice for the interrupted merge (EX-10) and is proposed here as the reconciliation mechanism for the new nomination and attempt records (DR-01, DR-10), so it is a PROPOSED mechanism under a RESOLVED policy, listed in Open Items. If read-back is unavailable or ambiguous the effect stays UNKNOWN and paused.

**Evidence needed**: Offline fixtures: for each effect class, a fake returning an ambiguous result leaves the job paused and UNKNOWN with no second dispatch; restart does not replay; reconciliation by read-back with a confirmed result lets the job continue only per DR-11; unavailable or ambiguous read-back leaves UNKNOWN; the existing uncertain-action and interrupted-merge tests continue to pass. What the authoritative read-back returns from real GitHub is not proven by fakes and is not claimed.

**Status**: RESOLVED. This status covers the policy only, settled by D-07 and D-06 (Phase 04 locked decisions); the read-back reconciliation mechanism is PROPOSED and not covered by it. Phase 8 supplies the offline evidence.

**Second host**: NONE. The behavior is the same on one host; cross-host reconciliation is under DR-11.

### DR-08 Bounded concurrency and failure isolation

**Question**: What are the concurrency bounds, and how are a single job's failure and a shared-authority or repository-safety failure treated differently?

**Owns**: HOST-02 "Per-controller concurrency is bounded and defaults to one; job failures do not stop unrelated jobs, while shared authority or repository-safety failures pause affected jobs" (the per-controller concurrency clause).

**Existing code**: The cap is read from configuration and the checked-in value is 1; pending intents and held jobs count against it (GAP-12 MET, `factory/bin/job:88`, `factory/bin/job:383-392`, `factory/config.json:2`, EX-02, EX-01). The inventory marks the clause MET for that configured value; this record does not claim a code-level default beyond it. Jobs hold separate locks and only non-terminal, non-waiting jobs count (`factory/bin/job:359-373`); a failed action blocks its own run; no code read separates job-local failures from shared-authority failures to pause other jobs (GAP-13, partial).

**Alternatives**:
1. Keep the configured cap with default one and add an explicit classification of failure scope: a job-local failure blocks only that job (failure isolation), while a shared-authority or repository-safety failure (for example loss of the controller's own authority, or a safety signal about the repository) pauses all affected jobs. Phase 8 declares the finite bounds in its plan. Trade-off: small and testable, but the shared-authority class must be defined narrowly or it pauses too much.
2. Keep today's behavior (jobs fail independently, no shared pause). Trade-off: no change, but a shared-authority failure would let unrelated jobs keep acting.
3. Pause every job on any failure. Trade-off: very safe, but it violates job-failure isolation and stalls unrelated work.

**Recommendation**: Alternative 1. Defaults stay at one. The finite bounds Phase 8 must declare are: the per-controller concurrency limit (default one, no unbounded setting), the set of failure kinds that count as shared-authority or repository-safety pauses, and the number of jobs a single controller may pause or hold at once. Those values are declared by the Phase 8 plan, not chosen here.

**Evidence needed**: Offline fixtures: an admission at the cap is refused before an intent is written; a job-local failure leaves an unrelated job eligible within the limit (isolation); a shared-authority or repository-safety signal pauses the affected jobs and resumes only per DR-11; the declared limits are exercised at and beyond the boundary. Nothing here depends on a second host or on live evidence.

**Status**: PROPOSED

**Second host**: NONE.

### DR-09 State genesis and divergence

**Question**: How is state created exactly once, never silently recreated after loss, and paused when records diverge?

**Owns**: HOST-02 "state genesis is explicit and never silently recreated after divergence or loss".

**Existing code**: A missing or invalid run record raises instead of being recreated; `new_run` builds a run with a fresh random id and no genesis record; divergence is not modeled (GAP-20, `factory/bin/_validation_state.py:413-426`, `factory/bin/_validation_state.py:228-252`; ABSENT genesis, diverg). Retired job numbers, issues, retry lineages and admission runs are pinned and refused (EX-12, `factory/bin/_validation_state.py:128-147`).

**Alternatives**:
1. Record genesis explicitly: one sole genesis record per state root, created only by an explicit action, never by a fallback path; on loss of the record or on a mismatch between local records, pause affected jobs and require explicit action (PROP-08). Trade-off: provable with local files, but it covers only what one host's files can show.
2. Rely on the existing refusal to load a missing record. Trade-off: no new code, but genesis is implicit, and a recreated or competing record is not detectable as divergence.
3. Establish a shared canonical state source for both hosts. Trade-off: it is what cross-host divergence needs, but it selects a shared-state substrate that no evidence supports here.

**Recommendation**: Alternative 1 for local files. Divergence between the genesis record, the nomination records (including the tombstone store of DR-01) and the job records pauses affected jobs rather than choosing a winner. Divergence between two hosts' states would need a shared canonical source, which is not selected; that part is NOT PROVABLE FROM OFFLINE FIXTURES.

**Evidence needed**: Offline fixtures: initialization writes one genesis record and refuses a second or a competing one; deleting or corrupting the genesis record pauses rather than recreating; mismatched records pause; retired pins still hold. Evidence only a second host and a shared source could supply: that two hosts reach the same genesis and detect divergence between them.

**Status**: PROPOSED

**Second host**: NOT PROVABLE FROM OFFLINE FIXTURES, for divergence between hosts and the shared canonical source; the local-file part is provable offline.

### DR-10 Late-write quarantine and unique attempt identities

**Question**: How is each attempt uniquely identified, how is reuse refused, and how is a result that arrives after a transfer or pause quarantined?

**Owns**: HOST-02 "Publication attempts have unique identities; late writes are quarantined".

**Existing code**: Each controller action has a random id (EX-07), each create attempt a random attempt id in a marker that is never unlinked, and each launch claim is named by run and action id (GAP-18, `factory/bin/_validation_state.py:268-289`, `factory/bin/_nominated_grant.py:600-628`, `factory/bin/_nominated_runner.py:310-318`); a launch reserves once per action (EX-09). The push and pull-request publication paths were not read and are not claimed. Nothing isolates a write that lands after authority moved; the nearest code never removes a spent marker (GAP-19, `factory/bin/_nominated_grant.py:569-598`; ABSENT quarantine).

**Alternatives**:
1. Construct each attempt identity from the nomination record id, the action id and a monotonically increasing attempt number plus a random component; refuse reuse of any spent identity; define quarantine as an explicit stored state for any result carrying a spent or unknown identity or arriving after a pause or transfer, which cannot advance authoritative state (PROP-07). Trade-off: explicit and testable, adds a state and a record per attempt.
2. Keep today's random ids and treat late writes as an implied refusal. Trade-off: no change, but there is no named state, and a late write is not distinguishable from an ordinary refusal.
3. Discard late writes silently. Trade-off: simple, but it destroys evidence and hides an escaped effect.

**Recommendation**: Alternative 1. A quarantined result is retained for reconciliation (DR-07, DR-11) and never advances job, PR, check or merge state by itself. This applies to a same-host restart or replacement as well: the previous controller's in-flight attempt identities are spent at takeover, so a delayed result that arrives later is quarantined. Locally this can be exercised with fakes. A write that lands after a real cross-host transfer depends on the fence of DR-06 and is NOT PROVABLE FROM OFFLINE FIXTURES.

**Evidence needed**: Offline fixtures: two permitted attempts get distinct stable identities; reconciliation does not start another attempt; reuse of a spent identity is refused; a result arriving after a pause is stored in quarantine and does not advance authoritative state. Evidence only a second host could supply: that a delayed write from a real previous host is excluded or quarantined after transfer.

**Status**: PROPOSED

**Second host**: NOT PROVABLE FROM OFFLINE FIXTURES, for late writes across a real transfer; the single-host part is provable.

### DR-11 Recovery gating

**Question**: When may a paused, interrupted or restarted job continue after any transfer of authority (a restart, a replacement controller on the same host, or another host), and which recovery steps are local versus cross-host?

**Owns**: HOST-02 "Recovery remains BLOCKED until the previous dispatch path is fenced, delayed effects cannot land after transfer, and in-flight effects are reconciled", and the INTAKE-01 resume and pause entry and exit rules (D-05, D-06).

**Existing code**: An unconfirmed publication or merge operation refuses further effects (`factory/bin/job:354-356`, GAP-08), an uncertain outcome moves the run to BLOCKED (EX-08), and recovery of an unpublished intent ends BLOCKED and requires a fresh nomination (EX-16, `factory/bin/_nominated_runner.py:691-731`, GAP-07). Local recovery confirms or closes the exact consumed intent under the run lock; there is no transfer and no fencing of a previous dispatch path (GAP-17, `factory/bin/_nominated_runner.py:695-700`). No eligibility-loss trigger exists, so the pause, reconcile and fresh-nomination path is reached only through the unpublished-intent case (GAP-07). Resume is gated by operation state, not by a re-established nomination (GAP-08).

**Alternatives**:
1. Gate recovery on every authority transfer, not only a cross-host one: a restart, a replacement controller on the same host, or a controller on another host. The conditions are that every in-flight effect is reconciled to a confirmed outcome, that no automatic takeover occurs, and that the previous dispatch path is excluded. For a same-host replacement, exclusion means the replacement acquires the target-wide ownership record (DR-05) and the run lock without contention (the run lock stays held while any inherited copy of its descriptor remains, so a surviving worker blocks acquisition) and every in-flight attempt identity of the previous controller is marked spent so that a late result is quarantined (DR-10); for another host it means the fence of DR-06. A lock cannot show that a request already sent to the external system can no longer land, so for any in-flight effect whose outcome only read-back can establish the job stays UNKNOWN and recovery stays blocked until read-back confirms an outcome, with any later-arriving result quarantined. If exclusion cannot be established, local recovery stays blocked; it is never assumed. no automatic takeover occurs, a shared-authority or repository-safety pause is left only when the conditions are cleared, recovery attempts per job are bounded by a finite declared limit that persists across restart (beyond it the job stays paused and blocked until a maintainer acts, so recovery is never an unbounded loop), and the job is explicitly resumed. A distinct fresh eligible nomination resumes the same paused job per D-06, from the last confirmed step, and creates no second job. Trade-off: strict, and a job may remain paused for long, but it can be shown locally.
2. Auto-resume on the next successful heartbeat or when permission returns. Trade-off: fast, but it contradicts D-06 (restored permission alone is not a nomination) and D-07.
3. Allow another controller to take over after a timeout. Trade-off: availability, but it is exactly the takeover that D-07 forbids.
4. Exempt a same-host restart from the exclusion requirement and fence only cross-host transfers. Trade-off: simpler local recovery, but a restarted or replacement local controller can meet a surviving worker or a delayed request just as a remote one can, and the existing code itself treats an inherited run-lock descriptor as coordination and never as authorization (`locked_run`); rejected, and it is inconsistent with AC-307, which requires exclusion before any transfer.

**Recommendation**: Alternative 1. Local steps (provable offline): reconcile every in-flight effect by read-back, keep UNKNOWN as UNKNOWN (DR-07), require a distinct fresh eligible nomination (DR-01 to DR-04), resume the same job from the last confirmed step, refuse automatic takeover, require ownership and run-lock acquisition without contention and spend the previous controller's attempt identities on every same-host restart or replacement, and keep recovery blocked when local exclusion cannot be established. Cross-host steps: fencing the previous dispatch path on another host and ensuring delayed effects cannot land after transfer depend on DR-06 and are NOT PROVABLE FROM OFFLINE FIXTURES; until a fence exists recovery across hosts stays BLOCKED. Even locally, "delayed effects cannot land after transfer" is not guaranteed for a request that already left the host; the design answer is UNKNOWN plus block plus quarantine, not a claim. Status covers the local part; the cross-host part is not decided.

**Evidence needed**: Offline fixtures: a paused job does not continue while any in-flight outcome is UNKNOWN; reconciliation to confirmed outcomes plus a distinct fresh eligible nomination resumes the same job; restored permission or reuse of the original request alone does not; a fake that reports the old path not fenced keeps recovery BLOCKED; no code path takes over automatically; a same-host replacement meeting a surviving worker (a fake holder of the run lock or an inherited descriptor) defers and recovery stays blocked; after a same-host restart a delayed result from the previous controller's attempt is quarantined and no effect is replayed; a same-host restart where exclusion cannot be established stays blocked; recovery attempts stop at the declared limit, the count persists across a restart and beyond the limit the job stays paused and blocked. Evidence only a second host could supply: that a previous dispatch path is really excluded and delayed effects really cannot land after transfer.

**Status**: PROPOSED

**Second host**: NOT PROVABLE FROM OFFLINE FIXTURES, for fencing a previous dispatch path and delayed effects after a real transfer; the local reconcile-and-resume gating is provable.

### DR-12 Bounded retries

**Question**: What retry limit applies, to which failures, and how does it survive restart?

**Owns**: the bounded-retry obligation ("bounded retries") in the Proof obligations text of REQUIREMENTS.md, which applies to INTAKE-01 and HOST-02.

**Existing code**: The ordinary check poll is bounded by granted reads and seconds and is never replayed (EX-11, `factory/bin/_nominated_runner.py:810-840`), and the launch reservation is single-use (EX-09). There is no general retry budget for nomination or effect attempts (GAP-22).

**Alternatives**:
1. Declare a finite retry limit, applied only to confirmed pre-dispatch failures (the effect demonstrably did not occur), counted in the durable nomination or attempt record so that restart does not reset it, with an ambiguous effect never retried and handled by DR-07. Trade-off: safe and testable, but it needs a clear test for "confirmed pre-dispatch failure" versus UNKNOWN.
2. Retry any failure up to a limit. Trade-off: simple, but retrying an ambiguous effect is a blind replay and violates D-07.
3. No retries at all. Trade-off: safest, but a transient confirmed pre-dispatch failure then needs a fresh nomination every time.

**Recommendation**: Alternative 1. A confirmed failure is one where authoritative evidence shows the effect did not take place (for example the request was refused before dispatch); anything else is UNKNOWN and not retried. The counter persists across restart and is not reset by it; reaching the limit refuses another retry. Phase 8 declares the number; this record does not choose it.

**Evidence needed**: Offline fixtures: a confirmed pre-dispatch failure is retried up to the declared limit and then refused; an ambiguous result is never retried; a restart mid-sequence keeps the count; reconciliation does not consume a retry or start another attempt. Whether real GitHub failures can be reliably classified as confirmed pre-dispatch is not provable from fakes.

**Status**: PROPOSED

**Second host**: NONE.

### DR-13 Bounded wake-up-only reconciliation

**Question**: How are durable nominations used as wake-up hints without granting authority, how does a queued nomination reach a claimed controller and get processed, and how is the reconciliation bounded?

**Owns**: HOST-02 "Durable nominations use bounded, wake-up-only reconciliation; wake-up never grants controller authority" (the wake-up sentence), and the INTAKE-01 obligation that a nomination for queued processing follows the same authority, deduplication, controller-claim and lifecycle rules as an explicit request (the handoff from a queued nomination to a claimed controller).

**Existing code**: There are no durable nominations and no wake-up; the nearest code is the label-driven queue listing run on demand, which must not change (GAP-21, `factory/bin/job:1101-1157`; ABSENT wake). The queue listing is v0.1 behavior outside this design. Admission today is a manual controller run (OM-04, GAP-23).

**Alternatives**:
1. Treat a durable nomination as a hint only, and let a bounded reconciliation pass be run only by a controller that already holds the claim (DR-05). A wake-up from anywhere merely asks the controller to run a pass; a pass invoked without the claim does nothing. The claim-holding controller reads at most a declared number of queued nominations per pass in a fixed order, and for each one re-validates it (the DR-02 re-fetch-and-match, the DR-03 edit check and the DR-04 eligibility check) and then admits it through the same admission path as an explicit request (DR-01 record, intent, job), subject to the concurrency bound (DR-08). The wake-up itself never claims, never dispatches and is harmless when duplicated or lost (PROP-09). Trade-off: safe and bounded, and queued processing has an authorized path, but latency depends on the pass schedule and the claim-holder must exist.
2. Let a wake-up start work directly. Trade-off: fast, but a wake-up would carry authority, which HOST-02 forbids.
3. Unbounded scan of all nominations. Trade-off: complete, but unbounded work and unbounded exposure.
4. Hint-only passes that never admit anything, so queued nominations are processed only when a maintainer re-nominates. Trade-off: trivially safe, but a queued nomination would never be processed, which does not meet INTAKE-01's queued processing.

**Recommendation**: Alternative 1. Controller authority comes only from the controller claim (DR-05) and eligibility (DR-04), never from a wake-up. The handoff is: durable nomination record (queued) to a bounded pass by the claim-holder, to re-validation, to admission through the normal path, to a job, to processing under the same lifecycle and evidence rules. Ordering and fairness: nominations are considered oldest first by the durable sequence in which their records were written (ties broken by comment id), a nomination that cannot be admitted because the concurrency bound is reached stays queued and is not consumed, and an older queued nomination is never skipped in favor of a newer one for the same capacity; a nomination that waits longer than the admission window of DR-01, or fails re-validation, becomes invalid and needs a fresh comment, so queueing is bounded rather than unbounded. A lost wake-up is recovered by the next bounded pass; a duplicated wake-up is idempotent by DR-01. The reconciliation bound (nominations per pass, passes, and scan time) and the admission window are declared by Phase 8.

**Evidence needed**: Offline fixtures: a wake-up with no controller claim dispatches nothing and changes no job, PR, check or merge state; a duplicated wake-up is a no-op; a lost wake-up leaves the nomination for a later bounded pass; the pass stops at the declared bound; a wake-up for an invalid nomination (edited, deleted, ineligible) grants nothing; end to end, a durable queued nomination is discovered by a bounded pass of the claim-holding controller, re-validated, admitted exactly once as a job and processed up to its first protected effect, with the permission and edit checks of DR-03 and DR-04 applied; two queued nominations are admitted oldest first and, with concurrency one, the second stays queued until the first job is terminal; a queued nomination older than the admission window is invalid and is not admitted. How real events are delivered, duplicated or lost by GitHub is not proven by fakes.

**Status**: PROPOSED

**Second host**: NONE. A wake-up from another host is just a hint; the authority question is DR-05 and DR-06.

## Open Items for Maintainer Review

PROPOSED and UNRESOLVED decisions, with the single question for each. Nothing here is an approval; neither Gate A nor Gate B is granted by answering them.

| ID | Status | Single question for the maintainer |
|----|--------|-------------------------------------|
| DR-01 | PROPOSED | Accept a durable nomination record keyed on repository, issue and comment id, kept beside the intent record, with a minimal tombstone of consumed request identities that outlives the full record and a fail-closed admission window, so an old delivery cannot create another job? |
| DR-02 | PROPOSED | Accept treating the event payload as untrusted and requiring an authoritative re-fetch whose comment id, author, repository, issue number and body match the event before admission, binding the re-fetched values (authenticating real deliveries stays UNKNOWN and live-only)? |
| DR-03 | PROPOSED | Accept re-fetch and compare before start, before resume and before every later protected effect (deletion treated the same) instead of relying on edit events? |
| DR-04 | PROPOSED | Accept one shared checkpoint immediately before each protected remote effect (launch, push, pull-request creation, any check or status publication, merge) rather than only the launch boundary, with the live check-to-effect race left UNKNOWN? |
| DR-05 | PROPOSED | Accept a local controller ownership record with fake-competitor deferral, with cross-host exclusivity explicitly left unclaimed? |
| DR-06 | UNRESOLVED | Accept that only the non-fence statements are settled and the positive fence stays open, with no mechanism selected, until a second host and evidence exist? |
| DR-08 | PROPOSED | Accept default one with job-local versus shared-authority or repository-safety failure classes, with the numeric bounds declared by the Phase 8 plan? |
| DR-09 | PROPOSED | Accept an explicit local genesis record with pause on loss or divergence, leaving a shared canonical source out of scope? |
| DR-10 | PROPOSED | Accept explicit attempt identities and a stored quarantine state for late writes, with cross-host late writes left unclaimed? |
| DR-11 | PROPOSED | Accept the recovery gate on every authority transfer including a same-host restart (reconcile, no takeover, previous path excluded or recovery stays blocked), with local reconcile-and-resume provable offline and cross-host recovery staying BLOCKED? |
| DR-12 | PROPOSED | Accept a finite retry limit applying only to confirmed pre-dispatch failures and persisting across restart, with the number declared in Phase 8? |
| DR-13 | PROPOSED | Accept wake-up as a hint that only asks a claim-holding controller to run a bounded pass that re-validates and admits queued nominations oldest first through the normal path, with the bounds and admission window declared in Phase 8? |

DR-07's policy (no blind replay or cancel; UNKNOWN stays UNKNOWN) is RESOLVED by D-07 and D-06 and needs no decision, only confirmation that the wording matches the locked decisions. One question remains for its proposed mechanism: accept authoritative read-back as the way a confirmed outcome is established for the new nomination and attempt records (not settled by D-06 or D-07)?
