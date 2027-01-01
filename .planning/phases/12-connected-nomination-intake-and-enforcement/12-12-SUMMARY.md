---
phase: 12-connected-nomination-intake-and-enforcement
plan: 12
status: complete
completed: 2027-01-01
requirements-completed: []
---

# Phase 12 Plan 12: Full suite, review and records

Done by the orchestrator, not an executor. Executed, not verified or accepted.

## Full suite

At `e7cca85` (the last code change), macOS, Python 3.14.7, offline: **1531 of 1531 tests, 0 failed, 0 skipped,
0 real-home fallbacks, 727 s**. No test file present at `5e7193c` changed.

**Deviation:** not the plan's `tests/real_home_guard.py` command. The maintainer objected to the serial run time, so
a session scratch runner (not in the repository) ran one process and temporary HOME per test class or method, 10 at
a time, importing `real_home_guard` unchanged. Linux, Python 3.10, CI, real GitHub and any model call: NOT RUN.

## CI limit

`timeout-minutes` raised from 30 to 45: the last serial run here took 1890 s, above the plan's 1440 s threshold.

## Review and open items

`12-REVIEW.md`: one review, one re-check and one maintainer-approved third check. The `factory/bin` directory fix
(`e7cca85`), made after verification, has no independent review. Open items: the "Phase 12 status" section of
`08-OPEN-ITEMS.md`.
