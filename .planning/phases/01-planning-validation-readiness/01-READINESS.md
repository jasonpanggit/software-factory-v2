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
| Copilot CLI model entitlement (active account and organization) | BLOCKED | The authenticated CLI lists the candidate for the checked account. Confirm the applicable Copilot organization or verify that the intended subscription is personal with no sponsoring organization. See the non-invoking evidence below. Do not infer the context from the repository owner, a plan name, a generic model catalog, or static doctor output. |
| Authorized usage limit | BLOCKED | The maintainer approved the advisory threshold and attempt limit below for planning. Record explicit authorization for live usage before GO; the advisory threshold is not a token, credit, or spend cap. |

## Non-Invoking CLI Evidence

On 2026-12-21, installed Copilot CLI `1.0.126-4` returned `gpt-6.2-sol` in both `session/new.models.availableModels` and the model configuration choices after a prompt-free ACP session initialization for this checkout. Only `initialize` and `session/new` were sent. The [documented CLI authentication precedence](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli) and a GitHub `GET /user` using the same effective credential identified the checked account as `jasonpanggit` on `github.com`. No model was selected or invoked.

The ACP response did not identify a sponsoring organization or confirm a personal subscription. GitHub `GET /users/jasonpanggit` returned `type: User`, so `jasonpanggit` identifies the account, not a sponsoring organization.

After sign-in, [GitHub Copilot settings](https://github.com/settings/copilot/features) for the same account reported an assigned Copilot Business seat and linked the seat's managing organization. Its account-level Features page displayed both `Copilot CLI` and `OpenAI GPT-6.2 Sol` as **Enabled**. The intended personal subscription was not verified. The maintainer authorized read-only checks of the linked organization, not use of its seat.

The documented organization [seat and CLI settings](https://docs.github.com/rest/copilot/copilot-user-management) and [model-policy](https://docs.github.com/en/enterprise-cloud@latest/rest/copilot/copilot-model-policy-management) checks returned HTTP 404 and 403, respectively, with the current credential. These responses do not establish that the seat or policy is absent. Account-level settings and the CLI model listing do not independently establish the sponsoring policy context for this CLI session or permission to use that seat for the proposed proof. Obtain confirmation from an organization owner before resolving entitlement. Live inference, quota, and model equivalence remain unverified.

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

Until that GO condition is met, do not perform implementation, live model calls, test-repository writes, issue creation, pull requests, merges, or Actions execution. The authorized read-only evidence check did not establish the full entitlement context or change the execution gate.

Phase 1 local and document-only checks establish artifact content and structure only. They are not evidence of Copilot model entitlement, live CLI behavior, GitHub integration, repository policy, or merge capability.
