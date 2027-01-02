---
gsd_state_version: "1.0"
milestone: v0.4
milestone_name: Single-Host Intake and Controller Safety
current_phase: 12
current_phase_name: Connected Nomination Intake and Enforcement
status: verifying
stopped_at: Phase 12 executed offline, not verified (gaps_found); SAFE-01 open
last_updated: "2027-01-01T11:00:00.000Z"
last_activity: 2027-01-01
last_activity_desc: Phase 12 plans executed, reviewed and verified; nothing activated
state_head: e7cca85
progress:
  total_phases: 4
  completed_phases: 1
  total_plans: 25
  completed_plans: 25
  percent: 25
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-30)

**Core value:** A maintainer can nominate a well-scoped issue and see it carried through implementation, verification, review, and an accurately reported merge outcome.
**Current focus:** Phase 11 — Single-Host Controller Safety and Operator Exits (v0.4: single-host intake and controller safety on the path that runs; maintainer scope confirmation, 2026-12-30: option "A"). The Phase 11 Gate A is open (below); no Gate B is open.

v0.3 was closed on 2026-12-30 by the maintainer, not fully verified. INTAKE-01 and HOST-02 were carried forward as unmet. Open items are in `.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md` (O-24 is rated a blocker before production use). `.planning/phases/` is kept in place, not archived.

## Current Position

**Update 2027-01-01 (supersedes the Phase 11 lines below):** Phase 12 is EXECUTED OFFLINE, NOT VERIFIED: 12 of 12 plans, on `jasonpanggit-phase-12-context`, local commits only. Verification returned `gaps_found`: SAFE-01 is open (limit L2); a second gap was fixed in `e7cca85`, not re-verified. No requirement is accepted. Nothing is activated. Next action: the maintainer decides SAFE-01 and the reviewer-surfaces point, then push and a draft PR, each needing its own approval.

Phase: 11 (Single-Host Controller Safety and Operator Exits) — EXECUTED OFFLINE, NOT VERIFIED
Plan: 9 of 9 executed
Status: Verification returned `gaps_found`; three limits accepted, one gap fixed and not re-verified (record below). No requirement is accepted.
Last activity: 2026-12-31 — Phase 11 executed, reviewed and verified
Next action: plan Phase 12 (Connected Nomination Intake and Enforcement), starting with its context. Phase 11 is merged into `master` (record below). Separately pending: `state-setup` has not been run against the real HOME; every state-changing run of this code refuses until that is approved.

Addition 2026-12-30, later: the maintainer chose to fix the four remaining findings and check only those. Fixed in `9478970`; the targeted check returned REVISE (one resolved; two partly open: the older unwired clear path and lock failure in a report, and a worktree without `.git`; one wording error). Those three were then edited in plan text and **not independently checked**.

Addition 2026-12-30: a Rubber Duck frontier review of the plans returned REVISE (7 blocking findings). The plans were revised (`78f9f3f`) and re-checked once: **REVISE**. Takeover race, barrier conversion and the token statement are resolved. Still open and blocking: (1) a clear can remove the shared pause while a failure report is still pausing jobs; (2) the target check looks at the checkout, not at the job worktree that writes are made from. Also open, not blocking: init, claim and takeover can create the account lock file in a HOME without state; an interrupted state reset can lose its reason.


## Phase 12 context (authorized 2026-12-31 by the maintainer)

Maintainer decision: "start_phase_12" ("Recommended: start Phase 12 context in a new session"). It was answered in the Phase 11 execution session and relayed to the context session, not repeated there. This is a receipt, not proof of identity.

**Permitted:** planning records and local commits for Phase 12 context.

**Not permitted:** product code; push; merge; live use. No Gate A or Gate B is open for Phase 12. `state-setup` against the real HOME still needs its own approval.

Addition 2026-12-31: context gathered on `jasonpanggit-phase-12-context` (`93c0c98` plus a merge of `origin/master` at `4e0f73b`). The maintainer's form answers are D-01 to D-14 in `phases/12-connected-nomination-intake-and-enforcement/12-CONTEXT.md`. They add O-10 to Phase 12 (D-09). **Not decided:** Q-1 (the sandbox grant runner; the maintainer was unavailable to the form) and Q-2 to Q-4 (not asked). No test was run; no existing test change is approved. This supersedes "Next action" under Current Position: the next action is to settle Q-1 to Q-4, then plan Phase 12.

Addition 2026-12-31, later: maintainer instruction "recommend and use rubber-duck review agent to review to decide for me". An independent rubber-duck review returned CHANGE on the four drafts; its rules are recorded as D-15 to D-18 in `12-CONTEXT.md`. This supersedes "Not decided" and "settle Q-1 to Q-4" above: the next action is to plan Phase 12, which has not been authorized. No Gate A or Gate B; no test change approved.

## Phase 12 planning (2026-12-31)

Maintainer instruction: "as long as there is a consensus, proceed", answering a message whose next step was to plan Phase 12. This is a receipt, not proof of identity. **Read as:** research, plans, independent plan review and local commits. **Not permitted:** product code; push; merge; live use; `state-setup` or activation against the real HOME; any existing-test edit. This is NOT Gate A.

Result: 12 plans, `12-01-PLAN.md` to `12-12-PLAN.md`, with `12-RESEARCH.md`, `12-PATTERNS.md` and `12-PLAN-REVIEW.md`. The reviewer's last pass returned PASS with no remaining blocker known; no test was run. The plans need no existing-test edit according to research, which has not been proven by implementation. Items the maintainer decides at Gate A are items 1 to 10 in `12-01-PLAN.md`. Next action: Gate A for Phase 12.

## Phase 10 push and draft PR (authorized 2026-12-30 by the maintainer)

Maintainer decision: "push_draft_pr" ("Approve: push and open a draft PR, then check CI"). This is a receipt of the operator's decision, not proof of identity.

**Permitted:** pushing `jasonpanggit-phase-10-planning`, opening a draft pull request against `master` and reading its CI result.

**Not permitted:** merging; `state-setup` against the real HOME; live runs; factory model calls; Phase 11 implementation.

Result: draft PR #4 opened. CI `offline-tests` on head `2b66cf4` (run 52703723155, `ubuntu-latest`, Python 3.14): `Ran 942 tests`, `OK`. This is CI test evidence, not a proof of lock semantics on Linux; Python 3.10 is still NOT RUN.

Maintainer decision 2026-12-30, later: "merge" ("Approve: merge after CI passes"). Permitted: marking PR #4 ready and merging it into `master` once CI passes on its latest head. Not permitted: `state-setup` against the real HOME, live runs, Phase 11 implementation. Commit `814535f` had no independent code review; the maintainer was told this.

Addition 2026-12-30 (read with `gh pr view 4` and `gh run list` in the Phase 11 context session): PR #4 is **merged** into `master` as `11525ae` at 07:46:51Z. CI `Offline tests` run 52705030900 on its final head `51ea8b4` concluded `success` before the merge. This supersedes "Nothing pushed" and "the branch is not pushed" under Current Position.

## Phase 11 context (authorized 2026-12-30 by the maintainer)

Maintainer decision: "Approve: start Phase 11 context in a new session". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** planning records and local commits for Phase 11 context.

**Not permitted:** product code; push; merge; live runs. No Gate A or Gate B is open for Phase 11. `state-setup` against the real HOME still needs its own approval.

Addition 2026-12-30: context gathered. The maintainer's answers in forms are D-01 to D-15 in `phases/11-single-host-controller-safety-and-operator-exits/11-CONTEXT.md`. They include two permitted existing-test changes for the plan (D-10, D-11); nothing changes before Gate A. The "Nothing pushed" wording under Current Position is superseded by the PR #4 addition above; the Phase 11 context commits are local only.

## Phase 11 planning (authorized 2026-12-30 by the maintainer)

Maintainer decision: "plan" ("Approve: plan Phase 11"). This is a receipt of the operator's decision, not proof of identity.

**Permitted:** research, plans, an independent plan check and local commits of planning records.

**Not permitted:** product code; push; merge; live runs; `state-setup` against the real HOME. This is NOT Gate A, which is asked after plan review with the exact existing-test edits.

Maintainer decision 2026-12-30, after research: "both" ("Approve both changes"): the plan may change the two existing assertions recorded as D-16 and D-17 in `11-CONTEXT.md`. No code or test changes before Gate A.

## Phase 11 CI follow-up (authorized 2026-12-31 by the maintainer)

Maintainer decision: "fix_timeouts" ("Recommended: investigate and fix the browser timeouts in a new draft PR"). This is a receipt of the operator's decision, not proof of identity.

**Permitted:** a fix on `jasonpanggit-phase-11-execution`, offline tests, a push, a draft pull request against `master` and reading its CI results.

**Not permitted:** merging; any use of the real HOME; live factory runs; factory model calls.

Observation: every `browser-timeout` failure checked (runs 52554990082, 52928872138, 52949583860) hit the first one or two real-browser tests of the suite in `test_dashboard_proof`. Inference: a slow first Chrome start on the runner. Change: the workflow starts Chrome once before the suite and prints both start times.

Result: draft PR #8, CI run 52952674683 on head `73da64f` (runner image 20261214.36.1) passed: 1185 tests OK. Printed times: first Chrome start 15.55 s, second 0.42 s. This supports the inference (the check's whole limit is 15 s); one run does not prove the intermittent failure cannot recur.

Maintainer decision 2026-12-31, later: "merge_fix" ("Recommended: push the record and merge once CI passes"). Permitted: pushing this record, marking PR #8 ready, merging it into `master` once CI passes on its latest head, and reading CI on `master`. Not permitted: any use of the real HOME; live factory runs.

Result: PR #8 merged into `master` as `4e0f73b` at 2026-12-31T11:20:17Z, after CI on head `e79bfac` passed (run 52953946008, first Chrome start 7.98 s). CI on `master` (run 52955319817) passed: 1185 tests OK, first Chrome start 1.14 s. Phase 11 is merged, executed and **not verified**; no requirement is accepted.

## Phase 11 merge (authorized 2026-12-31 by the maintainer)

Maintainer decisions: "review_then_merge" ("Recommended: review the two fixes, then merge if nothing blocks and CI passes"), then, told that the re-check returned REVISE and that the last one-line fix (`14d6e92`) had no independent check, "push_and_merge" ("Recommended: push, then merge once CI passes"). These are receipts of the operator's decisions, not proof of identity.

**Permitted:** pushing the branch, marking PR #7 ready and merging it into `master` once CI passes on its latest head; one CI re-run if the same browser timeout recurs.

**Not permitted:** any use of the real HOME, including `state-setup`; live factory runs; factory model calls.

Suite at `14d6e92`, macOS arm64, Python 3.14.7, temporary HOME: 1185 tests OK, 0 real-home fallbacks, 1234 s; edit gate 14 of 14. Python 3.10 NOT RUN. The merge does not accept any requirement.

Result: PR #7 merged into `master` as `c509ade` at 2026-12-31T10:38:49Z, after CI run 52948143972 on head `92081f8` passed (1185 tests). CI on `master` (run 52949583860, push of `c509ade`) **failed**, and failed again on the one permitted re-run: `test_ordinary_checkpoint_renders_only_its_exact_outcome` and `test_real_browser_contradictory_dom`, both `browser-timeout`; the other 1183 tests passed. The first of these also timed out on 2026-12-29 (run 52554990082), before Phase 11. The failed `master` run used runner image 20261220.41.1; the earlier 2026-12-30/31 runs checked used 20261214.36.1, including the failed run on `b9c4696`. The cause is not established.

## Phase 11 push and draft PR (authorized 2026-12-31 by the maintainer)

Maintainer decision: "push_draft_pr" ("Approve: raise the CI limit, push, open a draft PR and check CI"). This is a receipt of the operator's decision, not proof of identity.

**Permitted:** raising the `offline-tests` job limit from 20 to 30 minutes, pushing `jasonpanggit-phase-11-execution`, opening a draft pull request against `master` and reading its CI result.

**Not permitted:** merging; any use of the real HOME; live factory runs; factory model calls.

Result: draft PR #7 opened. CI `Offline tests` run 52919602076 on head `a3cb5a5` (`ubuntu-latest`, Python 3.14): `Ran 1183 tests in 609.756s`, `OK`, concluded `success`. This is CI test evidence, not a proof of lock semantics on Linux; Python 3.10 is still NOT RUN. The run fitted the old 20-minute limit. This supersedes "local, not pushed" under Current Position.

Correction 2026-12-31, later: CI run 52928872138 on the next head `b9c4696` (only `STATE.md` changed) concluded `failure`: `Ran 1183 tests in 641.110s`, `FAILED (failures=1)`: `test_dashboard_proof...test_ordinary_checkpoint_renders_only_its_exact_outcome`, reason `browser-timeout`. The module passed locally (14 tests). Inference, not proven: an intermittent headless-Chrome timeout.

## Phase 11 execution (2026-12-31)


Plans 11-01 to 11-09 executed offline under the Gate A below, on branch `jasonpanggit-phase-11-execution`, local commits only. At `1eeffa6`, macOS arm64, Python 3.14.7, temporary HOME: `tests/real_home_guard.py` ran 1183 tests, OK, 0 real-home fallbacks, 1135 s; `11-test-edit-gate.py` ok, 14 of 14 files. Linux, Python 3.10, CI and real GitHub: NOT RUN. Review: `phases/11-single-host-controller-safety-and-operator-exits/11-REVIEW.md` (re-check REVISE). Verification: `11-VERIFICATION.md`, `gaps_found`. The fixes `daf5202` and `1eeffa6` have no independent review.

Maintainer decision 2026-12-31, answered on a form: "accept_limits" ("Recommended: accept items 1, 2 and 3 as named limits"). This is a receipt of the operator's decision, not proof of identity. Accepted: (1) the second of two jobs with the same id and different issues cannot be abandoned; (2) a reset does not carry a retired record it cannot read; (3) rerunning `job merge` after an interrupted escalation can post a second comment. **Not permitted by it:** push, PR, merge, real-HOME use; no requirement is ticked. OPER-02 is not accepted before Phase 12.

Before that answer the maintainer was once unavailable to a form; the orchestrator then applied its recommended option (fix review findings 1, 2 and 4, record the rest).

## Phase 12 push and draft PR (authorized 2027-01-01 by the maintainer)

Maintainer decision: "push_draft_pr" ("Recommended: push, open a draft PR and check CI"). This is a receipt of the operator's decision, not proof of identity.

**Permitted:** pushing `jasonpanggit-phase-12-context`, opening a draft pull request against `master` and reading its CI result.

**Not permitted:** merging; activation, `state-setup` or a reset against the real HOME; live runs; factory model calls. SAFE-01 stays recorded as unmet.

Result 2027-01-01: draft PR #11 opened. CI run 53183742168 on head `c9f03d4` (`ubuntu-latest`) **failed**: `Ran 1531 tests in 1475.690s`, 1 failure, `test_dashboard_proof...test_ordinary_checkpoint_renders_only_its_exact_outcome`, reason `browser-timeout`; the other 1530 passed (first Chrome start 8.75 s). The same test and reason failed on CI before this phase (runs 52554990082, 52928872138). The test's page path runs in snapshot mode, which does not call the new intake loading, and `_dashboard_proof.py` is unchanged. Inference, not proven: the same intermittent timeout.

Addition 2027-01-01, later: maintainer decision "push_and_rerun" ("Recommended: push the record and retry CI once"). CI run 53231754568 on head `c4e786e` **passed**: `Ran 1531 tests in 1852.146s`, `OK`; the job took 31 min 13 s, over the old 30-minute limit. The failed test passed unchanged, which fits an intermittent timeout but does not prove it. PR #11 stays a draft; merging is not permitted. This record is a local commit, not pushed.

## Phase 12 merge (authorized 2027-01-02 by the maintainer)

Maintainer decision: "approve", typed after a message that said marking PR #11 ready and merging it needs approval and that listed: SAFE-01 unmet; `ui`/`security` add no reviewer; `e7cca85` unreviewed; PR #10 may conflict. This is a receipt of the operator's decision, not proof of identity.

**Permitted:** marking PR #11 ready, merging it into `master` at its CI-passed head `c4e786e` and reading CI on `master`.

**Not permitted:** activation, `state-setup` or a reset against the real HOME; live runs; factory model calls. The merge accepts no requirement.

Result 2027-01-02: PR #11 merged into `master` as `c110768` at 2027-01-02T06:02:27Z (head `c4e786e`). CI on `master`, run 53257590433, **passed**: `Ran 1531 tests in 2094.545s`. Phase 12 is merged, executed and **not verified** (`gaps_found`, SAFE-01 open); no requirement is accepted and nothing is activated. This supersedes "Next action" under Current Position. This record and the two before it are local commits on `jasonpanggit-phase-12-context`, not pushed.

## SAFE-01 clarification — PROPOSED 2027-01-02, not approved

The maintainer answered "proceed with recommendation" to a recommendation to settle SAFE-01, then was unavailable to the form asking about this wording. **Nothing in REQUIREMENTS.md changes until the maintainer approves.** Proposed, reviewed by a rubber-duck agent (REVISE on the first draft; this is its replacement), to sit under the v0.4 accepted points with the SAFE-01 line unchanged:

> "Command" means a factory workflow entry point listed in README.md that changes GitHub, a job's source worktree or Git refs, or launches a model or branch code. For a nomination job, the checks include its comment, author eligibility and controller checks. For label jobs, controller checks apply; the queue excludes issues held by intake and creation refuses them (D-02). Unmarked nominated-pipeline jobs are refused further launches and mutations, except permitted read-back, reconciliation and approved abandon (D-17).
>
> SAFE-01 does not cover local factory configuration, records, locks or diagnostic scratch files, even within the checkout; direct use of `factory/checks.sh` or the general-purpose `scripts/factory-python.sh`; the orchestrator's own GitHub writes and agent spawns; a role's own tools, including a label builder's push and pull request; branch code run by checks; or Git and Copilot hooks. These limits and utility scripts must be listed in README.md. SAFE-01 applies only on activated accounts using checkouts containing Phase 12 (L1).

Approval would not by itself mark SAFE-01 met: it still needs a check against the new wording. Done meanwhile, locally: the utility scripts are added to README's command list. Not done: push, PR, merge, or that check.

Maintainer decision 2027-01-02, later: "approve the wording". This approves the clarification, now in `REQUIREMENTS.md` (the "PROPOSED, not approved" heading above is superseded). The same message's form-less instruction is read as the recommended option the maintainer had been shown: apply it, check SAFE-01 against it, open a PR and merge once CI passes. **Not permitted:** product code changes; activation, `state-setup` or a reset against the real HOME; live runs; factory model calls.

Check 2027-01-02 (independent verifier agent, offline, temporary HOME): SAFE-01 is **met within limit L1** under the clarified wording; no entry point meeting the definition lacks its check or refusal; `test_intake_enforcement` 21 and `test_intake_activation` 31 passed. It found three over-broad sentences in README, corrected. Noted: an unmarked nominated job can still be cancelled (`cancel-admission`, local records only), which the clarification's "except" list does not name. `job queue` records merged label jobs without the per-job check `advance` runs (observation, no counter-example reached). The SAFE-01 box stays unticked until the maintainer accepts it.

## CI speed-up and browser timeout (authorized 2027-01-02 by the maintainer)

PR #12 (SAFE-01 clarification) merged into `master` as `9d1a546` after one CI re-run; CI on `master` (run 53273876927) passed.

Maintainer decision: "approve to fix it", answering a recommendation to run CI tests in parallel and fix the browser timeout. This is a receipt, not proof of identity. **Permitted, as stated to the maintainer before work started:** those two changes, no existing-test edit, and a PR merged once CI passes. **Not permitted:** activation, real-HOME use, live runs.

Change: CI runs `scripts/run-tests-parallel.py`; the dashboard browser check allows 60 s overall (was 15) and 30 s for the page load (was 5), longer waits only delaying an `UNKNOWN`. That the timeout came from a slow start on a loaded runner is an inference, not proven. Locally: 1534 of 1534 tests in 898 s (macOS, 10 jobs); independent code review PASS.

## Gate A — Phase 12 (granted 2026-12-31 by the maintainer)

Maintainer decision: "grant gate a", typed after a message that listed the items below and said to reply "grant Gate A" or name the item to change. No item was named, so the grant is read as accepting all of them. This is a receipt of the operator's decision, not proof of identity.

**Permitted:** running plans 12-01 to 12-12 offline: code, documentation, new tests and local commits, and raising the CI job limit from 30 to 45 minutes if 12-12's measurement calls for it. Executed in the Phase 12 session on `jasonpanggit-phase-12-context` (repository session rule), not in the new session the form recommended.

**Not permitted:** push; PR; merge; model calls by the factory; GitHub or sandbox use; activation, `state-setup`, a reset or the lock check against the real HOME; **any existing-test edit**. This is NOT Gate B.

**Accepted (items 1 to 10 of `12-01-PLAN.md`):** activation is one-way; (6) D-07 "admitted automatically" means offered automatically at session start and on job completion, admitted only on the per-job form; (8) limit L1: INTAKE-03, SAFE-01 and SAFE-02 hold only for checkouts containing Phase 12; (9) limit L2 as an operational risk that does **not** mark SAFE-01 met; (1) checks run branch code as the maintainer; (2) the builder shell control and its assumption; (3) the comment-listing assumptions; (4) the abandon-only recovery cases and the narrow hand-merge window; (5) approvals naming unseen heads; (7) two extra dashboard labels; (10) the builder's blocked-only marker plus the per-job form replaces the separate attestation for marked jobs.

**Execution decision 2026-12-31 (consensus, under the maintainer's "as long as there is a consensus, proceed"):** plan 12-06 stopped because requiring the per-job form at `publish` unconditionally breaks existing `tests/test_effect_checkpoint.py`. The orchestrator and the rubber-duck reviewer agreed: `publish` and `merge-nominated` require the form whenever the nomination intake context is connected, checked before either command writes anything. With no context the effect checkpoint refuses before any effect on the CLI. Limit: a hand-configured in-process Python call is not covered. No test edit.

Addition 2026-12-31, later: 12-07 hit the same conflict for `record-verified-merge` (unchanged `tests/test_nomination_tracer.py`). The reviewer rejected the connected-context rule alone (a marked job on a non-activated account could still be recorded as merged), and then a `request`-based rule that a job losing its marker would slip past. Rule adopted, including the reviewer's condition, for `publish`, `merge-nominated` and `record-verified-merge`, checked before any write: a job with a `request` block (written only by the connected intake) and no `nomination` marker is refused; a marked job that has `request` or a connected context refuses `record-verified-merge` and needs the form at `publish` and `merge-nominated`. This supersedes the predicate in the paragraph above. Limit: a marked job without `request` on a non-activated account (made only by tests or the runner's test paths) keeps the old behaviour. No test edit.

**Execution record 2027-01-01:** plans 12-01 to 12-08 executed. At `9d1912c` the full offline suite ran in parallel (one process and temporary HOME per test class or method, 10 at a time, real-HOME guard reused): 1424 of 1424 tests, 0 failed, 0 skipped, 0 real-home fallbacks, 957 s, macOS. The runner is a session scratch script, not in the repository; this covers the runs 12-08-SUMMARY.md marks NOT RUN for its executor. Linux, Python 3.10 and CI: NOT RUN.

## Gate A — Phase 11 (granted 2026-12-30 by the maintainer)

Maintainer decision: "grant_new_session" ("Approve: grant Gate A and execute in a new session"), answered on a form that listed the items below. This is a receipt of the operator's decision, not proof of identity.

**Permitted:** running plans 11-01 to 11-09 offline, on a branch based on `jasonpanggit-phase-11-discuss-context`: code, documentation, tests and local commits.

**Not permitted:** push; PR; merge; model calls by the factory; GitHub or sandbox use; `state-setup`, a reset or the lock check against the real HOME. This is NOT Gate B.

**Existing-test edits approved, exactly as written in the plans, and no others:**
- 11-02: D-16, `tests/test_safety_defects.py`, one takeover caller (`job`, `cmd_controller_takeover`).
- 11-04: D-11, `tests/test_retry_budget.py`, `job` is the one consumer of `_retry_budget`.
- 11-06 (exact list; applied by 11-06 and 11-07, and 11-08 where the plans say so): D-10 setup-only steps in `test_factory`, `test_capacity_safety`, `test_disposition_integration_offline`, `test_nominated_integration`, `test_nominated_runner`, `test_nominated_grant`, `test_nomination_run`, `test_nomination_tracer`, `test_nomination_queue`, `test_nomination_store` and `test_controller_claim`, with the new helper `tests/controller_fixtures.py`; **including the D-10 extension** (`git init`, a GitHub-style origin with an `insteadOf` rewrite to a local repository, and repointing `REPO` in one capacity test).
- 11-08: D-17, `tests/test_safety_state.py`, a run without a nomination and without safety state expects a refusal.

**Exceptions to requirements and ROADMAP criteria accepted:** nomination preflight, including the model probe, with a lost ledger; `verify-*` steps with no safety state and not blocked by a pause; ordinary agent launches and the orchestrator's and builder's own GitHub writes controlled by instruction only; the session token in the session transcript and command lines; unverifiable takeover and abandon statements.

**Behaviour changes accepted:** jobs older than the safety state can only be abandoned; a merge with an unknown outcome blocks the job instead of moving it to needs-human; a missing or non-GitHub origin, or an SSH host alias, is refused; a lost token needs an approved takeover.

**Proposals Q4 to Q12 are confirmed** as the plans implement them ("confirm at plan review" markers are satisfied by this record). The limits listed in `11-09-PLAN.md` stand as stated there.

**Told to the maintainer with the question:** the targeted frontier check returned REVISE, and the last edit after it (`3f33140`) was not independently checked. The code review in 11-09 is still required.

## Gate A — Phase 10 (granted 2026-12-30 by the maintainer)

Maintainer decision: "fix_and_gate_a" ("Approve: apply both fixes and grant Gate A; code review verifies them"). This is a receipt of the operator's decision, not proof of identity.

**Permitted:** running plans 10-01 to 10-04 offline on branch `jasonpanggit-phase-10-planning`: code, documentation, tests and local commits, with exactly the two existing-test edits shown in `10-01-PLAN.md` (D-07, D-08).

**Not permitted:** push; PR; merge; model calls by the factory; GitHub or sandbox use; running `state-setup` against the real HOME. The lock check under the real HOME in plan 10-04 is asked separately. This is NOT Gate B.

**Carried into the code review:** the two fixes applied after the extra plan check were not independently checked: (1) a job-local report leaves the barrier unless the job reads back as paused (10-02); (2) the narrowed crash-safety truth (10-01).

## Gate A — replay protection on the live path (granted 2026-12-30 by the maintainer)

Maintainer decision: "Gate A: replay protection on the live path". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** a ledger outside the checkout so one `/factory run` comment admits one job, the O-20 fix, a short plan with independent review, offline implementation and tests.

**Not permitted:** commit; push; merge; live runs; factory model calls; anything across hosts. INTAKE-01 stays unmet.

Plan and outcome: `.planning/quick/20261230-nomination-replay-ledger/`.

## Gate A — dashboard state fix (granted 2026-12-29 by the maintainer)

Maintainer decisions: "Grant Gate A for the dashboard fix and PR update", then "Yes, include the in-progress states". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** keep the in-progress publication and merge values in the dashboard view; fix the report link contrast and the badge overflow; add a test; one independent review; commit, push to draft PR #3 and update its description.

**Not permitted:** merging PR #3; live runs; model calls by the factory; editing legacy test files.

## Gate B — Phase 9, second sandbox run (granted 2026-12-29 by the maintainer)

Maintainer decision: "Grant a second run, and commit and push the records". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** one new run from a new runner checkout, reusing sandbox issue #33 and its comment; an environment test (git, push checks, gh account, Copilot CLI) before `init`; otherwise the same limits, per-step approvals, one-attempt stop rule and exclusions as the first Gate B below; committing the records and pushing them to draft PR #3.

## Gate B — Phase 9, one sandbox run (granted 2026-12-29 by the maintainer)

Maintainer decision: "Grant Gate B for one sandbox run as described". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** one supervised run in `jasonpanggit/software-factory-v2-sandbox` only; one synthetic issue and one `/factory run` comment; the job's branch and PR; its merge only on a separate approval; four role launches with `gpt-6-luna`, no new launch once recorded use reaches 70 AI credits; a sandbox PR adding factory files only if needed (it was not: a local runner checkout carries them). The session writes the grant, receipt and approval files from the maintainer's form answers and runs the commands.

**Not permitted:** a second attempt or retry; factory code changes; merging PR #3; other repositories; sandbox settings changes.

**Stop:** any block, unexpected sandbox state or hooks in the runner checkout ends the run.

## Gate A — Phase 8.2 (granted 2026-12-29 by the maintainer)

Maintainer decision: "Approve: commit the plans and grant Gate A for Phase 8.2". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** executing plans 08.2-01 and 08.2-02 in order — local code edits and the planning records the plans list, on branch `planning/v0.3-milestone`, offline tests only, local commits only.

**Not permitted:** any push; merge; model call; sandbox or GitHub write or live read; Actions run; live runner or validation; network access; reading credentials. This is NOT Gate B.

**Accepted limits:** reduced slice (no Phase 8 store, claim, genesis or checkpoint); a GitHub outage during a re-check ends the run; O-24 and other open items stay open; INTAKE-01 and HOST-02 stay unmet.

## Gate A — Phase 8.1 (granted 2026-12-29 by the maintainer)

Maintainer decision: "Approve: commit and grant Gate A, with defaults MD-1 to MD-4". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** executing plans 08.1-01 to 08.1-03 in order — local code edits under `factory/` and `tests/` on branch `planning/v0.3-milestone`, offline tests only, local commits only.

**Not permitted:** any push; merge; model call; sandbox or GitHub write; Actions run; live runner or validation; network access; reading credentials. This is NOT Gate B.

**Accepted defaults:** MD-1 a finished legacy (unmarked) job is not reopened by a nomination (`IGNORED_DUPLICATE`); MD-2 add a pause recheck in the recovery gate; MD-3 recheck only, no lock held across the write; MD-4 leave O-20 open. O-20 and O-22 are accepted as known limits of 8.1.

## Gate A — Phase 8 (granted 2026-12-28 by the maintainer)

Maintainer decision: "Approve: commit the plans AND grant Gate A for Phase 8 offline execution". This is a receipt of the operator's decision, not proof of identity.

**Permitted:** executing Phase 8 plans 08-01 to 08-08 in order — local code edits under `factory/` and `tests/` on branch `planning/v0.3-milestone`, offline tests only, local commits only.

**Not permitted (unchanged):** any push; any model call; any sandbox or GitHub write; any Actions run; any live runner or live validation; any merge; network access; reading credentials. This is NOT Gate B. Each plan's own stop rule applies: halt and report on any failing check; never weaken a test or check.

**Maintainer decisions carried into the plans:** P8-D1 (fixture-only acceptance supplier; Phase 8 delivers the nomination contract against fakes, not a production path), P8-D2 (`cmd_publish` state machine and re-entry unchanged; checkpoint and ledger calls around its existing effects are in scope and flagged for the maintainer's confirmation), P8-D3 (abandon not built; retry budget unwired; E-14 NOT PRODUCED). P-08 (allowlist identity) remains open and injected.

## Performance Metrics

**Velocity:**
- Total plans completed: 9 (v0.1)
- Average duration: N/A (not tracked)
- Total execution time: N/A (not tracked)

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| 1. Planning & Validation Readiness | 1 | 1 | N/A |
| 2. Single-Issue Pipeline & Dashboard | 1 | 1 | N/A |
| 3. Automated End-to-End Validation | 3 | 3 | N/A |
| 10 | 4 | - | - |

**Recent Trend:**
- Last 5 plans: durations not tracked
- Trend: Not established

**Per-Plan Metrics:**

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| v0.1 plans | not tracked | — | — |
| Phase 08.2 P01 | 29min | 2 tasks | 9 files |
| Phase 08.2 P02 | 2h20min | 3 tasks | 3 files |

## Accumulated Context

### Decisions

- Phase 1 is limited to detailed planning/specification and validation readiness; it does not authorize implementation or live activity.
- [Phase 08.2]: A nomination is re-checked before every operation not listed in the literal NOMINATION_READ_ONLY set; the check can only refuse, and a run without a nomination block reads no comment (08.2-01).
- [Phase 08.2]: The re-check partition, post-merge behaviour, binding tamper, pins and dashboard read path are covered by offline tests with mutation checks; a cancelled job still blocks a new job for its issue in the same checkout (08.2-02).
- Phase 2 requires explicit Gate A approval for offline implementation. Phase 3 requires explicit Gate B approval and resolution of all live readiness items.
- Phase 2 delivers the single-issue pipeline and minimum dashboard together; Phase 3 automates the real end-to-end validation.
- Use Copilot CLI and observed subscription entitlement; do not assume Claude/Copilot model equivalence.
- Use `gpt-6-luna` for separately authorized synthetic development model tests;
  prefer offline tests, and retain `gpt-6.2-sol` for the gated live proof.
- The maintainer selected separate role-based review in the normal environment;
  no separate reviewer account, credential, or OS-enforced isolation is required.
- Keep GSD for project context, sequencing, and verification; use Spec Kit for detailed feature specifications and implementation tasks.
- v0.2 is a controlled one-GitHub.com-repository proof, not production readiness or GHES support. Phase 04 is design/readiness only; Phase 05 requires explicit Gate A after plan review and remains offline/fixture-only; Phase 06 is optional and requires separate Gate B.
- HOST-01 stays blocked until a compliant Actions publication identity and normal required-check trigger path are selected and evidenced. HOST-02 stays blocked until external-effect fencing and safe recovery are proven; state revision/CAS alone is not a fence.
- Phase 04 must decide unresolved authorization, identity, trigger, fencing/recovery, nomination permission-race, dashboard source/liveness, genesis, and wake-up semantics. The suggested post-start permission-loss handling is not approved behavior.
- No automatic takeover or blind replay. A wake-up grants no controller authority. Preserve PASS/FAIL/SKIP/UNKNOWN distinctions, and do not treat offline fixtures as proof of live HOST-01/HOST-02 guarantees.
- The maintainer selected a single-operator model settings design: reuse the existing Copilot Requests PAT, do not require a separate launch principal to restrict the maintainer, and keep each worker role's Markdown separate from its exact model mapping. The [Spec Kit supplement](../specs/002-controlled-multi-host-proof/spec.md#single-operator-model-settings-supplement) proposes local worker settings under a distinct Model Settings Gate A; it does not change product code or grant readiness. Duplicate-run protection, fail-closed interruption handling and separate live Gate B still apply.
- **Superseded Phase 06 direction (historical):** The earlier proposal to use a
  separate publishing credential and shared-controller design is superseded
  by the approved local-first rebaseline below.
- **Current Phase 06 direction:** Reuse the existing same-Mac v1 runner,
  including its shared credential arrangement, as an accepted local residual
  risk—not as credential or OS isolation. Keep Phase 06 local-first and
  limited to offline work after Gate A approval. HOST-01, HOST-02, and
  INTAKE-01 remain deferred and unmet; this scope does not establish hosted
  parity, cross-host recovery, or automated intake. Any later live run still
  requires separate exact Gate B authorization and fresh readiness.

### Verification Notes

- Future live validation needs fresh issue, base and grant bindings. Sandbox
  issue 27 verified worker-interruption recovery in one controller invocation.
  Host auto-restart and recovery of other uncertain remote writes remain unverified.
- Sandbox issue 24 stopped before any merge action: the first required check
  failed as intended and the first dashboard checkpoint passed, but retry
  preflight returned an unclassified command failure. Later read-only
  issue, protection and base probes passed; the original cause could not be
  identified. Do not replay the spent grant.
- A separate parity fix in sandbox PR 26 passed its required check and was
  manually merged, closing issue 24.
  It is not factory recovery evidence. The offline runner now distinguishes
  pre-dispatch refusals from uncertain effects and can reconcile an
  opted-in merge interruption without a second controller invocation.
- The nominated runner can resume from a matching action-bound
  acknowledgement or, with an explicit one-use grant opt-in, from a bounded
  GitHub read-back of the exact reviewed merge.   The read-back never replays the merge and leaves request attribution
  unknown. See the
  [recovery evidence contract](../specs/001-single-issue-pipeline/evidence-qualification.md).

### Blockers/Concerns

- Phase 04 design/readiness and Phase 05 offline implementation are complete. Phase 06's hosted requirements remain blocked: HOST-01 still lacks a compliant hosted publisher identity (the 2026-12-28 same-Mac issue 31 run in [06-03-LIVE-REPORT-R4.md](phases/06-optional-controlled-live-proof/06-03-LIVE-REPORT-R4.md) did publish a PR whose normal required check succeeded, but with the operator's shared local credentials, which is not a hosted publisher); HOST-02 still lacks proven external-effect fencing and safe recovery. The earlier policy read and failed PR-head check (issue 24) are recorded in [Phase 06 Gate B decisions](phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md#current-target-branch-policy-read-2026-12-24); that failed-check cause remains unknown.
- Phase 04 selected revalidation before protected effects, pausing future effects on eligibility loss, reconciling in-flight operations, and requiring a fresh eligible nomination. These design decisions do not establish live enforcement. HOST-01/HOST-02 remain unaccepted until applicable Phase 06 evidence exists.
- The new nominated-validation CLI uses the existing `gh` credential to bind
  the GitHub and Copilot contexts without creating another account. Nominated
  dispatch excludes credential environment variables from shell and MCP
  environments; this is not OS isolation. The account/model preflight and the
  complete two-attempt flow have only mocked offline evidence, not live proof.
  CLI browser verification is not integrated and reports UNKNOWN. The 159-test
  offline suite passed; no new token access, model invocation, sandbox change,
  GitHub write, or merge was performed.
- Entries below are a chronological record; later entries supersede earlier
  statements about stages, approvals and observed sandbox outcomes.
- The public sandbox `jasonpanggit/software-factory-v2-sandbox` received a separately authorized synthetic bootstrap, successful initial check, and branch protection. Test identities, full permissions, merge authority, and live usage authorization remain unresolved; setup does not authorize subsequent writes.
- The restricted CLI diagnostic succeeded for `jasonpanggit`. Confirm the account and model for the intended factory launch before Gate B; it does not establish end-to-end behavior.
- Earlier sandboxed reviewer launches failed for unknown reasons. The new
  reviewer returned PASS in one separately authorized `gpt-6-luna` synthetic
  invocation with a temporary home and synthetic hook. The first live proof
  stopped at build on an unexpected tool or skill event; its exact event is
  unknown and the failing-check scenario did not run.
- Offline changes now preserve sanitized failure categories and trustworthy
  failed-role usage. The original event cannot be recovered; the persisted
  first attempt requires an authorized recovery before another proof.
- One approved synthetic `gpt-6-luna` build passed. The retained specification
  incorrectly requested preserving existing content for a new fixture; role
  instructions were clarified offline, but the original failure cause remains
  unknown and the revised instructions have not been live-tested.
- A later approved synthetic spec role requested and executed a tool and was
  blocked. Offline probing confirmed that the current role configuration
  advertised `view` while the runner expected no tool events. The maintainer
  approved read-only tool access; subsequent synthetic `gpt-6-luna` spec and
  build invocations passed with a temporary home and synthetic hook.
- Issue 2's first proof produced PR 3 with the expected failed required check;
  it remains open and unmerged. Its approved retry produced PR 4, passed
  exact-head check and model review, and merged. The dashboard rendered both
  outcomes; the normal hook configuration remains unverified.
- The separately approved issue 6 real-code attempt stopped at intake: the
  selected profile switched the requested `gpt-6-luna` to `gpt-6.2-sol`, and
  non-interactive CLI permission denied the intake report write. CLI reported
  19.8 AI credits, one premium request and seven model API requests. No spec,
  builder, candidate, GitHub write or merge occurred.
- The operator approved an offline fix and permission investigation. Nominated
  profiles now omit model overrides; dispatch rejects unsupported profile
  frontmatter and personal profile shadows before launching and requires each
  role to write a fresh output. A separately approved offline change adds an
  opt-in, exact-path intake report write rule; it remains disabled without
  attempt authorization. The 92-test offline suite passed. These changes do
  not prove runtime model selection or permission behavior; another live
  invocation requires separate approval.
- A separately approved intake-only retry selected
  `factory-nominated-intake`, ran `gpt-6-luna`, wrote `intake.md` with the
  exact-path rule, and returned ACCEPT. CLI usage reported 0.36 AI credits,
  one premium request and seven API requests. This is not a cost guarantee.
  The job remains at intake; spec, builder and publication remain unrun.
- A separately approved spec step routed the job, created its local worktree,
  and produced `spec.md` using `factory-nominated-spec-writer` and
  `gpt-6-luna`. CLI usage reported 0.49 AI credits, one premium request and
  six API requests. Some shell requests were denied, although another
  read-only shell command ran and the report was written. Both checkouts
  remain clean; the job is at spec. Builder and publication remain unrun.
  The scoped spec-write change passed 93 offline tests.
- A separately approved offline builder-preparation change adds opt-in
  write rules for that job's build report and worktree. It grants no shell
  access and passed 94 offline tests. CLI documentation does not establish
  a shell rule limited to the exact fixture check; shell rules are not
  constrained by write-path rules. Builder authorization is still required.
- A separately approved builder invocation used `gpt-6-luna`, wrote the
  multiplication helper and tests in the local worktree, and reported
  BLOCKED after its test commands were denied. CLI reported 1.09 AI credits,
  one premium request and 16 API requests. No tests, candidate commit or
  GitHub writes followed; the job remains at build with uncommitted changes.
- The operator separately approved one orchestrator-run fixture check; all six
  tests passed. The builder report remains BLOCKED and the worktree remains
  uncommitted. Independent success does not by itself satisfy the existing
  builder-READY candidate guard or authorize a candidate.
- The operator approved offline implementation of runner-owned evidence, not
  another sandbox check or candidate. The alternative preserves the BLOCKED
  report and requires a separately authorized check plus an explicit operator
  attestation that inability to execute checks is the only blocker. Evidence
  is invalidated by changed inputs, including a subsequently injected marker.
  It does not replace exact-head checks or review. All 104 offline tests passed.
- After separate approval, the ignored sandbox runner files were refreshed and
  one runner-owned fixture check passed all six tests. The recorded evidence is
  bound to the current uncommitted worktree and verified builder report. No
  model call, marker injection, candidate or GitHub mutation followed.
- The operator subsequently approved the sandbox-only failure marker and one
  post-marker check. The marker was recorded, and all six fixture tests passed
  again with fresh evidence bound to the marked worktree. The changes remain
  uncommitted; no model call or GitHub write occurred.
- The operator approved local candidate commit
  `b755f9ddc5a2f4f15e986f4074e21369191ec4c9`; it contains the helper, tests
  and failure marker. The worktree is clean and publication has not started.
  An additional offline fix makes publication and the build-to-gate transition
  validate the committed runner evidence instead of requiring a fabricated
  READY report. All 106 offline tests passed; the refreshed sandbox runner
  verified the actual committed candidate evidence locally.
- With separate publication and verification approvals, the factory used
  `gh` to publish sandbox PR 7 at candidate
  `b755f9ddc5a2f4f15e986f4074e21369191ec4c9`. Its committed-head local gate
  passed six tests. The exact-head `factory-required-check` failed as intended
  because of the fixture marker; PR 7 remains draft and open, and the job is
  parked at needs-human. No retry, reviewer call or merge occurred.
- The operator separately approved a fresh retry and one intake invocation.
  Retry job `002-implement-integer-multiplication-in` returned ACCEPT using
  `gpt-6-luna`; CLI usage reported 0.38 AI credits, one premium request and
  seven API requests. The first direct dispatch command was not executable
  and launched nothing; invoking the same dispatcher via Python succeeded.
  The retry remains at intake; no spec, builder, retry PR or merge occurred.
- The operator approved routing, retry worktree creation and one specification
  invocation. The worktree is clean at the sandbox base; the spec was produced
  with verified `gpt-6-luna`. CLI usage reported 0.43 AI credits, one premium
  request and six API requests. The job remains at spec; builder and later
  actions have not been authorized.
- The operator approved one retry builder invocation. It used verified
  `gpt-6-luna`, wrote the multiplication helper and tests, and reported
  BLOCKED solely because its test commands were denied. CLI usage reported
  0.86 AI credits, one premium request and 12 API requests. Changes remain
  uncommitted; no independent retry check, candidate or publication occurred.
- The operator approved one runner-owned retry check and a conditional local
  candidate. The fixture and all five tests passed; the marker-free candidate
  is `cea742680ed0e70ebc5c8ee56c7740f8b888f8fd`, its worktree is clean and
  committed runner evidence verified. Publication has not started.
- The operator approved retry publication, checks and one independent review.
  Draft sandbox PR 8 is open at `cea742680ed0e70ebc5c8ee56c7740f8b888f8fd`.
  Its local fixture gate and exact-head GitHub required check passed; the
  independent `gpt-6-luna` reviewer returned PASS with verified exact-head
  input and report evidence. CLI usage reported 0.48 AI credits, one premium
  request and seven API requests. The separately approved opt-in reviewer
  report permission and blocked-builder gate-input binding passed 108 offline
  tests. Approver and merge remain unauthorized.
- The operator approved one technical approver invocation. Its verified
  `gpt-6-luna` decision was ESCALATE: it treated the earlier BLOCKED builder
  report as conflicting with later passing runner checks and applied the base
  profile's `auto_merge: false` escalation despite the nominated profile's
  technical-only override. CLI reported 0.63 AI credits, one premium request
  and seven API requests. The decision is preserved; no merge is authorized
  or permitted while it remains ESCALATE. The opt-in `decision.md` write rule
  passed 109 offline tests.
- After separate approval, the nominated approver instructions were clarified
  without directing a verdict and the original ESCALATE report was archived.
  One fresh verified `gpt-6-luna` assessment returned APPROVE for exact head
  `cea742680ed0e70ebc5c8ee56c7740f8b888f8fd`; CLI reported 0.75 AI credits,
  one premium request and ten API requests. Checks and review remain valid.
  PR 8 remains draft and open, and the original failing PR 7 remains open.
  No merge has been authorized.
- The operator separately authorized making PR 8 ready and merging its exact
  reviewed head. GitHub confirmed PR 8 merged at
  `cea742680ed0e70ebc5c8ee56c7740f8b888f8fd` (merge commit
  `da9e9d7d52226be8407ad277bfbdbf93da53a4b7`); issue 6 is closed. PR 7 remains
  draft and open with its intentional exact-head check failure. The retry job
  records `merged` and confirmed publication and merge.
- The supervised issue #9 proof completed one intentional failing-check attempt
  and one `gpt-6-luna` retry. PR 10 remains open and unmerged with its required
  check failed; retry job `004-implement-integer-subtraction` committed
  `cf7c5aa6109fb95691865c50e8cdf941a5553c11`, passed all 8 fixture tests and
  the exact-head required check, received independent review PASS and technical
  APPROVE, and merged as PR 11. The dashboard rendered PR 10 under Needs Human
  and PR 11 as merged, but the controller's dashboard evidence remains UNKNOWN
  because browser evidence is not integrated. The run reports 8 model
  invocations and 5,327,688,500 CLI-reported nano-credits (not an invoice).
  This supervised result does not clear the remaining Gate B readiness items,
  establish the separate `gpt-6.2-sol` model path, or authorize another live
  attempt.

### Quick Tasks Completed

| # | Description | Date | Commit | Directory |
|---|-------------|------|--------|-----------|
| 261221-imb | Apply Frontier review findings to Phase 1 planning artifacts | 2026-12-21 | 3431c3a | [261221-imb-apply-the-frontier-review-findings-to-ph](./quick/261221-imb-apply-the-frontier-review-findings-to-ph/) |
| 2 | Resolve Phase 1 frontier review findings | 2026-12-21 | d7f1f7d | — |
| 261221-o18 | Simplify reviewer to role-based shared environment | 2026-12-21 | — | [261221-o18-simplify-reviewer-to-original-factory-ro](./quick/261221-o18-simplify-reviewer-to-original-factory-ro/) |
| 261222-rnu | Expand exact run grant for guarded operations | 2026-12-22 | — | [261222-rnu-expand-the-exact-run-authority-grant-to-](./quick/261222-rnu-expand-the-exact-run-authority-grant-to-/) |
| 20261224-sanitized-readonly-inspection | Record one-time sanitized repository inspection | 2026-12-24 | — | [20261224-sanitized-readonly-inspection](./quick/20261224-sanitized-readonly-inspection/) |
| 261224-d41 | Record sanitized Phase 06 target-policy qualification | 2026-12-24 | — | [261224-d41-record-sanitized-phase-06-target-policy-](./quick/261224-d41-record-sanitized-phase-06-target-policy-/) |
| 261224-dhq | Record planned v0.2 target and failed PR-head check evidence | 2026-12-24 | — | [261224-dhq-record-planned-target-selection-and-exis](./quick/261224-dhq-record-planned-target-selection-and-exis/) |
| 8 | Add session-structure rules to copilot-instructions.md | 2026-12-30 | 990f465 | — |

### Roadmap Evolution

- Phase 6 edited: Edited Phase 06 goal, requirements, execution gates, and success criteria for local-first proof; HOST-01, HOST-02, and INTAKE-01 are deferred unmet.

## Deferred Items

| Category | Item | Status | Deferred At | Milestone |
|----------|------|--------|-------------|-----------|
| v0.2 | GitHub Actions host (HOST-01) | Planned; live acceptance blocked | Roadmap creation | v0.1 |
| v0.2 | Single-controller/multi-job coordination (HOST-02) | Planned; live acceptance blocked | Roadmap creation | v0.1 |
| v0.2 | Explicit jobs and issue-queue intake (INTAKE-01) | Planned; live acceptance blocked | Roadmap creation | v0.1 |

## Session Continuity

Last offline verification: 2026-12-31 (Phase 11 at `1eeffa6`, 1183 tests OK; phase verification `gaps_found`)
Last session: 2026-12-31T12:52:58.734Z
Stopped at: Phase 12 executed offline, not verified (gaps_found). Phase 11 is executed, not verified
Evidence: [Phase 11 verification](phases/11-single-host-controller-safety-and-operator-exits/11-VERIFICATION.md)
Resume file: .planning/phases/12-connected-nomination-intake-and-enforcement/12-CONTEXT.md

The frontier plan review flagged GSD's default commit behavior and a
confirmation-before-presentation ordering risk. The maintainer's
`approve_offline_03_01` receipt authorized only scoped local implementation
and fixtures. All 178 offline tests passed, including the parked first card,
final two cards, and wrong-PR contradiction in actual Chrome. The scoped
read-only view and report do not start or replay actions. No staged changes,
commits, GitHub calls or factory model calls were made.

Under `approve_offline_bounded_autonomy`, 03-03 added an opt-in driver with
persisted grant authority and protected approvals. All 193 offline tests
passed, including separate-process restart/no-replay fixtures and both v3
Chrome checkpoints. Rubber Duck cleared the offline implementation and the
follow-up hardening, not live execution. No staging, commits, factory model
calls, GitHub requests or sandbox activity occurred under this approval.

AV-T08 initially remained blocked. A separate local readiness approval
refreshed the private issue 12 checkout with the reviewed v3 toolkit. Its
tracked base remained clean and all eight fixture tests passed. Azure and
its telemetry hooks are not factory prerequisites.

The separately authorized prompt-free catalog check succeeded from that
checkout. The first `copilot` on PATH was 1.0.88 with auto-update disabled;
the check explicitly selected the installed 1.0.129 executable instead.
The account bound to `jasonpanggit` on `github.com` listed `gpt-6.2-sol`
after only ACP `initialize` and `session/new`. The CLI's non-session inventory
reported all 12 configured MCP entries disabled with per-process flags.
The CLI process received the reviewed telemetry opt-out; no global settings
changed. No model prompt, factory job, GitHub write or pilot was started.

The restricted probe verified catalog availability, not sponsorship or
billing permission. For the later issue 12 grants the maintainer confirmed
seat use and a 100 AI-credit pause threshold between role starts, not a
hard cap. A private pinned launcher applied the reviewed restrictions to
the actual model-probe and worker invocations. Confirm the restrictions,
permissions and limits again for any new grant; the prior approval does not
transfer.

### Live pilot and recovery boundary

An independent readiness review exposed a Copilot OAuth credential in tool
output; no PAT was found in that output. After GitHub accepted the targeted
revocation request, the maintainer confirmed revocation and reconnection.
An allowlisted account check verified the intended GitHub CLI identity.
Do not reopen, copy, or forward the raw incident result.

The first separately authorized issue 12 run stopped before creating a job:
the sanitized launch omitted the bundled Git's HTTPS helper directory. The
separately approved replacement pinned the transport tools and retained
only the verified helper path. It passed preflight, created the job,
completed intake/specification/build, and resumed after exact protected
receipts. The published [sandbox draft PR 13](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/13)
was verified open and unmerged with the required check failing on its exact
head. The driver stopped before confirming build-to-gate: the live branch
matched the candidate, but the base-only checkout had no local tracking
ref for the branch. The driver did not verify the first dashboard
checkpoint, start the retry, or request a merge in that run.

The nominated gate now reads the exact branch and commit directly from
origin. The ordinary gate path is unchanged. All 195 offline checks passed,
including single-branch acceptance, rejection of stale tracking refs,
transport-error sanitization, and the offline browser suite. Independent
Rubber Duck review found no blocking issue. Neither prior run, claim,
checkout nor draft was changed by the fix. Do not replay the blocked step
or substitute manual PR evidence for the missing driver checkpoint.
Any new live attempt needs separately authorized readiness work, a fresh
eligible nomination, independent review and an exact new Gate B receipt.

The maintainer separately authorized preparation only. A fresh [sandbox
issue 14](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/14)
and owner-only base-only checkout were prepared for the same clamp fixture.
Read-only checks confirmed the expected account, exact issue, pinned base,
required check and protected-branch settings. The fixture check and seven
fake-launcher tests passed. A real non-session inventory confirmed all 12
connectors disabled. Independent review confirmed the revised grant delta;
the exact reviewer profile is now pinned in the fresh checkout, with no
dependency on the held run. The production readers verified both the raw
grant digest and the separate per-file evidence digest. No Gate B receipt,
run claim, model prompt, job, branch push or PR was created during preparation.

After the exact Gate B decision, the issue 14 driver completed preflight and
the three first-attempt model roles. Two checks-only receipts covered the
snapshots before and after the intentional marker. The individually approved
[first draft PR](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/15)
is open and unmerged. The corrected single-branch transition and committed
local gate passed, the required GitHub check failed as intended on the exact
head, and the driver parked the job and recorded the first actual browser
checkpoint as PASS. The maintainer then separately authorized the clean
retry, its exact local check, publication, and ready/merge. The driver
confirmed the [retry merge](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/16)
on the reviewed head; the first draft remains open and unmerged. Both
scenarios and both actual browser checkpoints are PASS. The complete
record contains 36 confirmed operations, seven protected receipts and
eight `gpt-6.2-sol` role invocations, reporting 66.28974 AI credits. No
unattended restart or recovery of an uncertain remote write was exercised.

The maintainer approved separate offline recovery slices and a combined
synthetic publication proof. The combined push, draft, ready and merge proof
passed offline; the live runner has not adopted it. No approval for a new
live run, remote mutation or factory model invocation follows from that work.

Continuation correction: when the next authorized action requires an operator
decision, present the bounded recommendation and structured approval form in
the same turn rather than ending with an unasked approval request. Continue
within approved scope without a new prompt; keep Gate A and Gate B distinct.

The maintainer approved offline evidence qualification for push, draft,
ready and merge. The synthetic evidence-only prototype and factory checks
passed; independent review findings were addressed and re-reviewed. All
prototype outcomes remain blocked, and no live behavior or automatic
recovery is established. The live runner remains unchanged. This approval
does not authorize GitHub calls, sandbox access, model calls, or a live run.

The maintainer approved offline nominated-runner uncertainty hardening.
Started push, draft, ready and merge operations are surfaced as unconfirmed;
started intents are flushed before writes, and unconfirmed state blocks
advancement and replay. Missing or unreadable numbered jobs block discovery.
Offline checks, including a competing-publisher lock test, passed; independent
review findings were addressed. This does not establish remote recovery.
Successful confirmation saves do not receive the extra intent flush, and
concurrent creation of distinct jobs is not coordinated by the per-job lock.
Failed retry attempts still have no supported automatic recovery path.

The maintainer approved offline job-creation race hardening under Gate A.
Creation now serializes duplicate/capacity checks and allocation with a
nonblocking factory-level lock. Retry performs the failed-check, issue and
operator preflight before that lock, releases its job lock, then reloads and
compares the persisted job record before creating a retry. Creation reuses the
validated issue and operator snapshots rather than making network reads while
holding the lock. Process tests force contention inside the locked allocation
section and cover same-issue, capacity, create/retry, partial-state and
cross-job lock behavior. The full offline suite passed 261 tests, and an
independent review found no blocking issues; its follow-up test and
documentation findings were addressed. These local locks require a qualified
POSIX filesystem, remote preflight snapshots can become stale, and this work
does not establish remote recovery. No GitHub, sandbox, model or other live
activity was performed or authorized.

The maintainer approved a separate offline Gate A for durable confirmation
persistence. After verifying push/publication or ready/merge outcomes, the
runner now atomically saves and flushes the job record and containing directory
before reporting success. Synthetic tests verify both file and directory
flushes and that a flush failure suppresses the success message. The full
offline suite passed 263 tests. A flush failure can follow a successful remote
action, so the result still requires inspection and is never automatically
replayed; filesystem and hardware durability limits remain. No live GitHub,
sandbox or model action was performed or authorized.

The maintainer approved a documentation-only Gate A update after requesting
autonomous handling where safe. A fresh prompt-free Copilot CLI ACP check
advertised `gpt-6.2-sol` without selecting a model or sending a prompt. Read-only
GitHub checks matched the planned operator `jasonpanggit`, reported sandbox
admin access, and confirmed its required PR/check protection, administrator
enforcement, disabled force pushes/deletions, merge commit availability,
disabled auto-merge, zero required GitHub approvals, and no matching branch
rules. The checks do not establish that the Copilot model list used the same
account or sponsoring organization, verify exact credential scopes for future
writes, or authorize usage or another live run. Gate B remains closed.
