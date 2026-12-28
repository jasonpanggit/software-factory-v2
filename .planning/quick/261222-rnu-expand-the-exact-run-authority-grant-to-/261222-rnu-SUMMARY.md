---
quick_id: 261222-rnu
plan: 1
status: complete
tasks: 3
files_modified: 5
commits: 0
---

# Quick Task: Expand Exact Run Authority

The version-3 scoped driver now runs explicitly grantable publication, eligible retry, and exact-head merge actions without routine receipts when their existing safeguards pass.

## Accomplishments

- Added a narrow `GRANTABLE` set while keeping these operations in `PROTECTED`; the manual one-use receipt path remains intact.
- Added operation-specific grant capabilities and candidate-head validation before merge.
- Added offline coverage for automatic grant execution, manual publish authorization, and merge candidate drift refusal.
- Updated the bounded-autonomy specification and README to describe the exact grant boundary and preserved Gate B requirement.

## Verification

- `bash factory/checks.sh` — 265 tests passed.
- Targeted grant, validation-state, and evidence tests passed.
- GSD verification passed 6/6 must-have truths.
- No live model calls or GitHub writes were made. Gate B remains closed.

## Files Changed

- `factory/bin/_nominated_grant.py`
- `factory/bin/_nominated_runner.py`
- `tests/test_nominated_grant.py`
- `README.md`
- `specs/001-single-issue-pipeline/bounded-autonomy.md`

No commit was created.
