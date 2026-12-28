---
phase: 02-single-issue-pipeline-dashboard
reviewed: 2026-12-22T12:28:34Z
depth: standard
files_reviewed: 7
files_reviewed_list:
  - factory/bin/_proof.py
  - factory/bin/_proof_cli.py
  - factory/bin/job
  - factory/dashboard.html
  - tests/test_factory.py
  - tests/live_validation.py
  - README.md
findings:
  critical: 1
  warning: 0
  info: 0
  total: 1
  necessity: 0
status: issues_found
resolution_status: verified_resolved
---

# Phase 2: Code Review Report

**Reviewed:** 2026-12-22T12:28:34Z  
**Depth:** standard  
**Files Reviewed:** 7  
**Status:** issues_found

**Current disposition:** The original blocker below is resolved and locally
verified; the finding is retained as historical review evidence.

## Summary

Reviewed the seven phase-scoped files against Phase 2's single-issue proof and dashboard requirements. The dashboard's directory-index parsing mishandles the parent-directory link provided by the documented static server, preventing the board from loading and making the drawer recurse into parent directories. No live scenario was run.

## Critical Issues

### CR-01: [BLOCKER] Directory-index parent links break dashboard loading

**File:** `factory/dashboard.html:499-516`
**Issue:** Python's directory indexes include a `../` link. `loadJobs()` accepts every link ending in `/`, turns that parent link into the ID `..`, and includes a failing `jobs/../job.json` fetch in `Promise.all`; once `jobs/` exists, that rejects the whole load and the board displays an error instead of jobs. The drawer's `listFiles()` also recurses on every directory link, including `../`, so opening a job traverses back to its parent and then back into child directories indefinitely.
**Fix:** Accept only links naming a single valid child entry (reject `.`/`..`, slashes, and unexpected names) in both functions before fetching or recursing. For the drawer, recurse only into validated descendants of the selected job directory.

---

_Reviewed: 2026-12-22T12:28:34Z_  
_Reviewer: the agent (gsd-code-reviewer)_  
_Depth: standard_

## Resolution

CR-01 is resolved in the current working tree. `directoryEntry()` accepts only
decoded single-component child directories, and `markdownEntry()` accepts only
direct Markdown files. `test_dashboard_ignores_parent_and_non_child_links`
covers parent, encoded-parent, and traversal links while confirming valid
nested Markdown remains available.

Verification after the fix:

- `python3 -m unittest discover -s tests -p test_proof.py -v` — 33 passed.
- `bash factory/checks.sh` — completed successfully.

This resolution note records local verification; the original finding and
review scope above are retained. No new live scenario was run.
