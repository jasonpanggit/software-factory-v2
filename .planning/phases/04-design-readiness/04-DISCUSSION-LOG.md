# Phase 4: Design & Readiness - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-23
**Phase:** 4-Design & Readiness
**Areas discussed:** Nomination interaction, Permission loss, Dashboard liveness

---

## Nomination interaction

### Explicit nomination trigger

| Option | Description | Selected |
|--------|-------------|----------|
| Issue comment `/factory run` | Newly created command comment on the target issue; actor is taken from GitHub event provenance. | [x] |
| Workflow dispatch | Maintainer starts an issue-specific `workflow_dispatch`. | |
| Both | Support both explicit triggers with identical authorization and deduplication rules. | |

**User's choice:** Issue comment `/factory run`.
**Notes:** Only a newly created comment by a currently eligible maintainer counts.

### Unauthorized request

| Option | Description | Selected |
|--------|-------------|----------|
| Audit locally | Record a bounded rejection without an issue comment. | [x] |
| Denial comment | Post a concise denial comment on the issue. | |
| Other | Other policy. | |

**User's choice:** Audit locally; no issue comment.
**Notes:** No additional rule supplied.

### Duplicate and retry behavior

| Option | Description | Selected |
|--------|-------------|----------|
| Idempotent while active; fresh comment after terminal | Do not create a second active job; require a new authorized comment after a terminal job. | [x] |
| Never repeat | Never allow another run for an issue after any job exists. | |
| Other | Other policy. | |

**User's choice:** Idempotent while active; fresh authorized comment after terminal.
**Notes:** Edits, reactions, and label changes are not new requests.

---

## Permission loss

### Nominator loses eligibility after start

| Option | Description | Selected |
|--------|-------------|----------|
| Re-check and pause | Re-check each protected effect; pause future effects and require a fresh eligible nomination on loss. | [x] |
| Lifetime authorization | Keep authorization valid for the accepted job's lifetime. | |
| Other | Other policy. | |

**User's choice:** Re-check eligibility before each protected external effect; pause future effects, reconcile in-flight operations, and require a fresh eligible nomination.
**Notes:** No additional rule supplied.

### Eligibility source

| Option | Description | Selected |
|--------|-------------|----------|
| Repository permission and allowlist | Require current repository `write`, `maintain`, or `admin` permission plus membership in the configured maintainer allowlist. | [x] |
| Repository permission only | Use current repository write-or-higher permission alone. | |
| Other | Other eligibility rule. | |

**User's choice:** Require both current repository permission and configured allowlist membership.
**Notes:** Permission uncertainty fails closed.

### Resume after reauthorization

| Option | Description | Selected |
|--------|-------------|----------|
| Resume after reconciliation | Resume the same job only after every in-flight operation has a confirmed outcome; otherwise remain paused with UNKNOWN. | [x] |
| Operator review | Require a separate operator review before resuming any paused job. | |
| New attempt | Create a new attempt instead of resuming the paused job. | |
| Other | Other recovery policy. | |

**User's choice:** A fresh eligible nomination authorizes the same job to resume only after all in-flight outcomes are confirmed.
**Notes:** Continue from the last confirmed step; do not blindly cancel or replay ambiguous effects.

---

## Dashboard liveness

### Heartbeat threshold

| Option | Description | Selected |
|--------|-------------|----------|
| Five minutes | A heartbeat no more than five minutes old permits a live status. | [x] |
| Two minutes | Use a two-minute maximum heartbeat age. | |
| Other | Other threshold. | |

**User's choice:** Five minutes.
**Notes:** This threshold applies to job liveness, not source freshness.

### Stale or absent heartbeat

| Option | Description | Selected |
|--------|-------------|----------|
| Last-known stage with STALE/UNKNOWN | Keep the last reported stage; show STALE for an old observed heartbeat and UNKNOWN if none was observed. Do not infer a terminal outcome. | [x] |
| Mark failed | Mark the job failed when its heartbeat becomes stale. | |
| Other | Other display policy. | |

**User's choice:** Keep last-known stage; label liveness stale/unknown; infer no terminal outcome.
**Notes:** Stale or missing heartbeat does not permit takeover or replay.

### Source freshness

| Option | Description | Selected |
|--------|-------------|----------|
| Separate five-minute badge | Show a separate stale-source badge after five minutes; keep source age distinct from heartbeat age. | [x] |
| Age only | Show last-refresh age without a stale cutoff. | |
| Other | Other threshold or policy. | |

**User's choice:** A separate stale-source badge at five minutes.
**Notes:** Old source data must not be presented as current even if its cached heartbeat was recent.

---

## the agent's Discretion

No design choices were delegated.

## Deferred Ideas

None — discussion stayed within Phase 4 scope.
