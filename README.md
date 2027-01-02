# Software Factory for GitHub Copilot

A GPLv3 port of [ZazenCodes' Claude Code v2 factory](https://github.com/zazencodes/zazencodes-season-3/tree/8ad763c0d3a24b1341530c8269a8acafa0025f09/src/software-factory-claude-code-v2).
Runs locally in **Copilot CLI or the Copilot App's local repository sessions**,
using your signed-in GitHub Copilot account, not an Anthropic API key.

Label an issue `factory`, then run `/factory run`:

```text
intake -> spec -> build in a worktree -> scripted gate -> independent reviews
       -> technical approval -> human merge (default)
```

Jobs, specs, reviews and logs persist in `factory/jobs/`; each issue gets its
own `factory/<job-id>` branch and draft PR. A new run resumes unfinished jobs.
The main checkout remains untouched by feature builders.

## Model mapping

| Upstream role/model | Copilot default |
|-|---|
| Intake / Fable | GPT-6.2 Sol (`gpt-6.2-sol`) |
| Spec, builder, approver, security / Opus | GPT-6.2 Sol (`gpt-6.2-sol`) |
| Medium/high-risk code and UX / Sonnet | Claude Sonnet 5.5 (`claude-sonnet-5.5`) |
| Low-risk code and UI / Haiku | Claude Haiku 5.5 (`claude-haiku-5.5`) |

These are **role-based choices, not benchmarked equivalents**. The IDs were
advertised in the serving Copilot App catalog during this port. Availability,
organization policy, quotas and pricing depend on your account. Check `/model`
in the client you will actually use before starting. No model call or
subscription-entitlement check was performed as part of the offline port.

Change `factory/config.json` to use other available models, including an all-GPT
policy. Job creation snapshots model IDs before intake. Profile frontmatter
provides standalone defaults; the orchestrator and CLI dispatcher explicitly
override those defaults with the configured stage/risk-specific policy.
See [MODEL-MAPPING.md](MODEL-MAPPING.md).

## Start

This directory is the **toolkit**, not a connected application repository.
It can be checked locally now:

```bash
bash factory/checks.sh
python3 factory/bin/doctor
```

Follow [INSTALL.md](INSTALL.md) to install into an existing GitHub repository,
adapt its checks and create its labels. Do not run jobs from a folder-only App
session or initialize a new remote just to satisfy the factory.

Every run also needs
[safety state and a controller session](#safety-state-and-the-controller-session-needed-for-every-run).

From that target repository:

```bash
copilot --agent factory --model gpt-6.2-sol
# Then type /factory run, or /factory run <issue-number>.
```

For the App, open a **local repository session**, start a new conversation so
the profiles/skill are discovered, and invoke `/factory run`. If your App build
does not expose the skill command, ask it to read
`.github/skills/factory/SKILL.md` and run the factory. Confirm that custom-role
delegation and model overrides are available; do not replace missing reviewers
with the orchestrator reviewing its own work.

Commands:

```text
/factory run          drain/resume the labeled queue
/factory run <n>      run/resume one issue
/factory <question>   status, job feedback, or a new feature
```

CLI-only single-role fallback:

```bash
factory/bin/dispatch <job-id> builder --print  # print argv, no model call
factory/bin/dispatch <job-id> builder          # interactive role session
```

The second form needs the session token (`FACTORY_CONTROLLER=<token>`).

This executes **one role**, not the whole pipeline; the orchestrator still
advances state. It preserves normal permission prompts and exports that
dedicated role session's usage into the job's `usage/` folder.

## Single-issue proof

The [Gate A proof](specs/001-single-issue-pipeline/tasks.md) is a separate,
CLI-only path for one nominated synthetic issue in the disposable sandbox.
It does not use queue labels or the legacy merge command. It expects a failing
required check on the first attempt, then a separately authorized retry with
a fresh PR and an independent `gpt-6.2-sol` review on that retry's exact head.
The runner only publishes plain-text fixture output and the check's synthetic
input; it does not change the workflow or check script.

`bash factory/checks.sh` exercises the proof offline. The live entry point,
`tests/live_validation.py`, refuses to run without an attempt-specific
authorization file issued after [Gate B](.planning/phases/01-planning-validation-readiness/01-READINESS.md#stopgo-boundary).
It uses the normal Copilot credential context unless an optional
`FACTORY_COPILOT_TOKEN` is supplied in the environment or as
`FACTORY_COPILOT_TOKEN=<token>` in the ignored, owner-only
`.factory-credentials.env` at the project root. An environment value takes
precedence. The file is parsed as data, not executed; it must be a regular file
owned by the current user with no group or other permissions. Verify the
intended credential context and applicable policy before live use. No authorization
file or credentials are provided by the toolkit.

The reviewer runs as a separate role in the normal environment, not an
OS-isolated process. Its input includes the specification, builder report and
exact-head diff. Earlier sandboxed reviewer launches failed for unknown reasons;
one revised `gpt-6-luna` reviewer invocation passed with synthetic inputs and a
temporary home, not the normal production configuration. In this synthetic proof the
publisher removes its temporary checkout, so the reviewer receives the diff
rather than a target worktree. Gate B remains closed.

The proof's spec, build and review roles have read-only tool access. Shell,
file writes and reads of `.factory-credentials.env` are denied. These CLI
permissions do not establish an OS isolation boundary.

The authorized synthetic proof passed both failure and success scenarios using
a temporary Copilot home and synthetic-only hooks. This does not verify the
normal hook configuration or establish production reliability.

### Safety state and the controller session (needed for every run)

Every run, ordinary or nominated, needs safety state for your user account and
a controller session. Every command that changes a job refuses without them:
`job`, `gate`, `route`, `dispatch` without `--print`, and `resume`, `drive`,
`recover-admission` and `cancel-admission` of
`tests/nominated_validation.py`. The exceptions are listed under
[What this does not cover](#what-this-does-not-cover).

A nomination run is one bound to a `/factory run` issue comment. Safety state
is kept directly under HOME and outside every checkout, in three records:

| Path | What it holds |
|---|---|
| `~/.factory-safety-state/` | the state directory: genesis record, operator log, controller claim, shared pause and retired jobs |
| `~/.factory-nomination-ledger/` | the replay ledger: one entry per comment that admitted a job |
| `~/.software-factory-record.json` | the existence record: target repository, setup time, `genesis_id` |

(`~/.software-factory-state.lock` and, after a reset,
`~/.software-factory-reset` sit beside them.) Run this once for the account,
with the numeric repository id and `owner/name` of the target repository (the
one a nomination grant targets). In a `/factory` session the orchestrator asks
you first.

```bash
factory/bin/job state-setup REPOSITORY_ID OWNER/NAME
```

- Comments created at or before the setup time are refused, and there is no
  option to change that. Post `/factory run` **after** setup.
- A job started before the setup time, ordinary or nominated, can only be
  abandoned. Finish or cancel unfinished jobs first.
- Setup refuses if the checkout still holds `factory/.local-state`, or if the
  account already has safety state or part of it. A replay ledger written before
  this change is adopted as it is; its entries are not read.

**One target repository per account.** Runs in any other repository are
refused. `origin` of the checkout must be the target on github.com (HTTPS,
`ssh://git@github.com/` or `git@github.com:`). A missing or non-GitHub origin,
an SSH host alias or a configured push URL is refused.

#### The controller session

A controller is one orchestrator session that holds the target. `/factory run`
follows [the factory skill](.github/skills/factory/SKILL.md), which does these
steps for you.

| Command | What it does |
|---|---|
| `job controller-status` | Read only: target, holder, checkout, shared pause and unfinished operator actions. |
| `job controller-init` | Creates the claim record, once per state. Needed again after a reset. |
| `job controller-claim [OVERRIDE_FILE]` | Takes an unheld target and prints `FACTORY_CONTROLLER=<token>` once. |
| `job controller-check [JOB ROLE]` | What the orchestrator runs before it spawns an agent or writes to GitHub. |
| `job controller-release` | Gives the target up at a clean finish. |
| `job controller-takeover [APPROVAL_FILE [OVERRIDE_FILE]]` | Moves a held claim to a new session. |

- Prefix each command that acts with the token, for example
  `FACTORY_CONTROLLER=<token> factory/bin/job queue`. Do not export it. This
  also applies to a `dispatch` you run by hand without `--print`.
- `controller-status`, `controller-init`, `controller-claim`,
  `controller-takeover`, `state-setup`, `summary`, `runner-inputs` and
  `dispatch --print` need no token. Do not give it to `doctor`, `nominate` or
  `model-settings`.
- Elapsed time never releases or transfers a claim. Only one factory command
  runs at a time; a second one is refused as busy.
- `controller-release` refuses while a job holds a slot or anything is
  unconfirmed. The claim then stays held.
- The claim records its checkout, also after a release. Another checkout cannot
  claim while that one has unfinished or unconfirmed jobs. If it is gone, an
  approved `claim-override` is needed. This reads the local `factory/jobs/`
  records, and a deleted `factory/jobs/` reads as no jobs.
- The claim also records a digest of the source files in `factory/bin`. After
  they change, commands refuse with `code changed`: release and claim again, or
  take over if release is refused.

#### Operator exits

"Approved" means an owner-only (`chmod 600`) JSON file outside the checkout
with exactly the keys of that action. It is used once and records the reason.
In a `/factory` session the orchestrator asks you in a form, writes the file
and runs the command. The keys and the form texts are under
[Approvals](.github/skills/factory/SKILL.md#approvals) in the skill.

| Situation | Way out | Approval |
|---|---|---|
| A GitHub write of an ordinary job is unconfirmed | `job reconcile JOB` reads back and never sends. If it stays unknown, abandon. | none |
| The token is lost, or a closed or crashed session still holds the claim | `job controller-takeover APPROVAL_FILE` | `controller-takeover` |
| `controller-status` shows `barrier: mode 0` | `job controller-takeover` with no file first; nothing is taken over. | none |
| A job will never finish, is missing or unreadable, or is from before the safety state | `job abandon JOB APPROVAL_FILE` | `abandon` |
| A new job is wanted for an abandoned job's issue | `job allow-new JOB APPROVAL_FILE` | `allow-new` |
| Every comment of an issue is refused for an unreadable or invalid intake cutoff note (activated accounts) | `job reset-cutoff ISSUE APPROVAL_FILE`. The cutoff becomes now and the issue's queued comments are closed; only a newer comment starts or resumes work. | `reset-cutoff` |
| A shared pause or barrier | Reconcile or abandon the jobs it names, then `job clear-pause APPROVAL_FILE`. | `clear-pause` |
| Safety state is lost or unreadable, or the target repository changes | The reset below | `state-reset` |
| `controller-status` lists an unfinished operator action | Run it again with a new approval. | the same action |

- For an ordinary job, `job` records each of its own GitHub writes before
  sending it and reads it back after an interruption. A write recorded as not
  sent may be sent again at most twice.
- A shared pause stops every job. Among the commands that act on jobs, only
  `reconcile`, `abandon`, `clear-pause`, `controller-release` and
  `record-verified-merge` still run (but see `verify-*` below). The clear needs
  every job the pause names and every unfinished job to be confirmed or
  abandoned.
- A takeover is refused while a factory command or its child process runs. It
  flags every ordinary job in `build`: no builder is spawned for it, and it
  goes on to `gate` only if `build.md` says `STATUS: READY` with a log entry
  for the round, the worktree is clean, and the branch and its one open pull
  request are at the local head.
- Abandon frees the job's slot and its hold on the issue, retires its job
  number and branch name, writes nothing to GitHub and reports the pull
  request, branch and labels left behind. `job queue` shows the issue as
  skipped until `allow-new`. Abandon is refused for a finished job, while a
  command holds the job's lock, or while something listens on the job's ports.

**Refusals.** A command refuses with `controller check refused: ...`.
Admission refuses with
`safety state refused: <category>; the nomination path stays stopped`, and the re-check
before each later effectful action with `nomination check refused: ...`. A
problem with the ledger itself is not refused by the first admission check: it
is refused when the comment is claimed, before the job is published, with
`nomination ledger is unavailable; this comment may now be used up`. The claim
uses that text for any state refusal it meets (for example `busy` during a
reset), even when no entry was written; post a new comment once the cause is
fixed. Nothing is repaired automatically.

**Reset.** Lost, partial or unreadable state (including a lost or damaged
claim or retired-job record), and switching to another target repository, need
a maintainer's approved reset:

```bash
factory/bin/job state-setup REPOSITORY_ID OWNER/NAME --reset APPROVAL_FILE
```

The approval file is JSON, owner-only (`chmod 600`), outside the checkout, with
exactly these keys:

| Key | Value |
|---|---|
| `approved` | `true` |
| `action` | `"state-reset"` |
| `repository_id` | the number given to the command |
| `repository` | the `owner/name` given to the command |
| `replaces` | the `genesis_id` in the existence record, or `null` when the record cannot be read |
| `reason` | 1 to 500 characters |
| `no_factory_process_running` | `true` (your statement; nothing checks it) |

A well-formed approval file is deleted when it is used, even if the reset is
then refused (an unusable ledger, or state inside the checkout, is refused
first and keeps the file). A reset is refused as `healthy` when the state is healthy for the
same repository; on healthy state for another repository it is allowed. It is
refused while a factory command runs. It keeps the ledger entries, retires the
old state directory (renamed, not deleted) with its claim and shared pause,
carries the retired-job records over, refuses comments created at or before the
reset and rules out a later plain setup. Run `controller-init` and
`controller-claim` again afterwards; jobs started before the reset can only be
abandoned. A setup or reset that was interrupted leaves partial state, which
only a reset recovers.

#### What this does not cover

HOST-03, HOST-04, HOST-05, HOST-06, OPER-01 and OPER-02 are **not accepted**.
OPER-02 also needs a new nomination after an abandon, which is left to Phase 12.
The controller session and the operator exits were tested offline against fakes
on one macOS host with Python 3.14. They were not run on Linux, on Python 3.10,
in CI or against real GitHub, and no orchestrator session has followed the
skill's new instructions.

**What code does not enforce**

- In an ordinary run the agent spawn and the orchestrator's and builder's own
  GitHub writes are controlled by instruction only. Code refuses a second
  controller only in factory commands and `dispatch`.
- What happens inside a role is UNKNOWN, and its execute tools are not a
  sandbox.
- The same OS user is not defended against. Another HOME, user or host is not
  covered.
- `nominate`, `model-settings`, `doctor` and the validation runner's `init`,
  `status`, `view` and `prepare` are unguarded. So is the validation proof
  harness (`GitHub.publish` in `_proof_cli.py`, run through
  `tests/live_validation.py`). On an activated account `nominate`, the runner's
  steps and the harness are refused (see "Connected nomination intake").
- `doctor` and `CopilotRoles.invoke` (that harness) do not remove the session
  variables from what they start.
- The session token is in the orchestrator session's transcript and command
  lines, and a process listing may show it.
- `gh` is bound to the target repository only for factory commands that check
  the session and what they start, not for agents the orchestrator spawns or
  its own writes.
- The origin check accepts a rewrite to a local path and ignores
  `remote.origin.vcs` and `core.sshCommand`. `gate`, `dispatch` and the
  validation runner's lease check no origin.
- `verify-*` steps of the validation runner are not refused by a shared pause,
  another checkout, changed code or missing safety state. A `drive` that starts
  at one can also save the next proposal then; that action is checked again
  before it runs.
- With a lost ledger a nomination run can still do its preflight, including the
  model probe; it is refused at create.
- The older recovery-gate clear (`clear_shared_pause`, reached only through
  `RecoveryGate.resume`, which no command calls) does not wait for a failure
  report that is still pausing jobs.

**Statements nothing checks**

- A takeover or abandon approval states that processes have stopped. A stopped
  session does not prove that its roles or checks stopped. Abandon does not
  detect a process that holds no factory lock and listens on none of the job's
  ports.
- For a missing or unreadable job that no intake intent names, the issue number
  in the abandon approval cannot be checked.
- An abandoned job may still change its old branch or pull request, and its
  unconfirmed writes stay UNKNOWN.

**Where a run can get stuck or surprise you**

- If origin refuses a branch delete (a protected branch, missing permission),
  `job merge` leaves the job held in `merging` although its pull request is
  merged; `job reject` likewise leaves it in `needs-info` or `needs-human`.
  `reconcile` confirms the delete only once the branch is gone from origin.
  While the branch exists, abandon is the only factory exit.
- If `job merge` is interrupted while it escalates a job, running `reconcile`
  and then `job merge` again reruns the gate. A different gate output can post
  a second needs-human comment, and a gate that now passes can merge.
- Retired jobs are recorded by job id alone. If two checkouts hold the same job
  id (same number and title) for different issues, the second one cannot be
  abandoned. If it is also older than the safety state it cannot be advanced,
  holds its slot and has no logged way out.
- If a retired record cannot be read, a state reset warns and does not carry it
  over. Its job id, branch name and issue can then be used again without
  `allow-new`; check the warning before creating jobs.
- `job merge` confirms its merge only by reading the pull request back. If it is
  not shown merged (for example it was only queued), the job stays in `merging`,
  the branch is kept and the write is unconfirmed: it blocks `clear-pause` and
  further writes until `reconcile` reads it as merged. After the queue merges it,
  `reconcile` and `job merge` move the job to `merged` and leave the remote
  branch. If the queue drops it, abandon is the only factory exit. This was not
  tried against GitHub; do not rely on `job merge` where a merge queue is
  required.
- If a push is unconfirmed and the read-back finds a different head, even a
  later legitimate one (such as a branch update made on GitHub), every job is
  paused. That job has to be abandoned before the pause can be cleared.
- After a takeover, a `build` job whose builder had not finished the round can
  only be abandoned. A flagged job whose recorded pull request is already
  merged can still move to `merged`.
- Retry counts are never reset. Once a write's two retries are used up, that
  write stays refused, and a later identical write of the job shares the count.
- A lost token needs an approved takeover.

**State**

- Job records stay inside each checkout.
- One target repository per user account. The location follows HOME.
- If every local record is wiped together, the path stays refused but cannot
  tell why: it looks like a first installation. On an account that ever had
  state, use a reset, not setup.
- Retired-job records are lost if safety state is deleted by hand.
- Removing `~/.software-factory-state.lock` by hand while a command runs
  defeats the exclusion of a reset.
- An interrupted reset keeps its reason only if the old state's `events/` could
  be written; otherwise the reason is logged only when a reset completes.
- Deleting a single ledger entry is not detected.
- Approval files are receipts, not proof of identity. One that was never run
  stays usable while the state it names is unchanged, as does a copy of a
  `replaces: null` reset approval if the record becomes unreadable again.
- The comment cutoff trusts the local clock.
- Durable nomination intake is connected only on an activated account (see
  "Connected nomination intake" below).
  Limits of the Phase 8 modules are listed in the
  [Phase 8 open items](.planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md).

## Connected nomination intake

A maintainer's `/factory run` comment enters one durable, deduplicated queue on
the `/factory single` path and is re-checked before protected effects. It was
built and tested offline against fakes on one macOS host with Python 3.14.
Fakes prove nothing about GitHub or a GitHub-routed Copilot session. Linux,
Python 3.10 and CI were not run. No requirement is marked met here.

### Activation

Installing the code changes nothing. Until `job activate` is run, none of the
protections in this section apply, and tests that never activate are no evidence
about the activated path.

```bash
factory/bin/job activate APPROVAL_FILE
```

The approval is a single-use, owner-only file of action `activate` that names an
owner-only allowlist of numeric GitHub user ids outside the repository. The
operator steps are in the [factory skill](.github/skills/factory/SKILL.md).

- It is account-wide and **one-way**. It writes
  `~/.software-factory-activation.json`, a genesis header in the store and a
  version 2 existence record, in that order, under the exclusive state lock.
  There is no deactivation command: undoing it means resetting safety state and
  then deleting the witness by hand. Older code cannot read these records.
- A partial, missing or unreadable part refuses everything and never falls back
  to the old behaviour. Running `job activate` again completes an interrupted
  activation, one whose existence record is still version 1. A completed
  activation is never repeated: damaged version 2 state is refused, so a lost
  store is not recreated empty, and only an approved state reset recovers it.
  After a state reset the account reads `partial` until activated again, also
  when the witness was lost, and comments from before are refused. A reset
  cannot tell that an account was activated only if the witness, a readable
  record and the store header are all lost.
- Comments created at or before the activation, plus the skew margin, are
  refused.
- The supervised validation runner (also for grants bound earlier), `nominate`,
  the proof harness, the development loop, `job create --nominated` and `job
  retry` are refused. Nominated jobs without the intake marker get no further
  model launch or change to GitHub, the worktree or refs; they can be read back,
  reconciled, abandoned or have their admission cancelled. Label runs stay for
  issues the intake does not hold.

### Commands and paths

"checks": can act on the target, launch a model or run branch code, and applies
the checks first (activation state, controller session and, for a nomination
job, its comment, author, effects and code version; `feedback` and `agents`,
which change only local records of such a job, check its pause and code version
but not its comment or author). "refuses": refused, wholly or for what the
intake holds. "local only": changes local records, nothing on GitHub. "read
only": changes nothing on GitHub or in the target (a checked command such as
`merge-inputs` can still pause a job and rewrite the status file).
`tests/test_intake_activation.py` fails when `job` has a command this table's
source does not list.

| Command or path | On an activated account |
|---|---|
| `intake`, `intake-next`, `admit` | checks |
| `advance`, `merge`, `candidate`, `runner-check`, `inject-sandbox-failure` | checks; a nomination job is never recorded merged by `advance` |
| `resume`, `publish`, `merge-nominated` | checks |
| `feedback`, `reject`, `agents` | checks; `reject` of a nominated job is refused |
| `queue`, `create`, `retry`, `record-verified-merge`, `controller-check` | refuses (held issues, nominated creation and retry, a nomination job's read-back or role spawn) |
| `reject-intake`, `reset-cutoff`, `hold`, `park-check`, `sync`, `reconcile`, `abandon`, `allow-new`, `clear-pause` | local only |
| `state-setup`, `activate`, `controller-init`, `controller-claim`, `controller-release`, `controller-takeover` | local only |
| `runner-inputs`, `merge-inputs`, `summary`, `controller-status` | read only |
| dispatch, gate | checks |
| route | local only |
| nominate, runner steps, proof harness, factory-loop | refuses |
| runner verify, recover-admission, cancel-admission | local only |
| doctor | read only |
| model-settings | local only |
| the orchestrator's own gh writes and agent spawns; a role process's own tools; checks.sh running branch code; Git and Copilot hooks | neither checks nor refuses (L2) |
| a label run's own push and pull request | no nomination checks (D-02) |
| `scripts/factory-python.sh` (runs the Python arguments given to it), `factory/checks.sh` run directly | neither checks nor refuses |
| `scripts/check-lock-semantics.py` | local only (lock diagnostic; writes scratch files where pointed) |

### What SAFE-01 covers

Defined by the maintainer on 2027-01-02 (`.planning/REQUIREMENTS.md`, "v0.4 SAFE-01 Clarification"). SAFE-01 is
about the factory entry points above that change GitHub, a job's source worktree or Git refs, or launch a model or
branch code, on activated accounts using checkouts with Phase 12. It does **not** cover:

- local factory configuration, records, locks or diagnostic scratch files, also inside the checkout;
- `factory/checks.sh` or `scripts/factory-python.sh` run directly;
- the orchestrator's own GitHub writes and agent spawns;
- a role's own tools, including a label builder's push and pull request;
- branch code run by checks, including the offline tests (`scripts/run-tests-parallel.py` or `unittest`);
- Git and Copilot hooks.

### Store limits

| Limit | Value | Reason |
|---|---|---|
| Comment age at first receipt | 7 days | D-06; not applied to time spent queued |
| Clock skew margin | 300 s | tolerated clock difference |
| Record retention | 30 days | at least age plus skew, so a pruned record loses no cutoff |
| Tombstone ceiling / kept for resumes | 1000 / 100 | every admission reads all records (P-01) |
| Audit records | 200 | `audit.json` is unreadable above 65536 bytes |
| Queue pass | 20 entries, 60 s scan, 24 h long wait | bounds one command |
| Comment listing | 20 pages of 50, 8 MiB per page | a thread over 1000 comments is refused |
| Failed checks per round | `max_rounds` (3) | then only a person moves the job |
| Recovery attempts per job | 3 | then abandon |
| Concurrency | `concurrency` (1) | a paused or held job keeps its slot |

### What the maintainer accepted at Gate A

The record (`.planning/STATE.md`, "Gate A — Phase 12", 2026-12-31): the
maintainer typed "grant gate a" after a message listing these items, and it "is
read as accepting all of them". It is a receipt, not proof of identity.

1. **Checks run branch code as you.** `factory/checks.sh` runs the builder's
   code in the job worktree. Its environment is stripped, but it has your
   filesystem and network access.
2. **Builder shell control (D-04).** The marked builder is started with
   `--available-tools` limited to file view and edit tools, and
   `--deny-tool=shell`. Before each launch the factory runs the same profile,
   model and flags against a loopback provider with `COPILOT_OFFLINE=true` and
   refuses unless every advertised tool is in that list. Observed offline on
   Copilot CLI 1.0.88: `--deny-tool=shell` alone still advertises the shell; the
   `--available-tools` list removes it. Assumed, not shown: a GitHub-routed
   session applies the same filter. It is not OS isolation. The builder also has
   no search tool with the model ids tried.
3. **Comment listing assumptions.** GitHub lists issue comments in ascending id
   order and adds new ones only at the end; the issue's `comments` count equals
   the listed total; two identical complete reads mean the listing was stable. A
   404 for a comment in a readable repository means deleted. A thread over 1000
   comments, or one that keeps changing, is refused.
4. **Recovery that ends only in abandon:** a model launch whose outcome is
   UNKNOWN; a crash during the resume authority transition; three counted
   recovery attempts; a push, PR or ready whose outcome a read-back cannot
   confirm; any merge the factory's own command did not confirm, also when the
   PR shows merged, because a person may have merged it; a builder outcome left
   UNKNOWN by a takeover; a nomination record that could not be read at
   takeover; a crash after the PR was created and before its number was saved,
   so a PR that may be the factory's own is not adopted. **When the checkout
   that admitted a job is gone,** an approved `job abandon` from another
   checkout records the job and its effects UNKNOWN, never closed or succeeded,
   and a new job still needs `allow-new` and a new comment. A hand merge in the
   seconds between the factory's last check and its merge call may be recorded
   as the factory's.
5. **Approvals naming a head you have not seen (D-03).** The publish file and,
   with `auto_merge` true, the merge file name a head you did not see; the
   factory session writes them after the per-job form.
6. **D-07 reading.** "Admitted automatically" means offered automatically at
   session start and when a job finishes, and admitted only when you approve the
   per-job form. Nothing is admitted without a form.
7. **Two extra dashboard labels:** "held — your decision" and "waiting for you".
8. **L1, accepted:** INTAKE-03, SAFE-01 and SAFE-02 hold only for checkouts that
   contain Phase 12. Phase 10 code stops only its nomination path, older code
   stops nothing, and a Phase 10 or 11 checkout can still run an approved state
   reset.
9. **L2, accepted as an operational risk.** SAFE-01 cannot make these check or
   refuse: the orchestrator's own `gh` writes and agent spawns; what a role
   process does with its own tools (spec, approver and reviewer profiles still
   list `execute`); `checks.sh` running branch code; Git and Copilot hooks on
   the session path.
   Accepting L2 does not by itself mark SAFE-01 met.
   That is decided at verification.
10. **Builder attestation (D-04).** For a marked job there is no separate
    attestation that not being able to run checks is the only blocker: the
    builder's blocked-only marker plus the per-job form replaces it, and the
    factory runs the checks. Unmarked jobs are unchanged.

### Other limits

- **Label runs (D-02)** apply no nomination checks, and the builder pushes inside
  its own process.
- **Effects inside a role (P-04)** are checked before and after the launch and
  otherwise stay UNKNOWN.
- **Approvals are by instruction only.** The orchestrator session writes the
  files; code checks their content, not who wrote them.
- **The same OS user is unbounded.** That user, or a role process, can edit or
  remove the witness, the records, the store, the notes and the allowlist.
- A nominated job is reviewed by the code reviewer only; the surfaces in the
  form add no reviewer.
- A failed required GitHub check on a nomination job leaves only abandon.
- An issue with two or more finished unmarked jobs cannot be reopened.
- The concurrency slot is counted per checkout. On an activated account a paused
  job keeps its slot also while it waits, and so does a stored nomination job of
  another checkout (after a claim override): `job abandon` frees it.
- A finished job whose record was not settled in its own checkout can keep that
  issue blocked elsewhere until an admission runs there.
- The version check does not cover the interpreter, `git`, `gh`, `copilot` or
  imported modules outside `factory/bin`. A directory in `factory/bin` other
  than `__pycache__` counts as a change. Changing a covered file,
  the factory skill included, pauses every unfinished nomination job.
- A command killed after pausing a job leaves no pause time; the next command
  notes it, and a comment posted before then is used up.
- If origin's base moves while a job with a confirmed push is paused, it cannot
  publish or make a new candidate: abandon it.
- The proof harness and the development loop lock HOME itself while they run,
  also before any safety state exists, so `state-setup`, `activate` and a state
  reset are refused `busy`. The lock creates no file and needs no write access.
  Older checkouts take no such lock (L1), and neither does the development loop
  in a checkout without `factory/bin/_safety_state.py`.
- The dashboard's queue and states are a view with an as-of time. A command
  refused before it opens the intake leaves the older view, and `running` means
  only that no pause or hold is recorded. Without the file, the page knows the
  account is activated from `factory/jobs/.intake-active.json`, which `activate`
  and every later command of the account leave in their checkout, or from a job
  the intake admitted. A checkout with none of these (no command run there yet,
  or `factory/jobs/` removed) shows no queue.
- On an activated account, run the offline test suite with a temporary `HOME`:
  the proof-harness tests use the caller's `HOME` and would refuse.

### Nominated-code validation report

`tests/nominated_validation.py` is the separate real-code controller. In the
default supervised mode, it keeps one private run record outside the target checkout.
`init`, `prepare`, `status` and `resume` still print one JSON object; `resume`
requires the exact pending action's one-use authorization. New records include
the `summary`, `overall`, `report_path` and `report_state` fields. The Markdown
report is beside the state file in its owner-only `validation-<run-id>/`
directory. `status` does not refresh it. If the report is missing, stale, or
could not be written, run `prepare` to repair local presentation files, not
`resume` to repeat a confirmed action. Legacy run records remain readable via
`status`; they are not migrated or backfilled.

New `--mode ordinary` runs require a revision 3 grant with an exact `target_job`
and `intake_acceptance` (`decision: ACCEPT`, a distinct maintainer decision
`reference`, `risk`, and `surfaces`). The grant binds these to the reviewed
issue digest. The runner publishes an `accepted` job with its intake evidence
already present. No model runs for intake; the first role's separately approved
action includes its model-availability check.

If creation is interrupted, `recover-admission --state …` confirms the exact
published job or closes intact unpublished staging without replay. A closed
unpublished intent requires a fresh nomination. Before worktree preparation,
`cancel-admission --state … --approval …` accepts an owner-only JSON receipt
with `approved: true`, `run_id`, `job`, the creation `action_id` and
`action_digest`, and a nonempty `reason`. Cancellation retains the job evidence
and releases capacity only while later work is positively known not to have
started. These commands make no GitHub or model calls and do not act on
historical jobs. If the first later action was reserved, a missing worktree
does not prove the action never ran; the job still holds capacity. Missing or
conflicting publication evidence must be investigated, not cleared by editing
job state or overriding capacity. Recovery covers process interruptions on
qualified local storage; it does not promise whole-device power-loss recovery.

To view a fresh record's dashboard, run
`python3 tests/nominated_validation.py view --state /path/to/run.json`.
Open the returned `dashboard_url` within 120 seconds. It is a temporary,
read-only loopback view of the latest captured board (empty before the first
capture), with one run-level report link. It does not serve the manifest,
approvals, checkout, private logs, or screenshot files. Do not serve the
private state directory with a general-purpose HTTP server.

The controller uses an installed Chrome or Chromium with a fresh temporary
profile to verify the actual rendered board after the parked failure, before
retry, and again after retry. Screenshots support the DOM assertions; a
screenshot failure is a warning, not a failed DOM check. Missing or unverified
browser evidence is `UNKNOWN`, whereas a verified contrary outcome is `FAIL`.
If parking is refused before the evidence verifier runs, read the explicit
blocker; the unverified outcome does not pass. `PAUSED` is an operation
status, not a verdict. An `UNKNOWN` first browser result permits only an
explicitly approved diagnostic retry and cannot yield a complete proof.

#### Scoped pilot (opt-in)

The [bounded-autonomy amendment](specs/001-single-issue-pipeline/bounded-autonomy.md)
adds version 3 for one tightly scoped sandbox fixture. Unlike supervised
mode, `init --grant <file> --gate-b <file>` requires two private, owner-only
files outside the checkout. The live Gate B receipt must name `gate: "B"`,
`approved: true`, the `operator`, the grant's `run_id`, and `grant_sha256`
(SHA-256 of the exact grant bytes). The grant pins the run, host, issue and
reviewed content, checkout/state paths, base SHA, required check/app, model,
tool/profile and provider inputs, the closed step list and role permissions,
and numeric poll and usage limits. Neither record is generated by the driver.

After separate live authorization, `drive --state <file>` advances granted
steps through publication, eligible retry, and exact-head ready/merge only when
their existing candidate, evidence, and repository-policy checks pass. These
operations remain protected: `drive` runs them only from the exact grant's
allowlist, while other protected actions stop for a fresh receipt. For the
arithmetic sandbox only, a new exact grant can also list `runner-before` and
`runner-after` in the first attempt and `runner-before` in the retry, in
execution order. The runner uses these slots only when the verified
`STATUS: BLOCKED` report has `HANDOFF: checks-only/v1` on its second line and
the worktree matches the expected fixture paths. This authorizes the existing
runner's check commands, not builder shell access or OS isolation.
`resume --approval` retains the manual one-use receipt path, including for
checks-only attestation when a builder is BLOCKED; it can also authorize a
grantable action when proceeding manually. Run `drive` again to continue.
Status and view remain read-only. Keep the grant, receipt, run state and
adjacent one-run claim. A changed grant or pinned base invalidates the run,
and a missing state file does not allow reinitializing with a claimed grant.
If initialization stops after reserving the claim, a fresh run needs a new
run ID, grant and Gate B receipt; do not delete the claim to retry.
An uncertain action stops without replay, even if the process did not see
whether the effect happened. For an exact grant with `merge_readback`, a lost
merge response can trigger one read-only reconciliation in the same driver
invocation. It never issues a second merge request.
After publication, the nominated build-to-gate transition checks the exact
branch and commit on `origin` directly. A checkout that tracks only the base
branch works without adding a tracking ref; a missing or moved branch blocks.
The issue, protection and base preflight reads share a 45-second budget.
Each can retry once after a timeout, a recognized transport failure, or
HTTP 502, 503 or 504. Other errors and mismatched evidence still block and
are recorded as refusals before dispatch, not uncertain side effects.
The blocker names the failed read and error category without saving command
output. Read-only CI polling is separate: it resumes within persisted limits,
and an errored poll blocks rather than replaying the check transition. Usage is bounded between
worker starts, not within one invocation. Provider pins detect changes to the resolved CLI executable,
discovered hook manifests and individually attested files; Gate B must
verify launcher and hook dependencies not discoverable from those files.
Same-user files are not a cryptographic identity boundary.

Offline checks use local fixtures and do not invoke Copilot or GitHub. Real
validation still requires a new [Gate B](.planning/phases/01-planning-validation-readiness/01-READINESS.md#stopgo-boundary)
decision and approved scope. No local browser or test pass authorizes live work.
The [scoped live proof](.planning/phases/03-automated-end-to-end-validation/03-02-SUMMARY.md)
verified the failed draft, the separately authorized clean retry merge, and
both rendered dashboard checkpoints. It did not demonstrate unattended host
restart or recovery of an uncertain remote write.

## Safety and billing

`auto_merge` defaults to `false`, concurrency to `1`. Technically acceptable
PRs still go to `factory:needs-human`; merge on GitHub to approve. Enabling
unattended merge requires an explicit operator decision, not an agent
recommendation. Protected paths include the factory's checks, configuration,
scripts, skill and role profiles. Gates/reviews/approval are commit-bound.
The factory never deploys or bypasses GitHub branch protection.

This is a prompt-and-script workflow, **not a sandbox**. Tool aliases do not
restrict editing to one path, and shell access can perform consequential
operations. Keep host permissions and repository approvals in force. Do not
grant `--allow-all` merely to run it unattended. Only the `factory` label
queues an issue, but that label does not make issue contents trusted.

Keep credential checks out of reviewer sessions. Provide only task inputs and
sanitized facts, and explicitly forbid environment dumps, full Git config,
authentication output, and raw session logs in delegated reviews. Filter
**what is allowed to be emitted**, not which variable names look secret:
Copilot account keys can contain OAuth credentials without `TOKEN` in their
names. These instructions are not a transcript redaction or isolation control.
If a value appears in tool output, pause live work, report the credential type
and location without the value, and resume only after revocation or rotation
and fresh account verification.

Copilot may charge AI credits or legacy premium requests; subscription access
does not imply unlimited/free use. No Claude transcript scraping or fabricated
dollar estimates remain. The proof dashboard shows reported Copilot credits
when the session export is reliable and marks partial or unavailable usage.
The 10-invocation advisory is not an API-call count or spending cap.

Dashboard (serve locally, never expose job files publicly):

```bash
cd factory
python3 -m http.server 8000 --bind 127.0.0.1
# http://127.0.0.1:8000/dashboard.html
```

**Model Settings** is a separate local editor. Run `python3 factory/bin/model-settings`
from the checkout root and open `http://127.0.0.1:8765/`. It saves explicit
model IDs to `factory/config.json` without changing agent Markdown or the
read-only dashboard. It does not discover model availability or handle the
Copilot credential. Keep the existing PAT in the trusted launch context only;
do not enter credentials on the page.

The factory pins worker models and review routing before intake. New jobs
use saved settings; paused jobs and authorized retries retain their original
policy. A job without a trustworthy snapshot pauses rather than adopting
current defaults. When `nominated_models` is present, the factory ignores
the retained `single_issue_model` fallback. Existing scalar grants keep
their original input pins and can pause after a config change. The
orchestrator still uses the CLI's normal model selection. Do not edit the
config manually while a save is in progress.

The two local check launchers forward only `PATH`, `LANG`, `LC_ALL` and `TMPDIR`
to check scripts. This is not filesystem, credential-store, or network
isolation. Checks must not rely on other ambient variables.

## Review and compatibility

[PORTING-GAPS.md](PORTING-GAPS.md) identifies gaps and solutions, including
what is implemented and what needs a real target/client to verify.
[DESIGN.md](DESIGN.md) explains the preserved pipeline and deliberate changes.
No live issue, PR, push or merge is performed by this toolkit's own tests.

Distributed under [GPLv3](LICENSE). Upstream origin, pinned revision and
modification notices are in [NOTICE.md](NOTICE.md). Preserve them when sharing
this derivative toolkit.
