# Phase 12: Connected Nomination Intake and Enforcement - Research

**Researched:** 2026-12-31
**Domain:** Connecting the Phase 8 nomination modules to the live `/factory single` path (Python 3.10+ stdlib, Bash, one static HTML page)
**Confidence:** HIGH for code facts and test conflicts; MEDIUM for the designs (not implemented or run)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

The maintainer's answers in forms on 2026-12-31. They are receipts, not proof of identity, and they are not Gate A.

### Run path
- **D-01:** Nomination comments go through the factory session with `dispatch`, `job publish` and
  `job merge-nominated` (the `/factory single` path), connected to the store, queue and checkpoint. —
  **Reversibility:** costly — the skill, job commands, approvals and test setup are built around it.
- **D-02:** Label runs stay. Every other path refuses an issue the nomination intake holds. Label runs apply no
  nomination checks, and the builder pushes inside its own process: a named SAFE-01 limit.
- **D-03:** One approval form per admitted job covers model calls, writes and publish. Merge follows `auto_merge`.
  **Consequence to show at plan review (not in the form):** the publish and merge approval files bind the exact
  candidate head, which does not exist when the form is answered, so the factory writes them for a head the
  maintainer did not see.
- **D-04:** The factory runs the project's checks. The builder gets no shell permission.

### Admission
- **D-05:** The factory proposes risk and surfaces; the maintainer confirms them in the per-job form. This settles
  P8-D1 for Phase 12.
- **D-06:** A comment older than 7 days when first received is refused. The age is not applied to time spent
  queued. Tombstone retention must outlive this window plus the clock-skew margin (AC-302).
- **D-07:** The oldest queued nomination is admitted automatically at session start and when a job finishes.
- **D-08:** Rejecting the per-job form closes that nomination. A new comment is needed to try again.

### Pauses and repeat nominations
- **D-09:** O-10 is added to Phase 12. The fixed pause reasons are: comment edited or deleted; author no longer
  permitted or allowlisted; GitHub check unavailable or unclear; an effect's outcome unconfirmed; shared safety
  pause; factory code changed.
- **D-10:** Resuming needs a fresh eligible comment and one approval form that shows the pause reason.
- **D-11:** A finished job without the nomination marker (a label job) allows a new job only when the maintainer
  approves it in the per-job form, which names the finished job. Without that approval the comment is ignored, so
  the existing MD-1 test stays.
- **D-12:** After enforcing code changes, an in-progress nominated job may resume with a fresh comment and
  approval; the run records the new version.

### Dashboard
- **D-13:** Factory commands write a status file that the existing page reads, shown with its "as of" time. It is a
  view only and never authority. No new server.
- **D-14:** A queued or paused entry shows the issue, comment link, requester, state, queue position or pause
  reason, and since when. Anything unreadable shows UNKNOWN.

### Carried forward, not re-asked
- One machine, account and target repository (Phase 11 D-06). Concurrency defaults to one; a paused job holds its
  slot (P-05).
- Queued nominations are admitted oldest first, never overtaken (so O-08 must be fixed) and never expire only
  because they waited (INTAKE-05, P-06).
- A job resumes only from a fresh eligible comment after every in-flight outcome is confirmed, with no second job
  or slot (INTAKE-07). Restored permission alone does not resume it.
- The allowlist is a maintainer-owned file of numeric GitHub user IDs outside the repository (P-08).
- Effects inside a role's own process are checked before and after the launch and otherwise stay UNKNOWN (P-04).
- Resume headroom is reserved at the tombstone ceiling (P-01).
- Automatic discovery of comments (webhook, polling, daemon) is out of scope.
- Operator actions are approved in a form and run for the maintainer. The maintainer does not run commands.

### Open — NOT decided by the maintainer
The maintainer was unavailable to the form for Q-1. Q-2 to Q-4 were found while writing this record and not asked.
Each "proposed" line is the agent's suggestion only. Ask in a form before planning.

- **Q-1: the sandbox-only grant runner (`factory/bin/nominate`).** Proposed: keep it sandbox-only and have it
  refuse issues the new intake holds. Risk: it could still run a comment the new intake never recorded, which may
  not meet SAFE-01 or success criterion 1. The alternative, retiring its comment route, changes existing tests and
  needs approval. Either way, a comment consumed on one route must never admit on the other.
- **Q-2: how a comment is received.** Proposed: the operator names the issue and the factory reads that issue's
  comments. It does not scan the repository.
- **Q-3: `job create --nominated` without a comment.** Existing tests use it. Proposed: unchanged for issues the
  intake does not hold, recorded under the D-02 limit.
- **Q-4: finishing a job when `auto_merge` is false (the default).** An admitted job merged by hand never becomes
  terminal (O-22), so abandon is its only exit today. No proposal; settle with D-03.

### Decided 2026-12-31, later (delegated) — supersedes "Open" above
Maintainer instruction: "recommend and use rubber-duck review agent to review to decide for me". The agent drafted
recommendations; an independent rubber-duck agent returned CHANGE on all four; its rules are adopted below. These
are delegated design decisions: not Gate A, not approval of any test edit, not live authority. No test was run.

- **D-15 (Q-1, activation and the grant runner):**
  - Phase 12 has one explicit, account-wide activation, under an exclusive controller fence, with a durable
    activation witness and store genesis. All affected commands switch together.
  - Before activation the Phase 12 path is inactive and its safety criteria are unmet; behavior is as today. It is
    not a protected mode, and tests that never activate are no evidence that the activated path is safe.
  - After activation, missing, partial or unreadable activation state refuses and never falls back.
  - Comments created at or before the activation cutoff, including the skew margin, are refused.
  - After activation, `nominate` and every protected step of a nomination-bound grant refuse, including grants
    bound earlier. The new path keeps an equivalent admission and action binding without reopening that runner.
  - Ordinary grants then cannot create or advance an unmarked nominated-pipeline job, so **the sandbox grant
    runner can no longer create jobs**. Label runs keep the D-02 limit.
- **D-16 (Q-2, receiving comments):**
  - `/factory single <n>` reads only that issue's comments, with complete, bounded pagination; an incomplete or
    ambiguous read refuses. No repository scan.
  - Candidates are processed by creation time, then comment ID. The listing is only a pointer: each comment is
    re-fetched and validated (exact, unedited, author, issue, current eligibility).
  - Authorized dispositions are recorded atomically. Invalid, unauthorized, stale and uncertain requests get a
    bounded audit rejection and no tombstone.
  - Durable, skew-aware cutoffs apply for activation, the previous job's confirmed end or abandonment, a rejected
    form and the current pause. A comment before, or ambiguous against, the relevant cutoff never starts or
    resumes work. An otherwise authorized in-window obsolete or duplicate request is consumed as
    `IGNORED_DUPLICATE`.
  - A fresh eligible comment on a paused job takes the resume path, outside the queue and with no new slot.
  - Queue order is durable receipt order. O-08 is fixed so an arrival cannot overtake a queued entry.
- **D-17 (Q-3, work without a comment, after activation):**
  - `job create --nominated` and the grant runner's non-comment create refuse unless they enter the connected,
    durable admission path.
  - `job retry` cannot create a second nomination-bound attempt: abandon and nominate again.
  - Existing unmarked nominated-pipeline jobs get no further model launch or mutation (including candidate,
    sandbox injection, runner check, publish and merge). Read-only inspection, outcome reconciliation and approved
    abandon remain. No marker is manufactured for them.
  - Marked jobs can still recover under D-12.
- **D-18 (Q-4, finishing a job):**
  - After an exact-head `APPROVE` with `auto_merge` true, the factory writes the bound merge approval and runs
    `merge-nominated`; the per-job form must then say explicitly that it authorizes unattended ready and merge.
  - With `auto_merge` false, a second form shows the PR, exact head, checks, review and decision; only approval
    runs `merge-nominated`. Evidence and nomination authority are re-checked before each effect.
  - Rejecting that form leaves the job held and offers abandon. It neither merges nor abandons by itself.
  - `ESCALATE` never authorizes a merge: the job is held for the operator or abandoned.
  - A held job keeps its slot, so at concurrency 1 queued work waits.
  - A PR merged by hand stays merged; abandon closes the job and does not record a factory merge.

**Correction to D-11 (2026-12-31):** an unmarked job is not necessarily a label job; the grant runner also creates
nominated-pipeline jobs without the marker. D-11 applies to any finished unmarked job.

**For the plan to close or bound, and show at plan review:**
- Older code in another checkout does not know about activation, and a new controller claim there re-pins its own
  code. This limits "from any checkout" (INTAKE-03, SAFE-01, SAFE-02). Agent's unverified idea: activation raises
  the existence record's `version`, which Phase 10 and 11 code reads as unreadable and stops on; code older than
  Phase 10 would still not. If the plan can only narrow a requirement, ask the maintainer.
- Until activation, none of the Phase 12 protections apply. Requiring them without activation would need approval
  to change existing tests (at least `tests/test_nomination_run.py` and `tests/test_factory.py`; full set unknown).
- A job held for a merge decision or after `ESCALATE` has no reason in the D-09 set, and a started admitted job
  cannot move to `needs-human`. DASH-04 must not show it as running.

### the agent's Discretion
- Store limits (retention, tombstone ceiling and headroom, audit retention) and queue-pass bounds: declare them in
  the plan and show them at plan review.
- Command, file and status-file names and formats; how a session builds the admission `cmd_create` requires; how
  O-08 is fixed in the store.

### Deferred Ideas (OUT OF SCOPE)
- Moving label-run push and pull-request creation into `job` commands (path C), which would remove the D-02 limit.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (REQUIREMENTS.md:183-222) | Research support |
|----|-------------|------------------|
| INTAKE-02 | New unedited comment, re-read, write/maintain/admin and allowlisted; uncertainty refuses; job records requester and exact comment; labels grant nothing | Q7 listing + `validate_event`; Pitfalls 2, 3 |
| INTAKE-03 | At most one active or queued job per issue on one machine and account, from any checkout; used comment never admits again | Q3 (older-code limit, Blocking B1), Q7 |
| INTAKE-04 | New comment after the job ends | Q7 cutoffs, D-11 reopen, retired identities |
| INTAKE-05 | Queue when no slot; re-validate; oldest first; no expiry from waiting | Q7 (O-08, conflict T16) |
| INTAKE-06 | Re-check before launch, push, PR, ready, merge, check/status publication; else send nothing and pause | Q6 |
| INTAKE-07 | Resume only from a fresh comment after every in-flight outcome is confirmed | Q6 resume |
| DASH-04 | Running, queued, paused with reason, or UNKNOWN | Q9 |
| SAFE-01 | Every acting command listed; each applies the checks or refuses | Q4 (Blocking B2) |
| SAFE-02 | Record the exact version of every enforcing module; refuse on change | Q5 |
</phase_requirements>

## Project Constraints (from copilot-instructions.md)

- Python 3.10+ stdlib, Bash, one static HTML page. No third-party packages.
- Existing test files are evidence: never edit or weaken them to make a change pass.
- `factory/jobs/**/job.json` is written only by `factory/bin/job`.
- Gate A before implementation (local code, offline verification only). Gate B separate. None is open.
- Fail closed (`Refused`, `require`); check every `git`/`gh` return code; never print raw subprocess errors.
- Tests use temporary git repositories and fake `gh`/`copilot`; no network, no model calls.
- "A new module imported by the runner must be considered for the grant's pinned `factory_files`."
- Never dump environment, Git configuration, authentication output or raw session logs, even filtered.
- "Executed" is not "verified"; dated corrections, no rewriting of earlier records.

## Summary

**No existing test has to be edited** if the plan follows the designs below. Six tempting designs would each break a
pinned test: a new `_nomination_*` module, a new public `NominationStore` method, a new key in the authority
record, changing `store.admit` globally, new global names inside functions that tests extract from `job` by AST, and
calling `NominationAuthority.recover` from `job`. Three in-memory experiments (no file changed) confirmed the store
and authority conflicts. [VERIFIED: runs on macOS, Python 3.14.7, temporary HOME]

The Phase 8 modules are not wired at all: nothing in `factory/bin` calls `configure_gate`, the checkpoint's
`configure`, or `stamp_genesis`. Four gaps make naive wiring fail at run time: (1) the checkpoint and store need a
Phase 8 held claim (`require_held`), but a command process only holds the Phase 11 command lock; (2) the checkpoint
asks for permission before fetching the comment, which `_nominated_comment.Source` cannot do; (3) `Source` cannot
read a list and cannot tell "deleted" from "unavailable"; (4) publish and merge have no way to continue after a
pause between two effects. [VERIFIED: code read; (1) also probed]

Activation should raise the existence record to `version: 2` **and** write a separate witness file in HOME. The
version alone makes Phase 11 checked commands stop, but it stops almost nothing in Phase 10 code, and any older
checkout can still reset the state. Only the maintainer can accept that narrowing.

**Primary recommendation:** Put all connection code in `job`, `_nominated_runner` and the existing Phase 8 modules;
gate every new behaviour on the activation record; make the activation command the last thing built.

## Architectural Responsibility Map

| Capability | Primary tier | Secondary | Rationale |
|---|---|---|---|
| Comment listing and re-fetch (GET) | `_nominated_comment` | `job` | Phase 8 modules may not import `subprocess` |
| Receipt, cutoffs, queue pass, admission | `job` | `_nomination_store`, `_nomination_queue` | Only `job` and `_nominated_runner` may import Phase 8 modules |
| Activation record | `_safety_state` | `job`, `_nominated_runner` | Offline safety state; already guarded by `real_home_guard` |
| Per-effect check | `_effect_checkpoint` | `job` (push, PR, ready, merge), `_nominated_runner` (launch) | `dispatch` may not import Phase 8 modules |
| Per-job version pins | `_nominated_runner` (`require_job`) | checkpoint | One choke point for job, gate and dispatch |
| Status file | `job` | `dashboard.html` | View only (D-13) |
| Forms and approval files | orchestrator (`SKILL.md`) | `job` validates | Instruction-only authenticity |

## Standard Stack

No packages are installed. Reuse what exists.

| Need | Use | Location |
|---|---|---|
| Comment validation | `validate_event` | `_nomination_provenance.py` |
| Re-fetch, permission, allowlist | `Source`, `allowlisted` | `_nominated_comment.py:44-121` |
| Records, dedup, queue, retention | `NominationStore`, `wake_up`, `receive` | `_nomination_store.py`, `_nomination_queue.py` |
| Pause and authority transition | `NominationAuthority`, `RecoveryGate.resume` | `_nomination_authority.py`, `_recovery_gate.py:409` |
| Per-effect check | `effect_checkpoint` | `_effect_checkpoint.py:198` |
| Single-use approvals | `read_approval` / `use_approval` / `start_action` | `_safety_state.py:245-341` |
| Durable writes | `write_private`, `save_durable` | `_validation_state.py:400`, `job:254` |

**Package Legitimacy Audit:** not applicable; no external package. Removed/SUS: none.

## Architecture Patterns

### Data flow

```
/factory single <n>                    session start / job finished
      |                                          |
job intake <n> --GET list--> re-fetch each --> validate_event --reject--> bounded audit
      |                                          |
      |-- paused job + newer comment --> job resume (form) --> RecoveryGate.resume
      |-- consumed / obsolete --> IGNORED_DUPLICATE
      '-- else: ALWAYS QUEUED
                    |
             job intake-next (wake_up: oldest valid) --> per-job form
                    |yes                                  |no --> mark_invalid (D-08)
             job admit <approval> --> cmd_create (session admission) --> marked job
                    |
 dispatch [launch check] -> runner-check -> candidate -> publish [push][pr check]
      -> gate -> review -> approve -> merge-nominated [ready][merge check]  |  hold (D-18)
                    |
             status file (view) --> dashboard.html
```

---

## 1. Existing-test conflicts (most important)

Line numbers are from this checkout. "Run" means checked by running the tests with the change patched in memory.

### 1a. A natural design would break these; the listed design needs no edit

| # | Test | What it pins | Trigger | Design that avoids the edit | Minimal edit if the other design is wanted |
|---|---|---|---|---|---|
| T1 | `test_nomination_tracer.py:865` `test_nomination_requires_admission_path` | `cmd_create("301", nominated=True, nomination=…)` with no admission raises `Refused`, no job, empty store | D-01 | Second admission kind (section 2); bare nomination still refuses | None acceptable |
| T2 | `test_nomination_tracer.py:250` `test_gap_o01_existing_job_refusal_is_kept` (MD-1) | A nomination against a finished unmarked job is `IGNORED_DUPLICATE` | D-11 | Reopen only when the session admission's approval names the job; `nomination_gate` default unchanged | None |
| T3 | `test_nomination_imports.py:28` `test_import_direction` | Every `_nomination_*`, `_effect_*`, `_controller_claim`, `_state_genesis`, `_recovery_gate`, `_retry_budget` module is ranked in `MODULE_RANKS`; only `job`, `_nominated_runner` import ranked modules from outside | New module; `dispatch` importing the checkpoint | No new Phase-8-named module; `dispatch` goes through `_nominated_runner` | Add `"_nomination_<name>": 11,` to `tests/nomination_fixtures.py:95-106` |
| T4 | `test_nomination_imports.py:62` `test_no_production_acceptance_source` | No Phase 8 module contains a dict literal with keys `decision, reference, risk, surfaces`; no module names `FixtureAcceptanceSupplier` | D-05 | The approval file carries the maintainer's `intake_acceptance` object; `job` validates it with `accepted_intake` (`_intake_admission.py:26`). D-05 is the decision that settles P8-D1 | None |
| T5 | `test_nomination_imports.py` `test_offline_imports_scan` | Phase 8 modules import no `subprocess`/`urllib`/`http`/`socket`, read no environ | D-16 listing | Listing goes in `_nominated_comment` | None |
| T6 | `test_state_genesis.py:666-680` `..._every_store_mutator_verifies_the_genesis` | Public methods of `NominationStore` equal an exact set | Cutoffs, O-08, reject form | No new public method. Use keyword arguments, `active_jobs`/`capacity` closures, `mark_invalid`, `mark_job_terminal` | Add the name and a call to that test's lists |
| T7 | `test_controller_claim.py:982` `..._shared_pause_blocks_admission_and_queue_promotion` | With an older QUEUED record, `store.admit` of a new one returns `ADMITTED` | O-08 | See section 7: receipt always queues, plus a store constructor keyword (off by default) that production sets. **Run: a global FIFO change fails exactly this one test of 167** | Line 982: `ADMITTED` → `QUEUED` |
| T8 | `test_effect_checkpoint.py:105-125` `test_scenario_pause_on_permission_loss` | An **uncertain** permission read pauses with `"eligibility lost"` (line 125) | D-09 | Keep the authority reason; record the finer cause in a sidecar file (section 6) | Line 125 → `"re-fetch unavailable"` |
| T9 | `test_effect_fence.py:470-519` `test_begin_effect_registers_identity` | Exact authority key set, also after a pause on that job | Storing `paused_at` in the authority record | Sidecar file for pause time and cause. **Run: adding a `paused_at` key fails this test; new reasons plus pause-on-unconfirmed without it pass 177 tests in 11 modules** | Add `"paused_at"` to the set near line 518 |
| T10 | `test_recovery_gate.py:1112-1162` `..._resume_write_path_has_only_the_gate_as_caller` | `"recover": set()`, `"admit_resume": set()`; only the gate calls the resume write path | Resume, crash recovery | `job` calls only `RecoveryGate.resume`. A crash mid-transition then leaves "transition pending" (`_nomination_authority.py:261-264`); the way out is abandon | `"recover": set(),` → `"recover": {"job:<resume function>"},` |
| T11 | `test_controller_plumbing.py:396,405` pin tests | Every module reachable from `job`, `dispatch`, `route`, `gate`, `nominate`, `_nominated_runner` is in a pin list | `job` importing `_nomination_queue` | Add it to `_NOMINATION_CONNECTED` (`_nominated_validation.py`), **not** `CONTROLLER_FILES` | None |
| T12 | `test_nomination_run.py:1397-1430` `test_runs_without_nomination_read_no_comment` | Exact `controller_names` and `factory_files` for an unbound run; served routes are exactly three | Pinning, status file | Do not add to `CONTROLLER_FILES` or unbound `factory_files`; do not serve the status file in snapshot mode | None |
| T13 | `test_capacity_safety.py:28-75` (AST extraction of `acquire_creation_lock, load, all_jobs, job_number, running, resolve, capacity_busy, require_slot, slugify, next_job_id, cmd_summary, cmd_queue, main`) | These run in a hand-built namespace | Any new module-level name referenced on an executed path → `NameError` | Function-local imports; guard new code with `lease is not None and lease.record["version"] == 2` or `active_command_state()` | Add names to the namespace (avoid) |
| T14 | `test_disposition_integration_offline.py`: `RealCreationProbe` :410-640 (`cmd_create`, `advance`), :657 create CLI (`assert_called_once_with` exact kwargs), :1931 (`main`, `cmd_create`), :1994/:2005 (`cmd_queue`), :280 (`cmd_publish`), :249 and :55-70 (`save_durable`), :2082-2206 (`gate`, `dispatch.main`, `route.main`) | Same as T13 | D-02/D-17/D-18 checks, publish resume, status writes | As T13. Do not touch `save_durable` or `route.main`. Do not pass new kwargs on the `create` CLI branches. Put D-17 refusals **after** the existing protected checks | None |
| T15 | `test_disposition_marker_fixture.py:30-35`, `..._uses_production_transition_table` | `TRANSITIONS` is a literal | Adding a held stage | Keep `TRANSITIONS` literal; use a job field, not a new stage | None |
| T16 | `test_nomination_queue.py:266-272` | Only `_nomination_queue.py` contains `PassNomination`/`_PassToken`; only store and queue contain `register_pass_nonce` | Production admitter in `job` | Test `getattr(nomination, "pass_token", None)`; never write those names in `job`, even in comments | None |
| T17 | `test_operator_exits.py:1009` page harness | Runs only `loadJobs` + `render`, splits the script at `const snapshotPath`, expects empty banner, one `data-job=`, no "unconfirmed" | D-13 | Fetch the status file in `poll()` only; keep that string; queue rows carry no `data-job` | None |
| T18 | `test_dashboard_proof.py` and `test_nomination_run.py` browser tests; `_dashboard_proof.py:443-446` | Snapshot mode blocks any request outside the registered routes; runner card keeps "pause protection: unavailable" and never "verified" | D-13/D-14 | No status fetch when `scoped`; change nothing for runner nominator cards | None |

### 1b. Checked, no conflict

| Test | Why safe |
|---|---|
| `test_effect_callsites.py:594` and order/shape tests | New functions containing `push`/`merge`/`create`… plus `run`/`git`/`gh` are flagged; register them in `CALL_SITES` (product code). Keep `cmd_publish` order: push gate, `push-started`, push, PR gate, `pr-started` |
| `test_retry_budget.py:208` | Only `job` may import `_retry_budget`; resume uses the gate's own counter |
| `test_safety_defects.py:771` | Exactly one takeover caller. Pass marked jobs as arguments inside `cmd_controller_takeover`; add no caller |
| `test_state_genesis.py:171` | Activation must not import or call `create_genesis` again, or contain the string `"genesis.json"`. Also `_state_genesis` public names are pinned |
| `test_safety_state.py:118,785` | `state-setup` must create no extra file; `_safety_state` stays offline. Activation is a separate command. No test expects `version: 2` to be unreadable |
| `test_factory.py` runner check (:714-760), attestation (:887-899), publish (:1120-), merge (:1865) | All unmarked jobs, never activated. D-04 rules are keyed on the `nomination` marker; `cmd_runner_check`'s schema, including `blocked_checks_only`, is unchanged |
| `test_factory.py:262-306` profile checks | Frontmatter format only |
| `test_nomination_store.py`, `test_nomination_queue.py` ordering | Do **not** pin admit-ahead-of-queue (**Run**); "no production admitter" is prose, not an assertion |
| `tests/phase8_report.py:229-256` | It counts any `test_scenario_<spec slug>*` method. Name new tests otherwise, or they become Phase 8 report evidence |
| Controller session/enforcement/operator-exit tests | Never activate |

Never activating is why most tests are unaffected, and D-15 says they are **no evidence** for the activated path.
The plan needs new test files that activate a temporary HOME.

---

## 2. Satisfying `cmd_create`'s admission requirement (D-01)

The requirement: `job:1406-1407` [VERIFIED]:
```python
if nomination is not None and admission is None:
    raise Refused("a nomination is admitted only through the intake admission path")
```
`admission` is checked against `active_action(REPO, {"create"})`, which needs a runner state file, its run lock, a
RUNNING run, an active action and a scoped grant (`_intake_admission.py:327`). [VERIFIED]

| Option | How | Verdict |
|---|---|---|
| A. Synthesize a runner run, grant and receipt inside the session | Reuses `publish()` and `active_action` | Reject. It reopens the runner (forbidden by D-15), and every later command would then need `controller_operation` (`job:460-484`) |
| B. **Second admission kind in `cmd_create`** | Keyword-only `session=<approval path>`; guard becomes `... and admission is None and session is None` | **Use this** |
| C. A separate `cmd_admit` that writes the job | Bypasses slot, retired-record and existing-job checks, and T1 | Reject (moves code past the test) |
| D. Relax the guard | Edits T1 | Reject |

Option B must check all of these **inside** `cmd_create`, under the creation lock, so the keyword grants nothing:

1. `active_command_state()` exists and the record is activated (the command lock replaces the run lock).
2. `nomination` carries a `pass_token`; `promote_queued` verifies the nonce, so only the oldest-first pass works.
3. A single-use approval (`read_approval`, action `admit`) naming issue, comment id, target job id, issue digest,
   model policy, `intake_acceptance`, and `reopen_job` or null. Log `start_action`, then `use_approval`.
4. Predicted job id and issue digest still match; comment newer than the reset and activation cutoffs
   (the runner path's `require_safety_state`, `job:1390`, is not reached, so call `require_newer` here).
5. Order: gate → `bind_job` → **durable** job write → `mark_published`; a refusal before publication settles the
   record (O-20). Add a session-start `store.reconcile` for a crash in between.

**Job shape (important).** Do not set `admission`, and do not use stage `accepted` or `cancelled`: `is_admitted`
(`_intake_admission.py:418`) would then demand a runner intent everywhere. [VERIFIED] Use `pipeline: nominated`,
stage `intake`, `intake.md` with `DECISION: ACCEPT`, and `nomination: {key, digest}` (exactly those two keys).
`sync` rewrites `job["intake"]` from `intake.md` for jobs without `admission` (`job:786-796`), so keep requester,
login, comment URL and the form's record in a **separate** key. Refuse the `intake` role for marked jobs.
Today `advance … needs-human` is legal for such a job (see D-18 below).

**Bridge for the claim (needed by both store and checkpoint).** `require_held` (`_controller_claim.py:375`) reads
`_HELD`, set only by `acquire`; a command holds `claim.lock` through `command_lock` (`:719`). [VERIFIED] Add an
explicit function that registers a `dup` of the command's descriptor as `_HELD` for an activated owner command and
releases it when the command ends. **Probed in a temporary directory:** without it `not held`; with it
`require_held` verifies; after release the next command locks normally. It works only for the lock owner, so
`publish`, `merge-nominated` and `dispatch` must be run directly, not as factory children. Do not change
`require_held` itself.

The queue's `creation_lock` argument must be a context manager yielding `job`'s already-held creation lock; take
that lock before any job is loaded (`job:165` refuses after a job lock).

---

## 3. Activation (D-15)

### Is the version idea sound? [VERIFIED by reading; old code not run]

`read_record` requires exactly `RECORD_KEYS = {"version", "genesis_id", "repository_id", "repository",
"created_at", "comment_cutoff", "digest"}` (`_safety_state.py:36-37`) and `record["version"] == 1` (`:138`).

| Code | With a `version: 2` record |
|---|---|
| Phase 11 `job` checked commands, `gate`, `dispatch`, `route` | Refuse (`_enter_controller` → `read_record`, `_nominated_runner.py:317-331`) |
| Phase 11 `controller-*` commands | Refuse |
| Runner `drive`/`resume` | Yields with no command lock (`:436-478`), but `lease.confirm` re-checks and refuses every non-`verify-*` step |
| `verify-*` steps, `summary`, `runner-inputs`, `nominate`, `doctor`, `model-settings`, proof harness | **Not stopped** (none needs a valid record) |
| Old `state-setup --reset` with `replaces: null` | **Accepted**: unreadable counts as unhealthy (`use_reset_approval`, `_safety_state.py:217-242`); it retires the activated state |
| Phase 10 code (checked at `11525ae`) | Only nomination admission and re-check call `require_state`; ordinary, label and ordinary-grant runs **continue** |
| Before Phase 10 | Nothing stops |

So the version stops Phase 11 checked commands and little else. SKILL.md tells an orchestrator to ask for a reset on
"any other safety state refused", so a separate witness matters. See Blocking B1.

### What to record

| Item | Where |
|---|---|
| Activation witness (never removed): genesis id, repository, activated_at, cutoff, allowlist path, skew, digest | New owner-only file directly in HOME, **outside** `.factory-safety-state`, with a name prefix unlike `.factory*` |
| Existence record `version: 2` plus `activated_at` | Existing record; written **last** |
| Store header | `stamp_genesis` in `<state>/nominations/` (`_nomination_store.py:297`) |

Do not put `concurrency` in the record: the store compares it with the running config on every admission.

**Lock:** `locked(exclusive=True)` (`_safety_state.py:108`), as `state-setup` uses. Every checked command and runner
lease holds it shared for its whole run, including a `dispatch` launch, so activation cannot interleave. [VERIFIED]
Require the claim to be released or held by the activating session. Approval action `activate` with `allowlist`.

**Order:** consume approval → witness → store header → record. A crash leaves "partial", which refuses; rerunning
`job activate` completes it (it must not go through `controller_command`, which would refuse).

**Refusal rules** (put them in `read_record`/`require_state` so every consumer gets them):

| Witness | Record | Result |
|---|---|---|
| absent | 1 | Inactive (today's behaviour) |
| present | 2, all agree, header matches | Active |
| present | 1 | Refuse "partial" (after a reset, `activate` again) |
| absent or unreadable | 2 | Refuse |
| any | missing/unreadable | Existing refusals |

Add the witness to the "others exist" tests in `read_record` and `require_fresh`, so a witness-only HOME is
"partial", not "not set up".

**Which commands call `require_state`:** all checked `job` commands, `gate`, `dispatch`, the runner lease, the
nomination admission and ledger claim. `state-setup`, `controller-status` (uses `read_record`), `summary`,
`runner-inputs`, `nominate`, `doctor`, `model-settings` and the proof harness do not. [VERIFIED]

**Cutoff:** require `created_at > activated_at + skew` **and** `created_at > comment_cutoff`.

### Store header, genesis_check, claim_check, limits (O-16, 2026-12-31 correction)

Build in each command, only when activated:

```python
# Source: signatures at _nomination_store.py:__init__ and _effect_checkpoint.py:171 (sketch, not run)
store = NominationStore(state_root / "nominations", Limits(**limits), epoch_seconds,
                        FACTORY / ".creation.lock", JOBS,
                        claim_check=require_held, configured_concurrency=CONCURRENCY,
                        genesis_check=lambda: verify(state_root, target)["genesis_id"],
                        claim_target=target)          # {"repository_id", "repository"}
configure_gate(store)
effect_checkpoint_module.configure(store, provider, reader, allowlist_check)
```
The registry already gets `genesis_id` and `claim_binding` inside the checkpoint context. A `RecoveryGate` registry
must be built with both too; the takeover's gate passes `registry=None` today (`job:2739`).

`LIMIT_FIELDS = ("window_seconds", "skew_margin_seconds", "retention_seconds", "tombstone_ceiling",
"resume_headroom", "audit_retention", "concurrency")` (`_nomination_store.py:63-64`). Proposed values (discretion;
show at plan review): [ASSUMED]

| Limit | Value | Why |
|---|---|---|
| window_seconds | 604800 | D-06 |
| skew_margin_seconds | 300 | |
| retention_seconds | 2592000 | **Must be ≥ window + skew**, or a pruned record loses the "previous job ended" cutoff |
| tombstone_ceiling / resume_headroom | 1000 / 100 | every admission reads all records |
| audit_retention | 200 | **Hard bound:** `audit.json` is unreadable above 65536 bytes; about 318 transition items fit |
| pass_size / scan_deadline / long_wait | 20 / 60 s / 86400 s | |
| recovery attempts per job | 3 | |

---

## 4. SAFE-01 inventory

"Checks" means: activation state, controller session, and (marked jobs) the nomination checkpoint and version pins.

### `job` subcommands

| Command | Acts on | After activation |
|---|---|---|
| `publish` | push, PR create | **Apply** checkpoint (exists, `job:2090-2114`); refuse unmarked |
| `merge-nominated` | ready, merge | **Apply** (exists, `:2171-2190`); refuse unmarked; marked: held/auto_merge rules |
| `merge` | push, ready, merge, branch delete (ordinary) | Already refuses nominated (`:1734`) |
| `advance` | comments, labels, PR ready/close, branch delete, worktree | Ordinary only for writes. Refuse unmarked nominated; **marked: refuse `merged` and `needs-human` from `approve`** |
| `feedback`, `reject` | comment, labels, PR close | `reject` refuses nominated; refuse unmarked nominated |
| `queue` | may move merged jobs, labels | **Skip** issues the store holds |
| `create <n>` | creates a label job | **Refuse** held issues |
| `create --nominated` | creates a job | **Refuse** (only session admission) |
| `retry` | second nominated attempt | **Refuse** nominated (D-17) |
| `candidate`, `runner-check`, `inject-sandbox-failure` | local commit; runs branch code; marker | Refuse unmarked nominated |
| `park-check`, `agents`, `sync` | local state | Refuse unmarked nominated (`sync` may stay for inspection) |
| `record-verified-merge`, `reconcile` | records outcomes; reads only | Allowed (reconciliation) |
| `abandon`, `allow-new`, `clear-pause` | local state; no GitHub write | Allowed; `abandon` must settle the store record (O-22/F7) |
| `controller-*` | claim; `controller-check` gates agent spawns and orchestrator writes | For marked jobs `controller-check` should refuse role spawns (force `dispatch`) and `github-write` |
| `state-setup` | state only | Reset leaves "partial" until re-activation |
| `summary`, `runner-inputs`, `controller-status` | read only | No action |
| new: `activate, intake, intake-next, admit, reject-intake, resume, hold` (names are discretion) | | Refuse unless activated (`activate` excepted). Add approval-file commands to the exclusion set at `job:3093-3095` |

One choke point for D-17 and pins: `_ControllerLease.require_job` (`_nominated_runner.py:260`), used by `job`,
`gate` and `dispatch`. `abandon` does not call it (correct).

### Other paths

| Path | Acts on | Treatment |
|---|---|---|
| `dispatch` | model probe and role launch | **Apply** launch checkpoint (section 6); refuse unmarked nominated |
| `route` | runs `job sync`/`agents` | Covered by `job`; do not edit `route.main` |
| `gate` | runs `checks.sh` on branch code | `require_job`. **Residual:** branch code runs as the same user |
| `nominate` | writes a grant draft | **Refuse** (add an activation check in `bind_nomination`; it has none) |
| `tests/nominated_validation.py` `drive`/`resume` | model preflight, create, roles, publish, merge | **Refuse** every non-`verify-*` step in `_run_action` (`_nominated_runner.py:1000`), including preflight's model probe; `cmd_create` refuses runner admission. `recover-admission`, `cancel-admission`, `verify-*` stay |
| `init`, `status`, `prepare`, `view` of the runner | run state only | No target action |
| Proof harness `_proof_cli` via `tests/live_validation.py` | **real push, PR, merge** (`_proof_cli.py:142-158`) | Currently unguarded. **Refuse** when activated |
| `doctor`, `model-settings`, `scripts/check-lock-semantics.py` | read, config, local | No target action (a config change may trip pins) |
| `scripts/factory-loop.py` | model sessions in this repository with write tools (development harness) | List it; no push found [VERIFIED: search]. Plan should say whether it refuses |
| Label builder agent | commit, push, `gh pr create` | **Named limit (D-02)** |
| Nominated builder agent | local edits | No publish; D-04 |
| Other role agents (nominated spec-writer, approver, reviewer have `execute`) | whatever the CLI permits | Named limit P-04; `dispatch` grants no shell |
| Orchestrator's `gh issue comment` / `gh issue create`, task-tool spawns | GitHub writes, launches | **Instruction only** (`controller-check`). Blocking B2 |
| Git and Copilot hooks during session publish/launch (no Git guard on this path) | arbitrary | Named limit |

---

## 5. SAFE-02, O-11, O-13

**Today:** the claim pins one digest over source files directly in `factory/bin` (`code_digest`,
`_controller_claim.py:479`); grants pin file lists. Neither records a per-run version, and neither covers profiles,
`checks.sh` or config. [VERIFIED]

**Design:**
- At admission write a per-job version record in the **safety state** (not only `job.json`): sha256 per file for
  every source file in `factory/bin`, `factory/checks.sh`, the non-model part of `config.json`
  (`pinned_check_config`, so a model change does not pause jobs), `.github/agents/factory-nominated-*.agent.md`,
  `.github/skills/factory/SKILL.md`; plus the HEAD commit for information.
- Verify in `require_job` and again before each effect (pass an optional `pin_check` to `configure`; the four
  existing arguments stay).
- Mismatch: pause with reason "code changed", send nothing.
- D-12: a resume appends a new version entry; old ones are kept.
- Phase 11's claim refuses "code changed" first, and `controller-release` refuses while a job holds a slot, so the
  D-12 flow is: takeover approval → fresh comment → resume form. Say this in the skill.
- Limits: interpreter, `git`, `gh`, `copilot` and already-imported modules are not covered.

**O-13 (launch):** `role_launch_boundary` calls the checkpoint only `if git_guard_active()`
(`dispatch:48-51`). [VERIFIED] Add an `elif` for jobs with the `nomination` marker that calls a new helper in
`_nominated_runner`:
- `before-acp`/`after-acp`: re-check comment and eligibility (no ledger entry);
- `before-role`/`after-role`: `effect_checkpoint(job, "launch", digest, "before"/"after")`.

The digest must include the `--session-id` (pass it as an extra keyword), or a relaunch of the same round is refused
"effect already begun". Keep the call name and the `"before-role"` constant (`CALL_SITES["dispatch:main"]`). The
existing `check_launch_boundary` cannot be reused: it needs a runner action binding.

---

## 6. INTAKE-06/07, D-09, D-10, D-12, D-18

### Protected effects

`EFFECT_CLASSES = ("launch", "push", "pr_create", "pr_ready", "check_status", "merge")`
(`_effect_checkpoint.py:48`).

| Effect | Site | Checkpoint today |
|---|---|---|
| launch | `dispatch` probe (`:311`) and role run | Only under the Git guard (O-13) |
| push | `job:2093` | Yes (`:2090/2098`) |
| pr_create | `job:2105` | Yes (`:2102/2114`) |
| pr_ready | `job:2172` | Yes (`:2171/2173`) |
| merge | `job:2183` | Yes (`:2178/2190`) |
| check/status publication | No call site found: the factory only reads check runs (`job:876`, `_nominated_remote.py:126`); the one POST/PUT code is the proof harness | n/a; state this |

**Per-process configuration:** `configure()` is module state; each command configures from durable state (section 3),
only when activated. Unconfigured refuses "unconfigured", which is fail closed.

**Provider/reader adapter (required).** `_before` asks eligibility (`_effect_checkpoint.py:257`) before
`begin_effect` re-fetches the comment (`:278`), but `Source.permission` needs a login learned from `get_comment`
(`_nominated_comment.py:98`). Naive wiring refuses every effect as "permission uncertain". The adapter should set the
login recorded at receipt before the permission call; `permission` already verifies the user id matches, so a
renamed account fails closed. It must also turn a 404 into `LookupError` (otherwise a deleted comment reads as
"unavailable": `_nomination_authority.py:437-442`). `Source._get` discards stderr; take the status the way
`_nominated_executor` parses `(HTTP 404)`. [VERIFIED]

### Six pause reasons (O-10)

`PAUSE_REASONS = ("nomination edited", "nomination deleted", "re-fetch unavailable", "re-fetch ambiguous",
"eligibility lost", "transition conflict")` (`_nomination_authority.py:47-48`);
`AUTHORITY_PAUSE_REASON = "transition conflict"` (`_controller_claim.py:121`).

| D-09 reason | Authority value | Change |
|---|---|---|
| comment edited or deleted | `nomination edited` / `nomination deleted` | adapter for 404 |
| author no longer permitted or allowlisted | `eligibility lost` | — |
| GitHub check unavailable or unclear | `re-fetch unavailable` / `ambiguous`; uncertain permission stays `eligibility lost` with sidecar cause | T8 |
| effect outcome unconfirmed | **new** | `_before` refuses "unconfirmed effect" today **without pausing**, so the job could never enter resume; pause there, and also after a failed send |
| shared safety pause | **new**, set as `AUTHORITY_PAUSE_REASON` | Also give `report_failure` the real store and authority: `report_contradiction` passes stubs (`job:663-666`) so marked jobs are not paused |
| factory code changed | **new** | section 5 |

`transition conflict` is not one of the six: show UNKNOWN. A permission allowlist that raises is reported as
ineligible, not uncertain (`_nomination_provenance._eligibility`); name that.

Sidecar: one small owner-only file per job in safety state: `{paused_at, cause}`. `paused_at` is also D-16's
"current pause" cutoff, which nothing records today.

### Continue after a pause between effects (new work)

- `cmd_publish` requires `publication == "not-started"`; a loss after the push leaves `push-started`, which
  `unconfirmed_operation` (`job:378-400`) reports as unconfirmed and `clear-pause` then refuses.
- `cmd_merge_nominated` saves `merge = "ready-started"` (`job:2165-2166`) **before** the `pr_ready` checkpoint, so a
  refusal leaves "started" state with nothing sent.

For marked jobs only (inside `if "nomination" in job`, T14): a nominated read-back reconcile; continue publish from
PR creation when the ledger shows the push confirmed and origin is at the head (never re-push); on a `before`
refusal restore the not-sent state. Keep the existing publication/merge values: the dashboard and
`unconfirmed_operation` treat any other value as invalid. Keep checkpoint and effect under the same stable
condition (`gate_violations`).

### Resume (D-10, D-12)

`job resume <job> <approval>` (approval shows the reason and names the new comment):
1. Shared pause already cleared (`clear-pause`; also make it refuse while a marked job's ledger has
   started/unknown effects).
2. Exclusion: identities of earlier claim epochs must be spent, or the gate blocks "exclusion not established"
   (`_recovery_gate.py:465-475`). Takeover passes `[]` today; pass the paused marked jobs. A paused job holds its
   slot, so it crosses epochs only by takeover; a paused job that is in a waiting stage could cross by
   release/claim, so cover that case too.
3. `RecoveryGate.resume(job, event, <controller/takeover-run.json>, creation_lock=…, executor=<record only>,
   read_back=…)`. The takeover run file is a valid run lock target (`_read_run` accepts `{version, id}`).
4. Read-back answers `completed` only on positive evidence; absence stays unavailable.

**Consequence to show at plan review:** a launch effect has no read-back. A loss found *during* a launch, or a crash
mid-launch, leaves it UNKNOWN (`_after`, `_effect_checkpoint.py:284-307`), so under P-04 plus INTAKE-07 that job can
only be abandoned. A loss found before the next effect stays resumable.

`resume_point` picks by effect class, not round (`_recovery_gate.py:134-140`); resume by job stage instead and treat
the executor call as a record.

### D-18: the held state

- Do not use `needs-human`: it is in `WAITING` (`job:104`) and frees the slot. Keep stage `approve`, add
  `job["hold"] = {reason, at}`; `running()` already counts `approve`.
- `cmd_merge_nominated` does not read `auto_merge` (`job:2121-2203`): D-18's two forms rest on the approval file.
- `advance … merged` is legal today for any nominated job whose PR reads MERGED (`job:1010-1060`); refuse it for
  marked jobs, or a hand merge is recorded as a factory outcome.
- Proposed dashboard label: **"held — your decision"**, with "merge decision" or "approver escalated", no running
  pulse. It is a fifth display state beside DASH-04's four; show the wording at plan review.
- Round exhaustion or a blocked build still go to `needs-human` and free the slot (existing behaviour); show it as
  "waiting for you", and confirm at plan review.

---

## 7. Receiving comments (D-16), admission (D-07), O-08

**Listing.** `Source._get` requires a JSON object (`_nominated_comment.py:66`), so it cannot read a list. Add one
method there:
`GET repos/{repo}/issues/{n}/comments?per_page=50&page=p`, fixed argv, bounded pages (e.g. 20).
Incomplete or ambiguous means: page bound reached, response over the byte cap (1 MiB today; 50 long comments can
exceed it, so set a larger listing cap), duplicate or out-of-order ids, or the issue's `comments` count differing
before/after or from the listed total (offset pagination can skip on deletion). [ASSUMED: GitHub ordering and the
`comments` field behaviour; fakes cannot prove them]

Candidates: body exactly `/factory run`; sort by `(created_at, id)`. Skip ids that already have a record (avoids
repeat audits). Route each through `receive()` (`_nomination_queue.py:251-271`): validate, audit on rejection,
resume for a paused job, else admit.

**Cutoffs** (comment must be strictly after cutoff + skew):

| Cutoff | Source |
|---|---|
| activation / reset | record |
| previous job ended or abandoned | `terminal_at` of the issue's records (kept long enough only if retention ≥ window + skew) |
| rejected form | `terminal_at` set by `mark_invalid` |
| current pause | sidecar `paused_at` |

Before activation cutoff: refuse and audit. Obsolete or duplicate: call `store.admit` with `active_jobs` returning
non-empty, which writes `IGNORED_DUPLICATE` with no new method.

**O-08.** Production path: receipt calls `store.admit(..., capacity=lambda: True)` so every new request is
`QUEUED`; the only admission is `wake_up` → `promote_queued`, oldest first. Also add a constructor keyword (default
off) making `store.admit` queue behind any QUEUED record, and set it in production; T7 stays green and the store
itself refuses overtaking.

**D-07 and D-08.** `intake-next` = `wake_up` with an admitter that returns `None` (nothing consumed; invalid ones
are marked) and reports the oldest. The factory shows the form. Yes → `admit` (an admitter that calls `cmd_create`
only if the key matches the approval). No → `mark_invalid`. "Automatic" is skill behaviour, not code.

**D-11.** At receipt, do not count a finished unmarked job as active (so it queues); at promotion, count it unless
the approval names it, which yields `IGNORED_DUPLICATE` (the "ignored" of D-11). After an abandon, `cmd_create`
also needs `allow-new`; the same form can cover both.

**Cross-checkout.** `active_jobs` must add `store.active_bound_jobs()`: `admit`'s own check sees only QUEUED and
admitted-unpublished records. Records hold job ids only, and two checkouts can reuse an id, so match on issue as
well before `mark_job_terminal`.

**Abandon (O-22/F7).** Configure the store in `abandon`; `settle_nomination` then runs through `save_durable`. For
a missing or unreadable job (`retire_unrecorded_job`, `job:2929`), after the folder is set aside call
`reconcile(issue=…)` then `mark_job_terminal`.

---

## 8. D-04, D-03, D-18 approvals

**Candidate guard today** [VERIFIED `job:1786-1893, 1939-1970`]: `READY` commits without runner evidence;
`BLOCKED` requires a `runner_check` that passed with identical inputs, and `runner_inputs` itself requires the
report's first line to be `STATUS: BLOCKED` (`:1817`). `cmd_runner_check` requires
`approval.get("blocked_checks_only") is True` (`:1837`).

For marked jobs:
- Builder has no shell: `dispatch` already grants none; the nominated builder profile still lists `execute`, so add
  `--deny-tool=shell` for marked builder launches [ASSUMED flag syntax; confirm locally, no model call]. Editing the
  profile instead would change behaviour before activation.
- `cmd_candidate` refuses `READY` (without a shell it cannot have run checks; publish precedes the committed gate,
  so unchecked code would be pushed).
- Require `BLOCKED` with second line `HANDOFF: checks-only/v1` (the profile already defines it). The factory then
  writes the runner-check approval under the per-job form. The `blocked_checks_only` statement then rests on the
  builder's marker plus the form, not a fresh maintainer attestation: say so at plan review and in SKILL.md, whose
  current text demands an attestation.
- `checks.sh` runs builder-written code as the same user (`check_environment` passes only PATH, LANG, LC_ALL,
  TMPDIR): not a sandbox.

**Files the factory writes from one form:**

| File | Fields (from code) |
|---|---|
| per role launch | `model_calls, job, issue, repository, operator, model, role, model_policy`, plus `<role>_write` (`dispatch:184-215`) |
| runner check | `runner_checks, blocked_checks_only, authorization_id, job, issue, repository, operator, inputs` |
| publish | `publish, issue, branch, head, repository, operator` |
| merge | `merge, ready, issue, pr, branch, head, repository, operator` |

Only runner-check ids are single-use. Nothing proves the orchestrator asked. Record the form in the job at admission
and require publish/merge approvals to carry its reference; still name the limit. D-03's unseen head must be shown
at plan review.

---

## 9. Status file and dashboard (D-13, D-14, DASH-04)

**How the page validates today** [VERIFIED `dashboard.html` script]: intent `status` must be one of `pending,
published, unpublished, cancelled, abandoned`; a job with `admission`, an intent or stage `accepted`/`cancelled` must
match its intent or becomes an "unconfirmed" card; candidate `publication`/`merge` values are a closed set; an
unknown stage becomes a banner.

**Status file:** `factory/jobs/intake-status.json` (ignored by every job enumeration: not a directory, no number
prefix), atomic replace, written only when activated, after each checked command and launch boundary:
`{version, as_of, repository, entries: [{issue, comment_url, requester_id, requester_login?, state:
running|queued|paused|held|UNKNOWN, job?, position?, reason?, since}]}`. Never write it unconditionally: tracer tests
compare the jobs tree byte for byte.

The store does not keep the login (bound fields are ids only); keep it from `Source.login` at receipt, and show the
id if unknown.

**Page:** load in `poll()` only; validate shape strictly; show `as_of`; queue rows in their own section without
`data-job`; for a job with `job.nomination`, take state from the status entry, drop the pulse unless `running`, and
show UNKNOWN when the entry or file is missing or malformed. Escape with `esc`; build comment links with the same
regex the `nominator` function uses. Do not change snapshot mode.

---

## 10. Plan breakdown

**Tracer slice first:** temporary checkout + temporary HOME + fake `gh`/`copilot`; activate through a library helper
in a **new** fixture file → `intake` → QUEUED → `admit` → marked job → builder launch checkpoint → runner check →
candidate → publish (two checkpoints) → comment edited → merge refused, job paused → status file. It proves the four
gaps (claim bridge, adapter, session admission, store wiring).

| Order | Plan | Content |
|---|---|---|
| 1 | Tracer, inert | Activation read rules (no command creates activation), claim bridge, store/checkpoint wiring, adapter, `intake` + `admit`, session admission |
| 2 | Intake semantics | Listing completeness, cutoffs, D-06, D-07/D-08 pass, O-08, D-11, abandon/allow-new/store settle, interrupted admission |
| 3 | Effects, pauses, versions | O-13 launch check, O-10 reasons and sidecar, unconfirmed and shared pauses, O-11 pins |
| 4 | Recovery and finish | Nominated reconcile, publish/merge continuation, resume, takeover spending, D-12, D-18 hold, D-04 |
| 5 | View | Status file and page (D-13, D-14, DASH-04) |
| 6 | **Switch on (last)** | `job activate` with every SAFE-01 refusal together (D-02, D-15, D-17; runner, `nominate`, proof harness), skill and README, inventory, full suite, independent review |

Waves are sequential: nearly every plan edits `job`. Before plan 6 nothing can create activation, which satisfies the
ROADMAP "switch on together" rule. New behaviour in plans 1-5 is keyed on activation or the marker.

**Verification:** `PYTHONPATH=tests python3 -B -m unittest -q <module>` per task; full suite plus
`tests/real_home_guard.py` at the end. Keep all HOME reads in `_safety_state` (the guard counts only listed files).
The last recorded full runs took about 1135-1234 s locally against a 30-minute CI limit; watch the added time.
Python 3.10 and Linux have not been run.

## Don't Hand-Roll

| Problem | Don't build | Use | Why |
|---|---|---|---|
| Comment validation | a second parser | `validate_event` | exact-body, edit, actor, issue-vs-PR cases |
| Dedup/queue | a list in `job.json` | `NominationStore` | atomic records, tombstones, cross-checkout |
| Oldest-first | a sort in `job` | `wake_up` / `promote_queued` | nonce-protected, revalidates |
| Resume | editing the authority file | `RecoveryGate.resume` | write-ahead intent, attempt limit |
| Approvals | ad hoc JSON reads | `read_approval`, `start_action`, `use_approval` | owner-only, outside checkout, single use, logged |
| Launch check | a second re-check function | `effect_checkpoint` | ledger and replay refusal |

## Common Pitfalls

1. **Every effect refused "claim not held".** No bridge (section 2).
2. **Every effect refused "permission uncertain".** Permission before fetch (section 6).
3. **Deleted comment reported as unavailable.** No 404 mapping.
4. **The oldest queued entry blocks the queue for ever.** `cmd_create` refusals (issue closed, abandoned without
   `allow-new`, empty body, protected) leave it QUEUED and the pass stops at the first failure. Every such refusal
   must lead to a form that can close it (`mark_invalid`).
5. **Resume blocked for ever** by unspent identities from an earlier epoch.
6. **Audit store bricked** by a large `audit_retention`.
7. **`NameError` in AST-extracted functions** (T13/T14). Run `test_capacity_safety` and
   `test_disposition_integration_offline` after every `job` edit.
8. **Second launch or push refused "effect already begun"** when the digest is not unique per attempt.
9. **Pause recorded but job not paused** on an unconfirmed effect, so no resume path exists.
10. **`authority.load` writes** (initialises, witnesses). Call it only for marked jobs, inside a command.
11. **Older code resets activated state** and carries on; new code then refuses (by design with the witness).

## Code Examples

```python
# Pattern for new logic inside functions that tests extract from `job` (sketch, not run)
if lease is not None and lease.record["version"] == 2:      # inactive in every existing test
    from _nominated_runner import configure_intake          # hypothetical helper; local import
    configure_intake(lease, REPO)
```

```python
# Bridge probed in a temporary directory (private names of _controller_claim; make it a function there)
fd = os.dup(_COMMAND["fd"]); token = (1 << 20) + secrets.randbits(40)
os.lseek(fd, token, os.SEEK_SET)
_HELD = {"pid": os.getpid(), "fd": fd, "state_root": os.path.abspath(state_root), "target": target,
         "controller_id": record["controller_id"], "epoch": record["epoch"],
         "identity": (st.st_dev, st.st_ino), "token": token}   # st = os.fstat(fd)
# release with reset_claim() when the command ends
```

## Runtime State Inventory

Not a rename phase; included because activation changes state.

| Category | Found | Action |
|---|---|---|
| Stored data | Existing unmarked nominated jobs in `factory/jobs`; runner run files; replay ledger entries | No migration; D-17 blocks mutation; cutoff covers old comments |
| Live service config | None found in the repository | None |
| OS-registered state | None found | None |
| Secrets/env | Session token variables unchanged; new allowlist file path | Maintainer owns the file |
| Build artifacts | `__pycache__` only | None |

`state-setup` has not been run against the real HOME (CONTEXT, Specifics); not checked here.

## State of the Art

| Old | New in Phase 12 |
|---|---|
| Phase 8 modules used only by tests | Wired per command from durable state |
| Sandbox grant runner for comment nomination | Disabled after activation |
| One generic pause reason | Six fixed reasons plus sidecar cause |

## Security Domain

ASVS level 1, block on high (`.planning/config.json`).

| ASVS | Applies | Control |
|---|---|---|
| V2 Authentication | partial | GitHub identity by numeric id from a re-fetch; delivery authenticity UNKNOWN |
| V3 Session | yes | Phase 11 session token; unchanged |
| V4 Access control | yes | role in write/maintain/admin **and** allowlist, at receipt, admission and every effect |
| V5 Input validation | yes | exact command body; typed ids; closed JSON schemas; size bounds; issue text never in a prompt |
| V6 Cryptography | yes | `hashlib.sha256`, `secrets`; nothing custom |
| V7 Errors and logging | yes | fixed categories, bounded audit, no bodies or stderr |

| Threat | STRIDE | Mitigation |
|---|---|---|
| Edited comment turned into the command | Tampering | `updated_at == created_at`, re-fetch |
| Comment spam | Denial of service | no tombstone for unauthorized; bounded audit; listing cap (an over-long thread refuses, a stated limit) |
| Forged approval file by the orchestrator or a role | Spoofing | owner-only, outside checkout, form record; instruction-only limit |
| Replay across routes, reset or activation | Replay | tombstones, cutoffs, runner disabled |
| Older checkout | Elevation | version + witness; B1 |
| Builder-written code during checks | Elevation | stripped environment; named limit |

## Environment Availability

| Dependency | Available | Note |
|---|---|---|
| Python | 3.14.7 | 3.10 floor NOT RUN |
| git | 2.56.1 | |
| node | 24.24.0 | page harness test |
| gh, copilot | present | not executed; tests use fakes |

## Assumptions Log

| # | Claim | Section | Risk if wrong |
|---|---|---|---|
| A1 | `--deny-tool=shell` denies the shell in this Copilot CLI | 8 | builder keeps a shell through user settings |
| A2 | GitHub lists issue comments in ascending order and `comments` matches the list | 7 | spurious refusals or a missed comment |
| A3 | GitHub 404 for a comment in a readable repository means deleted | 6 | wrong pause reason |
| A4 | Proposed limit values | 3 | operational only; show at plan review |
| A5 | The designs in sections 2-9 pass the tests named; only the store, reason and bridge parts were probed | all | a plan may still hit a conflict: run the named modules per task |

## Open Questions (RESOLVED 2026-12-31)

1. A pause found during a model launch is abandon-only. Recommended: accept (follows P-04 and INTAKE-07).
   - Disposition 2026-12-31: decided in plan 12-08; to the maintainer at Gate A (12-01 disclosure 4).
2. "held — your decision" as a fifth display state; `needs-human` of a marked job frees the slot.
   - Disposition 2026-12-31: decided in plans 12-07 and 12-09; the labels go to the maintainer at Gate A (12-01
     disclosure 7).
3. D-04 attestation rests on the builder's handoff marker plus the per-job form.
   - Disposition 2026-12-31: decided in plan 12-06, with the factory running the checks itself; the shell control
     goes to the maintainer at Gate A (12-01 disclosure 2), and so does the replacement of the separate
     attestation by the marker plus the form (12-01 disclosure 10).
4. A comment posted within the skew margin after a job ends or a form is rejected is consumed as a duplicate.
   - Disposition 2026-12-31: decided in plan 12-03, following D-16; the pause case is ordered in plan 12-05.
5. A crash mid-resume-transition is abandon-only (T10).
   - Disposition 2026-12-31: decided in plan 12-08; to the maintainer at Gate A (12-01 disclosure 4).
6. Publish/merge approval files bind a head the maintainer did not see (D-03).
   - Disposition 2026-12-31: to the maintainer at Gate A (12-01 disclosure 5); the second merge form is bound to
     what it shows (plan 12-07).
7. Should `scripts/factory-loop.py` refuse on an activated account?
   - Disposition 2026-12-31: decided in plan 12-10: yes, on every activation state other than inactive.

## Sources

### Primary (HIGH)
- This checkout: `factory/bin/*`, `factory/dashboard.html`, `.github/skills/factory/SKILL.md`,
  `.github/agents/factory-*`, `tests/*` (files and lines cited above; large modules read in the relevant ranges).
- `git show`/`git grep` at `11525ae` for Phase 10 behaviour.
- Probes (no repository file changed, temporary HOME): global FIFO in `store.admit` (10 modules, 167 tests,
  1 failure); new pause reasons with and without a `paused_at` key (11 modules, 177 tests; 1 failure with the key,
  0 without); command-lock to held-claim bridge.

### Not used
- No network, GitHub or documentation lookup (instructed). The research-plan seam was therefore not run; external
  behaviour is tagged ASSUMED. Full suite not run. No command was run against the real HOME.

## Metadata

- Test conflicts: HIGH for T7 and T9 (run); HIGH by reading for the rest; completeness MEDIUM (large test files
  were searched for structural scans and read where matched).
- Architecture: MEDIUM. Pitfalls: HIGH (code-derived).
- Valid until: the next change to `factory/bin` or `tests/`.

## Blocking questions for the maintainer

**No existing-test edit is requested.** Each optional edit in section 1a has a design that avoids it.

**B1. "From any checkout" can only be narrowed (INTAKE-03, SAFE-01, SAFE-02).**
No change in this checkout can stop older code. With `version: 2`: Phase 11 checked commands stop; Phase 10 code
stops only its nomination path; older code stops nothing; and an older Phase 10/11 checkout can still run an
approved `state-setup --reset` with `replaces: null`, retiring the activated state (new code then refuses until
re-activation; old code carries on).
Recommended: accept as a named limit: the three requirements hold only for checkouts that contain Phase 12, and no
older checkout of this target is to be run or reset after activation. Alternative: leave the three requirements
unmet.

**B2. SAFE-01 allows only "applies the checks or refuses", and some actions can do neither.**
D-02 names only the label builder's push. Also outside code enforcement: (a) the orchestrator's own `gh` writes and
task-tool agent spawns (instruction only, as accepted for ordinary runs in Phase 11); (b) whatever a role process
does with its own tools (P-04); (c) `checks.sh` in `gate` and `runner-check`, which runs branch code as your user and
could reach GitHub; (d) Git and Copilot hooks on the session path.
Recommended: accept (a) to (d) as named SAFE-01 limits. Alternative: SAFE-01 stays unmet.
