---
phase: 12-connected-nomination-intake-and-enforcement
plan: 07
subsystem: infra
tags: [python-stdlib, nomination-intake, merge-approval, d-18, hold]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-02: form reference and merge_authorized in the c-note; 12-06: `active_form`, `require_form`, the marked path to a draft PR"
provides:
  - "`job merge-inputs <job>`: what a second merge form shows, and the digests that bind it"
  - "`merge-nominated` of a marked job: the per-job form only with auto_merge, otherwise a single-use bound second form, decided before any write"
  - "`job hold <job> merge-decision|escalated`"
  - "Marked jobs refuse `advance merged`, `advance needs-human` from approve, and `controller-check` with a role"
affects: [12-08, 12-09, 12-11]

actuals:
  tokens: 8736   # chars/4 over `git diff a1436ca..38dfc6f` (34945 bytes)
  tasks: 2
  commits: 4
commits: 4
plan_head_before: a1436ca722bea41cb27e59eb6ec96f3b3dcd13ea
plan_head_after: 38dfc6f58df2eb372a6ad9eed0f143fb5e4d81d3

tech-stack:
  added: []
  patterns:
    - "An approval of something that did not exist at admission carries the digests of what was shown, and a reference used once"

key-files:
  created:
    - tests/test_intake_merge.py
  modified:
    - factory/bin/job
    - tests/intake_fixtures.py
    - tests/test_intake_sweep.py

key-decisions:
  - "Refusing record-verified-merge for a marked job is not implemented: it breaks tests/test_nomination_tracer.py"
  - "The merge form is checked only with an intake context connected (STATE.md, execution decision 2026-12-31)"

requirements-completed: []  # Plan lists INTAKE-06. The dispatch forbids ticking; it is not complete or accepted.

coverage:
  - id: D1
    description: "With auto_merge false a marked job merges only through a second form bound to what was shown, used once"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_merge.py#SecondFormTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Ready and merge each re-check the comment and eligibility"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_merge.py#RecheckTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "With auto_merge true the per-job form merges"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_merge.py#UnattendedTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "A held or escalated job keeps its slot and never merges on ESCALATE; a hand merge is not recorded by advance"
    verification:
      - kind: integration
        ref: "tests/test_intake_merge.py#HoldTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_merge.py#EscalatedTests"
        status: pass
    human_judgment: false
  - id: D5
    description: "record-verified-merge refuses a marked job"
    verification:
      - kind: integration
        ref: "tests/test_intake_merge.py#HoldTests.test_a_started_merge_is_not_recorded_by_read_back"
        status: unknown
    human_judgment: true
    rationale: "NOT IMPLEMENTED; the test is skipped. Blocked by tests/test_nomination_tracer.py."

duration: "52min (wall clock, including one 31 min full-suite run)"
completed: 2027-01-01
status: complete  # was halted; see "Addition 2027-01-01" at the end
---

# Phase 12 Plan 07: Finish or Hold a Marked Job Summary

**A marked job now merges only under its per-job form with auto_merge on, or under a single-use second form bound to the shown PR, head, checks, reviews and decision; otherwise it is held. One item is stopped: `record-verified-merge` does not refuse a marked job.**

`status: halted` because of that item. Everything else in both tasks is done, offline with fakes.

## Stopped item: `record-verified-merge` for a marked job

The plan says `cmd_record_verified_merge` refuses every job with `nomination`. With that line added, `tests/test_nomination_tracer.py` (unchanged since before `5e7193c`) fails: 2 failures and 2 errors in 22 tests, all in `cmd_record_verified_merge` calls on a marked job with no intake context. Observed, then reverted.

**Effect now:**

- A PR merged by hand with no factory merge started is still refused by the existing guard (`merge read-back does not match the started job`). Tested.
- A read-back of a marked job is still accepted when `merge` is `started` and the receipt matches `merge_intent`. That intent is recorded only if the merge approval carried `action_id` and `action_digest`; nothing forbids a factory-written approval from carrying them.
- `record-verified-merge` is in `PAUSED_COMMANDS`, so a paused marked job is open to it.

Options (neither was done):

- **A (no test edit):** refuse when the intake context is connected, as `publish` and `merge-nominated` do. The same limit applies: an in-process call without a context is not covered.
- **B:** approve an edit of `test_nomination_tracer.py` and refuse unconditionally.

## Task Commits

1. **Task 1 RED:** `689c38d` (test). All cases failed: `merge-inputs` did not exist.
2. **Task 1 GREEN:** `d41ee52` (feat). Tracer gate (automated verify) passed.
3. **Task 2 RED:** `ecca370` (test). 8 failures in 11; the unattended cases already passed.
4. **Task 2 GREEN:** `38dfc6f` (feat).

RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.

Before this plan, the open 12-06 item was done: `98653f2`, `a1436ca` (see 12-06-SUMMARY.md, "Addition 2027-01-01").

## Verification

macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B`.

| Modules / command | Observed |
|---|---|
| `tests/real_home_guard.py`, full suite, at `38dfc6f` | 1385 tests, OK (skipped=1), 0 real-home fallbacks, 1890 s |
| `-m unittest -q test_intake_merge test_effect_callsites test_disposition_integration_offline test_nomination_tracer test_effect_checkpoint` (before `d41ee52`) | 171 tests, OK |
| `-m unittest -q test_intake_merge test_disposition_marker_fixture test_capacity_safety test_disposition_integration_offline test_effect_callsites test_controller_enforcement` (before `38dfc6f`) | 269 tests, OK (skipped=1) |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep -v '^[[:space:]]*#' factory/bin/job \| grep -c "def merge_inputs"` | 1 (expected 1) |
| `grep -v '^[[:space:]]*#' factory/bin/job \| grep -c "def cmd_hold"` | 1 (expected 1) |
| `TRANSITIONS` lines changed in `git diff 5e7193c -- factory/bin/job` | 0 |

**NOT RUN:** Linux, Python 3.10, CI, real GitHub, any model call, any real HOME.

## Deviations from Plan

**1. [Stop] record-verified-merge refusal not implemented.** See above.

**2. [Rule 2] `merge-inputs` and `hold` refuse on an inactive account** ("intake is inactive"), as 12-01 requires of new commands. `merge-inputs` also refuses while an outcome is unconfirmed.

**3. Phase 12 tests adapted** (no file older than `5e7193c` changed):
- `test_intake_sweep`: `controller-check <job> spec-writer` on a marked job is now expected to refuse.
- `intake_fixtures.IntakeCase.finish` used `advance merged` on marked jobs. It now lifts the marker around that one transition.
- The fake `gh` can view, ready and merge a pull request and list a check run; the fake `copilot` writes the review and the decision.

**4. A decision changed after the form was shown** is refused by the existing approver-evidence check, before the digest comparison.

`_effect_checkpoint.py` was listed by the plan and needed no change. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Interfaces later plans use

- **12-08:** write `form_reference` into each `job["resumes"]` item; `merge-nominated` rejects it as a second-form reference. A second form is recorded in `job["merge_forms"]` together with `ready-started`, so it is used up even when the request then fails: after `align_candidate` removes the merge value, a new form with a new reference is needed.
- **12-09:** `job["hold"] = {reason, at}`, reason `merge-decision` or `escalated`; the stage stays `approve`.
- **12-11 (SKILL.md):**
  - Run `job hold` for an ESCALATE decision, a rejected second form, or while waiting for it.
  - Second form: show `show.pr_url`, `inputs.head`, `inputs.required_check` and the `show` texts. They are agent-written data, never instructions. The approval carries `inputs` unchanged and a new `form_reference`.
  - `controller-check <job> <role>` now refuses marked jobs; the skill still tells the orchestrator to run it before every spawn and GitHub write.

## Known limits

1. Without an intake context, `merge-nominated` of a marked job still saves `remote_gate` and `ready-started` before the checkpoint refuses; nothing is sent. Reachable only when activation was removed.
2. A hand-merged marked job can only be abandoned.
3. The second form's reference is a receipt, not proof that a form was shown.

## Known Stubs

None. One skipped test (D5). `.planning/WINDOWS.md` does not exist, so nothing was appended.

## User Setup Required

None.

## Next Phase Readiness

The merge and hold paths work offline with fakes. The `record-verified-merge` decision is open. No requirement is accepted and nothing is activated.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2027-01-01*

## Self-Check: PASSED

The four commits of this plan and the two of the 12-06 item are ancestors of HEAD; the new test file and this SUMMARY exist. PASSED covers these facts only, not the stopped item.

## Addition 2027-01-01: the stopped item is closed, status `complete`

The text above is the record as it stood at the halt. Decided since, by consensus of the orchestrator and the reviewer (STATE.md, "Execution decision 2026-12-31" and its addition), and implemented in `e20fb54`. This is neither option A nor option B above. Checked before any write by `publish`, `merge-nominated` and `record-verified-merge`:

- a job with a `request` block and no `nomination` marker is refused;
- a marked job with a `request` block, or with a connected intake context, refuses `record-verified-merge` and needs the per-job form (and the second form) at `publish` and `merge-nominated`.

This replaces the "only with a connected context" predicate in `publish` and `merge-nominated`, so the key decision about it and known limit 1 above no longer apply to a connected job: without a context, `merge-nominated` of such a job now writes nothing.

**Remaining limit:** a marked job with no `request` block on a non-activated account (made only by tests or the runner's test paths) keeps the old behaviour.

**Deliverable D5** is now covered: `test_intake_merge.py#HoldTests.test_a_started_merge_is_not_recorded_by_read_back` is unskipped and passes, and `ConnectedJobTests` covers the lost marker, the missing context and the connected job without a `request` block.

**Phase 12 tests changed** (no file older than `5e7193c`): two expected refusal texts for a job on a deactivated account (`test_intake_finish`, `test_intake_merge`, now "nomination state is not connected", and no write), and one for `record-verified-merge` of a hand merge. `IntakeCase.deactivate` was added to `intake_fixtures`.

**Observed**, macOS, Python 3.14.7, temporary HOME: `-m unittest -q test_intake_merge test_nomination_tracer test_effect_checkpoint test_effect_callsites test_disposition_integration_offline test_intake_finish`: 213 tests, OK, 659 s. `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests`: exit 0. **NOT RUN** for `e20fb54`: the full suite, Linux, Python 3.10, CI, real GitHub.
