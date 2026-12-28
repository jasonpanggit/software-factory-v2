# Single-Issue Copilot CLI Pipeline

**Status:** Draft for maintainer review  
**Project phase:** Phase 2 implementation and Phase 3 validation  
**Execution boundary:** This specification documents future work. It does not authorize implementation, model calls, or GitHub activity.

## Summary

Prove one local GitHub Copilot CLI factory run against a separately authorized disposable GitHub repository. The run starts from an issue number supplied by the maintainer, carries the issue through the target repository's normal checks and one independent code review, and merges only when checks, review, and repository policy permit. The existing dashboard must show persisted progress and actual outcomes. Automated validation must exercise both a successful path and a failing-required-check path.

## Goals

- Validate the minimum end-to-end pipeline and existing dashboard as one vertical MVP.
- Use a single Copilot CLI model across all model-calling roles, subject to availability in the intended account and CLI context.
- Run review as a separate role using the same model in the normal environment.
- Automate local success/failure-path validation and report evidence honestly.

## Scope and Constraints

- The first proof uses a maintainer-supplied issue number in a repository configured in advance.
- Reusable issue-queue/label intake is excluded from v1; issue-queue intake remains deferred to v2.
- The target is a separate disposable repository, not this factory repository.
- Target repository checks, one independent code review, conditional merge, and dashboard visibility are in scope.
- GitHub Actions, additional reviewer roles, broad model benchmarks, and multi-controller/multi-job coordination are out of scope for this proof.
- Gate A permits only explicitly approved offline implementation and tests. No factory model call, target-repository write, or live validation starts until Gate B in `.planning/phases/01-planning-validation-readiness/01-READINESS.md`: the maintainer reviews the offline evidence and explicitly resolves and authorizes all eight readiness items.
- Existing mocks, static checks, and document checks do not establish live model entitlement or GitHub behavior.

The sequenced implementation and validation tasks for these criteria are in `specs/001-single-issue-pipeline/tasks.md`.

## Acceptance Criteria

AC-01: (D-01) The first proof uses a maintainer-supplied, pre-created issue number from a configured repository; reusable issue-queue/label intake is excluded from v1 and deferred to v2.
AC-02: (D-02) A missing, closed, or otherwise ineligible supplied issue stops with a clear blocker and no alternate issue is silently selected.
AC-03: (D-03) Repeat processing of an issue is refused by default and proceeds only after an explicit retry action.
AC-04: (D-04) One model is assigned to every model-calling role; before GO, record evidence identifying the active account and confirming `gpt-6.2-sol` availability in the intended factory CLI context. Repeat the non-invoking check if the credentials differ from the checked context. Respect applicable organization policies without requiring owner confirmation by default. Do not infer access from a model name, plan name, generic model catalog, or static doctor output.
AC-05: (D-05, revised by maintainer) Code review uses the same model in a separate reviewer invocation. Record its distinct invocation ID, input manifest, and reviewed PR head SHA. Supply the issue, specification, builder report and exact-head diff. The shared environment is not an enforced isolation boundary.
AC-06: (D-06) If the candidate is unavailable, stop before work and require explicit remapping and restart, with no automatic substitute.
AC-07: (D-07) The mapping is a functional candidate only and makes no equivalence claim for quality, latency, context size, or cost. A basic CLI call succeeded in a terminal context; factory behavior remains unverified until authorized live validation.
AC-08: The pipeline runs the target repository's normal checks and one independent code review against the exact PR head SHA being merged. Invalidate stale check or review results when that head changes. When current results pass, all repository-required approvals are met, and policy permits, the factory automatically merges that head without an additional routine human approval step and records GitHub's confirmed merge outcome. Otherwise it blocks merge and reports the reason.
AC-09: The dashboard provides persisted progress and actual outcomes, including source issue and PR links, latest activity, blockers, and available artifacts. Report “usage unavailable” whenever no reliable per-job usage source exists.
AC-10: Automated validation uses one future live entry point to exercise both the successful path and failing-required-check path, with honest PASS, FAIL, SKIP, and UNKNOWN outcomes. Run these invocations only after Gate B:
```sh
python3 tests/live_validation.py --issue N --scenario failing-check --authorization FIRST_APPROVAL
python3 tests/live_validation.py --issue N --scenario success --explicit-retry --authorization RETRY_APPROVAL
```
The first invocation must observe a deterministic required-check failure on the first attempt's PR head SHA, an unmerged PR, and the dashboard's failure report. Intake rejection or a check that never ran is not a pass. Run the second invocation only after the first scenario is verified and the same issue is confirmed still open and eligible. Explicit retry permits repeat processing; it does not bypass eligibility. The success attempt must pass the normal checks and independent review and record the GitHub-confirmed merge and dashboard outcome.

## Requirement Traceability

| Requirement | Phase | Spec coverage |
|-------------|-------|---------------|
| PIPE-01 | Phase 2 | AC-01, AC-02, AC-03 |
| PIPE-02 | Phase 2 | AC-01 through AC-07 |
| PIPE-03 | Phase 2 | AC-08 |
| PIPE-04 | Phase 2 | AC-08 |
| PIPE-05 | Phase 2 | AC-08, AC-10 |
| DASH-01 | Phase 2 | AC-09 |
| DASH-02 | Phase 2 | AC-09, AC-10 |
| DASH-03 | Phase 2 | AC-09 |
| MODEL-01 | Phase 2 | AC-04 through AC-07 |
| TEST-01 | Phase 3 | AC-10 |
| TEST-02 | Phase 3 | AC-10 |
| TEST-03 | Phase 3 | AC-10 |

Phase 1 has no product requirement IDs. Phase 2/3 mappings above preserve the existing requirements; they do not move those requirements into Phase 1.

## Evidence Boundary

Local tests can establish deterministic behavior; mocks do not prove a live reviewer launch. The restricted diagnostic succeeded for `jasonpanggit`, but confirm the intended factory launch context before Gate B. Repository checks, review, merge, and dashboard outcomes require separately authorized Phase 3 live validation. Never report an unexecuted live scenario as passed. Documentation does not authorize either gate.

## Real-Code Single-Issue Extension

The synthetic proof does not establish that the factory can implement a code
change. The following criteria extend the proof to an operator-nominated
issue and a real source-and-test change in a disposable target. They preserve
the existing label-driven queue rather than changing its behavior.

- **RC-01:** Process only the supplied eligible issue, without a queue label
  or automatic issue selection. Reject repeat processing unless explicitly
  retried with fresh evidence.
- **RC-02:** A builder edits actual source and supplies tests in a job worktree.
  Normally the builder runs checks and reports READY. If its verified report
  is BLOCKED solely because it could not execute checks, an operator may
  explicitly attest that this is the only blocker and separately authorize
  runner-owned checks. Those checks must pass against the validated, unchanged
  worktree and recorded inputs; they do not rewrite the builder's report,
  authorize a commit or publication, or replace checks on the candidate head.
  Any other or uncertain blocker remains blocking.
- **RC-03:** The deterministic single-issue runner owns branch publication,
  PR creation, state transitions and merge. The builder does not publish or
  merge in this path.
- **RC-04:** Target checks and a separate review are bound to the exact
  candidate head. A changed head invalidates both; missing or uncertain
  evidence blocks merge. Review uses the normal shared environment, including
  issue, specification, builder report and worktree or diff.
- **RC-05:** Existing queue merge defaults remain unchanged. A future
  single-issue merge requires explicit repository- and attempt-specific
  authorization, current passing evidence, and GitHub policy compliance.
  Earlier proof authorization does not authorize another merge.
- **RC-06:** The development candidate is `gpt-6-luna` for all model roles.
  Confirm its availability and effective account in the actual context before
  an authorized live call. Do not silently substitute another model. Preserve
  trustworthy usage and report missing or partial usage honestly.
- **RC-07:** Persist and display job progress, head, checks, review, blocker,
  merge outcome and available usage. Do not blindly retry uncertain GitHub
  writes or automatically repeat model calls.
- **RC-08:** Offline tests and live verification are distinct evidence.
  Live fixture setup, model calls, GitHub writes and merges require separate
  operator authorization. Preserve the existing proof jobs and sandbox PRs.
