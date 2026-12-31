---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 08
subsystem: infra
tags: [python-stdlib, controller-session, enforcement, write-intent, state-reset, factory-skill, tdd]

requires:
  - phase: 11-01
    provides: session claim, command lock, `controller_command` and the runner lease
  - phase: 11-02
    provides: session commands in `job`
  - phase: 11-03
    provides: abandon, allow-new, clear-pause, `require_intact`, `carry_retired`
  - phase: 11-04
    provides: "`write_once`, `cmd_reconcile`, the takeover builder check"
  - phase: 11-05
    provides: the session for factory children and not for role processes
  - phase: 11-07
    provides: the D-10 setup steps in existing tests
provides:
  - "the controller check on `job`, `gate`, `dispatch`, `drive`, `execute`, admission recovery and cancellation"
  - "`advance` and `job merge` send every GitHub write through `write_once`"
  - session, reconcile and operator-exit commands in `job main()`
  - state reset that counts lost session or retired state as unhealthy and carries retired records over
  - factory skill instructions for the session, approvals and ways out
affects: [11-09, phase-12]

actuals:
  tokens: 29190
  tasks: 3
  commits: 6
commits: 6
plan_head_before: 2c30e7ff279efd8598937fc8467799eda6939cd2
plan_head_after: 4e05f217fbd2e3a9363ff9bd1ee58227441769cc

tech-stack:
  added: []
  patterns:
    - "Each boundary enters the controller command with a function-local import, after its existing refusals"
    - "The runner holds a lease for the whole drive or execute and checks again before each transition"

key-files:
  created:
    - .planning/phases/11-single-host-controller-safety-and-operator-exits/11-08-SUMMARY.md
  modified:
    - factory/bin/job
    - factory/bin/gate
    - factory/bin/dispatch
    - factory/bin/_nominated_runner.py
    - factory/bin/_effect_checkpoint.py
    - .github/skills/factory/SKILL.md
    - tests/test_controller_enforcement.py
    - tests/test_controller_plumbing.py
    - tests/test_operator_exits.py
    - tests/test_safety_state.py

key-decisions:
  - "`job` removes the session variables for state-setup, summary and runner-inputs, so their git and gh calls never receive them"
  - "A branch delete goes through write_once: a refused delete holds the job, also after its PR is merged"

requirements-completed: []

coverage:
  - id: D1
    description: "A second session or no session is refused by every acting command of job, gate, dispatch and route; the holder runs the ordinary flow"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "tests/test_controller_enforcement.py#BoundaryTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "The runner refuses a non-holder before the run record changes; verify steps follow their stated exception"
    requirement: "HOST-03"
    verification:
      - kind: integration
        ref: "tests/test_controller_enforcement.py#RunnerEnforcementTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "advance and job merge record each GitHub write before sending it and never replay an unconfirmed one"
    requirement: "HOST-05"
    verification:
      - kind: integration
        ref: "tests/test_controller_enforcement.py#OrdinaryWriteTests (fake gh, local bare origin)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Reset is excluded while a checked call runs and is allowed for lost or damaged session state"
    requirement: "HOST-05"
    verification:
      - kind: integration
        ref: "tests/test_controller_enforcement.py#ResetTests"
        status: pass
    human_judgment: false
  - id: D5
    description: "The factory skill tells the orchestrator how to hold the session, ask for approvals and get out of a stuck state"
    requirement: "OPER-01"
    verification:
      - kind: other
        ref: "the twelve grep acceptance checks of 11-08 task 3"
        status: pass
    human_judgment: true
    rationale: "No orchestrator has followed these instructions; greps show only that the text is there"

duration: "not measured (two executor runs)"
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 08: Switch-On Summary

**Enforcement is on: `job`, `gate`, `dispatch` and the runner refuse a session that does not hold the target, ordinary GitHub writes are recorded before they are sent, and the factory skill requires the session. Offline, against fakes, on macOS only.**

## Interrupted first attempt

A first executor died mid-plan on a network error. It had committed `a78a512`, `abeb06a` and `b53e8bc` and left the
Task 2 code, the D-17 edit and a draft of the skill uncommitted. A second executor reviewed those hunks against the
plan, ran the Task 2 verify command on them, committed them, added to the skill and to one test module, and ran the
rest of the verification. The failing (RED) runs of the first attempt were not recorded and were not repeated.

## Platform

macOS 27.3.1, arm64, Python 3.14.7. Offline, with fake `gh` and `copilot`. **Linux: NOT RUN. Python 3.10: NOT RUN.
CI: NOT RUN** (not pushed). No GitHub, model call, `state-setup`, reset or lock check against the real HOME.

## Task Commits

1. **Task 1** - `a78a512` (test), `abeb06a` (feat), `75c4fe4` (test, added coverage)
2. **Task 2** - `b53e8bc` (test), `0949d7b` (feat)
3. **Task 3** - `4e05f21` (docs)

## Verification

Every test run had `HOME` set to a new temporary directory.

| Command | Observed |
|---------|----------|
| Task 2 verify (ten modules), on the content of `0949d7b` | 394 ran, OK, 1935 s |
| Task 1 verify (eight modules, D-17 test left out), after `0949d7b` with the `75c4fe4` test present | 354 ran, OK, exit 0, 723 s |
| `tests/real_home_guard.py`, full suite at `4e05f21` | **1179 ran, OK, `real-home fallbacks: 0`, exit 0, 1216 s** |
| `11-test-edit-gate.py` | `approved test edits: ok, 14 of 14 files changed`, exit 0 |
| `11-test-edit-gate.py --self-test` | `self-test: 5 of 5 refused`, exit 0 |
| `grep -c "safety state refused: not set up" tests/test_safety_state.py` | 1 |
| Task 3 greps on `SKILL.md` | all twelve meet their thresholds |
| `unittest test_controller_plumbing` | 13 ran, OK |
| Launch tests against a temporary copy with the two strips removed from `dispatch` | the new test failed (ordinary; nominated, guard inactive); copy deleted |

`test_runs_without_nomination_read_no_comment` and `test_effect_callsites` passed unchanged.

## Existing-test edits

Only D-17 in `tests/test_safety_state.py`, as written in the plan. No other test that existed at `0fd18d1` needed a
change.

## Changed assertions in tests authored in this phase

`tests/test_controller_plumbing.py`, `LaunchEnvironmentTests` (launch cases now run the real controller check):

| Before | After |
|--------|-------|
| `set(call.kwargs) == {"cwd", "env"}` on all three paths | `{"cwd", "env"}` for ordinary and guard active; `{"cwd"}` for nominated with the guard inactive |
| session names absent from `call.kwargs["env"]` | absent from what the role receives (the given env, else `os.environ` at the call) |
| `call.kwargs["env"]["PATH"]` equals `PATH` | `received["PATH"]` equals `PATH` |
| none | `received["GH_REPO"] == "github.com/example/project"` |
| made-up token and nonce | a real held session; a real nonce from a second process that holds the command |
| without the session: exact kwargs, guard env `provider_environment(os.environ)` | same kwargs, that env now with `GH_REPO`; session names also checked absent |
| none | new: nothing is launched without a session |
| none | new (`75c4fe4`): both variables put back during the command are still removed at each launch |

**One weakening, fixed.** Because a held command now takes both variables out of `os.environ`, the adapted tests no
longer reached the removal that `dispatch` does itself: deleting it would have passed. The last row restores that.
The fake `copilot` check of what probe and role processes really receive was never changed.

`tests/test_operator_exits.py`, `test_advance_cannot_reach_abandoned`: before, one call without a token expecting
`not a legal transition`; after, the call without a token expects `controller check refused: no controller session`
and a second call with the token expects `not a legal transition`. Stronger.

`tests/test_controller_enforcement.py` (RED tests of this plan, adjusted in `abeb06a` and `0949d7b`):

- `run_tool(..., text=None)` became `stdin=""` (the name clashed with `refused(text, ...)`).
- Dispatch builder refusal: a hand-edited `stage="build"` record became a real create, accept, build flow, with two
  added assertions (no role launched; `controller-check <job> builder` also refused). Stronger.
- `controller check refused: shared pause` became `controller check refused: controller claim refused: shared pause`.
- `... record unreadable` became `... controller claim refused: record unreadable`. Both follow the product text and
  are more specific.

The `FactoryChildTests` change is a comment only.

## Deviations from Plan

**1. [Rule 2 - Missing critical] `job` drops the session variables for unchecked commands**
- `state-setup`, `summary` and `runner-inputs` run no check, so a prefixed token would reach their `git` and `gh`.
- **Commit:** `abeb06a`

**2. [Rule 2 - Missing critical] Test for the launch-site removal** (above). **Commit:** `75c4fe4`

**3. [Rule 2 - Missing critical] Skill text beyond the plan**
- What to do on `not set up`; where the reset approval's values come from when `controller-status` cannot show them;
  start again after a reset; a job from a retired state can only be abandoned; `controller-check` also before a
  follow-up message to an agent; the validation runner is named.
- **Commit:** `4e05f21`

**4. Structure**
- `gate.gate` calls a new module function `check_job` inside the command, instead of indenting its body. The plan
  says AST-copied functions take new names only by local import or literals. The name is read only after the
  existing refusals and the test that copies `gate` passes, but this is not the letter of the plan.
- `_run_action` is split: the part after the cursor checks is `_perform_action`, inside the lease.

**5. Files outside `files_modified`:** `tests/test_controller_plumbing.py` and `tests/test_operator_exits.py`
(phase-authored; needed, as 11-06 and 11-07 reported).

Process: on the orchestrator's instruction, STATE.md, ROADMAP.md and REQUIREMENTS.md are not updated and
`requirements mark-complete` was not run. No ledger file was written into the git directory; `plan_head_before` is
the last commit before this plan.

## Claim limits (D-05)

In an ordinary run the agent spawn and the orchestrator's and builder's own GitHub writes are controlled by
instruction only. Role internals are UNKNOWN. The same OS user, another HOME and another host are out of scope. The
takeover and abandon statements cannot be checked.

## Concerns for 11-09 and the review

1. **Refused branch delete (limit to record).** A protected branch or missing delete permission leaves the job held
   in `merging` after its PR is merged (and likewise on reject). `reconcile` cannot confirm it; only abandon is left.
   An already deleted branch reads back confirmed and the merge succeeds.
2. **CI time limit.** The full suite took 1216 s here, over the 1200 s (`timeout-minutes: 20`) of
   `offline-tests.yml`. CI duration on Linux is unknown. The workflow was not changed. The "4 to 11 minutes" in
   `.github/copilot-instructions.md` is out of date.
3. **Verify-step entry.** A `drive` that starts at a `verify-*` step keeps the lease that ignores a pause, checkout
   and code change while it prepares and saves the next proposal. Every other action checks in full again before it
   runs. Read from the source; no test covers the saves in between.
4. **Second escalation comment.** After an interrupted escalation in `job merge` and a `reconcile`, running
   `job merge` again reruns the gate. A different gate output gives a different comment body, so a second
   needs-human comment is sent; a gate that now passes lets the merge go on. Read from the source; not tested.
5. **README** still heads the section "Safety state (needed for nomination runs)"; every run needs it now.

## Unverified

- No GitHub was used: `gh` behaviour and JSON shapes come from fakes.
- No orchestrator session has followed the new skill instructions.
- Linux lock semantics, Python 3.10 and CI.
- Apart from the launch-site case, no removed-check (mutation) runs were done for this plan.

## Known Stubs

None.

## User Setup Required

None during this plan. Before the next `/factory run`, every account needs safety state (`job state-setup`, after
approval) and a controller session.

## Next Phase Readiness

11-09 can start: README limits, open-item records and the independent review. HOST-03, HOST-04, HOST-05, OPER-01 and
OPER-02 stay open; "executed" is not "verified".

## Self-Check: PASSED

The files listed under key-files exist, and commits `a78a512`, `abeb06a`, `b53e8bc`, `0949d7b`, `75c4fe4` and
`4e05f21` are ancestors of HEAD.
