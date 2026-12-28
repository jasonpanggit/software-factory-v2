# Single-Issue Pipeline — Implementation and Validation Tasks

These are future Phase 2/3 tasks, not Phase 1 execution work. A task marked `implementation` or `live validation` may start only after its own readiness precondition is met. Do not treat this task list or the Phase 1 plan as authorization.

Downstream task authors must follow the existing code and test conventions in `.planning/codebase/STRUCTURE.md` and `.planning/codebase/TESTING.md`. Phase 1 schedules no product-code changes.

No package is added in Phase 1. If a later implementation task proposes an external dependency, require the package-legitimacy audit and blocking maintainer verification for every `[ASSUMED]` or `[SUS]` package.

## Acceptance-Criteria Traceability

| Acceptance criterion | Spec Kit task IDs |
|-----------------------|-------------------|
| AC-01 | T001 |
| AC-02 | T001 |
| AC-03 | T001 |
| AC-04 | T001 |
| AC-05 | T002 |
| AC-06 | T001 |
| AC-07 | T001 |
| AC-08 | T002, T005 |
| AC-09 | T003 |
| AC-10 | T004, T005 |

## Requirement Traceability

| Existing requirement | Spec Kit task IDs |
|----------------------|-------------------|
| PIPE-01 | T001 |
| PIPE-02 | T001 |
| PIPE-03 | T002 |
| PIPE-04 | T002, T005 |
| PIPE-05 | T002 (Phase 2 implementation); T004 and T005 (Phase 3 validation) |
| DASH-01 | T003 |
| DASH-02 | T003, T004 |
| DASH-03 | T003 |
| MODEL-01 | T001 |
| TEST-01 | T004, T005 |
| TEST-02 | T004, T005 |
| TEST-03 | T004, T005 |

### T001 — Implement issue-to-specification/build/PR flow and model safeguards

Type: implementation  
ACs: AC-01, AC-02, AC-03, AC-04, AC-06, AC-07  
Precondition: Gate A in `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is explicitly authorized. Implement and test offline only.

- Carry only the maintainer-supplied issue through specification, build, and PR creation; refuse missing, closed, or otherwise ineligible issues without choosing another issue.
- Refuse repeat processing unless the maintainer explicitly requests a retry. Retry does not bypass issue eligibility or inherit the previous attempt's check or review verdicts.
- Before any run, record evidence identifying the active account and confirming candidate-model availability in the intended factory CLI context; repeat the non-invoking check if its credentials differ from the checked context. Respect applicable organization policies without requiring owner confirmation by default. Do not infer availability from a model name, plan name, generic model catalog, or static doctor output. If the candidate is unavailable, stop before work and require explicit remapping and restart.
- Use one model across model-calling roles and report the selected model without claiming unverified equivalence.
- Extend the existing dispatcher with non-interactive CLI launches for the necessary roles only. Supply explicit stage inputs, expose only required tools, and preserve required instructions, hooks, and managed policy. Treat tool visibility and permissions as separate controls; verify the effective role capabilities in the installed CLI. Stop on a required capability or permission failure rather than widening access, changing global settings, or rerunning automatically. Keep GitHub writes and job transitions in the deterministic runner, not in model roles.

### T002 — Implement checks, independent review, and conditional merge

Type: implementation  
ACs: AC-05, AC-08  
Precondition: Gate A in `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is explicitly authorized. Implement and test offline only.

- Run the authorized target repository's normal checks against the PR head SHA being merged and capture their actual result.
- Run one independent code review using the same model in a distinct invocation in the normal environment. Supply the issue, specification, builder report and exact-head diff; record the invocation ID, input manifest and head SHA. This is role separation, not OS-enforced isolation.
- Keep merge operations in the runner. A separate account, separate reviewer credential and approved-input-only filesystem isolation are not required.
- Invalidate stale check/review results if the PR head changes. Automatically merge only the verified head when current checks and review pass, all repository-required approvals are met, and authorized repository policy permits it. Do not add a routine human approval step. Record GitHub's confirmed merge outcome, and report a visible blocker if the merge cannot proceed or cannot be confirmed.

### T003 — Persist pipeline evidence in the dashboard

Type: implementation  
ACs: AC-09  
Precondition: Gate A in `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is explicitly authorized. Implement and test offline only.

- Display persisted job progress, current stage, source issue and PR links, latest activity, blockers, available artifacts, and actual check, review, and merge outcomes.
- Associate each invocation ID with its local `--usage-output-file` result. Aggregate reliable session totals without double-counting model or agent subtotals, and distinguish partial from complete usage. Explicitly report “usage unavailable” for missing or untrustworthy totals; do not infer zero usage or equate invocation count with underlying API calls.

### T004 — Build the automated validation runner and offline checks

Type: implementation  
ACs: AC-10  
Precondition: Gate A in `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is explicitly authorized. Implement and test offline only.

- Extend deterministic offline tests for successful progression and required-check failure blocking merge.
- Implement `tests/live_validation.py` for both scenarios. Define a disposable-repository fixture whose normal required check fails deterministically on the first attempt and passes on retry without disabling or weakening repository protections. Keep the issue open and eligible after the first attempt; isolate the retry from the failed attempt's outstanding PR and verdicts so only the retry PR can merge.
- Count factory-started model invocations, including failed ones, across both attempts and report the advisory alert at 10. Enforce one failing-check attempt and one explicit retry with no automatic reruns. Report token or credit usage as unavailable when it cannot be measured reliably.
- Add focused offline checks for launch arguments, reviewer failure, normal credential handling, and missing or partial usage reports. These checks do not prove a live CLI launch. The 10-invocation advisory and the CLI's optional soft credit limit do not guarantee a maximum spend.
- Ensure output distinguishes PASS, FAIL, SKIP, and UNKNOWN; label mock/static results as offline evidence, not live validation.

### T005 — Validate both live outcomes on the authorized disposable repository

Type: live validation  
ACs: AC-08, AC-10  
Precondition: Gate B in `.planning/phases/01-planning-validation-readiness/01-READINESS.md` is explicitly authorized after offline evidence review and the maintainer has explicitly resolved and authorized all eight listed live readiness items.

- On the authorized disposable target, first run `python3 tests/live_validation.py --issue N --scenario failing-check --authorization FIRST_APPROVAL`. Require evidence of a failed required check on that attempt's exact PR head SHA, an unmerged PR, and the dashboard's required-check failure. Intake rejection or an unexecuted check does not satisfy this scenario.
- Only after the first scenario is verified and the same issue is confirmed still open and eligible, run `python3 tests/live_validation.py --issue N --scenario success --explicit-retry --authorization RETRY_APPROVAL`. Verify that the retry PR passes normal checks and independent review on its own head, GitHub confirms the automatic merge, and the dashboard reports that result.
- Record both PR identities and their evaluated head SHAs. After the retry, recheck both GitHub outcomes: the first PR must still be unmerged and only the retry PR may have merged.
- Record only observed results as PASS or FAIL; use SKIP or UNKNOWN where the live behavior could not be exercised or confirmed.

The two live-validation invocations above are future gated commands and must not be run as part of Phase 1 documentation work.

## Real-Code Single-Issue Tasks

The proposed follow-on automation plan, acceptance criteria and dependencies
are in `specs/001-single-issue-pipeline/automation-plan.md`. It is not
implementation or live-run authorization.

The operator approved offline implementation and local/mock testing only.
These tasks do not authorize a live model call, target mutation or merge.

| Task | Criteria | Work |
|---|---|---|
| RC-T01 | RC-01–RC-08 | Map existing role, worktree, gate, state and dashboard interfaces; preserve queue behavior and proof evidence. |
| RC-T02 | RC-01–RC-02 | Implement the nominated-issue worktree build and focused offline tests using local git and mocked external boundaries. |
| RC-T03 | RC-03–RC-07 | Implement runner-owned publication, exact-head checks and separate review, explicit merge authority, durable evidence and failure/recovery tests. |
| RC-T04 | RC-06–RC-08 | Integrate development model selection, dashboard evidence and directly related documentation without changing production defaults. |
| RC-T05 | RC-01–RC-08 | Run targeted tests and `bash factory/checks.sh`; report offline results and present the concrete live setup for separate approval. |
| RC-T06 | RC-01–RC-08 | Only after separate authorization, validate the real-code path against the approved disposable target and report actual evidence. |
| RC-T07 | RC-02, RC-04, RC-08 | Implement and test offline the separately authorized runner-check alternative for a verified BLOCKED report, preserving the original report and requiring explicit checks-only blocker attestation. Bind passing evidence to the job, round, branch, base, full worktree contents, report, builder invocation, checks and configuration; refuse failed, missing or stale evidence. Retain the READY path and the separate exact-head gate and review. |

RC-T02 depends on RC-T01; RC-T03 on RC-T02; RC-T04 on RC-T03; RC-T05 on
RC-T04; RC-T06 on RC-T05 and explicit live authorization. Do not reset the
sandbox or alter its protections, and preserve the existing proof records.
RC-T07 is an operator-approved offline change; executing real target checks,
injecting a fixture marker and creating a candidate each require their own
authorization. A marker changes the checked worktree and requires fresh checks.

Offline implementation and mock validation cover RC-T01–RC-T05. RC-T06 was
exercised through separately authorized, supervised sandbox steps: the first
PR's exact-head required check failed and the retry PR passed checks and review
and merged. Both builders required separately authorized runner-owned checks.
This is not a pass for the automated T005 entry point or unattended operation;
permissions, model usage and hooks must be evaluated for each future context.
