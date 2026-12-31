---
phase: 11-single-host-controller-safety-and-operator-exits
status: issues_found
reviewed: 2026-12-31
reviewer: rubber-duck (independent agent; wrote none of the code)
re_check: REVISE
---

# Phase 11 independent review

One review and one re-check, both by agents that wrote none of the code. The re-check used a fresh agent
because the first one was no longer available. **The re-check returned REVISE, and the fix made after it was
not independently checked.** Open findings are listed below; the phase is executed, not verified.

## Scope

`git diff 0fd18d1..HEAD` (at `fa4b273`) for `factory/`, the factory skill, the builder profile, `README.md`,
`tests/controller_fixtures.py` and `tests/real_home_guard.py`, with the other tests as supporting evidence, and
`11-test-edit-gate.py`. The reviewer had the credential-safe rule, temporary HOME and no network.

Not reviewed (the reviewer's statement): no full suite, no live GitHub reproduction, approval-file races and
lock interleavings not exhaustively reviewed.

Existing-test edits: the reviewer reported the gate at 14 of 14 files and its self-test at 5 of 5, but did not
state that it compared the gate's expected text with the approved plan blocks. The orchestrator compared the
full diff of existing tests (`git diff -U0 --diff-filter=MDR 0fd18d1 HEAD -- tests`) with D-10 items 1 to 11,
D-11, D-16 and D-17: they match, with one approved call wrapped over two lines. That is not an independent check.

## Findings and disposition

Numbers are those shown to the maintainer; "R" is the reviewer's own number. Severities are the orchestrator's
after reading the code; findings were not reproduced before fixing, except as the new tests show.

| # | R | Reviewer | Now | Finding | Disposition |
|---|---|----------|-----|---------|-------------|
| 1 | R1 | blocking | medium | `dispatch` and `gate` read the job before the controller lock | Fixed `f30dfb4` (job reread under the lock); see the re-check |
| 2 | R3 | blocking | medium | `job merge` deleted the branch before reading the PR back | Fixed `f30dfb4`; re-check: resolved, with two non-blocking effects |
| 3 | R5 | blocking | medium | A reset goes on when a retired record cannot be carried (warning only) | **OPEN.** Plan 11-08 specifies the warning; a barrier would be a design change |
| 4 | R8 | blocking | low | The unchecked runner path left the token in the environment | Fixed `f30dfb4`; re-check: resolved |
| 5 | R4 | blocking | low | Two checkouts with the same job id for different issues: the second cannot be abandoned | **OPEN.** Needs a different retired-record identity (design change) |
| 6 | R2 | blocking | low | Rerunning `job merge` after an interrupted escalation can comment again, or merge and leave a label | Recorded limit (README). Disagreement: no unconfirmed write is resent |
| 7 | R6 | blocking | low | Abandon does not settle the nomination-store record | Carried to Phase 12: `configure_gate` has no caller, so the store is not reachable today |
| 8 | R7 | blocking | low | `dispatch` and `gate` check no origin | Accepted limit (listed in `11-09-PLAN.md`, confirmed at Gate A) |
| 9 | R9 | non-blocking | low | The effect call-site scan does not see `write_once` | **OPEN**, not fixed |
| 10 | R10 | non-blocking | low | `tests/real_home_guard.py` does not cover child processes | **OPEN**, not fixed |

Concerns raised during execution and judged by the reviewer as not defects under the phase's decisions: a
`drive` starting at a `verify-*` step can save the next proposal during a pause; a refused branch delete can be
reconciled once the branch is gone, or abandoned; a finished job not named by the pause does not block a clear;
`INSTALL.md` does not list the setup steps (its `/factory` skill does them). No deadlock was found in the lock
paths inspected.

## Re-check (of `f30dfb4`)

- A (finding 1): **partly**. An abandon interrupted after the retired record left `job.json` unchanged, so
  `job`, `dispatch` and `gate` still acted on the job. Rated blocking.
  Fixed afterwards in `daf5202` (every checked command but abandon refuses a retired job; one test). **Not
  independently checked.**
- B (finding 2): resolved for premature deletion. Non-blocking, recorded in the README: after a queue merges,
  the remote branch is left; if the queue drops the PR, `job merge` does not send the merge again.
- C (finding 4): resolved.

## Final suite

`HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B tests/real_home_guard.py` at `daf5202`, macOS arm64,
Python 3.14.7: 1183 tests, OK, 0 real-home fallbacks, 1187 s. `11-test-edit-gate.py`: ok, 14 of 14 files.
Linux, Python 3.10 and CI: NOT RUN. The CI job limit is 20 minutes (1200 s), so CI may time out.

## Third pass, 2026-12-31: review of `daf5202` and `1eeffa6`

Maintainer form answer `review_then_merge`. A fresh independent agent reviewed the two fixes that had no review:
**REVISE**, two findings rated blocking.

| Finding | Fix | Re-check | Now |
|---|---|---|---|
| `allow-new` after an interrupted abandon let `queue` move the job on | `b79ad13`: `allow-new` refuses until the abandon is finished | partly: an approval given from another checkout still reached `queue` | `queue` skips an unfinished retired job, approved or not (one test). **Not independently checked** |
| A merge read-back used the base configured at read time | `b79ad13`: the intent stores the base | partly: records without a base fall back to the configured one | Not changed. No such record can exist: `write_once` is new in this phase (0 occurrences in `0fd18d1` and `origin/master`), which is not merged |

The re-check returned **REVISE**. Full guarded suite after the last change: 1185 tests OK, 0 real-home
fallbacks, 1234 s; edit gate 14 of 14.

## Addition 2026-12-31, later

- Goal verification (`11-VERIFICATION.md`) reproduced that finding 2's fix was incomplete: a queued merge was
  still recorded as confirmed, so `clear-pause` succeeded. Fixed in `1eeffa6`, which replaces the B effects in
  the re-check above: the job stays held until `reconcile` reads the merge. **Not independently reviewed.**
  Suite at `1eeffa6`: 1183 tests OK, 0 real-home fallbacks, 1135 s; edit gate 14 of 14.
- Maintainer form answer `accept_limits`: findings 3, 5 and 6 are accepted as named limits. Findings 9 and 10
  stay open (test and scan coverage); 7 is carried to Phase 12; 8 was accepted at Gate A.
