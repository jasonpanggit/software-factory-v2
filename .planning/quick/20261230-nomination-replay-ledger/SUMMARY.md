# Summary: replay protection on the live nomination path (2026-12-30)

**Done offline, not committed.** Plan: `PLAN.md`.

- `factory/bin/_nominated_ledger.py` (new): `job::cmd_create` claims each nomination comment once in
  `$HOME/.factory-nomination-ledger/`. A used comment is refused in any checkout. Pinned for nomination runs.
- O-20: a creation refused before publication settles the Phase 8 record; if settling fails, the run stays
  unconfirmed so admission recovery can settle it.

**Verification:** full suite on a frozen copy of the working tree, `Ran 856 tests in 709.468s`, `OK`. The tree
includes the uncommitted configuration-activation changes.

**Reviews (Rubber Duck):** plan REVISE, code REVISE, one re-check REVISE. The re-check's two blockers (a failed
settle stranding the record; a decorator breaking existing extraction tests) were fixed and are covered by tests,
but the final code was **not independently re-reviewed**.

**Changed after the reviews:** the module was renamed from `_nomination_ledger.py`, because the existing import
guard reserves `_nomination_*` for Phase 8.

**Found, not fixed:** `recover_admission` raises a raw `FileNotFoundError` in a checkout that never had
`factory/jobs`. Comment 8190101995 predates the ledger; its issue #33 is closed.

INTAKE-01 and HOST-02 remain unmet.
