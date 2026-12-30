# Phase 11: Single-Host Controller Safety and Operator Exits - Context

**Gathered:** 2026-12-30
**Status:** Ready for planning. No Gate A or Gate B is open.

<domain>
## Phase Boundary

Only one controller at a time acts on a target on this machine and account, for ordinary and nominated runs. An
interruption never leads to a blind replay, and the operator has a logged way to clear a pause or abandon a job.
Requirements: HOST-03, HOST-04, HOST-05, OPER-01, OPER-02. Open items: O-03, O-22. OPER-02 is not accepted until
Phase 12 shows its "nominate again" part. Durable nomination intake is not connected in this phase.

</domain>

<decisions>
## Implementation Decisions

The maintainer's answers in forms on 2026-12-30. They are receipts, not proof of identity, and they are not Gate A.

### The controller
- **D-01:** A controller is one orchestrator session holding a lasting claim in the account safety state. The
  session passes a token with every command. Elapsed time never releases or transfers the claim. Each command also
  runs under an exclusive per-command lock. — **Reversibility:** costly — the token becomes part of every
  state-changing command, the factory skill and test setup.
- **D-02:** A held claim is taken over only by a logged action the maintainer approves, stating that the old
  session is stopped. Nothing can check that statement. Takeover stays refused while another factory command holds
  the per-command lock.
- **D-03:** A session releases its claim by itself on a clean finish: no job holds a slot and nothing is
  unconfirmed. A crashed or closed session leaves the claim held, so the next one needs D-02.
- **D-04:** The claim records its checkout, and keeps it after a release. A session in another checkout cannot
  claim while that checkout has unfinished or unconfirmed jobs, including jobs waiting on a person. If the checkout
  is gone, the maintainer approves a logged override. Reason: job records live inside each checkout.

### Enforcement and target
- **D-05:** Every state-changing `job` command refuses a non-holder, and the factory skill requires that check
  before spawning any agent. **Limit:** in an ordinary run the agent spawn itself is not enforced by code, so
  "defers without launching a model" is shown by code only for factory commands and `dispatch`, and by instruction
  for ordinary agent spawns. This must be stated wherever HOST-03 is claimed. The claim must not sit behind
  `git_guard_active()`.
- **D-06:** One target repository per account. Ordinary and nominated runs in any other repository are refused.
  Switching target is an approved state reset, which refuses older `/factory run` comments. Jobs from the retired
  state can only be abandoned (Phase 10 D-05).

### Interrupted ordinary runs
- **D-07:** A shared or repository-safety pause stops every job, marked or not (follows from HOST-04).
- **D-08:** `job` records each of its own GitHub writes before sending it and confirms it by read-back after an
  interruption. It never just repeats one (follows from HOST-05).
- **D-09:** After an approved takeover, a job whose builder was running continues only if `build.md` says
  `STATUS: READY` and the remote branch and pull request match the local head. Otherwise it stays UNKNOWN and the
  way out is abandon. Other agents are meant to write only local files and may run again. **Limit:** their execute
  tools are not a sandbox.

### Existing tests
- **D-10:** Existing tests may gain setup-only steps that create safety state in a temporary HOME and take a
  session claim with its token. No assertion changes. A HOME that never had state must refuse ordinary runs.
- **D-11:** `test_retry_budget_is_unwired` in `tests/test_retry_budget.py` may be narrowed to allow exactly one
  consumer of `_retry_budget`, so a retry limit on confirmed pre-dispatch failures survives restart.
- **D-12:** No edit is needed to `test_checkpoint_inactive_for_legacy_job` (ordinary-run checks go in the `job`
  commands, not in the effect checkpoint) or to the takeover tests in `tests/test_recovery_gate.py`.
- No other existing test change is approved. The exact edits for D-10 and D-11 are shown at plan review, and
  nothing changes before Gate A.

### Operator exits
- **D-13:** Abandon frees the job's slot and its hold on the issue and retires its job and branch identities. It is
  refused while anything from that job still runs locally. It writes nothing to GitHub and reports the pull
  request, branch and labels left behind.
- **D-14:** After an ordinary job is abandoned, `job queue` shows the issue as skipped. A new job starts only after
  the maintainer approves it for that issue.
- **D-15:** An abandoned job no longer blocks clearing a pause. The clear is allowed once every other job the pause
  names is confirmed. The abandoned job's effect stays recorded as UNKNOWN and could still land late (P-03).

### Carried forward, not re-asked
- Concurrency is bounded and defaults to one (`factory/config.json`).
- Nothing takes over automatically or because time passed (Phase 4 D-07, DR-11).
- Takeover may be enabled only through `RecoveryGate.take_over_or_release`; O-05 closed for that entry only.
- Effects inside an agent role are checked before and after the launch and otherwise stay UNKNOWN (P-04).
- Operator actions are approved in a form and run for the maintainer with a logged approval file, as for state
  reset. The maintainer does not want to run commands.
- A clear covers the barrier too: pending report files and a mode 0 claim directory (`10-02-SUMMARY.md`).
- A clear never repairs or recreates safety state. Lost or unreadable state is recovered only by the approved reset
  (HOST-06, Phase 10 D-05).

### Added 2026-12-30 after research (answered in a form)
Research found two existing tests that D-10 to D-12 did not cover (`11-RESEARCH.md`, C1 and C2). The maintainer
approved both assertion changes ("both"). This supersedes "No other existing test change is approved" for these
two only. The exact edits are shown at plan review; nothing changes before Gate A.
- **D-16:** `test_takeover_has_no_caller_on_the_live_path` in `tests/test_safety_defects.py` may be narrowed to
  allow exactly one caller of `take_over_or_release`.
- **D-17:** `test_a_run_without_a_nomination_needs_no_state` in `tests/test_safety_state.py` may change to expect a
  refusal.

### the agent's Discretion
- File, record and command names; how the token is passed; how the flock-based Phase 8 claim serves a session made
  of short-lived commands.
- The retry and recovery-attempt limit numbers.
- Adding an entry to `_retry_budget` for ordinary jobs, with its existing behaviour unchanged (no existing test
  forbids it).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope and requirements
- `.planning/ROADMAP.md` — Phase 11 goal, success criteria, notes and the existing-test conflicts
- `.planning/REQUIREMENTS.md` — HOST-03 to HOST-06, OPER-01, OPER-02 and the v0.4 accepted points

### Phase 10 handoff and open items
- `.planning/phases/10-durable-safety-state-and-known-defects/10-02-SUMMARY.md` — "Phase 11 handoff" and "Limits"
- `.planning/phases/10-durable-safety-state-and-known-defects/10-CONTEXT.md` — state location and reset decisions
- `.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md` — O-03, O-11, O-13, O-16, O-22, the
  "Phase 10 status" and "Phase 10 corrections" sections

### Earlier design
- `.planning/phases/07-design-readiness/07-DECISIONS.md` — DR-05, DR-07, DR-08, DR-10, DR-11, DR-12, P-03 to P-05

### Rules
- `.github/instructions/factory-python.instructions.md`
- `.github/instructions/planning.instructions.md`
- `.github/skills/factory/SKILL.md` — the orchestrator's run, resume and safety-state instructions

</canonical_refs>

<code_context>
## Existing Code Insights

Read on 2026-12-30 at `11525ae`; no test was run.

### Reusable Assets
- `factory/bin/_controller_claim.py`: claim record, shared pause, barrier, `report_failure`, `may_progress`.
- `factory/bin/_recovery_gate.py`: `take_over_or_release`; `_clearable` clears only a pause naming exactly one job
  and no state-integrity kind (O-03).
- `factory/bin/_retry_budget.py`: unwired retry limit.
- `factory/bin/_safety_state.py`: `require_state`, `state_directory`, the approval-file pattern.

### Established Patterns
- Fixed refusal categories, injected clock, fail closed.
- `tests/test_nomination_imports.py` lets only `job` and `_nominated_runner` import Phase 8 modules from outside;
  Phase 8 modules may import lower-ranked ones.

### Constraints found in the code
- The claim is a flock held by one process, and `acquire` treats any earlier epoch as a transfer that needs an
  authorizer. Each factory command is a new process.
- `may_progress` returns True for unmarked jobs, and `report_failure` pauses only nomination-bound jobs. D-07
  needs its own check for ordinary jobs.
- `unconfirmed_operation` in `factory/bin/job` returns None for jobs that are not nominated.
- `job advance` posts issue comments before it saves, and `cmd_merge` pushes, marks ready and merges with no
  persisted intent (D-08).
- `cmd_queue` lists any stage it does not name as `resume`, so an abandoned stage needs its own handling (D-14).
- `cmd_create` refuses an issue that already has an ordinary job.

### Integration Points
- Ordinary push and draft pull request happen in the builder role (`.github/agents/factory-builder.agent.md`).
  Other roles are spawned by the orchestrator, not by a factory command.
- Call `require_state` before building any Phase 8 module; their constructors create missing directories. Create
  the claim record and store header by an explicit logged action, and build the store with `genesis_check`.
- Safety state holds one `repository_id` and `repository` (D-06).

</code_context>

<specifics>
## Specific Ideas

The maintainer approves or rejects in forms.

`state-setup` has not been run against the real HOME. Once this phase ships, every run needs it. It still needs its
own approval.

</specifics>

<deferred>
## Deferred Ideas

- Several target repositories per account.
- Launching every role through `factory/bin/dispatch` so code enforces ordinary agent launches.
- Closing the pull request and removing labels as part of abandon.

</deferred>

---

*Phase: 11-Single-Host Controller Safety and Operator Exits*
*Context gathered: 2026-12-30*
