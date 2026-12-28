# Model policy

The upstream `config.json` prices name `claude-fable-5-1`,
`claude-opus-5-5`, `claude-sonnet-5-5` and `claude-haiku-5-5`. Its agent
frontmatter uses the aliases `fable`, `opus`, `sonnet`, `haiku`.
Those aliases are **not Copilot model IDs**, and those prices are not GitHub
subscription billing rates.

| Role | Upstream | Copilot selection | Rationale |
|---|---|---|---|
| Intake | Fable | `gpt-6.2-sol` | Strong reasoning for scope, risk and rejection decisions; user-requested example. |
| Spec writer | Opus | `gpt-6.2-sol` | Detailed repository-grounded specifications. |
| Builder | Opus | `gpt-6.2-sol` | Multi-file implementation and debugging. |
| Approver | Opus | `gpt-6.2-sol` | Evidence synthesis; not a substitute for merge authority. |
| Security reviewer | Opus | `gpt-6.2-sol` | High-consequence review role. |
| Medium/high code reviewer, UX | Sonnet | `claude-sonnet-5.5` | Same named model family exposed by Copilot. |
| Low code reviewer, UI | Haiku | `claude-haiku-5.5` | Same named lightweight model family exposed by Copilot. |
| Orchestrator (new profile) | Session-selected | `gpt-6.2-sol` | Explicit default; scripts remain responsible for transitions. |

Fable/Opus to GPT is a functional recommendation, not a quality, latency,
context-size or cost guarantee. Even matching Claude families can have different
runtime settings and tool behavior through Copilot.

## Where the policy lives

- `factory/config.json`: models for pipeline stages and risk/surface routing.
- `job.json` `agents.stages` and `agents.reviewers`: accepted job's snapshot.
- `.github/agents/*.agent.md`: standalone defaults. Code reviewer defaults
  to Haiku; a medium/high-risk invocation explicitly overrides it to Sonnet.
- `factory/bin/dispatch`: resolves the snapshot and supplies `--model`.
- The factory skill: supplies the same explicit override to native tasks.

For an all-GPT setup, replace the model values in `models`, every `routing`
table, and `surface_reviewers` with `gpt-6.2-sol`. Edit frontmatter too if you
want the same defaults when selecting roles directly outside the pipeline.
The configured orchestrator model is selected through its profile or the
client's `--model`/model picker.

Before new jobs, check each exact ID in `/model` with the actual account and
organization policy. A CLI installation or static validation proves neither
entitlement nor remaining budget. If a model is unavailable, explicitly choose
a replacement and reroute before entering spec. For a resumed accepted job,
do not hand-edit job.json: preserve the policy or stop for operator-approved
recovery. There is deliberately no automatic fallback list.

Use `/usage` and GitHub billing to compare real consumption. On clients with
`--usage-output-file`, dedicated role sessions can export real credits,
premium-request cost and token metrics. These are not USD invoices and do not
establish what a different model would have cost.
