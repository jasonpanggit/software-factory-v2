# Controlled Multi-Host Proof — Sequenced Tasks

Phase 04 is documentation only. T001–T004 are Phase 05 offline fixture tasks subject to the original Phase 05 Gate A. T005–T006 are optional Phase 06 evidence tasks, conditional on separate Gate B and applicable readiness evidence; do not execute either gate from this list. Those tasks do not alter the v0.1 path or add a UI. The supplement below proposes a distinct Model Settings Gate A.

## Acceptance-Criteria Traceability

| Acceptance criterion | Tasks | Decisions or evidence |
|---|---|---|
| AC-01 | T001, T006 | D-01/D-02/D-03; event and permission provenance |
| AC-02 | T001, T002, T006 | D-04/D-05/D-06; durable request and effect reconciliation |
| AC-03 | T002, T005, T006 | D-07; controller deferral and fence evidence |
| AC-04 | T003, T005, T006 | Exact-head evidence, host parity and collector projection |
| AC-05 | T003, T006 | D-08; heartbeat boundary |
| AC-06 | T003, T006 | D-09; last-known stage |
| AC-07 | T003, T006 | D-10; independent source age |
| AC-08 | T004 | Offline fixture outcomes and v0.1 isolation |

## Requirement Traceability

Status refers to final controlled acceptance, not to completion of Phase 05 fixture work.

| Requirement | Tasks | Acceptance status |
|---|---|---|
| HOST-01 | T003, T004, T005, T006 | BLOCKED pending Phase 06 exact-head, trigger and host evidence |
| HOST-02 | T002, T004, T005, T006 | BLOCKED pending Phase 06 external-effect fence and reconciliation evidence |
| INTAKE-01 | T001, T002, T004, T006 | Pending controlled acceptance; v0.1 evidence does not carry forward |

## Decision Traceability

| Decision | Locked decision | Source |
|---|---|---|
| D-01 | Attribute a created exact comment to its event actor | 04-CONTEXT; T001 |
| D-02 | Require current eligible role and allowlist; uncertainty fails closed | 04-CONTEXT; T001/T002 |
| D-03 | Audit rejections locally and within bounds, never on the issue | 04-CONTEXT; T001 |
| D-04 | Deduplicate active requests; require a fresh eligible comment after terminal completion | 04-CONTEXT; T001 |
| D-05 | Recheck eligibility per effect; pause and reconcile on loss | 04-CONTEXT; T002 |
| D-06 | A distinct newly created eligible resume nomination, submitted as an exact `/factory run` comment separate from the original request, authorizes resuming the same paused job; no second job is created. Require every in-flight outcome confirmed, otherwise stay paused with UNKNOWN and no replay | 04-CONTEXT; T002 |
| D-07 | Timing or state changes do not confer effect authority; no blind replay/cancel | 04-CONTEXT; T002 |
| D-08 | Heartbeat live through five minutes; older STALE; absent UNKNOWN | 04-CONTEXT; T003 |
| D-09 | Retain last-known stage; do not infer an outcome or authority | 04-CONTEXT; T003 |
| D-10 | Keep source age independent; flag a source older than five minutes | 04-CONTEXT; T003 |

## Requirement-to-Task-and-Evidence Map

| Requirement | Acceptance criteria | Tasks | Evidence / readiness | Status |
|---|---|---|---|---|
| HOST-01 | AC-04, AC-05, AC-06, AC-07, AC-08 | T003, T004, T005, T006 | Publication principal; exact-head check and trigger; state source; collector identity; dashboard freshness (D-08/D-09/D-10) | BLOCKED |
| HOST-02 | AC-02, AC-03, AC-08 | T002, T004, T005, T006 | Controller identity; genesis/divergence; effect fence, recovery and wake-up deferral (D-05/D-06/D-07) | BLOCKED |
| INTAKE-01 | AC-01, AC-02, AC-08 | T001, T002, T004, T006 | Event attribution; permission-query identity; allowlist stable identity; durable request and revalidation (D-01–D-06) | Pending |

## Sequenced Tasks

| Task | Gate | Prerequisites | Work and observable exit |
|---|---|---|---|
| T001 | Gate A | Reviewed Phase 05 plan and explicit Gate A | Add isolated fixture-only admission; synthetic target, event provenance, role+allowlist, stable dedup, edited/deleted revalidation, bounded audit without an issue comment. Exercise all intake scenarios and ensure no v0.1 event routing change (AC-01/02). |
| T002 | Gate A | T001 | Model controller and effect decisions against stub observations only. Cover competing-host deferral, bounded concurrency and retries, state races, attempt identity, pause/resume, quarantine and no replay. Permission restoration or reuse of the original request alone must not resume; a distinct newly created eligible nomination authorizes the existing paused job, and no second job is created. Confirm every in-flight outcome before resumption; leave any UNKNOWN outcome paused without replay, and assert zero effect dispatch on blocked branches (AC-02/03). |
| T003 | Gate A | T002 | Compare supplied evidence SHA with exact expected head. Project only sanitized fixture records with source status and separate heartbeat; exercise threshold boundaries, last-known stage and stale cached data (AC-04–07). Do not attach live source adapters. |
| T004 | Gate A | T001–T003 | Report one explicit outcome per scenario against its PASS expectation; skipped, ambiguous, or unexecuted is never PASS. Report v0.1 regression isolation as UNKNOWN; do not run the legacy suite, sandbox preflight, inventory discovery, or route probe in Phase 05 (AC-08). |
| T005 | Conditional Gate B | T004, separate Gate B, applicable readiness evidence | Evidence-only preflight for selected target publisher, branch policy/check source/trigger, controller fence and collector. Any local sandbox preflight or write, including `sandbox-exec`, also requires Gate B and resolved readiness. Stop if any prerequisite remains unresolved; no fixture substitutes (AC-03/04). |
| T006 | Conditional Gate B | T005, applicable exact Gate B authorization | Optional controlled comparison of CLI and Actions against normal repository policy, independent review, exact-head checks, one controller, recovery, and projection. If v0.1 regression isolation is included, separately authorize and run its unchanged suite/route verification under this Phase 06 scope; otherwise record SKIP or UNKNOWN. Report only observed outcomes; preserve blocked guarantees and UNKNOWN (AC-01–08). |

## Proposed Prerequisite Before Protected T005

The reporting-only path already ran and remains independent. The following proposed sequence fills the setup gap without modifying T001–T006 or creating any new authority. See the [GSD prerequisite plan](../../.planning/phases/06-optional-controlled-live-proof/06-02-PLAN.draft.md) for offline work and decision inputs.

| Order | Scope | Entry and observable exit |
|---|---|---|
| PRQ-01 | Offline boundary qualification | After T004 and separate explicit Gate A on a reviewed plan, implement an isolated one-target tracer with fake identities, models and remote effects. Exercise authority, exact-head evidence and projection across separate local client processes and restart against persisted state. Exit with separately labeled modeled results and a static change-boundary check only (AC-02–07 support; not live acceptance or legacy closure). |
| PRQ-02 | Next decision proposal, not a setup task | Use PRQ-01 and the trust/path capability review to distinguish disqualified paths, unresolved facts suitable for narrow read-only qualification, missing deployable implementation and candidates with enough entry evidence for a setup proposal. A cooperative effect path cannot qualify a fence. Enumerate only the first supportable action and the authority and proof inputs it needs. A design or offline Gate A does not authorize that action. |
| Conditional setup and refresh | Future setup-specific Gate B and applicable setup readiness, if this sequencing is adopted | Verify only the enumerated setup facts and provision only approved resources; no model calls or controlled proof. After resulting bindings are available, independently review and freeze a new readiness basis. T005 still requires its own exact Gate B and complete pre-T005 inputs. T006-only and optional legacy closure requirements remain separate. |

### Hosted PR-creator design decision

The maintainer approved `approve_hosted_creator_design_only`, then `approve_pat_design_only`, and selected `separate_credentials` to resolve the model/publisher trust-boundary gap. Keep the existing PAT for Copilot Requests/model access and use a distinct, narrowly scoped PAT as the unverified hosted publisher candidate in this task list and the [specification](spec.md#hosted-pr-creator-design). Any credential access or permission change, App creation or installation, product or workflow change, GitHub read or write, policy change, model call, staging or publication, and T005/T006 remain outside this design authorization.

| Order | Proposed work | Evidence and authority boundary |
|---|---|---|
| 1 | Prepare a current publisher-credential and check-path qualification decision | Propose the exact supported publisher-token type, effective identity, sandbox scope, PR-write permission, branch-write permission if needed, trusted controller/publisher boundary, typed job-bound capability, credential exclusion from the model worker and candidate code, workflow, trigger and effective policy facts to verify. The existing model PAT must not carry publishing permission. The two tokens may belong to the same operator; a second account or App is not required. Use fixed sources, bounded reads and sanitized output; never reveal either token. If publisher permissions are missing, identify how a separate credential could be provisioned or permissioned; do not make changes without separate approval. Do not run an old-PR lookup or standalone model catalog probe. Any credential or target access needs a separate action-specific approval. |
| 2 | If a compatible path is evidenced, prepare a zero-model setup and calibration decision | Name the trusted factory-only publisher, separate publisher credential and supported handling/permissions, exact disposable PR/head, independent evidence sources and cleanup. Demonstrate that only the trusted controller holds the publisher token; it validates a typed, job-bound request and refuses any operation that fails current job-stage, candidate-commit or evidence checks. The Copilot CLI/model worker and candidate code/check process receive no publisher credential and have no direct publishing route. Separate jobs or steps alone are not proof. Require separate approval before provisioning or effects. The exit evidence is an authorized PR created with the separate publisher credential, linked to the initial automatic workflow run and normal successful exact-head required check, or a recorded blocker with no retry. No independent review or merge is performed in this calibration. |

This addresses only one candidate path for `publisher_check_path`. It does not establish current policy, grant authority, qualify controller fencing/recovery or collector bindings, or make T005/T006 eligible.

## Proposed Offline Model Settings Plan

**Model Settings Gate A (`approve_model_settings_offline`) — approved for the scope below.** The maintainer separately approved `approve_gate_file_amendment` to add `factory/bin/gate`. This is a separate local development change, not a factory job or a reuse or extension of the Phase 05 Gate A, the prior prerequisite approval, or any Gate B. It includes changes to protected factory paths for direct maintainer review; do not weaken or use the factory gate to self-approve them. Use temporary local settings/job records, fabricated data and mocked launch adapters. Do not use live Copilot or GitHub, access credentials, launch a real job, provision infrastructure, change repository policy, publish commits or run T004–T006. Approval does not authorize staging, committing, pushing or merging.

The check-environment amendment covers the normal and supervised check subprocesses. Pass an explicit environment allowlist and exercise both paths with fabricated variables. This prevents ambient credential forwarding; it does not isolate the filesystem, credential stores or network. Older grants that pinned raw configuration must still fail closed if that file changes; a settings save does not change their authority or permit replay.

| Task | Depends on | Work and observable exit |
|---|---|---|
| MS-01 — Save settings | Reviewed plan and Model Settings Gate A | Extend the shared validator for `nominated_models` with exactly the keys `intake`, `spec-writer`, `builder`, `reviewer-code`, and `approver`; a complete map takes precedence over `single_issue_model`, which remains the homogeneous default only when the map is absent. Reject invalid or partial maps instead of falling through. Retain `models`, `routing`, and `surface_reviewers`. Add an opt-in stdlib `model-settings` command serving only its settings page and model API on `127.0.0.1`; leave the static dashboard as-is. Validate the exact loopback Host and require the matching Origin for writes. Accept bounded JSON, allowlist fields and never serve full config, credentials, jobs, arbitrary files or runnable actions. Serialize saves, compare the submitted revision against the current on-disk config and atomically replace it without dropping unrelated settings. Reject stale saves without writing; concurrent manual edits during a save are unsupported. Show exact IDs as unverified, with no discovery, sync or push. |
| MS-02 — Use the saved model | MS-01 | Snapshot the normalized worker policy when the job is created, before intake. Use it in `dispatch` and the factory skill for exact-model intake and stage/reviewer launches, and in `route` for risk/surface selection after ACCEPT. Keep the CLI's ordinary orchestrator selection and all role profiles unchanged. Preserve nominated code-only review. Carry the immutable nominated role/model bindings through validation-run creation, grant and attempt checks, preflight/effective model evidence, builder/review checks, and usage accounting. Bind new authorizations to the versioned policy and the exact dispatched role and model, reusing prior scalar authorization only under all its original checks and the homogeneous match in MS-AC-03. Reattach or retry only using trusted existing bindings. Pause old or resumed work with incomplete/untrustworthy binding evidence; no automatic migration/rebinding or fallback. If a launch surface cannot enforce the exact override or account for its effective model, pause; offline verification does not establish live precedence or subscription access. |
| MS-03 — Verify the slice | MS-02 | Use the local offline suite and synthetic settings/job records to exercise page save/reload, restart persistence, invalid and stale updates, rejected Host/Origin and no job/credential exposure. Cover exact model selection for each worker and route, refused unverified launch outcomes, configuration edits on either side of intake, paused/retried job stability, scalar compatibility, mismatched role/model and carried-forward grant refusals. Check that existing observed-model, exact-head and independent-review gates are not weakened. Report only sanitized results. |

**File allowlist for Model Settings Gate A**

| Work | Files |
|---|---|
| Settings persistence and page | `factory/config.json`, `factory/bin/_config.py`, `factory/bin/model-settings` (new), `factory/model-settings.html` (new) |
| Factory model selection, check environment and operator docs | `factory/bin/job`, `factory/bin/dispatch`, `factory/bin/route`, `factory/bin/gate`, `.github/skills/factory/SKILL.md`, `README.md` |
| Nominated model, run and grant bindings | `factory/bin/_validation_state.py`, `factory/bin/_nominated_preflight.py`, `factory/bin/_nominated_auth.py`, `factory/bin/_nominated_grant.py`, `factory/bin/_nominated_validation.py`, `factory/bin/_nominated_runner.py`, `factory/bin/_nominated_evidence.py`, `factory/bin/_nominated_usage.py`, `tests/nominated_validation.py` |
| Offline regressions | `tests/test_model_settings.py` (new), `tests/test_factory.py`, `tests/test_validation_state.py`, `tests/test_nominated_auth.py`, `tests/test_nominated_preflight.py`, `tests/test_nominated_grant.py`, `tests/test_nominated_validation.py`, `tests/test_nominated_runner.py`, `tests/test_nominated_evidence.py`, `tests/test_nominated_usage.py`, `tests/test_nominated_integration.py` |

Keep all Phase 05/06 historical files, role Markdown, the static dashboard, target policies, issued grants and proof artifacts unchanged. If implementation needs any other path, stop and amend the reviewed scope before writing it.
