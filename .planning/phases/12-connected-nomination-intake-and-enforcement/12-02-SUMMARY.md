---
phase: 12-connected-nomination-intake-and-enforcement
plan: 02
subsystem: infra
tags: [python-stdlib, nomination-intake, session-admission, per-job-approval, crash-recovery]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-01: activation read rules, command_claim, intake_context, job intake, intake_fixtures"
provides:
  - "`job intake-next`: offers the oldest valid queued nomination as JSON; admits nothing"
  - "`job admit <approval>`: one single-use approval of action `admit` gives one marked job"
  - "`cmd_create(..., session=)`: every session check inside cmd_create under the creation lock"
  - "Owner note `intake/j-<job>.json` and `NominationStore(..., owner_jobs=)`, so only the owning checkout can close a bound record"
affects: [12-03, 12-05, 12-06, 12-08, 12-09, 12-10, 12-11]

actuals:
  tokens: 15556   # chars/4 over `git diff dfcb96f..7881bf5`
  tasks: 3
  commits: 6
commits: 6
plan_head_before: dfcb96fc3f672181014a91598c67f26dea04bde2
plan_head_after: 7881bf5dc17762ec39c6b7c1538271f974affb4f

tech-stack:
  added: []
  patterns:
    - "Publication order: form binding, owner note, store binding, staged folder, rename, published mark"
    - "A job folder appears only with job.json inside it"

key-files:
  created:
    - tests/test_intake_admission.py
  modified:
    - factory/bin/job
    - factory/bin/_nominated_runner.py
    - factory/bin/_nomination_store.py
    - tests/intake_fixtures.py

key-decisions:
  - "`sync` no longer rewrites `job.intake` from intake.md for a job with a `request` key (maintainer-confirmed risk and surfaces)"
  - "The queued comment's c-note is checked before the approval is consumed"
  - "Unknown-owner warnings go to stderr, so `intake-next` stdout stays JSON"

requirements-completed: []  # Plan lists INTAKE-02 and INTAKE-03. The dispatch forbids ticking; neither is accepted.

coverage:
  - id: D1
    description: "A queued comment and one approval give one marked job recording requester id, login, comment id and URL"
    requirement: INTAKE-02
    verification:
      - kind: integration
        ref: "tests/test_intake_admission.py#AdmissionTracerTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "Mismatched, reused, wrong-action or stale approvals and ineligible comments create no job; the session keyword alone creates none"
    requirement: INTAKE-02
    verification:
      - kind: integration
        ref: "tests/test_intake_admission.py#AdmissionRefusalTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_admission.py#SessionKeywordTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Interrupted admission is settled by the next intake and leaves no half-bound job"
    requirement: INTAKE-03
    verification:
      - kind: integration
        ref: "tests/test_intake_admission.py#InterruptedAdmissionTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "A second checkout never closes a record whose owning checkout is unknown or holds the job"
    requirement: INTAKE-03
    verification:
      - kind: integration
        ref: "tests/test_intake_admission.py#TwoCheckoutTests"
        status: pass
    human_judgment: false
  - id: D5
    description: "The approval carries the maintainer's own answer"
    verification: []
    human_judgment: true
    rationale: "The file is written by the orchestrator session; its authenticity rests on instruction only."

duration: 34min
completed: 2026-12-31
status: complete
---

# Phase 12 Plan 02: Session Admission Summary

**On an activated temporary account, `job intake-next` offers the oldest queued comment and `job admit` turns it into one marked job under a single-use per-job approval. An interrupted admission is settled by the next intake, and only the owning checkout can close a bound record. Nothing activates.**

## Performance

- **Duration:** 34 min (2024 s from start to these figures, about 22 min of it test runs)
- **Started:** 2026-12-31T16:07:28Z
- **Completed:** 2026-12-31T16:41:12Z
- **Tasks:** 3 of 3
- **Files modified:** 5

## Task Commits

1. **Task 1 RED:** `143b6eb` (test). Failed on an assertion: `job` had no `intake-next`.
2. **Task 1 GREEN:** `c0d4891` (feat). Tracer gate (end-of-phase, automated verify only) passed before expansion.
3. **Task 2:** `6602fca` (test). No product change was needed; no separate RED exists.
4. **Task 3 RED:** `4bc5e7c` (test). Two cases failed with `closed-unpublished`: the defect the task describes.
5. **Task 3 GREEN:** `4af56d4` (feat).
6. **Follow-up:** `7881bf5` (fix), keeps the refusal text when an admitter fails inside the queue pass.

RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.

## Verification

All on the final code, macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -q`.

| Modules / command | Observed |
|---|---|
| `test_intake_admission test_intake_tracer` | 62 tests, OK, 120 s |
| `test_intake_admission test_nomination_tracer test_controller_claim test_capacity_safety test_disposition_integration_offline test_effect_callsites test_operator_exits` | 266 tests, OK, 139 s |
| `test_nomination_run` | 23 tests, OK, 503 s |
| `test_intake_admission test_nomination_store test_state_genesis` | 53 tests, OK, 76 s |
| the other 45 `tests/test_*.py` modules, in one run | 889 tests, OK, 530 s |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep -v '^[[:space:]]*#' factory/bin/job \| grep -c "session=None"` | 1 (expected at least 1) |
| `grep -v '^[[:space:]]*#' factory/bin/_nomination_store.py \| grep -c "owner_jobs"` | 5 (expected at least 2) |

**NOT RUN:** `tests/real_home_guard.py` (the real-HOME fallback check), Linux, Python 3.10, CI, real GitHub, any real HOME, `bin/route` or `job advance` on a session-admitted job.

## Deviations from Plan

**1. [Rule 2] `sync` guard.** `sync` rewrote `job.intake` from `intake.md` for any job without `admission`, which would drop `source` and `reference` and take risk and surfaces from a file in the job folder. It now also skips jobs with a `request` key. Unmarked jobs are unaffected. `c0d4891`.

**2. [Rule 2] Two extra pre-approval checks.** The c-note must exist and match the nomination key (the job's requester login and URL come from it). `cmd_create` also requires `issue` unset and `nomination.issue == number` before it fetches anything. `c0d4891`.

**3. [Rule 3] `session_issue`** fetches the issue for a session admission, because `creation_issue` ends the process with `die`. In `cmd_create`, a `ValidationError` on the session path is now settled and raised as `Refused`; other paths are unchanged.

**4. Helpers the plan did not name:** `job.require_intake`, `reconcile_intake`, `queue_pass`, `offer`, `session_checks`, `consume_admit_approval`, `finish_admission`, `publish_session_job`; `_nominated_runner.read_intake_note`, `reserved_job_ids`.

**5. `intake-next` exits non-zero** when the pass stops without an offer while entries are still queued (for example an unreadable re-check), instead of printing "nothing queued".

**6. The plan's two-checkout scenario needs a gone checkout.** The claim cannot leave a readable checkout with unfinished work: takeover and claim both refuse. So "A crashes after job.json, B marks it ADMITTED" is tested as: A crashes, A is renamed away, B takes over with `claim-override`, A is restored, B runs `intake`. No product code was added for this.

No existing test file was edited. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Interfaces later plans use

- `admit` approval (owner-only, outside the checkout, at most 4096 bytes): `approved, action="admit", repository_id, repository, reason` plus `issue, comment_id, target_job, issue_digest, model_policy, intake_acceptance, reopen_job, merge_authorized`. `merge_authorized` must be exactly the config's `auto_merge`; `intake-next` does not print it. `reopen_job` must be null until 12-03.
- `intake-next` keys: `comment_id, issue, requester_id, requester_login, comment_url, title, body, issue_digest, target_job, model_policy, slot_free, blocked`; or the line `nothing queued`. `blocked` is one of: issue is not open; needs a nonempty title and body; `allow-new needed`; `issue already has job X; …`; `no free slot`.
- Job: `nomination {key, digest}`, `request {issue, comment_id, comment_url, requester_id, requester_login, form_reference, merge_authorized, reopened_job}`, `intake {…, source "maintainer", reference}`, stage `intake`, no `admission`.
- `intake/j-<job>.json`: `{version, job, issue, key, checkout, admitted_at}`. New job numbers skip every number in these names and in store records.

## Known limits for later plans

1. **The concurrency slot is counted per checkout.** `require_slot` sees only this checkout's jobs. After a `claim-override` for a gone checkout, that checkout's unfinished job does not count in the new one, also if it comes back. 12-03 plans to add the store's bound jobs for the same issue only.
2. **The oldest entry can wedge the queue** (issue closed or empty) until 12-03's `reject-intake`. An entry whose issue already has an unmarked job is consumed as `IGNORED_DUPLICATE`, with the approval, if admitted.
3. **An invalidated entry disappears without a message** from `intake-next`; only the store records `INVALID`.
4. **A crashed admission stays listed** as an unfinished `admit` action in `controller-status`. Its job number is never reused, so no later action covers it. Nothing refuses on it.
5. **A bound record with no owner note is now never closed on an activated account.** Only the session path writes the note. The grant runner passes no `Nomination` to `cmd_create` today.
6. **The job's intake stage already says `DECISION: ACCEPT`.** 12-05 and 12-11 must not launch an intake agent for it; the `intake` role is not refused yet.
7. **Admitted job folders and files are owner-only** (0700/0600) until a later save replaces `job.json`.

## User Setup Required

None. Activation and the allowlist belong to plan 12-11 and need their own approval.

## Next Phase Readiness

12-03 can build on the queued-to-admitted path. No requirement is accepted and nothing is activated.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2026-12-31*

## Self-Check: PASSED

The six task commits are ancestors of HEAD, and the new test file and this SUMMARY exist.
