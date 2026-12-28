---
phase: 03-automated-end-to-end-validation
verified: 2026-12-22
status: passed
verification_scope: approved AV-T08 and subsequent scoped unattended v3 pilots
---

# Phase 3: Automated End-to-End Validation

## Results

| Criterion | Result | Evidence |
|---|---|---|
| Live failure-first and retry scenarios against the disposable repository | PASS | `03-02-SUMMARY.md` records the approved issue 14 pilot: PR 15 failed the required check and remained open/unmerged; PR 16 passed and merged. |
| Exact-head checks, independent review, merge, and GitHub read-back | PASS | The summary records both full PR head SHAs, required-check identity, separate review and technical approval, confirmed merge, and independent GitHub read-back. |
| Honest, ordered dashboard evidence | PASS | The summary records the actual pre-retry failure card and final view of both outcomes, with the first PR still open and unmerged. |
| Bounded unattended continuation | PASS live | [Issue 21](../../../specs/001-single-issue-pipeline/bounded-autonomy.md) exercised the failed check, reviewed retry merge and both rendered checkpoints with zero mid-run receipts. |
| Exact merge read-back after worker interruption | PASS live | [Issue 27](../../../specs/001-single-issue-pipeline/evidence-qualification.md#nominated-merge-restart) verified the reviewed merge in the same controller invocation without replay. Both rendered checkpoints passed and the persisted report matched the saved evidence. |

## Scope and limitation

Plan 03's [offline results](03-03-SUMMARY.md) and Plan 02's assisted run
remain separate from the subsequent unattended live evidence. The later
pilots verify the scoped local CLI flow, not a broader deployment.

## Conclusion

Phase 3 acceptance evidence is **complete**. The completed pilots grant no
authority for another live run.
