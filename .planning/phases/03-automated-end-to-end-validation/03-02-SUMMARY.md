---
phase: 03-automated-end-to-end-validation
plan: "02"
subsystem: validation
tags: [live, nominated, autonomy, dashboard]
requirements-completed: [TEST-01, TEST-02, TEST-03]
completed: 2026-12-22
status: complete
---

# Phase 03 Plan 02: Live Bounded-Autonomy Proof

**AV-T08 passed** for one approved `gpt-6.2-sol` pilot on
[sandbox issue 14](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/14).
The driver confirmed all 36 slots in order (29 grant-covered operations and
seven protected receipts), with normal process exits and resumptions at the
protected checkpoints. GitHub and both rendered dashboard outcomes were
verified. No previous stopped run was reused.

| Scenario | Evidence |
| --- | --- |
| Intentional required-check failure | [Draft PR 15](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/15) at `cbc825044ae8e39addac5a8e7567e1f46a125954` passed the committed local gate, failed `factory-required-check` (GitHub Actions app 15368), and was parked. The actual browser showed the one failed card and one report link before retry. The draft stayed open and unmerged at the same head after the retry. |
| Clean retry | [PR 16](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/16) at `eba9bfda8f5a2e53c9190ab5ad05e15dbeaa675f` had no failure marker. The committed local gate, same required GitHub check, separate code review and technical approval passed at that exact head. A separately authorized merge commit was confirmed and closed issue 14. The actual final browser showed both cards and one report link. |

The report is current. GitHub read-back confirmed both heads, the check and its
App ID, both PR states, and the successful merge commit. Independent Rubber Duck
review found the bound report consistent with the read-back and controller
evidence. The CLI recorded 8 role invocations and 66.28974 AI credits; that is
reported usage, not an invoice. Task and metadata commits:
`skipped (non-commit local policy)`.

This proves bounded local continuation and resumption after normal stops.
It does not prove unattended host restart, recovery after an uncertain remote
write, operation without protected approvals, or model equivalence. The earlier
blocked pilots and their evidence remain intact. This receipt confers no
authority for another run.
