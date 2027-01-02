# Phase 12: Connected Nomination Intake and Enforcement - Pattern Map

**Mapped:** 2026-12-31 (at `5e7193c`; nothing was run)
**Files analyzed:** 17 (15 modified, 2 new test groups)
**Analogs found:** 17 / 17. Four new behaviours inside them have only partial or no analog (see the end).

Paths without a directory are under `factory/bin/`. All analogs are git-tracked.

**No new production module.** A new `_nomination_*` file breaks `tests/test_nomination_imports.py`
(`MODULE_RANKS`, `tests/nomination_fixtures.py:95`). Only `job` and `_nominated_runner` may import ranked modules.

## File Classification

| New/Modified File | Role | Data flow | Closest analog | Match |
|---|---|---|---|---|
| `job` | controller | request-response, CRUD | `job` `cmd_allow_new`, `cmd_publish`, `cmd_create` | exact |
| `_safety_state.py` | utility (state) | file-I/O | same file, `read_record` / `finish` | exact |
| `_controller_claim.py` | utility (lock) | file-I/O | same file, `acquire` + `command_lock` | partial |
| `_nominated_comment.py` | service | request-response (GET) | same file, `Source` | exact |
| `_nomination_store.py` | model (store) | CRUD | same file, `__init__` / `admit` | exact |
| `_nomination_authority.py` | model | event-driven | same file, `pause` / `revalidate` | exact |
| `_effect_checkpoint.py` | middleware | request-response | same file, `_before` / `CALL_SITES` | exact |
| `_nominated_runner.py` | middleware | request-response | `check_launch_boundary`, `require_job` | role-match |
| `_nominated_validation.py` | config (pins) | transform | `_NOMINATION_CONNECTED` | exact |
| `dispatch` | controller | request-response | `role_launch_boundary` | exact |
| `nominate` | command | request-response | `bind_nomination` refusal | role-match |
| `_proof_cli.py` | service | request-response | `GitHub.publish` preconditions | role-match |
| `factory/dashboard.html` | component | file-I/O, transform | `loadJobs`, `nominator`, `card` | role-match |
| `.github/skills/factory/SKILL.md` | config (instructions) | request-response | its Approvals section | exact |
| `README.md` | docs | n/a | "Safety state and the controller session" (line 129) | role-match |
| `tests/` activation fixtures (new; name is discretion) | test utility | file-I/O | `controller_fixtures.hold_controller`, `CheckoutMixin` | role-match |
| `tests/test_*` connected-path tests (new) | test | event-driven | `test_nomination_run.py`, `test_nomination_tracer.py` | role-match |

**Expected unchanged:** `gate` (already calls `lease.require_job`, lines 101-103), `_nomination_queue.py`,
`_recovery_gate.py`, `route`. Do not edit `route.main`, `TRANSITIONS`, or `save_durable` (AST-pinned).
`scripts/factory-loop.py` changes only if RESEARCH open question 7 says so.

**Runtime artifacts, not source files:** activation witness (HOME), per-job version record and pause sidecar
(safety state), `factory/jobs/intake-status.json`.

## Pattern Assignments

### `job`: new operator commands (`intake`, `intake-next`, `admit`, `reject-intake`, `resume`, `hold`, `activate`)

**Analog:** `cmd_allow_new`, `job:2982-3003`. Order: command state, read approval, check every field against
current state, `start_action`, `use_approval`, act, `finish_action`.

```python
    from _safety_state import finish_action, start_action, use_approval

    state_root, safety_record = operator_command()
    with controller_refusals():
        approval = read_operator_approval(approval_path, safety_record, "allow-new", "job", "issue")
        require(approval["job"] == job_id, "allow-new approval names another job")
        ...
        home = state_root.parent
        started = start_action(home, "allow-new", subject=job_id, at=epoch_seconds(), fields=approval)
        use_approval(approval_path)
        allow_retired(state_root, job_id)
        finish_action(home, started, at=epoch_seconds())
```

`read_approval` (`_safety_state.py:245-264`) requires **exactly** `approved, action, repository_id, repository,
reason` plus `extra_keys`, owner-only, outside the checkout, and **at most 4096 bytes** (`MAX_BYTES`, line 33).
So `admit` must always carry `reopen_job` (null allowed), and its policy and acceptance objects must fit.

**Wiring into `main`** (`job:3077-3210`): commands get the lease automatically (`:3092-3107`). Add one `elif`
per command with an exact arity check (`:3195-3200`). A command whose first argument is an approval file or an
issue number, not a job id, goes in the exclusion set at `:3092`. `activate` must not require an activated record.

```python
        elif cmd == "abandon" and len(args) == 2:
            cmd_abandon(*args)
```

**Store wiring.** The test analog is `make_store` (`tests/nomination_fixtures.py:337-357`); the constructor is
`_nomination_store.py:254`. Production passes `claim_check=require_held`, `configured_concurrency`,
`genesis_check`, `claim_target`, then calls `configure_gate(store)` (`:979`). Only `activate` calls
`stamp_genesis` (`:297`). Import inside the function, as `nomination_gate` does (`job:1266`, `:1288`).

**Intake routing** uses `receive()` (`_nomination_queue.py:251-271`). Its event shape is at
`_nominated_runner.py:56-65`:

```python
    event = {"event": "issue_comment", "action": "created", "comment_id": comment_id,
             "repository_id": repository_id, "issue_number": issue, "actor_id": actor_id}
```

**Queue pass** is `wake_up` (`_nomination_queue.py:177-200`, loop `:203-240`). Three facts for the plan:
- `PassResult` does not return the record when the admitter answers `None` (it stops with `"no outcome"`).
  `intake-next` must capture the nomination inside its admitter closure.
- `_pass` catches only `NominationStoreError` and `ValidationError`. `job.Refused` (`job:108`) is neither, so it
  propagates out of the pass.
- `job` must not contain the names `PassNomination`, `_PassToken` or `register_pass_nonce`.

### `job`: `cmd_create` session admission

**Analog:** the runner admission path in the same function.

**Guard** (`job:1406-1415`). Add `session is None` to the first test; keep the bare-nomination refusal:
```python
    if nomination is not None and admission is None:
        raise Refused("a nomination is admitted only through the intake admission path")
    if admission is not None:
        run, action, grant = active_action(REPO, {"create"})
```

**Gate, settle, bind, publish** (`job:1459-1549`):
```python
        if nomination is not None:
            disposition = nomination_gate(nomination, number, admission[0]["action"])
            if disposition != "ADMITTED":
                return disposition
            admitted = True
    ...
    except Refused as exc:
        if admitted:
            settle_refused_admission(number, admission[0]["action"])
    ...
                job["nomination"] = nomination_bind(nomination, job_id)
    ...
        if nomination is not None:
            nomination_published(nomination)
        return job_id
```

**Traps: every `admission`-keyed branch needs a session equivalent.**

| Site | If left as is, on the session path |
|---|---|
| `unavailable()` `:1439-1442` | calls `die` (`SystemExit`), skips settle, record stays admitted-unpublished (O-20) |
| `:1460`, `:1485`, `:1525`, `:1542` `admission[0]["action"]` | `TypeError`. Use a fresh 32-hex id (`RUN_ID`; `_action_field`, `_nomination_store.py:170`) |
| `:1505-1549` bind, publish, `mark_published`, `return job_id` | skipped. The fall-through (`:1550-1553`) uses non-durable `save()` and returns `None`, which `wake_up` reads as "no outcome" |

So the session path must: bind, write with `save_durable` (`job:254`), call `nomination_published`, return the
job id, and set no `admission` key and no `accepted` stage. `save()` never calls `settle_nomination`; only
`save_durable` does (`:308-328`).

**Held-issue refusal** for `create <n>` and `create --nominated` follows the retired-issue check (`:1454-1457`):
```python
        waiting = sorted(name for name, record in retired.items()
                         if record["issue"] == int(number) and not record["allowed"])
        if waiting:
            unavailable(f"issue #{number} has abandoned job {waiting[0]}; "
```

### `job`: effects, continuation, hold, D-04

**Analog for every protected effect:** `cmd_publish`, `job:2086-2098`. Order: digest, `before`, durable
"started", send, read back, `confirm`.

```python
    push_digest = bind_digest("push", job["id"], {"head": candidate["head"], "branch": job["branch"],
                                                   "repository": repository})
    effect_checkpoint(job, "push", push_digest, "before")
    candidate["publication"] = "push-started"
    save_intent(job)
    git(job, "push", "origin", f"{candidate['head']}:refs/heads/{job['branch']}")
    published = git(job, "ls-remote", "--heads", "origin", f"refs/heads/{job['branch']}").stdout.split()
    require(len(published) == 2 and published[0] == candidate["head"], "...inspect before recovery")
    effect_checkpoint(job, "push", push_digest, "confirm")
```

- **Gap to close:** `cmd_merge_nominated` saves `merge = "ready-started"` (`:2165-2166`) before the `pr_ready`
  checkpoint (`:2171`). On a `before` refusal of a marked job, restore the not-sent state.
- **Read-back reconcile analog:** `cmd_reconcile` (`job:742-785`) sends nothing and confirms only on positive
  evidence. It refuses nominated jobs, so write a sibling for marked jobs; do not widen it.
- **Hold:** `running()` (`job:408-424`) already counts stage `approve`. Add `job["hold"]`, not a stage or a
  `needs-human` move.
- **D-04:** reuse `cmd_runner_check` (`job:1826-1880`; `blocked_checks_only` at `:1837`; started marker saved
  before `checks.sh`). Publish already re-verifies BLOCKED builds (`:2042-2043`). Add the marked-job
  `READY` refusal beside `builder_or_runner_snapshot` (`:1955`).
- Publish, merge, runner-check and model-call approvals are plain `json.loads(Path(...).read_text())`
  (`:2045-2048`), with no owner-only check. Use `read_approval` for new commands only; do not tighten the old ones
  for unmarked jobs.

### `job`: SAFE-01 refusals, abandon settle, status file

- **Queue skip** (`job:1641-1665`): add held issues the way retired ones are excluded (`excluded_issues`,
  `blocked[...] = ("skip", why)`).
- **Abandon:** `cmd_abandon` `:2852`, `retire_unrecorded_job` `:2929`. Configure the store there;
  `save_durable` then settles. The unreadable-job branch needs `reconcile` then `mark_job_terminal`
  (`_nomination_store.py:915`, `:671`).
- **Takeover spending:** `job:2737-2745` builds the gate with `registry=None` and passes `[]`. Pass paused marked
  jobs there; add no second takeover caller.
- **Status file:** atomic temporary-then-replace like `save` / `save_durable` (`job:243-305`), only when activated.
- **Extracted functions:** tests run `load, all_jobs, running, require_slot, cmd_queue, cmd_create, cmd_publish,
  main` and others in a hand-built namespace. Guard new code and import locally:
  `if lease is not None and lease.record["version"] == 2:` / `if "nomination" in job:`.

---

### `_safety_state.py` (activation record and witness)

**Read rule to extend** (`:36-37`, `:127-144`):
```python
RECORD_KEYS = frozenset({"version", "genesis_id", "repository_id", "repository", "created_at",
                         "comment_cutoff", "digest"})
    except FileNotFoundError:
        others = (home / STATE_DIRECTORY, home / LEDGER / LEDGER_MARKER, home / RESET_MARKER)
        raise StateError("partial" if any(map(os.path.lexists, others)) else "not set up") from None
    except (OSError, ValueError, ValidationError):
        raise StateError("unreadable") from None
    if not (isinstance(record, dict) and set(record) == RECORD_KEYS and record["version"] == 1
            and ... and record["digest"] == _digest({key: record[key] for key in RECORD_KEYS - {"digest"}})):
        raise StateError("unreadable")
```
Version 2 gets its own exact key set (adds `activated_at`). Version 1 behaviour stays. Add the witness to
`others` here and to `require_fresh` (`:182-192`). `StateError` takes only a member of `CATEGORIES` (`:42-44`);
anything else becomes "unreadable".

**Write order and durability** (`finish`, `:396-418`): everything else first, the record last, via
`open_directory` + `write_private(..., replace=False)`. Activation replaces the record (`replace=True`, as
`_controller_claim.py:352`). **Lock:** `with locked(exclusive=True):` (`:108-124`), as `cmd_state_setup` does
(`job:1333-1388`). Activation must not call `create_genesis` or contain `"genesis.json"`.

### `_controller_claim.py` (command lock to held claim)

**Analog:** the registration in `acquire`, `:359-372`:
```python
    token = (1 << 20) + secrets.randbits(40)
    try:
        os.lseek(fd, token, os.SEEK_SET)
    except OSError:
        os.close(fd)
        raise ClaimError("record unreadable") from None
    _HELD = {"pid": os.getpid(), "fd": fd, "state_root": os.path.abspath(state_root), "target": dict(target),
             "controller_id": controller_id, "epoch": new["epoch"], "identity": (metadata.st_dev, metadata.st_ino),
             "token": token}
```
The new function registers `os.dup(_COMMAND["fd"])` for the lock **owner** only (`_COMMAND["name"] == LOCK_NAME`;
see `command_lock`, `:719-766`), does not bump the epoch, and releases when the command ends (`reset_claim`,
`:301`). Leave `require_held` (`:375-403`) unchanged.

### `_nominated_comment.py` (listing, 404)

**Analog:** `Source._get`, `:55-67` (fixed argv, no shell, bounded, stderr discarded):
```python
        argv = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
        try:
            result = subprocess.run(argv, capture_output=True, check=False, timeout=TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            raise ValidationError("GitHub read failed") from None
        require(result.returncode == 0 and len(result.stdout) <= MAX_RESPONSE_BYTES, "GitHub read failed")
        ...
        require(isinstance(value, dict), "GitHub read failed")
```
A list method needs the same body with a list check and its own byte cap; keep `_get` as it is.
**404 status analog** (`_nominated_executor.py:66`), matched and never printed:
```python
            http = re.search(r"\(HTTP (\d{3})\)\s*$", result.stderr, re.MULTILINE)
```
**Login adapter:** `permission` (`:96-103`) needs `self.login`, set only by `get_comment` (`:89`). The adapter
(in `_nominated_runner`) sets the login recorded at receipt and raises `LookupError` for a 404.

### `_nomination_store.py` (O-08) and `_nomination_authority.py` (O-10)

**Store:** add a constructor keyword, default off, beside `genesis_check=None, claim_target=None` (`:254-255`);
no new public method. Change point in `admit` (`:624-634`):
```python
            same_issue = any(e["repository_id"] == nomination.repository_id and e["issue"] == nomination.issue
                             and e["disposition"] in NON_FINAL for e in entries.values())
            if same_issue or active_jobs(nomination.issue):
                ...
                return IGNORED_DUPLICATE
            full = capacity()
```
`promote_queued` (`:748`) must not be affected.

**Reasons:** extend `PAUSE_REASONS` (`:47-48`); `CATEGORIES` here and in `_effect_checkpoint` derive from it.
Add **no key** to the authority record. `pause` (`:401-412`) keeps the first reason:
```python
        def mutate(new):
            if not new["paused"]:
                new["paused"], new["pause_reason"] = True, reason
            return new
```
404 to "deleted" already works through `except LookupError` in `revalidate` (`:441`).

### `_effect_checkpoint.py` (unconfirmed pause, version check)

**Change point** (`_before`, `:247-252`), which refuses today without pausing:
```python
    stuck = [item for item, status in state["ledger"].items() if status in (STARTED, UNKNOWN)]
    if stuck:
        ...
        raise CheckpointRefused("unconfirmed effect")
```
Copy the pause-then-refuse shape used for eligibility (`:259-262`):
`authority.pause(job, reason, revision=state["revision"])` then `raise CheckpointRefused(...)`.
`configure(store, provider, reader, allowlist_check)` (`:171-173`) keeps its four arguments; `pin_check` is
optional. **Register** each new function that the AST scan flags in `CALL_SITES` (`:65`), with a written reason:
```python
    "job:cmd_candidate": {"status": "excluded", "reason": (
        "no remote effect: the merge constant is a candidate state key and every git call is local")},
```

### `_nominated_runner.py` (launch check, pins, runner refusal)

**Launch analog** (`check_launch_boundary`, `:918-922`):
```python
    if operation in ROLES and stage in {"before-role", "after-role"}:
        effect_checkpoint(job, "launch", digest, "before" if stage == "before-role" else "after")
```
The whole function (`:835-924`) needs a runner action binding, so write a sibling for marked jobs.

**Pins choke point** (`_ControllerLease.require_job`, `:260-280`): one `raise ControllerRefused("...")` per
condition, `abandon` exempt:
```python
        if not abandon and job.get("stage") == "abandoned":
            raise ControllerRefused("job is abandoned")
        if not abandon:
            self._require_not_retired(job)
```
**Runner refusal:** `_run_action` (`:1000-1011`) already splits on `expected.startswith("verify-")`; refuse other
steps there when activated, before `_perform_action`.

### `_nominated_validation.py`
Add newly reachable modules (for example `_nomination_queue.py`) to `_NOMINATION_CONNECTED` (`:67-68`), **not**
`CONTROLLER_FILES` (`:59`). `controller_names` (`:129`) adds them only for nomination-bound grants.

### `dispatch` (O-13)

**Analog** (`:43-51`). Add an `elif "nomination" in job:` branch; keep the function name and `"before-role"`:
```python
def role_launch_boundary(job, role, approval, stage, *, local_writes=None):
    require_unprotected_effect(REPO, job_id=job["id"], issue=job.get("issue"))
    ...
    if git_guard_active():
        from _nominated_runner import check_launch_boundary
        check_launch_boundary(REPO, role, stage, job_id=job["id"], approval=approval,
                              local_writes=local_writes)
```
The four calls are at `:305`, `:313`, `:355`, `:364`; the last is in a `finally`. Pass the session id as a new
keyword for the digest (`argv[argv.index("--session-id") + 1]`). Put `--deny-tool=shell` for marked builders
beside the `role_write_rule` insertion in `main` (`argv.insert(argv.index("-p"), ...)`); the flag is ASSUMED.

### `nominate` / `_proof_cli.py` (refuse after activation)

`bind_nomination` (`_nominated_runner.py:68`) is the refusal point; `nominate:19-28` already prints a
`ValidationError` and returns 1, so `nominate` itself may need no edit:
```python
    try:
        result = bind_nomination(args.grant, args.comment, args.allowlist)
    except ValidationError as exc:
        print(exc, file=sys.stderr)
        return 1
```
Note that `bind_nomination` turns every inner exception into `nomination refused: <category>`; place the
activation check outside that `try`. In `_proof_cli.py`, add the guard as the first precondition of
`GitHub.publish` (`:120-121`, beside `self.require_merge_policy()`).

### `factory/dashboard.html`

| Need | Copy from |
|---|---|
| Strict shape check of a fetched JSON file | `loadJobs` intent validation, `:541-579` |
| Escaping and links | `esc` `:306`, `link` `:400` |
| Comment URL regex | `nominator`, `:417-419` |
| Fetch and error state | `poll`, `:512-525` |

```js
    if (!['pending', 'published', 'unpublished', 'cancelled', 'abandoned'].includes(intent?.status) ||
        typeof id !== 'string' || !/^[0-9]{3,}-[a-z0-9-]+$/.test(id) ||
        !Number.isSafeInteger(intent.identity.issue) || intent.identity.issue <= 0 || ...
        ) throw new Error('Invalid intake admission state')
```
Unlike that throw, a bad status file shows UNKNOWN and keeps the job cards. Fetch it from `poll()` only; leave the
`snapshotPath` branch (`:833-840`) and `nominator` output alone. Queue rows carry no `data-job`.

### `.github/skills/factory/SKILL.md` and `README.md`

- `/factory single` text starts at `:31`; the command list is at `:25-29`.
- Add rows to the approvals table (`:529-545`): `| action | extra keys | command |`.
- Reuse its file procedure verbatim (`:555-560`): form first, `mktemp -d`, create, `chmod 600`, run at once,
  delete; one file per action.
- "Rules that always hold" (`:577`) is where the older-checkout and instruction-only limits go.
- SKILL.md is part of the per-job version pins: editing it pauses in-progress marked jobs.

### `tests/` (new fixtures and tests)

| Need | Analog |
|---|---|
| Temporary HOME with real `state-setup` and session | `tests/controller_fixtures.py:52-84` `hold_controller` |
| Claim straight after building a checkout | `controller_fixtures.py:87-98` `claim_after`; `test_nomination_tracer.py:60-64` |
| Temporary checkout copy | `tests/nomination_fixtures.py:576` `make_checkout` |
| Fake `gh` with `(HTTP 404)`, sanitized environment | `tests/test_nomination_run.py:82-119`, `:180-212` |
| Network and process guard | `test_nomination_run.py:122` `effect_guard` |
| Origin rewritten to a local repository | `controller_fixtures.py:24` `github_origin(push_url=...)` |
| Page script under node | `tests/test_operator_exits.py:982-1036` |

```python
        controller_fixtures.claim_after(self, self, "make_checkout", lambda: self.root, repository=REPOSITORY)
```

- **Do not use `ensure_claim` (`nomination_fixtures.py:408`) or `make_store` for activated tests.** They fill
  `_HELD` and stamp the store directly, so they would hide a broken claim bridge and broken wiring.
- `make_checkout` does not copy `.github/skills/`; version pins need `SKILL.md` there.
- `effect_guard` and the fake `gh` refuse push and all writes. The publish/merge tracer needs its own extended
  fake; do not loosen the existing one.
- Do not name tests `test_scenario_<spec slug>*` (counted by `tests/phase8_report.py`). Do not edit existing tests.

## Shared Patterns

### Fail closed
**Source:** `job:837` `require`, `job:108` `Refused`; `_validation_state.py:38-44` `ValidationError`,
`PreDispatchRefused`. Messages are fixed text ending in the next step ("inspect before recovery"). Re-raise with
`from None`; never include `gh` or `git` stderr. Domain modules carry a fixed category from a closed tuple
(`CheckpointRefused`, `_effect_checkpoint.py:126`; `StateError`, `_safety_state.py:47-57`).

### Session and command lock
**Source:** `gate:88-105`; `dispatch:main`. Take `controller_command`, re-read the job under the lock and compare,
then `lease.require_job`.
```python
    with ExitStack() as held:  # D-05: held for the whole gate
        lease = held.enter_context(controller_command(REPO, command="gate", environment=os.environ))
        ...
        lease.require_job(job, command="gate")
```

### Lock order
`acquire_creation_lock()` (`job:160`) refuses once any job lock is held. Take it before `load` or `resolve`.
Queue and `RecoveryGate` calls receive `creation_lock` as an argument.

### Inactive by default
**Source:** `_effect_checkpoint.py:200-201`, and `job:311`:
```python
    if not isinstance(job, dict) or "nomination" not in job:
        return None  # inactive: no store, provider or reader is touched
```
Key every new behaviour on the marker or the activation record. Function-local imports for Phase 8 modules.

### Child environment
**Source:** `dispatch:main` role launch. A role never receives `FACTORY_CONTROLLER` or
`FACTORY_CONTROLLER_COMMAND`. Only the lock owner can use the claim bridge, so run `dispatch`, `publish` and
`merge-nominated` directly, not as factory children.

### Durable private files
**Source:** `_validation_state.write_private` with `open_directory` / `read_regular(..., private=True)`
(`_safety_state.py:410-415`, `:261`). Use for the witness, version record and pause sidecar.

## No Analog Found

| Behaviour | File | Closest thing | Use instead |
|---|---|---|---|
| Paginated, completeness-checked GitHub listing | `_nominated_comment.py` | single-object `_get`; `sample_check_pages` (`job:65`, imported from `_nominated_evidence`; not read) | RESEARCH section 7 |
| Continue publish/merge after a pause between effects | `job` | `cmd_reconcile` (ordinary only) | RESEARCH section 6 |
| Claim bridge from a command lock | `_controller_claim.py` | `acquire` registration | RESEARCH section 2 and Code Examples |
| Per-job version record compared before each effect | `_nominated_runner.py` | `code_digest` (`_controller_claim.py:479`, `factory/bin` only) | RESEARCH section 5 |

## Metadata

**Analog search scope:** `factory/bin/`, `factory/dashboard.html`, `.github/skills/factory/`, `tests/`.
**Read depth:** targeted ranges. `_recovery_gate.py`, `_proof_cli.py` and most existing tests were searched or
sampled, not read in full. Test-conflict claims come from RESEARCH and were not re-checked here.
**Pattern extraction date:** 2026-12-31
