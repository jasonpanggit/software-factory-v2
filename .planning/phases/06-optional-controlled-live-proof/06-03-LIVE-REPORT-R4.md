# Phase 06-03 live report R4: PASS for sandbox issue #31 (operator-nominated, same-Mac runner)

Recorded 2026-12-28. Sanitized: no credentials, receipts, raw logs or hook contents.
This report records evidence only. Phase 06 verification was re-run on 2026-12-28 and is
`passed` (5/5, truth 3 qualified) in `06-VERIFICATION.md`, with the caveats stated there.

## Result

One ordinary, operator-nominated attempt for
`jasonpanggit/software-factory-v2-sandbox` issue #31 ("Add an integer square helper")
completed through the existing same-Mac v1 runner with the operator's existing Copilot
login and hooks intact. The controller reported `COMPLETE`, ordinary `PASS`, dashboard
`PASS`, overall `PASS`.

Independently read back from GitHub after the merge:

- PR #32 merged by `jasonpanggit`; merge commit `c2a096581249…`; `main` points at it.
- Issue #31 closed as completed.
- The PR changed exactly `fixture/arithmetic.py` and `fixture/test_arithmetic.py` (+12/−0).
- `factory-required-check` (Actions app 15368) concluded `success` on the PR head
  `fcd44142908a7ec6fffa248ee380b40cd0a56625`.
- GitHub shows no PR reviews and no PR or issue comments; the role review exists only in
  the local job artifacts below.

Recorded in the local job artifacts and run record (not read back from GitHub):

- The local committed gate recorded exit 0 and 18 passing tests for the same commit.
- The code reviewer returned `VERDICT: PASS` and the approver `APPROVE`, both bound to
  that commit.
- The controller's final dashboard checkpoint recorded `PASS` with a screenshot; its run
  record carries the same job, head, base, PR, merge commit, remote-check `PASS` and issue
  state `CLOSED`.

Usage: four model invocations (`gpt-6.2-sol`), about 32.9 credits (CLI-reported
nano-credits, not an invoice).

## Attempts

| Attempt | Run | Outcome |
| --- | --- | --- |
| Issue #17 | `d2283fc3a4e74a59be395a9ad4a03260` | Stopped after the spec-writer, with the operator's approval, because the spec correctly stated that `absolute_difference` and its tests were already on `main`, so no change was possible. No candidate, no publication, no merge. Job 004 was archived to private escrow and retired. |
| Issue #31, first run | `7a4db9fd3c7d40e8801b84b42365671c` | The create action was refused and recorded uncertain. Cause: job 004's intake record was left in the active job store after its folder was archived. Afterwards no job, intake record, staging entry or worktree existed for #31. The run was not retried; a fresh run replaced it. |
| Issue #31, final run | `5808dcb537e5440fa0d9e8dc90db8990` | Every action confirmed through `verify-ordinary`. This is the PASS above. |

Gate B and the hook-risk acceptance were issued per run, each bound to the exact grant
digest and approved by the operator in a separate decision. The final grant digest begins
`fdaca5542d02`. Each protected action (create, worktree, each role launch, runner check,
candidate, committed gate, publish with target check, merge) received its own operator
decision. Nothing was retried automatically.

## What changed to make this possible

- The runner checkout's 24 controller, entry-point and dashboard files were reconciled to
  the reviewed workspace, with backups. Its launch parity check accepts the set.
- A one-run `accepted-hooks` mode for maintainer-accepted intake was added (offline,
  independently reviewed, 661 offline tests passing). It is bound in code to issue #31, requires
  an owner-private operator receipt, pins the observed hook manifests and keeps the Git-hook
  and filesystem-monitor ban. The legacy `local-risk` exception for issue #30 is unchanged.
- A deployment variant of `_validation_state.py` in the runner checkout retires jobs 003
  (issue #30) and 004 (issue #17): their numbers, issues and runs are denied and reserved,
  and neither holds capacity. Their evidence is preserved in escrow.

## Root cause of the original job 003 stall

Strongly supported but not directly observed (the child process's error output was not
saved): the runner checkout lacked `tests/nominated_validation.py` and `factory/dashboard.html`
and carried a different `_nominated_runner.py` than the controller that presented the action,
so the child's pre-launch context check could not match. The checkout predated the
pre-launch parity guard, so the refusal was recorded as uncertain instead of a clean
pre-dispatch refusal. Job 003's own outcome, usage and any external effects remain
`UNKNOWN`.

## Readiness inputs for the final run

The controller's first action, `preflight`, was `confirmed` before anything was created. It
re-read the issue, branch protection and base from GitHub and required the account to match
the operator. The table separates what was checked before the run from what only the run
itself evidences.

| Input | Evidence | When |
| --- | --- | --- |
| Target and issue eligibility | Issue #31 open, not a pull request, title and body present; its digest (`ab5fa9783f82…`) is pinned in the grant and recorded in the confirmed preflight. | Before the run |
| Operator identity | The grant operator is `jasonpanggit`. Every controller action except the admitted `route` bookkeeping step requires the effective GitHub account and the CLI execution account to both equal it, and the confirmed preflight performed that check. Provider pins are rechecked at each launch boundary. | Before the run, and per action |
| Repository permission | `push` was true for this account on the sandbox repository in the #17 readiness read (same account and repository, earlier the same day); `push` and `admin` were observed true after the run. The push, PR creation and merge by that account then succeeded. | Earlier read, after-run read, and the actions themselves |
| Base | `main` at `aafe3acf979a…`; the runner's locally tracked `main` equals the remote `main`, and the preflight requires that equality. | Before the run |
| Repository policy | Required check `factory-required-check` (Actions app 15368) with administrator enforcement on, read at readiness and again by the preflight; merge method `merge` with `--match-head-commit` and no administrator bypass. | Before the run, and at merge |
| Model | `gpt-6.2-sol` bound in the run. Its availability on this account is evidenced by all four role launches (spec-writer, builder, reviewer-code, approver) confirming with that model; no separate pre-run entitlement probe was made. | In-run |
| Usage | Grant bound is the controller maximum (9007199254740991 nano-credits, effectively no limit, at the operator's direction); measured usage was about 32.9 credits over four invocations. | Grant, then in-run |
| Hooks and provider | Two hook manifests and the Copilot CLI (`cb3ed7c16873…`) pinned by hash in the grant and unchanged since the earlier snapshot; no active Git hooks or filesystem monitor. Plugin hooks and the scripts the manifests invoke are not pinned. | Before the run, rechecked on every launch |
| Controller inputs | The 24-file runner set, dashboard asset and entry point are pinned in the grant; the launch parity check accepted the checkout. | Before the run |
| Bounds | Four role slots, check polling at most 30 reads over 300 seconds at 10-second intervals. | Grant |

## Self-check of the private records (not independent)

On 2026-12-28 the operator's agent ran a mechanical consistency check over the private run
records for the final run. It reads only decision references and digests, no credentials.
All 13 checks agreed:

- The grant digest equals the Gate B receipt, the hook-acceptance receipt and the run
  binding, and the run id, operator, issue 31 and checkout are identical across them.
- The hook-acceptance receipt binds the four admitted roles and the accepted-effects list.
- Receipts and approvals are owner-only regular files outside the checkout.
- All 11 protected actions in the history (create, advance-spec, spec-writer, builder,
  runner-before, candidate, committed-gate, publish, reviewer-code, approver, merge) each have
  exactly one matching approval (action id, digest and decision keys); all decision
  references are distinct and equal the recorded history; all 18 actions are `confirmed`.
- The run evidence head equals the reviewed candidate head; the final dashboard checkpoint
  belongs to this run and is `PASS`; its snapshot names job 005, not 003 or 004, and the
  head appears in the dashboard evidence.

This was run by the same agent that wrote those files, so it is a consistency check and not
independent corroboration. The verification item remains open for operator or independent
review.

## Limits of this evidence

- Hook effects are uncontained. Credentials and data may have been accessed or
  transmitted and commands may have run; separate review is not proven uninfluenced by
  hooks. Pins detect some drift and do not contain effects. Plugin hooks and the scripts
  the pinned manifests invoke are not pinned.
- The reviewer reported that it relied on the supplied diff and gate evidence because its own
  command execution was denied.
- This is one operator-nominated issue on one Mac. It does not establish hosted parity,
  multi-host recovery, automated intake (INTAKE-01), or external-effect fencing (HOST-02).
  HOST-01 and HOST-02 remain unaccepted.
- Closure of the original R3 run's possible effects was not established; its outcome stays
  `UNKNOWN`.
