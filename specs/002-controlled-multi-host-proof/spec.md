# Controlled Multi-Host Proof — Specification

## Scope and Constraints

Phase 04 is design and readiness only. v0.2 targets one configured GitHub.com repository. v0.1 is the completed scoped local CLI proof; v1.0 is reserved for the fully working release. The v0.2 issue-comment runtime is separate from the v0.1 chat slash-command queue drain. v0.1 does not interpret issue comments as nominations.

Phase 05 is an isolated local fixture slice, subject to explicit Gate A after plan review. Phase 06 is optional and requires separate Gate B and readiness evidence. Neither phase authorizes product or live changes from this specification. The Phase 05 dashboard deliverable remains a sanitized projection contract only. The [model settings supplement](#single-operator-model-settings-supplement) is separate from that baseline and requires the distinct Model Settings Gate A.

The Phase 05 plan must declare the fixture clock, fixture ID format, and finite limits for concurrency, retries, local audit retention, and wake-up reconciliation. Tests must exercise those limits; the plan must not treat fixture choices as live configuration. Dashboard fixtures check the projection and badge states, not a rendered UI.

## Acceptance Criteria

AC-01: D-01/D-02/D-03 — Accept only a newly created `issue_comment` on the configured target issue with exact body `/factory run`. Reject a payload when `issue.pull_request` is present. Bind stable repository, issue, comment, and actor IDs to GitHub event provenance. Require both current write/maintain/admin permission and configured allowlist membership. Deny on uncertain eligibility; record only a bounded local audit rejection, with no issue denial comment.

AC-02: D-04/D-05/D-06 — Deduplicate by durable request identity and do not create a second active job for the issue. After a terminal job require a fresh eligible comment. After a permission-loss pause, resuming the same job requires a newly created, exact `/factory run` issue-comment nomination, distinct from the original request and currently eligible under D-01/D-02. This resume nomination authorizes continuation of the same paused job; no second active job is created. Restored permissions alone or reuse of the original request is insufficient. Edits, deletions, reactions, and labels confer no authority; re-fetch the original request before start or resume and invalidate it if edited or deleted. Re-check eligibility before each protected effect; pause future effects on loss and reconcile dispatched effects. Resume the same paused job from the last confirmed step only after every in-flight effect has a confirmed outcome. Otherwise remain paused with UNKNOWN and do not replay the uncertain operation; block any effect whose permission cannot be bound.

AC-03: D-07 — At most one active controller per target; bound per-controller concurrency, defaulting to one. A competing host defers without model dispatch or job, PR, check, or merge mutation. An isolated job failure does not stop unrelated jobs; shared-authority or repository-safety failure pauses affected jobs. Explicitly handle genesis and divergence. Fence old dispatch before transferring control, exclude delayed effects, record unique attempt identities, quarantine late writes, and reconcile in-flight operations. Bound retries; do not blindly cancel or replay ambiguous effects or infer authority from CAS, timeout, lease age, heartbeat loss, or Actions concurrency. Durable nominations are bounded wake-up-only hints and confer no authority.

AC-04: Both hosts preserve job lifecycle, exact PR-head checks, independent review, and policy-compliant merge. Stale-head evidence cannot satisfy the gate. The sanitized projection identifies the host and distinguishes successful-empty from stale or unavailable source reads. Collector sync age is separate from job liveness. Live parity requires target-specific evidence.

AC-05: D-08 — A heartbeat no more than five minutes old is live. An older heartbeat is STALE; no heartbeat is UNKNOWN.

AC-06: D-09 — Keep last-known stage visible; neither a stale nor a missing heartbeat implies failure or completion, or permits takeover or replay.

AC-07: D-10 — Keep heartbeat age separate from source-refresh age. Show a stale-source badge when the latest successful source refresh is older than five minutes. A recent cached heartbeat cannot make stale source data current.

AC-08: Report a separate PASS, FAIL, SKIP, or UNKNOWN for every case in Offline Fixture Scenarios. Skipped, unexecuted, or ambiguous behavior is not PASS. Local fixtures do not establish live guarantees.

### Offline Fixture Scenarios

| Scenario | Expected behavior for PASS |
|---|---|
| Nomination provenance | Admit only a created, exact command with matching target and attributable actor. |
| Deduplication | Redelivery or a second comment during an active job creates no second run. |
| Edited-request invalidation | A changed original request cannot start or resume work; no protected effect dispatches. |
| Deleted-request invalidation | A missing original request cannot start or resume work; no protected effect dispatches. |
| PR-comment rejection | Presence of `issue.pull_request` rejects even an exact command. |
| Permission denial | An ineligible role or missing allowlist membership yields only a bounded local audit rejection. |
| Permission uncertainty | Unavailable or ambiguous permission evidence denies the request with no issue comment. |
| Fresh nomination after terminal completion | Only a fresh eligible comment may create a new job. |
| Pause on permission loss | Block future effects and reconcile dispatched effects without dispatching replacements. |
| Fresh authorized resume | A distinct, newly created eligible resume nomination, submitted as an exact `/factory run` comment separate from the original request, authorizes continuation of the same paused job; no second job is created. Resume at the last confirmed step only after every in-flight outcome is confirmed, otherwise remain paused with UNKNOWN and do not replay. |
| UNKNOWN outcome | The job stays paused and does not replay or replace the uncertain effect. |
| Unbound effect permission | No protected effect dispatches. |
| Bounded retry | Refuse another retry at the declared limit, without resetting it on restart. |
| Unique attempt identities | Separate permitted attempts have distinct stable IDs; reconciliation does not start another attempt. |
| Late-write quarantine | A late result cannot advance authoritative state. |
| Controller contention | The competing host defers with zero model dispatch and zero job/PR/check/merge mutations. |
| Stale revisions | Refuse the stale write without authority transfer. |
| State genesis | Initialize from one authoritative fixture record, without overwriting a competing genesis. |
| State divergence | Pause rather than silently selecting or overwriting a competing record. |
| CAS-only handoff refusal | A revision change alone grants no effect authority. |
| Ambiguous-effect replay refusal | No blind replay or cancellation occurs. |
| Timeout and heartbeat takeover refusal | Neither signal grants takeover or transfers authority. |
| Job-failure isolation | An unrelated job remains eligible to progress within the controller limit. |
| Shared-authority pause | Shared-authority or repository-safety uncertainty pauses affected jobs. |
| Wake-up-only reconciliation | Honor the declared reconciliation limit; the hint grants no dispatch or takeover authority. |
| Stale-head evidence | Evidence for a different SHA cannot satisfy the gate. |
| Successful-empty | A successful empty source read is not stale or unavailable. |
| Stale source | The stale-source badge remains visible despite a recent cached heartbeat. |
| Unavailable source | The failed source read is explicitly unavailable, not represented as successful-empty. |
| Active-job liveness | A recent heartbeat is live; missing heartbeat is UNKNOWN, independently of source status. |
| Five-minute heartbeat and source boundary | Exactly five minutes is within the limit; older heartbeat is STALE and older successful source refresh is badged independently. |
| Last-known stage | Keep the last reported stage without inferring completion, failure, or authority. |
| v0.1 regression isolation | The existing regression suite passes with the v0.2 path inactive; merely having the fixture path present does not alter v0.1 routing. |

## Requirement Traceability

Status refers to final controlled acceptance in Phase 06; Phase 05 provides supporting fixture evidence only.

| Requirement | Acceptance criteria | Status |
|---|---|---|
| HOST-01 | AC-04–AC-08 | BLOCKED pending target evidence |
| HOST-02 | AC-02, AC-03, AC-08 | BLOCKED pending fencing and recovery evidence |
| INTAKE-01 | AC-01, AC-02, AC-08 | Pending controlled acceptance |

## Decision Traceability

| Decision | Locked decision | Source |
|---|---|---|
| D-01 | Created-only exact issue-comment nomination; event actor; labels discovery-only | 04-CONTEXT; AC-01 |
| D-02 | Current eligible repository role plus configured allowlist; uncertainty fails closed | 04-CONTEXT; AC-01 |
| D-03 | Bounded local rejection audit; no issue denial comment | 04-CONTEXT; AC-01 |
| D-04 | Duplicate active requests are idempotent; terminal restart requires a fresh eligible comment | 04-CONTEXT; AC-02 |
| D-05 | Re-check at each protected effect; pause on eligibility loss and reconcile dispatched operations | 04-CONTEXT; AC-02 |
| D-06 | A distinct newly created eligible resume nomination, submitted as an exact `/factory run` comment separate from the original request, authorizes resuming the same paused job; no second job is created. Require every in-flight outcome confirmed, otherwise stay paused with UNKNOWN and no replay | 04-CONTEXT; AC-02 |
| D-07 | Time, heartbeat, lease and CAS do not fence; no blind cancellation or replay | 04-CONTEXT; AC-03 |
| D-08 | Heartbeat live through five minutes; older STALE; missing UNKNOWN | 04-CONTEXT; AC-05 |
| D-09 | Preserve last-known stage; heartbeat loss grants no authority and implies no terminal result | 04-CONTEXT; AC-06 |
| D-10 | Separate source freshness from heartbeat; flag source older than five minutes | 04-CONTEXT; AC-07 |

## Alternatives and Evidence

| Decision area | Options and limits |
|---|---|
| HOST-01 | Normal `pull_request` workflow evidence can refer to the synthetic merge commit. Explicit-head commit status can bind to the head but still needs a policy-accepted publisher and trigger. The [hosted PR-creator design](#hosted-pr-creator-design) selects a candidate creator class only; the normal automatic trigger, exact-head check and branch-policy acceptance remain unproven. |
| HOST-02 | A broker/sole executor and provider-specific conditional operations are options, not selections. Neither revision/CAS nor Actions concurrency is an effect fence. Require evidence of exclusion of escaped/delayed effects before transfer and safe reconciliation; otherwise fail closed. |
| Intake | The permission-query identity and permission race remain unproven. A start-only check leaves later effects exposed; continuing after permission loss violates D-05; blindly cancelling in-flight work violates D-07. The selected design is pause future effects, reconcile, and require fresh authorized nomination subject to D-06. |
| Projection | Git ref, Actions artifact, or another verified shared-state source may be evaluated. No canonical source or collector identity selected. Require read-only collector permissions and sanitized provenance/freshness observations. |

## Security Coverage (ASVS Level 1)

This is design coverage, not certification. Unresolved high/critical security gaps remain readiness blockers.

| Surface | ASVS 5.0.0 category/control references | Design mitigation | Status | Evidence/source | Open high/critical blocker |
|---|---|---|---|---|---|
| event intake | V1, V2, V6, V8, V13, V16 | Treat payload as data; bind identity, exact command, permission, allowlist and bounded audit | OPEN | 04-RESEARCH; AC-01/02 | Permission-query identity and effect-bound eligibility |
| controller/dispatch | V2, V4, V8, V16 | Validate targeting, scope authority, pause unknown effects, sanitize evidence | OPEN | 04-RESEARCH; AC-02/03 | External-effect fence and reconciliation |
| collector/projection | V1, V2, V4, V8, V16 | Validate source, sanitize projection, separate collector authority and freshness | OPEN | 04-RESEARCH; AC-04–07 | Canonical state source and collector permissions |

## Evidence Boundary

Phase 04 has no mapped final-acceptance requirements. Phase 05 fixture results support review only; final controlled acceptance of HOST-01, HOST-02 and INTAKE-01 belongs to Phase 06. v0.1 evidence and grants are historical. The codebase maps could not be compared against a mapped commit and are not freshness evidence. D-05/D-06 are decided for this design in `04-CONTEXT.md`, subject to artifact review, not authority to implement or run live.

Never emit environment dumps, Git configuration, authentication output, or raw logs. Report only allowlisted, sanitized facts and fixed error categories; account and credential verification belongs to the operator or designated runner.

## Unresolved Blockers

HOST-01 remains BLOCKED on compliant publication identity, exact-head check and normal trigger. HOST-02 remains BLOCKED on a proven external-effect fence, old-dispatch exclusion and reconciliation of UNKNOWN effects. The readiness record names the unresolved principals and state-source evidence. INTAKE-01 remains pending controlled acceptance. Review authorizes neither Gate A nor Gate B.

## Proposed Phase 06 Prerequisite

The maintainer chose `jasonpanggit/software-factory-v2-sandbox`, base branch `main`, for v0.2 planning only. Its v0.1 policy and check history inform the design; they are not fresh v0.2 bindings or permission to access the target. Phase 05 supplied fixtures, not deployable cross-host controls. T005 verifies selected controls and cannot create them. The separate [prerequisite plan](../../.planning/phases/06-optional-controlled-live-proof/06-02-PLAN.draft.md) proposes offline implementation and qualification first, then a separately reviewed setup proposal. This adds no acceptance criteria, grants no access, and changes neither T005/T006 nor the historical readiness and proof reports.

**Controller candidate (AC-02/03/04).** Prefer one trusted dispatch boundary without automatic failover. CLI and Actions must use the same admission contract while each executes its own host lifecycle; waking a worker on the other host does not establish parity. The trusted maintainer operates both paths. A separate Copilot principal, PAT or launcher identity to restrict that maintainer's ordinary Copilot use is not a proof prerequisite. The boundary still must exclude competing **factory** instances and delayed effects: a non-owning factory instance must defer before using the model, and untrusted candidate code must not gain dispatch or unattended effect authority. Sharing a maintainer credential does not prove exclusivity for factory operations, make build inputs trusted, or justify handoff. Recheck effect-bound eligibility as before. The stronger maintainer credential-exclusion proposal is superseded as a design requirement, not reported as verified or deleted from earlier records.

**Recovery and projection (AC-02/03/04–07).** Before an operator-initiated handoff, including boundary restart, close the old generation to new and queued dispatch, exclude the old instance and its dispatch paths, and reconcile every sent request against authoritative evidence. Quarantine late results; neither a missing readback nor a not-merged PR proves a sent request did not take effect. UNKNOWN prevents transfer, resume and replay. Resume the same job only with fresh eligibility and confirmed outcomes. The boundary is the sole eligible writer of a candidate canonical journal; explicitly approve genesis and pause on divergence or untrusted writes. State revision/CAS orders state but cannot fence remote effects. The separately scoped collector reads only a validated, sanitized projection via trusted code, cannot reach admission or mutation authority, and preserves distinct source and heartbeat clocks. Neither the journal substrate nor collector principal is selected by this proposal.

**Required-check path (AC-04).** Preserve the normal Actions-produced required check under the sandbox's existing policy. The [hosted PR-creator design](#hosted-pr-creator-design) records the candidate creator and the evidence needed to qualify it. Independent exact-head review remains separate from check publication and merge authority.

**Evidence separation (AC-08).** Offline results are modeled only. They do not supply a deployable adapter or T005 bindings, replace T004, resolve legacy isolation, or authorize setup. Distinguish an unresolved fact suitable for narrowly scoped read-only qualification from a disqualified path or missing implementation. Any inspection, provisioning or indispensable no-model calibration needs an exact action-specific authorization and applicable entry evidence, distinct from T005, T006 and closure. After separately authorized setup, freeze and review a new readiness basis from actual selected bindings before any T005 decision. Remain blocked if any path cannot be evidenced under the approved scope.

### Hosted PR-creator design

For the hosted proof, keep the maintainer's existing PAT as the Copilot Requests/model credential and do not give it repository publishing permissions. Use a distinct, narrowly scoped PAT as the candidate credential for a trusted factory publisher to create an admitted PR in the planning sandbox, `jasonpanggit/software-factory-v2-sandbox`, targeting `main`. The two credentials may belong to the same operator; a second human account or GitHub App is not a requirement. This is a design choice, not verification of either token, its permissions or its effective identity in the hosted context. Verify the publisher token's supported type, repository scope and PR-write authority; verify branch-write authority separately if this path also pushes. Grant or change permissions only on this separate publisher credential, through a separately authorized action. Do not silently fall back to another identity.

The publisher token is held only by the trusted controller/publisher, outside model-worker configuration, job artifacts and candidate-controlled files. Workers request publishing through a typed, job-bound capability; the controller validates the admitted job, current stage, exact candidate commit and required evidence before it permits an allowlisted action. The capability is not an arbitrary command, API proxy or credential-bearing callback. The publisher token never enters the Copilot CLI/model worker or candidate-code/check process; those workers have no other publisher identity or direct publishing route. The publisher returns only a bounded outcome tied to that request. If a selected host cannot enforce credential exclusion, validate the capability and bind the effect, it refuses the write and the attempt remains blocked/UNKNOWN as appropriate. A shared job, environment allowlist or separate step alone does not demonstrate that boundary; qualify the actual host implementation before live use. A GitHub App remains an alternative, not a prerequisite. The workflow's `GITHUB_TOKEN` is not the PR creator for this path.

Retain native Actions as the required-check publisher. `factory-required-check` and Actions app `15368` are prior observations to revalidate, not current bindings. In a separately approved fresh qualification, bind the PR created with the separate publisher credential to its exact candidate head. Correlate it with an automatic `pull_request` run of the verified current workflow, its first attempt, and the corresponding successful required check at that exact head under normal protection. Require provider evidence linking the PR, workflow/run attempt and check; a successful checkout, a same-name check, a synthetic merge SHA or a historical local-runner PR is not sufficient. If the link is incomplete, the run needs manual approval or a rerun, or the existing policy cannot be satisfied, hold. Do not substitute a check or change policy to make it pass. Admitted work still requires independent exact-head review and policy-compliant merge authorization. See the [qualification sequence](tasks.md#hosted-pr-creator-design-decision).

## Single-Operator Model Settings Supplement

Use the maintainer's existing PAT with Copilot Requests permission as the intended model credential. Its supported type, effective authentication and model entitlements in the launch context remain runtime checks, not facts established by planning or a saved model ID. Keep the PAT in the existing secret-handling path; it must not reach the UI, saved settings, job artifacts, logs, or processes or steps executing candidate code. It is not the hosted publisher credential and must not carry repository publishing permissions. The hosted publisher uses a distinct credential under the separate [hosted PR-creator design](#hosted-pr-creator-design); this decision grants no publishing authority and changes no check or review rules.

| Criterion | Required behavior |
|---|---|
| MS-AC-01 — Operator settings | A loopback-only **Model Settings** page shows and saves exact Copilot model IDs for factory-launched workers: normal intake/spec-writer/builder/approver, code reviewer by existing low/medium/high risk, and UX/UI/security reviewers by existing surface; nominated jobs show intake/spec-writer/builder/code reviewer/approver independently. Use `factory/config.json` as the settings source. Preserve unrelated settings; refuse invalid and stale updates. The job projection remains read-only. The settings view does not run jobs or expose credentials. |
| MS-AC-02 — Profile and model are separate | Keep each `.agent.md` as the role definition. The managed launch selects the profile and passes the exact pinned model explicitly; saving does not edit the profile. This slice does not launch or remap the orchestrator: the operator starts it with the normal CLI model selection. The page accepts explicit IDs and marks them unverified; model catalog discovery is deferred. A configured ID or an emitted argument is not proof of access or of the effective model. If the exact choice cannot be honored or verified in a managed launch, report the blocker and do not advance on it or silently fall back to Auto, frontmatter or another model. |
| MS-AC-03 — Stable job policy | Pin the complete worker policy at job creation, before intake, including stage defaults, code-by-risk routes and surface defaults used after ACCEPT. Subsequent settings saves apply to new jobs, not active or paused jobs, retries of a started attempt, or historical proof. A resumed job with no trustworthy old mapping cannot adopt current defaults silently. Resolve a complete `nominated_models` map first, otherwise use `single_issue_model` for all five roles; refuse missing or invalid nominated policy. An existing scalar approval remains valid only under its original scope and only when all five pinned values equal its original model. A different per-role policy needs authorization and evidence bound to its actual role/model pairs. |

See [the offline tasks](tasks.md#proposed-offline-model-settings-plan) for the separate implementation and verification scope. These criteria do not add cases to T004, satisfy HOST-01 or HOST-02, or change T005/T006.
