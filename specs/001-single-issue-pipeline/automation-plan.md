# Spec Kit Plan: Nominated Real-Code Validation

**Status:** Offline implementation verified with mocks. This document does not
authorize model calls, sandbox setup, GitHub writes, commits, or merges.

## Problem and evidence

The supervised sandbox proof established that a nominated issue can produce a
real source-and-test change, a failing required check, and a fresh retry that
passes review and merges. It did not establish that one validation entry point
can orchestrate that real-code path or resume safely across approvals.

The current `tests/live_validation.py` entry point instead calls the synthetic
`_proof.py` and `_proof_cli.py` adapters. Those adapters:

- ask the builder for plain-text content, then generate and publish a synthetic
  fixture, rather than exercising the nominated builder's worktree;
- use a separate `single-issue` job format, hard-coded `gpt-6.2-sol`, sandbox,
  bootstrap commit and branch-protection assumptions;
- do not drive nominated intake, `dispatch`, runner-owned check evidence,
  candidate creation, publication, technical approval, or nominated merge;
- record dashboard-readable files but do not themselves verify the rendered
  dashboard for either outcome.

The nominated path uses `factory/bin/job`, `factory/bin/dispatch`,
`factory/bin/gate`, and distinct, operator-authorized actions. Both observed
builders were BLOCKED because test execution was denied; separately authorized
runner checks were needed. The first PR remains open with a failed required
check; the retry merged and closed the issue. The sandbox base has moved since
the synthetic adapter's pinned bootstrap; do not assume the existing issue or
fixture can be reused.

## Goal and boundaries

Provide a resumable **real-code validation mode** that drives the existing
nominated factory path, demonstrates one intentional failing required-check
attempt and one fresh success retry, and produces evidence of actual outcomes.
Preserve the synthetic validation mode and its existing contract.

Automation may continue only within a specific authorization actually given by
the operator. It must pause at missing approvals, not obtain or invent them.
In particular, runner-check attestation, candidate creation, marker injection,
publication, retry, and exact-head merge remain distinct decisions. A technical
approver's verdict is not operator authorization. Do not weaken GitHub
protections or replace the normal gate and independent review.

This plan does not choose automatic merge for future production runs or change
the nominated path's current explicit merge authority. The earlier AC-08
automatic-merge goal and RC-05 explicit-authorization requirement are different
contracts; any change to that policy requires a separate operator decision.
The existing Copilot account may be used for separate reviewer invocations; no
additional reviewer account or Azure service is required. App-native execution,
queue processing, multi-controller coordination and model benchmarking are
outside this plan.

## Proposed implementation

1. **Entry point and baseline.** Add an explicitly selected nominated-code mode
   to `tests/live_validation.py`, or a clearly separate entry point if needed
   to preserve its existing synthetic CLI. Validate one configured disposable
   GitHub-backed checkout, repository, operator, open issue, current base,
   required check/app and explicit model. Capture a fresh baseline rather than
   reusing the synthetic bootstrap. Model preflight and reported identity must
   be scoped to the actual execution context; no silent model substitution.
   The existing `gpt-6-luna` development selection is a candidate, not an
   entitlement or cost guarantee.
2. **Use the real factory.** Drive the supported nominated `job`, `dispatch`
   and `gate` interfaces instead of fabricating builder output, directly
   editing `job.json`, or creating another implementation of their guards.
   Persist a small validation-run manifest linking each scenario to its actual
   job and evidence. Keep that manifest separate from factory-owned job state
   and preserve the existing synthetic records.
3. **Explicit, resumable decisions.** Before each consequential operation,
   return a structured pending action with repository, issue, job, scenario,
   role or operation, relevant branch/head/input fingerprints, and the precise
   authority needed. Resume only from matching operator-provided authorization;
   never treat a prior plan, approval, role decision, or partial run as approval
   for another action. Recheck all applicable inputs at use time. Retain the
   currently required individual decisions, including each model invocation
   and permission flag, runner-check blocker attestation and exact inputs,
   local candidate, marker, publication, explicit retry, and ready/merge.
   The Copilot App can present pending actions through its supported user
   interaction; a CLI-only invocation must also expose a clear resumable
   machine-readable result without assuming App APIs exist.
   The opt-in [bounded-autonomy amendment](bounded-autonomy.md) is the only
   exception; it leaves this contract in force for supervised runs.
4. **Failure and retry evidence.** With separate authorizations, inject the
   existing sandbox-only marker after a valid build, refresh runner-check
   evidence if needed, create and publish the candidate, and verify a failed
   required GitHub check for that exact head. Record that PR as open and
   unmerged. Only an explicitly authorized retry of the still-eligible issue
   may create a fresh job, branch, candidate, and PR. Do not alter check logic
   or re-use the first attempt's verdict.
5. **Success evidence.** Require the retry's committed-head local check,
   matching GitHub required check, distinct reviewer invocation and current
   technical decision; preserve the BLOCKED builder report and include the
   runner/committed-gate evidence when applicable. After a separately
   authorized ready/merge for the exact head, confirm GitHub's merge and
   recheck the first PR remains unmerged. Changed head, base, check identity,
   inputs, or review/approval evidence must stop or invalidate the relevant
   result rather than advance.
6. **Results, dashboard and recovery.** Keep scenario verdicts
   `PASS`/`FAIL`/`SKIP`/`UNKNOWN` distinct from a non-final `PAUSED` operation
   status. PASS requires all scenario-specific evidence, not merely a parked
   job or initiated merge. Capture exact PR/head identities, blocker, usage
   availability and invocation counts. Verify the dashboard actually renders
   both scenarios' links and correct local/remote check and merge states through
   a supported browser when available; otherwise report that criterion UNKNOWN.
   Label credits as CLI-reported, preserve partial/missing prior usage, and do
   not present an advisory or soft cap as a spend guarantee. On interruption
   or uncertain GitHub mutation, inspect persisted and remote evidence and
   stop for a bounded recovery decision; never blindly repeat a model call,
   candidate, publication, readiness change, or merge.

## Acceptance criteria

| ID | Observable requirement |
|---|---|
| AV-01 | Selecting real-code mode runs the nominated factory interfaces; the synthetic mode remains separately selectable and unchanged. |
| AV-02 | Missing, closed, wrong-repository, stale-base, unavailable-model or unauthorized inputs stop before the relevant side effect; no alternate issue or model is selected. |
| AV-03 | Every operator decision produces a durable, attempt-specific pending action. Wrong, stale, reused where one-use is required, or absent authorization cannot trigger its operation; a restart preserves the pause. |
| AV-04 | BLOCKED builder evidence is never rewritten as READY. Runner checks require the explicit checks-only attestation and matching inputs, and any injected marker invalidates prior evidence. |
| AV-05 | Failure PASS requires the intended required check to fail on the first exact PR head, with that PR open and unmerged; missing, pending or unrelated checks do not qualify. |
| AV-06 | Success PASS requires a separately approved fresh retry, passing exact-head checks, distinct review, technical decision, separately authorized confirmed merge, and a still-unmerged first PR. |
| AV-07 | The rendered dashboard reports the correct outcomes and evidence for each attempt, or dashboard verification is explicitly UNKNOWN; persisted JSON alone is not claimed as rendered proof. |
| AV-08 | Interrupted or uncertain actions cannot be automatically replayed. Usage distinguishes complete, partial and unavailable; actual invocation starts, including failed starts, are counted without double-counting. |
| AV-09 | Offline tests use temporary local fixtures and mocks; no model, GitHub mutation, live target check or merge is invoked during offline verification. |

## Spec Kit tasks and dependencies

| Task | Depends on | Work and verification |
|---|---|---|
| AV-T01 | — | Specify the entry point, scenario/operation state, authorization inputs, pending-action/result schemas, and source-of-truth ownership. Resolve the real-code/synthetic CLI boundary without changing existing behavior. |
| AV-T02 | AV-T01 | Implement the nominated-path adapter and resumable manifest, calling existing guarded interfaces. Test eligibility, model/account preflight, restart and no implicit replay. |
| AV-T03 | AV-T02 | Implement approval pauses and matching input validation for each authorized operation; test missing, stale, wrong-attempt, interrupted and already-used decisions, including the BLOCKED runner-check path. |
| AV-T04 | AV-T02, AV-T03 | Implement failing-check and fresh-retry verification using actual job/check evidence; test head/base drift, wrong check/app, missing results, and isolation of the first PR. |
| AV-T05 | AV-T04 | Implement success/merge confirmation and usage reporting; test independent review, technical approval, explicit merge authority, uncertain mutation, and partial usage. |
| AV-T06 | AV-T04, AV-T05 | Add dashboard outcome verification with honest UNKNOWN when unavailable, and focused regression tests; preserve existing synthetic tests. |
| AV-T07 | AV-T06 | Run focused offline tests and `bash factory/checks.sh`; update operator documentation and present a specific live-readiness proposal. Do not execute live proof. |
| AV-T08 | AV-T07 and separate live authorizations | Only after a new target/issue/fixture and each applicable action are approved, execute and independently verify both real-code scenarios; record actual results without altering old proof evidence. |

## AV-T01: Proposed execution contract

- Keep `tests/live_validation.py` and its synthetic arguments unchanged. Add
  a separate nominated-validation entry point, with its own local run record
  outside `factory/jobs/`; the record links to, but does not replace, each
  factory-owned `job.json`.
- A run identifies the configured checkout, repository, operator, issue,
  model, base and required check. It contains two scenario records and at most
  one pending action. Each pending action has an unpredictable unique ID, a
  fixed operation name, exact contextual fields and a digest of those fields.
- A response is a JSON object with `approved: true`, that action ID and digest,
  plus the operation-specific authorization fields already required by the
  factory command. A response for another action, attempt, model, worktree,
  branch, input snapshot, candidate or head is rejected. The App orchestrator
  may write the response only after the user approves its displayed details.
  The local file is an operator authorization record, not cryptographic proof
  of the operator's identity.
- Record an action as started before invoking the underlying command, and
  record its confirmed result before creating the next pending action.
  A restart with an unfinished action stops for inspection; it does not rerun
  it. A completed or superseded action ID cannot be reused.
- The result envelope contains the run ID, operation status, pending action,
  first/retry job IDs, scenario verdicts, dashboard verdict, blocker and usage
  status. `PAUSED` is an operation status, not a successful scenario verdict.
  Dashboard evidence is `UNKNOWN` unless a supported browser actually checks
  it; it cannot be inferred from `job.json`.

## Decisions and risks for implementation review

- Confirm the exact CLI surface in AV-T01; choose the smallest compatible
  interface, not a second orchestration engine with duplicated guard logic.
- Existing model authorization supports write flags but is not itself a
  one-use, role-specific invocation ledger. AV-T03 must enforce the approved
  pending invocation at the orchestration boundary without implying the CLI
  provides OS-level isolation.
- Check fingerprints do not cover external dependencies or guarantee the
  absence of transient concurrent changes. Keep this limitation visible.
- A first-attempt failure marker is sandbox-specific. Do not generalize it to
  arbitrary repositories or silently reset the current sandbox.
- CLI check/permission behavior, hooks, live model usage and current GitHub
  policy can change. Offline mocks are not evidence of live behavior.

## Nominated validation operator interface

The separate entry point is `tests/nominated_validation.py`; the original
`tests/live_validation.py` synthetic interface is unchanged. Choose a fresh,
eligible sandbox issue and an existing directory outside its checkout for the
state file. Initialization and preparation are local; they do not call a model
or contact GitHub:

```sh
python3 tests/nominated_validation.py init --state /path/outside/checkout/run.json \
  --checkout /path/to/sandbox --repository jasonpanggit/software-factory-v2-sandbox \
  --operator OPERATOR --issue ISSUE_NUMBER
python3 tests/nominated_validation.py prepare --state /path/outside/checkout/run.json
python3 tests/nominated_validation.py status --state /path/outside/checkout/run.json
```

`prepare` returns one action with a unique ID, digest, evidence, and
`approval_fields`. After the operator explicitly approves those exact details,
the orchestrator creates a local JSON response with `approved: true`,
`action_id`, `digest`, and each listed operation-specific boolean set to true.
The response and run record must be owner-only regular files. It then runs
`resume --state PATH --approval RESPONSE_PATH` once. The response
is an operator record, not cryptographic proof of identity. Never manufacture
the approval from a plan, technical verdict, or previous response. Model
invocations and their role-specific write permissions, BLOCKED-builder
checks-only attestation, candidate, marker, publication, retry, and exact-head
ready/merge are separately scoped decisions.

The operator selected reuse of the existing GitHub CLI sign-in for the
account-bound Copilot context; this does not create an account. Only during an
approved action, the controller obtains the existing `gh` credential in
memory, checks its account and the normal `gh` account, and passes it to
Copilot for role invocations. It is not written to the run record or passed
in command-line arguments. Nominated dispatch excludes token environment
variables from shell and MCP environments. This does not provide OS isolation;
if the credential, provider configuration, account, model, or target cannot be
verified, the action stops. The preflight uses a prompt-free model catalog,
checks the selected account and configured model, and rechecks the issue,
base, required check and administrator enforcement before applicable actions.
It does not prove a future invocation will use that model; dispatch checks the
model reported by each invocation.

Each action is recorded as started before its command runs. A started or
uncertain action is never automatically replayed: inspect local state and
remote evidence, then obtain a separate recovery decision. The controller does
not reset a sandbox, bypass protections, or authorize publication or merging.
The first PR must remain open and failing at its original head; the retry must
be fresh and merge only after its exact-head checks, independent review,
technical decision, and separate operator authorization. Scenario status
`PAUSED` is not a verdict. The CLI has no integrated browser verification, so
the dashboard criterion remains `UNKNOWN`; JSON alone is not rendered proof.
Usage is CLI-reported, can be partial or unavailable, and is not an invoice.

The entry point has only offline mocked integration evidence so far. Copying
the updated factory scripts into a sandbox, model calls, checks against that
sandbox, GitHub writes and merges all require their own applicable approvals.

## Retired jobs and local capacity

A reviewed deployment can pin a checkout, job ID, issue number, and run ID in
`factory/bin/_validation_state.py`. A four-field pin holds capacity and refuses
if the matching active record is missing or changed. A pin with an explicit
fifth field of `"retired"` no longer holds capacity for an archived job.
The job, issue, and run still cannot be resumed or reused, and the job's
numeric prefix stays reserved even with a different slug. If an active
numbered entry uses that prefix, enumeration refuses rather than hiding it.
Pending or inconsistent intake evidence still holds capacity or refuses
admission according to the existing intake rules.

Retirement is a separate operator-approved runner change, not an outcome.
First establish that outstanding actions cannot affect the next run, qualify
the active store, and preserve all other installed pins. If exclusion cannot
be established, keep dispatch paused. Archiving or retiring a job does not
confirm its verdict, usage, or external effects: unknown results stay
`UNKNOWN`. Retirement does not authorize replay, installation, or Gate B.

An admitted (maintainer-accepted intake) job also leaves a published intake record,
`.intake-intent-<action>.json`, in `factory/jobs/`. Archive that record together with the
job folder. If it stays behind, every later creation is refused with "published intake job
is missing; resolve before admitting another job". Then retire the job's number, issue and
run in the pin so the number is skipped. The pins live in the runner checkout's
`_validation_state.py`. Launch parity requires the controller files in the invoking tree and
in the runner checkout to match byte for byte, so when the checkout's copy carries a
deployment-specific pin, run the controller from the checkout's own
`tests/nominated_validation.py`; running it from another tree refuses at the parity check.

To propose an exact job ID offline, take one greater than the maximum of
the numbered entries in the qualified store snapshot and the retired numbers
for that checkout (maximum zero if both are empty), then use the existing
numeric formatting and title slug. A snapshot does not reserve a slot.
Creation recomputes the identity under the creation lock and refuses if it
differs from the reviewed target.

## Supervised ordinary acceptance mode

`tests/nominated_validation.py init --mode ordinary` selects one ordinary
nominated attempt, distinct from the existing failure/retry pilot. Supply the
same checkout, repository, operator, issue and outside-checkout state arguments,
plus `--grant` and `--gate-b` naming private owner-only files. The grant binds
`mode: ordinary`, one explicit canonical `source_paths` list, the exact checkout,
issue snapshot, base SHA, model/check policy, trusted input fingerprints, the
fixed ordinary sequence and five role slots, a finite CLI-reported usage
threshold, bounded `poll` settings, and a separate `read_only_decision`. The
Gate B receipt matches that scope and digest and authorizes entry only. The
default ordinary mode still refuses configured Copilot hooks. A separate
one-run local-risk mode uses grant field `hook_mode: "local-risk"` and
`--local-risk` naming the operator's separate private risk receipt; it does
not disable hooks or managed policy. Active Git hooks or a filesystem monitor
remain prohibited. This local-risk implementation is limited to sandbox
issue 30 and its two approved fixture paths, at most 70 billion nanocredits,
and one exact configured model across roles.

The risk receipt binds the completed grant's SHA-256, run ID, operator,
checkout, issue, ordered source paths and the six launch classes: preflight,
intake, spec-writer, builder, reviewer-code and approver. Its explicit accepted
effects cover credential access, command execution, data writes or
transmission, role and reviewer influence, and uncontained effects. The grant
does not reference this receipt. The Gate B receipt for local-risk includes
`conditional_preflight_only: true`: this conditions entry before preflight
confirmation, rather than authorizing a separate action or replacing the
subsequent action-specific decisions.

Local-risk acceptance means that existing Copilot hooks may access publishing
credentials, write or transmit data outside the candidate's two-file scope,
and influence model and reviewer context. Observed file pins detect some
drift but do not prove the complete hook set or contain its effects. A
reviewer is separately invoked, but the result is not proven uninfluenced by
hook context. Gate A for this implementation is not acceptance of these
risks, and an earlier read-only decision or Gate B does not accept them.

## One-run accepted hooks for maintainer intake

Maintainer-accepted intake (grant revision 3) can also run with configured Copilot hooks
through grant field `hook_mode: "accepted-hooks"`. This is separate from the `local-risk`
mode above, which is unchanged and still limited to issue 30.

- **Scope.** It is valid only on revision-3 maintainer-intake grants, and the run's issue must
  equal `ACCEPTED_HOOK_ISSUE` in `factory/bin/_nominated_grant.py` (currently 31). Retargeting it
  is a reviewed code change with tests. The older ordinary mode and the pilot refuse it.
- **Receipt.** `init` takes the operator's private receipt as `--hook-acceptance` (an alias of
  `--local-risk`). It must be exactly: `approved` (JSON `true`), `hook_mode`, `run_id`,
  `grant_sha256`, `operator`, `checkout`, `issue`, `source_paths`, `launches` (spec-writer,
  builder, reviewer-code, approver) and `accepted_effects` (the same five effects as
  `local-risk`). It must be owner-only, outside the checkout, distinct from the state, grant and
  Gate B files, and free of duplicate JSON keys.
- **Launches.** There is no ACP preflight and no model intake. The first role launch carries its
  own model availability probe, so an unavailable model stops after the session has started.
  The controller rechecks the grant and receipt before each protected action and after each
  role launch, pins the observed hook manifests and the Copilot CLI, and keeps the Git-hook and
  filesystem-monitor ban. Hook effects remain uncontained.
- **Disclosure.** The dashboard, report and operator summary show the same hook-risk notice as
  `local-risk`.
- **Grant details.** The usage threshold must be a finite positive integer of at most 2^53−1
  nano-credits; the controller refuses a grant without one, so the maximum is how to express no
  practical limit. The grant's model binding must equal what `create` derives from the
  checkout configuration (the scalar `single_issue_model` unless `nominated_models` is
  configured); a mismatch refuses with "run identity does not match the sandbox grant".
- **Spent runs.** The run id comes from the grant, and Gate B and the receipt are bound to its
  digest. A run whose action was recorded uncertain is never retried: draft a fresh grant with a
  new run id and obtain fresh receipts for identical terms.

The local-risk ACP preflight requires its own one-use, action-bound approval:
session startup can execute hooks even with no model prompt. A specifically
approved conditional Gate B may present this preflight while model
entitlement remains unknown; no job or role can follow unless the exact
account and model are confirmed. If any other readiness item is unresolved,
conditional entry is unavailable. An uncertain startup is not replayed.
The controller rechecks observed provider inputs and the Git-hook and
filesystem-monitor guard before protected or controller Git actions,
including after hook-capable launches. Once a worktree exists, post-launch
checks inspect its expected branch, HEAD and tracked/untracked candidate
paths: at most the allowed paths before candidate creation and the exact
committed candidate afterward. Before creation, no candidate worktree is
reported as inspected. These checks do not prevent, undo or attribute
external effects, or cover ignored files and arbitrary paths elsewhere.

For ordinary scope `drive` presents the next pending action and executes only
fixed local bookkeeping or expressly authorized reads on its own. A protected
slot needs `resume` with one exact private operator receipt: `approved`,
`action_id`, `digest`, and a `decisions` object whose keys are the envelope's
`decision_fields` and whose values are distinct, current decision references.
These are receipts of actual operator decisions, not proof of identity.
`create_job`, `prepare_worktree`, each `model_calls` and matching role-write
decision, and `candidate` remain distinct. The `runner_checks` and
`blocked_checks_only` decisions apply only to a BLOCKED checks-only handoff
bound to the full runner inputs. The separate `committed_gate` decision covers
the clean committed head and pinned check entrypoint before publication.

The `publish` decision covers the normal publication path; the separate
`target_check` decision covers its normal required-check trigger, a bounded
same-head PENDING wait, the normal review transition's one revalidation, and
the review-to-approval, pre-merge and final readbacks. No explicit Actions dispatch or
second evidence-read sequence is used. A terminal failure, drift, expiry or
indeterminate read stops the route. `ready_merge` is a new decision for the
exact PR/head after independent review and technical approval; no prior
decision may stand in for it.

One journal and one rendered checkpoint provide the ordinary result. The
controller uses the nominated job's canonical `issue_url`, checkout origin
and bound issue, not a `job.repository` field. A remote check can be known
PASS while the overall verdict is UNKNOWN because the rendered dashboard
cannot be confirmed. Uncertain publication or merge must not be replayed;
there is no marker, retry, rebuild or interrupted-merge recovery in ordinary
mode. Usage is measured between launches, not a hard cap. This contract does
not establish live readiness or authorize a run.
