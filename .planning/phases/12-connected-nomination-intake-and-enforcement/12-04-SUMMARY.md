---
phase: 12-connected-nomination-intake-and-enforcement
plan: 04
subsystem: infra
tags: [python-stdlib, nomination-intake, effect-checkpoint, launch-check, pause-reasons]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-01: intake_context, command_claim; 12-02: marked session job; 12-03: cutoffs, queue pass"
provides:
  - "`_nominated_runner.check_marked_launch`, `RecordedSource`, `pause_label`"
  - "`intake_context` configures the per-effect checkpoint; `dispatch` and `gate` enter it"
  - "Pause reasons `effect unconfirmed`, `shared safety pause`, `factory code changed`"
  - "`_nominated_comment.CommentDeleted`"
affects: [12-05, 12-06, 12-07, 12-08, 12-09, 12-10]

actuals:
  tokens: 8749    # chars/4 over `git diff b1b4bbb..10a42c7` (34996 bytes)
  tasks: 2
  commits: 5
commits: 5
plan_head_before: b1b4bbb76e3221aa9e2d56ea38b9723de46a45ba
plan_head_after: 10a42c701e667d904e3b0dabc27bcd29fb2f9e80

tech-stack:
  added: []
  patterns:
    - "A marked job's launch is checked whether or not the Git guard is active"
    - "A launch effect is bound to role, round, session id and candidate head"

key-files:
  created:
    - tests/test_intake_effects.py
  modified:
    - factory/bin/dispatch
    - factory/bin/gate
    - factory/bin/job
    - factory/bin/_nominated_runner.py
    - factory/bin/_nominated_comment.py
    - factory/bin/_effect_checkpoint.py
    - factory/bin/_nomination_authority.py
    - tests/intake_fixtures.py

key-decisions:
  - "The login for a permission read before any re-fetch is the newest receipt note of that author id"
  - "A comment that answers 404 but is still listed is not treated as deleted by the queue pass"

requirements-completed: []  # Plan lists INTAKE-06. The dispatch forbids ticking; it is not complete or accepted.

coverage:
  - id: D1
    description: "A marked job's probe and role launch re-check comment and eligibility before and after"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_effects.py#LaunchTracerTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Each pause reason maps to a D-09 label or UNKNOWN"
    requirement: INTAKE-06
    verification:
      - kind: unit
        ref: "tests/test_intake_effects.py#PauseLabelTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Deleted comment, unreadable repository, uncertain permission and a left-over effect pause with their reasons"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_effects.py#PauseReasonTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "How real GitHub and a real Copilot launch behave (404 text, permission reads, probe)"
    verification: []
    human_judgment: true
    rationale: "Only fake gh and copilot were used."

duration: 63min
completed: 2026-12-31
status: complete
---

# Phase 12 Plan 04: Launch Check and Pause Reasons Summary

**On an activated temporary account, a marked job's model probe and role run are refused and the job is paused when its comment or its author's eligibility is lost, and pause reasons have fixed labels.**

## Performance

- **Duration:** 63 min, mostly test runs (two full suite runs of about 23 min each)
- **Started:** 2026-12-31T17:45:57Z
- **Completed:** 2026-12-31T18:48:30Z
- **Tasks:** 2 of 2
- **Files modified:** 9

## Task Commits

1. **Task 1 RED:** `14c3bbc` (test). 5 failures and 4 errors in 10 tests.
2. **Task 1 GREEN:** `6fbd0dd` (feat). Tracer gate (end-of-phase, automated verify only) passed.
3. **Task 2 RED:** `1da4ea3` (test). 2 failures and 9 errors in 12 tests.
4. **Task 2 GREEN:** `cc3b234` (feat).
5. **Fix:** `10a42c7`, for an existing test that failed in the first full run.

RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.

## Verification

macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B`.

| Modules / command | Observed |
|---|---|
| `tests/real_home_guard.py`, full suite, final code | 1305 tests, OK, 0 real-home fallbacks, 1372 s |
| `-m unittest -q test_nominated_runner test_intake_effects test_effect_callsites test_effect_checkpoint test_disposition_integration_offline test_controller_plumbing test_controller_enforcement` (final code) | 275 tests, OK |
| Task 1 verify: `test_intake_effects test_effect_callsites test_effect_checkpoint test_disposition_integration_offline test_controller_plumbing` (at `6fbd0dd`) | 160 tests, OK |
| Task 2 verify: `test_intake_effects test_effect_checkpoint test_effect_fence test_recovery_gate test_nomination_invalidation test_nomination_queue test_nomination_provenance` (before `cc3b234`) | 105 tests, OK |
| first full run (before `10a42c7`) | 1305 tests, 1 failure (deviation 1) |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep … _nomination_authority.py \| grep -c "effect unconfirmed"` | 1 (expected at least 1) |
| `grep … _nominated_comment.py \| grep -c "HTTP 404"` | 2 (expected at least 1) |

**NOT RUN:** Linux, Python 3.10, CI, real GitHub, real Copilot, any real HOME. `job publish` and `job merge-nominated` on a marked job (12-06, 12-07).

## Deviations from Plan

**1. [Rule 1] The session id is read once, and only if present.** The plan has each call site pass `argv[argv.index("--session-id") + 1]`. The existing `test_dispatch_stops_after_probe_if_guard_changes` drives `dispatch` with an argv without that flag, so this raised before the probe. A marked launch without a session id is refused "unbound effect". `10a42c7`.

**2. [Rule 1] `job`'s queue pass changed (not in the plan's file list).** With a 404 now read as a deletion, 12-03's test "listed but not readable stays queued" failed: the entry would be marked invalid. The wrapper reports a 404 that the listing contradicts as unreadable. Pauses of a job still follow the plan's rule. `cc3b234`.

**3. [Interpretation] Recorded logins.** The plan says "the job's c-notes". The checkpoint gives only an author id, so the newest note with that id is used. `permission` still requires the numeric id to match.

`check_marked_launch` takes `root` as the plan specifies and does not use it.

No existing test file was edited. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Interfaces later plans use

- `check_marked_launch(root, job, role, stage, *, session_id)` raises `CheckpointRefused`; `.category` is the pause cause (for example `permission uncertain`).
- `pause_label(reason, cause=None)`: "comment edited or deleted", "author no longer permitted or allowlisted", "GitHub check unavailable or unclear", "an effect's outcome unconfirmed", "shared safety pause", "factory code changed", else "UNKNOWN".
- Launch digest: `bind_digest("launch", job_id, {"role", "round", "session", "head"})`.
- `tests/intake_fixtures.LaunchCase`: admitted job, `to_spec`, fake `copilot` with one action per probe or role run (`on_copilot`), `dispatch`, `authority`. The fake `gh` accepts `hidden=True` (everything answers 404).

## Known limits for later plans

1. **No pause note is written.** 12-05 owns `intake/p-<job>.json`: `paused_at` must be rewritten at every new pause and removed when unpaused, or a comment made between two pauses could resume.
2. **No cause is recorded.** Until 12-05 keeps the refusal category, an uncertain permission would be labelled "author no longer permitted or allowlisted".
3. **An unreadable allowlist is also labelled that way** (`_eligibility` reports it as ineligible). Found by reading; no test.
4. **A left-over effect is noticed only at the role boundary**, so the model probe is still sent once before the pause. 12-05's entry sweep is the fix.
5. **A marked job skips `check_launch_boundary`, also under the Git guard** (the plan's `elif`). No current path gives a grant-runner job the marker; 12-10 should keep it so.
6. **`dispatch` started as a factory child cannot hold the claim:** a marked job is refused "claim not held" at the role boundary, after the probe.
7. **`gate` only enters `intake_context`.** It has no marked-job check until 12-05.
8. **A loss during a launch, or a crash, leaves it UNKNOWN** (P-04). A launch has no read-back.

## Known Stubs

None found.

## User Setup Required

None.

## Next Phase Readiness

12-05 can build the sweep, pause notes and version records on these reasons. No requirement is accepted and nothing is activated.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2026-12-31*

## Self-Check: PASSED

The five task commits are ancestors of HEAD, and the new test file and this SUMMARY exist.
