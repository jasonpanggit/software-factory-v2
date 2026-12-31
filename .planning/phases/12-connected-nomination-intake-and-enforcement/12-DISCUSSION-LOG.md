# Phase 12: Connected Nomination Intake and Enforcement - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-31
**Phase:** 12-Connected Nomination Intake and Enforcement
**Areas discussed:** Run path, Admission, Pauses and repeat nominations, Dashboard (the maintainer chose all four)

---

## Run path

| Question | Options | Chosen |
|----------|---------|--------|
| Which path takes nomination comments? | Session with `dispatch`, `job publish`, `job merge-nominated` (recommended); operator grant runner beyond the sandbox; label queue with push and PR moved into `job` | Session, nominated commands |
| May the label still start jobs without a comment? | Keep, refuse other paths on nominated issues (recommended); comment only | Keep, refuse |
| Approval per admitted job? | One form (recommended); the comment is enough; separate approvals | One form |
| Who runs the checks? | The factory (recommended); builder gets a shell; attest each BLOCKED report | The factory |

## Admission

| Question | Options | Chosen |
|----------|---------|--------|
| Source of acceptance, risk, surfaces? | Factory proposes, maintainer confirms (recommended); intake agent; fixed strictest | Propose and confirm |
| Maximum comment age at receipt? | 7 days (recommended); 24 hours; 15 minutes; none | 7 days |
| When is the oldest queued one admitted? | Automatically in session (recommended); only when asked | Automatic |
| Rejected per-job form? | Close it (recommended); keep queued at head | Close |

## Pauses and repeat nominations

| Question | Options | Chosen |
|----------|---------|--------|
| Add O-10, specific pause reasons? | Add with six fixed reasons (recommended); keep one generic reason | Add |
| Does resume need approval as well as a fresh comment? | One form showing the reason (recommended); comment only | Form |
| Finished label job and a new comment? | Allow when approved in the per-job form (recommended); stay blocked; comment alone reopens | Approve in form |
| After enforcing code changes? | Resume with fresh comment and approval (recommended); abandon and nominate again | Resume |

## Dashboard

| Question | Options | Chosen |
|----------|---------|--------|
| Source of queued and paused status? | Status file the page reads (recommended); new live server | Status file |
| Card contents? | Issue, comment link, requester, state, position or reason, since (recommended); minimal | Full |

## Unanswered

| Question | Options | Result |
|----------|---------|--------|
| What happens to the sandbox-only grant runner? | Keep sandbox-only, refuse held issues (recommended); retire its comment route | No answer (maintainer unavailable). Open as Q-1 |

Q-2 to Q-4 in `12-CONTEXT.md` were not asked.

## Delegated decisions, 2026-12-31, later

Maintainer: "recommend and use rubber-duck review agent to review to decide for me". This supersedes the
"Unanswered" table above.

| Point | Agent's draft | Review verdict and what changed | Result |
|-------|---------------|---------------------------------|--------|
| Q-1 | Grant runner refuses comment grants once the intake is initialised | CHANGE: one account-wide activation with cutoff and witness; also refuse unmarked nominated jobs from ordinary grants | D-15 |
| Q-2 | Name the issue; read its comments; later ones become duplicates | CHANGE: only authorized ones are consumed, the rest are audit rejections; complete pagination; cutoffs | D-16 |
| Q-3 | `create --nominated` without a comment refuses once initialised | CHANGE: also the grant runner's create; no nomination-bound retry; list of allowed operations | D-17 |
| Q-4 | Factory writes the merge approval, or asks in a second form | CHANGE: explicit unattended authorization when `auto_merge` is true; held jobs keep the slot; `ESCALATE` never merges | D-18 |

## the agent's Discretion

Store limits and queue bounds; names and formats; how the session builds the admission; the O-08 fix.

## Deferred Ideas

Moving label-run push and pull-request creation into `job` commands.
