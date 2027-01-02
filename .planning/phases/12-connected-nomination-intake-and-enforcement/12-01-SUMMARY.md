---
phase: 12-connected-nomination-intake-and-enforcement
plan: 01
subsystem: infra
tags: [python-stdlib, github-comments, controller-claim, activation, nomination-intake]

requires:
  - phase: 08-offline-intake-controller-safety
    provides: NominationStore, receive, validate_event, NominationAuthority (built, used only by tests until now)
  - phase: 11-single-host-controller-safety-and-operator-exits
    provides: safety existence record, command lock, controller session
provides:
  - Read rules for the activation witness, the version 2 existence record and the store header (no writer)
  - "`_controller_claim.command_claim`: the owner's command lock as the held claim"
  - "`Source.list_comments`: bounded listing that needs two identical complete reads"
  - "`intake_context` / `active_context` and `job intake <issue>` (receipt only, nothing admitted)"
  - "`tests/intake_fixtures.py`: temporary activated checkout and HOME, fake `gh`, test-only `activate`"
affects: [12-02, 12-03, 12-04, 12-05, 12-08, 12-09, 12-10, 12-11]

actuals:
  tokens: 14725   # chars/4 over `git diff d8e9b40..33c0819`
  tasks: 2        # the decision checkpoint was already answered
  commits: 3
commits: 3
plan_head_before: d8e9b4072e6429a834b95a46312c45052103feda
plan_head_after: 33c0819322ad350dbb7e8e662a784540882b084b

tech-stack:
  added: []
  patterns:
    - "New behaviour is entered only when the existence record is version 2"
    - "Phase 8 imports stay inside functions of `job` and `_nominated_runner`"

key-files:
  created:
    - tests/intake_fixtures.py
    - tests/test_intake_tracer.py
  modified:
    - factory/bin/_safety_state.py
    - factory/bin/_controller_claim.py
    - factory/bin/_nominated_comment.py
    - factory/bin/_nominated_runner.py
    - factory/bin/_nominated_validation.py
    - factory/bin/job

key-decisions:
  - "The store header is checked before the replay ledger, because some callers pass over 'ledger unavailable'"
  - "`activation_state` follows the plan literally: witness and record only. `require_state` also checks the header"
  - "An unreadable authority on a marked job refuses `job intake` for that issue and consumes nothing"

requirements-completed: []  # Plan lists INTAKE-02 and INTAKE-03. Only receipt is built; neither is complete or accepted.

coverage:
  - id: D1
    description: "One /factory run comment on an activated temporary account becomes one QUEUED record; a repeat creates nothing"
    requirement: INTAKE-02
    verification:
      - kind: integration
        ref: "tests/test_intake_tracer.py#IntakeTracerTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Every non-active activation row refuses intake and an ordinary checked command; an unactivated account is inactive"
    verification:
      - kind: integration
        ref: "tests/test_intake_tracer.py#ActivationRowTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "A shifting, partial, oversize, unordered or malformed listing refuses and records nothing"
    verification:
      - kind: integration
        ref: "tests/test_intake_tracer.py#ListingRefusalTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "Cutoff, age, role, allowlist, edit and uncertain reads queue nothing"
    requirement: INTAKE-02
    verification:
      - kind: integration
        ref: "tests/test_intake_tracer.py#ReceiptRefusalTests"
        status: pass
    human_judgment: false
  - id: D5
    description: "The listing assumptions about real GitHub (ascending ids, new comments only at the end, issue count equals the total)"
    verification: []
    human_judgment: true
    rationale: "Only a fake gh was used. Accepted at Gate A as an assumption (item 3); not observed."

duration: 28min
completed: 2026-12-31
status: complete
---

# Phase 12 Plan 01: Receipt Tracer Summary

**On an activated temporary account, `job intake <issue>` turns one re-fetched `/factory run` comment into one QUEUED record. No shipped code can activate and nothing is admitted.**

## Performance

- **Duration:** 28 min (1675 s from start to these figures, including one full suite run of 1165 s)
- **Started:** 2026-12-31T15:32:17Z
- **Completed:** 2026-12-31T16:00:12Z
- **Tasks:** 2 of 2 (plus the pre-answered decision checkpoint)
- **Files modified:** 8

## Decision checkpoint (answered before execution)

`.planning/STATE.md`, "Gate A — Phase 12": the maintainer typed **"grant gate a"** to a message that listed the disclosures and said to reply that or name the item to change. No item was named, so the record reads it as accepting all of them (**accept-all**). Not asked again. It is a receipt, not proof of identity.

## Accomplishments

- Activation read rules in `_safety_state`: `WITNESS_NAME`, `read_witness`, `activation_state`; version 2 records; no writer.
- `command_claim` registers a duplicate of the owner's command-lock descriptor as the held claim. It changes no record and no epoch. `require_held` and `acquire` are unedited.
- `Source.list_comments`: 50 per page, at most 20 pages, 8 MiB per page, two identical complete reads.
- `intake_context` builds and configures the store for one checked command; `job intake` queues fresh comments oldest first by creation time.
- `_nomination_queue.py` added to the pinned `_NOMINATION_CONNECTED` modules.

## Task Commits

1. **Task 1 RED:** `2c8a3e3` (test). Three cases failed on assertions: two on "safety state refused: unreadable" (version 2 not yet readable), one because `intake` did not exist.
2. **Task 1 GREEN:** `409791d` (feat).
3. **Task 2:** `33c0819` (test). No product change was needed (see Deviations).

## Verification

| Command | Observed |
|---|---|
| `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -q test_intake_tracer` (after Task 1) | 3 tests, OK |
| same (after Task 2) | 39 tests, OK |
| `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -q test_intake_tracer test_safety_state test_state_genesis test_nomination_tracer test_nomination_imports test_controller_claim test_controller_plumbing test_capacity_safety test_disposition_integration_offline test_effect_callsites test_operator_exits` | 342 tests, OK, 220 s |
| `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B tests/real_home_guard.py` (full suite, includes `test_nomination_run`) | 1224 tests, OK, 0 real-home fallbacks, 1165 s |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep … _controller_claim.py \| grep -c "def command_claim"` | 1 (expected 1) |
| `grep … _nominated_comment.py \| grep -c "def list_comments"` | 1 (expected 1) |
| `grep -rnE "write_witness\|upgrade_record\|activate_intake" factory scripts …` | 0 (expected 0) |

All on macOS, Python 3.14.7. **NOT RUN:** Linux, Python 3.10, CI, real GitHub, any real HOME.

The tracer feedback gate (end-of-phase mode, automated verify only) passed: the tracer was green before its commit and again in both later runs.

## Deviations from Plan

### Small additions and interpretations

1. **[Rule 3] Three helpers the plan did not name:** `_controller_claim.owns_command_lock` (intake_context must know it owns the lock), `_safety_state.read_witness` (the allowlist path is only in the witness) and `_nominated_runner.write_intake_note`. Commit `409791d`.
2. **[Rule 2] Header check placed before the ledger check** in `require_state`. After it, a caller using `ledger_later=True` would have skipped the header when the ledger was also unavailable. Covered by `test_missing_header_is_not_hidden_by_an_unavailable_ledger`. Commit `409791d`.
3. **`command_claim` also refuses a released claim record**, read as "no holder", as `job` already reads it.
4. **Output lines.** A candidate that already has a record prints `IGNORED_DUPLICATE` (the plan says "skip"). With no candidate, `job intake` prints `issue #N: no /factory run comment`.
5. **Task 2 tests passed without product changes**, because Task 1 had already built the refusals. One test assumption of mine was wrong and was corrected (limit 3 below). No separate RED exists for Task 2.
6. **RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.**
7. **`requirements-completed` left empty** although the template says to copy the plan's list: the dispatch forbids ticking requirements and neither is complete.
8. **Full suite run**, beyond the plan's list, because the pinned-module list and the state reader changed.

No existing test file was edited. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Known limits for later plans

1. **`activation_state` says "active" with a missing or wrong store header.** `require_state` refuses it. Plans 12-10 and 12-11 must not read "active" as healthy.
2. **A state reset of an activated account reads "partial"**, because the witness stays (12-11 plans re-activation).
3. **A refusal by the store itself (older than 7 days, tombstone ceiling) leaves an unused `intake/c-<id>.json`**: the note is written before `store.admit`, so a queued record never lacks one. Readers of notes must start from records, not from notes.
4. **A resume candidate is only reported.** No cutoff is applied to it; 12-03 and 12-08 must apply the activation and pause cutoffs before anything resumes.
5. **A paused job admitted by another checkout is not seen as paused**: its fresh comment becomes `IGNORED_DUPLICATE` and is consumed.
6. **Only commands on `main()`'s generic controller branch enter `intake_context`.** `controller-init`, `-claim`, `-check`, `-takeover`, `-release`, `clear-pause`, `gate` and `dispatch` do not yet (12-04, 12-05).
7. **With no safety state or session, `job intake` refuses at the controller check**, with that check's text and not the word "inactive".

## Interfaces later plans will use

- `intake_context(root, lease, claim=True)` reads `lease.record` and `lease.state_root`; yields `.store .source .allowlist_check .authority .state_root .record`.
- `Source.list_comments(issue)` returns `{comment_id, author_id, body, created_at}` dicts.
- `intake_fixtures.activate(home, *, checkout, repository, repository_id, allowlist, now)`; `IntakeCase.activate(now=None)`. The fake `gh` serves only repository, issue, comment, listing, permission GETs and `issue list`; anything else is logged to `writes.log` and fails. `mutations` can change comments, or create a file, after a chosen request.

## Issues Encountered

None beyond the items above.

## User Setup Required

None. The allowlist file and activation belong to plan 12-11 and need their own approval.

## Next Phase Readiness

12-02 (session admission) can start from the QUEUED record and its c-note. Nothing is activated and no requirement is accepted.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2026-12-31*

## Self-Check: PASSED

The three task commits are ancestors of HEAD, and the two new test files and this SUMMARY exist.
