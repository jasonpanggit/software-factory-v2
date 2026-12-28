# Combined offline publication recovery

Gate A covers one synthetic first push → draft → ready → merge lifecycle
on a shared durable journal. No live adapter or runner changes.

- **PUB-T01:** Require a separate exact receipt for each write. Bind each
  successor to the prior confirmation and the same job, candidate, base,
  and (once allocated) PR number and stable PR identity.
- **PUB-T02:** Recheck the synthetic remote before each successor write.
  Stale approvals, head or base drift, and wrong PR readiness refuse dispatch.
- **PUB-T03:** Exercise a clean run and a lost response after each effect.
  Verify an absent effect or ambiguous read never permits replay or a
  downstream write. Keep write counters independent of the journal.
- **PUB-T04:** Review the offline evidence independently. The synthetic
  transport and fixture receipts do not establish live GitHub capabilities
  or grant authority for a live run.

## Offline result

The clean lifecycle and one lost-response scenario at each of its four writes
completed on the same journal without duplicating writes or cursor advances.
Pre-dispatch interruptions, invalid receipts, drift, and unresolved evidence
blocked the affected step. No successor dispatched on unresolved evidence.
Rubber Duck found no blocker and recommended expanding ambiguous-evidence
coverage; that coverage was added across all four writes. The full offline
suite passed (233 tests). The live runner still does not use this path.

The separate [evidence qualification](evidence-qualification.md) records
which synthetic transport assumptions are not established GitHub guarantees.
It does not authorize a live adapter or make the synthetic confirmations
sufficient evidence for live recovery.
