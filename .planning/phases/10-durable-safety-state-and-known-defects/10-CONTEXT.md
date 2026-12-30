# Phase 10: Durable Safety State and Known Defects - Context

**Gathered:** 2026-12-30
**Status:** Ready for planning. No Gate A or Gate B is open.

<domain>
## Phase Boundary

Safety state lives outside every checkout, is created only by an explicit action and is never silently lost or
started afresh. The known safety defects (O-04, O-05, O-06, O-12, O-19, O-23, O-24, O-25) are closed, with O-17
as a proof obligation, before any Phase 8 module is connected to the live path. Requirement: HOST-06. See the
Phase 10 entry in `.planning/ROADMAP.md`.

</domain>

<decisions>
## Implementation Decisions

The maintainer's decisions on 2026-12-30 ("accept", then "narrow"). They are receipts, not proof of identity, and
they are not Gate A.

### State location
- **D-01:** One fixed, owner-only directory under HOME. No environment variable or flag overrides it.
  — **Reversibility:** costly — moving it later needs a migration of replay and pause records.
- **D-02:** The replay ledger **stays** at `~/.factory-nomination-ledger`. This corrects the earlier "moves into
  the directory" recommendation, which an existing test pins against. The state's existence record covers the
  ledger, so its loss is detected.

### Telling lost state from a first installation
- **D-03:** A second existence record is kept elsewhere under HOME. Nothing ever initializes itself: absent,
  partial or unreadable state stops the factory.
- **D-04:** No witness on GitHub. Known limit, to be stated before HOST-06 is accepted: if every local record is
  wiped together, the factory stays stopped but cannot tell why.

### Recovery after real loss
- **D-05:** A maintainer-approved, logged reset starts new state. It refuses every `/factory run` comment older
  than itself, and needs confirmation that no factory process is running. Jobs from the lost state can only be
  abandoned. — **Reversibility:** costly — the cutoff becomes part of admission.
- **D-06:** HOST-06 "never starts afresh" is read as "never on its own". The requirement text is unchanged.

### Existing test changes the plan may include
- **D-07:** `test_genesis_create_has_no_automatic_caller` in `tests/test_state_genesis.py` may be narrowed to
  allow exactly one caller, the explicit setup command. Everything else it blocks stays blocked.
- **D-08:** `tests/test_nomination_run.py` may run that setup before the first admission. No assertion changes.
- No other existing test change is approved. The exact edits are shown at plan review, and nothing changes before
  Gate A.

### Carried forward, not re-asked
- State genesis is one explicit record; loss or divergence pauses (DR-09, accepted 2026-12-28).
- After a restart a job resumes only from a fresh eligible comment, after every in-flight outcome is confirmed
  (DR-11, INTAKE-07).

### the agent's Discretion
- Fixes for O-23, O-24 and O-25 start from the minimum change recorded for each in the open-items file.
- For O-05 the roadmap allows either option: takeover stays disabled on the live path, or a new holder only reads
  back and reconciles.
- Directory and file names, the second record's location, the setup command's shape and the lock check method.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope and requirements
- `.planning/ROADMAP.md` — Phase 10 goal, success criteria, notes and the existing-test conflicts
- `.planning/REQUIREMENTS.md` — HOST-06 and the v0.4 accepted points

### Open items and earlier design
- `.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md` — O-04 to O-06, O-12, O-17, O-19,
  O-23 to O-25
- `.planning/phases/07-design-readiness/07-DECISIONS.md` — DR-09 and DR-11
- `.planning/quick/20261230-nomination-replay-ledger/SUMMARY.md` — the replay ledger's final code was not
  independently re-reviewed; this phase's review includes it

### Rules
- `.github/instructions/factory-python.instructions.md`
- `.github/instructions/planning.instructions.md`

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `factory/bin/_state_genesis.py`: `create_genesis` (the only writer, exclusive), `verify`, `check_loss`,
  `check_consistency`. Its header assumes state inside the checkout.
- `factory/bin/_nominated_ledger.py`: owner-only HOME directory with exclusive, synced writes. It creates itself
  when missing (`mkdir(..., exist_ok=True)`), which HOST-06 forbids.
- `factory/bin/_validation_state.py`: `open_directory`, `write_private`, `read_regular`.

### Established Patterns
- Fixed refusal categories, no free text; injected clock; fail closed.
- Structural tests restrict who may call or import Phase 8 modules.

### Integration Points
- `factory/bin/job` `cmd_create` claims the replay ledger on the nomination path.
- `factory/bin/_nominated_validation.py` pins the ledger module for nomination runs.
- `tests/test_nomination_run.py` pins the ledger path and expects admission to work in a fresh HOME.

</code_context>

<specifics>
## Specific Ideas

The maintainer approves or rejects in forms and does not want to run commands; setup and reset are run for them
after approval.

</specifics>

<deferred>
## Deferred Ideas

- A GitHub witness for total local loss (rejected for this phase, D-04).

</deferred>

---

*Phase: 10-Durable Safety State and Known Defects*
*Context gathered: 2026-12-30*
