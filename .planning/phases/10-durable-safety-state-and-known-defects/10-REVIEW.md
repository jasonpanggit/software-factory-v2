---
phase: 10-durable-safety-state-and-known-defects
reviewed: 2026-12-30
reviewer: Rubber Duck (independent invocation; static review, no full suite run)
scope: "1e609fc..7717c44 over factory, scripts, tests, README.md, .github"
status: issues_found
findings:
  critical: 3
  warning: 2
  info: 0
---

# Phase 10 code review

The findings are as the reviewer reported them; the dispositions are the orchestrator's. One review and one
re-check were made. Both returned REVISE.

## Review (of `7717c44`)

| ID | Severity | Finding | Disposition |
|----|----------|---------|-------------|
| CR-01 | BLOCKER | An unexpected error from a job-local pause escaped before any barrier was left | Fixed in `ee73758`, with a test; re-check confirmed it, provided the barrier can be created |
| CR-02 | BLOCKER | The mode 0 fallback was not synced | Synced in `ee73758` where the directory is open |
| WR-01 | WARNING | Records written before this phase are witnessed only on next issue or take | Recorded as a limit, no code change |

The review's required focus included `_nominated_ledger.py` and its call sites, the 10-01 pass-through of
"ledger unavailable" to `claim`, and the two 10-02 items added after the last plan check. It reported no finding
on the ledger or the pass-through.

## Re-check (of `ee73758`)

| ID | Severity | Finding | Disposition |
|----|----------|---------|-------------|
| CR-03 | BLOCKER | A failed sync of the mode change is ignored, so a crash can lose the barrier; this limit was not recorded | Recorded in `08-OPEN-ITEMS.md`. **Not re-checked** |
| WR-02 | WARNING | "No production record exists" was stated as established | Reworded to what the search showed. **Not re-checked** |

## Not checked

No crash or power-loss test, no Python 3.10 or Linux run, nothing under the real HOME, no live use.
