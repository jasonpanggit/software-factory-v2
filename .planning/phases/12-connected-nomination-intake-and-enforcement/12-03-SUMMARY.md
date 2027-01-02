---
phase: 12-connected-nomination-intake-and-enforcement
plan: 03
subsystem: infra
tags: [python-stdlib, nomination-intake, cutoffs, queue-order, abandon, cross-checkout]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-02: intake-next, admit, session cmd_create, owner notes, owner_jobs"
provides:
  - "`_nominated_runner.issue_cutoff` and `note_cutoff`; state note `intake/i-<issue>.json`"
  - "`NominationStore(..., queue_behind_waiting=)`, `mark_job_terminal(..., issue=, unknown=)`, disposition `abandoned-unknown`"
  - "`job reject-intake <approval>`; approval action `reject-intake`"
  - "`nomination_gate(..., reopen=, session=)`; a session admission may name one finished unmarked job"
  - "Abandon of a job whose admitting checkout is gone, recorded as UNKNOWN"
affects: [12-05, 12-08, 12-09, 12-10, 12-11]

actuals:
  tokens: 18656   # chars/4 over `git diff 9c1d48b..973beac` (74624 bytes)
  tasks: 3
  commits: 5
commits: 5
plan_head_before: 9c1d48b82e5a9a89f9a172dc1a52fad63e73f929
plan_head_after: 973beac5dfb79d75d55bf41fb9a7ce11d12a3e3e

tech-stack:
  added: []
  patterns:
    - "A comment starts or resumes work only when newer than every cutoff by more than the skew margin"
    - "Tests run `job` with a moved clock (`IntakeCase.job_at`) instead of editing stored times"

key-files:
  created:
    - tests/test_intake_receipt.py
  modified:
    - factory/bin/job
    - factory/bin/_nominated_runner.py
    - factory/bin/_nomination_store.py
    - tests/intake_fixtures.py
    - tests/test_intake_tracer.py

key-decisions:
  - "The end time of a readable finished job replaces its store record's `terminal_at` in the cutoff"
  - "A finished marked job is saved durably by `save()`, so its record is settled at once"
  - "A failed re-fetch counts as deletion only when a complete listing no longer has the comment"

requirements-completed: []  # Plan lists INTAKE-02 to INTAKE-05. The dispatch forbids ticking; none is accepted.

coverage:
  - id: D1
    description: "Only a comment newer than the previous end, abandonment, rejection or pause starts or resumes work"
    requirement: INTAKE-04
    verification:
      - kind: integration
        ref: "tests/test_intake_receipt.py#CutoffTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Queue order holds, waiting entries never expire, and an entry that no longer validates is closed"
    requirement: INTAKE-05
    verification:
      - kind: integration
        ref: "tests/test_intake_receipt.py#QueueOrderTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "reject-intake closes a queued entry or a resume candidate"
    requirement: INTAKE-02
    verification:
      - kind: integration
        ref: "tests/test_intake_receipt.py#RejectTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "A finished unmarked job is reopened only when the approval names it"
    requirement: INTAKE-04
    verification:
      - kind: integration
        ref: "tests/test_intake_receipt.py#ReopenTests"
        status: pass
    human_judgment: false
  - id: D5
    description: "A job of a gone checkout has a logged abandon that records UNKNOWN; a readable owner refuses it"
    requirement: INTAKE-04
    verification:
      - kind: integration
        ref: "tests/test_intake_receipt.py#GoneCheckoutTests"
        status: pass
    human_judgment: false
  - id: D6
    description: "Limits, a second checkout, repeats, a crash between records and a shared pause"
    requirement: INTAKE-03
    verification:
      - kind: integration
        ref: "tests/test_intake_receipt.py#LimitTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_receipt.py#RepeatTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_receipt.py#SharedStoreTests"
        status: pass
    human_judgment: false
  - id: D7
    description: "An issue with two or more finished unmarked jobs cannot be reopened"
    verification: []
    human_judgment: true
    rationale: "D-11 says the form names the finished job; it does not say what naming one of several does."

duration: 51min
completed: 2026-12-31
status: complete
---

# Phase 12 Plan 03: Receipt Rules Summary

**On an activated temporary account, only a comment newer than the last end, abandonment, rejection or pause starts work; the queue cannot be overtaken or wedged; and a job of a gone checkout can be abandoned as UNKNOWN. Nothing activates.**

## Performance

- **Duration:** 51 min (3066 s from start to these figures, more than half of it test runs)
- **Started:** 2026-12-31T16:46:39Z
- **Completed:** 2026-12-31T17:37:45Z
- **Tasks:** 3 of 3
- **Files modified:** 6

## Task Commits

1. **Task 1 RED:** `c97746d` (test). 7 failures and 2 errors in 11 tests.
2. **Task 1 GREEN:** `656292d` (feat). The tracer gate (end-of-phase, automated verify only) passed before expansion.
3. **Task 2 RED:** `10eeb9d` (test). 13 failures and 1 error in 26 tests.
4. **Task 2 GREEN:** `2b1c82f` (feat).
5. **Task 3:** `973beac` (fix). One of 36 tests failed first (deviation 3); fix and tests are one commit.

RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.

## Verification

macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B`.

| Modules / command | Observed |
|---|---|
| `-m unittest -q test_intake_receipt test_intake_tracer test_operator_exits` (final code) | 121 tests, OK, 154 s |
| `-m unittest -q test_intake_receipt` (final code) | 36 tests, OK, 86 s |
| `tests/real_home_guard.py`, the full suite (final code) | 1283 tests, OK, 0 real-home fallbacks, 1528 s |
| `-m unittest test_nomination_store test_nomination_queue test_nomination_tracer test_controller_claim test_state_genesis test_capacity_safety test_disposition_integration_offline test_nomination_imports test_effect_callsites test_operator_exits` (before `2b1c82f`) | 287 tests, OK |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep -v '^[[:space:]]*#' factory/bin/_nomination_store.py \| grep -c "queue_behind_waiting"` | 3 (expected at least 2) |

**NOT RUN:** Linux, Python 3.10, CI, real GitHub, any real HOME.

## Deviations from Plan

### Changes against the plan's wording

**1. [Rule 1] The cutoff is not the plain "latest of".** A record's `terminal_at` can be set long after its job ended, by the sweep of another admission, also inside the same `intake` run. Taken literally it would consume a later, valid comment. For a finished job readable here, its `ended` time now stands for its records. `656292d`, test `test_a_record_settled_late_does_not_move_the_end_of_its_job`.

**2. [Rule 1] A deleted queued comment held the queue.** `Source.get_comment` reports a 404 as a failed read, so deletion looked unavailable and the pass stopped for ever. The queue pass now treats a failed read as deletion only when a complete, stable listing of the issue no longer has the comment. A listed but unreadable comment stays queued, and the refusal now names it so it can be rejected. `2b1c82f`.

**3. [Rule 1] A finished job stayed active for the other checkout.** `job advance <job> merged` saves through `save()`, which did not settle the record; a second checkout then consumed the next comment. `save()` now uses the durable save for a finished marked job. Unmarked jobs take the same path as before. `973beac`.

### Small additions

- `nomination_gate` also takes `session=False`, to limit the other-checkout check to the session path.
- A resume candidate older than 7 days is refused (D-06).
- When `reject-intake` of a resume candidate cannot re-validate the comment, the rejection time is kept and no record is written.
- With a folder here and a record that another readable checkout owns, abandon retires the folder but does not mark that record.
- `intake-next` keeps its `blocked` strings and adds the `reject-intake` hint on stderr.
- `test_intake_tracer`'s paused-job case (a Phase 12 file) now writes a pause note; without one the job counts as paused now, as this plan requires.
- Helpers the plan did not name: `note_cutoff`, `finished_unmarked`, `note_abandoned`, `bound_record_owner`, `cmd_reject_intake`.

No file that existed at `5e7193c` was changed. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Interfaces later plans use

- `intake/i-<issue>.json`: `{version, ended_at?, rejected_at?}`. An unreadable one refuses `intake`.
- `intake/p-<job>.json`: this plan reads only `paused_at` (integer seconds). No note, or an unreadable one, means "paused now".
- `reject-intake` approval: `approved, action="reject-intake", repository_id, repository, reason, issue, comment_id`.
- `admit` approval: `reopen_job` may name one finished unmarked job of the issue. A retired, not allowed, issue needs an `allow-new` file as well, used first.
- `intake-next` `blocked`: `issue is not open`; `issue needs a nonempty title and body`; `allow-new needed`; `issue already has job X; …`; `finished job X must be named as reopen_job`; `no free slot`.
- `issue_cutoff(state_root, store, jobs, issue, job_id=None)`.

## Known limits for later plans

1. **Resume comments need the pause note.** Until 12-05 writes it, no comment is a resume candidate. 12-05 must rewrite `paused_at` at every new pause: a note left from an earlier pause would let a comment made between two pauses resume.
2. **A resume candidate is only reported.** 12-08 has to record it.
3. **D-11 gap (found by reading, no test):** an issue with two or more finished unmarked jobs, for example a retried job, cannot be reopened. The approval names one and the other still blocks. It needs a maintainer decision.
4. **The concurrency slot is still counted per checkout.** This plan adds only the other checkout's jobs of the same issue. After `claim-override`, a gone checkout's unfinished job for another issue does not count.
5. **A missed settlement in another checkout** (the "retention start is deferred" warning) keeps that issue blocked elsewhere until an admission runs in that checkout.
6. **An interrupted `reject-intake`** after the record was closed stays listed as unfinished in `controller-status`; running it again refuses "is not queued". Nothing refuses on it.
7. **Deletion is confirmed only up to 1000 comments.** Beyond that the entry stays queued; `reject-intake` is the way out.
8. **Still from 12-02:** `intake-next` does not print `auto_merge`, and the job's intake stage already says `DECISION: ACCEPT`, so no intake agent may run for it.
9. **For 12-11:** the skill has to offer `reject-intake` for every block except `no free slot`.

## User Setup Required

None. Activation and the allowlist belong to plan 12-11 and need their own approval.

## Next Phase Readiness

The intake rules are in place behind activation, which no shipped code can do. No requirement is accepted.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2026-12-31*

## Self-Check: PASSED

The five task commits are ancestors of HEAD, and the new test file and this SUMMARY exist.
