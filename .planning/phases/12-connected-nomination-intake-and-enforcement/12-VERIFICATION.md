---
phase: 12-connected-nomination-intake-and-enforcement
verified: 2027-01-01T18:29:01Z
status: gaps_found
score: 4/6 must-haves verified
covered_files:
  - ".github/skills/factory/SKILL.md"
  - ".github/workflows/offline-tests.yml"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-01-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-01-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-02-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-02-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-03-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-03-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-04-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-04-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-05-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-05-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-06-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-06-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-07-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-07-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-08-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-08-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-09-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-09-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-10-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-10-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-11-PLAN.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-11-SUMMARY.md"
  - ".planning/phases/12-connected-nomination-intake-and-enforcement/12-12-PLAN.md"
  - "README.md"
  - "factory/bin/_controller_claim.py"
  - "factory/bin/_effect_checkpoint.py"
  - "factory/bin/_nominated_comment.py"
  - "factory/bin/_nominated_runner.py"
  - "factory/bin/_nominated_validation.py"
  - "factory/bin/_nomination_authority.py"
  - "factory/bin/_nomination_store.py"
  - "factory/bin/_proof.py"
  - "factory/bin/_safety_state.py"
  - "factory/bin/dispatch"
  - "factory/bin/gate"
  - "factory/bin/job"
  - "factory/dashboard.html"
  - "scripts/factory-loop.py"
  - "tests/intake_fixtures.py"
  - "tests/test_intake_activation.py"
  - "tests/test_intake_admission.py"
  - "tests/test_intake_effects.py"
  - "tests/test_intake_enforcement.py"
  - "tests/test_intake_finish.py"
  - "tests/test_intake_merge.py"
  - "tests/test_intake_receipt.py"
  - "tests/test_intake_resume.py"
  - "tests/test_intake_status.py"
  - "tests/test_intake_sweep.py"
  - "tests/test_intake_tracer.py"
covered_digest: "v4:sha256:257331d547f8d5474d3546974fb0a4af56b99d3efb556f30349baaca95a6865e"
behavior_unverified: 0
overrides_applied: 0
gaps:
  - truth: "SC5a / SAFE-01: every command that can act on the target is listed and each applies the checks or refuses"
    status: failed
    reason: "README's own inventory has a row that 'neither checks nor refuses' (L2): orchestrator gh writes and agent spawns, a role process's own tools, checks.sh running branch code, Git and Copilot hooks. Gate A accepted L2 as a risk and states it does not mark SAFE-01 met."
    artifacts:
      - path: "README.md"
        issue: "Commands and paths table, L2 row"
    missing:
      - "Maintainer decision: narrow SAFE-01 to factory commands (and record it), or add controls for the L2 paths"
  - truth: "SC5b / SAFE-02: a run records the exact version of every enforcing module and refuses if one changed"
    status: partial
    reason: "A package directory added to factory/bin beside a module shadows it. Reproduced in a temporary directory: factory/bin/_effect_checkpoint/__init__.py is imported, while both the session pin (code_digest) and the job version record (_enforcing_files) stay unchanged. README says subdirectories are not covered; Gate A items 1-10 do not include this."
    artifacts:
      - path: "factory/bin/_nominated_runner.py"
        issue: "_enforcing_files (line 674) skips every directory"
      - path: "factory/bin/_controller_claim.py"
        issue: "code_digest (line 476) counts regular files only"
    missing:
      - "Refuse any directory in factory/bin other than __pycache__ in both digests, with a test"
  - truth: "Plan 12-12: independent review recorded with dispositions; open items O-08, O-10, O-11, O-13, O-16, O-20, O-22 have dated Phase 12 entries"
    status: failed
    reason: "12-REVIEW.md and 12-12-SUMMARY.md do not exist; no dated Phase 12 entry was found in 08-OPEN-ITEMS.md. A review is reported to be running in parallel."
    artifacts:
      - path: ".planning/phases/12-connected-nomination-intake-and-enforcement/12-REVIEW.md"
        issue: "missing"
    missing:
      - "Finish plan 12-12: record the review and dispositions, add the open-item entries, write the summary"
human_verification:
  - test: "Have a real orchestrator session follow SKILL.md '/factory single <n> on an activated account' (temporary HOME and fakes first)"
    expected: "Every step and approval file works as written, including forms, failed checks, hold, pause and resume"
    why_human: "Tests call the commands; no session has followed the instructions"
  - test: "Activation against the real HOME (needs its own approval), then controller claim and one intake"
    expected: "Account reads active; older comments refused; other paths refused"
    why_human: "Activation is one-way and has only run in temporary HOMEs"
  - test: "Live comment listing, permission read, publish, merge and the builder's no-shell filter (separate Gate B)"
    expected: "GitHub and a GitHub-routed Copilot session behave as the fakes assume"
    why_human: "No real GitHub or model call was made"
  - test: "View the dashboard in a browser with queued, paused, held and UNKNOWN entries"
    expected: "Each state, reason and as-of time is legible and correct"
    why_human: "Visual check"
  - test: "Run the suite on Linux, Python 3.10 and CI"
    expected: "Passes; lock semantics hold"
    why_human: "NOT RUN"
  - test: "Decide D-05: the per-job form asks the maintainer to confirm ui/security surfaces that add no reviewer"
    expected: "Either add the reviewers for nominated jobs, or have the form say the confirmation adds none"
    why_human: "Maintainer decision"
  - test: "Confirm that no activate or state-setup was run against the real HOME (plan prohibition, judgment tier)"
    expected: "None was run"
    why_human: "unverified-prohibition - human review recommended; the verifier does not read the real HOME"
---

# Phase 12: Connected Nomination Intake and Enforcement - Verification Report

**Phase Goal:** A maintainer's `/factory run` comment enters one durable, deduplicated intake on the path that runs,
is re-checked before every protected effect, and cannot be bypassed by another command or a changed module.
**Status:** gaps_found. **Re-verification:** No. **HEAD:** 3e5f921.

The intake, queue, per-effect checks, resume and dashboard are built and wired. The "cannot be bypassed by another
command or a changed module" clause is not fully met. Everything here is offline evidence on an activated temporary
HOME; before activation none of the protections apply. No requirement is ticked by this report.

## Observable Truths

| # | Truth | Status | Evidence |
|---|---|---|---|
| 1 | SC1 admission: only a matching, unedited, allowlisted, permitted comment admits; one job per issue; used comments never admit; renomination after end | VERIFIED (within L1) | `job` intake/admit/nomination_gate; tests_intake_admission (edited, removed author), receipt (7-day age, abandon + allow-new + newer comment), enforcement (held issues) |
| 2 | SC2 queued oldest first, never overtaken, no wait expiry | VERIFIED | `queue_behind_waiting=True`; `test_a_newer_comment_is_never_admitted_ahead_of_an_older_one`, `test_no_free_slot_keeps_the_record_queued_and_the_approval` |
| 3 | SC3 re-check before launch, push, PR, ready, merge; pause; resume only from a fresh comment | VERIFIED | `cmd_publish`, `cmd_merge_nominated` and `dispatch` call `effect_checkpoint`/`role_launch_boundary` before each effect; effects and resume tests (edited before/during launch, before ready/merge, no second push, restored permission alone resumes nothing). The factory publishes no check or status. Role-internal effects stay UNKNOWN (O-13) |
| 4 | SC4 / DASH-04 running, queued, paused with reason, UNKNOWN | VERIFIED | `write_intake_status` -> `intake-status.json` -> `dashboard.html`; test_intake_status (labels, missing or malformed view shows UNKNOWN). Visual check is open |
| 5 | SC5 every acting command listed and checks or refuses; enforcing modules versioned, change refuses | FAILED | L2 paths neither check nor refuse; package-directory shadow undetected. The listed factory commands themselves do check or refuse |
| 6 | Plan 12-12 records: review and open-item entries | FAILED (pending) | `12-REVIEW.md` absent |

**Score:** 4/6 (0 present, behavior-unverified). Behavior truths rest on named tests inside the supplied run at
3e5f921: 1530/1530, 0 skipped, macOS. The verifier did not rerun it.

## Artifacts and Key Links

- `verify.artifacts`: plans 12-01 to 12-11 pass all artifacts; 12-12 fails on the missing `12-REVIEW.md`.
- `verify.key-links` reports every link unverified because it searches for the target's path, while the code imports
  by module name. Imports and calls checked by hand for the queue, runner, checkpoint, dispatch, refusal and status
  paths. This was a sample, not all 23 links.
- Data flow: the status view is built from the store queue and job records, not static values.
- CI job limit is 45 minutes. `git diff --name-status 5e7193c..HEAD -- tests` shows only added files.
- No TBD, FIXME, XXX, TODO or HACK marker in added lines of `factory`, `scripts`, `tests`, `.github` or README.

## Spot-Check

| Behavior | Check | Result |
|---|---|---|
| Changed enforcing module is refused | Temporary copy: add `factory/bin/_effect_checkpoint/__init__.py`, recompute both digests, import | Both digests unchanged; the package is imported. FAIL |

Probes: none declared.

## Requirements

| Requirement | Status (offline) |
|---|---|
| INTAKE-02, 05, 06, 07 | Offline evidence present; live behavior unknown |
| INTAKE-03 | Offline evidence present, only for checkouts with Phase 12 (L1, accepted) |
| INTAKE-04 | Offline evidence present; see warning on two finished unmarked jobs |
| DASH-04 | Offline evidence present; visual check open |
| SAFE-01 | NOT MET (L2) |
| SAFE-02 | PARTIAL (package shadow; L1) |

No orphaned requirement.

## Warnings

- **D-05 / reviewers:** `routed_agents` (`_config.py:99-102`) gives a nominated job the code reviewer only. Risk and
  surfaces confirmed in the form add no reviewer. README says so; SKILL.md steps 2 and 4 do not tell the maintainer.
- **Failed required GitHub check:** the only way out is abandon, then `allow-new` and a new comment. Disclosed.
- **INTAKE-04 edge:** the gate excludes only one named `reopen_job`, so an issue with two or more finished unmarked
  jobs cannot be nominated again. Disclosed in README; not a Gate A item.
- **Dashboard scope:** jobs are listed per checkout, so another checkout's slot-holding job is not shown here.
  `running` means only that no pause or hold is recorded.

## Prohibitions

Test-tier items rest on the supplied suite run; the verifier did not map each to a wired negative test, so they are
not separately certified. Judgment tier, non-authoritative: the README does not claim unversioned tools are checked,
does not call SAFE-01 met, and does not present fakes as proof. The real-HOME prohibition is listed for human review.

## Gaps Summary

1. SAFE-01 needs a maintainer decision (narrow it or control the L2 paths). Accepting L2 did not meet it.
2. SAFE-02 needs a small fix: refuse directories in `factory/bin` except `__pycache__`.
3. Plan 12-12 is unfinished: review record, open-item entries, summary.

## Addition 2027-01-01, after this report (written by the orchestrator, not the verifier)

- Gap 2 (directory in `factory/bin`): fixed in `e7cca85` with a test. **Not re-verified or independently reviewed.**
  Full suite at `e7cca85`: 1531 of 1531, 0 skipped, 0 real-home fallbacks, 727 s, macOS.
- Gap 3: `12-REVIEW.md`, the "Phase 12 status" open-item section and `12-12-SUMMARY.md` are now written.
- Gap 1 (SAFE-01) is open and needs the maintainer. The status and score above were not recomputed.

---

_Verifier: the agent (gsd-verifier)_
