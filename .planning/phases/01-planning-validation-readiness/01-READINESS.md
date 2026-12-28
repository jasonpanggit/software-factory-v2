# Phase 1 Readiness and Authorization Gate

**Status: The authorized issue 14 AV-T08 failure and retry scenarios passed.
That receipt is spent; no further live attempt is authorized.**

**Reviewer decision:** The maintainer replaced the OS-enforced isolation
requirement with a separate reviewer role in the normal environment. A separate
OS account, container, or reviewer credential is not required. The reviewer
can access shared context; role separation is not a security boundary. Earlier
isolation probes and alternatives below are historical evidence, not current
requirements. Earlier reviewer launch failures remain unexplained.

This is an inventory of decisions and evidence still required for the future proof. It is not approval, authorization, or a duplicate requirements backlog. The maintainer must resolve each item and explicitly authorize it.

The gated implementation and live-validation tasks are listed in `specs/001-single-issue-pipeline/tasks.md`.

## Readiness Items

The statuses below record the pre-proof readiness assessment. The maintainer
subsequently authorized the specific issue #2 proof described below; neither
that authorization nor its results authorize further runs.

| Readiness item | Status | Evidence or resolution required |
|----------------|--------|---------------------------------|
| Disposable target repository | RESOLVED | The maintainer authorized the separate sandbox and a synthetic bootstrap. Further repository writes remain separately gated. |
| Target identity | RESOLVED | `jasonpanggit/software-factory-v2-sandbox`; GitHub confirmed its owner and repository identity. Issue, branch, and PR activity remains separately gated. |
| Target visibility | RESOLVED | GitHub confirmed the sandbox is public, as authorized. |
| Test identities | BLOCKED | The latest read-only GitHub identity check matched the planned operator `jasonpanggit`. The prompt-free Copilot ACP response did not identify its active account or sponsoring organization, so the two contexts are not proven to match. |
| Permissions | BLOCKED | GitHub currently reports admin access for `jasonpanggit` on the sandbox. This does not verify the exact credential's issue, branch, PR, check-read, and merge capabilities; no write was attempted. |
| Repository protections and policy (including merge authority) | BLOCKED | The latest read-only check confirmed `main` is protected, requires `factory-required-check` from Actions app `15368`, enforces administrators, disables force pushes/deletions, requires zero GitHub approving reviews, and has no matching branch rules. Exact operation authority and scope for a new runner merge remain unapproved. |
| Copilot CLI model entitlement (active account and organization) | BLOCKED | Copilot CLI `1.0.129` advertised `gpt-6.2-sol` in a prompt-free ACP session. The response did not identify the active account or sponsoring organization; confirm the intended launch context and applicable policy before GO. |
| Authorized usage limit | BLOCKED | The maintainer selected 66.28974 AI credits as a proposed threshold for a future run. It is not a hard spend cap, and no live-usage authorization was given. |

## Non-Invoking CLI Evidence

On 2026-12-21, installed Copilot CLI `1.0.126-4` returned `gpt-6.2-sol` in both `session/new.models.availableModels` and the model configuration choices after a prompt-free ACP session initialization for this checkout. Only `initialize` and `session/new` were sent in that check. The [documented CLI authentication precedence](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli) and a GitHub `GET /user` using the same effective credential identified the checked account as `jasonpanggit` on `github.com`. No model was selected or invoked in that check.

The ACP response did not identify a sponsoring organization or confirm a personal subscription. GitHub `GET /users/jasonpanggit` returned `type: User`, so `jasonpanggit` identifies the account, not a sponsoring organization.

After sign-in, [GitHub Copilot settings](https://github.com/settings/copilot/features) for the same account reported an assigned Copilot Business seat and linked the seat's managing organization. Its account-level Features page displayed both `Copilot CLI` and `OpenAI GPT-6.2 Sol` as **Enabled**. The intended personal subscription was not verified. The maintainer authorized read-only checks of the linked organization, not use of its seat.

The documented organization [seat and CLI settings](https://docs.github.com/rest/copilot/copilot-user-management) and [model-policy](https://docs.github.com/en/enterprise-cloud@latest/rest/copilot/copilot-model-policy-management) checks returned HTTP 404 and 403, respectively, with the current credential. These responses do not establish that the seat or policy is absent. Account-level settings and the CLI model listing do not independently establish the sponsoring policy context for a CLI session or permission to use that seat for the proposed proof. The maintainer later replaced the prior blanket owner-confirmation hold with the actual-context check described above; applicable organization policies still apply. Quota and model equivalence remain unverified.

## Live CLI Verification

On 2026-12-21, at the maintainer's request, a terminal session submitted one prompt requesting `gpt-6.2-sol` and received `CLI_OK` with exit code 0. Subsequent inspection of that session's metadata confirmed three model calls, all reporting `gpt-6.2-sol` through the Copilot provider. The CLI reported 7.04 AI credits and 76.2k input tokens in total. None of the three token override variables was set in that terminal; the effective credential and account of this successful test were not independently confirmed. This demonstrates a successful CLI response with the requested model in that terminal context; it does not authorize the factory proof or establish its repository permissions.

The test session's first model call reported 160 available tools and 24,838 input tokens, including 14,002 tool-definition tokens. The model invoked the personal `gsd-progress` skill, then attempted a file read that was denied; subsequent calls resent context. Session hooks ran, and configured MCP servers were also discovered despite `--disable-builtin-mcps`. These observations explain multiple calls and significant context overhead, but do not isolate the exact cost of each component. A separate inventory in the automation context listed 148 skills and 12 MCP servers; that inventory is not proof of the exact terminal configuration at test time.

A read-only check of the current automation environment identified `GH_TOKEN` for `jasonpanggit` on `github.com`, matching the account and host of the earlier prompt-free ACP model listing. The terminal test used a different credential context. Recheck the intended factory launch context before GO; do not assume future credentials remain unchanged.

For future isolation, the documented CLI offers per-launch tool exclusions and named MCP exclusions; `COPILOT_PLUGIN_DIR_ONLY=true` limits automatic plugin discovery. These options require validation for the actual factory roles and must not remove necessary skills, hooks, or policy controls. `--no-custom-instructions` alone did not prevent the observed skill invocation. The documented CLI credit limit is post-paid, with a minimum of 30 AI credits, and one model call can exceed it; it is not a hard spend cap. The existing alert counts factory-started invocations, not necessarily every underlying API call. No settings were changed and no additional model prompt was sent during this inspection.

### Restricted CLI diagnostic

The maintainer separately authorized one synthetic diagnostic. On 2026-12-21, Copilot CLI `1.0.129` advertised `gpt-6.2-sol` in a prompt-free preflight in this checkout. `GH_TOKEN`, the effective credential override, identified `jasonpanggit` on `github.com`. The prompt-mode CLI rejected the optional `--sync-session` flag before initializing a diagnostic session, despite listing it in help. With that flag omitted, the single authorized diagnostic session returned `CLI_OK` with exit code 0 and reported the requested model.

The CLI's local `--usage-output-file` reported 1.7648 AI credits, 8,794 input tokens and 6 output tokens. Session events showed no tool requests, tool executions or skill invocations, and showed three hook start/end pairs. No per-call usage records were emitted; the exact underlying API call count is unverified. The earlier terminal test reported 7.04 credits and 76.2k input tokens in a different context, so this is not a controlled comparison or a forecast of factory cost.

This confirms a restricted prompt-mode launch and usage export in the observed credential context. It does not prove what the model could access during a real role, establish sponsoring policy or quota, authorize future usage, or clear the GO gate. No global setting or sandbox change was part of the diagnostic. The gated follow-on work is specified in T001 through T004 in `specs/001-single-issue-pipeline/tasks.md`.

### Fresh read-only preflight (2026-12-22)

A prompt-free ACP check in a temporary working directory advertised
`gpt-6.2-sol` in the Copilot CLI model list. It sent only ACP `initialize` and
`session/new`, selected no model, and sent no prompt. A separate read-only
GitHub API check matched the planned GitHub CLI operator `jasonpanggit` and
reported admin access to this public sandbox. It confirmed the required PR
and `factory-required-check` (GitHub Actions app ID 15368), administrator
enforcement, disabled force pushes and deletions, merge commits allowed,
auto-merge disabled, zero required GitHub approving reviews, and no matching
branch rules.

These observations do not tie the ACP model listing to the same GitHub
identity or sponsoring organization, establish exact credential scopes for
future writes, or exercise the conditional merge. They do not authorize a new
model invocation or repository mutation. Gate B remains closed pending the
intended Copilot account and policy context, exact run scope, and explicit
bounded usage authorization.

### Latest approved read-only recheck (2026-12-22)

The maintainer approved a read-only readiness preflight only. GitHub API
read-back on `github.com` matched the planned operator `jasonpanggit` and the
public sandbox `jasonpanggit/software-factory-v2-sandbox`; GitHub reported
admin permission, default branch `main`, and `main` at
`fd3cfca03cd85056f4cae1b47d091ee226382ca1`. Its current branch protection
requires `factory-required-check` from Actions app `15368`, enforces
administrators, requires zero GitHub approving reviews, and disables force
pushes and deletions. The branch-rules read returned no matching rules.

Copilot CLI `1.0.129` completed prompt-free ACP `initialize` and `session/new`
and advertised `gpt-6.2-sol`; no model was selected and no prompt was sent.
The model-list response did not identify its active GitHub account or
sponsoring organization, so it cannot be tied to the separate GitHub identity
check. No issue number was supplied, so no issue was read. No factory role,
model prompt, checkout, GitHub write, Actions run, PR, or merge occurred.

The check confirms current repository metadata and model availability only.
It does not establish exact write/merge permissions, the CLI's sponsoring
policy context, or an authorized usage ceiling. Gate B remains closed.

In the follow-up form, the maintainer selected 66.28974 AI credits as a
proposed threshold, but left the intended Copilot account context and issue
number blank. This is not live authorization. No issue was read.

## Disposable Target

The maintainer authorized setup of [`jasonpanggit/software-factory-v2-sandbox`](https://github.com/jasonpanggit/software-factory-v2-sandbox) as the public GitHub target. GitHub confirmed its identity and public visibility; it had zero branches after creation. It now contains the separately authorized synthetic bootstrap below. Future contents must be synthetic fixtures only: no project code, credentials, or private logs. Setup does not authorize later writes.

Read-only inspection reported that `jasonpanggit` has repository admin, maintain, push, pull, and triage permissions; GitHub auto-merge is disabled; and the repository ruleset list was empty. These observations do not establish all required workflow permissions or inherited policies. The separately authorized branch protection is recorded below. Further protection or merge-setting changes require separate authorization.

### Read-only identity and policy recheck

On 2026-12-21, GitHub identified the credential used for inspection as `jasonpanggit` and reported admin, maintain, push, pull and triage permissions for the sandbox. Issues and Actions were enabled. `main` was still at the bootstrap SHA. GitHub returned no rulesets, including inherited rulesets in the repository listing, and no active branch rulesets for `main`; the separately configured branch protection still applied.

The branch protection required a PR and `factory-required-check` from GitHub Actions app ID `15368`, with administrator enforcement, zero required GitHub approving reviews, no code-owner approval, and no last-push approval. The check succeeded on the bootstrap SHA. GitHub allowed the `merge` method and reported its separate auto-merge feature disabled. No PR was present; the recheck did not exercise write permissions or merge enforcement.

The maintainer approved recording `jasonpanggit` as the planned GitHub operator and a separate fresh model invocation as the mandatory independent reviewer. No separate GitHub approving-review identity is planned under the current rules. Recheck before GO; if policy adds a required human approval, stop and identify an authorized separate reviewer. Use the existing `merge` method only if the runner has explicit authority, exact-head check and independent review evidence, and GitHub's requirements are satisfied. Do not bypass protections or enable GitHub auto-merge. The approval was for documenting the plan, not for granting runtime authority or writing to the sandbox.

The approved planning policy is to alert at 10 factory-started model invocations across both scenarios combined. Count each factory-started invocation, including failed ones. The alert is advisory; the run is limited to one failing-check attempt and one explicit retry of the same eligible issue, with no automatic reruns. If reliable per-job token or credit usage is unavailable, report it as unavailable. This does not verify subscription limits or authorize live usage.

## Minimal Sandbox Design

The maintainer accepted this design for planning on 2026-12-21. Acceptance does not authorize changing the sandbox or starting the factory.

1. **Bootstrap:** A separately approved setup exception created `main` with only synthetic fixture files and one GitHub Actions workflow, ran its initial check, and configured protection. Further pushes and Actions runs require explicit authorization; stop if setup cannot satisfy the gate.
2. **Required check:** Use one stable, named check triggered on branch pushes, so the check can be tied to the pushed PR head SHA. Its synthetic input makes the first attempt fail and the retry pass without changing protection. The validator verifies that the check actually ran, checks its source, conclusion, and SHA, and rejects skipped, neutral, missing, or stale results. Confirm the fixture workflow and check logic match the approved baseline; the attempts must not alter those files.
3. **Protection:** Require pull requests and the named check for `main`, enforce the rule for administrators, and do not bypass or weaken it for either attempt. Verify effective rules and check results in GitHub rather than assuming a setting took effect. Existing repository rulesets were empty when inspected; inherited or branch-specific policies still need verification.
4. **Review and merge:** Use `jasonpanggit` as the proposed operator and a separate fresh model-review invocation as the independent reviewer. The runner must record and enforce the reviewer verdict for the exact head; this is not a GitHub approving review. Recommend no GitHub required-approval count for this synthetic proof unless policy requires one: a PR author cannot approve their own PR, and Copilot reviews do not count as required approvals. If an approval is required, stop and identify an authorized separate reviewer rather than bypassing it. Once checks and review pass, the runner requests a normal merge with an exact-head guard and verifies GitHub's merge result. GitHub's separate auto-merge setting need not be enabled if the runner performs the merge after requirements pass; never use an admin bypass.
5. **Failure first:** The first PR must receive the failing required check and remain unmerged. Only if the same issue remains open and eligible, explicitly retry in a fresh PR and review context. Recheck both PRs afterward: only the retry may have merged.
6. **Usage and evidence:** Keep the existing advisory threshold of 10 factory-started model invocations across both attempts and no automatic reruns. Record actual available usage or `unavailable`; the threshold is not a spend cap. Use the restricted diagnostic as launch and usage-export evidence only. Verify actual role capabilities and retained controls; do not assume `--no-custom-instructions` disables skills or configured MCP servers.

The design uses [GitHub's protected-branch checks](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), [review requirements](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews), and [status-check semantics](https://docs.github.com/pull-requests/reference/status-checks). A push by a workflow's `GITHUB_TOKEN` may not trigger a subsequent workflow; the proposed local operator push and its check must be verified in the separately authorized setup.

## Setup-Only Authorization (Executed)

The maintainer separately authorized creation of one empty public repository. The signed-in account was `jasonpanggit`, GitHub's creation form reported the name available, and the repository was created and verified. This exception does not authorize pushes, fixture files, issues, pull requests, Actions runs, model calls, policy changes, or Phase 2 work.

The maintainer subsequently authorized a separate synthetic bootstrap: one initial commit, its initial GitHub Actions check, and protection for `main`. Commit `77e0dc8e0a0ff13963b8a2f12d68c66b9d23c33e` contains the synthetic check and passing input. The [initial run](https://github.com/jasonpanggit/software-factory-v2-sandbox/actions/runs/50749064843) succeeded, and GitHub reported `factory-required-check` successful on that exact SHA. A read-back of branch protection showed the GitHub Actions check required, PRs required with zero GitHub approving reviews, administrator enforcement enabled, and force pushes and deletion disabled. This confirms configuration, not enforcement on a real PR. No issue, PR, model call, or factory run was part of this bootstrap. Further repository writes and live validation remain unauthorized.

## Locked Pipeline Decisions

- **D-01:** Use a maintainer-supplied, pre-created issue number from a configured repository. Reusable issue-queue/label intake is excluded from v1; issue-queue intake remains deferred to v2.
- **D-02:** A missing, closed, or otherwise ineligible issue stops with a clear blocker. Do not silently select another issue.
- **D-03:** Refuse repeat processing by default; retry requires an explicit maintainer action.
- **D-04:** Use one model for every model-calling role. `gpt-6.2-sol` is a candidate pending account and model-availability confirmation for the intended factory CLI context.
- **D-05 (revised):** Code review uses the same model in a separate role in the normal shared environment, including the builder report; it is not OS-isolated.
- **D-06:** If the candidate is unavailable, stop before work and require explicit model remapping and restart; do not automatically substitute another model.
- **D-07:** The mapping is a functional candidate assignment only, not a claim of equivalent quality, latency, context size, or cost. Confirm model availability and the account for the intended CLI context before GO; no blanket owner confirmation is required. Factory workflow behavior remains unverified until authorized live validation.

## Stop/Go Boundary

**Gate A — offline implementation:** T001–T004 may use synthetic fixtures, local temporary repositories, and mocked Copilot and GitHub interactions when explicitly authorized. The maintainer subsequently approved the role-based reviewer revision and its offline implementation; this does not open Gate B.

On 2026-12-21, the maintainer explicitly approved Gate A for T001–T004 in the approval form. This approval does not affect the live readiness items or authorize T005.

Gate A implementation and offline verification are recorded in [02-01-SUMMARY.md](../02-single-issue-pipeline-dashboard/02-01-SUMMARY.md). Its reviewer-isolation requirement is superseded. The revised normal-environment reviewer has not been live-verified.

In a separately approved prompt-free check, the CLI advertised `gpt-6.2-sol` with Copilot and GitHub token overrides removed. The local account display did not establish which account supplied that access. That preflight does not establish the intended launch context. Do not copy stored secrets. Installed CLI help documents a fine-grained token with `Copilot Requests` permission as a supported headless credential, subject to the applicable account policy.

On 2026-12-21, a separately approved prompt-free check loaded the ignored local credentials file without displaying its contents. GitHub identified both the runner and dedicated credential as `jasonpanggit`, the two token values differed, and the CLI advertised `gpt-6.2-sol` in the dedicated credential context. No model prompt or repository write was made. This does not establish token scopes, sponsoring seat, model invocation, effective reviewer isolation, repository write grants, or live authorization; all remaining Gate B conditions still apply.

In a subsequent separately approved sandbox preflight, synthetic filesystem probes passed: the sandboxed process could read its own input but not a factory file or a separate synthetic session. The actual CLI under that sandbox answered initialization but rejected the prompt-free `session/new` request; no model prompt was sent. The adapter did not expose a diagnostic reason, so the cause is unknown. This does not establish whether the normal reviewer role can start or is properly isolated; Gate B remains blocked.

One separately approved follow-up probe supplied the role's explicit session ID with ACP under the same sandbox. The CLI exited before returning an initialization response; diagnostic stderr was discarded, so this does not establish why it exited or whether the flag caused the exit. No prompt or repository write was made. The ordinary prompt-mode reviewer launch has not been exercised.

In a subsequent local diagnostic with synthetic credentials and networking denied, the CLI explicitly reported that `--session-id` cannot be combined with `--acp`. This explains that follow-up probe's argument combination, not the earlier ACP `session/new` rejection or either prompt-mode failure. Prompt-free role startup in the network-denied synthetic environment reported `Operation not permitted` during session initialization, but this alone does not distinguish sandbox filesystem denial from the deliberate network denial.

A synthetic filesystem probe under the same access profile permitted creating and reading the designated session directory and writing inside it, but denied listing its parent session store. Whether the CLI requires that listing is unverified; this observation does not identify the prompt-mode failure's cause.

Additional local synthetic probes found an isolation gap: while the profile blocked a prior `session-state` canary, it allowed reads of canaries representing `session-store.db` and CLI logs outside that directory. GitHub documents both as part of the CLI configuration directory; the database contains cross-session data. These probes did not inspect real logs or databases. They remain relevant history, but an OS-enforced reviewer boundary is no longer required.

The former reviewer preflight and launch failed closed before CLI startup while that boundary was unresolved. An offline, network-denied prototype with a separate synthetic home blocked synthetic project files, prior session files, a cross-session database and logs, while allowing an isolated hook canary and CLI ACP initialization. Its `session/new` did not complete with synthetic credentials. With a synthetic offline provider configuration and networking still denied, `session/new` completed, but the synthetic session-start hook did not run during that prompt-free check. The prototype does not establish real launch behavior, effective policy or hook preservation, or complete filesystem isolation, and was not installed as the reviewer boundary.

After separate approval, a synthetic prompt to an in-process fake provider over a sandbox-restricted loopback port completed with no real credentials or external network access; both synthetic session-start and prompt-submitted hooks executed. This demonstrates synthetic hook execution in the prototype only. It does not show that the operator's required configuration, hooks, managed policy, or real Copilot launch are preserved.

A session-local synthetic staging prototype subsequently copied two explicitly recognized settings and a single self-contained synthetic hook into an isolated home, rejected unknown configuration and hook dependencies and symlinked settings, blocked synthetic shared-state and project canaries, and ran the staged hook through a loopback-only fake provider. It is deliberately limited to exact synthetic fixtures and is not integrated into the factory. A separate synthetic hook using the documented `COPILOT_HOOK_DIR` expansion failed because that variable was empty in that observed CLI hook invocation; real hook compatibility remains unresolved. No real configuration, credential or paid model was used.

The synthetic prototype was extended to stage a file-backed hook with a synthetic home-relative script and input file. It ran the staged hook through the local fake provider, verified its synthetic output, blocked synthetic shared-state and project canaries, and rejected unrecognized hook and script dependencies. This remains an exact-fixture experiment, not a general-purpose staging implementation or evidence about actual hooks.

After the maintainer chose synthetic-only testing, an additional canary showed that the original allow-default profile could both read and write a neighboring synthetic file outside the specifically denied paths. A synthetic write-restricted variant denied the neighbor write while allowing the staged file-backed hook to run with the fake provider; it still allowed the neighbor read. An experimental more restrictive read profile denied that synthetic read, but the CLI exited before ACP initialization, including with a `/dev/null` exception; the cause is unknown. No real hooks, credentials, or paid model were used. Actual policy behavior and real reviewer launch remain unverified.

In further synthetic-only diagnostics, a prompt-free `--version` control succeeded with network disabled and writes restricted, while a broad data-read restriction caused the CLI to abort with signal 6 and no stderr; targeted system-path exceptions did not resolve it. A narrower profile denying file data reads within the synthetic test root outside the role home allowed the staged hook and fake-provider prompt to complete, and blocked a neighbor canary there. A separate synthetic canary outside that root was still readable, so the profile does not establish general read isolation; allowing metadata is also not a confidentiality guarantee. The abort's cause remains unknown.

An additional synthetic candidate denied data reads under `/Users`, `/Volumes`, `/Library`, and `/private/var` outside the role home, with an exception for the CLI binary, and restricted writes outside the role home. It blocked two synthetic temporary-file canaries while the synthetic hook and fake-provider prompt completed. These are selected path checks, not proof of complete isolation; metadata, other paths, executable exceptions, and policy behavior were not comprehensively verified. In particular, denying `/Library` may obstruct managed policy, so the candidate cannot be used as the factory boundary without resolving that issue and the actual configuration-preservation requirements.

A separate filesystem-only synthetic policy fixture showed that a literal exception allowed its designated synthetic policy file while denying a neighboring file, a neighboring symlink, and the same policy path after replacement by a symlink to that neighbor. This test did not involve the CLI reading a policy or prove protection against races; it does not identify or preserve real managed policy.

GitHub [documents](https://docs.github.com/en/copilot/how-tos/administer-copilot/manage-for-enterprise/use-managed-settings/deploy-managed-settings) three managed-settings delivery sources: server-managed, macOS forced managed preferences, and the root-owned file `/Library/Application Support/GitHubCopilot/managed-settings.json`. It also states that CLI server-managed settings can be unavailable if retrieval fails and no cache exists. These documented mechanisms do not establish which policies apply here or whether any synthetic sandbox preserves them. Denying all `/Library` data reads may block file-based settings; synthetic policy-file exceptions do not prove that native preferences, server refresh, or the real policy file are honored.

With the maintainer's explicit approval, a metadata-only check found no file at the documented macOS file-based settings path. No file contents or other policy sources were inspected. This does not establish that MDM or server-managed settings are absent or that a future launch can preserve them.

### Isolation alternatives (historical read-only research; superseded)

- **Process sandbox:** The synthetic profile protected selected paths but did not establish complete isolation or policy preservation. GitHub [documents](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/about-cloud-and-local-sandboxes) that its own local sandbox restricts spawned commands, while built-in file tools run in the unsandboxed Copilot process and follow policy on a best-effort basis.
- **Dedicated non-administrator macOS reviewer account:** Previously considered as a design candidate, but not adopted. A separate account and private home can provide an OS-permission boundary, subject to effective ACLs, shared directories, process access, credential handling and an independently verified handoff. Account separation does not automatically preserve user-level hooks, settings, or server-managed policies. No account has been created or authorized.
- **VM or Linux container:** A VM can isolate the whole CLI process, while Linux containers on macOS run within a Linux VM and depend on runtime and mount configuration; see [Docker's comparison](https://docs.docker.com/learn/content/what-is-a-container/). Neither automatically inherits the macOS account's hooks or device management; guest policy delivery, credentials, mounts, network and handoff need separate verification. No environment has been created or authorized.
- **GitHub cloud sandbox:** GitHub [documents](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/about-cloud-sandboxes) whole-session isolation from the local machine and other sessions, subject to availability, policy and usage billing. CLI `--cloud` is interactive and cannot be combined with `-p` or `-i`; compatibility with this proof runner and independent review requirements is not established. Cloud operation is not authorized by the current local proof gate.

These alternatives were not adopted. Applicable policy and required hooks remain in force for the normal launch.

A separately approved metadata-only inventory found user settings, internal CLI configuration, personal instructions, MCP configuration, hooks, agents, skills and installed plugins, as well as project instructions. No configuration contents, credentials or previous sessions were read. Presence alone does not establish which components are required or how to preserve their behavior; the separate-home prototype must not silently omit them.

With separate approval, a local read-only classification of user settings and hook definitions found seven effective macOS hook command fields. One references an absolute path, two use shell expansion referencing the home directory, and three contain shell operators; no hook command or setting value was recorded. Those command dependencies and managed policy must be accounted for before a staged home can be considered equivalent. Static classification alone cannot determine every runtime dependency.

A separately approved metadata-only check identified one regular file under the user's home through static home-directory references; its contents were not read and symlinks were not followed. Compound commands and nonliteral dependencies remain unresolved; the inventory does not establish a complete dependency graph.

With separate approval, that one script was classified privately without execution or following references. The static patterns indicate filesystem read/write operations and environment references. No command, setting, script content, or secret was recorded. This heuristic does not establish the script's complete or transitive dependencies.

Another separately approved probe repeated the original ACP launch and retained only predefined error categories. Initialization succeeded and `session/new` returned JSON-RPC `-32603` (internal error); neither its error nor captured stderr matched the selected categories. The underlying cause remains unknown. No model prompt or repository write was made.

The maintainer then approved one synthetic prompt-mode reviewer launch using the dedicated credential. The sandboxed command exited with status 1 before the adapter could confirm a reviewer result or usage; its stderr was not retained. Whether a model request occurred and any usage incurred are unknown. No sandbox repository operation was attempted. Do not retry automatically or treat this as a verified reviewer boundary.

After the maintainer approved offline redacted diagnostics and one further synthetic reviewer launch, the retry also exited with status 1. Its output matched no recognized diagnostic category, and its own session event evidence and usage were unavailable. Whether that retry reached a model is unknown. No sandbox repository operation was attempted; do not retry automatically.

The maintainer requested a cheaper model for development testing until the live proof. A prompt-free check with the dedicated credential advertised `gpt-6-luna`; it is the candidate for separately authorized synthetic development tests, not a substitute for the live proof's `gpt-6.2-sol`. Offline tests remain preferred. No prompt was sent by this catalog check.

After approving the shared-environment reviewer revision, the maintainer
authorized one synthetic reviewer invocation using `gpt-6-luna`, the existing
credential, a temporary Copilot home and a synthetic-only hook. The revised
adapter returned `PASS`; session evidence reported the selected model, one tool
execution and two assistant messages. The synthetic hook ran, and reported usage
was 77,666,000 nano-credits. No GitHub repository operation was performed.
This confirms the synthetic invocation, not the normal production configuration,
actual hooks, underlying API-call count, or the end-to-end live proof. The
earlier sandboxed-launch failures remain unexplained.

In a subsequent authorized read-only readiness check, GitHub identified the
runner as `jasonpanggit`. The public sandbox had no open issues; `main` remained
at the authorized bootstrap SHA and protected with the expected Actions check,
administrator enforcement and zero required approving reviews. The runner
credential was present and the optional credentials file had mode `600`; this
does not establish their complete grants. No model or real hook was run.

The maintainer then authorized creation of the synthetic issue
[`jasonpanggit/software-factory-v2-sandbox#1`](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/1).
GitHub confirmed it open with the approved title and body. Issue creation does
not authorize a factory run, model calls, PR creation, or merge.

The maintainer subsequently approved exactly one first failing-check attempt
for that issue using `gpt-6.2-sol`, a temporary Copilot home and synthetic-only
hooks. This permits its model calls, branch and PR creation, and required check;
it does not authorize a merge or retry, waive applicable policy, or verify the
normal hook configuration. The runner account and its reported repository
permissions were rechecked; any missing effective permission remains a blocker.

**Gate B — live proof:** The authorization for that first attempt has been
spent. Any further attempt requires explicit authorization; the planned
success retry and merge remain separately gated. Stop if applicable policy or
an effective permission blocks the run.

The approved first attempt stopped during the build role with
`build attempted an unexpected tool or skill`. The retained evidence does not
distinguish which event caused the failure; temporary session events were
removed with the temporary home. The spec invocation reported 0.765 credits;
the failed build's usage is unavailable, so total usage is unknown. GitHub
read-back confirmed no branch or PR was created and no merge was attempted.
The expected failing required check did not run, so the first scenario is
UNKNOWN, not PASS. Do not retry under the spent authorization.

An approved offline fix now records which sanitized event categories caused a
role failure and retains trustworthy usage exports even for failed roles. It
does not recreate the deleted evidence, identify the original event, relax the
role safeguards, or authorize another model invocation. The persisted
`proof-1-1` attempt also prevents starting another first attempt without a
separately approved recovery.

The maintainer approved one synthetic build-role diagnostic using
`gpt-6-luna` and a temporary home with a synthetic hook. It passed and reported
46,105,000 nano-credits; it does not explain the earlier `gpt-6.2-sol` failure.
The failed attempt's retained specification requested preserving existing
content, although read-only inspection confirmed that the authorized baseline
has no `fixture/proof-result.txt`. This mismatch may have encouraged an
unnecessary file read but cannot establish which event actually occurred.
Offline role instructions were clarified to identify the file as new.

After separate approval for up to two synthetic `gpt-6-luna` role calls, the
spec role stopped on both a tool request and tool execution; the build role was
not invoked. The failed spec reported 63,650,000 nano-credits, and the
synthetic hook ran. In a separate offline local-provider probe, the current
`--available-tools=view` configuration advertised one tool despite the role's
read denial; this exposes a conflict between tool visibility and the runner's
zero-tool-event requirement. An empty `--available-tools=` advertised 17 tools
in that synthetic probe and must not be used as a no-tool setting. These
results do not prove the cause of the earlier `gpt-6.2-sol` failure.

The maintainer then approved read-only tool access for spec and build roles.
Their tool events are no longer treated as automatic failure; shell and write
permissions remain denied, as does reading `.factory-credentials.env`.
This is not OS-enforced isolation. The change passed offline tests but has not
been proven in the normal production configuration.

After separate approval, a synthetic two-role test using `gpt-6-luna`, a
temporary home and a synthetic hook passed both spec and build. Reported usage
was 76,398,000 and 47,042,500 nano-credits respectively. This confirms those
roles in that test configuration; it does not identify the original
`gpt-6.2-sol` failure or authorize another live proof attempt.

The maintainer approved creating a fresh synthetic issue rather than changing or
removing the failed job. GitHub confirmed
[`jasonpanggit/software-factory-v2-sandbox#2`](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/2)
open with the approved synthetic body. Creating it does not authorize a proof
attempt or a merge; the earlier issue and failed record remain intact.
The maintainer subsequently approved exactly one failing-check attempt on
issue #2 using `gpt-6.2-sol` and synthetic-only hooks. This allows its branch,
PR and required check, but no merge or success retry.

That attempt passed the failure-path scenario: GitHub confirmed
[`jasonpanggit/software-factory-v2-sandbox#3`](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/3)
open and unmerged, with the expected Actions check failing on head
`1e4682ce2a949f39716fb1031002e7dbfeb4216e`. The issue remained open, the
dashboard rendered the failed check, and no merge was attempted. Two
`gpt-6.2-sol` role invocations reported 1.5092 credits total; the synthetic hook
ran. This authorization is spent. The successful retry and merge remain
separately gated.

The maintainer subsequently approved one success retry for issue #2 with
`gpt-6.2-sol` and synthetic-only hooks, including a conditional merge if the
exact-head checks, review and repository policy permit it. The failed PR must
remain unmerged. No automatic reattempt is authorized.

The retry passed: GitHub confirmed
[`jasonpanggit/software-factory-v2-sandbox#4`](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/4)
merged with reviewed head `d78acdc5ac57bdaba5d96c6c20ead1740897f1d7`,
the required Actions check succeeded on that head, and issue #2 closed. The
separate model reviewer recorded PASS for that head; it was not a GitHub
approving review. PR #3 remains open and unmerged. The dashboard rendered the
confirmed merge. The retry's three `gpt-6.2-sol` role invocations reported
4.1644 credits; combined with the first issue #2 attempt, reported usage was
5.6736 credits. The synthetic hook ran. These results establish a synthetic
proof with temporary configuration, not normal-hook compatibility or
production reliability.

Gate A does not authorize factory model calls, test-repository writes, issue creation, pull requests, merges, Actions execution, or credential changes. Any live preflight before Gate B requires a separately scoped exception. The CLI diagnostic did not authorize either gate.

Offline checks establish deterministic behavior or local enforcement where tested, not live CLI isolation, GitHub write permissions, or merge enforcement.
