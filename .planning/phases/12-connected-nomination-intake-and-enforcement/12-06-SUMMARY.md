---
phase: 12-connected-nomination-intake-and-enforcement
plan: 06
subsystem: infra
tags: [python-stdlib, nomination-intake, builder-tools, copilot-cli, per-job-form, runner-check]

requires:
  - phase: 12-connected-nomination-intake-and-enforcement
    provides: "12-02: form reference in the c-note; 12-04: launch check; 12-05: sweep and PAUSED_COMMANDS"
provides:
  - "`_nominated_runner.BUILDER_TOOLS`, `require_no_shell`, `active_form`, `require_form`, `require_checks_left`"
  - "Marked builder argv `--available-tools=...` and `--deny-tool=shell`, shown by an offline inventory run"
  - "Model calls and runner check of a marked job require `form_reference`; runner check and candidate require the checks-only handoff"
  - "At most `max_rounds` failed checks per round for a marked job"
affects: [12-07, 12-08, 12-10, 12-11]

actuals:
  tokens: 11480   # chars/4 over `git diff 5f73aef..14b4c29` (45921 bytes)
  tasks: 3
  commits: 6
commits: 6
plan_head_before: 5f73aef6722c2a834a6b3058a605727ee918ea5a
plan_head_after: 14b4c293a558d592c33b309cddb7707018182986

tech-stack:
  added: []
  patterns:
    - "A CLI flag is trusted only after its effect is observed for the same argv, against a loopback provider"

key-files:
  created:
    - tests/test_intake_finish.py
  modified:
    - factory/bin/job
    - factory/bin/dispatch
    - factory/bin/_nominated_runner.py
    - factory/bin/_effect_checkpoint.py
    - tests/intake_fixtures.py

key-decisions:
  - "The publish form check is not implemented: it needs an edit of an existing test (maintainer decision)"
  - "The inventory run uses the whole launch argv, write rules included, with only session id, usage file and prompt replaced"

requirements-completed: []  # Plan lists INTAKE-06. The dispatch forbids ticking; it is not complete or accepted.

coverage:
  - id: D1
    description: "A marked job reaches one push and one draft PR with factory-run checks (fakes only)"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_finish.py#TracerTests"
        status: pass
    human_judgment: false
  - id: D2
    description: "A marked builder launch is refused unless the inventory shows only file view and edit tools"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_finish.py#InventoryRefusalTests"
        status: pass
      - kind: integration
        ref: "tests/test_intake_finish.py#InventoryTimeoutTests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Model-call and runner-check approvals without the job's form reference are refused"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_finish.py#FormTests"
        status: pass
    human_judgment: false
  - id: D4
    description: "A publish approval without the job's form reference is refused"
    requirement: INTAKE-06
    verification:
      - kind: integration
        ref: "tests/test_intake_finish.py#FormTests.test_a_publish_approval_without_or_with_another_reference_is_refused"
        status: unknown
    human_judgment: true
    rationale: "NOT IMPLEMENTED; the test is skipped. Blocked by tests/test_effect_checkpoint.py."
  - id: D5
    description: "Failed checks have a bounded next step"
    verification:
      - kind: integration
        ref: "tests/test_intake_finish.py#FailingCheckTests"
        status: pass
    human_judgment: false
  - id: D6
    description: "A GitHub-routed builder session advertises the same tools as the offline inventory run"
    verification: []
    human_judgment: true
    rationale: "Assumed. Only the offline BYOK-provider mode of CLI 1.0.88 was observed."

duration: "not measured (host sleep gaps in the wall clock)"
completed: 2027-01-01
status: complete # was "halted"; see "Addition 2027-01-01" at the end
---

# Phase 12 Plan 06: Marked Build to Draft PR Summary

**On an activated temporary account, a marked job goes from build to a draft PR with a builder that gets no shell and checks the factory runs. One item is stopped: `job publish` does not yet require the form reference.**

`status: halted` because of that item. All three tasks are otherwise done. Plans that depend on 12-06 may be reported as blocked until it is decided.

## Blocked item: publish approval and the form reference (D-03)

The plan requires `cmd_publish` to refuse a marked job's approval without the form reference. This cannot be done without editing an existing test.

- `tests/test_effect_checkpoint.py` (older than `5e7193c`) calls the real `cmd_publish` on marked jobs. Its approval has no `form_reference`, no intake context is open, and it expects the publish to run.
- With the check in place, 7 of its subtests errored (6 with "nomination state is not connected", 1 as a consequence; observed).
- **Effect now:** `publish` of a marked job accepts an approval with a missing or wrong `form_reference`. It still needs the factory's passed check (whose approval did require the form) at `candidate`, and still re-checks comment and eligibility before push and PR creation.

Options for the maintainer (neither was done):

- **A (no test edit):** require the form in `cmd_publish` only when an intake context is open. Every production publish has one, and without one the effect checkpoint refuses as "unconfigured". It does weaken "a marked job refuses a missing one" for a direct in-process call.
- **B:** approve an edit of `test_effect_checkpoint.py` that supplies the form, and keep the check unconditional.

**12-07 is likely to meet the same conflict:** `tests/test_nomination_tracer.py` (`factory_merge`) drives `cmd_merge_nominated` on a marked job with faked effects and no intake context. Found by reading; not run.

## Task Commits

1. **Task 1 RED:** `d877230` (test). 2 failures or errors in 6 tests (flags absent, no inventory); the rest already held.
2. **Task 1 GREEN:** `a49fa39` (feat). Tracer gate (automated verify) passed.
3. **Task 2:** `683f987` (test). The cases passed at once; nothing to fix.
4. **Task 3 RED:** `1fef632` (test). 1 failure in 4: a fourth check ran.
5. **Task 3 GREEN:** `f4eb83d` (feat).
6. **Publish item stopped:** `14b4c29` (fix).

RED evidence was observed, not run through `gsd_run check tdd-red-evidence`.

## Verification

macOS, Python 3.14.7. Every test command ran with `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B`.

| Modules / command | Observed |
|---|---|
| `tests/real_home_guard.py`, full suite, at `14b4c29` | 1360 tests, OK (skipped=1), 0 real-home fallbacks, 1658 s |
| `tests/real_home_guard.py`, full suite, at `f4eb83d` | 1360 tests, 7 failures (all `test_effect_checkpoint`) |
| `-m unittest -q test_intake_finish test_effect_checkpoint test_effect_callsites test_intake_effects` (before `14b4c29`) | 63 tests, OK (skipped=1) |
| Task 1: `test_intake_finish test_effect_callsites test_capacity_safety test_disposition_integration_offline test_factory test_intake_effects test_intake_sweep` (before `a49fa39`) | 327 tests, OK |
| Task 2: `test_intake_finish test_intake_effects` (before `683f987`) | 44 tests, OK |
| Task 3: `test_intake_finish test_factory test_capacity_safety test_effect_callsites` (before `f4eb83d`) | 174 tests, OK |
| `git diff --exit-code --diff-filter=MDRT --stat 5e7193c -- tests` | exit 0, no output |
| `grep … factory/bin/job \| grep -c "checks-only/v1"` | 2 (expected at least 1) |
| `grep … _nominated_runner.py \| grep -c "def require_no_shell"` | 1 (expected 1) |
| `grep … factory/bin/dispatch \| grep -c "available-tools"` | 1 (expected at least 1) |

**Installed Copilot CLI 1.0.88**, `require_no_shell` itself, temporary HOME and checkout, minimal environment, `COPILOT_OFFLINE=true`, loopback provider (no model, no GitHub):

| Flags | Model id | Result | Advertised |
|---|---|---|---|
| both | gpt-6.2-sol | pass | apply_patch, view |
| both | claude-sonnet-5.5 | pass | create, edit, view |
| none | gpt-6.2-sol | refused | adds bash, list_bash, read_bash, stop_bash, skill, sql |
| `--deny-tool=shell` only | claude-sonnet-5.5 | refused | bash and the others still there |

**NOT RUN:** Linux, Python 3.10, CI, real GitHub, any model call, a GitHub-routed Copilot session, any real HOME.

## Deviations from Plan

**1. [Stop] Publish form check not implemented.** See above. Its test is kept and skipped with the reason.

**2. [Rule 2] The inventory run uses the whole launch argv.** The plan lists some flags. Replacing only session id, usage file and prompt also carries the write rules, so a later flag cannot be missed.

**3. [Rule 2] A tool entry without a readable name, or an unreadable request, refuses.**

**4. [Tried and removed]** `publish` re-checking the runner evidence for every marked job broke the same existing test. It is not in the plan and was removed in `14b4c29`.

**5. Fixtures.** `intake_fixtures` now answers the inventory run, lists and creates pull requests when a case asks, and puts `form_reference` in launch approvals. `role_calls()` leaves out inventory runs. The finish cases put a `git` wrapper on PATH that answers only `remote get-url origin`, because git reports the rewritten local path.

No file that existed at `5e7193c` was changed. STATE.md, ROADMAP.md and REQUIREMENTS.md were not touched.

## Interfaces later plans use

- `active_form(job)` returns `{"form_reference", "merge_authorized"}` for the authority's active comment, and needs an open `intake_context`. **12-08** must write `form_reference` and `merge_authorized` into the new comment's `c-<id>.json` on resume, or every model call and runner check refuses.
- `require_form(job, approval)`.
- The factory must write `form_reference` into model-call and runner-check approvals (and should into publish and merge ones): **12-11**, SKILL.md.

## Known limits for later plans

1. **The marked builder has no search tool.** With these model ids the CLI advertises only `view` and `apply_patch`, or `view`, `create`, `edit`; `grep` and `glob` are listed as allowed but not advertised.
2. The inventory run replaces `COPILOT_PROVIDER_*`; a user's own provider setting could advertise differently in the launch.
3. `dispatch --print` does not show the two flags (nor the write rules, as before). Do not launch a marked builder from its output.
4. The check bound counts failed factory checks only. A builder that keeps reporting READY, or BLOCKED without the handoff, starts no check and is not counted; `abandon` is always open, `needs-human` when the report says BLOCKED.
5. `SKILL.md` still asks for a maintainer attestation for `blocked_checks_only`; for marked jobs it now rests on the builder's marker and the form (**12-11**; named at plan review).
6. `checks.sh` runs builder-written code as the same user (L2(c), accepted at Gate A).
7. If the comment is lost between push and PR creation, the ledger says push confirmed while `job.json` stays `push-started`. Continuing from there is not built (**12-07/12-08**).
8. The grant runner's path is unchanged: no current path gives such a job the marker.
9. A later builder run after `candidate` is not refused; publish still needs a clean worktree at the candidate head.

## Known Stubs

None found.

## User Setup Required

None.

## Next Phase Readiness

The build path works offline with fakes. The publish form decision is open. No requirement is accepted and nothing is activated.

---
*Phase: 12-connected-nomination-intake-and-enforcement*
*Completed: 2027-01-01*

## Self-Check: PASSED

The six commits are ancestors of HEAD, and the new test file and this SUMMARY exist. PASSED covers these facts only, not the stopped item.

## Addition 2027-01-01: the blocked item is done

The record above is unchanged except the frontmatter `status`, now `complete` (was `halted`).

Decision: STATE.md, "Execution decision 2026-12-31" (consensus of orchestrator and reviewer): `publish` requires the per-job form whenever the nomination intake context is connected, checked before the command writes anything. This is option A above. No existing test was edited.

Commit `98653f2`:

- `cmd_publish` calls `require_form` for a marked job when `active_context()` is not None, before any write or effect.
- `publication-body.md` is now written only before `gh pr create`, after the push checkpoint passed. Before, a publish with no context wrote it and was then refused.
- The skipped test runs. New cases: removed or null comment note, and a marked job on an account whose activation was removed (refused `claim not held`). Each leaves `job.json`, the ledger, pushes, pull requests and the body file unchanged.

Observed: `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -q test_intake_finish test_effect_checkpoint test_effect_callsites test_intake_effects`: 65 tests, OK, no skips. RED before the fix was observed in `test_intake_finish.FormTests`.

Coverage D4 (left as written above) is now covered by those tests.

Remaining limit (STATE.md): a hand-configured in-process call with no intake context is not covered.
