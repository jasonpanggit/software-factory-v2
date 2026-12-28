---
quick_id: 261222-rnu
slug: expand-the-exact-run-authority-grant-to-
description: Expand the exact one-use run grant for safe bounded operations
phase: quick-261222-rnu
plan: 1
type: execute
wave: 1
depends_on: []
status: complete
autonomous: true
files_modified:
  - factory/bin/_nominated_grant.py
  - factory/bin/_nominated_runner.py
  - tests/test_nominated_grant.py
  - tests/test_nominated_evidence.py
  - specs/001-single-issue-pipeline/bounded-autonomy.md
  - README.md
estimate:
  tokens: 26000
  raw_tokens: 26000
  tasks: 3
  confidence: low
must_haves:
  truths:
    - "The exact, claimed run grant authorizes publication only for its pinned candidate and consumes that operation slot once."
    - "Retry is grant-authorized only for the same still-eligible issue after confirmed failed-PR evidence and an acceptable recorded first dashboard checkpoint."
    - "Ready/merge is grant-authorized only for the exact unchanged head after required checks, independent review, technical approval, and repository policy pass."
    - "Mismatched or failed evidence, changed pinned inputs or policy, uncertain remote outcomes, and exhausted authority stop execution without replay or protection bypass."
    - "The bounded-autonomy specification describes the expanded grant partition and its fail-closed limits without opening Gate B."
    - "The scoped drive documentation matches grant-covered execution while the manual one-use receipt path remains available for operations outside the grant."
  artifacts:
    - path: factory/bin/_nominated_grant.py
      provides: "Exact per-operation grant allowlist and narrowly scoped capabilities"
    - path: factory/bin/_nominated_runner.py
      provides: "Fail-closed grant dispatch with candidate/head checks before protected effects"
    - path: tests/test_nominated_grant.py
      provides: "Offline exact-grant, one-use, eligibility, drift, and no-replay coverage"
    - path: tests/test_nominated_evidence.py
      provides: "Offline exact-head, required-check, independent-review, and approval regression coverage"
    - path: specs/001-single-issue-pipeline/bounded-autonomy.md
      provides: "Updated offline authority partition and acceptance boundaries"
    - path: README.md
      provides: "Accurate distinction between scoped grant-driven operations and manual one-use receipts"
  key_links:
    - from: factory/bin/_nominated_grant.py
      to: factory/bin/_nominated_runner.py
      via: "GRANTED, PROTECTED, capabilities, and drive's one-use check_slot"
    - from: factory/bin/_nominated_runner.py
      to: factory/bin/_nominated_grant.py
      via: "_run_action validates grant authority and the exact candidate before execution"
    - from: factory/bin/_nominated_runner.py
      to: factory/bin/_nominated_validation.py
      via: "grant-driven drive uses an explicit grantable set; manual execute retains its existing one-use authorization checks"
    - from: factory/bin/_nominated_runner.py
      to: factory/bin/job
      via: "factory_operation delegates to existing retry, publish, and merge checks; the job command revalidates eligibility, evidence, and exact head"
    - from: specs/001-single-issue-pipeline/bounded-autonomy.md
      to: tests/test_nominated_grant.py
      via: "Offline tests enforce the documented one-run authority partition and refusal conditions"
---

<objective>
Expand the existing version-3 nominated validator's exact, one-use run grant to cover only safe publication, eligible retry, and exact-head ready/merge operations when existing safeguards pass.

Purpose: Reduce routine approval prompts without widening issue intake, model roles, target scope, or live authorization.
Output: Narrow grant/runner changes, focused offline regression tests, and an aligned bounded-autonomy specification.
</objective>

<execution_context>
@~/.copilot/gsd-core/workflows/execute-plan.md
@~/.copilot/gsd-core/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@.github/copilot-instructions.md
@factory/bin/_nominated_grant.py
@factory/bin/_nominated_runner.py
@factory/bin/_nominated_validation.py
@factory/bin/job
@tests/test_nominated_grant.py
@tests/test_nominated_integration.py
@tests/test_validation_state.py
@tests/test_nominated_evidence.py
@specs/001-single-issue-pipeline/bounded-autonomy.md
@README.md

The active STATE.md focus is offline bounded-autonomy work only; Gate B remains closed and no further live run is authorized. The user-approved Gate A scope is the authority for this change. Preserve the existing grant digest/run binding, separate claim, per-slot consumption, pinned inputs, candidate path checks, retry evidence binding, required check/review/approver checks, remote confirmation, and no-replay behavior.

User requirement: “this software factory is supposed to be as autonomous as possible. i thought we have mapped the pipeline out from zazencodes already. why are you asking such trivial questions again. are you dreaming and doing unnecessary things again.”

User direction: “if it can be done safely autonomously, then there is no need for approval, else a human”.

This plan changes only the files in `files_modified`. Do not modify product code outside the listed runner/grant files; do not broaden issue intake, model roles, or target scope. Do not call models, access credentials, make GitHub writes, perform live validation, change repository protections, or commit. Gate B remains separate.
</context>

<source_audit>
| Source | Item | Plan coverage | Status |
|---|---|---|---|
| GOAL | Approved Gate A: one exact grant may cover the bounded operations when safeguards pass | Tasks 1–3 | COVERED |
| REQ | No phase requirement IDs are assigned to this ad-hoc quick task | — | N/A |
| RESEARCH | Existing grant/runner authority partition, action checks, and bounded-autonomy contract reviewed in repository artifacts | Tasks 1–3 | COVERED |
| CONTEXT | User quote and autonomous-if-safe direction above; no additional CONTEXT.md decisions or deferred ideas supplied | Tasks 1–3 | COVERED |
</source_audit>

<tasks>

<task type="tdd">
  <name>Task 1: Tracer — let the exact grant publish only its pinned candidate</name>
  <files>factory/bin/_nominated_grant.py, factory/bin/_nominated_runner.py, tests/test_nominated_grant.py</files>
  <behavior>
    - A valid exact run grant drives the single publish slot with only the existing publish capability, after candidate validation.
    - Candidate head, base, branch, cleanliness, and allowed committed paths must still match immediately before the publish executor is called.
    - A head/input mismatch or already-consumed slot refuses before the fake effect; a successful effect cannot be replayed after restart.
    - Other protected operations remain blocked by `drive`; publish remains protected for manual `execute` unless the exact run grant covers it.
  </behavior>
  <action>Start with a failing temporary-git/offline-effect test in `tests/test_nominated_grant.py` for one grant-authorized publish and refusal on candidate drift. Add `publish` to the exact scenario grant allowlists and a narrowly scoped `GRANTABLE` set. Update `drive` to execute a protected operation only when it is grantable and present in this exact run's step list; keep `publish` in `PROTECTED` so manual `execute` still requires its one-use receipt. Make `capabilities` return only `publish: true` for the grant-driven publication. Preserve `check_slot`, grant digest binding, action persistence/confirmation ordering, and the pre-effect `check_candidate` check. Tests must use temporary repositories and a fake effect only.</action>
  <verify>
    <automated>PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_grant.py -v</automated>
    [VALIDATED: bash -n exit 0]
  </verify>
  <done>The publish tracer passes offline, is bound to the exact pinned candidate and one-use slot, and refuses candidate drift before the fake effect.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Grant retry only after the same issue's confirmed failure and checkpoint</name>
  <files>factory/bin/_nominated_grant.py, factory/bin/_nominated_runner.py, tests/test_nominated_grant.py</files>
  <behavior>
    - A retry capability is available only at the exact success-scenario retry cursor after verified first-attempt failure and a recorded first dashboard checkpoint accepted by the current retry-binding policy.
    - The retry remains for the same issue and first-attempt job; existing factory retry preflight must still confirm the issue is eligible and the prior PR/check state is the expected failed state.
    - Missing, stale, contradictory, or failed checkpoint/PR evidence refuses before the fake retry effect.
    - A confirmed retry consumes its grant slot once; interrupted or uncertain retry effects are not replayed after restart.
  </behavior>
  <action>Extend the same offline grant fixture and test the failed-evidence, checkpoint, identity, manual-receipt, and no-replay boundaries before changing behavior. Add `retry` only to the applicable exact grant sequence and `GRANTABLE`, while retaining it in `PROTECTED` for the manual `execute` path. Make `capabilities` return only `retry: true` for the exact grant-driven retry. Reuse `_retry_binding` as the precondition and preserve its recorded checkpoint sequence/verdict rules; do not infer a failed PR from local state or permit another issue/job. Keep the existing `factory/bin/job retry` preflight authoritative for current issue eligibility and failed-PR state. A remote uncertainty remains blocked and must not trigger a retry or recovery write. Do not alter the supervised version-2 approval flow.</action>
  <verify>
    <automated>PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_grant.py -v && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_validation_state.py -v</automated>
    [VALIDATED: bash -n exit 0]
  </verify>
  <done>Offline tests prove retry authority is conditional on the same eligible issue, confirmed first failure, and recorded acceptable checkpoint; failed evidence and uncertain effects stop without replay. The manual receipt path remains intact.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: Grant exact-head ready/merge, test drift refusal, and update the contract</name>
  <files>factory/bin/_nominated_grant.py, factory/bin/_nominated_runner.py, tests/test_nominated_grant.py, tests/test_nominated_evidence.py, specs/001-single-issue-pipeline/bounded-autonomy.md, README.md</files>
  <behavior>
    - A grant can cover ready/merge only after exact-head candidate validation and existing required-check, independent-review, technical-approval, and repository-policy gates succeed.
    - Any changed head, stale or failed evidence, changed pinned local policy/input, or repository-policy refusal blocks before the corresponding unsafe effect or leaves the action uncertain without replay.
    - Ready and merge authority is limited to the exact PR/head in the run; GitHub's normal protection checks remain authoritative and are never bypassed.
    - Offline tests retain the existing human receipt path for unscoped/supervised runs and prove the scoped grant is single-use.
  </behavior>
  <action>Use the existing exact-head and review evidence fixtures to add failing offline tests for head drift, missing/failed required checks or review/technical approval, changed pinned policy inputs, a policy refusal at the fake effect boundary, and preservation of the manual one-use receipt path. Add `merge` to the exact success grant sequence and `GRANTABLE`, while retaining it in `PROTECTED`. `ready` is not a separate operation in `STEPS`; it is the existing authorization flag paired with the `merge` operation and must not become an independent grant slot. Provide only `ready: true` plus `merge: true` for the grant-driven action. Before that operation, validate the unchanged candidate head/base/branch and cleanliness; retain the factory merge command's existing issue, required-check, review, technical-approval, retry-consistency, exact-head, and repository-policy enforcement, including its confirmation checks after ready/merge. Treat any inability to establish policy or remote outcome as a stop; never retry a started ready/merge effect or work around repository protections. Update `bounded-autonomy.md` and the scoped-pilot section in `README.md` to document exactly which grant-covered publish/retry/ready/merge operations run automatically, their guards, the retained manual receipt path, and the unchanged Gate B/live-validation boundary. Do not broaden other scopes or claim the offline fixture proves remote behavior.</action>
  <verify>
    <automated>PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_grant.py -v && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_evidence.py -v</automated>
    [VALIDATED: bash -n exit 0]
  </verify>
  <done>Only guarded exact-head ready/merge actions are grant-authorized; head, evidence, policy, and uncertainty regressions fail closed offline; manual one-use receipts remain supported; README and spec match implementation without authorizing live activity.</done>
</task>

</tasks>

<verification>
Run from the repository root and use only the offline suite:

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_grant.py -v` — [PASS: 14 tests]
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_integration.py -v` — [PASS: included in the full 265-test self-check]
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_validation_state.py -v` — [PASS: 9 tests]
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_evidence.py -v` — [PASS: 7 tests]
- `bash factory/checks.sh` — [PASS: 265 tests]

These are local tests only. Do not invoke the live validator, Copilot/model roles, GitHub or `gh`; do not read credentials or change external policy. Preserve the existing no-replay guarantees, and stop on mismatches, failed evidence, policy/input drift, uncertain remote results, or exhausted grant limits. No commit is part of this task.
</verification>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|---|---|
| Owner-only run grant → local runner | Grant-derived authority can trigger remote publication, retry, and PR state changes if validation is weakened. |
| Local runner → factory/GitHub operation | Candidate and review evidence can be stale or disagree with the remote PR/check/policy state. |
| Remote result → persisted run state | A timeout or interrupted confirmation may leave the effect outcome unknown; replay could duplicate or compound it. |

## STRIDE Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation Plan |
|---|---|---|---|---|---|
| T-Q-01 | Elevation of Privilege | `_nominated_grant.py` grant allowlist/capabilities | high | mitigate | Add only publish, retry, and ready/merge capabilities at their exact scenario/cursor slots; retain digest binding, `check_slot`, and operation-specific authorization checks. |
| T-Q-02 | Tampering | Candidate, issue, pinned inputs, or repository policy | high | mitigate | Revalidate candidate identity/head and pinned context immediately before effects; preserve existing issue, checks, review, technical-approval, and repository-policy validation; stop on drift. |
| T-Q-03 | Repudiation | `_nominated_runner.py` effect persistence | high | mitigate | Preserve intent persistence and confirmation ordering; an uncertain result blocks advancement and cannot be replayed. |
| T-Q-SC | Tampering | Package-manager installs | low | accept | No package install or dependency change is planned. |
</threat_model>

<success_criteria>
- Only the requested grant, runner, focused offline-test, bounded-autonomy specification, and directly dependent README files are changed during execution.
- The exact one-use grant covers publish, eligible retry, and exact-head ready/merge only after their existing safeguards pass.
- Mismatch, failed evidence, head/policy drift, uncertain effects, and exhausted limits stop safely without replay or bypass.
- Focused offline tests and `bash factory/checks.sh` pass without model calls, credentials, GitHub writes, live validation, or a commit.
- Gate B and any live action remain separately gated and unauthorized by this plan.
</success_criteria>

<output>
Future execution may write `.planning/quick/261222-rnu-expand-the-exact-run-authority-grant-to-/261222-rnu-SUMMARY.md`. Do not create a commit.
</output>
