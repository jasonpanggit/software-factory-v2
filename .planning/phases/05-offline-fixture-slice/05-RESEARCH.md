# Phase 05: Offline Fixture Slice - Research

**Researched:** 2026-12-23\
**Domain:** Python standard-library fixture design; local authorization/controller-state modeling; sanitized projection and scenario outcomes\
**Confidence:** MEDIUM

<user_constraints>
## User Constraints (from CONTEXT.md)

Source for the verbatim constraints below: [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:18-39,79-81]

### Locked Decisions

### Nomination and eligibility
- D-01: Accept only a newly created exact `/factory run` comment on the target issue, attributed to the actor from event provenance; labels are discovery-only. Reject a comment when `issue.pull_request` is present.
- D-02: Require both current repository write/maintain/admin permission and configured allowlist membership; uncertainty denies.
- D-03: Unauthorized attempts produce only a bounded local audit rejection, never an issue denial comment.
- D-04: Deduplicate active nominations by durable request identity. A terminal job requires a fresh eligible comment. Edits and deletions do not authorize a new request.

### Permission loss and controller recovery
- D-05: Re-check eligibility before every protected effect. On loss, pause future effects and reconcile dispatched operations.
- D-06: Resume the same job from its last confirmed step only after a fresh eligible nomination and confirmed outcomes for all in-flight operations. Otherwise remain paused with UNKNOWN; an effect whose permission cannot be bound stays blocked.
- D-07: State revision/CAS, timeout, lease age, heartbeat loss, and Actions concurrency are not external-effect fences or takeover authority. Do not blindly cancel or replay ambiguous effects. Enforce at-most-one controller, bounded concurrency defaulting to one, deferral without mutation, late-write quarantine, explicit genesis/divergence, and wake-up-only hints without authority.

### Projection and truthful fixture outcomes
- D-08: A heartbeat no more than five minutes old is live; older is STALE; absent is UNKNOWN.
- D-09: Preserve last-known stage; stale or missing heartbeat does not imply failure/completion or permit takeover/replay.
- D-10: Keep source-refresh age distinct from heartbeat age; source older than five minutes is stale even when cached heartbeat is recent.
- Each fixture scenario in the Phase 04 specification has its own PASS/FAIL/SKIP/UNKNOWN result; unrun, ambiguous, or skipped cases are never PASS.
- Test the v0.1 regression suite with v0.2 inactive and ensure its issue-comment routing remains unchanged.

### the agent's Discretion

The Phase 05 plan must choose and document finite fixture-only defaults for clock behavior, stable fixture ID formats, controller concurrency, retries, audit retention, and wake-up reconciliation bounds. Values must be asserted by fixtures and must not be presented as production or live configuration. The planner may organize code and test doubles according to repository patterns, provided the v0.1 path remains isolated and every specified scenario maps to a task and observable assertion.

### Deferred Ideas (OUT OF SCOPE)

Live GitHub/Actions/model behavior, hosted parity, exact-head publication path, production publisher/controller/collector identities, canonical shared-state source, and proof of an external-effect fence are Phase 06 or readiness matters. No live guarantee is established by fixtures. Rendered dashboard UI and v1.0 release criteria are out of scope.
</user_constraints>

## Summary

Use the existing Python 3 standard-library and `unittest` conventions, but keep Phase 05 implementation behind new v0.2-only fixture seams. The repository’s current `factory/bin/job`, nominated single-issue helpers, dashboard HTML, and their tests implement or verify v0.1 paths; use them as pattern references, not as v0.2 state, authority, or event-routing code. Phase 04 tasks already divide the work into intake, controller/effect handling, sanitized projection, and per-scenario reporting/regression work. [VERIFIED: .planning/codebase/ARCHITECTURE.md:38-61; specs/002-controlled-multi-host-proof/tasks.md:51-58; factory/bin/job:1-17]

The request is explicitly research-only. `.planning/STATE.md` records Phase 04 as the current phase awaiting review, while the Phase 05 roadmap/context defines this as preparatory planning and makes explicit Gate A a prerequisite for implementation. This research neither advances the active phase nor grants Gate A/B approval. No tests, runtime probes, external lookups, or validation were run. [VERIFIED: .planning/STATE.md:4-6,22-30; .planning/ROADMAP.md:118-126; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12]

**Primary recommendation:** Plan four isolated fixture seams—admission, controller/state decisions, projection, and scenario reporting—with synthetic adapters only. Map every spec scenario to a specific test and observable assertion; preserve the existing v0.1 entry path unchanged. Do not claim that fixtures prove live GitHub/Actions identity, authorization, effect fencing, or recovery. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:55-58; specs/002-controlled-multi-host-proof/spec.md:65-65,111-115]

## Architectural Responsibility Map

The tier assignments below are conceptual: the codebase describes a deterministic local CLI, not a deployed API service. [VERIFIED: .planning/codebase/ARCHITECTURE.md:38-61,73-85] [ASSUMED: applying the conventional backend tier labels to the future fixture modules]

| Capability | Primary Tier | Secondary Tier | Rationale |
|---|---|---|---|
| Event provenance, eligibility, deduplication, request invalidation | API / Backend (pure local policy seam) [ASSUMED] | Local fixture runner | These decisions determine whether a nomination may create or resume work; Phase 04 assigns admission and permission fixtures to T001. No event service is in scope. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:55] |
| Controller ownership, effect authorization, retry/reconciliation decisions | API / Backend (pure local policy seam) [ASSUMED] | Database / Storage (synthetic state-store adapter) [ASSUMED] | The phase tests state/effect decisions against stub observations; it does not establish a real cross-host fence or shared-state service. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:56; .planning/phases/04-design-readiness/04-READINESS.md:17-33] |
| Sanitized job projection and freshness badges | API / Backend (projection function) [ASSUMED] | Browser / Client is deliberately out of scope | T003 calls for projection fixtures and separate heartbeat/source freshness; the Phase 05 context excludes rendered UI. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:57; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12] |
| Scenario outcomes and regression reporting | Local CLI / test harness | — | T004 owns one outcome per scenario and the v0.1 isolation regression; no hosted workflow or model is needed. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:58] |

## Standard Stack

### Core

| Library / tool | Version | Purpose | Why standard |
|---|---|---|---|
| Python | 3.10+ minimum (not an environment-version observation) | Fixture logic and local runner | The existing doctor enforces “Python 3.10 or newer is required”; current implementation files use standard-library modules. [VERIFIED: factory/bin/doctor:31-35; .planning/codebase/ARCHITECTURE.md:73-85] |
| `unittest` | Python standard library | Unit and local fixture tests | Existing tests use `unittest.TestCase`; `factory/checks.sh` runs unittest discovery. [VERIFIED: .planning/codebase/TESTING.md:9-25; factory/checks.sh:1-5] |
| `unittest.mock`, `tempfile`, `pathlib`, `runpy` | Python standard library | Inject fake boundaries, isolate files, and load script-style modules | These are established patterns in `tests/test_factory.py` and the focused state/projection test modules. [VERIFIED: tests/test_factory.py:3-29,59-80; tests/test_validation_state.py:1-16; tests/test_dashboard_proof.py:1-25] |

### Supporting

| Library / tool | Version | Purpose | When to use |
|---|---|---|---|
| `json` and `hashlib` | Python standard library | Serialize fixture state and bind a test record to its synthetic evidence | Use only where a fixture needs deterministic state/evidence comparison; existing validation helpers use JSON and evidence digests. [VERIFIED: factory/bin/_validation_state.py:1-15,224-229; factory/bin/_validation_report.py:1-12] |
| `datetime` / injected clock callable | Python standard library / new seam | Exercise heartbeat and source-refresh boundaries deterministically | A fixed timestamp is present in dashboard fixtures, while `factory/bin/job::now()` reads wall time. Add a v0.2-only clock seam rather than reusing `job.now()`. [VERIFIED: tests/test_dashboard_proof.py:41-51; factory/bin/job:92-94] |

### Alternatives Considered

| Instead of | Could use | Tradeoff |
|---|---|---|
| New standard-library fixture modules | New web framework, GitHub SDK, Actions client, or browser automation dependency | The phase forbids live boundaries and rendered UI; additional packages would not improve the required deterministic local assertions. Keep the fixture stack dependency-free. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12,72-81; .planning/codebase/ARCHITECTURE.md:73-85] |
| Synthetic in-memory adapters | Existing `gh`/Actions/model invocation paths | Real integrations are explicitly deferred and would exceed the offline-only scope. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12,79-81] |

**Installation:** None recommended; the existing stack is standard-library-only. Do not add a package just for fixtures. [VERIFIED: .planning/codebase/ARCHITECTURE.md:73-85; .planning/codebase/TESTING.md:9-15]

**Package legitimacy audit:** Not applicable because this research recommends no external package installation. No registry or package legitimacy checks were run. [VERIFIED: .planning/codebase/ARCHITECTURE.md:73-85]

## Project Constraints (from copilot-instructions.md)

- Apply credential-safe handling to reviews and diagnostics: never dump environment values, Git configuration, authentication output, or raw session logs; token-name filters do not make such dumps safe. [VERIFIED: .github/copilot-instructions.md:19-21]
- Inspect only required inputs. Capture stdout/stderr before output; expose only allowlisted sanitized facts or a fixed error category; never pass raw output to another tool, agent, or transcript. Use fabricated credentials if testing diagnostics. [VERIFIED: .github/copilot-instructions.md:23]
- If any credential appears in tool output, stop, do not quote or reopen it, leave the transcript intact, and report only its type/location while keeping live work paused pending operator-led revocation and verification. [VERIFIED: .github/copilot-instructions.md:24]
- Begin file-changing work through a GSD command and do not edit the repository outside the GSD workflow unless explicitly asked to bypass it. This artifact is being produced as the requested GSD research output; it does not authorize product-code changes. [VERIFIED: .github/copilot-instructions.md:274-282]
- A proposal, review, or earlier approval is not authorization for new scope or live activity; preserve explicit Gate A/Gate B and action-specific boundaries. [VERIFIED: .github/copilot-instructions.md:288-299; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12]

## Likely Change Surfaces and Reusable Patterns

### Recommended Phase 05 surfaces

| Surface | Planning target | Reusable pattern / caution |
|---|---|---|
| Admission | `offline_fixtures/phase05/_intake.py` and `test_intake.py` (05-01/T001). | Use explicit synthetic event/permission records and fake adapters. Keep event parsing and permission/allowlist decisions separate from side effects; pair refused state/effect assertions with permitted controls. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:55] |
| Controller and state/effect decisions | `_controller.py` and `test_controller.py` in the same isolated directory; share T001's fixture store (05-01/T002). | Use temporary state, deterministic interleavings and recorder controls; do not import v0.1 validation state as authority. [VERIFIED: tests/test_validation_state.py:15-82; specs/002-controlled-multi-host-proof/tasks.md:56] |
| Projection | Isolated `_projection.py` and `test_projection.py` (05-01 tracer, 05-02/T003), separate from `factory/dashboard.html`. | `_dashboard_proof._safe_job()` is an allowlist example; the nominated pipeline schema and browser proof are not Phase 05 interfaces. [VERIFIED: factory/bin/_dashboard_proof.py:42-80; tests/test_dashboard_proof.py:240-268] |
| Outcomes and scenario runner | Isolated `_report.py`, `test_tracer.py` and `test_report.py` (05-01 tracer, 05-02/T004b). | Borrow fail-closed ideas only; do not reuse the v0.1 two-case inventory or report fields. [VERIFIED: factory/bin/_validation_state.py:34-54; factory/bin/_validation_report.py:18-43] |
| Regression gate | Isolated `test_isolation.py` (05-02/T004a); do not extend legacy discovery; preserve `factory/checks.sh`, `factory/bin/job` and `factory/config.json`. | The existing suite discovers only legacy `tests/`; future execution requires a scoped Phase 05 Gate A and confirmed confinement. [VERIFIED: factory/checks.sh:1-5; .planning/codebase/TESTING.md:9-25; specs/002-controlled-multi-host-proof/tasks.md:55-58] |

### Files to treat as references, not Phase 05 modification targets

- `factory/bin/job` is the current state-transition CLI and imports v0.1 configuration and effect helpers; changing it risks coupling fixture behavior to the historical pipeline. [VERIFIED: factory/bin/job:1-17,65-80]
- `factory/bin/_validation_state.py`, `_validation_report.py`, and `_dashboard_proof.py`, with `tests/test_validation_state.py` and `tests/test_dashboard_proof.py`, are existing nominated-validation proof components. Their patterns are useful; their run schema, two scenario names, projection schema, and browser behavior are not the v0.2 contract. [VERIFIED: factory/bin/_validation_state.py:1-15,34-54; factory/bin/_validation_report.py:1-24; factory/bin/_dashboard_proof.py:1-50; tests/test_validation_state.py:1-16; tests/test_dashboard_proof.py:1-25]
- `factory/config.json` currently contains v0.1 queue settings, including a concurrency value and `max_rounds`; do not present those as v0.2 fixture defaults. [VERIFIED: factory/config.json:1-4]
- `factory/dashboard.html` is a reference only; Phase 05 is sanitized projection/badge fixtures, not dashboard UI work. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12]

## Finite Fixture Defaults: Evidence and Planner Decisions

The context requires Phase 05 to choose finite fixture-only values and assert them. These are the resolved plan choices, not observed runtime results or production settings. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:27-39]

| Setting | Final fixture decision | Source / verification owner |
|---|---|---|
| Clock behavior | Inject frozen `2026-01-01T00:05:00Z`; tick explicitly in whole seconds, parse canonical UTC seconds, reject future inputs, and assert independent heartbeat/source ages at 300 and 301 s. Stage enum: INTAKE/EXECUTING/GATE/REVIEW/DONE/FAILED/PAUSED. | Spec Kit AC-05–07, D-08–D-10; 05-01 tracer defines the contract, 05-02 T003 expands it. |
| Stable fixture IDs | Repository/issue/comment/actor each have 8 lowercase hex digits; `req-` or `job-` precedes the hyphen-separated founding parts. `att-` uses the same founding parts plus hyphen-separated 2-digit step and attempt ordinals. Dedup key is repo/issue/comment. | Spec Kit AC-01–03, D-01/D-04/D-07; 05-01 tracer/T001/T002. No provider ID claim and no reuse of v0.1's run ID format. |
| Controller concurrency | One designated controller, one executing job slot and at most one unresolved protected effect/reservation per target; a paused unresolved job holds the slot. | Spec Kit AC-03/D-07; 05-01 T002, including isolation on distinct issue IDs. |
| Retry limit | One retry (two attempts total) per job/effect step after confirmed retryable failure only; unchanged on restart, and reservations or observations do not authorize a retry. | Spec Kit AC-03/D-07; 05-01 T002 tests retry and both reservation crash points. |
| Audit retention | Persist newest two enum-reason-only records, ordered by array position, no sequence counter. | Spec Kit AC-01/D-03; 05-01 T001 asserts three rejections retain the last two after reopen. |
| Wake-up reconciliation bound | One hint ID observed per invocation in stable order. Cursor advances even on UNKNOWN; two hints need not be two in-flight operations. No authoritative mutation or dispatch authority. | Spec Kit AC-03/D-07; 05-01 T002. |

## Architecture Patterns

### Data flow (fixture-only)

```text
Synthetic event + target + permission snapshot
                  │
                  ▼
       admission / revalidation policy
          ├── ineligible/uncertain ──► bounded local rejection record
          └── eligible request ───────► durable-request fixture state
                                             │
                            wake-up hint ────┤ (hint only; no authority)
                                             ▼
                                  controller decision seam
                           ├── contention / UNKNOWN / stale ─► defer or pause
                           └── authorized confirmed step ───► fake effect sink
                                             │
                                             ▼
                              synthetic state/projection input
                                             │
                       source status + source age ─┐
                       heartbeat + stage ──────────┤
                                                   ▼
                                  allowlisted projection + badges
                                                   │
                                                   ▼
                         one PASS/FAIL/SKIP/UNKNOWN per scenario
```

This is a proposed test data flow, not a production service or live adapter. All boundary inputs and effects must be local synthetic fixtures; the wake-up is a hint, and controller/effect authority is asserted separately. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12,27-35; specs/002-controlled-multi-host-proof/tasks.md:55-58] [ASSUMED: module boundaries shown in this diagram]

### Pattern 1: Separate decision logic from fake effect dispatch

**What:** Feed deterministic event, permission, state, and effect-observation objects into the v0.2 decision seam. Track fake-sink calls and assert zero calls for rejected, paused, ambiguous, or competing-controller cases. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:55-56]

**When to use:** Intake rejection, permission loss, UNKNOWN in-flight outcome, contention, stale revision, genesis/divergence, and no-replay scenarios. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:35-57]

**Example pattern:** Existing local state code puts unstarted work in UNKNOWN rather than assuming success:

```python
"scenarios": {"failing-check": {"result": "UNKNOWN", "job": None},
              "success": {"result": "UNKNOWN", "job": None}},
"dashboard": "UNKNOWN", "blocker": None,
```

This exact snippet is a v0.1 validation pattern only; Phase 05 needs its own full scenario inventory and must not import this two-scenario schema. [VERIFIED: factory/bin/_validation_state.py:50-52; factory/bin/_validation_report.py:18-21]

### Pattern 2: Allowlist projection, not raw-state serialization

**What:** Build projection output from a known set of fields and permitted values; do not serialize raw fixture/event/job dictionaries. [VERIFIED: factory/bin/_dashboard_proof.py:42-80]

**Example:**

```python
for key, allowed in (("stage", STAGES), ("remote_gate", ("PASS", "FAIL")),
                     ("blocker", BLOCKER_TEXT), ("merge", ("confirmed", "not attempted"))):
    if source.get(key) in allowed:
        fields[key] = source[key]
```

This is an exact existing allowlist pattern, not a v0.2 schema. The Phase 05 projection must independently allowlist host/source status, source-refresh time, heartbeat time, last-known stage, and badge values, without adding UI rendering. [VERIFIED: factory/bin/_dashboard_proof.py:48-51; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:30-35]

### Pattern 3: Isolated temporary state and explicit refusal assertions

Use `unittest.TestCase`, `tempfile.TemporaryDirectory()`, deterministic fake records, and `Mock`/`patch` for boundaries. Prefer real temporary file I/O where persistence behavior matters; mock only external-effect boundaries. The existing suite also checks `assert_not_called()` on denied paths. [VERIFIED: .planning/codebase/TESTING.md:67-125; tests/test_validation_state.py:15-32; tests/test_dashboard_proof.py:178-190]

### Anti-Patterns to Avoid

- **Extending v0.1 job routing for v0.2 events:** The existing `job` CLI is the v0.1 state/effect path; keep a new fixture entry point isolated and prove the legacy suite remains unaffected. [VERIFIED: factory/bin/job:1-17; specs/002-controlled-multi-host-proof/tasks.md:58]
- **Treating a clock, CAS, lease, or heartbeat as an effect fence:** These values do not grant takeover or replay authority. Keep ambiguous operations blocked and reconcile only from explicit synthetic confirmed outcomes. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:27-34; specs/002-controlled-multi-host-proof/spec.md:52-57]
- **Combining source freshness and job liveness:** A recent heartbeat cannot refresh stale source data; missing heartbeat is UNKNOWN, and last-known stage remains visible without inferred completion/failure. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:30-34]
- **Promoting unrun or ambiguous fixtures to PASS:** Keep one result for every spec scenario; report SKIP/UNKNOWN honestly and preserve each case separately. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:28-29,65-65]
- **Logging raw event bodies or using live adapters in tests:** Keep audits and output bounded/sanitized, and use only synthetic/local fixtures. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:33-39,111-115; .github/copilot-instructions.md:21-24]

## Don't Hand-Roll

| Problem | Don't build | Use instead | Why |
|---|---|---|---|
| Test framework and isolation | A custom test runner or external mock framework | `unittest`, `unittest.mock`, and `tempfile.TemporaryDirectory()` | These are the repository’s existing stdlib patterns. [VERIFIED: .planning/codebase/TESTING.md:9-15,97-125] |
| Dashboard UI for this phase | New HTML/JS rendering or browser automation | A pure sanitized projection and badge-state fixtures | UI is expressly out of scope; projection fixtures are the deliverable. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12] |
| Live boundary simulation | `gh`, Actions, model, or sandbox adapters | Synthetic event/state/permission records and a fake effect sink | Phase 05 may not access those systems; local fixtures cannot prove their guarantees. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12,79-81] |
| Controller authority proof | A CAS revision, timeout, lease age, heartbeat, or Actions concurrency as a fence | A fixture assertion that these signals alone never transfer authority; keep live fence proof deferred | The design explicitly rejects those signals as external-effect fences or takeover authority. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:27-28] |

**Key insight:** Existing code provides local testing and projection patterns, but Phase 04 records that it identified no existing hosted/event-intake or cross-host effect-fencing implementation analog. Phase 05 should test the bounded decision model without presenting it as an implemented live guarantee. [VERIFIED: .planning/phases/04-design-readiness/04-PATTERNS.md:190-196]

## Common Pitfalls

### 1. Phase boundary leakage

**What goes wrong:** A test helper starts using the v0.1 CLI, `gh`, Actions, model dispatch, sandbox state, or dashboard browser code and changes the meaning of the offline proof.\
**Why it happens:** v0.1 already contains nominated single-issue and browser-proof helpers with similar vocabulary.\
**How to avoid:** Keep fixture modules separate; use fake adapters and local test records; preserve v0.1 tests unchanged and run them only under the later approved Gate A plan.\
**Warning signs:** Imports from `job`, `_nominated_*`, or `_dashboard_proof` in new v0.2 authority code; any external command/API call; edits to `factory/dashboard.html`. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12; factory/bin/job:1-17; specs/002-controlled-multi-host-proof/tasks.md:55-58]

### 2. Stale source shown as live because heartbeat is recent

**What goes wrong:** A projection reports current shared-state data from a recent cached heartbeat even when the source refresh is older than five minutes.\
**How to avoid:** Carry separate fixture timestamps/statuses for heartbeat and source refresh; assert both at exactly five minutes and just beyond it.\
**Warning signs:** One `updated_at` field drives both liveness and source badge, or the last-known stage disappears on stale/missing heartbeat. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:30-34; specs/002-controlled-multi-host-proof/spec.md:59-64]

### 3. Scenario aggregation hides unknown coverage

**What goes wrong:** A single summary PASS obscures an unrun, skipped, or ambiguous scenario.\
**How to avoid:** Emit an individual result for each spec row and include the case identity and sanitized assertion/evidence summary; never infer PASS from a missing result.\
**Warning signs:** A default result of PASS, an aggregate-only report, or fewer result rows than the scenario table. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:28-29,33-65]

### 4. Local race simulation mistaken for a distributed fence

**What goes wrong:** Tests pass because of a local lock/CAS while implying delayed remote writes cannot land after a controller handoff.\
**How to avoid:** Use fixtures to assert no handoff/replay on uncertainty; label any local contention outcome as fixture evidence only.\
**Warning signs:** “CAS passed” or “timeout elapsed” is treated as permission to transfer control. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:27-28; .planning/phases/04-design-readiness/04-READINESS.md:12-15]

### 5. Sanitized dashboard fixtures accidentally expose untrusted values

**What goes wrong:** Raw comment text, arbitrary source values, filesystem paths, URLs, or diagnostic details reach the projection/report.\
**How to avoid:** Use allowlists and fixed error categories; include malicious-looking synthetic values in tests and assert they are absent from serialized output.\
**Warning signs:** Projection code copies an entire source dictionary, or tests assert only that expected fields exist without checking forbidden fields. [VERIFIED: factory/bin/_dashboard_proof.py:42-80; tests/test_dashboard_proof.py:240-268; .github/copilot-instructions.md:21-24]

## State of the Art

| Existing approach | Phase 05 approach | Change | Impact |
|---|---|---|---|
| v0.1 job state/effects use the existing local CLI and nominated-validation proof helpers. | New v0.2-only synthetic fixture seams and per-scenario outcomes. | Isolate the fixture slice; do not extend or reinterpret v0.1 runtime records. | Offline evidence supports planning/review only and does not clear HOST-01/HOST-02 or live INTAKE-01 acceptance. [VERIFIED: factory/bin/job:1-17; specs/002-controlled-multi-host-proof/tasks.md:55-58; .planning/REQUIREMENTS.md:135-143] |

**Deprecated/outdated:** None recommended or introduced for this fixture slice. The v0.1 proof modules are not deprecated; they are simply not the v0.2 contract. [VERIFIED: .planning/codebase/TESTING.md:9-25; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12]

## Phase 05 Scenario → Implementation/Test Map

Every expected behavior below comes from the Phase 04 scenario table. “Admission”, “controller”, “projection”, and “outcome/regression” refer to the future isolated v0.2 fixture seams, not existing source files. The task mapping follows the sequenced Phase 05 tasks T001–T004; the suggested new filenames in the prior section are provisional. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:33-65; specs/002-controlled-multi-host-proof/tasks.md:55-58] [ASSUMED: future module/file allocation]

| Spec scenario | Likely implementation/test area | Observable PASS assertion |
|---|---|---|
| Nomination provenance | Admission / T001 | Only a created exact command with matching target and event-attributed actor is admitted. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:33] |
| Deduplication | Admission / T001 | Redelivery or a second comment during an active job creates no second job/run. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:34] |
| Edited-request invalidation | Admission / T001 | Changed original request cannot start/resume; protected-effect sink has zero calls. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:35] |
| Deleted-request invalidation | Admission / T001 | Missing original request cannot start/resume; protected-effect sink has zero calls. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:36] |
| PR-comment rejection | Admission / T001 | `issue.pull_request` presence rejects the exact command. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:37] |
| Permission denial | Admission / T001 | Ineligible role or absent allowlist membership creates only bounded local audit rejection. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:38] |
| Permission uncertainty | Admission / T001 | Unavailable/ambiguous permission denies and produces no issue comment or protected effect. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:39] |
| Fresh nomination after terminal completion | Admission / T001 | A new eligible comment may create a new job; the prior terminal request is not reused. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:40] |
| Pause on permission loss | Controller / T002 | Future effects are blocked and in-flight work is reconciled without replacement dispatch. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:41] |
| Fresh authorized resume | Admission + controller / T001–T002 | Same job resumes at last confirmed step only after fresh eligibility and all in-flight results are confirmed. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:42] |
| UNKNOWN outcome | Controller / T002 | Job remains paused; no replay/replacement effect is dispatched. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:43] |
| Unbound effect permission | Admission + controller / T001–T002 | Protected effect sink receives no call when permission cannot be bound. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:44] |
| Bounded retry | Controller / T002 | Retry beyond the plan-declared limit is refused, and restart does not reset the count. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:45] |
| Unique attempt identities | Controller / T002 | Permitted separate attempts have distinct stable fixture IDs; reconciliation does not create another attempt. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:46] |
| Late-write quarantine | Controller/state / T002 | A delayed synthetic result cannot advance authoritative fixture state. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:47] |
| Controller contention | Controller / T002 | Competing controller defers with zero model dispatch and zero job/PR/check/merge mutations. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:48] |
| Stale revisions | Controller/state / T002 | Stale write is rejected and does not transfer authority. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:49] |
| State genesis | Controller/state / T002 | One fixture record initializes state without overwriting a competing genesis. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:50] |
| State divergence | Controller/state / T002 | Divergence pauses; no record is silently selected or overwritten. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:51] |
| CAS-only handoff refusal | Controller/state / T002 | Revision change alone never permits an effect-authority handoff. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:52] |
| Ambiguous-effect replay refusal | Controller / T002 | Ambiguous effect is neither blindly replayed nor cancelled. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:53] |
| Timeout and heartbeat takeover refusal | Controller / T002 | Neither timeout nor heartbeat loss transfers authority or permits takeover. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:54] |
| Job-failure isolation | Controller / T002 | One job failure leaves an unrelated job eligible to progress within the declared controller limit. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:55] |
| Shared-authority pause | Controller / T002 | Shared-authority or repository-safety uncertainty pauses affected jobs. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:56] |
| Wake-up-only reconciliation | Controller / T002 | Declared reconciliation bound is honored; wake-up produces no authority, dispatch, or takeover. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:57] |
| Stale-head evidence | Projection/evidence / T003 | Evidence for a SHA different from the expected head cannot satisfy the gate. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:58] |
| Successful-empty | Projection / T003 | Successful empty source read is distinct from stale or unavailable. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:59] |
| Stale source | Projection / T003 | Stale-source badge remains even with a recent cached heartbeat. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:60] |
| Unavailable source | Projection / T003 | Failed source read is explicitly unavailable, not successful-empty. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:61] |
| Active-job liveness | Projection / T003 | Recent heartbeat is live; missing heartbeat is UNKNOWN independently of source status. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:62] |
| Five-minute heartbeat and source boundary | Projection / T003 | Exactly five minutes remains within the limit; older heartbeat is STALE and older successful source refresh is separately badged. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:63] |
| Last-known stage | Projection / T003 | Last reported stage stays visible without inferred completion, failure, or authority. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:64] |
| v0.1 regression isolation | Outcome/regression / T004 | Existing suite passes with v0.2 inactive; adding the fixture path alone does not change v0.1 issue-comment routing. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:65; specs/002-controlled-multi-host-proof/tasks.md:58] |

**Outcome vocabulary:** The specification states: “Report a separate PASS, FAIL, SKIP, or UNKNOWN for every case in Offline Fixture Scenarios. Skipped, unexecuted, or ambiguous behavior is not PASS.” Keep scenario outcomes individually available even if a summary is added. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:28-29]

## Security Domain

The project configuration contains `"security_enforcement": true`. Phase 04's local design contract marks the following ASVS 5.0.0 category sets as applicable by surface; this research did not consult the external ASVS catalog, so it preserves the project's category IDs without asserting category titles. This is design coverage, not certification or live security evidence. [VERIFIED: .planning/config.json:51; specs/002-controlled-multi-host-proof/spec.md:101-109]

> `| Surface | ASVS 5.0.0 category/control references | Design mitigation | Status | Evidence/source | Open high/critical blocker |`\
> `| event intake | V1, V2, V6, V8, V13, V16 | Treat payload as data; bind identity, exact command, permission, allowlist and bounded audit | OPEN | 04-RESEARCH; AC-01/02 | Permission-query identity and effect-bound eligibility |`\
> `| controller/dispatch | V2, V4, V8, V16 | Validate targeting, scope authority, pause unknown effects, sanitize evidence | OPEN | 04-RESEARCH; AC-02/03 | External-effect fence and reconciliation |`\
> `| collector/projection | V1, V2, V4, V8, V16 | Validate source, sanitize projection, separate collector authority and freshness | OPEN | 04-RESEARCH; AC-04–07 | Canonical state source and collector permissions |`\
> [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107-109]

| ASVS category ID | Applies per the project mapping | Fixture control |
|---|---|---|
| V1 | Yes, intake/projection | Keep synthetic adapters and allowlisted projection boundaries explicit; reject unexpected fields. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107,109] |
| V2 | Yes, all three surfaces | Model actor and permission as synthetic provenance inputs; fail closed on missing/ambiguous evidence. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107-109] |
| V4 | Yes, controller/projection | Assert effect sink has no call on unbound permission, competing controller, or uncertain authority. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:108-109] |
| V6 | Yes, intake per project mapping; no cryptographic guarantee is proven | Reuse deterministic local evidence-binding patterns only where needed; do not claim hashes/CAS are external-effect fences. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:27-28] |
| V8 | Yes, all surfaces | Keep rejection audit and reports bounded and sanitized; never project raw event bodies, diagnostics, or secrets. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107-109,115; .github/copilot-instructions.md:21-24] |
| V13 | Yes, intake/projection design boundary only; no live service | Exercise request-shape and deny behavior using local fixtures only; do not add or invoke a network endpoint. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107,109; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:10-12] |
| V16 | Yes, all three surfaces | Use bounded, allowlisted audit fields and fixed error categories; no issue denial comment or raw log output. [VERIFIED: specs/002-controlled-multi-host-proof/spec.md:107-109,115; .github/copilot-instructions.md:23-24] |

## Code Examples

The existing projection helper defines the allowed stage vocabulary explicitly:

> `STAGES = ("intake", "needs-info", "spec", "build", "gate", "review", "approve",`\
> `          "merging", "needs-human", "merged", "rejected")`\
> [VERIFIED: factory/bin/_dashboard_proof.py:31-32]

Its allowlist pattern is shown in Architecture Patterns. Treat both excerpts as examples only: Phase 05 requires a separate projection contract for source status, heartbeat liveness, source freshness, and last-known stage; do not copy this v0.1 stage schema into v0.2. [VERIFIED: factory/bin/_dashboard_proof.py:42-80; .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:30-35]

## Assumptions Log

| # | Claim | Section | Risk if wrong |
|---|---|---|---|
| A1 | Resolved in plans: isolated `offline_fixtures/phase05/` modules and tests; provisional `_v02_*` naming was not adopted. | 05-01/02 artifact lists | No legacy discovery or entry-point coupling. |
| A2 | Resolved in plans: use synthetic component IDs, not the v0.1 run-ID format. | Finite Fixture Defaults; 05-01 T001/T002 | No GitHub identity-format claim. |
| A3 | Resolved in plans: fixed UTC anchor and explicit second ticks. | 05-01 tracer; 05-02 T003 | Threshold evidence remains fixture-only. |
| A4 | Resolved in plans: newest two audit records and one observation per wake-up. | 05-01 T001/T002 | Bounded local behavior, not live settings. |

## Open Questions

All four fixture questions are closed in revision iteration 1. This does not resolve any live readiness blocker.

1. **Clock — resolved (05-01 tracer; 05-02 T003, D-08–D-10).** Inject `2026-01-01T00:05:00Z`, canonical UTC seconds only, explicitly advance by whole seconds, and apply the independent 300 s inclusive boundary to heartbeat and source; preserve last-known stage.
2. **Identity — resolved (05-01 T001/T002, D-01/D-04/D-07).** Use 8 lowercase hex digits for each repo/issue/comment/actor part; `req-` and `job-` use those four hyphen-separated parts, `att-` adds two 2-digit ordinals. Consume distinct eligible nonpaused-active deliveries without authority; a fresh eligible paused nomination can only become a candidate on the same job. Preserve consumption across terminal completion; eligible new jobs require a strictly post-terminal trusted creation ordinal.
3. **Bounds — resolved (05-01 T001/T002, D-03/D-05–D-07).** One designated controller, one executing slot and at most one unresolved effect; one retry, two total attempts per step; newest two ordered enum-only audit records without a counter; one hint observation per wake-up with cursor advancement even on UNKNOWN and no authoritative change. Store uses explicit virgin observation, exclusive genesis and a stable target-wide local lock; tests interleave separate instances and stop at both durable reservation crash points.
4. **Reporting — resolved (05-01 tracer; 05-02 T004a/b, AC-08).** Use `phase05-fixture-report-v1` JSON with `scope: offline-fixtures-only`, `live_acceptance: false` and 33 ordered `scenarios` containing only `name`, `verdict`, `reason`. Canonical EvidenceUnknown travels separately from errors and skips; unconfirmed Gate A/baseline/confinement/temp scope or incomplete regression evidence yields UNKNOWN/nonzero, actual executed regression failure is FAIL/nonzero. Named canaries are separate from the 33 and execute through the real runner. The outer command captures both streams and only emits revalidated JSON or a fixed category. See T004b for the exact reason allowlist.

## Validation and Environment Notes

- `.planning/config.json` contains `"nyquist_validation": false`; the formal Validation Architecture section is therefore omitted. [VERIFIED: .planning/config.json:26]
- Environment probes were not run because the request limits work to repository reads. No new external dependency is recommended; the existing test command is `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`. This command is a future plan/verification reference, not a command run in this research. [VERIFIED: factory/checks.sh:5]
- Phase 05 can remain offline and standard-library-only; the current full suite uses temporary local files/repos and mocked external boundaries, so execute it only under the separately approved Gate A plan. [VERIFIED: .planning/codebase/TESTING.md:67-125; specs/002-controlled-multi-host-proof/tasks.md:55-58]
- T004a specifies a common fail-closed preflight for standalone and full runner, using explicit maintainer scope (including temporary synthetic Git commits), byte-pinned legacy inputs, macOS `/usr/bin/sandbox-exec` with `deny network*`, a local-only confinement probe and file-only Git transport. These are execution requirements, not evidence that confinement works. The ordinary legacy command and its protections stay untouched.
- Revision iteration 1 validated the six exact decoded plan command bodies with `bash -n` on stdin and `ast.parse` on each embedded Python payload (including the nested standalone payload). Each result is recorded alongside its command. Planned implementation targets were not created, and no fixture, confinement or regression command was executed.

## Sources

### Primary local sources (HIGH confidence for their stated scope)

- `.planning/phases/05-offline-fixture-slice/05-CONTEXT.md` — locked decisions, discretion, deferred scope, Gate A and fixture-only boundary.
- `specs/002-controlled-multi-host-proof/spec.md` — acceptance criteria, all 33 offline scenarios, expected outcomes, ASVS surface mapping.
- `specs/002-controlled-multi-host-proof/tasks.md` — task grouping T001–T004 and Gate A/Gate B boundary.
- `.planning/ROADMAP.md` and `.planning/REQUIREMENTS.md` — Phase 05 boundaries and Phase 06 final acceptance status for HOST-01/HOST-02/INTAKE-01.
- `factory/bin/_validation_state.py`, `factory/bin/_validation_report.py`, `factory/bin/_dashboard_proof.py`, and corresponding tests — existing local patterns; these remain v0.1 proof code.
- `.github/copilot-instructions.md` — required project security and credential-safe diagnostics constraints.

### Secondary local orientation sources (MEDIUM confidence; dated mapping)

- `.planning/codebase/ARCHITECTURE.md`, `.planning/codebase/STRUCTURE.md`, `.planning/codebase/TESTING.md` — standard stack and test conventions; use current source files where these summaries differ.
- `.planning/phases/04-design-readiness/04-READINESS.md` and `04-PATTERNS.md` — readiness blockers and statement that no hosted/event-intake or cross-host effect-fencing implementation analog was identified.
- `.planning/STATE.md` — current phase/scope check; its chronology contains older entries, so it is not treated as authorization for Phase 05 implementation.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — directly grounded in current Python scripts, test files, and checks entrypoint. [VERIFIED: factory/bin/doctor:31-35; tests/test_factory.py:1-29; factory/checks.sh:1-5]
- Architecture: MEDIUM — Phase 05 has no implementation yet; proposed seams are based on task boundaries and the existing CLI/test structure. [VERIFIED: specs/002-controlled-multi-host-proof/tasks.md:51-58; .planning/codebase/ARCHITECTURE.md:38-61]
- Pitfalls: HIGH — grounded in locked Phase 04 decisions and current sanitized projection/state tests. [VERIFIED: .planning/phases/05-offline-fixture-slice/05-CONTEXT.md:27-35; tests/test_dashboard_proof.py:240-268]
- Fixture defaults and report schema: resolved plan decisions (not runtime verified), grounded in D-01–D-10 and Spec Kit AC-01–08/T001–T004; see the four closed questions and task-level assertions.

**Research date:** 2026-12-23\
**Valid until:** 2027-01-22 (stable local Python/unittest patterns; revisit if the phase scope or project conventions change)
