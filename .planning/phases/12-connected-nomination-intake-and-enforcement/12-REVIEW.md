---
phase: 12-connected-nomination-intake-and-enforcement
status: third_check_passed
reviewed: 2027-01-01
reviewers: rubber-duck (review and re-check), code-review agent (third check); neither wrote any of the code
---

# Phase 12 code review

Scope: the diff from `5e7193c` of `factory/`, `scripts/`, `SKILL.md`, `README.md` and the CI workflow, against
D-01 to D-18, with the credential-safe rule, temporary HOMEs and no network. No reviewer ran the full suite or
`test_nomination_run`, and none read every changed line.

| Pass | Verdict | Then |
|------|---------|------|
| 1, review | REVISE: 8 blocking, 1 minor | fixed, `2e51d4a` to `4ec8414` |
| 2, re-check | REVISE: 5 blocking, 3 minor | fixed, `1fae1e3` to `3e5f921` |
| 3, check of the second fixes only (maintainer: "run") | PASS | nothing |

Pass 3 exceeds the repository's one review and one re-check; the maintainer approved it in a form. The first
attempt at it was stopped by the model provider's content filter before returning a result; a fresh code-review
agent did it.

## Findings and disposition

Pass 1:
1. `activate` recreated a lost nomination store. Fixed `2e51d4a`.
2. A run started before first setup took no lock. Fixed `b45b1b3`, reworked in `1fae1e3`.
3. A crash during `resume` left no resume record. Fixed `6a522cc`, `e6899a5`.
4. The one-job limit could be exceeded. Fixed `e761b8f`, `1aeae39`.
5. New rules applied on accounts that are not activated. Fixed `59b657c`, `4ec8414`.
6. `publish` and `merge-nominated` saved state before checking the per-job form. Fixed `739ced6`.
7. `job advance` skipped the comment re-check. Fixed `553bb49`.
8. A malformed cutoff note read as no cutoff. Fixed `931704d`, `5c2e72d`, recovery `f230c99`.
9. The dashboard could hide activated intake or keep a misleading status (minor). Partly `5d46648`, `d0aa6b6`,
   `6502bb3`.

Pass 2 added: inactive accounts affected by the new lock (`1fae1e3`); another checkout's job freeing a slot
(`1aeae39`); an empty cutoff note (`5c2e72d`); no way out of a malformed note (`f230c99`, new `job reset-cutoff`);
reset refused after witness loss (`5eb0b88`, partly); an unfinished resume action (`59492e3`); a missing pause
cause (`6502bb3`); the activation marker (`d0aa6b6`, `3e5f921`).

## Remains

- A state reset refused as `healthy` or for a wrong ID still uses up its approval: the existing
  `test_a_valid_approval_is_used_at_most_once` requires it (confirmed in pass 3).
- A `cancelled` job in another checkout frees the slot without checking that the cancellation was acknowledged.
- The dashboard shows no queue in a checkout where no command has run since activation.
- Found by verification after pass 3 (`12-VERIFICATION.md`): a directory under `factory/bin` could replace an
  enforcing module unnoticed. Fixed afterwards with a test; **that fix has no independent review**.
