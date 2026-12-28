---
type: execute
autonomous: true
requirements: [PIPE-03, PIPE-04, PIPE-05, MODEL-01]
files_modified:
  - specs/001-single-issue-pipeline/spec.md
  - specs/001-single-issue-pipeline/tasks.md
  - factory/bin/_proof.py
  - factory/bin/_proof_cli.py
  - tests/test_proof.py
  - README.md
  - .planning/phases/01-planning-validation-readiness/01-READINESS.md
  - .planning/STATE.md
---

<objective>
Restore the original factory's separate reviewer role in the shared project/job environment, with offline evidence only. The approved revision in `/Users/jasonmba/.copilot/session-state/4ccd485a-cec9-42c4-ac06-d2086d4dabba/plan.md` supersedes the added isolation requirement. Do not infer the cause of previous launch failures or claim a live proof succeeded.
</objective>

<context>
@specs/001-single-issue-pipeline/spec.md
@specs/001-single-issue-pipeline/tasks.md
@factory/bin/_proof.py
@factory/bin/_proof_cli.py
@.github/agents/factory-reviewer-code.agent.md
@tests/test_proof.py
@.planning/phases/01-planning-validation-readiness/01-READINESS.md
</context>

<tasks>

<task type="tracer" tdd="true">
<name>Specify and connect one shared-environment reviewer path</name>
<files>specs/001-single-issue-pipeline/spec.md, factory/bin/_proof.py, factory/bin/_proof_cli.py, tests/test_proof.py</files>
<behavior>
- A mocked successful retry reaches a distinct reviewer invocation with the issue, specification, actual build.md report, exact head and diff; its manifest and verdict bind to that head.
- The reviewer runs in the normal project/job context, can read the relevant job files, and does not require the prior isolation guard or a credential distinct from the runner's.
- A launch failure remains a visible failed invocation and blocks merge; no live CLI or network is needed for these tests.
</behavior>
<action>First revise AC-05 and its related goal/evidence text in spec.md to describe a separate reviewer role, not an OS security boundary; allow the builder report as in the original reviewer profile. Write the failing mocked end-to-end test, then adapt `_proof.py` and `CopilotRoles` in `_proof_cli.py`: pass the actual spec and build report with issue, diff and reviewed head; run the reviewer in the normal job/project context rather than a disposable isolated directory. Remove the unconditional `reviewer_prefix` block and isolation-specific session restrictions; adjust reviewer launch arguments and event checks so the reviewer can actually read its job context without automatically granting all permissions. Retain the distinct invocation ID, manifest, model evidence, explicit error reporting and usage handling. Remove the mandatory separate-token comparison; retain safe existing credential-file parsing when that option is used and support the normal existing CLI credential context without printing credentials. Preserve applicable instructions, hooks and policy. Do not change GitHub protection, authorization, exact-head checks or merge logic.</action>
<verify><automated>PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_proof.py -v</automated></verify>
<done>Mocked review receives the real report and associated context; a normal reviewer launch is no longer blocked solely for isolation or token separation, and the spec makes no isolation claim.</done>
</task>

<task type="auto" tdd="true">
<name>Complete offline regressions and align implementation tasks</name>
<files>tests/test_proof.py, specs/001-single-issue-pipeline/tasks.md</files>
<behavior>
- Reviewer launch, session evidence, applicable input/tool behavior and failure diagnostics are tested using synthetic data and mocked processes; no factory model or network call occurs.
- Stale head, failed checks or review, unconfirmed merge and missing Gate B authorization still prevent a successful merge; existing credential-file safety and redaction remain tested.
</behavior>
<action>Revise T001, T002 and T004 to match the approved role-based review and retain their existing policy and gated-validation obligations. In `tests/test_proof.py`, replace tests asserting approved-input-only isolation, process-sandbox enforcement and distinct-token rejection with focused tests for the shared role context, build.md access and normal credential handling. Preserve credential-file safety, sanitized diagnostic and model/usage tests, and existing stale-head, policy, check, failure, retry and exact-head merge coverage. Test the actual adapter with mocked `command`, model preflight and synthetic session events as well as the mocked runner; do not invoke Copilot or GitHub. Investigate the prior launch failures only through offline code and synthetic diagnostic tests: record them as unexplained, not as fixed by removing isolation.</action>
<verify><automated>bash factory/checks.sh</automated></verify>
<done>The offline suite passes without a factory model call or sandbox-repository write; error handling and conditional exact-head merge remain covered.</done>
</task>

<task type="auto">
<name>Update readiness and user-facing instructions</name>
<files>README.md, .planning/phases/01-planning-validation-readiness/01-READINESS.md, .planning/STATE.md</files>
<action>Update only the directly affected reviewer and readiness text. Replace current claims that a dedicated reviewer credential or OS sandbox is mandatory with the shared-environment role model and explicitly state it is not an enforced isolation boundary. Preserve historical probe and launch results as history, marking isolation alternatives and their former requirement superseded rather than rewriting the outcomes. Record the launch failures' cause as unknown; retain unresolved intended-account/model, permissions, policy, hooks and live-proof readiness. Keep Gate B and attempt-specific authorization closed until separately approved; `gpt-6-luna` is only for separately approved synthetic development calls and `gpt-6.2-sol` remains the planned live-proof model. Do not update historical phase plans or claim live verification.</action>
<verify><automated>bash factory/checks.sh</automated></verify>
<done>README, readiness and state consistently describe the retired requirement and unresolved blockers; offline tests pass and live proof remains unauthorized.</done>
</task>

</tasks>

<verification>
Run only the offline commands above. Never invoke factory models, contact GitHub, read real credentials, write to the sandbox repository, change branch protection, commit, push, or run live validation. Synthetic temporary Git fixtures in existing offline tests are permitted. Preserve unrelated working-tree changes.
</verification>

<output>
Report files changed, offline test results, and remaining Gate B blockers; stop without a commit.
</output>
