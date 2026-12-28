# Copilot port: gaps and solutions

Reviewed against upstream revision
`8ad763c0d3a24b1341530c8269a8acafa0025f09` and installed Copilot CLI
`1.0.126-4` on 2026-12-21. CLI help is the evidence for local capabilities;
App task tools/model catalog are evidence for this serving App, not every
App release. These are compatibility findings, not a vulnerability audit.

| Gap | Solution in this port | Remaining qualification |
|---|---|---|
| `.claude/agents`, Claude tool names and aliases | Native `.github/agents/*.agent.md`; supported read/search/edit/execute aliases; exact model IDs. | Copilot aliases filter capabilities, not file paths. Execute can also write. |
| Fable/Opus unavailable under those aliases | Role-based GPT-6.2 Sol mapping; Sonnet/Haiku retained through Copilot. Config is explicit and snapshotted. | No benchmark equivalence or account entitlement claim; check `/model`. |
| Claude Agent tool's `subagent_type` schema | Factory skill uses the host's actual custom-task schema and `factory-*` profiles. Independent reviewers still run separately. | New session/profile discovery is required; not all App builds expose the same tools. |
| Claude `SendMessage` addressing | Track returned agent IDs; use supported same-job messaging. Respawn a completed one-shot role from files when necessary. | Do not confuse background agent IDs with App project-session IDs. |
| Background scheduling and fixed subagent limits | Preserve file-backed stages; default concurrency 1, launch independent reviewers together, wait for notifications. | No assumption that Copilot has Claude's fixed limit of 20; respect host capacity/quota. |
| Claude builder stop-hook event/transcript format | Remove the Claude hook and `gate --hook`; keep the mandatory gate before review and again before merging. | Loss of the early "nudge," not loss of the real gate. No fake equivalent hook. |
| Claude transcript cost reader | Remove transcript scraping/prices. Nominated CLI dispatch exports usage using `--usage-output-file`; the dashboard shows complete, partial, or unavailable reported credits. | Native App/subagent attribution is not universally exportable; reported credits are not an invoice or a dollar estimate. The first real-code job has partial recorded usage and omits the separately observed 19.8-credit failed intake. |
| CLI/App permission behavior | Interactive CLI fallback preserves prompts; App uses existing permissions. No automatic blanket grants. | Unattended continuation may pause or deny tools; operator must authorize necessary access. Prompt constraints are not a security boundary. |
| Folder-only App session has no managed GitHub branch | Toolkit can be developed here; run jobs against a separately configured Git-backed checkout. `doctor --repo` checks prerequisites without writes. | The separately authorized local sandbox checkout was used for the proof; App-native, cloud and remote execution remain unverified. |
| App PR tools target their tracked branch | Builder uses `gh` scoped to its actual job branch for draft PRs; orchestrator does not create a PR for its own branch. | Requires locally authenticated gh with repository write access. |
| Upstream considers agent APPROVE sufficient for merge | Default `auto_merge: false`; approver recommends/escalates. Script refuses merges unless operator-enabled config permits them; match PR head SHA. | Config enablement is not proof of authorization; orchestrator must have an explicit operator decision. |
| Review files only contained a verdict | Add full COMMIT headers; state transitions reject stale gate/reviews/approval. Gate rejects dirty or changed checkout after checks. | Agents must actually inspect the bound revision; a header alone is not evidence quality. |
| Factory trust files could be added/changed by a feature | Protect scripts, skill and profiles as well as checks/config; check both rename paths and additions. | Maintenance of the factory itself requires a separate operator-led change, not a feature job. |
| `agent-browser` not guaranteed in Copilot environments | Use it when installed, otherwise an available browser tool with job-specific pages; report blocked verification explicitly. | Without a browser, required visual/interaction criteria cannot pass. No screenshots inferred from code. |
| Existing project methodology/customizations | Install with collision checks; adapt AGENTS.md and real project checks. Skill respects any established scope/approval workflow. | GSD/Spec Kit is not imposed on projects that do not use it. |
| Upstream GPLv3 derivative distribution | Keep LICENSE and NOTICE.md; mark modified upstream files. | Preserve GPL requirements when distributing; this port does not grant a proprietary relicensing right. |

## Why there is no SDK rewrite

The original is already a prompt-and-script factory, not an Anthropic SDK
application. Copilot CLI/App can discover skills and custom agents directly;
the deterministic Python spine needs no external AI package. Adding a second
SDK orchestration service would introduce authentication, state and lifecycle
complexity without solving a required gap.

`dispatch` is a narrow CLI compatibility adapter for **one role**, not a second
queue engine. If the App cannot delegate custom reviewers, use the CLI rather
than weakening independent review. File-backed state remains the recovery
interface across both clients.

## Evidence and validation boundary

Offline checks exercise routing, role/model selection, gate failures, protected
paths, stale evidence, transitions and merge refusal using temporary local
repositories and mocked GitHub responses.

Separately authorized CLI runs against the disposable sandbox produced a
deliberately failing required check on PR 7, and a fresh retry on PR 8 that
passed its exact-head check and independent review and was confirmed merged.
The retry used `gpt-6-luna` for all model roles. Both builders needed separately
authorized runner-owned checks after their shell check requests were denied.
The runs required individual operator approvals and intervention; they do not
establish unattended automation, App-native execution, or model equivalence.
PR 7 remains open, and protections were not bypassed.

References:

- [Copilot custom agent schema](https://docs.github.com/en/copilot/reference/custom-agents-configuration)
- [Invoking custom agents](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/invoke-custom-agents)
- Installed `copilot help agents`, `copilot help skills`, `copilot help billing`,
  `copilot --help`, and `gh pr merge --help`.
