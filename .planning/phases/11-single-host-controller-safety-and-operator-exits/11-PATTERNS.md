# Phase 11: Single-Host Controller Safety and Operator Exits - Pattern Map

**Mapped:** 2026-12-30, at `f84e635`
**Files analyzed:** 33 (19 product and text, 11 existing tests, 3 new tests)
**Analogs found:** 33 / 33 (some behaviours inside them have none; see "No Analog Found")

All analog paths are git-tracked. Excerpts were read, not executed. Excerpts marked "shortened" omit lines.
New command, field, category and test file names are suggestions (CONTEXT discretion). RESEARCH open questions
4 to 12 are proposals, not maintainer decisions.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `factory/bin/_controller_claim.py` | service | file-I/O | own `acquire`, `clear_shared_pause` | exact |
| `factory/bin/_safety_state.py` | utility | file-I/O | own reset approval and `finish` | exact |
| `factory/bin/_retry_budget.py` | service | file-I/O | own `RetryBudget.take` | exact |
| `factory/bin/job` | controller | request-response, CRUD | own `cmd_publish`, `cmd_state_setup`, `cmd_record_verified_merge` | exact / partial |
| `factory/bin/gate` | middleware (boundary) | request-response | own refusal blocks in `gate()` | role-match |
| `factory/bin/dispatch` | middleware (boundary) | request-response | own `role_launch_boundary` | exact |
| `factory/bin/route` | utility | request-response | own `LOCK_FD` forwarding | exact |
| `factory/bin/_nominated_runner.py` | service | event-driven | `require_nomination` | exact |
| `factory/bin/_nominated_executor.py` | service | request-response | own `command` (`pass_fds`) | exact |
| `factory/bin/_nominated_validation.py` | config, service | request-response | own pin lists, `execute_command` | exact |
| `factory/bin/_effect_checkpoint.py` | config (registry) | transform | `CALL_SITES` entries | exact |
| `factory/bin/_intake_admission.py` | model (lifecycle) | CRUD | `_lifecycle` `cancelled` branch | exact |
| `factory/bin/_nomination_store.py` | model | CRUD | `TERMINAL_STAGES` | exact |
| `factory/bin/_recovery_gate.py` (docstring only) | service | event-driven | n/a | exact |
| `factory/bin/_dashboard_proof.py` | config | transform | `STAGES` | exact |
| `factory/dashboard.html` | component | transform | `cancelled` / `rejected` handling | exact |
| `.github/skills/factory/SKILL.md` | config (instructions) | event-driven | "Safety state" section | exact |
| `.github/agents/factory-builder.agent.md` | config (instructions) | request-response | "Commit, push, PR" section | exact |
| `README.md` | docs | n/a | "Safety state" section | exact |
| `tests/test_retry_budget.py` (D-11) | test | n/a | same test, lines 208-229 | exact |
| `tests/test_safety_defects.py` (D-16) | test | n/a | same test, lines 771-788 | exact |
| `tests/test_safety_state.py` (D-17, D-10) | test | n/a | same test, lines 768-778 | exact |
| `tests/test_factory.py`, `test_nominated_integration.py`, `test_nomination_run.py`, `test_nomination_tracer.py`, `test_capacity_safety.py`, `test_disposition_integration_offline.py`, `test_nominated_runner.py`, `test_nominated_grant.py` (D-10, setup only) | test | n/a | `SafetyStateTestCase` | role-match |
| `tests/test_controller_session.py` (new) | test | file-I/O | `tests/test_controller_claim.py`, `tests/test_state_lock_semantics.py` | role-match |
| `tests/test_write_recovery.py` (new) | test | CRUD | `tests/test_factory.py` `LocalFactoryTests` | role-match |
| `tests/test_operator_exits.py` (new) | test | request-response | `tests/test_safety_state.py` | role-match |

`test_nominated_grant.py` and more of the runner classes need setup only if the runner checks at `_run_action`.

## Pattern Assignments

### `factory/bin/_controller_claim.py` (session claim, command lock, release, clear barrier)

**Imports** (lines 49-60): stdlib, lower-ranked modules only. No `environ`, `subprocess` or wall clock
(`clock` is injected). The environment is read at the command boundary, outside this module.

**Refusal categories** (lines 94-106). The set is closed: add new categories here, or they silently become
`record unreadable`.
```python
class ClaimError(Exception):
    def __init__(self, category):
        if category not in CATEGORIES:
            category = "record unreadable"
        super().__init__(f"controller claim refused: {category}")
        self.category = category
```

**Lock and epoch** (`acquire`, lines 265-325). Use for session start and takeover only, never per command:
```python
fd = os.open(LOCK_NAME, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
...
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise ClaimError("contended") from None
record = _read_record(directory, target)  # re-read under the lock
...
new = {**record, "controller_id": controller_id, "epoch": record["epoch"] + 1, "acquired_at": now}
write_private(directory, RECORD_NAME, _encode(new), replace=True)
```

**Record shape is closed** (lines 73-75, 131-143). `_valid_record` accepts exactly two key sets:
```python
set(record) in (RECORD_KEYS, RECORD_KEYS | RECORD_OPTIONAL_KEYS)
...
if record["epoch"] == 0:
    return record["controller_id"] is None and record["acquired_at"] is None
return (isinstance(record["controller_id"], str) and CONTROLLER_ID.fullmatch(...)
```
- Checkout, released and pin fields need this check changed, keeping old records valid.
- Release cannot set `controller_id` to None once `epoch > 0`; use a separate released field.
- The record is capped at `MAX_BYTES = 4096`. `acquire` carries extra fields over (`{**record, ...}`).

**Adopting an inherited descriptor:** `_verify_held_descriptor` (lines 373-414) uses the file offset as the
ownership marker. A child reads it with `os.lseek(fd, 0, os.SEEK_CUR)` and never sets it.

**Clear** (`clear_shared_pause`, lines 551-589): extend for `clear_barrier` (it never removes pending files or
restores mode 0).
```python
lock = os.open(SHARED_PAUSE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory)
fcntl.flock(lock, fcntl.LOCK_EX)
record = _read_shared_barrier(directory)   # strict reader, fresh, under the lock
...
allowed = may_clear(dict(record)) is True  # any exception means False
...
os.unlink(SHARED_PAUSE_NAME, dir_fd=directory)
os.fsync(directory)
```

**Pitfalls:** `initialize` (207-236) recreates a deleted record, so write a witness first (below).
`report_failure` (592): shared scope only for ordinary jobs. `may_progress` (689) returns True for unmarked jobs,
so D-07 uses `shared_pause_state` (528). The module docstring ("No command clears a barrier", "no production code
builds this module today") becomes false and must be updated.

### `factory/bin/_safety_state.py` (generic approval reader, event writer)

**Approval validation** (`read_reset_approval`, lines 186-205): closed key set, owner-only, outside the checkout.
```python
_require_outside(root, path)
with open_directory(path.parent) as directory:
    approval = json.loads(read_regular(directory, path.name, MAX_BYTES, private=True))
...
if not (isinstance(approval, dict) and set(approval) == APPROVAL_KEYS
        and approval["approved"] is True and approval["no_factory_process_running"] is True
        and approval["action"] == "state-reset"
        ...
        and isinstance(approval["reason"], str) and approval["reason"].strip()
        and len(approval["reason"]) <= 500):
    raise StateError("approval invalid")
```
**Single use** (`use_reset_approval`, 208-219): consume before acting.
```python
os.unlink(path)
_sync(path.parent)
```
**Event record** (inside `finish`):
```python
with open_directory(state / EVENTS) as handle:
    write_private(handle, f"e-{event_fields['at']}-{uuid.uuid4().hex}.json",
                  _encode({"version": 1, **event_fields}), replace=False)
```
`tests/test_safety_state.py:794` runs `offline_violations` on this file. State setup must still leave exactly
`events` and `genesis` (test lines 118-124).

### `factory/bin/_retry_budget.py` (ordinary-job entry)

**Analog:** `take`, lines 131-185. Keep the order: lock, read, limit, witness, then durable count.
```python
lock = os.open(f".b-{job_id}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
fcntl.flock(lock, fcntl.LOCK_EX)
data = self._read(handle, job_id)
count = data["retries"].get(effect, 0)
if count >= self.retry_limit:
    raise RetryError("retry limit reached")
data["retries"][effect] = count + 1
record_witness(self.state_root, f"b-{job_id}")  # before the count: a lost count is refused
write_private(handle, f"b-{job_id}.json", (json.dumps(data, sort_keys=True) + "\n").encode(), replace=True)
```
`_missing` (102-106) refuses a witnessed but absent count. The ordinary entry needs no authority or registry and
leaves existing behaviour unchanged. The "UNWIRED" docstring becomes false.

### `factory/bin/job`

**Boundary check** goes in `main()` (line 2027), not in `cmd_create`, `advance` or `resolve_for_effect`.
Several tests run AST copies of `job` functions, so use function-local imports and convert errors to `Refused`.

**Command body** (`cmd_state_setup`, lines 1062-1094, shortened): the model for new `controller-*`, `clear-pause`,
`abandon` and `allow-new` commands.
```python
def cmd_state_setup(repository_id, repository, *, approval=None):
    import time
    from _safety_state import (StateError, ...)
    require(type(repository_id) is int and repository_id > 0, "repository id must be a positive integer")
    try:
        with locked(exclusive=True):
            ...
    except (StateError, GenesisError) as exc:
        raise Refused(str(exc)) from None
```
`main` catches only `(Refused, ValueError, ValidationError)` and `OSError`. `ClaimError`, `StateError` and
`RetryError` would escape unless converted.

**Argument dispatch** (in `main`): exact arity per command, else `die("bad arguments: ...")`.
```python
elif cmd == "record-verified-merge" and len(args) == 2:
    cmd_record_verified_merge(effect(), args[1])
```

**Safety-state gate** (`require_safety_state`, 1097-1107): call `require_state(REPO, repository_id,
verify_genesis=verify)` before building any Phase 8 module.

**Write intent, send, confirm (D-08)** (`cmd_publish`, 1687-1771):
```python
candidate["publication"] = "push-started"
save_intent(job)                              # durable, before the call
git(job, "push", "origin", f"{candidate['head']}:refs/heads/{job['branch']}")
published = git(job, "ls-remote", "--heads", "origin", f"refs/heads/{job['branch']}").stdout.split()
require(len(published) == 2 and published[0] == candidate["head"],
        "pushed candidate head is unconfirmed; inspect before recovery")
...
candidate["publication"] = "confirmed"
save_confirmation(job)
```
- Use `save_intent` / `save_confirmation` (318-325). Plain `save` (230) is not durable for ordinary jobs.
- Sites to cover: `advance` (767-951: comments, labels, `pr close`, `pr ready`, branch delete) and `cmd_merge`
  (1394-1435). `advance` mutates the job or renames files before some writes: persist the pre-transition record.
- Pending-operation refusal: extend the `unconfirmed_operation` / `require_confirmed_outcome` pair (365-385),
  which returns None for ordinary jobs today. Do not reuse `candidate`.

**Read-back reconcile** (`cmd_record_verified_merge`, 1858-1895): "Persist an observed GitHub outcome; never
initiate a remote operation." Require every observed field to match, be idempotent if already confirmed, then
`save_confirmation`. An "absent" read-back stays UNKNOWN.

**Small state-changing command** (`cmd_park_check`, 1917-1925): `require(...)` preconditions, set `stage` and
reason, save, print `f"{job['id']}: needs-human"`. Use for `abandon`, but save durably, call `resolve` (not
`resolve_for_effect`) and do no GitHub write.

**Locks:** `load` (178-227) holds a per-job non-blocking flock; `acquire_creation_lock` (147-175) must be taken
before any job lock (`cmd_retry`, 1928-1965, shows releasing and reacquiring).

**`abandoned` stage, change together:**

| Place | Current |
|---|---|
| `job:88` | `TERMINAL = {"merged", "rejected", "cancelled"}` (not added to `TRANSITIONS`) |
| `job:291` | `if job.get("stage") in {"merged", "rejected"}: settle_nomination(job)` |
| `_nomination_store.py:47` | `TERMINAL_STAGES = ("merged", "rejected", "cancelled")` |
| `_intake_admission.py:175-205` | `_lifecycle` stage sets |
| `_dashboard_proof.py:31-32` | `STAGES` |
| `dashboard.html:299, 442-449` | Done column stages and flags |

**Queue (D-14)** (`cmd_queue`, 1335-1391): add a branch beside `rejected`; unnamed stages fall into `resume`.
```python
elif j["stage"] == "rejected":
    other_rows.append(("skip", n, j["id"], j["stage"], f"rejected; delete factory/jobs/{j['id']} to retry"))
```
A row with a pending write becomes `hold` (see the `pending` intake rows) and must not be advanced at the top of
the queue. `cmd_create` (1110) refuses any existing job for an issue, and `resolve` (426-436) refuses multiple
jobs: both must handle an allowed-new abandoned job.

**Retired identities:** `next_job_id` (959-963) sees only local folders and `retired_job_numbers`.

**Target check (D-06):** `origin_repository` (1625-1630) is the URL match to copy, but it uses
`git remote get-url`, which expands `insteadOf`. RESEARCH pitfall 6 wants `git config --get remote.origin.url`.

**Merge nesting:** `cmd_merge` runs `gate` with `subprocess.run` and no `pass_fds`, and treats any non-zero exit
as a gate failure that moves the job to `needs-human`. It must pass the command-lock descriptor.

**Takeover (D-02, D-16):** the one caller uses `RecoveryGate.take_over_or_release(controller_id, jobs, run_path)`
(`_recovery_gate.py:296-317`), with `jobs=[]` and a controller run record that `locked_run` can read
(`_validation_state.py:454-480`). Do not call `take_over` directly. Its docstring "nothing calls this" changes.

### `factory/bin/dispatch` and `factory/bin/gate`

**Lazy call into the runner** (`dispatch:43-51`). The new claim wrapper copies the import but must sit
**outside** the `git_guard_active()` condition (D-05), before the ACP probe:
```python
if git_guard_active():
    from _nominated_runner import check_launch_boundary
    check_launch_boundary(REPO, role, stage, job_id=job["id"], approval=approval, local_writes=local_writes)
```
`dispatch` exits through `except (Blocked, OSError, ValueError, KeyError, TypeError, ValidationError)`, so raise
one of these. The ordinary launch (`subprocess.run(argv, cwd=REPO)`) inherits the whole environment: strip the
token and descriptor variables there and for the probe.

**Gate refusal form** (`gate()`, lines 71-92):
```python
try:
    require_worker(REPO, FACTORY / "jobs", job, {"committed-gate", "runner-before"})
except (OSError, ValueError, ValidationError):
    die("admitted job checks require a confirmed active controller action")
```
`check_environment` (`_config.py:109-112`) already keeps other variables out of `checks.sh`.

### `factory/bin/route`, `_nominated_executor.py`, `_nominated_validation.py` (descriptor forwarding)

**Analog** (`route`, lines 40-45); forward the controller descriptor the same way to both `job` calls:
```python
descriptor = os.environ.get(LOCK_FD)
if descriptor is not None and not (descriptor.isascii() and descriptor.isdecimal() and len(descriptor) < 8):
    sys.exit("route: invalid controller lock reference")
options = {"pass_fds": (int(descriptor),)} if descriptor is not None else {}
```
`_nominated_executor.command` (27-42) passes only `LOCK_FD`; `execute_command`
(`_nominated_validation.py:407-414`) passes none and carries `record-verified-merge`.

**Verifying an inherited lock** (`_intake_admission._require_action_lock`, 253-282): check digits, `fstat` the
descriptor, compare `st_dev`/`st_ino` with a fresh open of the lock file, check owner and mode, and require that a
second descriptor gets `BlockingIOError`.

**Pins** (`_nominated_validation.py:59-72`): add `_controller_claim.py` and its imports to the two
`NOMINATION_*` tuples only; `test_runs_without_nomination_read_no_comment` fixes the other sets. For the combined
digest in the claim record, reuse `file_evidence` (119-123) and `_proof.evidence_digest`.

### `factory/bin/_nominated_runner.py` (runner checks, wrapper)

**Analog** (`require_nomination`, 127-163): local import, fixed message, `PreDispatchRefused`.
```python
try:
    require_newer(require_state(root, block["repository_id"], verify_genesis=verify), block["created_at"])
except StateError as exc:
    ...
    raise PreDispatchRefused(f"nomination check refused: {exc}; transition not dispatched") from None
```
Call it in `_run_action` (640) after the `require_nomination` step, inside the same `try`, keeping existing
refusal texts first. Exempt `verify-*`; do not reuse `NOMINATION_READ_ONLY`. A target check for `nominate` can
live behind `bind_nomination` (68).

### `factory/bin/_effect_checkpoint.py`

A new function containing `gh`/`git`/`run` plus a write word needs a `CALL_SITES` entry (line 65); stale
entries fail too.
```python
"job:cmd_merge": {"status": "excluded", "reason": (
    "the v0.1 merge path; it refuses every nominated job in its first statement, ...")},
```

### Instructions: `SKILL.md`, `factory-builder.agent.md`, `README.md`

Copy the tone of SKILL.md "Safety state (nomination runs)" (lines 422-435): run only after a form approval, write
the approval file only from that answer, delete it if unused, stop and report the category, never edit state files.
Rename the section: every run now needs state. Add: prefix the token on every command, never put it in an agent
prompt, run the check before each spawn and before the orchestrator's or builder's own GitHub writes, retry
"busy", release at a clean finish. State the D-05 limit.

## Existing Test Edits (exact edits shown at plan review; nothing before Gate A)

- **D-11** (`test_retry_budget.py:221-223`): the loop asserting `references(...) == []` must allow exactly `job`.
- **D-16** (`test_safety_defects.py:780-781`):
  `self.assertEqual(uses, {"_recovery_gate.py": [("take_over_or_release", "take_over")]})` gains exactly one caller.
- **D-17** (`test_safety_state.py:768-778`): copy `assert_next_effect_refused` / `assertRaisesRegex` style from
  the same class (line 631 onward).

**D-10 setup analog** (`test_safety_state.py:52-91`, shortened):
```python
environment = patch.dict(os.environ, {"HOME": str(self.home)})
environment.start()
self.addCleanup(environment.stop)
self.assertTrue(Path.home().is_relative_to(self.tools))  # never the operator's HOME
...
result = self.command("state-setup", REPOSITORY_ID, REPOSITORY, at=at, root=root)
self.assertEqual(result.returncode, 0, result.stderr)
```
- `LocalFactoryTests.setUp` (`test_factory.py:61-94`) has no HOME patch today. Add it before setup and claim.
- `test_nomination_run.py:180-212` builds its environment from scratch with `clear=True` and runs setup at epoch 1;
  add the claim step there.
- Tests that clear the environment inside the body need in-process session adoption, filled in `setUp`.

## New Tests

**In-process claim tests** (`test_controller_claim.py:97-119`): reset module state before and after, temporary
root, injected clock, offline guard.
```python
_controller_claim.reset_claim()
self.addCleanup(_controller_claim.reset_claim)
temp = tempfile.TemporaryDirectory()
self.addCleanup(temp.cleanup)
guard = offline_effect_guard()
guard.__enter__()
self.addCleanup(guard.__exit__, None, None, None)
```
Assert the category (`self.assertEqual(caught.exception.category, category)`).

**Inherited descriptors (O-17):** `scripts/check-lock-semantics.py:83-152` (`child(..., pass_fds=...)`,
`inherited_descriptor_keeps_lock`), tested by `tests/test_state_lock_semantics.py`. Add a probe for "child
re-requests on the inherited descriptor" if it is relied on.

**Write and queue tests:** `LocalFactoryTests` loads `job` with `runpy` and replaces `gh`, `gh_json`,
`fetch_issue` and `operator` with mocks, against a local bare origin.

## Shared Patterns

| Concern | Source | Apply to |
|---|---|---|
| Fail closed with a fixed category, never raw errors | `StateError` (`_safety_state.py:42-52`), `ClaimError` | all new refusals |
| `require(cond, msg)` and `Refused` | `job:95, 619` | every `job` command |
| Safe directory open, owner-only atomic writes | `open_directory`, `read_regular`, `write_private` (`_validation_state.py:365-420`); `write_private(..., replace=False)` for create-once | every state file |
| Lost state is not fresh state | `record_witness`, `witness_present` (`_nomination_authority.py:91-115`) | claim record, retry counts, retired identities |
| Non-blocking lock, "busy" refusal | `_safety_state.locked` (98-115) | command lock |
| Token compare | `hmac.compare_digest` (used at `_nomination_store.py:971`); `secrets.token_hex` | session token |
| Lazy imports of Phase 8 modules | `cmd_publish`, `cmd_state_setup` | `job`, `dispatch`, `gate` |
| Import boundary | only `job` and `_nominated_runner` import Phase 8 modules from outside | `gate` and `dispatch` go through the runner |

## No Analog Found

| Behaviour | Role | Reason | Use instead |
|---|---|---|---|
| Session token issued once, adopted in-process and by children | service | the claim is held by one process today | RESEARCH Q1 and Code Examples (assumed, untested) |
| Abandon (free slot and issue, retire identities) | controller | Phase 8 built none; its modules may not define it | RESEARCH Q4 |
| Read-back of label and comment writes | controller | only push, PR and merge are read back today | RESEARCH Q3 |
| D-09 takeover check of `build.md`, remote head and PR | controller | parts exist in `advance` `build → gate` (`job:767-951`), no takeover path | RESEARCH Q4 |

## Metadata

**Analog search scope:** `factory/`, `scripts/`, `tests/`, `.github/`, `README.md`
**Read:** targeted ranges of the files cited; line numbers valid until `factory/bin/` or `tests/` change
**Not run:** no test or probe
