# Phase 11: Single-Host Controller Safety and Operator Exits - Research

**Researched:** 2026-12-30, at `2f1b147`
**Domain:** Python standard-library controller locking, crash recovery and operator actions in `factory/bin/`
**Confidence:** HIGH for code facts and measured test impact; MEDIUM for the recommended design (not prototyped)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

The maintainer's answers in forms on 2026-12-30. They are receipts, not proof of identity, and they are not Gate A.

#### The controller
- **D-01:** A controller is one orchestrator session holding a lasting claim in the account safety state. The
  session passes a token with every command. Elapsed time never releases or transfers the claim. Each command also
  runs under an exclusive per-command lock. — **Reversibility:** costly — the token becomes part of every
  state-changing command, the factory skill and test setup.
- **D-02:** A held claim is taken over only by a logged action the maintainer approves, stating that the old
  session is stopped. Nothing can check that statement. Takeover stays refused while another factory command holds
  the per-command lock.
- **D-03:** A session releases its claim by itself on a clean finish: no job holds a slot and nothing is
  unconfirmed. A crashed or closed session leaves the claim held, so the next one needs D-02.
- **D-04:** The claim records its checkout, and keeps it after a release. A session in another checkout cannot
  claim while that checkout has unfinished or unconfirmed jobs, including jobs waiting on a person. If the checkout
  is gone, the maintainer approves a logged override. Reason: job records live inside each checkout.

#### Enforcement and target
- **D-05:** Every state-changing `job` command refuses a non-holder, and the factory skill requires that check
  before spawning any agent. **Limit:** in an ordinary run the agent spawn itself is not enforced by code, so
  "defers without launching a model" is shown by code only for factory commands and `dispatch`, and by instruction
  for ordinary agent spawns. This must be stated wherever HOST-03 is claimed. The claim must not sit behind
  `git_guard_active()`.
- **D-06:** One target repository per account. Ordinary and nominated runs in any other repository are refused.
  Switching target is an approved state reset, which refuses older `/factory run` comments. Jobs from the retired
  state can only be abandoned (Phase 10 D-05).

#### Interrupted ordinary runs
- **D-07:** A shared or repository-safety pause stops every job, marked or not (follows from HOST-04).
- **D-08:** `job` records each of its own GitHub writes before sending it and confirms it by read-back after an
  interruption. It never just repeats one (follows from HOST-05).
- **D-09:** After an approved takeover, a job whose builder was running continues only if `build.md` says
  `STATUS: READY` and the remote branch and pull request match the local head. Otherwise it stays UNKNOWN and the
  way out is abandon. Other agents are meant to write only local files and may run again. **Limit:** their execute
  tools are not a sandbox.

#### Existing tests
- **D-10:** Existing tests may gain setup-only steps that create safety state in a temporary HOME and take a
  session claim with its token. No assertion changes. A HOME that never had state must refuse ordinary runs.
- **D-11:** `test_retry_budget_is_unwired` in `tests/test_retry_budget.py` may be narrowed to allow exactly one
  consumer of `_retry_budget`, so a retry limit on confirmed pre-dispatch failures survives restart.
- **D-12:** No edit is needed to `test_checkpoint_inactive_for_legacy_job` (ordinary-run checks go in the `job`
  commands, not in the effect checkpoint) or to the takeover tests in `tests/test_recovery_gate.py`.
- No other existing test change is approved. The exact edits for D-10 and D-11 are shown at plan review, and
  nothing changes before Gate A.

#### Operator exits
- **D-13:** Abandon frees the job's slot and its hold on the issue and retires its job and branch identities. It is
  refused while anything from that job still runs locally. It writes nothing to GitHub and reports the pull
  request, branch and labels left behind.
- **D-14:** After an ordinary job is abandoned, `job queue` shows the issue as skipped. A new job starts only after
  the maintainer approves it for that issue.
- **D-15:** An abandoned job no longer blocks clearing a pause. The clear is allowed once every other job the pause
  names is confirmed. The abandoned job's effect stays recorded as UNKNOWN and could still land late (P-03).

#### Carried forward, not re-asked
- Concurrency is bounded and defaults to one (`factory/config.json`).
- Nothing takes over automatically or because time passed (Phase 4 D-07, DR-11).
- Takeover may be enabled only through `RecoveryGate.take_over_or_release`; O-05 closed for that entry only.
- Effects inside an agent role are checked before and after the launch and otherwise stay UNKNOWN (P-04).
- Operator actions are approved in a form and run for the maintainer with a logged approval file, as for state
  reset. The maintainer does not want to run commands.
- A clear covers the barrier too: pending report files and a mode 0 claim directory (`10-02-SUMMARY.md`).
- A clear never repairs or recreates safety state. Lost or unreadable state is recovered only by the approved reset
  (HOST-06, Phase 10 D-05).

### the agent's Discretion
- File, record and command names; how the token is passed; how the flock-based Phase 8 claim serves a session made
  of short-lived commands.
- The retry and recovery-attempt limit numbers.

### Deferred Ideas (OUT OF SCOPE)
- Several target repositories per account.
- Launching every role through `factory/bin/dispatch` so code enforces ordinary agent launches.
- Closing the pull request and removing labels as part of abandon.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description (REQUIREMENTS.md) | Research support |
|----|-------------|------------------|
| HOST-03 | One controller per target per machine and account, every run; a second one defers without launching a model or changing job, PR, check or merge state | Q1, Q2 |
| HOST-04 | Bounded concurrency (default one); job-local failure does not stop others; shared or repository-safety failure pauses all affected | Q4, Q6, OQ-5 |
| HOST-05 | Nothing takes over until the previous process is ruled out, never by time; no blind replay; late results quarantined; retry limit survives restart | Q1, Q3, Q5, **C1, C4** |
| OPER-01 | Logged clear of a pause, including several jobs, once their effects are confirmed | Q4 |
| OPER-02 | Logged abandon; issue can be nominated again under new identities (shown in Phase 12) | Q4 |
| (HOST-06) | Mapped to Phase 10, but not accepted until every acting command stops here | Q2 |
</phase_requirements>

## Summary

The Phase 8 claim can serve a session made of short commands with a small addition. Keep the durable record
(`claim.json`) as the lasting claim, use `claim.lock` as the per-command lock, store a digest of the session token
as `controller_id`, and add a "resume this session for one command" path that does **not** advance the epoch.
`acquire` must stay for session start and takeover only, because each call advances the epoch and the attempt
registry treats earlier epochs as a previous controller.

Enforcement must sit at the **command boundaries** (`job` `main()`, `gate`, `dispatch`, the nominated runner), not
inside `job` functions. Existing tests call those functions in-process with no state, pin the exact job-record keys,
and execute AST-extracted copies of 15 functions in restricted namespaces.

**D-10 and D-11 are not enough.** Two existing assertions contradict the locked decisions, and both were measured or
read directly: (1) any live caller of `take_over_or_release` fails
`test_takeover_has_no_caller_on_the_live_path`; (2) `test_a_run_without_a_nomination_needs_no_state` requires a
runner run to work with no safety state. Separately, the existing retry-budget API cannot serve any job that runs
today. These need maintainer decisions before planning.

**Primary recommendation:** get decisions on OQ-1 to OQ-3, then plan three plans: unwired primitives, unwired
ordinary-job recovery and exits, then one plan that connects everything with the test setup edits.

## Architectural Responsibility Map

All tiers are local; "API / Backend" means the factory CLI commands.

| Capability | Primary tier | Secondary | Rationale |
|------------|--------------|-----------|-----------|
| Session claim, command lock, shared pause, barrier | Safety state under HOME | `_controller_claim.py` | Must be shared by every checkout |
| Refusing a non-holder | Command boundary (`job`, `gate`, `dispatch`, runner) | factory skill | Only place existing tests tolerate |
| Write intent and read-back (D-08) | `job` (job record) | GitHub reads | `job` is the only writer of `job.json` |
| Abandon, reconcile, queue status | `job` | safety-state event log | Phase 8 modules may not define `abandon` |
| Ordinary agent spawn gate | factory skill (instruction only) | `job` check command | D-05 limit |
| Abandoned stage display | `dashboard.html`, `_dashboard_proof.py` | — | Unknown stages are reported as problems |

## Project Constraints (from copilot-instructions.md)

- Python 3.10+ standard library, Bash, one static HTML page; no third-party packages.
- Fail closed: `Refused` and `require`; check every `git`/`gh` return code; never print raw subprocess errors that
  may contain credentials; tests use temporary repos and fake `gh`/`copilot`, no network or model calls.
- A new module imported by the runner must be considered for the grant's pinned files.
- Existing test files are evidence: do not edit or weaken them to make a change pass.
- Implementation needs Gate A after plan review; change files through a GSD command; `job.json` is written only by
  `factory/bin/job`. `.planning` records add dated corrections and distinguish executed from verified.
- Never dump environment, git configuration, auth output or session logs.
- Full suite: `PYTHONPATH=tests python3 -B -m unittest discover -s tests -q` (timeout at least 900 s).

## Standard Stack

No new libraries. `fcntl.flock`, `secrets`, `hashlib`, `hmac.compare_digest`, `os` descriptor calls, and the
existing helpers `open_directory`, `read_regular`, `write_private`, `locked_run` in `_validation_state.py`.

| Instead of | Could use | Why not |
|------------|-----------|---------|
| flock per command | a long-lived controller daemon | Not requested; adds a process to supervise |
| token in environment | token file in the checkout | Two sessions in one checkout would share it (D-01) |
| token in environment | `--session` argument | Changes argv that tests and the runner build exactly |

## Package Legitimacy Audit

Not applicable: this phase installs no package.

## Findings by Research Question

Line numbers are `factory/bin/...` unless stated. "Verified" means I read the file this session.

### Q1. Serving a lasting session claim from one-process commands

**Verified facts**
- `acquire` takes `claim.lock` non-blocking and writes `epoch + 1` every time; an earlier epoch needs an
  `authorizer` that returns exactly `True` (`_controller_claim.py:265-325`).
- The held claim is module state `_HELD`, one slot per process; `acquire` releases any previous one (`:313-324`).
- `require_held` checks pid, record, lock inode, and that the registered descriptor still owns the lock, using the
  file offset as an ownership marker (`:316-318`, `:328-370`, `:373-414`).
- `CONTROLLER_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")` (`:72`): a 64-hex SHA-256 digest fits.
- `RECORD_KEYS = frozenset({"version", "repository_id", "repository", "controller_id", "epoch", "acquired_at"})`
  (`:73`); only `genesis_id` is also allowed. There is no checkout or released field.
- The registry binds identities to the claim epoch (`_effect_fence.py:412-418`); takeover spends every earlier
  epoch in a loop (`_recovery_gate.py:347-372`).
- Phase 8 modules may not read the environment (`tests/nomination_fixtures.py:148-158`, run by
  `tests/test_nomination_imports.py`).

**Reuse**

| Piece | Fit |
|-------|-----|
| `initialize` | Use once, from an explicit logged command. It recreates a deleted record, so guard it (Pitfall 1) |
| `acquire` + `authorizer` | Session start after a release (authorizer checks released flag and D-04). Not per command |
| `claim.lock` | The per-command lock. `acquire` during takeover then reports `contended` while a command runs (D-02) |
| `require_held`, `claim_binding` | Keep for nomination-bound code; `_HELD` must be registered without a new epoch |
| `shared_pause_state` (`:528`) | Reuse for D-07. Works without holding the claim |
| `report_failure` (`:592`) | Shared scope only, with an adapter listing ordinary jobs. **Job-local scope must not be used for ordinary jobs**: an unmarked job cannot be read back as paused, so it writes a global barrier |
| `clear_shared_pause` (`:551`) | Its `may_clear` callback suits OPER-01, but it never removes pending files or restores mode 0: add `clear_barrier` |
| barrier (`:470`) | Reuse unchanged |

**Does not fit:** `acquire` per command (epoch churn would make every earlier identity "previous epoch" and grow the
takeover loop); single-slot `_HELD` (a second claim on another root drops the first, which would break the offline
fixtures that claim a fixture root); a new `flock` on `claim.lock` from a child while the parent holds it.

**Recommended token transport** (design, MEDIUM)
1. `job controller-claim` prints a random token once; the record stores only `sha256(token)` as `controller_id`.
2. The session prefixes every command: `FACTORY_CONTROLLER=<token> factory/bin/job ...`. Separate shell calls do
   not keep exported variables, so the skill must repeat the prefix. Two sessions have different tokens; the second
   one is refused while the record is held. The token is never put in an agent prompt.
3. An in-process **adopted session**, a module global in `_controller_claim` (not a `ContextVar`), holding the
   state root, token digest and, during a command, the lock descriptor. Command boundaries fill it from the
   environment; tests fill it in `setUp` through the same call.
4. Subprocess children get the token and the lock descriptor number by environment plus `pass_fds`. A child adopts
   the inherited descriptor **without `lseek`** (Pitfall 2).
5. Strip both variables before launching a role or a model probe.

**Why item 3 is needed (verified):** tests clear `os.environ` inside the test body before calling `dispatch`'s
`main()` (`tests/test_nominated_runner.py:757`, `:1566`), one builds the child environment from
`{"GH_TOKEN": ...}` only (`:870`), and it calls `dispatch` in a fresh `contextvars.Context()` (`:856`). An
environment-only token cannot reach them with setup-only edits, and with `HOME` removed `Path.home()` falls back to
the account's real home. In-process calls to `job` functions need no token at all if enforcement is at `main()`.
Subprocess CLI tests inherit the variable set in `setUp`, except those that build `env=` from scratch
(`tests/test_nomination_run.py:198-204`), whose `setUp` must add it.

### Q2. Commands and paths that change state or launch a model

| Command / path | Changes | Claim | Command lock |
|----------------|---------|-------|--------------|
| `job queue` | merged advance, label, worktree and branch removal (`job:1335-1391`) | yes | yes |
| `job create`, `create --nominated`, `retry` | creates a job (`job:1110`, `:1928`) | yes | yes |
| `job advance` | GitHub writes, worktree (`job:767-947`) | yes | yes |
| `job merge` | push, ready, merge, delete (`job:1394-1435`) | yes | yes; runs `gate` inside it (`:1419`) |
| `job publish`, `merge-nominated` | push, PR create, ready, merge (`job:1687`, `:1773`) | yes | yes |
| `job feedback`, `reject` | writes plus advance (`job:1968-1991`) | yes | yes |
| `job candidate`, `runner-check`, `inject-sandbox-failure`, `park-check`, `record-verified-merge`, `agents`, `sync` | local commit, checks, job record | yes | yes |
| `job runner-inputs` | read only | no | **no**: the runner calls it while holding the lock (`_nominated_validation.py:308`, `:497`) |
| `job summary` | read only | no | no |
| `job state-setup [--reset]` | safety state | own approval | refuse a reset while `claim.lock` is held |
| `gate` | runs `checks.sh`, writes `round-N/*.md` (`gate:74-116`) | yes | yes; nested under `job merge` and the runner |
| `dispatch` (launch) | ACP probe `:298`, role `:277`/`:346`, usage files | yes, **before the probe** | yes, for the whole launch |
| `dispatch --print` | read only | no | no |
| `route` | only through `job sync` and `job agents` (`route:44`, `:56`) | children check | none of its own |
| `nominate` | GitHub GETs; rewrites a draft grant | no (check target, D-06) | no |
| `doctor` | read only | no | no |
| `model-settings` | writes `factory/config.json` | no (list it for SAFE-01) | no |
| Runner `resume`, `drive` (`_nominated_runner.py:776`, `:1141`) | every action, including the preflight model probe | yes, except `verify-*` | yes, per action |
| Runner `recover-admission`, `cancel-admission` (`:824`, `:867`) | job records in-process via `with_job_intake` (`_nominated_executor.py:80-93`) | yes | yes |
| Runner `init`, `view`, `prepare` | run record and report only | no (**inferred**, not traced fully) | no |
| `_proof_cli.publish` via `tests/live_validation.py` | real push, PR, merge; not job based | **OQ-9** | — |
| Orchestrator `gh issue comment` / `create` (`SKILL.md` ~376-388), builder `git push` / `gh pr create` | GitHub | instruction only | — |

**Deadlock and re-entry points** (a non-blocking lock would refuse, not hang):
- `job merge` → `gate` (`job:1419`): without the inherited descriptor the gate is refused and `cmd_merge` treats it
  as a gate failure and moves the job to `needs-human`.
- Runner → `job`/`dispatch`/`gate`/`route`: `command()` passes only the run lock descriptor
  (`_nominated_executor.py:27-42`); `execute_command` passes none (`_nominated_validation.py:407-413`), and it
  carries `record-verified-merge` (`_nominated_runner.py:1018`).
- `route` → `job`: must forward the controller descriptor (`route:40-56`).
- Runner → `job` functions in the same process, and runner → in-process `dispatch` in tests: reuse the held
  descriptor; do not lock again.

**`verify-*` must be exempt (verified):** `test_work_already_done_is_still_recorded_without_state`
(`tests/test_safety_state.py:727`) removes the state record after a confirmed merge and requires `verify-ordinary`
to complete. It changes only the run record. Do not reuse `NOMINATION_READ_ONLY` as the exemption: it also contains
`advance-gate`, `remote-check` and `advance-approve`, which run `job advance`.

**Ordering in the runner:** check after `require_nomination` and raise `PreDispatchRefused` using
`require_state`'s own message, so existing expected texts and "refused" outcomes survive
(`tests/test_safety_state.py` `assert_next_effect_refused`, `test_admission_itself_refuses_lost_state`).

**HOST-06:** every check calls `require_state` first (`_safety_state.py`); a lost record, genesis or ledger then
stops the command. Require the token before reading anything under HOME.

**Where the code can live (verified constraint):** only `job` and `_nominated_runner` may import Phase 8 modules
among scanned files, and ROADMAP rejects moving code to an unscanned file to get round a test. So put the logic in
`_controller_claim.py`; `job` imports it directly; `gate` and `dispatch` call a thin wrapper in
`_nominated_runner.py` (which `dispatch` already imports lazily, `dispatch:49`). No new module is then needed.

### Q3. GitHub and git remote writes made by `job`

| Write | Site (`job`) | Order vs save | Read-back that confirms |
|-------|--------------|---------------|-------------------------|
| remove `needs-human` label (merged) | `:779` | before | issue labels |
| reject: comment, label edit, `pr close`, `push --delete` | `:786-791` | all before | comment by hidden id; labels; PR state; `ls-remote` empty |
| intake comment; add/remove labels | `:802-806` | before | comment; labels |
| `needs-info` label removal | `:819` | before, after local file rename | labels |
| feedback: remove `needs-human` | `:927` | before, after `next_round` | labels |
| escalate: `pr ready`, comment, add label | `:935-940` | before | `isDraft=false`; comment; labels |
| `cmd_queue` merged → advance | `:1350` | before | as above |
| `cmd_merge`: `save(merging)` `:1401`; push `:1424`; ready `:1426`; merge `:1428`; delete `:1433`; save `:1434` | no intent except the stage | `ls-remote` head; `isDraft`; `state`,`headRefOid`,`baseRefName`; `ls-remote` empty |
| `cmd_publish`: intent, push `:1745`; intent, create `:1757`; confirm `:1769` | **intent first** | `ls-remote`; `pr list` head/base |
| `cmd_merge_nominated`: intent `:1818`, ready `:1824`; intent `:1834`, merge `:1835`; confirm `:1848` | **intent first** | `pr view` |

`git fetch` (`:808`, `:836`, `:1414`) and `worktree`/`branch -D` are local or reads.

**Nominated intent record (verified, `job:365-386`):** `candidate.publication` is one of `"not-started"`,
`"confirmed"`, `"push-started"`, `"pr-started"`; `candidate.merge` is `None`, `"confirmed"`, `"ready-started"`,
`"started"`. `require_confirmed_outcome` blocks further work while one is pending. Read-back recovery exists only
for merge (`record-verified-merge`, `job:1858`, driven by `_nominated_runner.py` `_reconcile_interrupted_merge`).

**Reuse:** reuse the pattern (`save_intent` → write → confirm → `save_confirmation`, `job:318-327`) and
`unconfirmed_operation`; do not overload `candidate`, which ordinary jobs do not have. `_push_recovery.py`,
`_draft_recovery.py`, `_ready_recovery.py`, `_merge_recovery.py` are synthetic run-state tracers, not reusable here.

**Recommended (design):** one field, for example `job["writes"]`, a list of
`{kind, target, digest, state: "intended"|"sent"|"not-sent"|"confirmed"}`, saved durably before each call and
removed when the whole transition is confirmed (so successful jobs keep the legacy key set). Read back only when an
entry is found pending, so the happy path adds no `gh` calls. Comments carry a write id on a second line so
`body.startswith(MARKER)` still works. A read-back that shows "absent" stays UNKNOWN: it is one observation
(P-03, DR-07); the way out is abandon.

### Q4. Smallest design for ordinary jobs (D-07, D-09, D-13, D-14, D-15, HOST-05, O-22)

| Item | Design |
|------|--------|
| D-07 pause | In the command check: `shared_pause_state(state_root) is not None` refuses every state-changing command except reconcile, clear, abandon and release. `may_progress` returns `True` for unmarked jobs (`_controller_claim.py:689-702`), so it cannot be used |
| OPER-01 clear | `job clear-pause <approval>`: restore the claim directory mode only if it is our own real directory; under `shared-pause.lock` require every job named by the record **and** every unfinished job in the claiming checkout to be confirmed or abandoned; then remove the pending files seen and the record; log an event. A named job that cannot be found refuses. Never touches `claim.json` or genesis. `RecoveryGate._clearable` stays as is |
| Job stages | New terminal stage `abandoned`, set only by `job abandon`, never in `TRANSITIONS`. Change together: `TERMINAL` (`job:88`, `{"merged", "rejected", "cancelled"}`); `TERMINAL_STAGES` (`_nomination_store.py:47`, `("merged", "rejected", "cancelled")`, equality pinned by `tests/test_nomination_store.py:513`); the `settle_nomination` stage set (`job:291`); `_dashboard_proof.py:31-32`; `dashboard.html:299,442` |
| D-13 abandon | Needs the command lock, the job lock and an approval saying agents and dev servers are stopped. Use `resolve`, not `resolve_for_effect` (which refuses admitted jobs without a live controller action, `job:439-465`). Keep pending writes as UNKNOWN. Keep the worktree and report it with PR, branch and labels. No GitHub writes |
| Retired identities | The job folder keeps its number in one checkout. Also record job id, number, branch and issue in safety state, so another checkout, or a deleted folder, cannot reuse them (`next_job_id`, `job:959`, sees only local folders and code pins) |
| D-14 queue | Add an `abandoned` → `skip` branch in `cmd_queue` (`job:1360-1374`); unknown stages fall into `resume`. A queue row with a pending write must show as `hold` and must not be advanced, or one UNKNOWN job makes the whole queue fail |
| D-14 new job | `job allow-new <job> <approval>` marks the abandoned job; `cmd_create` (`job:1161-1168`) then ignores it. `resolve` must also prefer the live job over abandoned ones (`job:423-436`) |
| D-09 | At takeover, flag unfinished jobs in `build`. `advance` from `build` then requires `STATUS: READY`, clean tree, `ls-remote` head = local `HEAD` = PR `headRefOid` with the PR open. Jobs in `merging` go through write read-back |
| HOST-05 | Old token dies at takeover (late commands refused); abandoned stage refuses every transition; retries per Q5 |
| Intake intent holds | None for ordinary jobs. **For admitted jobs**, `_lifecycle` must accept `abandoned` (`_intake_admission.py:175-205`); otherwise `holds` (`:396-416`) raises and no job anywhere can be created |
| Replay ledger | No change. Entries are permanent (`_nominated_ledger.py:16-43`); abandon frees no comment |
| O-22 | Covered by the lifecycle change above; a marked admitted job then starts retention through the existing `settle_nomination` path |
| D-03, D-04 | `job controller-release` (run by the skill at finish) refuses if `running()` is non-empty or any write is pending. Claim by another checkout scans the recorded checkout's job records read-only |

**HOST-04:** bounded concurrency already exists (`job:414-421`, `factory/config.json:2`). Nothing in production
calls `report_failure`, so which ordinary events are "shared" is undefined (OQ-5).

### Q5. The single consumer of `_retry_budget`

**Verified**
- API: `classify(error)` is retry-eligible only for `PreDispatchRefused` (`_retry_budget.py:58-61`);
  `RetryBudget(state_root, authority, registry, *, retry_limit)` with `used(job, effect)` (`:119`) and
  `take(job, effect, error)` (`:131-185`); counts in `<state root>/retry/b-<job>.json` with a witness.
- `_names` refuses a job without the `"nomination"` key (`:82-89`). `take` needs an authority ledger, the claim in
  `_HELD`, and `registry.issue`, which needs a configured store record bound to the job.
- The live path sets no marker: the runner calls `cmd_create` without `nomination=`
  (`_nominated_executor.py:214-217`). `PreDispatchRefused` is raised only on nominated paths.

**Inference:** wiring the class as it is gives a consumer that no running job can reach. HOST-05 would not be met.

**Recommendation:** add a small ordinary entry to `_retry_budget.py` (job id and write name, same file, witness and
limit, no authority or registry) and make `job` the one consumer. Limit 2 retries (the fixture value). A "confirmed
pre-dispatch failure" for ordinary writes is only one where the program knows the request never left: the process
could not be started, or a local guard refused before the call. A non-zero `gh`/`git` exit, a timeout or an
interruption after the call started is UNKNOWN and is never retried.

**D-11 edit** (`tests/test_retry_budget.py:208-228`): assert that the only file other than `_retry_budget.py` with
a reference is `job`. The docstrings saying "UNWIRED" in the test and module become false and need updating.

### Q6. Modules to connect, pinning (O-11), O-16, O-13

**Connect:** `_controller_claim` (claim, pause, barrier), `_recovery_gate` (only `take_over_or_release`),
`_retry_budget` (ordinary entry). Importing these also loads `_nomination_authority`, `_nomination_store`,
`_effect_fence`, `_effect_checkpoint` and `_nomination_provenance`. `_nomination_queue` is not needed, and durable
intake is not connected.

**Takeover facts (verified):** `take_over` needs a run path that `locked_run` can read as a run record
(`_validation_state.py:430-470`), and every job passed must carry `"nomination"` (`_recovery_gate.py:157-163`).
`RecoveryGate` requires a `NominationAuthority` instance (`:145-155`). So for ordinary takeover: keep a minimal
controller run record that each command also locks with `locked_run`, and pass `jobs=[]`. The authority only needs
an object with `.directory` (`_nomination_authority.py:178-183`).

**Pinning today (verified):** a grant stores digests of `factory_files`, `controller_files`, the entry point and the
dashboard (`_nominated_validation.py:195-270`); `check_dispatch_parity` compares controller files
(`:139-161`); `with_job_intake` re-checks `job`. Lists: `CONTROLLER_FILES` (`:59-64`), nomination-only additions
(`:65-72`). `_controller_claim.py` is in none. Ordinary factory runs have no grant and no pin at all.

**Constraint:** `test_runs_without_nomination_read_no_comment` (`tests/test_nomination_run.py:1394-1427`) lists both
pin sets exactly. Adding any module to the sets for runs without a nomination fails it.

**Recommended meaning of "pinned" for Phase 11:** `controller-claim` records one combined digest of the enforcing
files in the claim record; every command recomputes it and refuses on a change (release and claim again to accept
new code). This covers ordinary runs and runs without a nomination. Also add `_controller_claim.py` and the modules
it imports to the nomination-only lists. The claim record is capped at 4096 bytes (`_controller_claim.py`
`MAX_BYTES`), so store one digest, not one per file. SAFE-02 remains Phase 12.

**O-16:** any store built must get `claim_target` and `genesis_check`; any `AttemptRegistry` must get
`claim_binding=store.verify_claim_binding` and `genesis_id`. **Inference:** with ordinary jobs only, nothing issues
identities, so O-16 is satisfied by construction rather than exercised. The 10-02 handoff also asks for a store
header; building a store needs production `Limits` values that do not exist (OQ-10).

**O-13:** the launch checkpoint is reached only when `git_guard_active()` (`dispatch:43-52`). It stays a Phase 12
item. The Phase 11 claim check in `dispatch` must be outside that condition (D-05).

### Q7. Existing tests affected, and whether D-10 and D-11 are enough

**Answer: no.** Details follow.

#### Measurement

Copies of the checkout without `.git`, in new `mktemp` directories, each with a new `HOME`; `env -i` with `PATH`
limited to `/usr/bin:/bin` plus a `python3` link and `gh`/`copilot` linked to `false`; `PYTHONPATH=tests`,
`python3 -B`, Python 3.14.7, macOS. A throwaway module refused when the safety-state record was absent. A small
unittest wrapper recorded test ids. All temporary directories were deleted; the checkout was not changed.

| Probe | Where the check sat | Ran | Result |
|-------|--------------------|-----|--------|
| Baseline, unmodified | — | 11 modules, 443 tests | OK |
| A: command boundary | `job main()` (not `summary`, `state-setup`, `runner-inputs`), `gate`, `dispatch` launch | the 8 modules that reached it, 440 tests | 95 failures, 11 errors; **106 distinct tests** |
| B: inside functions | 18 `job` functions, `gate`, `dispatch` | full suite, 942 tests | 39 failures, 163 errors; **168 distinct tests** |
| E: runner entry, log only | `_run_action`, `_perform` | 13 modules, 390 tests | OK; 98 distinct tests reach `_run_action` with no state |
| C: structural | a helper called from `save_durable` and `advance`; one `take_over_or_release` caller | 4 modules | 22 `NameError` failures, and the takeover test fails |

**Disclosure:** seven tests remove `HOME` in the test body. In probes A and B, `Path.home()` then resolved to the
real home, and the probe checked there whether `.software-factory-record.json` exists. Nothing was read from it or
written. This same fallback is a hazard for the implementation (Pitfall 4).

**Not run:** Linux, Python 3.10, any prototype of the setup edits or of the real enforcement.

#### Probe A failures (the recommended placement)

| Test class | Count | Fix |
|------------|-------|-----|
| `test_factory.LocalFactoryTests` | 87 | setup only: all reach `job sync` through `route` |
| `test_nominated_integration.NominatedIntegrationTests` | 7 | setup only |
| `test_nominated_runner.LocalRiskOfflineTests` | 6 | setup only **if** the session can be adopted in-process (Q1) |
| `test_nominated_runner.GitBoundaryOfflineTests` | 1 | same condition |
| `test_disposition_integration_offline.RealCreationProbe` (two `create` CLI tests) | 2 | setup only |
| `test_capacity_safety` `test_main_catches_creation_refusal` | 1 | setup only (its namespace uses the real checkout as `REPO`) |
| `test_nomination_tracer` `test_gap_o01_existing_job_refusal_is_kept` | 1 | setup only |
| **`test_safety_state` `test_a_run_without_a_nomination_needs_no_state`** | 1 | **cannot be fixed by setup** (C2) |

"Setup only" is an **inference** from reading the tests and messages; it was not prototyped.

If the runner itself checks at `_run_action` (needed for the preflight model probe), setup is also needed in
`test_nominated_grant.ScopedPilotTests`, `test_nominated_runner.NominatedRunnerTests`, more of
`LocalRiskOfflineTests` and `NominatedIntegrationTests`, `test_nomination_tracer`, `RealGrantProbe` and
`RunnerStateTests`. The union of A failures and runner-entry tests is **194 distinct tests in 10 classes**.
`NominationRunTests.setUp` borrows the integration `setUp`, then replaces the environment and `HOME`, so it needs
its own claim step.

#### Conflicts that need more than D-10 and D-11

- **C1 — `tests/test_safety_defects.py::TakeoverTests::test_takeover_has_no_caller_on_the_live_path` (`:771-788`).**
  It requires the only reference to `take_over`/`take_over_or_release` in all of `factory/bin` to be
  `{"_recovery_gate.py": [("take_over_or_release", "take_over")]}`. D-02 plus "takeover only through
  `take_over_or_release`" needs a caller. D-12 covers `test_recovery_gate.py` only. **Measured: fails.** It needs
  an assertion change: add exactly the one caller. Do not build the name from strings to avoid the scan.
- **C2 — `tests/test_safety_state.py::RunnerStateTests::test_a_run_without_a_nomination_needs_no_state`
  (`:768-778`).** It deletes all safety state, runs `create` and `route`, and asserts that no factory file appears in
  `HOME`. HOST-03, HOST-06 and D-10 ("a HOME that never had state must refuse ordinary runs") require refusal.
  **Measured: fails at `route`.** It needs an assertion change (expect refusal).
- **C3 (conditional) — `test_runs_without_nomination_read_no_comment`.** Fails only if pins are added to the grant
  lists for runs without a nomination. Avoided by the claim-record digest (Q6).

#### Structural tests that constrain the design

| Test | Constraint |
|------|------------|
| `test_nomination_imports` | Only `job` and `_nominated_runner` import Phase 8 modules; no unranked Phase 8 style name (a new `_effect_*` or `_nomination_*` file needs a test-support edit); no `environ`/`subprocess` in Phase 8 modules |
| `test_disposition_integration_offline` | Executes AST copies of `job`: `save_durable`, `save_intent`, `save_confirmation`, `cmd_publish`, `cmd_create`, `advance`, `cmd_queue`, `main`, `resolve_for_effect`; `gate.gate`; `dispatch.main`; `route.main`. A new module-level name reached there is a `NameError`: use function-local imports, after the existing refusals |
| same, `:654-659` and `:2174` | `main()` must call `cmd_create` with exactly the current arguments; `route` must make exactly the `sync` and `agents` calls |
| `test_capacity_safety` (`:27-75`) | Same for 12 `job` functions |
| `test_controller_claim` `:515`, `test_phase8_scenarios` `:142-146`, `test_nomination_tracer` `:899-902` | In-process legacy `cmd_create` needs no claim and writes exactly the legacy keys: no unconditional claim check or new field in `cmd_create` |
| `test_recovery_gate` `:942-955` | No Phase 8 function named `*abandon*`, `reset_attempt*`, `reset_counter*`, `release_slot*` |
| `test_recovery_gate` `:1112-1150` | No new caller of `check_resume`, `record_resume`, `admit_resume`, `_apply`, `supersede_and_install`, `recover(creation_lock=)`, `_install` |
| `test_state_genesis`, `test_safety_state` `:781-794` | `create_genesis` only in `cmd_state_setup`, which makes no `gh`/`git`/`run` call |
| `test_safety_state` `:118-124` | State directory after setup holds exactly `events` and `genesis`: claim records come from a separate command |
| `test_effect_callsites` | A new function with `gh`/`git`/`run` and a write word (including `"merge"`, `"ready"`) must be registered in `CALL_SITES` (`_effect_checkpoint.py`); stale entries also fail |
| `test_controller_claim` `:376-381` | Static scan of `_controller_claim.py` (no `getenv`, `system`, `Popen`) |
| `test_disposition_marker_fixture` | `TRANSITIONS` stays a literal |

## Architecture Patterns

### System Architecture Diagram

```text
orchestrator session ── FACTORY_CONTROLLER=<token> ──► job | gate | dispatch      runner (grant)
                                                           │                        │
                                                           └──────── command check ─┘
          token present? ──no──► refuse
                 │
          require_state (record, genesis, ledger) ──fail──► refuse (HOST-06)
                 │
          claim.lock non-blocking (or inherited fd) ──held──► refuse "busy"
                 │
          record holder = sha256(token), pins unchanged, target matches ──no──► refuse
                 │
          shared pause / barrier ──set──► only reconcile, clear, abandon, release
                 │
          job transition ── save intent ──► GitHub write ── ok ──► save confirmed
                                               └─ interrupted ──► pending ──► read-back ──► confirmed | UNKNOWN
takeover / clear / abandon / allow-new ◄── maintainer approval file (single use) ──► events/ log
```

### Recommended structure

| File | Phase 11 role |
|------|---------------|
| `_controller_claim.py` | session claim, adopted session, command check, release, `clear_barrier` |
| `_retry_budget.py` | ordinary counting entry |
| `_safety_state.py` | generic single-use approval reader and event writer (from `read_reset_approval`, `use_reset_approval`, `:186-238`) |
| `job` | boundary check, new subcommands, intents, read-back, abandon, queue |
| `_nominated_runner.py` | runner checks; wrapper for `gate` and `dispatch` |

Suggested commands: `controller-init`, `controller-claim`, `controller-check`, `controller-release`,
`controller-takeover <approval>`, `reconcile <job>`, `clear-pause <approval>`, `abandon <job> <approval>`,
`allow-new <job> <approval>`.

### Anti-patterns to avoid
- Calling `acquire` once per command.
- Checking the claim inside `cmd_create`, `advance` or the effect checkpoint.
- Treating a failed `gh` exit as "not sent", or re-sending after an "absent" read-back.
- Using `report_failure(kind="action uncertain")` for an ordinary job.
- Any timeout, age or process-id heuristic that releases or transfers the claim.

## Don't Hand-Roll

| Problem | Use instead | Why |
|---------|-------------|-----|
| Atomic private writes, safe directory open | `write_private`, `read_regular`, `open_directory` | Symlink, mode and fsync handling exist |
| Shared pause merge and barrier | `report_failure` (shared), `clear_shared_pause` | Concurrency and failure cases already handled |
| Nested lock inheritance | the `LOCK_FD` pattern (`_intake_admission._require_action_lock`, from `:253`) | Verifies inode and ownership |
| Single-use approvals | the reset approval pattern | Consumed before use |
| Lost-counter detection | `record_witness` / `witness_present` | A deleted counter must not read as zero |

## Common Pitfalls

1. **`initialize` recreates a lost claim record** (`_controller_claim.py:207-236` refuses only if one exists). A
   re-run after loss would silently release the claim. Write a witness first and refuse when the witness exists and
   the record does not.
2. **Shared file offset.** A child that inherits the lock descriptor and `lseek`s it (as `acquire` does) breaks the
   parent's `require_held` check (`:408`). The child must read the current offset and adopt it.
3. **Saving intent after mutating the job.** `advance` renames files, clears `intake` or calls `next_round` before
   some writes (`job:812-927`). Persist the pre-transition record plus the intent.
4. **Tests reaching the real HOME.** Cleared environments make `Path.home()` the real home. After a real
   `state-setup`, such tests would read live state. Require the token or adopted session before any HOME access.
5. **Token leaking to roles.** The ordinary launch inherits the whole environment (`dispatch:277`).
   `check_environment` already keeps it out of `checks.sh` (`_config.py:109-112`).
6. **Target detection (D-06).** Test origins are local bare paths; some fixtures use non-GitHub issue URLs; the
   capacity tests use the real checkout. `git remote get-url` expands `insteadOf` while
   `git config --get remote.origin.url` does not (checked in a temporary repository). `gh` may also target another
   repository (`GH_REPO`, forks). Compare the raw origin URL and each job's `issue_url` with the state record, at the
   command boundary.
7. **Existing jobs.** Jobs made before this phase have no binding to a safety state, so D-06 "retired state" cannot
   be told from the record alone (OQ-7).
8. **Long commands hold the only lock.** A `gate` or `dispatch` run refuses every other command, including
   `job sync`. That follows D-01; the skill must retry a "busy" refusal, never work around it.
9. **Lost token.** If the session forgets the token (for example after context compaction), only takeover with the
   maintainer's approval recovers. Whether the host keeps it is **unknown**.
10. **CI time.** The suite took 813 s at Phase 10; CI allows 20 minutes (`.github/workflows/offline-tests.yml:20`).
    Per-test state setup adds fsync work. Measure it.
11. **D-09 false pass.** `build.md` from the previous round still says `STATUS: READY` and head, branch and PR still
    match if the new builder had not committed (OQ-6).

## Code Examples

Sketches of the recommended design, not existing code. **[ASSUMED]** until tested.

```python
# adopting an inherited claim.lock descriptor: never seek it
held = os.fstat(fd)
current = os.stat("claim.lock", dir_fd=directory, follow_symlinks=False)
require((held.st_dev, held.st_ino) == (current.st_dev, current.st_ino), "controller lock changed")
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)      # same open file description: succeeds
token_offset = os.lseek(fd, 0, os.SEEK_CUR)         # adopt the parent's marker
```

```python
# per-command check: verify, lock, never advance the epoch
digest = hashlib.sha256(token.encode()).hexdigest()
record = _read_record(directory, target)            # existing strict reader
if not hmac.compare_digest(record["controller_id"] or "", digest) or record.get("released_at"):
    raise ClaimError("not held")
```

## Risks, Sequencing and Plan Split

**Sequencing (ROADMAP):** new behaviour is switched on for all affected commands together, in the last plan.
Test setup edits must land in that same plan, or the suite is red.

| Plan | Content | Wired? |
|------|---------|--------|
| 11-01 | Session claim, command lock with inheritance, release, `clear_barrier`, ordinary retry entry, approvals and events; new tests; a macOS lock check for inherited descriptors (O-17 rule) | No |
| 11-02 | Write-intent and read-back helpers, abandon and lifecycle support, queue status, target check; new tests call functions directly | No |
| 11-03 | Connect every boundary and subcommand, D-08 intents, D-09, skill and agent text, README, `CALL_SITES`, pins, D-10 and D-11 edits plus any newly approved edits, full suite, independent review | Yes, all at once |

Plan review must show the exact D-10 and D-11 edits (CONTEXT). Plans 11-01 and 11-02 must leave `main()`
behaviour unchanged.

**Claim limits to state with HOST-03:** ordinary agent spawns and the orchestrator's and builder's own GitHub
writes are controlled by instruction only; role internals stay UNKNOWN (P-04); the same OS user, another HOME or
host are out of scope; the takeover statement cannot be checked; abandon cannot detect running agent processes.

## State of the Art

Not applicable: no external library or framework is involved.

## Assumptions Log

| # | Claim | Section | Risk if wrong |
|---|-------|---------|---------------|
| A1 | The 105 non-conflicting probe A tests can be fixed by setup only, given in-process adoption | Q7 | More assertion conflicts appear in 11-03 |
| A2 | Runner `init`, `view`, `prepare` change no job, PR, check or merge state | Q2 | A command is left unguarded |
| A3 | A role or agent process cannot be reliably detected, so D-13 relies on the approval statement plus locks | Q4 | A better check may exist |
| A4 | The orchestrator host can prefix an environment variable on each command and keep the token | Q1 | A different transport is needed |
| A5 | The design sketches work as written on macOS and Linux | Code Examples | Lock behaviour differs; verify in 11-01 |

## Open Questions (RESOLVED)

Resolutions, 2026-12-30:
- 1 and 2: **decided by the maintainer** in a form ("both"); see D-16 and D-17 in `11-CONTEXT.md`.
- 3: **engineering decision**: add an ordinary-job entry; existing behaviour and tests unchanged.
- 4 to 12: **planned on the recommendation given with each, as a proposal.** None is a maintainer decision yet;
  each is listed for the maintainer at plan review.

The questions as raised:

1. **Takeover caller (C1).** May `test_takeover_has_no_caller_on_the_live_path` be narrowed to allow exactly one
   caller of `take_over_or_release`? Recommend yes. Otherwise D-02 cannot be built as decided.
2. **Runs without a nomination (C2).** May `test_a_run_without_a_nomination_needs_no_state` change to expect a
   refusal? Recommend yes. The alternative is to state that such runs are outside HOST-03, which contradicts it.
3. **Retry budget (Q5).** May `_retry_budget.py` gain an ordinary-job entry? Recommend yes. As it is, its one
   consumer could never run for a live job.
4. **Meaning of "pinned" (Q6).** Is a combined digest in the claim record enough for Phase 11's O-11 note?
   Recommend yes.
5. **What is a shared failure in an ordinary run?** Nothing produces one today. Recommend only: a read-back that
   contradicts a recorded write (`"repository-safety signal"`), and lost or unreadable state (which already refuses).
6. **D-09 stricter check.** Also require a `### Round <current>` entry under `## Log` in `build.md`? It only
   refuses more. Recommend yes.
7. **Jobs that predate the phase or the current state.** Recommend: a job not stamped with the current genesis id
   can only be abandoned. Stamp it only when a session is adopted, to keep legacy in-process record keys. Confirm
   that existing real jobs may be treated this way.
8. **Non-GitHub or missing origin (D-06).** Refuse (tests then need a setup-only remote configuration, and the
   capacity test depends on the real checkout's remote) or allow and rely on issue URLs? Recommend refuse, after
   checking the capacity test.
9. **Proof harness.** Is `_proof_cli.publish` through `tests/live_validation.py` a "run" under HOST-03? It is Gate B
   only and not job based. Recommend: list it for SAFE-01 in Phase 12 and state the limit now.
10. **Store header (10-02 handoff).** Phase 11 builds no nomination store. Recommend deferring the header and the
    `Limits` values to Phase 12, recorded as a dated correction to the handoff.
11. **"Releases by itself" (D-03).** Is an explicit release command that the skill runs at a clean finish enough?
    Recommend yes; releasing inside an arbitrary command would end the session between two jobs.
12. **Unconfirmable label or comment writes** leave a job UNKNOWN with abandon as the only exit. This follows D-08;
    confirm that is intended.

## Environment Availability

| Dependency | Available | Version | Note |
|------------|-----------|---------|------|
| Python | yes | 3.14.7 | 3.10 floor **not run** |
| git | yes | Copilot-bundled and `/usr/bin/git` | — |
| macOS `flock` | yes | — | inherited-descriptor behaviour needs a recorded check |
| Linux | no local; CI `ubuntu-latest` | 3.14 | — |
| `gh`, `copilot` | not used | — | tests use fakes |

`state-setup` has not been run against the real HOME (`.planning/STATE.md`, CONTEXT). After this phase every run
needs it and `controller-init`, under a separate approval.

## Security Domain

ASVS level 1, block on high (`.planning/config.json`).

| ASVS category | Applies | Control |
|---------------|---------|---------|
| V2 Authentication | limited | The token identifies a session among cooperating processes of one user, not a person |
| V3 Session management | yes | `secrets.token_hex`, store the digest only, `hmac.compare_digest`, invalidate on release and takeover, no time expiry by decision |
| V4 Access control | yes | Fail closed at every command boundary |
| V5 Input validation | yes | Closed-key approval files, existing job-id and path checks |
| V6 Cryptography | yes | `hashlib.sha256`, `secrets`; nothing custom |

| Threat | STRIDE | Mitigation |
|--------|--------|------------|
| Second session acts concurrently | Tampering | claim plus per-command lock |
| Stale session or late command after takeover | Spoofing | token digest changes |
| Role process reuses the token | Elevation | strip before launch; never put in prompts |
| Forged or replayed operator approval | Spoofing | single-use file outside the checkout, bound to subject and state; **not** proof of identity |
| Lost state read as fresh | Tampering | `require_state`, witnesses |
| Symlinked state or approval file | Tampering | `O_NOFOLLOW`, owner-only checks |
| Same OS user edits state | — | out of scope, stated |

## Sources

### Primary (HIGH)
Read this session: CONTEXT, ROADMAP (v0.4), REQUIREMENTS, `10-02-SUMMARY.md`, `08-OPEN-ITEMS.md`, the instruction
files, `factory/bin/` sources cited above, the factory skill and agent profiles, and the cited tests. Offline
probes as described in Q7.

### Secondary / Tertiary
None. No web or library documentation was needed.

## Metadata

**Confidence:** code facts and test conflicts C1 and C2 HIGH (measured); probe counts HIGH for the probe placement,
not for the final implementation; design MEDIUM; setup-only sufficiency MEDIUM.

**Research date:** 2026-12-30
**Valid until:** the next change under `factory/bin/` or `tests/`.
