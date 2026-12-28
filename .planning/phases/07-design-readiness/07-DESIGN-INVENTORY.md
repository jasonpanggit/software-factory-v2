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
- No environment dump, git configuration, authentication output or raw session log was produced, and the credentials file was not opened.
- Absence claims were checked with read-only, case-insensitive term searches over `factory/bin` (term-level hit lists only). A short excerpt of `factory/bin/doctor` and of `factory/bin/_nominated_executor.py` was seen only through those term searches, not by reading the whole file; claims about them are limited to the cited lines.
- No model call, GitHub write, Actions run or merge occurred, and the factory runner was not executed.
- This phase grants neither Gate A nor Gate B. Nothing here selects a second-host mechanism or describes a design as implemented.

## Tracer Thread

Thread traced: a second nomination or concurrent request arrives for an issue that already has an active job. Classification vocabulary: exists, operator-manual, gap.

### Step 1: is the target job admitted or held?

- `factory/bin/_intake_admission.py:387-393`: `is_admitted` is true for a job that has an `admission` record or stage accepted or cancelled, or whose id has a live intent record. Classification: exists.
- `factory/bin/_intake_admission.py:375-384`: `_live_intents` refuses when two live intent records name the same job id ("conflicting intake intents hold capacity"). The key is the job id, not the issue number or a request identity. Classification: exists (local, job-id keyed).
- `factory/bin/_intake_admission.py:396-415`: `holds` returns every pending intent and every published-but-cancelled intent as a held slot, and refuses when an admitted job has no intent. Classification: exists.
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
- `factory/bin/job:313`: `STAGE_PREFIX` staging folders are skipped by `all_jobs`, so a staged-only admission is not seen by the `existing` check at job:987. The cap is the guard in that window (next line). Classification: gap (inferred from reading; not exercised by a test I ran).
- `factory/bin/job:998`: `require_slot` is called during creation and refuses when the cap is reached. Classification: exists.
- `factory/bin/job:383-392`: `require_slot` counts running jobs plus pending intent holds against the cap. Classification: exists.
- `factory/bin/job:88`: `CONCURRENCY` is read from the configuration. Classification: exists.
- `factory/config.json:2`: the `concurrency` value is 1 in the checked-in configuration. Classification: exists.

### Thread verdict against INTAKE-01 (duplicate or concurrent deliveries do not create duplicate jobs)

Classification: gap. Within one checkout on one host, a second nomination for an issue that already has a published job is refused at job:987-990, an in-flight admission is held by the intent record, and concurrency is bounded. What the code has no concept of is a delivery, event or nomination identity: the dedup key is the local issue number or job id, nothing persists the request itself, and the guard for a staged-but-unpublished admission when the cap is above one was inferred from reading and not exercised.

### Forward references

| Item | Where it is decided | Note |
|------|---------------------|------|
| Durable nomination storage and deduplication key | DR-01 in `07-DECISIONS.md` (plan 07-02) | This inventory supplies the existing-code facts only. |
| Acceptance-criterion and task identifiers | Plans 07-02 and 07-03 | Not invented here. |

## Existing Behaviors

Populated in Task 2.

## Operator-Manual Only

Populated in Task 2.

## Real Gaps vs INTAKE-01 and HOST-02 Text

Populated in Task 2.

## Extension Points

Populated in Task 2.

## Must Not Change

Populated in Task 2.

## Proposed Precautions (proposals, not blockers)

Populated in Task 2.
