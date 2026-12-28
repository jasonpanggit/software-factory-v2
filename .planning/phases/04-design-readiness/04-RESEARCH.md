# Phase 04: Design & Readiness — Research

**Researched:** 2026-12-23  
**Domain:** GitHub.com Actions identity/check publication, issue-comment authorization, cross-host effects/recovery, and read-only state projection  
**Confidence:** MEDIUM

<user_constraints>
## User Constraints (from CONTEXT.md)

<!-- DATA_8F2A61C9_START -->
### Locked Decisions

### Nomination interaction
- **D-01:** Use a newly created comment containing the exact `/factory run` command on the target issue as the explicit nomination trigger. The event actor must be attributed from GitHub event provenance and currently eligible; labels remain discovery-only.
- **D-02:** Eligibility requires both current GitHub repository `write`, `maintain`, or `admin` permission and membership in the configured maintainer allowlist. Permission uncertainty fails closed.
- **D-03:** Record an unauthorized request as a bounded local audit rejection; do not post a denial comment on the issue.
- **D-04:** A duplicate nomination while an issue has an active job is idempotent and creates no second run. After a terminal job, another run requires a fresh authorized `/factory run` comment. Edits, reactions, and label changes are not new requests.

### Permission loss and recovery
- **D-05:** Re-check eligibility before each protected external effect. If eligibility is lost, pause future effects, reconcile already-dispatched operations, and require a fresh eligible nomination before work resumes.
- **D-06:** A fresh eligible nomination authorizes resuming the same paused job only after every in-flight external operation has a confirmed outcome. Continue from the last confirmed step; if reconciliation cannot establish an outcome, remain paused with an explicit `UNKNOWN` outcome. Any effect whose permission cannot be bound remains blocked.
- **D-07:** Do not treat a state revision/CAS, timeout, lease age, or heartbeat loss as an external-effect fence or authority to take over. Do not blindly cancel or replay an ambiguous operation.

### Dashboard freshness and liveness
- **D-08:** Treat a job as live only when its latest heartbeat is no more than five minutes old. Show `STALE` for a previously observed heartbeat older than five minutes and `UNKNOWN` when no heartbeat has been observed.
- **D-09:** Keep the last reported job stage visible as last known. A stale or missing heartbeat does not imply failure or completion and does not permit takeover or replay.
- **D-10:** Keep canonical source-refresh age and job-heartbeat age as separate signals. Show a stale-source badge when the latest successful source refresh is older than five minutes; old source data must not be presented as current even if its cached heartbeat was recent.

### the agent's Discretion
No design choices were delegated. Research and planning may compare evidence-backed options for unresolved technical questions, but must preserve blockers where evidence is insufficient and must not treat a recommendation or plan review as authorization.

### Deferred Ideas (OUT OF SCOPE)
None — discussion stayed within Phase 4 scope.
<!-- DATA_8F2A61C9_END -->
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| HOST-01 | Hosted/local pipeline parity with exact-head checks and a compliant Actions publication/trigger path; remains **BLOCKED** pending proof. [CITED: `.planning/REQUIREMENTS.md#v0.2-requirements`] | Compare native PR workflow checks, explicit-SHA commit statuses, and GitHub App check runs; identify what docs establish vs. what must be verified on the one target. |
| HOST-02 | At most one active controller across hosts and safe effect recovery; remains **BLOCKED** until already-dispatched effects are fenced and reconciled. [CITED: `.planning/REQUIREMENTS.md#v0.2-requirements`] | Distinguish same-repository Actions concurrency and state CAS from external-effect fencing; define fixture scope and the missing live evidence. |
| INTAKE-01 | A currently eligible, allowlisted maintainer's explicit request is attributable, deduplicated, and permission-checked; edits/uncertainty fail closed. [CITED: `.planning/REQUIREMENTS.md#v0.2-requirements`] | Use issue-comment event provenance plus current permission and allowlist checks; define comment identity/dedup and identify permission races that still need proof. |
</phase_requirements>

## Summary

Phase 04 is a documentation/design phase for the approved v0.2 controlled proof on one GitHub.com target. It authorizes no product-code change, model invocation, workflow run, target mutation, or Gate A/Gate B activity. Preserve the completed v0.1 implementation and evidence; v1.0 remains the future fully working release. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Phase-Boundary`; `.planning/PROJECT.md#Current-Milestone`; `.planning/ROADMAP.md#Phase-4-Design--Readiness`]

Official GitHub docs expose plausible building blocks but do not establish this target's compliant end-to-end check identity or a cross-host fence. In particular, native `pull_request` workflows use the test-merge commit by default; exact-head publication needs an explicit SHA-bound mechanism and a selected, branch-protection-accepted source. Actions concurrency is bounded to a repository concurrency group and is not proof that a local controller or an already-dispatched external effect is fenced. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request; https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run; https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency]

**Primary recommendation:** Specify the normal `pull_request` workflow path and a tested exact-head status publisher as separate requirements; use created-only issue-comment intake with durable comment-ID dedup and fresh permission/allowlist checks; keep the shared-state source and sole effect authority explicit; and leave HOST-01/HOST-02 blocked until the required target evidence is obtained under a later, separately approved Gate B. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging; `.planning/REQUIREMENTS.md#proof-obligations-and-boundaries`]

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|--------------|----------------|-----------|
| Comment event intake and eligibility decision | API / Backend (Actions event/controller) | Database / Storage | The event is delivered by GitHub; the controller must bind repository, issue, comment, actor, current access, allowlist, and dedup record before creating/resuming work. The exact runtime/storage boundary remains a design choice. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user] |
| Normal PR checks and exact-head publication | API / Backend (GitHub Actions + selected publisher) | Database / Storage (evidence) | GitHub stores commit statuses/check runs and enforces branch-protection requirements; the local dashboard is not an authority for mergeability. [CITED: https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging] |
| Cross-host controller and effect authority | API / Backend (single trusted controller/effect boundary) | Database / Storage | State ownership and write/effect authority must be separated. A shared revision is state coordination, not evidence that an already-issued GitHub request can no longer land. This is an architectural conclusion, not a GitHub guarantee. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`; https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency] |
| Sanitized dashboard projection | Browser / Client | API / Backend (read-only collector) | The browser should display a sanitized read projection; collector refresh time and job heartbeat are separate facts with separate freshness indicators. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Dashboard-freshness-and-liveness`; `.planning/PROJECT.md#Current-Milestone`] |

## Standard Stack

This phase adds no external package or application runtime. Use GitHub's documented event payloads, REST APIs, Actions workflow permission model, and branch-protection/ruleset controls; any future local fixture work should follow the repository's existing standard-library Python `unittest` patterns. [CITED: `.planning/codebase/STACK.md#Frameworks`; `.planning/codebase/TESTING.md#Test-Framework`; https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions]

| Interface | Version | Purpose | Why Standard |
|-----------|---------|---------|--------------|
| GitHub Actions `issue_comment` / `pull_request` events | GitHub.com service; no pinned client version | Nomination event and normal PR-check trigger | Native repository event triggers; the `issue_comment` event includes issue and PR comments, while `pull_request` provides the normal PR-check path. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request] |
| GitHub REST commit statuses | REST API version is selected by the future implementation | Candidate to publish a named result against an explicit commit SHA | The statuses endpoint identifies its target SHA in the route, and branch protection can require status checks and pin an expected GitHub App source. [CITED: https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging] |
| GitHub REST Checks API | REST API version is selected by the future implementation | Alternative check-run publisher with an explicit `head_sha` | Check runs bind to a commit SHA; API write access is restricted to GitHub Apps. [CITED: https://docs.github.com/en/rest/checks/runs#create-a-check-run] |
| GitHub App installation access token | Expiring token; no package version | Optional narrow publication/collector identity | An installation token can be limited to selected repositories and a subset of granted permissions; GitHub attributes calls to the app and documents one-hour expiry. [CITED: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation] |
| Python standard library `unittest` (offline only) | Existing repository convention; no new install | Fixture tests for deterministic parsing, authorization decisions, state transitions, and dashboard state | Current mapped test guidance documents temporary repositories and mocked GitHub boundaries; this proves local branches of logic, not hosted GitHub guarantees. [CITED: `.planning/codebase/TESTING.md#Test-Framework`; `.planning/phases/04-design-readiness/04-CONTEXT.md#Established-Patterns`] |

**Installation:** None for Phase 04. Do not add a package to solve a problem already exposed through GitHub's native event/API surfaces. [CITED: `.planning/codebase/STACK.md#Key-Dependencies`; `.planning/ROADMAP.md#Phase-4-Design--Readiness`]

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Relying on the default native Actions PR check as the exact-head proof | Use the `pull_request` event, explicitly test `github.event.pull_request.head.sha`, and publish a distinct required status against that SHA; alternatively publish an App-authored Check Run with `head_sha`. | Docs say default `GITHUB_SHA` for `pull_request` is the synthetic merge commit. Commit status publication permits a SHA target, while Checks API publication requires a GitHub App. Whether the chosen source/status satisfies the target's configured protection is unproven until target evidence. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request; https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run] |
| Creating/updating the PR with `GITHUB_TOKEN` and expecting the normal check to start unattended | Use a repository-scoped GitHub App installation token for the PR write that must trigger `pull_request`, or explicitly accept the approval-required run path if that is the intended proof. | GitHub documents approval-required PR workflow runs for PRs created/updated with `GITHUB_TOKEN`; an installation token is a documented alternative that permits automatic PR workflow triggering. The app credential and permissions add setup and require separate authorization. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow] |
| Using the `GITHUB_TOKEN` for a read-only collector | Use a dedicated read-only GitHub App installation identity when the shared-state source is in GitHub; use no GitHub identity if the collector reads only a local projection. | The App can be scoped to repositories and read permissions; the actual minimum permission set cannot be named until the shared-state source is selected. [CITED: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation] |
| Cross-host “single controller” based on a lease, local lock, or Actions concurrency group | A sole effect executor/credential holder that mediates every protected external operation, with explicit dispatch records and proven in-flight reconciliation. | Same-group Actions concurrency does not include a local process and does not itself establish a fence for requests already dispatched. The executor pattern is architectural inference; it is not a pre-approved new service or proof of HOST-02. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency; `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`] |

## Architecture Patterns

### System Architecture Diagram

```text
New GitHub issue-comment event
          |
          v
Actions event filter + exact request / issue check
          |
          v
Actor from event provenance ---- current repo permission ---- allowlist
          |                 (all required; unknown => reject)          |
          +--------------------------+---------------------------------+
                                     |
                    durable dedup + nomination record
                                     |
                                     v
                         single authorized controller
                           |                 |
                re-check before effect      +--> write-ahead attempt record
                           |                                |
                           v                                v
                  protected GitHub effect <--- effect boundary/credential
                           |
                           v
           authoritative API read-back + reconciliation
                           |
                           v
             sanitized shared-state source snapshot
                           |
                           v
             read-only collector --> local dashboard
                   |                       |
           source refresh age       job heartbeat age
           (separate signal)        (separate signal)

Wake-up/schedule --> reconciliation hint only; never grants controller or
effect authority.
```

The diagram is a proposed responsibility/data-flow model, not an implemented architecture. GitHub's event table describes the event triggers and its REST docs describe status/check publication; the single effect boundary and shared-state snapshot are architectural recommendations that require project decisions and evidence. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows; https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; `.planning/PROJECT.md#Current-Milestone`]

### Recommended Project Structure

Keep Phase 04 deliverables at the design level: one feature specification with observable acceptance criteria and sequenced tasks, plus a readiness proposal listing identities, permission boundaries, selected trigger/check path, effect-recovery evidence, collector source, and explicit blockers. Any later Phase 05 code remains isolated from the v0.1 execution path and fixture-only under a separately approved Gate A. [CITED: `.planning/ROADMAP.md#Phase-4-Design--Readiness`; `.planning/ROADMAP.md#Phase-5-Offline-Fixture-Slice`; `.planning/phases/04-design-readiness/04-CONTEXT.md#Phase-Boundary`]

### Pattern 1: Newly-created request, exact identity, durable idempotency

**What:** Subscribe only to `issue_comment` creation for request acceptance, then reject PR comments, wrong repository/issue, any body other than the exact command, and any missing/invalid actor provenance. Bind the request record to stable repository identity, issue number, comment ID, actor ID, and body fingerprint. Deduplicate on the comment identity before creating a job. Resolve current repository permission for the actor, require allowlist membership too, and fail closed on API errors/uncertainty. Before protected effects, re-check eligibility and revalidate the request if it may have been edited or deleted. Keep unauthorized rejection in bounded local audit only. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; https://docs.github.com/en/webhooks/webhook-events-and-payloads#issue_comment; https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property; https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`]

**When to use:** For the one-target intake path. Do not add label-based authority, workflow-dispatch as a second trigger, or support for pull-request comments unless a later decision changes scope. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`]

**Example:**

```yaml
on:
  issue_comment:
    types: [created]
```

The event also covers comments on pull requests, so the handler must additionally verify that the event's issue is not a pull request. `created`, `edited`, and `deleted` are distinct documented activity types. The payload's `sender` normally identifies the event actor but can be the `ghost` placeholder; actor-dependent authorization must fail closed when identity is not attributable. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property]

### Pattern 2: Separate normal PR checks from exact-head publication

**What:** Preserve the target's normal `pull_request` checks. Record the PR head SHA, test that SHA explicitly if the contract is exact-head testing, then publish an independently identifiable required status to that same SHA. Candidate one is the commit-status API with narrowly scoped `statuses: write`; candidate two is a GitHub App check run whose required `head_sha` is the PR head. Pin the required check to the intended publisher where branch protection supports it. Keep the normal checks and additional exact-head status distinct in evidence. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request; https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions; https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging]

**When to use:** Only after the target's required-check configuration and status source are inspectable and later verified. A green local fixture or mocked status response does not clear HOST-01. [CITED: `.planning/REQUIREMENTS.md#v0.2-traceability`; `.planning/ROADMAP.md#Phase-6-Optional-Controlled-Live-Proof`]

**Example (API shape, not an authorization or live-operation instruction):**

```text
POST /repos/{owner}/{repo}/statuses/{exact_head_sha}
{ "state": "success", "context": "factory/exact-head" }
```

The statuses API accepts a commit reference in the route, and GitHub documents status checks as a supported required-branch protection gate. The example does not prove that the configured target accepts this publisher/source or that the status is the sole required check; those are live evidence items. [CITED: https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging]

### Pattern 3: Write-ahead attempt and conservative recovery

**What:** Establish canonical state only through an explicit, authorized genesis record bound to the target repository and state schema; missing or divergent state must pause for reconciliation, not trigger automatic recreation or overwrite. For each protected operation, persist a unique job/attempt/effect identity and `prepared`/`dispatched` record before the API call; use attempt-specific refs or external identifiers where the provider supports them, while never treating those identifiers as a fence. GitHub Check Runs expose an `external_id` field, but that documents correlation metadata—not conditional-write or fencing semantics. Advance canonical state only after a confirmed result. A state revision/CAS protects only state mutation. On timeout, controller death, or conflicting state, stop new effects, reconcile each dispatched operation against authoritative remote evidence, quarantine late writes under the old attempt, and remain paused/UNKNOWN until outcomes and the old dispatch path are confirmed. A wake-up should only request reconciliation; the normal controller independently verifies authority before doing work. These are architectural safeguards inferred from the project proof obligations; official documentation reviewed here does not establish a cross-host effect fence. [CITED: `.planning/REQUIREMENTS.md#v0.2-requirements`; `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`; https://docs.github.com/en/rest/checks/runs#create-a-check-run]

**When to use:** This is the safe fixture model. It is not evidence that any proposed host, token revocation, lease, GitHub API, or runner cancellation supplies the required external-effect fence. HOST-02 stays blocked until that fence is demonstrated. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency; `.planning/REQUIREMENTS.md#proof-obligations-and-boundaries`]

### Pattern 4: Read-only collection and two independent clocks

**What:** The collector reads only the selected shared-state source and writes a sanitized local projection. Timestamp every successful source refresh, including a successful empty result. Keep source refresh age separate from job heartbeat age: the former describes collector data recency; the latter describes the last observed controller/job activity. On failed reads, preserve the previous snapshot as stale/unavailable rather than refreshing its timestamp. Never infer job failure, completion, takeover permission, or replay authority from either clock. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Dashboard-freshness-and-liveness`; `.planning/REQUIREMENTS.md#v0.2-requirements`]

**When to use:** For a dashboard based on a shared-state source, regardless of whether that source is a GitHub repository/ref, Actions artifacts, or another approved store. Choose the source before finalizing collector permissions. [CITED: `.planning/PROJECT.md#Current-Milestone`; https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation]

### Anti-Patterns to Avoid

- **Treating a native `pull_request` check as exact-head evidence without checking its SHA:** the default workflow event SHA is the PR merge commit; docs distinguish it from the head SHA. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request]
- **Relying on GITHUB_TOKEN-generated PR activity to start an unattended check:** PR workflow runs from a GITHUB_TOKEN-created/updated PR are approval-required; use a documented alternative identity or explicitly preserve the approval boundary. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow]
- **Using `pull_request_target` to run untrusted PR code with elevated token/secrets:** GitHub warns against checking out/running untrusted PR code in this context. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request_target]
- **Assuming Actions concurrency or a state CAS transfers effect authority:** same-group serialization/cancellation and state compare-and-swap do not, by themselves, prove old external requests cannot land. The latter is an architectural inference aligned with the locked D-07 decision. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency; `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`]
- **Embedding comment text directly into shell code or trusting a label/edited comment as nomination:** validate the exact request as data; use event action, issue-vs-PR distinction, actor provenance, current permission, allowlist, and dedup. GitHub recommends treating event context as untrusted input and avoiding script interpolation. [CITED: https://docs.github.com/en/actions/reference/security/secure-use#good-practices-for-mitigating-script-injection-attacks; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`]
- **Treating fixture results as identity, policy, or liveness proof:** mocked API responses cannot establish actual workflow identity, branch protection, current permission visibility, or a real fence. [CITED: `.planning/codebase/TESTING.md#E2E-Tests`; `.planning/REQUIREMENTS.md#proof-obligations-and-boundaries`]

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| GitHub event authenticity/action parsing | A custom unauthenticated webhook endpoint or trust in an arbitrary request body | Native GitHub Actions event context for the chosen workflow trigger; if a direct webhook endpoint is later selected, follow GitHub's signature-validation and HTTPS guidance. | GitHub documents event provenance/action and webhook signature validation; a custom endpoint creates a new trust boundary. [CITED: https://docs.github.com/en/webhooks/webhook-events-and-payloads; https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks] |
| Required-check publication | A dashboard-only status or bespoke green flag | GitHub commit-status or Checks API plus the target repository's required-check policy | GitHub branch protection enforces required status checks; check-run writes are restricted to GitHub Apps. [CITED: https://docs.github.com/en/rest/commits/statuses; https://docs.github.com/en/rest/checks/runs; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging] |
| GitHub App token creation/expiry/permission scoping | Custom token minting or a long-lived personal token used as a substitute for an App | GitHub's installation-token flow with only the required repository and permission subset | GitHub documents installation token scoping, attribution, and expiry; least-privilege choices still require owner approval. [CITED: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation] |
| Cross-host fencing and recovery | A generic lease, heartbeat timeout, CAS check, cancel request, or state-ref update presented as a proven external fence | A provider-specific, evidence-backed single effect boundary; otherwise remain paused and blocked | No reviewed GitHub doc here establishes that these state/control-plane actions drain or prevent an already-dispatched external side effect. This is an evidence gap, not a claim that no future mechanism can work. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`; https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency] |

**Key insight:** A workflow run being serialized or canceled is not the same as proving every remote request it issued is fenced, finished, or reconciled. Treat the state ledger and external side-effect authority as separate systems. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency; `.planning/REQUIREMENTS.md#v0.2-requirements`]

## Common Pitfalls

### Pitfall 1: Merge-ref check mistaken for exact-head check
**What goes wrong:** A passing workflow is recorded for a synthetic merge commit even though the requirement expects evidence attached to the PR head SHA.  
**Why it happens:** `pull_request` sets `GITHUB_SHA` to the last merge commit; default checkout tests the merge result.  
**How to avoid:** Record both merge SHA and `github.event.pull_request.head.sha`; explicitly check out the required SHA and publish/require a status bound to that SHA if exact-head semantics are required.  
**Warning signs:** Workflow run SHA differs from `pull_request.head.sha`, or protection shows a check on an unexpected commit. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request]

### Pitfall 2: GITHUB_TOKEN suppresses or pauses the expected check run
**What goes wrong:** A factory-created PR exists but its normal checks do not start automatically, or wait for a maintainer approval.  
**Why it happens:** GitHub suppresses most GITHUB_TOKEN-triggered workflow runs; PR opened/synchronized/reopened events from a workflow-created PR are approval-required.  
**How to avoid:** Select a compliant PR publication identity that causes the normal check path to run, or explicitly design the approval-required behavior; prove it on the target later.  
**Warning signs:** Check suite absent, run in approval-required state, or `workflow_dispatch` used without binding evidence to the exact PR head. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow]

### Pitfall 3: Confusing actor identity with workflow credentials
**What goes wrong:** Authorization is granted to the automation identity instead of the commenter, or a missing/automation/ghost sender is accepted.  
**Why it happens:** The workflow's token identity is not the same thing as the `issue_comment` event actor; GitHub documents that sender can be `ghost` for some events.  
**How to avoid:** Bind `sender`/comment user identifiers and repository/issue/comment IDs; reject non-attributable actor identity; independently query current permission and allowlist before each protected effect.  
**Warning signs:** Authorization derives from `github.actor` of a rerun, workflow token, comment display name, or label rather than the original event record. [CITED: https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property; https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user]

### Pitfall 4: Duplicate/redelivered comment creates a second job
**What goes wrong:** A retry/redelivery or concurrent workflow creates multiple active jobs for one request.  
**Why it happens:** Webhook redelivery keeps the same delivery ID; the event's `issue_comment` event can also result from later edits/deletions. Documentation describes these event forms but does not itself prove exactly-once ordering or a transaction with the job store.  
**How to avoid:** Persist a uniqueness key based on target repository identity and comment ID before job creation; active duplicates are idempotent; re-fetch/comment-fingerprint validation is required before protected work.  
**Warning signs:** Dedup depends only on workflow run ID, a mutable label, comment text without comment ID, or local in-process memory. [CITED: https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks#use-the-x-github-delivery-header; https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`]

### Pitfall 5: Permission lookup or allowlist failure silently becomes approval
**What goes wrong:** A rate limit, 403/404, missing field, role mapping, or allowlist read error is interpreted as permission granted.  
**Why it happens:** The API role response is calculated across repository, team, organization, and enterprise grants; `maintain` maps to the legacy `write` value. Local allowlist configuration is a separate authority source.  
**How to avoid:** Compare stable actor IDs where available, map the documented effective role conservatively, independently require allowlist membership, and fail closed on unknown/error responses. Prove the chosen token can obtain the required current permission without widening its rights.  
**Warning signs:** Permission decisions use cached initiation-time data, trust login strings alone, or treat a failed lookup as “not restricted.” [CITED: https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`]

### Pitfall 6: Stale worker's late result updates canonical state/check
**What goes wrong:** A timed-out old worker posts a late status/result or mutates a PR after a new controller has resumed.  
**Why it happens:** A revision/lease can prevent stale state writes but does not necessarily condition an already-dispatched remote request; two attempts can share a required check context or target SHA.  
**How to avoid:** Keep unique attempt IDs in the audit trail, use attempt-specific refs/evidence, quarantine stale results, and do not transfer protected effect authority until in-flight outcomes and the old dispatch path are confirmed.  
**Warning signs:** “Lease expired,” heartbeat stale, or Actions job canceled is the only takeover proof. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`; https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency]

### Pitfall 7: Source refresh and job heartbeat collapsed into one timestamp
**What goes wrong:** Recent collector polling makes stale job state look live, or a stale heartbeat makes a fresh source snapshot look stale.  
**Why it happens:** Data synchronization and controller activity are different observations.  
**How to avoid:** Persist/display both timestamps; successful-empty is a successful source refresh with zero rows; failed reads keep the old snapshot stale/unavailable. Preserve the last known stage and do not infer terminal outcome/takeover.  
**Warning signs:** One “last updated” badge feeds both states or a missing heartbeat is shown as failed/completed. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Dashboard-freshness-and-liveness`; `.planning/REQUIREMENTS.md#v0.2-requirements`]

## Code Examples

### Created-only nomination event

```yaml
on:
  issue_comment:
    types: [created]
```

Use the event action as one gate, not the whole authorization decision. Also distinguish issue from PR comments, compare the body to the exact command, bind event sender and comment author, and check current repository permission plus allowlist. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onevent_nametypes; https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`]

### Exact-head commit status candidate

```text
POST /repos/{owner}/{repo}/statuses/{head_sha}
{ "state": "success", "context": "factory/exact-head" }
```

This illustrates the documented API shape only. The workflow permission and branch-protection expected source must be selected deliberately; confirm that the target's normal required-check configuration accepts the status on the intended SHA and from the intended publisher. An App-authored Check Run is the alternative when App-specific check identity is required. [CITED: https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging]

## State of the Art

| Earlier/local baseline | Current design direction | Evidence/impact |
|------------------------|--------------------------|-----------------|
| Local file-backed state and advisory locks support the v0.1 local CLI path. | v0.2 requires an explicitly selected shared-state source and a separate effect-authority contract. | Existing architecture maps describe the local implementation; Phase 04 context/Project define shared state as new design work. Maps date from 2026-12-21 and may predate the v0.1 proof; use as architectural context, not current live evidence. [CITED: `.planning/codebase/ARCHITECTURE.md#Analysis-Date`; `.planning/codebase/INTEGRATIONS.md#Status-note`; `.planning/phases/04-design-readiness/04-CONTEXT.md#Existing-Architecture-and-Validation-Patterns`] |
| Native `pull_request` workflows report their default run against the merge ref. | Record and test the PR head SHA separately; exact-head status/check publication is a distinct proof obligation. | GitHub documents the merge SHA and the event head SHA separately, and offers SHA-targeted statuses / App check runs. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request; https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run] |
| A local lock or a workflow concurrency group limits some concurrent execution. | Cross-host takeover requires a proven fence for external effects, not only serialization or a lease. | Actions concurrency docs constrain same-repository groups; the locked Phase 04 decision rejects timeout/CAS as effect authority. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency; `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`] |

**Deprecated/outdated:** Do not import old mapped statements that no hosted workflow exists or that the integration has never been live-tested as current platform evidence. The maps are dated snapshots; their own caveats say integrations were code-call-site observations and not observed network behavior. [CITED: `.planning/codebase/INTEGRATIONS.md#Status-note`; `.planning/codebase/STACK.md#Status-note`]

## Assumptions Log

> These are not verified findings. The planner/discuss-phase must retain confirmation checkpoints rather than convert them into locked implementation decisions.

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `[ASSUMED]` The target can configure a required status/check source that accepts the chosen exact-head publisher and exact SHA path. | Standard Stack; Pattern 2 | Hosted parity could appear green while the required branch-protection gate accepts a different check/head. |
| A2 | `[ASSUMED]` A least-privilege Actions/App identity can query current repository permission for the event actor and bind that result to the comment without an unacceptable privilege increase. | Pattern 1; Common Pitfall 5 | Authorization may be unverifiable or the reader may need more authority than approved. |
| A3 | `[ASSUMED]` A proposed sole effect executor/broker can prove that old requests are drained/fenced and that all outcomes are reconciled before resuming. | Pattern 3; HOST-02 | A late external effect can land after authority transfer; HOST-02 must remain blocked absent proof. |
| A4 | `[ASSUMED]` The shared-state source and its canonical genesis/divergence procedure can be chosen without changing the approved one-target proof boundary. | Pattern 4; Open Questions | Collector identity/permissions and durable job authority cannot be finalized. |
| A5 | `[ASSUMED]` The maintainer allowlist has an operator-approved owner, stable identity format, and change/audit process. | Pattern 1; Security Domain | A syntactically valid but stale or mismanaged allowlist could grant authority incorrectly. |

## Open Questions

1. **Which exact-head check publication identity/path satisfies the target's normal required-check policy?**
   - What we know: Native `pull_request` checks default to the merge SHA, and GitHub offers SHA-targeted commit statuses and App-authored check runs. Branch protection can require a check and pin its expected App source. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request; https://docs.github.com/en/rest/commits/statuses#create-a-commit-status; https://docs.github.com/en/rest/checks/runs#create-a-check-run; https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging]
   - What's unclear: Whether the target's configured source accepts an Actions-token commit status on the exact head, or whether a dedicated GitHub App check run is required; whether a PR created under the chosen writer identity starts the normal check without a manual approval pause. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow]
   - Recommendation: Plan a fixture proving SHA binding and an acceptance checklist for live verification of actual check name, source App, head SHA, target branch policy, and automatic trigger behavior. Keep HOST-01 **BLOCKED** until a later authorized target run proves all items.
   - Planning disposition: DISPOSITIONED — Keep exact-head identity/path and the normal trigger unresolved and HOST-01 **BLOCKED** pending target evidence; select no publisher or check path. Phase 04 plans carry this as a named blocker. This disposition is not proof or authorization.

2. **How is the current actor permission query authorized and bound?**
   - What we know: The comment event identifies a sender/comment and `issue_comment` covers issue and PR comments; the permission endpoint returns calculated permission/role, with maintain mapped to write. [CITED: https://docs.github.com/en/webhooks/webhook-events-and-payloads#issue_comment; https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property; https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user]
   - What's unclear: Whether the chosen Actions/App token can perform the read with the approved least privileges, how actor ID and comment identity are revalidated across edits/deletions, and whether access changes can race the effect boundary.
   - Recommendation: Require exact immutable comment/repository/issue/actor identifiers; use `created` only, re-fetch before job/effect boundaries, persist dedup before work, and fail closed on any unconfirmed permission. Fixture all event/permission outcomes; no mocked fixture clears the live permission/provenance obligation.
   - Planning disposition: DISPOSITIONED — Permission-query authorization and binding remain unresolved pending evidence for an approved least-privilege identity and access races; select no credential or principal. Phase 04 plans carry this as a named blocker. This disposition is not proof or authorization.

3. **What mechanism positively fences already-dispatched external operations across local and Actions hosts?**
   - What we know: Actions concurrency limits same-group run concurrency and may cancel a running run; the project explicitly rejects CAS/timeout/heartbeat as effect fences. [CITED: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency; `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`]
   - What's unclear: No reviewed official source proves an existing GitHub primitive fences every effect, stops delayed requests, confirms remote outcome, or safely transfers authority. A Check Run `external_id` is correlation metadata, not demonstrated fencing. [CITED: https://docs.github.com/en/rest/checks/runs#create-a-check-run]
   - Recommendation: Compare (a) an effect broker that exclusively holds all effect credentials/routes with (b) provider-specific conditional APIs, and accept neither until the actual effect paths prove the fence. Require an explicit authorized genesis; missing/divergent state pauses for operator reconciliation rather than auto-reinitialization. Persist unique per-effect attempt IDs, use provider correlation identifiers where available, quarantine old-attempt late writes, and make wake-up dispatch reconciliation-only. Fixtures can test divergence, duplicate/unique attempts, unknown outcomes, and stale-result isolation; only authorized live evidence can demonstrate the real dispatcher is fenced and remote in-flight effects are reconciled. Until then, HOST-02 remains blocked and takeover/replay is prohibited. [CITED: `.planning/REQUIREMENTS.md#proof-obligations-and-boundaries`; `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`; https://docs.github.com/en/rest/checks/runs#create-a-check-run]
   - Planning disposition: DISPOSITIONED — Keep the cross-host fence unresolved and HOST-02 **BLOCKED** pending proof for already-dispatched and delayed effects and in-flight reconciliation; choose no mechanism. Phase 04 plans carry this as a named blocker. This disposition is not proof or authorization.

4. **Where does the sanitized state projection live, and what can the collector read?**
   - What we know: A GitHub App installation token can be limited to selected repositories and a subset of the app's permissions; dashboard source freshness and job liveness remain separate signals. [CITED: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation; `.planning/phases/04-design-readiness/04-CONTEXT.md#Dashboard-freshness-and-liveness`]
   - What's unclear: Whether canonical state will be read from a Git ref, Actions artifacts, or another source, and the minimum read permissions/API behavior for that source.
   - Recommendation: Choose and document one canonical source before granting a collector identity; prefer a per-target read-only App token if GitHub access is needed. Fixture successful-empty, stale cached data, unavailable source, and fresh-source/stale-heartbeat independently. Live read-only permission and response evidence remains gated.
   - Planning disposition: DISPOSITIONED — Keep the canonical state source and collector access unselected pending source and permission evidence. Phase 04 plans carry this as a named blocker. This disposition is not proof or authorization.

## Environment Availability

Step 2.6 skipped: Phase 04 is documentation/design only and does not depend on a local runtime, installed package, live GitHub account, Actions runner, or service. No availability probes or live operations were performed. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Phase-Boundary`; `.planning/ROADMAP.md#Phase-4-Design--Readiness`]

## Security Domain

OWASP ASVS 5.0.0 is the current published ASVS release consulted for category names. Applicability below is scoped to the future GitHub event/controller/collector surfaces, not a claim of ASVS certification. [CITED: https://asvs.owasp.org/#release; https://cheatsheetseries.owasp.org/IndexASVS.html]

### Applicable ASVS Categories

| ASVS 5.0 category | Applies | Standard control |
|-------------------|---------|------------------|
| V4 API and Web Service | Yes | Restrict API requests to the configured target, validate response identity/shape, and fail closed on unavailable access evidence. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html; https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user] |
| V1 Encoding and Sanitization | Yes | Keep event data out of generated shell code and safely encode sanitized projection data. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html#v1-encoding-and-sanitization; https://docs.github.com/en/actions/reference/security/secure-use#good-practices-for-mitigating-script-injection-attacks] |
| V2 Validation and Business Logic | Yes | Validate event structure and exact command; validate controller inputs and projection source records before use. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html#v2-validation-and-business-logic] |
| V6 Authentication | Yes | Bind actor identity to GitHub event provenance; keep workflow/app identity distinct from the requester. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html; https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property] |
| V7 Session Management | Yes | Scope short-lived installation tokens and keep collector identity separate from effect authority. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html; https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation] |
| V8 Authorization | Yes | Enforce both current repository permission and configured allowlist before each protected effect. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`] |
| V11 Cryptography | Conditional | Use GitHub's built-in Actions event handling; if implementing a direct webhook receiver or App signing flow, use documented signature/token mechanisms rather than custom cryptography. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html; https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks; https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation] |
| V13 Configuration | Yes | Validate the configured target and stable allowlist identities; name the configuration owner and change process. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html#v13-configuration] |
| V16 Security Logging and Error Handling | Yes | Use bounded audit records for rejected nominations and sanitized diagnostics for uncertain effects or source failures. [CITED: https://cheatsheetseries.owasp.org/IndexASVS.html#v16-security-logging-and-error-handling] |

### Known Threat Patterns

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Forged, unattributed, or bot-generated event actor | Spoofing | Use event provenance and stable actor identity; reject ghost/unknown actors; also require current repo role and allowlist. [CITED: https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`] |
| Duplicate/replayed request or edited command | Repudiation / Tampering | Deduplicate durable request identity; accept only a newly created exact command; revalidate before effects; edits/deletions do not create a new request. [CITED: https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks#use-the-x-github-delivery-header; https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment; `.planning/phases/04-design-readiness/04-CONTEXT.md#Nomination-interaction`] |
| Comment text injected into workflow shell | Tampering / Elevation of privilege | Keep event data out of generated shell code; pass as data and validate against the exact allowlisted command. [CITED: https://docs.github.com/en/actions/reference/security/secure-use#good-practices-for-mitigating-script-injection-attacks] |
| Stale or overprivileged Actions token | Elevation of privilege / Information disclosure | Explicit minimum per-job `GITHUB_TOKEN` permission; use a repository-scoped, read-only collector identity; keep write/effect credentials separate. [CITED: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions; https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation] |
| Controller fails after remote request is sent | Tampering / Denial of service | Write-ahead unique attempt record; reconcile authoritative remote outcome; pause UNKNOWN; no takeover/replay until old path is fenced. [CITED: `.planning/phases/04-design-readiness/04-CONTEXT.md#Permission-loss-and-recovery`; `.planning/REQUIREMENTS.md#v0.2-requirements`] |

## Project Constraints (from copilot-instructions.md)

Apply these directives from `.github/copilot-instructions.md` to any future review or diagnostic step: [CITED: `.github/copilot-instructions.md#Credential-safe-reviews-and-diagnostics`]

- Never dump environment variables, Git configuration, authentication output, or raw session logs; do not rely on token-name filtering to protect credentials.
- Inspect only inputs required for a check. Capture command output before it reaches a tool; emit only allowlisted non-sensitive facts, and only a fixed error category on failure. Never pass raw output to another tool or transcript.
- Keep account/credential verification with the operator or designated runner. Use fabricated credentials for diagnostics.
- If a credential appears in output, stop; do not quote, reopen, or delete the active transcript. Report credential type/location without its value and require targeted revocation plus fresh account verification before resuming.

## Sources

### Primary — Official documentation (CITED; MEDIUM confidence)

- [Events that trigger workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) — `issue_comment`, `pull_request`, `pull_request_target`; event types, default SHA/ref and issue-vs-PR behavior.
- [Triggering a workflow](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow) — GITHUB_TOKEN-triggered workflow suppression and approval-required PR workflow runs.
- [Workflow syntax — permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions) — per-workflow/per-job token permission controls.
- [Commit statuses REST API](https://docs.github.com/en/rest/commits/statuses) — status target ref/SHA and create-status API.
- [Check runs REST API](https://docs.github.com/en/rest/checks/runs) — explicit check `head_sha` and GitHub App-only check-run writes.
- [About protected branches — required status checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches#require-status-checks-before-merging) — required check success and expected GitHub App source.
- [Collaborators REST API](https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user) — calculated repository permission/role and maintain-to-write mapping.
- [Webhook events and payloads](https://docs.github.com/en/webhooks/webhook-events-and-payloads#issue_comment) — issue comment action and payload context; [sender](https://docs.github.com/en/webhooks/webhook-events-and-payloads#the-sender-property) caveat.
- [Webhook best practices](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks) — event/action validation, redelivery ID behavior, HTTPS/signature guidance.
- [Actions concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) — concurrency group and cancellation/queue semantics.
- [GitHub App installation authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation) — installation token scope, attribution, and expiry.
- [Secure use reference](https://docs.github.com/en/actions/reference/security/secure-use) — least privilege and untrusted input/script-injection handling.
- [OWASP ASVS](https://asvs.owasp.org/) and [ASVS category index](https://cheatsheetseries.owasp.org/IndexASVS.html) — ASVS 5.0.0 version/category references.

### Project context (dated maps; use as context, not hosted proof)

- `.planning/PROJECT.md` — v0.2 one-target boundary, v1.0 future release, separate gates, and blocked requirements.
- `.planning/REQUIREMENTS.md` and `.planning/ROADMAP.md` — HOST-01/HOST-02/INTAKE-01 obligations and phase boundaries.
- `.planning/phases/04-design-readiness/04-CONTEXT.md` — copied locked decisions and Phase 04 scope.
- `.planning/codebase/ARCHITECTURE.md`, `INTEGRATIONS.md`, `STACK.md`, `TESTING.md`, `STRUCTURE.md` — local v0.1 structure and test conventions; maps dated 2026-12-21, and some describe pre-proof conditions. Phase context warns these maps may predate the v0.1 proof, so use them as context rather than proof. [CITED: `.planning/codebase/ARCHITECTURE.md#Analysis-Date`; `.planning/codebase/INTEGRATIONS.md#Status-note`; `.planning/codebase/STACK.md#Status-note`; `.planning/phases/04-design-readiness/04-CONTEXT.md#Existing-Architecture-and-Validation-Patterns`]
- `.github/copilot-instructions.md` and `.github/skills/factory/SKILL.md` — credential-safe diagnostics and the existing factory's guarded orchestration boundaries.

## Metadata

**Confidence breakdown:**
- Standard stack: MEDIUM — official GitHub API/event docs were reviewed; target configuration and identity behavior have not been tested.
- Architecture: MEDIUM — project maps/context plus documented platform behavior; effect fencing and storage boundaries remain architectural inference.
- Pitfalls: MEDIUM — official docs support trigger, SHA, token, and concurrency cautions; no live validation was authorized or performed.

**Research date:** 2026-12-23  
**Valid until:** 2027-01-06 (GitHub Actions/API behavior and policy surfaces can evolve)
