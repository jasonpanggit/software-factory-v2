# Phase 1 Readiness and Authorization Gate

**Status: BLOCKED — no implementation or live activity is authorized.**

This is an inventory of decisions and evidence still required for the future proof. It is not approval, authorization, or a duplicate requirements backlog. The maintainer must resolve each item and explicitly authorize it.

The gated implementation and live-validation tasks are listed in `specs/001-single-issue-pipeline/tasks.md`.

## Readiness Items

| Readiness item | Status | Evidence or resolution required |
|----------------|--------|---------------------------------|
| Disposable target repository | BLOCKED | Identify the separate disposable GitHub repository for the proof; do not use this factory repository as the target. |
| Target identity | BLOCKED | Confirm the owner and repository identity that will receive the test issue, branch, and pull request. |
| Target visibility | BLOCKED | Confirm whether the disposable target is public or private and that this is intentional. |
| Test identities | BLOCKED | Identify the operator and any test/reviewer identities used in the run, including which account performs each action. |
| Permissions | BLOCKED | Confirm the exact repository and account permissions required and granted for issue, branch, pull request, checks, review, and merge operations. |
| Repository protections and policy (including merge authority) | BLOCKED | Record required status checks, review rules, merge method, and whether repository policy grants authority for conditional automatic merge. |
| Copilot CLI model entitlement (active account and organization) | BLOCKED | Require authoritative, non-invoking evidence that identifies the active Copilot CLI account and organization and explicitly confirms candidate-model availability to that exact CLI context; record the source/reference. The candidate remains BLOCKED until that evidence is provided. Do not infer access from a model name, plan name, generic model catalog, or static doctor output. No entitlement evidence is recorded by this document-only task. |
| Authorized usage limit | BLOCKED | The maintainer approved the advisory threshold and attempt limit below for planning. Record explicit authorization for live usage before GO; the advisory threshold is not a token, credit, or spend cap. |

## Proposed Disposable Target

The maintainer accepted `jasonpanggit/software-factory-v2-sandbox` as the proposed public GitHub target for planning. It would contain synthetic fixtures only: no project code, credentials, or private logs. The repository has not been created or inspected. Accepting the proposal is not permission to create or write to the target, and does not resolve any readiness item.

For the two-scenario proof, the maintainer accepted planning around one operator account and a separate reviewer context. Use a separate GitHub reviewer identity only if repository policy requires one. Keep required checks and merge protections enabled. The actual accounts, permissions, and repository policy are not approved or verified.

The approved planning policy is to alert at 10 factory-started model invocations across both scenarios combined. Count each factory-started invocation, including failed ones. The alert is advisory; the run is limited to one failing-check attempt and one explicit retry of the same eligible issue, with no automatic reruns. If reliable per-job token or credit usage is unavailable, report it as unavailable. This does not verify subscription limits or authorize live usage.

## Draft Setup-Only Authorization (Not Granted)

Proposed scope: after separate explicit maintainer authorization, confirm the signed-in GitHub account owns the approved namespace and the proposed name is available, then create one empty public repository at `jasonpanggit/software-factory-v2-sandbox`. Stop on an account mismatch or if the name is taken. This would not authorize pushes, fixture files, issues, pull requests, Actions runs, model calls, policy changes, or Phase 2 work. No exception to the GO condition has been granted by approval of this draft.

## Locked Pipeline Decisions

- **D-01:** Use a maintainer-supplied, pre-created issue number from a configured repository. Reusable issue-queue/label intake is excluded from v1; issue-queue intake remains deferred to v2.
- **D-02:** A missing, closed, or otherwise ineligible issue stops with a clear blocker. Do not silently select another issue.
- **D-03:** Refuse repeat processing by default; retry requires an explicit maintainer action.
- **D-04:** Use one model for every model-calling role. `gpt-6.2-sol` is a candidate only, pending account and organization entitlement confirmation.
- **D-05:** The independent code review uses the same model in a separate, clean reviewer context.
- **D-06:** If the candidate is unavailable, stop before work and require explicit model remapping and restart; do not automatically substitute another model.
- **D-07:** The mapping is a functional candidate assignment only, not a claim of equivalent quality, latency, context size, or cost. Authoritative, non-invoking entitlement evidence for the exact CLI context is required before GO; without it, readiness remains BLOCKED. Actual CLI behavior remains unverified until authorized live validation.

## Stop/Go Boundary

**GO condition:** Proceed only after the maintainer reviews the detailed plan and explicitly resolves and authorizes every listed readiness item above. All eight items must be resolved; partial authorization is not GO.

Until that GO condition is met, do not perform implementation, live model calls, test-repository writes, issue creation, pull requests, merges, or Actions execution. No authorization, model-entitlement check, or repository write has been performed on the maintainer's behalf.

Phase 1 local and document-only checks establish artifact content and structure only. They are not evidence of Copilot model entitlement, live CLI behavior, GitHub integration, repository policy, or merge capability.
