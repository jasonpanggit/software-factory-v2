---
phase: 12-connected-nomination-intake-and-enforcement
plan: 08
subsystem: infra
tags: [python-stdlib, nomination-intake, resume, effect-ledger, read-back, takeover, intake-07]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-05: sweep, pause and version notes, PAUSED_COMMANDS; 12-06: `active_form`, `require_form`; 12-07: `merge_forms`, the connected-job rule"
provides:
  - "`job resume <job> <approval>` through `RecoveryGate.resume`"
  - "Marked `job reconcile`: read-back of push, pr_create and pr_ready; a merge is never confirmed by read-back"
  - "Publish and merge continuation from the effect ledger (`align_candidate`, `push_confirmed`)"
  - "clear-pause and controller-release refusals for marked jobs; abandon lists unknown ledger effects"
  - "Takeover spends earlier identities of marked jobs, or restricts an unreadable job to abandon"
affects: [12-09, 12-10, 12-11, 12-12]

actuals:
  tokens: 20486   # chars/4 over `git diff 722c53b..9d1912c` (81943 bytes)
  tasks: 3
  commits: 10
commits: 10
plan_head_before: 722c53b44a00034c393f273f40cd7c72e492553e
plan_head_after: 9d1912c9c459ed71a7c027c60b52513f3356f65a

tech-stack:
  added: []
  patterns:
    - "The effect ledger is the evidence and job.json a copy: a command repairs the copy before it acts and never sends a confirmed effect again"
    - "A read-back records only that a state exists, never who produced it"

key-files:
  created:
    - tests/test_intake_resume.py
  modified:
    - factory/bin/job
    - factory/bin/_nominated_runner.py
    - tests/test_intake_sweep.py

key-decisions:
  - "Publish continuation exists only with a connected intake context (258fbde); without one `publish` keeps its old refusal"
  - "Each `job[\"resumes\"]` item also records `merge_authorized`"

requirements-completed: []  # Plan lists INTAKE-07. The dispatch forbids ticking; it is not complete or accepted.

coverage:
  - id: D1
    description: "A paused marked job resumes on a fresh comment and one approval, and publishes without a second push"
    requirement: INTAKE-07
    verification:
      - kind: integration
        ref: "tests/test_intake_resume.py#ResumeTracerTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_resume.py#ResumeRefusalAndSettlingTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Lost saves, failed calls and merges by hand are confirmed, stay UNKNOWN or are abandoned; nothing is replayed"
    requirement: INTAKE-07
    verification:
      - kind: integration
        ref: "tests/test_intake_resume.py#LostSaveTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_resume.py#FailedCallTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_resume.py#MergeResumeTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_resume.py#SecondFormResumeTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "A pause or unknown effect is not left behind by clear-pause or release"
    requirement: INTAKE-07
    verification:
      - kind: integration
        ref: "tests/test_intake_resume.py#OperatorExitTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "Resume works after takeover and changed code; limits hold"
    requirement: INTAKE-07
    verification:
      - kind: integration
        ref: "tests/test_intake_resume.py#TakeoverResumeTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_resume.py#RecoveryLimitTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_resume.py#InterruptedResumeTests"
        status: pass
    human_judgment: false

duration: "not measured (interrupted executor, then close-out)"
completed: 2027-01-01
status: complete
---

# Phase 12 Plan 08: A Paused Marked Job's Way Back Summary

**On an activated temporary account, a paused marked job resumes on a fresh comment and one approval and continues from its last confirmed effect, or stays UNKNOWN until abandoned. Offline with fakes; nothing is activated and no requirement is accepted.**

## How this was closed out

An earlier executor wrote and committed 12-08 (`07bcff6` to `ff42aa4`) and died on a network error before this SUMMARY. A second executor wrote it. It did not re-execute the plan: it read the committed code and tests against the plan, added four test cases (`9d1912c`) and ran the modules below.

- **Not observed:** the earlier executor's RED runs and any test result it saw. The `test` commits precede their `feat` commits in history; that is all that is claimed.
- **Observed:** only the results under "Verification".
- The full suite was started by this executor and stopped on the maintainer's instruction before it finished. It gave no result.

## Task Commits

1. **Task 1:** `07bcff6` (test), `224a82d` (feat)
2. **Task 2:** `67e2a68` (test), `5f9a39e` (feat)
3. **Task 3:** `5bbd677` (test), `cd2b368` (feat)

After the tasks: `d84f0a3` (fix: merge authorization per resume), `258fbde` (fix: continuation needs a context), `ff42aa4` (test: takeover after a release), `9d1912c` (test: close-out cases).

## Coverage of the plan

Test names are in `tests/test_intake_resume.py`. Each row has committed code.

**Task 1**

| Behavior or criterion | Named test |
|---|---|
| intake on a paused job: resume candidate and label, no record, no slot, older queued nomination | `test_intake_takes_no_slot_and_writes_no_record_also_behind_an_older_queued_nomination`; label in `test_a_job_paused_after_its_push_resumes_and_creates_the_pr_without_a_second_push` |
| resume unpauses; publish creates the PR with one push in total | same tracer test |
| refused: stale, edited, unauthorized comment | `test_a_comment_that_is_stale_edited_or_unauthorized_is_refused` |
| refused: wrong pause reason, reused comment | `test_an_approval_that_does_not_fit_the_job_is_refused_and_kept` |
| refused: unconfirmed effect | `test_a_launch_left_unknown_cannot_be_resumed_and_abandon_works` |
| refused: shared pause; job not paused | `test_an_active_shared_pause_refuses_the_resume`, `test_a_job_that_is_not_paused_is_refused` |
| permission restored, no new comment: still paused | `test_restored_permission_without_a_new_comment_resumes_nothing` (added); `test_restored_permission_and_comment_alone_resume_nothing` |
| `def cmd_resume` count is 1 | grep, observed |
| `test_recovery_gate` passes unchanged | observed |

**Task 2**

| Behavior or criterion | Named test |
|---|---|
| refusal before ready or merge leaves no `started`; merge once, ready not repeated | `test_a_comment_edited_before_ready_...`, `test_a_comment_edited_before_the_merge_...` |
| crash after push, PR create, ready, merge confirmation, and a later-round push | `LostSaveTests` (push, PR, later round), `test_a_crash_after_the_ready_was_confirmed_merges_with_one_ready`, `test_a_crash_after_the_merge_was_confirmed_is_recorded_without_a_second_merge` |
| failed push or ready stays unknown until positive evidence | `test_a_failed_push_stays_unknown_until_origin_shows_the_head`, `test_a_failed_ready_stays_unknown_until_the_pr_is_no_draft` |
| create with no saved number, also with the PR replaced | `test_a_pr_whose_number_was_never_saved_is_not_adopted` |
| PR replaced after a confirmed create | `test_a_replaced_pr_is_not_confirmed_and_the_job_keeps_its_number` |
| merge by hand stays UNKNOWN; abandon lists it | `test_a_merge_by_hand_is_never_recorded_as_the_factorys` |
| unknown launch cannot be resumed | `test_a_launch_left_unknown_cannot_be_resumed_and_abandon_works` |
| clear-pause and release refuse | `OperatorExitTests` (both) |
| no second push, ready or merge; no read-back sets merge `confirmed` | counts asserted in the cases above; `marked_read_back` returns `absent` for a merge |

**Task 3**

| Behavior or criterion | Named test |
|---|---|
| paused before a takeover, resumes; earlier identities spent | `test_a_job_paused_before_a_takeover_resumes_with_the_earlier_identities_spent` |
| full documented order after changed code | `test_changed_factory_code_resumes_through_takeover_comment_and_approval` |
| refused takeover writes neither restriction | `test_a_refused_takeover_restricts_nothing` |
| unreadable at takeover stays abandon-only | `test_a_job_unreadable_at_a_takeover_stays_open_to_abandon_only` |
| fourth attempt refused | `test_the_fourth_attempt_after_three_counted_ones_is_refused` |
| crash between intent and apply | `test_a_crash_between_the_intent_and_its_apply_leaves_only_abandon` |
| `test_safety_defects` passes unchanged (one takeover caller) | observed |

## Handoffs

| Handoff | State |
|---|---|
| resume writes `form_reference` and `merge_authorized` into the new comment note and `job["resumes"]` | covered: tracer test |
| resume settles started and unknown entries and records versions in the same command | code was there; direct tests added (`..._settles_an_unknown_push_...`, `..._settles_an_unknown_pr_create_...`) |
| publish continuation when the comment was lost between push and PR creation | covered: tracer test; guard test added (`..._continues_only_with_no_pr_and_origin_at_the_head`) |
| a spent second merge form can be replaced | covered: `SecondFormResumeTests` |
| clear-pause and controller-release refuse for a marked job's open effects or pause | covered: `OperatorExitTests`. clear-pause counts open effects; release counts the pause |
| abandon lists unconfirmed merge and other unknown entries of a readable job | covered: hand-merge test and unknown-launch test (closes 12-05 limit 8) |
| 12-07 gap fix matches STATE.md's rule | matches, read in `e20fb54`. One planned exception: see below. `12-07-SUMMARY.md` has its dated addition |

**The one exception to "merge-nominated needs the form":** when the ledger already shows the merge confirmed and only the job save was lost, `merge-nominated` records it before reading the approval. The plan orders this; nothing is sent. The command still needs a path argument. A job with a `request` block and no marker never reaches this path.

## Verification

macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -q`, at `9d1912c`.

| Modules / command | Observed |
|---|---|
| Task 1: `test_intake_resume test_recovery_gate test_effect_callsites test_disposition_integration_offline test_capacity_safety` | 227 tests, OK, 398 s |
| Task 2: `test_intake_resume test_operator_exits test_controller_session test_effect_fence test_effect_callsites` | 212 tests, OK, 420 s |
| Task 3: `test_intake_resume test_intake_sweep test_safety_defects test_recovery_gate test_controller_enforcement` | 170 tests, OK, 644 s (the plan estimated about 3 minutes) |
| added cases: `test_intake_resume.ResumeRefusalAndSettlingTests` (before `9d1912c`) | 4 tests, OK |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep -v '^[[:space:]]*#' factory/bin/job \| grep -c "def cmd_resume"` | 1 (expected 1) |

The four added cases needed no production change. One had a wrong expectation of mine (`started`; the sweep records `unknown`), corrected before the commit.

**Also NOT RUN to completion here:** `test_effect_checkpoint test_intake_merge test_intake_finish test_nomination_tracer` (publish and merge modules outside the plan's verify commands). Started at `9d1912c`, stopped after about 18 minutes with no result. The 12-07 gap-fix finding above rests on reading the code; the orchestrator's full suite covers these modules.

**Full suite (`tests/real_home_guard.py`): NOT RUN by this executor (run by the orchestrator).**

**NOT RUN:** Linux, Python 3.10, CI, real GitHub, any model call, any real HOME.

## Deviations from Plan

**1. [Rule 3] Publish continuation is gated on a connected context (`258fbde`).** Saving `push_confirmed` without one broke the existing `tests/test_effect_checkpoint.py`, per that commit's message. No test edit.

**2. [Rule 2] `merge_authorized` is also recorded in `job["resumes"]` (`d84f0a3`).**

**3. One Phase 12 expectation changed:** `test_intake_sweep` now expects `reconcile` to read back a paused marked job. No file that existed at `5e7193c` changed.

**4. Listed but unchanged:** `_effect_checkpoint.py` and `intake_fixtures.py` needed no change.

STATE.md, REQUIREMENTS.md and ROADMAP.md were not touched, as the dispatch requires.

## What later plans need to know

**12-09 (status):** new keys are `job["resumes"]` items `{comment_id, comment_url, login, form_reference, merge_authorized, at}`, `job["merge_observed"]` `{state, head, at, attribution}`, `job["abandon_only"]` and `candidate["push_confirmed"]`.

**12-11 (SKILL.md):**
- Resume approval: action `resume`, keys `job, issue, comment_id, pause_reason` (the label shown), `form_reference` (never used by this job), `merge_authorized` (equal to `auto_merge`). A gate refusal comes after the approval is consumed, so a new approval is needed.
- `resume` settles the ledger but does not repair `job.json`. Run `job reconcile <job>` after it, then the interrupted command. `publish` alone after a lost PR confirmation repairs the record and then exits with "publication already started".
- After a lost ready or second-form attempt, `merge-inputs` refuses until `reconcile`; then a new second form with a new reference is needed.
- A job in a waiting stage that crossed a release and claim needs a takeover before it resumes ("exclusion not established").

## Known limits

Items 1 to 4 were found by reading; no test.

1. If origin's base moves while a push-confirmed job is paused, `publish` refuses and no new candidate can be made: abandon is the way out.
2. A later-round push whose recorded PR does not yet show the head: `reconcile` prints "reconciled" while publication stays `push-started`. Run it again later; `advance gate` still refuses until it is confirmed.
3. `intake` can print "resume candidate" for a job restricted to abandon; `resume` then refuses.
4. Takeover reads the jobs of the checkout it runs in only.
5. A hand-merged job, a create whose PR number was never saved, an unknown launch, an interrupted transition and three counted attempts leave only abandon.

## Known Stubs

None found. `.planning/WINDOWS.md` does not exist, so nothing was appended.

## User Setup Required

None.

## Next Phase Readiness

12-09 can start on these interfaces, subject to the orchestrator's full-suite result. No requirement is accepted and nothing is activated.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2027-01-01*

## Self-Check: PASSED

The ten commits of this plan, `e20fb54` and `722c53b` are ancestors of HEAD, and the new test file and this SUMMARY exist. PASSED covers these facts only, not the full suite.
