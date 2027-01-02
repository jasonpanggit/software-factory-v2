---
phase: 12-connected-nomination-intake-and-enforcement
plan: 05
subsystem: infra
tags: [python-stdlib, nomination-intake, effect-ledger, crash-recovery, pause-notes, version-records]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-01: intake_context; 12-02: marked session job; 12-03: issue_cutoff and pause note reader; 12-04: launch check, pause reasons, pause_label"
provides:
  - "`_nominated_runner.sweep_marked`, `note_refusal`, `record_versions`, `versions_match`; `context.unreadable`, `context.newly_paused`"
  - "`intake/p-<job>.json` and `intake/v-<job>.json`; `_effect_checkpoint.configure(..., pin_check=None)`"
  - "`require_job` refuses a paused, changed, unreadable or comment-lost marked job"
  - "`job intake` and `job controller-takeover` record a code pause before any comment is judged"
affects: [12-06, 12-07, 12-08, 12-09, 12-10, 12-11]

actuals:
  tokens: 15586   # chars/4 over `git diff 8c64cbb..453ca64` (62342 bytes)
  tasks: 3
  commits: 6
commits: 6
plan_head_before: 8c64cbb61be4e0f83868e7dc6dc56a8b9c01a2df
plan_head_after: 453ca64909b99064449ae46536c07e8f409d89dc

tech-stack:
  added: []
  patterns:
    - "The lock owner sweeps marked jobs on entry and exit of intake_context; a factory child never does"
    - "A marked job's enforcing files are compared with its last version record at require_job, at each effect and in the sweep"

key-files:
  created:
    - tests/test_intake_sweep.py
  modified:
    - factory/bin/job
    - factory/bin/gate
    - factory/bin/dispatch
    - factory/bin/_nominated_runner.py
    - factory/bin/_effect_checkpoint.py
    - factory/bin/_controller_claim.py
    - tests/intake_fixtures.py

key-decisions:
  - "A pause note names the active nomination, so a note left from before a resume is replaced"
  - "An unreadable allowlist, or an eligibility pause with no recorded cause, shows UNKNOWN (D-14)"
  - "A pause by a marked job's own require_job refusal is reported as a checkpoint refusal with a fixed category"

requirements-completed: []  # Plan lists INTAKE-06 and SAFE-02. The dispatch forbids ticking; neither is complete or accepted.

coverage:
  - id: D1
    description: "A left-over effect pauses the job before candidate, runner-check, gate, controller-check or a model probe"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#CrashTracerTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Pause notes are written per pause with their cause and removed after a resume transition"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#PauseNoteTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "A repository-safety report pauses marked jobs; clear-pause, check and release still work"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#SharedPauseTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "Pending or unreadable authority leaves only the approved, logged abandon"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#UnreadableAuthorityTests"
        status: pass
    human_judgment: false
  - id: D5
    description: "Changed enforcing files pause a marked job; a model id change does not"
    requirement: SAFE-02
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#VersionRecordTests"
        status: pass
    human_judgment: false
  - id: D6
    description: "candidate, runner-check, gate and injection refuse a paused job and pause on a lost comment or permission"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#ChokePointTests"
        status: pass
    human_judgment: false
  - id: D7
    description: "Intake and takeover record a code pause before a comment is classified"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_sweep.py#OrderTests"
        status: pass
    human_judgment: false
  - id: D8
    description: "No claim that the interpreter, git, gh, copilot or imported modules are version-checked"
    requirement: SAFE-02
    verification: []
    human_judgment: true
    rationale: "The plan marks this prohibition as verified by judgment; the limit is stated in the code and below."

duration: 55min
completed: 2027-01-01
status: complete
---

# Phase 12 Plan 05: Sweep and Version Records Summary

**On an activated temporary account, a marked job with a left-over effect or changed enforcing files is paused before another job command acts on it, with a timed pause note and a per-job sha256 record. Nothing activates.**

## Performance

- **Duration:** 55 min (3203 s from start to these figures, more than half of it test runs)
- **Started:** 2026-12-31T18:54:36Z
- **Completed:** 2026-12-31T19:47:59Z
- **Tasks:** 3 of 3
- **Files modified:** 8

## Task Commits

1. **Task 1 RED:** `c95729b` (test). 5 failures and 9 errors in 12 tests: a commit after a crashed launch, a passing gate and a sent probe.
2. **Task 1 GREEN:** `72a6212` (feat). Tracer gate (end-of-phase, automated verify only) passed.
3. **Task 2 RED:** `4073cba` (test). 15 failures and 13 errors in 25 tests (counted per subtest); some errors are only the missing functions.
4. **Task 2 GREEN:** `471be2b` (feat).
5. **Task 3 RED:** `d906fc7` (test). 2 failures in 3 tests; the second-intake case already passed.
6. **Task 3 GREEN:** `453ca64` (feat).

RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.

## Verification

macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B`.

| Modules / command | Observed |
|---|---|
| `tests/real_home_guard.py`, full suite, at `453ca64` | 1334 tests, OK, 0 real-home fallbacks, 1488 s |
| Task 1: `test_intake_sweep test_intake_effects test_safety_defects test_controller_claim test_operator_exits test_intake_tracer test_intake_admission test_intake_receipt` (before `72a6212`) | 229 tests, OK |
| Task 2: `test_intake_sweep test_intake_tracer test_intake_admission test_controller_enforcement test_controller_session test_effect_checkpoint test_effect_callsites test_intake_effects test_intake_receipt test_safety_defects test_controller_claim test_operator_exits` (before `471be2b`) | 409 tests, OK |
| Task 3: `test_intake_sweep test_safety_defects test_recovery_gate test_controller_session` (before `453ca64`) | 210 tests, OK |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep -v '^[[:space:]]*#' factory/bin/_nominated_runner.py \| grep -c "def sweep_marked"` | 1 (expected 1) |
| `grep -v '^[[:space:]]*#' factory/bin/_nominated_runner.py \| grep -c "def versions_match"` | 1 (expected 1) |

**NOT RUN:** Linux, Python 3.10, CI, real GitHub, real Copilot, any real HOME.

## Deviations from Plan

**1. [Rule 3] `gate` and `dispatch` changed (not in the file list).** `gate` caught only `ControllerRefused`, so a paused job would have ended in a traceback. Both error handlers call `note_refusal`, as Task 1 says.

**2. [Rule 1] The pause note also stores `active`, the active nomination's key.** "Once per pause" alone keeps an old `paused_at` when a resume and a new pause happen between two sweeps. A resume always replaces the active key.

**3. [Rule 1] Two causes beyond the refusal category.** An unreadable allowlist reaches the checkpoint as "ineligible" and showed "author no longer permitted or allowlisted". It now records `allowlist unreadable`. An eligibility pause first noted by a later command records `cause not recorded`. Both show UNKNOWN (D-14): neither is a GitHub check, and neither shows the author lost anything.

**4. [Rule 3] The resume-candidate label goes to stderr.** 12-01 and 12-03 tests assert the exact stdout line.

**5. [Rule 2] `job intake` refuses, consuming nothing, when the issue's open job is in `context.unreadable`.** Otherwise a job with only an unreadable version record would let the comment be consumed.

**6. [Rule 1] Dot-named files in `factory/bin` are not recorded** (the plan says every regular file). A `.DS_Store` would pause every job; a dot name is never imported or run.

**7. [Rule 2] A failed takeover sweep only warns.** The claim has already moved, so the new token must still be printed.

**8. Small additions.** A stderr line `factory: <job> was paused: <label>` when a sweep pauses. `require_job` names its refusal with an existing checkpoint category (`unconfirmed effect`, `factory code changed`, else `paused`). The fake `copilot` can change a file during a probe or role run. Extra tests for check, release and clear-pause on an activated account.

No file that existed at `5e7193c` was changed. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Interfaces later plans use

- `sweep_marked(root, context)` returns newly paused ids. It runs by itself only for the lock owner with `claim=True`.
- `record_versions(root, state_root, job_id, "resume")`; `versions_match` raises on an unreadable record or file.
- `PAUSED_COMMANDS`: `reconcile`, `record-verified-merge`, `runner-inputs`, `resume` pass `require_job` on a paused job. `abandon` always does.
- `p-<job>.json`: `{version, paused_at, cause, active}`.

## Known limits for later plans

1. **12-08, two traps.** The exit sweep re-pauses a resumed job if any ledger entry is still started or unknown ("effect unconfirmed"), or if `record_versions(..., "resume")` did not run in that command ("factory code changed").
2. **12-06 and 12-07:** a publish or merge that fails after its `before` checkpoint now ends with the job paused at command exit. Their recovery must run under a command in `PAUSED_COMMANDS`.
3. **Not done here:** clear-pause and controller-release do not yet refuse for a marked job's open effects or pause (12-08).
4. **12-10:** the grant runner's admission path records no versions, so such a job on an activated account is paused at its first sweep or `require_job`.
5. **12-11:** document the order takeover, new comment, intake, resume. SKILL.md is a recorded file, so editing it pauses every unfinished marked job.
6. **Kill window:** a command killed after a pause but before its exit sweep leaves no note. The next command notes the pause as of then, without "newly paused"; if that command is `intake`, a comment just posted is consumed and another is needed.
7. **Not version-checked:** the interpreter, git, gh, copilot, imported modules, and any subdirectory of `factory/bin` including `__pycache__` (a package directory there would shadow a module).
8. **Found by reading, no test:** `abandon` of a job with a readable authority does not list its UNKNOWN ledger effects in `unknown_writes`; `unknown_outcomes` reads only the job record.
9. A symlink or unreadable file among the recorded files leaves every marked job open to abandon only until it is removed.

## Known Stubs

None found.

## User Setup Required

None.

## Next Phase Readiness

12-06 and later can build on the choke point. No requirement is accepted and nothing is activated.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2027-01-01*

## Self-Check: PASSED

The six task commits are ancestors of HEAD, and the new test file and this SUMMARY exist.
