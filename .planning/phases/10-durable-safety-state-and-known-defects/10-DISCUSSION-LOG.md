# Phase 10: Durable Safety State and Known Defects - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-30
**Phase:** 10-Durable Safety State and Known Defects
**Areas discussed:** state location, loss versus first install, recovery after loss, existing test changes

---

## State design (one form covering three areas)

| Option | Description | Selected |
|--------|-------------|----------|
| Accept all three | Fixed directory under HOME; local second record only; logged reset that refuses older comments | ✓ |
| Discuss location | Alternative: a configurable path | |
| Discuss loss detection | Alternative: also keep a marker on GitHub | |
| Discuss recovery | Alternative: stay stopped unless restored from backup | |

**User's choice:** "accept"
**Notes:** The accepted text said the replay ledger would move into the new directory. That was corrected below.

---

## Existing test changes

| Option | Description | Selected |
|--------|-------------|----------|
| Both narrow changes, ledger stays | One allowed genesis caller; setup step in the nomination run tests | ✓ |
| Both changes and move the ledger | Also change the pinned ledger path assertion | |
| No test changes | Stop Phase 10 and revisit HOST-06 | |

**User's choice:** "narrow"
**Notes:** The test clashes were found by reading, not by running the tests.

---

## the agent's Discretion

O-23 to O-25 fixes, the O-05 option, names, the second record's location, the setup command and the lock check.

## Deferred Ideas

- A GitHub witness for total local loss.
