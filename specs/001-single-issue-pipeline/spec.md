# Single-Issue Copilot CLI Pipeline

**Status:** Draft for maintainer review  
**Project phase:** Phase 2 implementation and Phase 3 validation  
**Execution boundary:** This specification documents future work. It does not authorize implementation, model calls, or GitHub activity.

## Summary

Prove one local GitHub Copilot CLI factory run against a separately authorized disposable GitHub repository. The run starts from an issue number supplied by the maintainer, carries the issue through the target repository's normal checks and one independent code review, and merges only when checks, review, and repository policy permit. The existing dashboard must show persisted progress and actual outcomes. Automated validation must exercise both a successful path and a failing-required-check path.

## Goals

- Validate the minimum end-to-end pipeline and existing dashboard as one vertical MVP.
- Use a single Copilot CLI model across all model-calling roles, subject to observed account and organization entitlement.
- Keep independent review in a separate, clean context, even though it uses the same model.
- Automate local success/failure-path validation and report evidence honestly.

## Scope and Constraints

- The first proof uses a maintainer-supplied issue number in a repository configured in advance.
- Reusable issue-queue/label intake is excluded from v1; issue-queue intake remains deferred to v2.
- The target is a separate disposable repository, not this factory repository.
- Target repository checks, one independent code review, conditional merge, and dashboard visibility are in scope.
- GitHub Actions, additional reviewer roles, broad model benchmarks, and multi-controller/multi-job coordination are out of scope for this proof.
- No implementation, live Copilot model call, or target-repository write starts until the maintainer reviews the detailed plan and explicitly resolves and authorizes every readiness item in `.planning/phases/01-planning-validation-readiness/01-READINESS.md`.
- Existing mocks, static checks, and document checks do not establish live model entitlement or GitHub behavior.

The sequenced implementation and validation tasks for these criteria are in `specs/001-single-issue-pipeline/tasks.md`.

## Acceptance Criteria

AC-01: (D-01) The first proof uses a maintainer-supplied, pre-created issue number from a configured repository; reusable issue-queue/label intake is excluded from v1 and deferred to v2.
AC-02: (D-02) A missing, closed, or otherwise ineligible supplied issue stops with a clear blocker and no alternate issue is silently selected.
AC-03: (D-03) Repeat processing of an issue is refused by default and proceeds only after an explicit retry action.
AC-04: (D-04) One model is assigned to every model-calling role; `gpt-6.2-sol` remains BLOCKED as a candidate until authoritative, non-invoking evidence identifies the active Copilot CLI account and organization and explicitly confirms availability to that exact CLI context. Record the evidence source/reference. Do not infer access from a model name, plan name, generic model catalog, or static doctor output.
AC-05: (D-05) Independent code review uses the same model in a separate, fresh reviewer invocation. Record its distinct invocation ID, input manifest, and reviewed PR head SHA. Reviewer inputs contain no builder transcript, builder commentary, or builder self-assessment.
AC-06: (D-06) If the candidate is unavailable, stop before work and require explicit remapping and restart, with no automatic substitute.
AC-07: (D-07) The mapping is a functional candidate only and makes no equivalence claim for quality, latency, context size, or cost. AC-04 requires non-invoking entitlement evidence before GO; actual CLI behavior remains unverified until authorized live validation.
AC-08: The pipeline runs the target repository's normal checks and one independent code review against the exact PR head SHA being merged. Invalidate stale check or review results when that head changes. When current results pass, all repository-required approvals are met, and policy permits, the factory automatically merges that head without an additional routine human approval step and records GitHub's confirmed merge outcome. Otherwise it blocks merge and reports the reason.
AC-09: The dashboard provides persisted progress and actual outcomes, including source issue and PR links, latest activity, blockers, and available artifacts. Report “usage unavailable” whenever no reliable per-job usage source exists.
AC-10: Automated validation uses one future live entry point to exercise both the successful path and failing-required-check path, with honest PASS, FAIL, SKIP, and UNKNOWN outcomes. Run these invocations only after the complete readiness GO condition:
```sh
python3 tests/live_validation.py --issue N --scenario failing-check
python3 tests/live_validation.py --issue N --scenario success --explicit-retry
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

Local tests can establish deterministic behavior and document structure only. The candidate model remains BLOCKED without the exact-context non-invoking entitlement evidence required before GO. Actual selected-model behavior, repository checks, review, merge, and dashboard outcomes require separately authorized Phase 3 live validation. Never report an unexecuted live scenario as passed. Document-only checks do not provide entitlement evidence or authorize Phase 2 or Phase 3.
