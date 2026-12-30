---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 04
subsystem: infra
tags: [python-stdlib, write-intent, read-back, retry-limit, takeover, safety-state, tdd]

requires:
  - phase: 11-single-host-controller-safety-and-operator-exits
    provides: controller command and command state (11-01), takeover resume flag (11-02), abandon and clear (11-03)
  - phase: 08-offline-intake-controller-safety
    provides: shared pause (`report_failure`) and the unwired retry budget
provides:
  - "`job` functions write_once and cmd_reconcile (no running command calls either yet)"
  - "job field `writes`; comment line `<!-- factory-write: id -->`"
  - "`OrdinaryRetries` in `_retry_budget.py`, limit 2, files `retry/o-<job>.json`, witness `o-<job>`"
  - "D-09 takeover builder check in `advance` and reconcile; `resume_check.passed`"
affects: [11-05, 11-06, 11-07, 11-08, 11-09]

actuals:
  tokens: 15320
  tasks: 2
  commits: 4
commits: 4
plan_head_before: 8fe10b78075d2e0d14fdcd0ad16a62ac933b96ee
plan_head_after: a5578d06551ac4d0e34a9af92cc091f975a9628a

tech-stack:
  added: []
  patterns:
    - "Intent saved before the send; only the loaded copy of the job is saved mid-transition"
    - "An absent read-back is unknown, never proof that nothing was sent"

key-files:
  created:
    - tests/test_write_recovery.py
    - .planning/phases/11-single-host-controller-safety-and-operator-exits/11-04-SUMMARY.md
  modified:
    - factory/bin/job
    - factory/bin/_retry_budget.py
    - .github/agents/factory-builder.agent.md
    - tests/test_retry_budget.py

key-decisions:
  - "Any write state other than not-sent or confirmed counts as unconfirmed"
  - "A flagged build job whose PR is already merged on GitHub still moves to merged"
  - "write_once and cmd_reconcile refuse nominated jobs"

requirements-completed: []

duration: 33min
completed: 2026-12-31
status: complete
---

# Phase 11 Plan 04: Write Recovery Summary

**An ordinary job's GitHub write can be recorded before it is sent and settled only by read-back; unsent writes retry at most twice, and a job flagged by a takeover reaches gate only on pushed READY evidence.**

`advance` and `cmd_merge` do not send through `write_once` yet, and `main()` does not dispatch `reconcile`. Plan 11-08
connects both. The builder check in `advance` is live for any job that carries `resume_check`.

## Performance

- **Duration:** about 33 min, of which one wide test run took 14 min
- **Started:** about 2026-12-30T18:27Z
- **Tasks:** 2
- **Source and test files changed:** 5

## Platform

macOS 27.3.1, arm64, Python 3.14.7, git 2.56.1, in temporary directories.
**Linux: NOT RUN. Python 3.10: NOT RUN.**

## Task Commits

1. **Task 1: an interrupted write is read back, never resent** - `8e286f1` (test, RED), `f749a97` (feat)
2. **Task 2: retry limit and takeover builder check** - `a57d4ec` (test, RED), `a5578d0` (feat)

## Verification

Every run had `HOME` set to a new temporary directory.

| Command | Observed |
|---------|----------|
| Baseline, eight modules, before any change | 412 ran, OK |
| Task 1 verify (four modules), at `f749a97` | 138 ran, OK |
| Task 2 verify 1 (seven modules), `a5578d0` content | 283 ran, OK |
| Task 2 verify 2 (`git diff --exit-code ... 0fd18d1 -- tests` without the two approved files) | exit 0, no output |
| `grep -c 'expected = \["_retry_budget"\] if path.name == "job" else \[\]' tests/test_retry_budget.py` | 1 |
| `grep -c "for the current round" .github/agents/factory-builder.agent.md` | 1 |
| Every `tests/test_*.py` except `test_phase_loop`, at `a5578d0`, under the guard below | 51 modules, 1110 ran, OK |

**Guard for the wide run:** `pwd.getpwuid` returned a missing home, and a child process started with an environment
without `HOME` got that missing path. It recorded 4 lookups without `HOME` and 30 such children; the path was never
created. A separate run of `test_write_recovery` under the guard recorded none. 11-03 reported 13 children; the
difference was not investigated. `test_phase_loop` was NOT RUN (it starts a shell without `HOME`). Plan 11-08 still
owes the full suite.

## TDD Gate Compliance

RED then GREEN commits exist for both tasks. Task 1 RED: 18 tests, 5 failures and 38 errors, mostly `KeyError` on
functions that did not exist, so not per-assertion failures. Task 2 RED: 31 tests, 18 failures and 6 errors, mostly
"Refused not raised". One Task 1 test of mine was corrected in the GREEN commit: it expected the fake to see no push
call, but the Git guard sits inside `run()`, so the unchanged origin is the proof.

## Existing-test edits

Only D-11 in `tests/test_retry_budget.py`, exactly as written in the plan. Its module docstring still says no module
under `factory/bin` imports the budget; that line is outside the approved edit and is now out of date.

## Deviations from Plan

**1. [Rule 2 - Missing critical] One definition of "unconfirmed" everywhere**
- Extending `unconfirmed_operation` alone would leave `unconfirmed_write`, `cmd_queue` and `unknown_outcomes`
  counting only `intended`, so a damaged state would pass them. All four now treat anything but `not-sent` or
  `confirmed` as unconfirmed.
- `unknown_outcomes` adds the operation row only for nominated jobs; otherwise an ordinary write was listed twice.
- **Commit:** `f749a97`

**2. [Rule 2 - Missing critical] Nominated jobs are refused**
- `write_once` and `cmd_reconcile` refuse them. This keeps the written `CALL_SITES` reasons for `comment` and `label`
  true. The scan flagged no new function, so `_effect_checkpoint.py` (listed in the plan) is unchanged.
- **Commit:** `f749a97`

**3. [Rule 2] The builder check is stricter than the text**
- The open pull request must not be from a fork, and must be the job's recorded one when there is one.
- **Commit:** `a5578d0`

**4. Smaller choices**
- For branch writes the previous head is read before the intent. If origin cannot be read, nothing is recorded or sent.
- The retry name is the kind plus a digest of transition, kind, target and value. The count file has no genesis header.
- **Commits:** `f749a97`, `a5578d0`

## Plan statements that need qualifying

- **D-09 truth "moves on only if ...":** `build -> merged` is still allowed for a flagged job. The PR is then merged on
  GitHub, and refusing would make `job queue` fail on it.
- **HOST-04 adjacency "a job with an unknown effect keeps [its slot]":** true for a job that had a slot. A
  `needs-human` or `needs-info` job whose resume label removal is unconfirmed is still waiting on disk and holds none.
  It passes `require_slot` again when the transition is repeated.

## Limits

- A retry count is never reset. A later, identical write (same transition, kind, target and value) shares it; once it
  is used up, that write is refused and abandon is the way out.
- Any takeover of a job in `build` whose builder had not finished the current round, including one never started,
  leaves only abandon (D-09 as decided).
- An `OSError` from the send counts as "not started", as the plan says. One raised after the child started would be
  misread; none is expected on POSIX.
- `gh pr merge` exit 0 counts as merged, as `cmd_merge` does today. With a merge queue that may not hold.
- A push read-back that finds a later legitimate head (for example a branch update made on GitHub) is a contradiction
  and pauses every job.

## Unverified

- No GitHub was used. The `gh` JSON shapes, including whether `view --json comments` returns every comment, come from a
  fake. A missing item reads as unknown, so an error there blocks and does not resend.
- No removed-check (mutation) runs were done.

## Concerns for later plans

- **11-08, branch delete:** `cmd_merge` and reject ignore a failed `git push --delete` today. Through `write_once`, a
  delete that fails while the branch still exists (a protected branch) holds the job, also after its PR is merged, and
  reconcile cannot confirm it. Decide whether branch delete stays best effort.
- **11-08, `advance`:** take the `before` copy before any mutation, with a function-local `import copy`, because tests
  execute an AST copy of `advance`.
- **11-08, wiring:** run `reconcile` as the controller command named `reconcile` (it is pause exempt) and call
  `require_job`. `controller-check` now reports an intended write as "`<kind>` outcome is unconfirmed".
- **11-09:** state the limits above where HOST-05 is claimed.

## Threat Flags

None beyond the plan's threat model.

## Known Stubs

None.

## User Setup Required

None. `job state-setup`, a reset and the lock check were not run against the real HOME.

## Next Phase Readiness

11-08 can connect `write_once` and `cmd_reconcile`. HOST-04 and HOST-05 stay open until then.

## Self-Check: PASSED

The files listed under key-files exist, and commits `8e286f1`, `f749a97`, `a57d4ec` and `a5578d0` are ancestors of
HEAD.
