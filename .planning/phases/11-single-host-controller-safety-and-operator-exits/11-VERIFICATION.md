---
phase: 11-single-host-controller-safety-and-operator-exits
verified: 2026-12-31T06:30:00Z
status: gaps_found
score: 2/5 must-haves verified
covered_files:
  - ".github/agents/factory-builder.agent.md"
  - ".github/skills/factory/SKILL.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-01-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-01-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-02-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-02-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-03-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-03-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-04-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-04-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-05-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-05-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-06-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-06-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-07-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-07-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-08-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-08-SUMMARY.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-09-PLAN.md"
  - ".planning/phases/11-single-host-controller-safety-and-operator-exits/11-09-SUMMARY.md"
  - "README.md"
  - "factory/bin/_controller_claim.py"
  - "factory/bin/_dashboard_proof.py"
  - "factory/bin/_effect_checkpoint.py"
  - "factory/bin/_intake_admission.py"
  - "factory/bin/_nominated_executor.py"
  - "factory/bin/_nominated_git_guard.py"
  - "factory/bin/_nominated_runner.py"
  - "factory/bin/_nominated_validation.py"
  - "factory/bin/_nomination_store.py"
  - "factory/bin/_proof_cli.py"
  - "factory/bin/_recovery_gate.py"
  - "factory/bin/_retry_budget.py"
  - "factory/bin/_safety_state.py"
  - "factory/bin/dispatch"
  - "factory/bin/gate"
  - "factory/bin/job"
  - "factory/dashboard.html"
  - "tests/controller_fixtures.py"
  - "tests/real_home_guard.py"
  - "tests/test_capacity_safety.py"
  - "tests/test_controller_claim.py"
  - "tests/test_controller_enforcement.py"
  - "tests/test_controller_plumbing.py"
  - "tests/test_controller_session.py"
  - "tests/test_disposition_integration_offline.py"
  - "tests/test_factory.py"
  - "tests/test_nominated_grant.py"
  - "tests/test_nominated_integration.py"
  - "tests/test_nominated_runner.py"
  - "tests/test_nomination_queue.py"
  - "tests/test_nomination_run.py"
  - "tests/test_nomination_store.py"
  - "tests/test_nomination_tracer.py"
  - "tests/test_operator_exits.py"
  - "tests/test_retry_budget.py"
  - "tests/test_safety_defects.py"
  - "tests/test_safety_state.py"
  - "tests/test_write_recovery.py"
covered_digest: "v4:sha256:f7c894b338aac3012cd1b6fb1a3de023305994e21f54b88a7eed460f3f4ca45f"
behavior_unverified: 0
overrides_applied: 1
overrides:
  - must_have: "While one controller acts on a target, a second one from any checkout, on an ordinary or a nominated run, defers without launching a model or changing job, pull-request, check or merge state; with safety state lost or unreadable, every acting command stops."
    reason: "Gate A exceptions: ordinary agent launches and the orchestrator's and builder's GitHub writes are controlled by instruction only; nomination preflight (with model probe) runs with a lost ledger; verify-* steps run with no safety state; limits listed in 11-09-PLAN.md (gate, dispatch and runner lease check no origin; proof harness and runner init/view/prepare unguarded)."
    accepted_by: "maintainer (Gate A form, STATE.md 'Gate A — Phase 11')"
    accepted_at: "2026-12-30"
  - must_have: "SC5 (OPER-02) and 11-08 truth: the operator can abandon an interrupted or stuck job by a logged action; every stuck state has a logged, approved way out"
    reason: "Accepted named limit (review finding 5): retired records are keyed by job id alone, so the second of two jobs with the same id and different issues cannot be abandoned. A fix needs a different retired-record identity."
    accepted_by: "maintainer (form answer accept_limits)"
    accepted_at: "2026-12-31"
  - must_have: "SC5 (OPER-02): abandon retires the job and branch identities; a late result from the old job cannot advance any other job"
    reason: "Accepted named limit (review finding 3): an approved reset warns and does not carry a retired record it cannot read, so that job id and branch can be used again."
    accepted_by: "maintainer (form answer accept_limits)"
    accepted_at: "2026-12-31"
gaps:
  - truth: "SC3 (HOST-05): each in-flight effect is confirmed by read-back or stays UNKNOWN"
    status: partial
    reason: "Reproduced. write_once marks pr-merge 'confirmed' on exit 0 with no read-back. A queued merge (exit 0, PR still open) is recorded confirmed, although job merge itself then reads the PR and finds it is not merged."
    artifacts:
      - path: "factory/bin/job"
        issue: "write_once (line 734) sets state 'confirmed' for every exit 0, including pr-merge; cmd_merge only checks pr_state afterwards (line 1773)"
    missing:
      - "Keep pr-merge 'intended' until a read-back shows the PR merged at the expected head and base; reconcile must report it UNKNOWN until then"
  - truth: "SC4 (OPER-01): the clear is refused while any of the named jobs has an unconfirmed effect"
    status: failed
    reason: "Reproduced (same root cause). With a merge still queued, job clear-pause succeeded and removed a pause naming that job. job abandon then listed no UNKNOWN effect."
    artifacts:
      - path: "factory/bin/job"
        issue: "unsettled_for_clear and unknown_outcomes trust the 'confirmed' entry"
    missing:
      - "Fix the SC3 gap and add a test: queued merge, then clear-pause is refused and abandon reports the effect UNKNOWN"
  - truth: "SC5 (OPER-02) and 11-08 truth: the operator can abandon an interrupted or stuck job by a logged action; every stuck state has a logged, approved way out"
    status: failed
    reason: "Reproduced (review finding 5, open). A job whose id is already retired for another issue cannot be abandoned. A pre-state job in that position cannot be advanced either, holds the only slot and blocks controller-release. No logged way out remains."
    artifacts:
      - path: "factory/bin/job"
        issue: "cmd_abandon refuses: 'the retired record of <id> names another issue' (line 2872)"
      - path: "factory/bin/_controller_claim.py"
        issue: "retired records are keyed by job id alone"
    missing:
      - "Key retired records so that two jobs with the same id and different issues can both be retired (or another logged exit for the second)"
  - truth: "SC5 (OPER-02): abandon retires the job and branch identities; a late result from the old job cannot advance any other job"
    status: failed
    reason: "Reproduced (review finding 3, open). A damaged retired record is recovered only by the approved reset, which drops it with a warning. A new job then needed no allow-new and got the same job id and branch name as the abandoned one (job folder absent)."
    artifacts:
      - path: "factory/bin/_controller_claim.py"
        issue: "carry_retired (line 996) skips an unreadable record entirely, although its id (witness) is still known"
      - path: "factory/bin/job"
        issue: "cmd_state_setup only warns (line 1383)"
    missing:
      - "Keep the id and branch retired, and the issue held, across a reset when the record cannot be read; or an explicit maintainer acceptance"
deferred:
  - truth: "OPER-02: the issue can then be nominated again under new job and branch identities"
    addressed_in: "Phase 12"
    evidence: "Phase 12 SC1: 'a new comment can nominate the issue again after its job ends or is abandoned, under new job and branch identities'"
  - truth: "Abandon settles the nomination-store record (review finding 7; no store is reachable today)"
    addressed_in: "Phase 12"
    evidence: "Phase 12 connects nomination intake and carries the same SC1; configure_gate has no caller in Phase 11"
---

# Phase 11: Single-Host Controller Safety and Operator Exits — Verification Report

**Phase Goal:** Only one controller at a time acts on a target on this machine and account, an interruption never leads to a blind replay, and the operator has a logged way out of every pause or stuck job.
**Verified:** 2026-12-31 (at `d91e30a`; code unchanged since `daf5202`)
**Status:** gaps_found
**Re-verification:** No — initial verification

## Summary

The controller claim and its enforcement work offline as built. The goal is **not** fully achieved:

- A queued merge is recorded as confirmed without a read-back, and a pause naming that job can be cleared.
- One stuck state has no logged way out.
- The documented reset can drop a retired identity.

Each was reproduced in temporary checkouts with a temporary HOME and fake `gh`. The first needs
`auto_merge: true` (the default is false) and a merge queue. The other two need unusual state. They are
narrow, but the criteria say "each", "any" and "every". The maintainer may accept any of them by name; none is
covered by the Gate A exceptions.

## Goal Achievement

### Observable Truths (ROADMAP success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | A second controller defers; lost or unreadable state stops every acting command | PASSED (override) | `job` main, `gate`, `dispatch` and the runner lease hold `controller_command` / `controller_run_lease`; `route` goes through `job`. Command lock, holder, checkout and code digest are checked in `_enter_controller`. Tests `test_a_second_session_and_no_session_are_refused_everywhere` and `test_lost_state_stops_every_command` pass. The rest is the accepted Gate A exceptions. |
| 2 | Concurrency bounded, default one; job-local failure leaves others; shared failure pauses all | ✓ VERIFIED | `config.json` `concurrency: 1`; `require_slot` on create and on the waiting-to-running moves. Tests `test_a_job_waiting_on_a_person_does_not_stop_another` and `test_a_shared_pause_refuses_everything_but_the_ways_out` pass. |
| 3 | No takeover until the old process is ruled out; read-back or UNKNOWN; no blind replay; retry limit survives restart | ✗ FAILED (partial) | Takeover (approval, no command or child running), builder resume check and persisted retry limit pass their tests; no time or process-id release found in the claim. A queued `pr-merge` is recorded confirmed without read-back. |
| 4 | Logged clear, refused while any named job has an unconfirmed effect | ✗ FAILED | Multi-job clear tests (`ClearPauseTests`) pass. With a merge still queued, `clear-pause` returned 0 and cleared the pause. |
| 5 | Logged abandon frees slot and issue hold and retires identities; late results cannot advance another job | ✗ FAILED | The normal path passes (`AbandonTests`, `MissingJobTests`). Fails for findings 3 and 5 below. |

**Score:** 2/5 truths (1 by override, 1 verified; 0 present but behaviour-unverified)

SC2 note: in ordinary runs the only producer of a shared pause is a contradicting read-back
(`report_contradiction`); lost state refuses directly. Nominated-runner contradictions record no shared pause.
A job with an unknown write keeps the slot, so at concurrency 1 the next job waits (planned, P-05).

### Reproductions (this verification)

Each used the real `job` command of a temporary checkout through the fixtures of
`tests/test_controller_enforcement.py`, run from an inline script; no repository file was added.

| Finding | Steps | Observed |
|---------|-------|----------|
| Queued merge | approve a job; fake queue; `job merge`; write a pause naming the job; `clear-pause` | writes `branch-push`, `pr-ready`, `pr-merge` all `confirmed`; `shared pause cleared`; rerun refuses "not merged yet" without resending; `reconcile` says "reconciled"; `abandon` lists no UNKNOWN effect |
| Review 5 | abandon job for issue 7; make the same id a pre-state job for issue 8 (stands in for a second checkout); `abandon` | abandon: "names another issue"; advance: "can only be abandoned"; `controller-release`: "jobs hold a slot"; `create 8` and `create 7` refused |
| Review 3 | abandon; damage the retired record; remove the job folder; approved reset; `create 7` | reset warns "not carried over"; `create 7` succeeds with no `allow-new` and returns the same id `001-add-thing-7` |
| Review 6 | kill `job advance … needs-human` after the PR comment; `reconcile`; rewrite `decision.md`; advance again | two PR comments sent |
| `daf5202` | retired record present, job stage unchanged, PR merged | `queue` does not move it; `merge`, `sync`, `reconcile`, `controller-check` refuse "job is retired" |

Reading the code, not run: with a reused branch name, `advance … gate` looks the pull request up by head branch
(`factory/bin/job`, line 1109), so an old open pull request could be adopted by the new job. With the job folder
still present in the same checkout, `create` stays refused.

### Open review findings and the last fix

| Review # | Effect on the phase |
|----------|---------------------|
| 3 | **Gap** (SC5, OPER-02) |
| 5 | **Gap** (SC5, OPER-02, goal "every stuck job") |
| 9 (effect call-site scan misses `write_once`) | Warning. Test coverage only; all ordinary GitHub write sites I found go through `write_once` |
| 10 (home guard does not cover child processes) | Warning. "0 real-home fallbacks" speaks for the test process only |
| `daf5202` (unchecked fix) | Checked here: inspection, its test `test_an_interrupted_abandon_leaves_only_abandon`, and the reproduction above. No defect found |
| 6 (second comment or merge after interrupted escalation) | Warning, needs a maintainer decision. No unconfirmed write is resent, so I do not rate it a blind replay; disclosed in README, not accepted at Gate A |
| 7 | Deferred to Phase 12 |
| 8 (no origin check in `gate`, `dispatch`) | Accepted at Gate A |

README discloses the queued-merge behaviour but not that a pause can then be cleared. It is not a Gate A exception.

### Required Artifacts and Key Links

`verify.artifacts`: all artifacts declared by the nine plans pass. `verify.key-links` reports most links as
"Target not referenced in source" because Python imports use module names, not paths. I checked the imports and
calls in source: `job`, `gate`, `dispatch` and the runner import and call the controller check; `job` calls
`take_over_or_release`, `record_retired`, `clear_barrier`, `close_intents`, `report_failure` and
`OrdinaryRetries`; the fixtures call `start_session` / `adopt_session`. All WIRED.

Level 4 (data flow): not applicable beyond the dashboard's abandoned stage, which reads job records.

### Behavioral Spot-Checks

| Check | Result | Status |
|-------|--------|--------|
| Targeted unittest classes and cases (boundary, retry, builder check, write intent, clear, abandon, missing job, release) | 71 passed (one further "error" was a class name I mistyped) | ✓ PASS |
| `TakeoverCommandTests`, `PreviousCheckoutTests` | 25 passed | ✓ PASS |
| `11-test-edit-gate.py` | "ok, 14 of 14 files changed" | ✓ PASS |
| Full guarded suite | Not rerun. Reported at `daf5202`: 1183 OK, 0 real-home fallbacks, 1187 s | not independently observed |

Probe execution: no `probe-*.sh` declared. The lock check was not run.

### Requirements Coverage

All five IDs are claimed by plans; none is orphaned. No requirement or roadmap item was marked.

| Requirement | Verdict | Evidence |
|-------------|---------|----------|
| HOST-03 | Met offline, with the Gate A exceptions | SC1. Ordinary agent launches are not enforced by code |
| HOST-04 | Met offline | SC2 |
| HOST-05 | **Not met** | SC3 queued merge; review 6 to be decided |
| OPER-01 | **Not met** | SC4 |
| OPER-02 | **Not met**, and not acceptable before Phase 12 in any case | SC5 (reviews 3 and 5); nominate-again is Phase 12 |

HOST-06 (not in this verification's scope) depends on the same enforcement and carries the same exceptions.

### Anti-Patterns

No `TBD`, `FIXME`, `XXX`, `TODO` or `HACK` in lines this phase added to `factory`, `scripts`, `tests`,
`README.md` or `.github`.

| Item | Severity |
|------|----------|
| Suite took 1187 s at `daf5202` against a 1200 s CI job limit | ⚠️ Warning: CI may time out |

### Prohibitions (judgment tier; my judgement is not authoritative)

All carry **unverified-prohibition — human review recommended**. No violation found.

| Prohibition | Judgement |
|-------------|-----------|
| No release or transfer because of time, dead pid or missing heartbeat | Holds by inspection |
| Token stored only as digest, printed only by claim or takeover | Holds by inspection |
| Token and nonce not added to `gh`, `git`, checks, probe or role environments | Holds; `doctor` and the proof harness inherit them (disclosed) |
| Lost claim record never recreated; unreadable job never read as "no unfinished work" | Holds by inspection |
| Abandon and clear close, delete and remove nothing on GitHub; clear repairs no state | Holds by inspection |
| Approval statements not presented as verified | Holds (`attested, not verified`) |
| Non-zero exit, timeout or absent read-back never taken as "not sent" | Holds. The queued-merge gap is the reverse error (exit 0 taken as done) |
| No test passes by patching out the controller check | No such patch found by search |
| Docs do not claim ordinary spawns are enforced, or fakes prove GitHub or Linux | Holds in README and the skill sections read |

### Human Verification Required (in addition to the gaps)

1. **Linux lock semantics and Python 3.10.** Run the lock check and suite there. NOT RUN; macOS does not prove it.
2. **CI.** Confirm the job finishes within its limit. NOT RUN.
3. **Real GitHub behaviour** (read-back, `gh pr merge` with a queue). Needs a separate Gate B. Fakes do not prove it.
4. **Orchestrator follows the skill** (`controller-check` before every spawn and write; no builder rerun on resume). Instruction only; never exercised.

### Gaps Summary

Two root causes need code or an explicit maintainer acceptance:

1. **Exit 0 from `gh pr merge` is treated as confirmation** (SC3, SC4; HOST-05, OPER-01).
2. **Retired identities are keyed by job id alone and can be dropped by a reset** (SC5; OPER-02).

To accept one instead of fixing it, add an entry under `overrides:` with the truth text from `gaps:`, a specific
`reason`, `accepted_by` and `accepted_at`. Only the maintainer can do that. Review finding 6 also needs a
maintainer decision.

---

_Verified: 2026-12-31T06:30:00Z_
_Verifier: the agent (gsd-verifier)_

## Addition 2026-12-31, after this report (written by the orchestrator, not the verifier)

- **SC3 and SC4 gaps (queued merge):** fixed in `1eeffa6`: a merge is confirmed only by reading the pull
  request back. One test reproduces the clear-pause case. Full guarded suite: 1183 tests OK, 0 real-home
  fallbacks, 1135 s; edit gate 14 of 14. **Not re-verified or independently reviewed**, so the verdicts above
  are left as written.
- **SC5 gaps and review finding 6:** the maintainer answered `accept_limits` to a form naming the same-id
  abandon limit, the reset with a damaged record and the second comment after an interrupted escalation. The
  two SC5 entries are under `overrides:`. The status and score above were not recomputed.
- No requirement is accepted or ticked by this.
