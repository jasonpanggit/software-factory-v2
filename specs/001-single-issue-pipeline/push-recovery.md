# Offline first-push recovery

Gate A covers the synthetic tracer only. The live publisher is unchanged.

- **PUSH-T01:** For a fresh branch, bind the receipt to the exact job, run
  slot, target, actor, candidate and pinned base. Start only when the expected
  ref is explicitly absent and the base is at its pin. Persist intent before
  invoking the injected fake write once, with an expected absent ref.
- **PUSH-T02:** Reconcile with read access only. Confirm the exact repository,
  full target ref, candidate and pinned base, or block without replay. This
  proves ref state at observation, not who pushed or whether the ref moved
  in between. Save confirmation before projecting to the synthetic job and
  advancing the cursor. The projection is only an input to draft recovery,
  not authorization to create a PR. In a combined run the draft tracer
  verifies the preceding push receipt and job projection. Push reconciliation
  itself ends at the draft handoff; it is not a historical status query.
- **PUSH-T03:** Exercise process loss, local durability boundaries, competing
  resumes, and missing, conflicting or malformed observations without real
  transports. Require one simulated write and one advance on success and
  no replay on refusal.
- **PUSH-T04:** Independently review the offline result. Live adapters,
  existing-branch updates, abandoning a blocked intent, retry and merge
  remain outside scope. A live design must address write deadlines before
  using this lock across remote calls.

## Offline result

The injected remote applied one first push and lost its response. Recovery
confirmed the exact ref and pinned base without another write, including
after owner process death. Inexact evidence blocked without advancing.
Competing resumes and crashes between local saves preserved one confirmation
and one advance. The combined fixture verified the push receipt before
admitting an independently approved synthetic draft. Rubber Duck found no
blocker in the tracer and identified the handoff binding that was then added.
All 212 offline factory tests passed with that binding. This does not qualify
a live adapter or establish that a specific actor performed the push.
