# Offline draft-to-ready recovery

Gate A covers only this opt-in synthetic tracer. No live driver changes or
merge authorization.

- **RDY-T01:** Bind an exact receipt to the run, job, slot, repository, stable
  PR identity, head, base, actor ID/type, and preflight event boundary. Require
  an open draft with a complete empty transition suffix. Persist intent before
  dispatching the fake ready operation once.
- **RDY-T02:** Reconcile read-only. Require the same open non-draft PR and
  exactly one matching ready event after the boundary. A stale event,
  re-draft cycle, drift, incomplete read, or ambiguous outcome blocks without
  replay. Record evidence and advance atomically under the run lock.
- **RDY-T03:** Verify process loss, intent and confirmation save boundaries,
  concurrent resumes, and negative evidence using synthetic state only.
- **RDY-T04:** Independently review the offline result. The transport's
  complete ordered transition suffix and event-to-head binding are fixture
  contracts, not established GitHub capabilities. A confirmed receipt proves
  an observed transition, not which request caused it or current PR readiness
  forever. Another transition by the same stable actor can be indistinguishable.
  Completed receipts are checked locally; they do not re-read the remote.
  An active blocked intent may be checked again by read-back only. Synthetic
  transport failures use `OSError`; unexpected adapter exceptions stop the
  caller rather than being treated as evidence. Any live design must qualify
  those observations separately.

## Offline result

The synthetic tracer recovered after a lost response and writing-process
death. Stale, incomplete, and contradictory evidence blocked without replay.
A lagged draft read could be reconciled when a later read confirmed the
transition. Competing resumes and an interrupted local confirmation advanced
the cursor once. Rubber Duck found no blocker; all 227 offline checks passed.
The live factory still does not use this tracer.
