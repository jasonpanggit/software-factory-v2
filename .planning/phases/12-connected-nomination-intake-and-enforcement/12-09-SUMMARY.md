---
phase: 12-connected-nomination-intake-and-enforcement
plan: 09
subsystem: ui
tags: [python-stdlib, dashboard, status-view, dash-04]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-05 pause notes and sweep; 12-07 job.hold; 12-08 resumes, abandon_only"
provides:
  - "factory/jobs/intake-status.json, written by _nominated_runner.write_intake_status"
  - "Dashboard queue section and nominated job states"
affects: [12-11, 12-12]

actuals:
  tokens: 11572
  tasks: 2
  commits: 2
plan_head_before: 67ac51403bbc37b362494be8a3cf3c2cf11cb675
plan_head_after: 09a3765cceee05744f5b2965ef993e65b59770aa

key-files:
  created: [tests/test_intake_status.py]
  modified: [factory/bin/_nominated_runner.py, factory/bin/dispatch, factory/bin/job, factory/dashboard.html]

key-decisions:
  - "State `waiting` was added to the file beside running, queued, paused, held and UNKNOWN"
  - "A failed write also removes the older file, so marked jobs show UNKNOWN instead of a stale state"
  - "Takeover writes the file after its own sweep, because it has no exit sweep"

requirements-completed: [DASH-04]
duration: 18min
completed: 2027-01-01
status: complete
---

# Phase 12 Plan 09: Dashboard status Summary

**Activated commands write `intake-status.json`, and the dashboard shows queued, running, paused, held, waiting and UNKNOWN nominated work with its as-of time.**

`requirements-completed` copies the plan's frontmatter. It is offline evidence only: nothing is activated and no requirement is accepted.

## Commits
- `80f9a8c`: status writer (runner, dispatch, takeover) and three Phase 12 test adjustments
- `09a3765`: page section, card states and `tests/test_intake_status.py`

## Observed (macOS, temporary HOME per shard)
- `ptest.py -j 10 test_intake_status test_operator_exits test_dashboard_proof test_nomination_tracer`: 106 of 106, no failures, 46 s.
- `ptest.py -j 10 test_intake_tracer test_intake_admission test_intake_receipt test_intake_sweep test_intake_effects test_intake_finish test_intake_merge test_intake_resume test_nomination_imports test_effect_callsites test_effect_checkpoint`: 259 of 259, no failures, 536 s.
- `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests`: exit 0.
- `grep -c "intake-status.json" factory/dashboard.html`: 3.
- **NOT RUN:** `test_nomination_run` (in the plan's verify list; excluded by instruction), the full suite, `tests/real_home_guard.py`, a real browser, Linux, Python 3.10, CI.

## Deviations from Plan
1. **[Rule 2] `factory/bin/job` edited (not in `files_modified`):** one call after the takeover's sweep.
2. **[Rule 2] `loadJobs`:** an unreadable `job.json` that the status file names now shows as an UNKNOWN card; before, it stopped the whole board. Without the file, behavior is unchanged.
3. **[Rule 2] Not-running jobs:** round chips no longer animate, and a `running` entry is overridden when the job record shows waiting, held or an unconfirmed outcome.
4. **[Rule 3] Phase 12 tests (none older than `5e7193c`):** `intake_fixtures.job_folders`, one listing in `test_intake_admission` and one in `test_intake_tracer` now allow for the status file.
5. **TDD:** tests were written after the code; there is no RED commit.

The design hook reported `single-font` and `dark-glow` in `dashboard.html`. Both are in styling that predates this plan and were left.

## Known limits
- `running` means an unfinished job in a working stage with no recorded pause or hold. It does not show that a process is on it. A job whose runner checks have used up their round still reads `running` until it is advanced to `needs-human`.
- The file is only as new as the last command. A command that is refused before it opens the intake context (for example under a shared pause) or is killed leaves the older file.
- A held job under a shared pause reads `paused`.

## Notes for later plans
- **12-11:** nothing new to run; say in the skill or README that the queue and states are a view with an as-of time. The file appears only when a command opens the intake context, so a future `job activate` would not write it unless it does that.
- **PR #10 merge:** this plan adds lines in `poll` (two), `loadJobs` (the `job.json` read), `card` and `roundRow`; the rest is a new block after `nominator`, new CSS and `<section id="queue">`. `elapsed`, `render`, `refreshDrawer`, `markdown` and the keydown handler are untouched.

## Known Stubs
None. `.planning/WINDOWS.md` does not exist, so nothing was appended.

## User Setup Required
None.

## Self-Check: PASSED
`80f9a8c` and `09a3765` are ancestors of HEAD; `tests/test_intake_status.py` and this file exist.
