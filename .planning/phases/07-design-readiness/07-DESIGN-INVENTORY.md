# Phase 7 Design Inventory: Existing Behavior vs INTAKE-01 and HOST-02

Status: design-only inventory. It grants neither Gate A (Phase 8 offline
implementation) nor Gate B (Phase 9 live proof). Citations are
`path:line` into the tree at base commit d6b100c (the pre-phase base); every
claim is anchored by a backticked symbol near the cited range.

## Method and Boundaries

Files actually read for this inventory (read-only):

- `factory/bin/_intake_admission.py` (read in full)
- `factory/bin/job` (the lock, capacity, resolve, create, intake-effect and queue regions)
- `factory/bin/_validation_state.py` (the pinning, propose/begin/finish, lock and write regions)
- `factory/bin/_nominated_runner.py` (launch claims, launch boundary, admission recovery and cancel, polling, interrupted-merge reconciliation)
- `factory/bin/_nominated_grant.py` (accepted-hooks grant checks, create-attempt marker, slot checks)
- Tests, read by named function only: `tests/test_capacity_safety.py`, `tests/test_nominated_integration.py`, `tests/test_nominated_runner.py`, `tests/test_validation_state.py`, `tests/test_nominated_grant.py`
- Planning and spec documents named in the plan (REQUIREMENTS, ROADMAP, Phase 06 verification and live report R4, the offline-tests CI workflow)

Boundaries observed:

- The reading was read-only. Nothing under `factory/` or `tests/` was edited, staged or committed by this plan.
- Revision after independent review: the staging-window, EX-01, GAP-01, GAP-06, GAP-10 and PROP-05 wording was corrected after additionally reading `publish` in `factory/bin/_intake_admission.py`, the creation path and `cmd_publish` in `factory/bin/job`, the body of `tests/test_nominated_integration.py` `test_maintainer_missing_intent_does_not_admit_or_hold_a_job`, and `locked_run` in `factory/bin/_validation_state.py`. Nothing else in the inventory changed.
- No environment dump, git configuration, authentication output or raw session log was produced, and the credentials file was not opened.
- Absence claims were checked with read-only, case-insensitive term searches over `factory/bin` (term-level hit lists only). A short excerpt of `factory/bin/doctor` and of `factory/bin/_nominated_executor.py` was seen only through those term searches, not by reading the whole file; claims about them are limited to the cited lines.
- No model call, GitHub write, Actions run or merge occurred, and the factory runner was not executed.
- This phase grants neither Gate A nor Gate B. Nothing here selects a second-host mechanism or describes a design as implemented.

## Tracer Thread

Thread traced: a second nomination or concurrent request arrives for an issue that already has an active job. Classification vocabulary: exists, operator-manual, gap.

### Step 1: is the target job admitted or held?

- `factory/bin/_intake_admission.py:387-393`: `is_admitted` is true for a job that has an `admission` record or stage accepted or cancelled, or whose id has a live intent record. Classification: exists.
- `factory/bin/_intake_admission.py:375-384`: `_live_intents` refuses when two live intent records name the same job id ("conflicting intake intents hold capacity"). The key is the job id, not the issue number or a request identity. Classification: exists (local, job-id keyed).
- `factory/bin/_intake_admission.py:403-404`: `holds` returns every pending intent as a held slot (via `_live_intents`), so a pending intent consumes capacity. Classification: exists.
- `factory/bin/_intake_admission.py:406-408`: `holds` refuses admission when a published or cancelled intent has no matching job record ("published intake job is missing"); a published-but-cancelled intent whose job confirms the cancellation is still returned as a held slot (`_verify_publication`). This is a different case from a pending intent: it refuses admission rather than consuming capacity. Classification: exists.
- `factory/bin/_intake_admission.py:409-413`: `holds` also refuses when an admitted job has no intent ("intake intent is missing"), in the loop over `records.items`. Classification: exists.
- `factory/bin/job:414-416`: `is_admitted` is consulted in `resolve_for_effect` before any effect on an existing job, which then calls `publication` and refuses a cancelled admission. Classification: exists.

### Step 2: the on-disk intent record

- `factory/bin/_intake_admission.py:20`: `INTENT_PREFIX` names the `.intake-intent-<action>.json` record; the file name carries the controller action id. Classification: exists.
- `factory/bin/_intake_admission.py:121-144`: `publish` writes a pending intent, renames a staged folder into place and then marks the intent published. Classification: exists.
- `factory/bin/_intake_admission.py:134-135`: `os.path.lexists` refuses when the target job path or this action's own intent already exists ("do not replay"). It does not look at other actions' intents or at the issue number. Classification: exists for exact replay, gap for a different action naming the same issue.
- `factory/bin/_intake_admission.py:142`: `_publish_exclusive` renames the staged folder with a no-overwrite flag, so an already-present target is refused. Classification: exists.
- `factory/bin/_intake_admission.py:147-172`: `recover` only confirms or closes the exact consumed intent and never publishes. Classification: exists.

### Step 3: per-job advisory lock and creation lock

- `factory/bin/job:143-171`: `acquire_creation_lock` takes a non-blocking exclusive lock on one creation lock file and refuses when creation is active. Classification: exists (single host, single checkout).
- `factory/bin/job:158`: `fcntl.flock` on the creation lock handle. Classification: exists.
- `factory/bin/job:196`: `fcntl.flock` on the per-job `.lock` file in `load`, refusing when the job is active. Classification: exists.
- `factory/bin/_intake_admission.py:271`: `fcntl.flock` probes that the controller run lock is still held by its owner. Classification: exists.
- `factory/bin/_intake_admission.py:276`: `fcntl.flock` re-locks the inherited descriptor, tying a worker to the active controller run lock. Classification: exists (same host only).

### Step 4: duplicate-issue check and concurrency cap

- `factory/bin/job:987-990`: `existing` jobs for the issue number refuse creation ("already has job") while the creation lock is held. Classification: exists for published jobs; the key is the issue number in this checkout's job directory.
- `factory/bin/job:313`: `STAGE_PREFIX` staging folders are skipped by `all_jobs`, so a staged-only admission is not seen by the `existing` check at job:987. Classification: exists (by reading).
- `factory/bin/_intake_admission.py:136-141`: `publish` creates the staged folder and writes its files before it writes the intent record (the intent `write_private` follows the staging, ahead of `_publish_exclusive`), so there is a step in which a staged folder exists and no intent record does. In that step neither the `existing` check nor `holds` sees the admission. Test evidence: `tests/test_nominated_integration.py:301` (`test_maintainer_missing_intent_does_not_admit_or_hold_a_job`) makes the intent write fail and then calls `require_slot`; the job is not admitted, no hold is recorded and the slot is not refused, so the cap is not a guard in that window. The creation lock serializes live creators but is released on exit; I did not read a test that exercises a second admission after such an interruption. Classification: gap (the missing-hold fact is shown by that test; the consequence for a later admission is inferred from reading).
- `factory/bin/job:998`: `require_slot` is called during creation and refuses when the cap is reached. Classification: exists.
- `factory/bin/job:383-392`: `require_slot` counts running jobs plus pending intent holds against the cap. Classification: exists.
- `factory/bin/job:88`: `CONCURRENCY` is read from the configuration. Classification: exists.
- `factory/config.json:2`: the `concurrency` value is 1 in the checked-in configuration. Classification: exists.

### Thread verdict against INTAKE-01 (duplicate or concurrent deliveries do not create duplicate jobs)

Classification: gap. Within one checkout on one host, a second nomination for an issue that already has a published job is refused at job:987-990, an admission whose intent record has been written is held by that record, and concurrency is bounded. What the code has no concept of is a delivery, event or nomination identity: the dedup key is the local issue number or job id and nothing persists the request itself. The window between staging and the intent write has no hold at all: `tests/test_nominated_integration.py:301` (`test_maintainer_missing_intent_does_not_admit_or_hold_a_job`) shows no hold is recorded and the slot stays available, so the cap does not guard it, and the staged folder is skipped by the duplicate check.

### Forward references

| Item | Where it is decided | Note |
|------|---------------------|------|
| Durable nomination storage and deduplication key | DR-01 in `07-DECISIONS.md` (plan 07-02) | This inventory supplies the existing-code facts only. |
| Acceptance-criterion and task identifiers | Plans 07-02 and 07-03 | Not invented here. |

## Existing Behaviors

Confirmed by reading the cited code and the cited test. A test citation shows a test exists for the behavior; where I read only the test name and not its body, the Behavior cell says so. Phase 7 did not run any test.

| ID | Behavior | Requirement clause | Evidence (file:line) | Test (file:line) |
|----|----------|--------------------|----------------------|------------------|
| EX-01 | Two separate cases. Capacity: a pending intake intent, and a published-but-cancelled one whose job confirms the cancellation, is returned as a held slot and consumes capacity. Refusal: a published or cancelled intent without its job, or an admitted job without an intent, makes `holds` refuse further admission (it is not a capacity hold). A staged folder with no intent record is in neither case (see the tracer Step 4) | INTAKE-01 duplicate or concurrent deliveries (local part only) | `factory/bin/_intake_admission.py:403-404` (`_live_intents`) for the pending hold and `factory/bin/_intake_admission.py:406-413` (`_verify_publication`) for the refusals | `tests/test_capacity_safety.py:302` (`test_retirement_does_not_discount_pending_or_unmatched_intents`) |
| EX-02 | Admission is refused at full capacity before any intent is written | HOST-02 bounded per-controller concurrency | `factory/bin/job:383-392` (`require_slot`) | `tests/test_nominated_integration.py:285` (`test_maintainer_admission_refuses_full_capacity_before_writing_an_intent`) |
| EX-03 | Job creation is serialized by one exclusive non-blocking creation lock | INTAKE-01 concurrent deliveries (one checkout) | `factory/bin/job:143-171` (`acquire_creation_lock`) | `tests/test_capacity_safety.py:88` (`test_creation_lock_is_exclusive_and_reused_by_same_process`) |
| EX-04 | Loading a job takes a non-blocking per-job lock and refuses when it is held | HOST-02 only the controller acts on a job (one host) | `factory/bin/job:186-209` (`fcntl.flock`) | `tests/test_capacity_safety.py:433` (`test_job_lock_contention_refuses`) |
| EX-05 | Publication stages a folder, records an intent, renames without overwrite and marks the intent published; recovery confirms or closes only the exact consumed intent and never publishes | INTAKE-01 durable nomination (local publication only); HOST-02 ambiguous effects | `factory/bin/_intake_admission.py:121-144` (`publish`) and `factory/bin/_intake_admission.py:147-172` (`recover`) | `tests/test_nominated_integration.py:255` (`test_maintainer_admission_recovers_after_process_exit_at_publication`) and `tests/test_nominated_integration.py:323` (`test_maintainer_admission_closes_intact_unpublished_intent`) |
| EX-06 | A run with an interrupted active action refuses another begin or proposal | HOST-02 ambiguous effects are not blindly replayed | `factory/bin/_validation_state.py:292-297` (`begin`) | `tests/test_validation_state.py:33` (`test_interrupted_action_is_not_replayed`) |
| EX-07 | A completed action cannot be reused; each proposed action gets a fresh random id | HOST-02 unique attempt identities (local actions) | `factory/bin/_validation_state.py:268-289` (`propose`) | `tests/test_validation_state.py:47` (`test_completed_action_cannot_be_reused`) |
| EX-08 | An uncertain outcome moves the run to BLOCKED with a recorded blocker and further proposals are refused | HOST-02 recovery stays blocked; INTAKE-01 remain paused | `factory/bin/_validation_state.py:335-344` (`finish`) | `tests/test_validation_state.py:92` (`test_uncertain_operation_remains_blocked`) |
| EX-09 | A hook-capable launch is reserved once per action with an exclusive write; a second reservation raises | HOST-02 no blind replay; unique attempt identities | `factory/bin/_nominated_runner.py:321-336` (`reserve_launch`) | `tests/test_nominated_runner.py:656-659` (`reserve_launch`) |
| EX-10 | An interrupted merge is reconciled by read-back and is not replayed (the grant test is cited by name only; I did not read its body) | HOST-02 ambiguous effects | `factory/bin/_nominated_runner.py:889-986` (`_reconcile_interrupted_merge`) | `tests/test_nominated_integration.py:510` (`test_scoped_ordinary_interrupted_merge_is_not_replayed`) and `tests/test_nominated_grant.py:974` (`test_new_process_never_replays_an_unconfirmed_effect`) |
| EX-11 | The ordinary check wait is bounded by granted reads and seconds and is never replayed | proof obligation bounded retries | `factory/bin/_nominated_runner.py:810-840` (`_ordinary_check`) | `tests/test_nominated_runner.py:322` (`test_ordinary_wait_reserves_only_bounded_samples_and_never_replays`) |
| EX-12 | Retired job numbers, issues, retry lineages and admission runs are refused when a record is loaded or an effect is requested (the disposition test is cited by name only) | HOST-02 state genesis not silently recreated (pinned identities) | `factory/bin/_validation_state.py:128-147` (`require_unretired_record`) | `tests/test_capacity_safety.py:281` (`test_retired_number_in_store_refuses_before_any_job_lock`) and `tests/test_disposition_integration_offline.py:2015` (`test_retired_issue_lineage_and_admission_run_cannot_be_loaded_under_another_job`) |
| EX-13 | The accepted-hooks grant mode is limited to maintainer-accepted intake and to one approved issue | INTAKE-01 same authority rules | `factory/bin/_nominated_grant.py:266-274` (`ACCEPTED_HOOKS`) | `tests/test_nominated_runner.py:1434` (`test_hooks_need_the_acceptance_mode_and_maintainer_intake`) |
| EX-14 | Cancelling an admission is refused while the run lock is held and once later work may have started | HOST-02 only the controller acts; ambiguous effects | `factory/bin/_nominated_runner.py:734-771` (`cancel_admission`) | `tests/test_nominated_integration.py:391` (`test_maintainer_first_effect_reservation_prevents_cross_process_cancel`) |
| EX-15 | A maintainer acceptance must be an exact ACCEPT record with a valid decision reference; a declined acceptance is refused | INTAKE-01 permission uncertainty fails closed (shape only) | `factory/bin/_intake_admission.py:26-38` (`accepted_intake`) | `tests/test_nominated_integration.py:497` (`test_maintainer_admission_rejects_legacy_grant_and_declined_acceptance`) |
| EX-16 | An unpublished intent is closed by recovery, frees the slot and requires a fresh nomination | INTAKE-01 require a fresh eligible nomination (unpublished case only) | `factory/bin/_nominated_runner.py:691-731` (`recover_admission`) | `tests/test_nominated_integration.py:323` (`test_maintainer_admission_closes_intact_unpublished_intent`) |

## Operator-Manual Only

| ID | Practice | Why it is not code-enforced | Evidence (file:line or document section) |
|----|----------|-----------------------------|------------------------------------------|
| OM-01 | The maintainer acceptance is a field the operator writes into the grant file | `accepted_intake` checks the shape and that the reference is a decision-reference string; I found nothing in the files read that ties the reference to a GitHub actor or event | `factory/bin/_intake_admission.py:26-38` (`accepted_intake`); document: `06-03-LIVE-REPORT-R4.md`, sections "Result" and "Attempts" (operator-nominated run) |
| OM-02 | The acting identity is the local GitHub login of whoever runs the factory | `operator` reads the login through `gh api user`; it identifies the runner account, not a nominating maintainer | `factory/bin/job:124-129` (`operator`); document: `06-03-LIVE-REPORT-R4.md`, section "Readiness inputs for the final run" (Operator identity row) |
| OM-03 | Each protected action needs a distinct human decision reference supplied by the operator | `check_action` requires distinct decision strings per operation; the strings are operator-supplied receipts, and no code read here verifies them against a GitHub event | `factory/bin/_intake_admission.py:283-322` (`check_action`); document: `06-03-LIVE-REPORT-R4.md`, section "Attempts" (each action received its own operator decision) |
| OM-04 | Nomination is a manual operator run of the controller with a grant, not a comment trigger | The requirement text itself records that manual operator nomination does not establish durable provenance, deduplication or permission revalidation; `cmd_create` takes the issue number as an argument | `factory/bin/job:947-948` (`cmd_create`); document: `REQUIREMENTS.md`, INTAKE-01 status sentence |

## Real Gaps vs INTAKE-01 and HOST-02 Text

Kind meanings: PARTIAL is some code, short of the text; ABSENT is nothing in the code; MET is a clause the code already satisfies. Search records have the form ABSENT(term, scope) and are literal case-insensitive term searches, not proofs that no equivalent mechanism exists under another name. "Provable offline?" means a fake-based offline test could demonstrate the clause; "Needs a second host?" means real acceptance cannot be shown from offline fixtures and no second-host mechanism is selected here.

| ID | Requirement clause (quoted from REQUIREMENTS.md) | Kind | What the code does today | Evidence (file:line) | Provable offline? | Needs a second host? |
|----|---------------------------------------------------|------|--------------------------|----------------------|-------------------|----------------------|
| GAP-01 | "duplicate or concurrent deliveries do not create duplicate jobs" | PARTIAL | Within one checkout a second request for an issue with a published job is refused under the creation lock, and an admission with a written intent record is held by it (an admission between staging and the intent write is held by nothing; see the tracer Step 4); the key is the local issue number or job id, and nothing models a delivery or event: ABSENT(term="webhook", scope=factory/bin) ABSENT(term="issue_comment", scope=factory/bin) | `factory/bin/job:987-990` (`existing`) and `factory/bin/_intake_admission.py:375-384` (`_live_intents`) | yes | no |
| GAP-02 | "provenance identify the requester and exact request" | PARTIAL | The admission identity binds run, grant, action, job, issue digest, repository, checkout and the runner's local login; it has no field for a nominating actor or a request or event reference: ABSENT(term="comment_id", scope=factory/bin) | `factory/bin/_intake_admission.py:45-50` (`identity`) and `factory/bin/job:124-129` (`operator`) | yes | no |
| GAP-03 | "Edited events invalidate the nomination and require a new request" | PARTIAL | Creation is refused when the issue title or body digest differs from the digest bound in the grant, and the grant preflight compares the same digest; there is no notion of an edit event or of a request that edits invalidate: ABSENT(term="edited", scope=factory/bin) | `factory/bin/job:968-976` (`expected_issue_digest`) and `factory/bin/_nominated_grant.py:807-811` (`check_preflight`) | yes | no |
| GAP-04 | "Queue labels may aid discovery but do not grant authority" | PARTIAL | When an admitted creation supplies its issue snapshot the label is not consulted, and a nominated creation skips the label check; the v0.1 queue path still treats the queue label as eligibility for non-nominated issues | `factory/bin/job:966-967` (`creation_issue`) and `factory/bin/job:939-940` (`LABELS`) and `factory/bin/job:1117-1118` (`LABELS`) | yes | no |
| GAP-05 | "Permission uncertainty fails closed" | PARTIAL | A malformed or missing maintainer acceptance fails closed; no code read looks up the nominator's GitHub permission, and the only permission read found is the runner account's own check in the doctor prerequisite script: ABSENT(term="collaborator", scope=factory/bin) | `factory/bin/_intake_admission.py:26-38` (`accepted_intake`) and `factory/bin/doctor:57-59` (`viewerPermission`) | yes | no |
| GAP-06 | "Re-check eligibility before each protected effect" | PARTIAL | `check_launch_boundary` wraps the hook-capable launch (the executor calls it before and after the launch), and `check_action` binds each controller operation to its persisted action, grant, provider pins, issue digest and run state; neither includes the nominator's current permission, and neither is a per-remote-effect checkpoint. Publication is two separate remote effects in `cmd_publish`: a branch push, then a separate draft pull-request creation, with a persisted state between them (`push-started`, then `pr-started`); I found no eligibility check between the two in the lines read | `factory/bin/_nominated_runner.py:349-433` (`check_launch_boundary`) and `factory/bin/_intake_admission.py:283-322` (`check_action`) and `factory/bin/job:1505-1507` (`save_intent`) and `factory/bin/job:1513-1515` (`save_intent`) | yes | no |
| GAP-07 | "on loss, pause future effects, reconcile in-flight operations, and require a fresh eligible nomination" | PARTIAL | An unconfirmed outcome blocks the run, and recovery of an unpublished intent ends BLOCKED with a fresh nomination required; no eligibility-loss trigger exists, so the pause, reconcile and fresh-nomination path is reached only through the unpublished-intent case | `factory/bin/_nominated_runner.py:691-731` (`recover_admission`) | yes | no |
| GAP-08 | "Resume the same job only after all in-flight outcomes are confirmed; otherwise remain paused with UNKNOWN" | PARTIAL | An unconfirmed publication or merge operation refuses further effects, and scenario results start as UNKNOWN; resume is gated by operation state, not by a re-established nomination | `factory/bin/job:354-356` (`require_confirmed_outcome`) and `factory/bin/_validation_state.py:245-246` (`UNKNOWN`) | yes | no |
| GAP-09 | "If permission evidence cannot be bound to a protected effect, that effect class remains blocked" | ABSENT | No permission evidence exists to bind, so no effect class is blocked for lack of it; effects are bound to exact action digests only: ABSENT(term="collaborator", scope=factory/bin) | `factory/bin/_intake_admission.py:283-322` (`check_action`) | yes | no |
| GAP-10 | "A target has at most one active controller across local and Actions hosts" | PARTIAL | The run lock is an advisory lock on a file named from the run path (`path.name + ".lock"` beside the run file), so it excludes another holder of the same run file only; the creation lock serializes job creation only. Neither establishes target-wide exclusivity of one controller, nothing spans hosts, and there is no controller identity or ownership record: ABSENT(term="controller_id", scope=factory/bin) | `factory/bin/_validation_state.py:437-462` (`locked_run`) and `factory/bin/job:143-171` (`acquire_creation_lock`) | no | yes |
| GAP-11 | "a competing host defers without dispatching model work or changing job, PR, check, or merge state" | PARTIAL | A competing local process is refused before dispatch when the run lock is held (nonblocking lock raising "validation run is active"); there is no cross-host deferral | `factory/bin/_validation_state.py:449-451` (`fcntl.flock`) | no | yes |
| GAP-12 | "Per-controller concurrency is bounded and defaults to one" | MET | The cap is read from configuration, the checked-in value is 1, and pending intents and held jobs count against it | `factory/bin/job:383-392` (`require_slot`) and `factory/config.json:2` (`concurrency`) | yes | no |
| GAP-13 | "job failures do not stop unrelated jobs, while shared authority or repository-safety failures pause affected jobs" | PARTIAL | Jobs hold separate locks and a job counts toward capacity unless its stage is terminal or waiting (`running` looks at the stage only), so a job paused by design keeps its slot unless the design moves it to a waiting stage; a failed action blocks its run; no code read separates job-local failures from shared-authority failures to pause other jobs | `factory/bin/job:359-373` (`running`) and `factory/bin/_validation_state.py:335-344` (`finish`) | yes | no |
| GAP-14 | "State revision/CAS alone is not an external-effect fence" | PARTIAL | No revision compare-and-set was found in the files read; an effect is ordered behind a durable reservation under a same-host lock, which is not an external fence: ABSENT(term="compare-and-swap", scope=factory/bin) | `factory/bin/_nominated_runner.py:321-336` (`reserve_launch`) | yes | yes |
| GAP-15 | "Timeout, lease age, or heartbeat loss does not authorize takeover" | MET | No lease, heartbeat or takeover path exists, and an expired poll deadline ends BLOCKED rather than transferring authority; this is met by absence of a takeover path and Phase 8 must keep it so: ABSENT(term="heartbeat", scope=factory/bin) ABSENT(term="takeover", scope=factory/bin) | `factory/bin/_nominated_runner.py:801-806` (`blocker`) | yes | no |
| GAP-16 | "ambiguous effects are not blindly replayed" | MET | A recorded create, an interrupted action, a reserved launch and an interrupted merge are all refused or reconciled by read-back instead of replayed (local, single host) | `factory/bin/_validation_state.py:255-265` (`require_first_creation`) and `factory/bin/_nominated_runner.py:889-986` (`_reconcile_interrupted_merge`) | yes | no |
| GAP-17 | "Recovery remains BLOCKED until the previous dispatch path is fenced, delayed effects cannot land after transfer, and in-flight effects are reconciled" | PARTIAL | Local recovery confirms or closes the exact consumed intent while holding the run lock; there is no transfer and no fencing of a previous dispatch path: ABSENT(term="fencing", scope=factory/bin) | `factory/bin/_nominated_runner.py:695-700` (`locked_run`) | yes | yes |
| GAP-18 | "Publication attempts have unique identities" | PARTIAL | Each controller action has a random id, each create attempt a random attempt id in a never-unlinked marker, and each launch claim is named by run and action id; the push and pull-request publication paths were not read and are not claimed | `factory/bin/_validation_state.py:268-289` (`propose`) and `factory/bin/_nominated_grant.py:600-628` (`reserve_create_attempt`) and `factory/bin/_nominated_runner.py:310-318` (`_launch_claim`) | yes | no |
| GAP-19 | "late writes are quarantined" | ABSENT | Nothing separates or isolates a write that lands after authority moved; the nearest code never removes a spent marker: ABSENT(term="quarantine", scope=factory/bin) | `factory/bin/_nominated_grant.py:569-598` (`_write_exclusive_durable`) | yes | yes |
| GAP-20 | "state genesis is explicit and never silently recreated after divergence or loss" | PARTIAL | A missing or invalid run record raises rather than being recreated, and `new_run` builds a run with a fresh random id and no genesis record; divergence is not modeled: ABSENT(term="genesis", scope=factory/bin) ABSENT(term="diverg", scope=factory/bin) | `factory/bin/_validation_state.py:413-426` (`_read_run`) and `factory/bin/_validation_state.py:228-252` (`new_run`) | yes | no |
| GAP-21 | "Durable nominations use bounded, wake-up-only reconciliation; wake-up never grants controller authority" | ABSENT | There are no durable nominations and no wake-up; the nearest code is the label-driven queue listing run on demand: ABSENT(term="wake", scope=factory/bin) | `factory/bin/job:1101-1157` (`cmd_queue`) | yes | no |
| GAP-22 | "bounded retries" | PARTIAL | The ordinary check poll and the launch reservation are bounded and not retried; there is no general retry budget for nomination or effect attempts | `factory/bin/_nominated_runner.py:810-840` (`_ordinary_check`) and `factory/bin/_nominated_runner.py:321-336` (`reserve_launch`) | yes | no |
| GAP-23 | "An authorized maintainer can explicitly request an eligible issue or nominate it for queued processing" | PARTIAL | A maintainer acceptance can be admitted through the controller; no request path such as a comment exists, and maintainer authority is operator-asserted: ABSENT(term="issue_comment", scope=factory/bin) | `factory/bin/_intake_admission.py:26-38` (`accepted_intake`) and `factory/bin/job:947-948` (`cmd_create`) | yes | no |
| GAP-24 | "Re-check eligibility before each protected effect" (effects inside a launched role subprocess) | PARTIAL | The executor calls `check_launch_boundary` before and after the model launch and the role subprocess alone receives the bound credential (a comment in `_perform`), so effects the subprocess performs between those two checks are not intercepted by a controller-side check; I read only the cited lines of `_nominated_executor.py` and did not read the subprocess's own behavior | `factory/bin/_nominated_executor.py:103-106` (`_perform`) and `factory/bin/_nominated_executor.py:157-172` (`check_launch_boundary`) | yes | no |
## Extension Points

The v0.3 design extends these existing modules. Each is cited at its definition; extending a module is a design intent, not a statement that anything is implemented.

- Maintainer-intake admission: `factory/bin/_intake_admission.py:26-38` (`accepted_intake`) is where acceptance shape is validated and is the natural place for provenance fields.
- Admission identity: `factory/bin/_intake_admission.py:45-50` (`identity`) is the bound record a durable nomination key would extend.
- Intent and publication: `factory/bin/_intake_admission.py:121-144` (`publish`) and `factory/bin/_intake_admission.py:147-172` (`recover`) are the durable local publication and recovery pair.
- Slot holds: `factory/bin/_intake_admission.py:396-415` (`holds`) and `factory/bin/job:383-392` (`require_slot`) are where held admissions count against the cap.
- Controller binding: `factory/bin/_intake_admission.py:347-364` (`controller_operation`) binds a supported effect to the active controller action.
- Nominated runner admission handling: `factory/bin/_nominated_runner.py:676-688` (`_intake_create_action`), `factory/bin/_nominated_runner.py:691-731` (`recover_admission`) and `factory/bin/_nominated_runner.py:734-771` (`cancel_admission`).
- Launch boundary: `factory/bin/_nominated_runner.py:349-433` (`check_launch_boundary`) wraps the hook-capable launch (the executor calls it before and after the launch) and is the existing re-check that a per-effect eligibility checkpoint would extend, but it is not itself a check before each remote effect (see GAP-06 and GAP-24); `factory/bin/_nominated_runner.py:321-336` (`reserve_launch`) is the existing single-use reservation.
- Grant and validation state: `factory/bin/_nominated_grant.py:223-357` (`load_scope`), `factory/bin/_nominated_grant.py:600-628` (`reserve_create_attempt`) and `factory/bin/_validation_state.py:437-462` (`locked_run`) hold the grant checks, the spent create attempt and the run lock.
- Job state machine: `factory/bin/job:947-1045` (`cmd_create`), `factory/bin/job:1073-1080` (`start_intake_effect`), `factory/bin/job:1083-1098` (`cancel_intake`) and `factory/bin/job:1101-1157` (`cmd_queue`).

## Must Not Change

- No blind replay of an ambiguous or consumed action: `factory/bin/_validation_state.py:255-265` (`require_first_creation`), `factory/bin/_validation_state.py:292-297` (`begin`) and `factory/bin/_nominated_runner.py:44-46` (`LaunchAlreadyReserved`).
- The single-job hold and the cap: `factory/bin/_intake_admission.py:396-415` (`holds`) and `factory/bin/job:383-392` (`require_slot`).
- Retired-job pins: `factory/bin/_validation_state.py:119-147` (`require_unretired_record`) and `factory/bin/_validation_state.py:150-167` (`protected_capacity_subjects`).
- The accepted-hooks one-approved-issue limit: `factory/bin/_nominated_grant.py:57-58` (`ACCEPTED_HOOK_ISSUE`) and `factory/bin/_nominated_grant.py:266-274` (`ACCEPTED_HOOKS`).
- Exact-head ordinary verification: the readback authority in `factory/bin/_intake_admission.py:283-322` (`check_action`) is exercised by `tests/test_nominated_integration.py:513` (`test_maintainer_admission_preserves_exact_head_ordinary_verification`).
- Independent-review and approver evidence gates: the functions exist at `factory/bin/job:671-711` (`check_nominated_review_evidence`) and `factory/bin/job:712-727` (`check_nominated_approver_evidence`); their behavior was not inspected in this plan and the design must treat them as unchanged.
- v0.1 and v0.2 routing stays unchanged: the label-driven queue at `factory/bin/job:1101-1157` (`cmd_queue`) and the label check at `factory/bin/job:935-944` (`creation_issue`) are not to be altered by the v0.3 design.
- The offline suite is the regression: the figure of 661 is the test runner's own count, not a static count of test-definition lines. It is recorded in `.planning/phases/06-optional-controlled-live-proof/06-VERIFICATION.md` and `06-03-LIVE-REPORT-R4.md` (both state 661 offline tests passing), the repository CI workflow `.github/workflows/offline-tests.yml` runs the suite, and the maintainer reported a CI rerun on master that printed "Ran 661 tests". Phase 7 did not re-measure it; Phase 8 must record the runner's own summary line.

## Proposed Precautions (proposals, not blockers)

These are proposals only. Each one does not block Phase 8 acceptance by itself, and the decision record (plan 07-02), not this inventory, decides them. Nothing here selects a second-host mechanism.

| ID | Proposal | Motivating GAP | Status |
|----|----------|----------------|--------|
| PROP-01 | Key deduplication on the repository, the issue and a request or event reference, held in a durable nomination record, instead of only the local issue number | GAP-01 | PROPOSAL |
| PROP-02 | Record the requesting actor and the exact request reference in the admission identity | GAP-02 | PROPOSAL |
| PROP-03 | Bind the nomination to the exact request revision so an edit is detectable as a changed request, not only a changed issue body | GAP-03 | PROPOSAL |
| PROP-04 | Look up the nominator's permission through a fakeable reader and fail closed when it is unavailable | GAP-05 | PROPOSAL |
| PROP-05 | Add the permission re-check at the existing launch boundary and at one checkpoint immediately before each other remote effect (the push and the pull-request creation separately, and the merge), sharing one checkpoint function rather than creating divergent ones | GAP-06 | PROPOSAL |
| PROP-06 | Define a controller ownership record and test competing-controller deferral with a fake second controller on one host; real cross-host exclusivity stays unclaimed | GAP-10 | PROPOSAL |
| PROP-07 | Define quarantine of a late write as an explicit, tested state rather than an implied refusal | GAP-19 | PROPOSAL |
| PROP-08 | Record state genesis explicitly and refuse recreation after loss or divergence | GAP-20 | PROPOSAL |
| PROP-09 | Specify wake-up-only reconciliation as a bounded read that grants no authority, tested with fakes | GAP-21 | PROPOSAL |
