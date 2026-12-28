# Phase 06 Parity Recommendation

**Scope:** planning-only synthesis of existing sanitized evidence. This document does not grant Gate A, Gate B, readiness clearance, or authority to run a job.

## Recommendation

Keep Phase 06 blocked while preserving the uncertain job 003 outcome. Do not replay or delete job 003: its folder being outside the active queue is an operational archive state, not resolution of the intake or evidence that no external effects occurred.

The bounded read-only metadata refresh for the already selected sandbox issue #17 is recorded below. It does not clear readiness. Create no issue. Any further readiness assessment must preserve unresolved prerequisites as `BLOCKED`, `SKIP`, or `UNKNOWN`; it must not start T005/T006 or a live run.

Treat the legacy/current-workspace difference as a parity gap to evaluate, not as the established cause of job 003's uncertain intake. If future product or test work is proposed, first revise the Phase 06 pattern map and plan, complete plan review, and obtain exact Gate A authorization. A local legacy-checkout write also needs distinct exact approval. Any live work requires a separate Gate B decision and fresh readiness.

## Evidence and status distinctions

| Topic | Recorded evidence | Status and limits |
|---|---|---|
| Phase 06 | `STATE.md` records `BLOCKED`; `06-VERIFICATION.md` records `gaps_found` (4/5); `06-GATEB-DECISIONS.md` records reporting-only scope and `NOT_GRANTED`. | No live acceptance or Gate B authority. HOST-01/HOST-02 remain blocked; INTAKE-01 remains pending controlled acceptance. |
| Job 003 | `06-03-LIVE-REPORT-R3.md` records creation, uncertain intake outcome, unknown verdict and usage, and no automatic retry. A separate sanitized current observation in this conversation records the folder escrowed outside the active queue with `job.json` stage still `intake`. | These facts are compatible: queue retirement does not resolve intake or establish whether external effects occurred. Preserve the job; do not replay or delete it. |
| Parity | Prior sanitized observations: the legacy runner lacks a dispatcher; four controller files differ from the current workspace; `tests/nominated_validation.py` and the dashboard are absent there. Current workspace evidence includes `check_dispatch_parity()` and a focused refusal test. | Historical observations only. They do not prove current legacy parity, live acceptance, or that the parity defect caused R3's uncertain intake; R3 says the saved diagnostic was generic. |
| Issue #17 | The user selected existing `jasonpanggit/software-factory-v2-sandbox#17`. A read during this assessment found it open with no labels; no issue body was read. The CLI returned `updatedAt=2026-12-22T13:20:23Z`, which is future-dated relative to the session date. | The state and label count are the observed read; the timestamp anomaly means do not infer chronology from `updatedAt`. Create no new issue. |
| Unresolved inputs | The six questions in `06-RESEARCH.md` remain unresolved. Hook effects, CLI compatibility, and model entitlement/usage remain `UNKNOWN`. | Out of scope for this document; do not resolve by inference or treat as readiness evidence. |

## Bounded read-only metadata refresh

- The sandbox repository was reported public, active, with `main` as its default branch.
- The `main` branch-protection read matched required check `factory-required-check` from Actions app `15368`; strict checks are disabled, admin enforcement is enabled, and force pushes and branch deletion are disabled.
- These metadata reads do not establish a successful normal PR-head check, publisher qualification, current permission/identity, model entitlement or usage, hook effects, controller fencing, or safe external-effect recovery. The prior failed PR-head check remains unexplained; no check logs were inspected.
- No credential/account verification was performed in this refresh. It made no GitHub writes and is not Gate B readiness clearance.

## Authorization boundaries

- No code, tests, runtime, or legacy checkout changes are authorized by this recommendation.
- No tests, hooks, Copilot/ACP/model calls, GitHub writes, sandbox activity, issue creation, job replay/deletion, or commits are authorized.
- Any further read-only readiness work for #17 is separate from T005/T006, Gate B, and any live effect.
- Historical R3 approval is bound to its prior run and does not transfer.

## Execution boundary

This is a planning recommendation, not an execution plan or readiness receipt. The recommendation preserves all unresolved evidence and does not change Phase 06's blocked status.
