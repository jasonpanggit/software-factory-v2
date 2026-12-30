# Phase 10: Durable Safety State and Known Defects - Pattern Map

**Mapped:** 2026-12-30 (static reading only; no test or factory command was run)
**Inputs:** 10-CONTEXT.md, ROADMAP.md, 08-OPEN-ITEMS.md, factory-python instructions. No RESEARCH.md.
**Files analyzed:** 13 (9 product, 4 test), plus 1 planning record
**Analogs found:** 13 / 13 product and test files; some mechanisms inside them are listed under "No Analog Found"

New file and command names below are **proposals** (the agent's discretion in CONTEXT.md). Statements that a change
"would break" a test are inferences from reading the code, not test results.

## Read first: conflicts and structural limits

| # | Constraint | Consequence for the plan |
|---|------------|--------------------------|
| K1 | **O-05 "failed step does not leave the claim held" conflicts with a test.** `test_recovery_gate.py:471-481` makes `spend_epoch` fail inside `take_over`, then expects blocker `exclusion not established`. If `_take` releases the claim, `claim not held` sorts first in `BLOCKERS` and is reported instead. | Not approved to change. Release in a caller outside `take_over` (no production caller exists), or ask the maintainer. |
| K2 | **O-05 reconcile-only holder.** Tests expect `take_over` to establish and a later `resume` to dispatch (`:344-393`, `:395-431`, `:433-467`). | A module-level reconcile-only state needing a new upgrade step would likely break them. "Takeover not enabled on the live path" (ROADMAP) is the option that fits. |
| K3 | **O-06 vs fail-closed pause.** `test_scenario_genesis_loss` (`test_state_genesis.py:240`, "real-pause" subtest) deletes genesis, then requires `report_failure` to pause the job's authority. | `pause` (and `_conflict`) must still write after genesis loss. Guard `_initialise`, `begin_effect`, settle and supersede, not `_open`, `load` or `pause`. |
| K4 | **Where setup can live.** Only `job` and `_nominated_runner` may import Phase 8 modules. The genesis and import scans read only `*.py` and `job`. | Put setup and reset in `factory/bin/job`. A new extensionless script would be unscanned, which ROADMAP rejects. A new helper `.py` cannot import `_state_genesis`. |
| K5 | **`_state_genesis` public surface is pinned** to `GenesisError, check_consistency, check_loss, create_genesis, verify` (`test_state_genesis.py:316-320`). `create_genesis` must leave only `genesis/` under the state root (`:99-112`). | No new public function there. The setup caller writes the existence record, not `create_genesis`. |
| K6 | **Names the genesis scan flags:** the strings `"create_genesis"` and `"genesis.json"` anywhere in `factory/bin`. | A new helper must not build the genesis path itself. `job` calls `verify`. |
| K7 | **HOME.** `Path.home()` follows `$HOME`, and `test_nomination_run.py:997-998` relies on that. | Use `Path.home()` as the ledger does. A `pwd`-based lookup would make tests write to the operator's real HOME. State this as a limit of D-01. |
| K8 | **The existence record covers the ledger directory, not its entries.** `test_a_used_comment_cannot_create_a_second_job` deletes an entry, then expects later claims to proceed. | No entry count or manifest. No sticky "stopped" flag after a transient fsync failure: the test expects the next attempt to run. |
| K9 | **Ledger refusal texts are pinned:** `nomination ledger is unavailable`, `this comment may now be used up`, `nomination comment was already used`. | Map state-check and fsync errors on the claim path to these texts. |
| K10 | **Superseded 2026-12-30 by 10-01: setup does set a cutoff, and the D-08 step runs setup at epoch 1. Follow the plan.** Original: **Setup sets no cutoff.** The test comment is dated 2026-12-29T08:00Z and is admitted after setup. | Only reset (D-05) records a "refuse older comments" time. |
| K11 | **Ordinary runs are pinned:** exact `controller_names` and `factory_files` (`test_nomination_run.py:1390-1423`). | Add new modules to `NOMINATION_*` lists only; import lazily inside the nomination branch; require no state for ordinary runs (Phase 11). |
| K12 | **`job` functions are extracted by AST** into small namespaces (`test_capacity_safety.py:28-77`, `test_disposition_integration_offline.py`). | New globals in `running`, `require_slot`, `cmd_create`, `save_durable` or `main` must be reached only for marked or nomination jobs. |
| K13 | **Store surface is pinned:** every public `NominationStore` method is classified (`test_state_genesis.py:665`). | Add no public store method. Use `verified_genesis_id()`. |
| K14 | **Constructors create directories** and many tests rely on it on fresh temporary roots (`NominationStore`, authority, claim, fence, gate). | Do not make constructors require an existence record. Enforce at production wiring and by injected check. |
| K15 | **Shared pause record keys are asserted exactly** (`test_controller_claim.py:835`). | An O-24 barrier needs a separate file, not a new key. |
| K16 | **`check_consistency` families are fixed**, and its "hazard" subtest expects a lone authority-file loss to return `ok` (`test_state_genesis.py:351`). | Detect O-04 in `authority.load`; do not add a family or a finding. |
| K17 | Phase 8 function names containing `abandon`, `reset_attempt`, `reset_counter`, `release_slot` are refused (`test_recovery_gate.py:940-955`). `_retry_budget` may have no consumer. | Name reset code accordingly, in `job`. |

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `factory/bin/_safety_state.py` (new): fixed HOME directory, existence record, event log, reset cutoff | model / utility | file-I/O | `_state_genesis.py` + `_nominated_ledger.py` | exact |
| `factory/bin/job` (setup, reset, state check, O-23, O-25) | controller | request-response | own `cmd_create`, `blocks_new_nomination` | exact |
| `factory/bin/_nominated_ledger.py` (no self-init, cutoff) | store | file-I/O | `_controller_claim.initialize` / `_read_record` (create vs read split) | exact |
| `factory/bin/_state_genesis.py` (header text only, if at all) | model | file-I/O | itself | exact |
| `factory/bin/_nomination_authority.py` (O-04, O-06) | store | CRUD | own `m-<job>.json` marker; store `_require_genesis` | exact |
| `factory/bin/_controller_claim.py` (O-24, O-19 lock modes) | service | event-driven | `_recovery_gate._update` (marker before write) | role-match |
| `factory/bin/_recovery_gate.py` (O-19; O-05 per K1, K2) | service | file-I/O | `_controller_claim` optional header | exact |
| `factory/bin/_retry_budget.py` (O-19) | service | file-I/O | same as above | exact |
| `factory/bin/_nominated_validation.py` (pins) | config | transform | `NOMINATION_*_FILES` | exact |
| `tests/test_state_genesis.py` (D-07 only) | test | - | itself | exact |
| `tests/test_nomination_run.py` (D-08, setup only) | test | - | `command()` / `nominate()` helpers | exact |
| `tests/test_safety_state.py` (new; state and defect proofs) | test | file-I/O | `tests/test_state_genesis.py` | role-match |
| `tests/test_state_lock_semantics.py` (new; O-17) | test | event-driven | `tests/test_disposition_lock_semantics.py` | exact |
| O-17 recorded check, in the phase directory | record | - | planning instructions ("command and result") | no code analog |

## Pattern Assignments

### `factory/bin/_safety_state.py` (model, file-I/O)

**Analog:** `factory/bin/_state_genesis.py`. The module must not match `PHASE8_NAME`
(`_nomination_*`, `_effect_*`, etc.) and must import no Phase 8 module (K4). Import `_validation_state` only:

```python
from _validation_state import GENESIS_ID, ValidationError, open_directory, read_regular, write_private
```

**Fixed refusal categories** (`_state_genesis.py`):
```python
CATEGORIES = ("already exists", "absent", "unreadable", "target mismatch", "invalid argument", "pause failed")

class GenesisError(Exception):
    """Genesis was refused or cannot be trusted; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "unreadable"
        super().__init__(f"state genesis refused: {category}")
        self.category = category
```

**Explicit exclusive create, injected clock, digest** (`_state_genesis.py:96-126`):
```python
    body = {"version": 1, "genesis_id": genesis_id, "repository_id": target["repository_id"],
            "repository": target["repository"], "created_at": now}
    record = {**body, "digest": _digest(body)}
    try:
        _directory_path(state_root).mkdir(mode=0o700, parents=True, exist_ok=True)
        with open_directory(_directory_path(state_root)) as directory:
            metadata = os.fstat(directory)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise GenesisError("unreadable")
            try:
                write_private(directory, RECORD_NAME, _encode(record), replace=False)
            except FileExistsError:
                raise GenesisError("already exists") from None
    except (OSError, ValidationError):
        raise GenesisError("unreadable") from None
```

**Read that never creates or repairs** (`_state_genesis.py:129-150`):
```python
    try:
        with open_directory(_directory_path(state_root)) as directory:
            metadata = os.fstat(directory)
            if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise GenesisError("unreadable")
            record = json.loads(read_regular(directory, RECORD_NAME, MAX_BYTES, private=True))
    except FileNotFoundError:
        raise GenesisError("absent") from None
    except (OSError, ValueError, ValidationError):
        raise GenesisError("unreadable") from None
```

**HOME anchoring, outside-checkout check, durable parent** (`_nominated_ledger.py:19-26`):
```python
        directory = Path.home().resolve(strict=True) / LEDGER
        require(not directory.resolve().is_relative_to(Path(root).resolve()), "ledger is inside the checkout")
        directory.mkdir(mode=0o700, exist_ok=True)
        # An entry is durable only if the directory's own name is.
        with open_directory(directory.parent) as handle:
            os.fsync(handle)
```
Keep the outside-checkout `require` for the state directory and second record. With several checkouts it only
proves "outside this one"; no existing code checks all checkouts.

**Event log (setup, reset):** one exclusive, owner-only file per event, as ledger entries are written
(`write_private(..., replace=False)`).

**Partial initialization:** genesis, existence record and ledger are three writes. Every partial combination
must read as stopped. Setup must **adopt an existing ledger** without touching its entries (an operator ledger
may already exist; I did not read HOME).

**Open design point:** genesis names one target, but ledger entries are keyed by `repository_id`. Setup needs
the target as arguments (no network call); settle what a second repository does.

### `factory/bin/job` (controller, request-response)

**Conventions:** `cmd_*` handlers, `Refused`, `require(cond, msg)`, usage lines in the module docstring,
dispatch in `main` (`:1971`).

**Dispatch exclusion** (`:1981`): a new command with arguments reaches `require_unprotected_effect` unless added:
```python
        if cmd not in {"queue", "create", "summary"} and args:
            subject = args[0]
            require_unprotected_effect(REPO, issue=int(subject) if subject.isdigit() else None,
                                       job_id=None if subject.isdigit() else subject)
```

**State check goes before the claim; lazy import, pre-dispatch refusal** (`:1171-1180`):
```python
        if "nomination" in grant:
            from _nominated_ledger import claim  # nomination path only

            # The last step that can refuse: once publish() starts, the outcome may be uncertain.
            try:
                claim(REPO, grant["nomination"], run["id"], job_id)
            except ValidationError as exc:
                if admitted:
                    settle_refused_admission(number, admission[0]["action"])
                raise PreDispatchRefused(str(exc)) from exc
```
`GenesisError` is not a `ValidationError`; convert it here. The comment time for the reset cutoff is
`grant["nomination"]["created_at"]` (epoch integer).

**Setup caller:** `from _state_genesis import create_genesis` inside the one setup function, and nowhere else.

**O-23** (`:385-406`): `running` trusts the visible stage:
```python
        if stage not in TERMINAL | WAITING:
            busy.append(job)
```
Reuse the durability test in `blocks_new_nomination` (`:973-987`) for **marked terminal jobs only**:
```python
    from _nomination_store import read_durable_job  # marked jobs only; legacy jobs never reach this
    try:
        if read_durable_job(JOBS, job["id"]) != job:
            return True
        return job["stage"] == "cancelled" and publication(JOBS, job)["effect"] != "cancelled"
    except (ValidationError, OSError, ValueError, KeyError, TypeError):
        return True
```
Call it only when `"nomination" in job and stage in TERMINAL` (unmarked terminal jobs return True there, and
the AST namespaces do not define it).

**O-25** (`:1215-1231`): widen only this handler to all ordinary exceptions, keeping the marked/unmarked split:
```python
    from _nomination_store import NominationStoreError, gate_store
    try:
        gate_store().reconcile(creation_lock=_creation_lock, issue=expected["issue"], action=expected["action"])
    except (NominationStoreError, ValidationError, OSError) as exc:
        if job is not None:
            raise Refused("nomination record cannot be reconciled; inspect before recovery") from exc
```
Precedent for "any failure is categorized": `_controller_claim.report_failure`'s `except Exception` around
`store.active_bound_jobs()` (`:537-545`).

### `factory/bin/_nominated_ledger.py` (store, file-I/O)

Replace `mkdir(..., exist_ok=True)` with a read that refuses when missing. **Analog:**
`_controller_claim.py` `initialize` (`:190-218`, explicit, the only creator) versus `_read_record` (absent is
`not initialized`, never created). Keep the signature `claim(root, block, run_id, job_id)`, the
`c-<repository_id>-<comment_id>.json` name, modes 0700/0600, the parent fsync and the texts in K9.

### `factory/bin/_nomination_authority.py` (store, CRUD)

**O-04 witness analog**, the existing marker (`:244-254`), placed outside `authority/`:
```python
        try:
            write_private(handle, self._marker_name(job_id), _encode(marker), replace=False)
        except FileExistsError:
            pass
        except (OSError, ValidationError):
            raise AuthorityError("authority unreadable") from None
```
Consume it where the marker is consumed, in `load` (`:296-317`):
```python
            if state is None:
                if marker is not None:
                    raise AuthorityError("authority unreadable")
                state = self._initialise(handle, job_id, binding)
```
Note `_open` (`:148`) recreates a deleted `authority/` directory, so the witness check must precede
`_initialise`. Unmarked jobs must stay zero-read and zero-write.

**O-06 analog:** `NominationStore._require_genesis` / `verified_genesis_id()`. Apply per K3; with no genesis
check configured it returns the header or None, so legacy stores are unaffected.

### `factory/bin/_controller_claim.py` (service, O-24)

**Defect site** (`report_failure`, `:554-580`): a failed write leaves the old record and generation:
```python
                    try:
                        write_private(directory, SHARED_PAUSE_NAME, _encode(record), replace=True)
                    except (OSError, ValidationError):
                        raise ClaimError("record unreadable") from None
```
**Analog, durable marker written before the thing it protects** (`_recovery_gate._update`, `:205-231`):
```python
                    result = change(data)
                    try:
                        write_private(handle, f"c-{job_id}.started", b"1\n", replace=False)
                    except FileExistsError:
                        pass
```
Every reader must honor the barrier: `require_held`, `shared_pause_state`, `shared_pause_record`,
`may_progress` and `clear_shared_pause` (`:458-517`, `:590-603`). Keep the lock, merge and `generation` logic.
If the barrier itself cannot be written, nothing durable exists; state that limit.

### `_recovery_gate.py`, `_retry_budget.py` (O-19)

**Optional genesis header analog** (`_controller_claim.py`):
```python
RECORD_OPTIONAL_KEYS = frozenset({"genesis_id"})
...
    if not (isinstance(record, dict) and set(record) in (RECORD_KEYS, RECORD_KEYS | RECORD_OPTIONAL_KEYS)
```
Sites: `_valid_counter` and `_read_counter` (gate `:162-197`), `_valid` and `_read` (retry `:61-97`). The genesis
id is reachable as `self.authority.store.genesis_id()`. A missing counter with its history marker is already
refused (`:176-191`); copy that shape for retry counters, which currently read a missing file as zero.

**O-05** (`_take`, `:304-323`): the `except FenceError` return leaves the claim held. The release primitive is
`_controller_claim.reset_claim()` (`:237`). See K1 and K2 before changing it.

### `factory/bin/_nominated_validation.py` (config)

```python
NOMINATION_CONTROLLER_FILES = ("_nominated_comment.py", "_nomination_provenance.py", "_nominated_ledger.py")
NOMINATION_FACTORY_FILES = ("nominate", "_nominated_comment.py", "_nomination_provenance.py",
                            "_nominated_ledger.py", "_nominated_runner.py", "_nominated_grant.py",
                            "_nominated_validation.py")
```
Add `_safety_state.py`, and `_state_genesis.py` if the nomination path calls `verify`, to both (K11).

### `tests/test_state_genesis.py` (D-07)

Only this assertion (`:171-177`) narrows:
```python
        self.assertEqual(found, {"_state_genesis": ["defines create_genesis", "names genesis.json"]})
```
Expected shape with setup in `job` (order follows the AST walk; confirm when written):
`"job": ["imports create_genesis", "references create_genesis"]`. The dict form allows other callers inside
`job`, so show the maintainer whether "exactly one" also needs a one-call-in-one-function check. Keep the
self-call subtest and positive controls unchanged.

### `tests/test_nomination_run.py` (D-08)

Run setup through the existing helper (`command`, HOME already isolated by `tool_env`):
```python
    def command(self, *argv):
        return subprocess.run([sys.executable, "-B", *argv], cwd=self.root, env=self.tool_env,
                              capture_output=True, text=True, check=False, timeout=180)
```
It must run before both admission routes: `admission()` / `admitted()` (`:443`, `:750`) and the subprocess
`operator_command("resume", ...)` in the tracer test (`:355`). End of `setUp` covers both. No assertion changes.

### New tests

`tests/test_safety_state.py`: copy `GenesisTestCase` (`test_state_genesis.py:82-95`): temporary directory,
`offline_effect_guard()`, reset of gate and claim, `assertCategory`, `subTest` per damage variant, and
`tree_digest` before and after to show nothing was recreated. Also patch `HOME` to a temporary directory.

`tests/test_state_lock_semantics.py` (O-17): copy `test_disposition_lock_semantics.py` (child process with
`pass_fds`, `LOCK_EX | LOCK_NB` contender, kill-and-clean helper). Add the same-descriptor re-request case that
`_verify_held_descriptor` depends on; see `test_controller_claim.py:649`. A temporary directory shows the
behaviour of its own filesystem only; record the filesystem, and do not claim the real state directory was
checked unless an operator run did it.

## Shared Patterns

| Pattern | Source | Apply to |
|---|---|---|
| Owner-only directory: `st_uid == os.getuid()` and no group/other bits | `_state_genesis.py:117-119` | every state read and write |
| `write_private(..., replace=False)` for create-once; `replace=True` under a lock for update | `_validation_state.py:400` | all records |
| `read_regular(handle, name, limit, private=True)` with a size bound | `_validation_state.py:388` | all reads |
| `open_directory` (no symlink following) | `_validation_state.py:365` | all directories |
| Per-record flock: `os.open(..., O_RDWR \| O_CREAT \| O_NOFOLLOW, 0o600, dir_fd=...)` then `LOCK_EX` | `_nomination_authority._commit` `:325` | updates |
| Fixed categories, no free text, `from None` | `GenesisError`, `ClaimError`, `GateError` | all new refusals |
| Injected `clock`; positive-int validation | `create_genesis` | setup, reset |
| `ValidationError` / `require`; `Refused` in `job`; `PreDispatchRefused` before dispatch | `_validation_state.py`, `job` | refusals |
| Standard library only; no network, environment or subprocess in state modules | factory-python instructions; `offline_violations` | all new modules |

## Existing tests that pin behaviour this phase touches

Only the two edits marked **D-07** and **D-08** are approved. All other rows must pass unchanged.

| File | Test (line) | What it pins |
|---|---|---|
| test_state_genesis.py | `test_genesis_create_has_no_automatic_caller` (171) | Only `_state_genesis` defines or names genesis. **D-07** |
| test_state_genesis.py | `test_scenario_state_genesis` (99) | Exclusive create; only `genesis/` written; `verify` never creates; exact fields |
| test_state_genesis.py | `test_scenario_genesis_loss` (240) | Nothing recreated; pause still works after loss (K3); public surface (K5) |
| test_state_genesis.py | `test_scenario_state_divergence` (351) | Four families; exact findings; lone loss not detected; load refuses and recreates nothing |
| test_state_genesis.py | `test_remediation_g6_checkpoint_created_files_...` (579) | Genesis header on checkpoint-created files; headerless legacy shape |
| test_state_genesis.py | `test_remediation_g6_every_store_mutator_...` (665) | Public store method list; every mutator refuses on lost genesis |
| test_state_genesis.py | run-level and legacy-shape tests (after 700) | No auto-created genesis; legacy store needs none; run keys unchanged |
| test_nomination_run.py | `test_a_used_comment_cannot_create_a_second_job` (995) | Ledger path, names, modes, refusal texts, fsync failures (K8, K9). **D-08** setup only |
| test_nomination_run.py | `test_a_comment_claimed_before_an_interrupted_publication_stays_used` (1044) | Claim precedes publish; stays used |
| test_nomination_run.py | `test_changed_ledger_module_refuses` (1058) | Ledger module is pinned |
| test_nomination_run.py | `test_comment_to_admitted_job_to_dashboard` (355) | Admission in subprocess; no `factory/.local-state` in checkout |
| test_nomination_run.py | `test_runs_without_nomination_read_no_comment` (1390) | Exact pin lists and intake keys for ordinary runs |
| test_nominated_validation.py | `test_dispatch_parity_covers_all_controller_inputs` (151) | Every controller file must match and exist |
| test_nomination_imports.py | `test_import_direction` (28) and offline scan | Import ranks; unranked Phase 8 names refused |
| test_recovery_gate.py | same-host tests (211, 263, 287) | Refused takeover changes nothing; success spends identities |
| test_recovery_gate.py | read-back, F1, F2 (344, 395, 433) | Takeover succeeds; dispatch after terminal; spend failure gives `exclusion not established` |
| test_recovery_gate.py | `..._f7_recovery_accounting...` (482) | Counter never resets to zero; lost counter is `state unreadable` |
| test_recovery_gate.py | F4 (550, 580, 593, 626) and C2 (657, 688, 707) | Pause barrier, merge, strict clearing, lock |
| test_recovery_gate.py | `review_b2` (741, 778) | Generation changes per report; strict values; record without it still clears |
| test_recovery_gate.py | C4, limit, O-18, O-15 (807-1112) | Atomic limit; no abandon/reset names; exact caller sets for resume write path |
| test_controller_claim.py | `..._shared_authority_pause` (835) | Exact pause record keys; report with lost controller dir still pauses jobs and raises |
| test_controller_claim.py | `c1` (915, 1064), `gap_o14` (989) | Pause blocks admission; record written though enumeration fails |
| test_controller_claim.py | contention, concurrency, job isolation, g5/c3/c4 (159-802) | Claim lock and epoch behaviour; slot release on terminal jobs |
| test_nomination_invalidation.py | `..._inactive_and_fail_closed` (491), `f3` (570) | Unmarked: zero reads/writes; missing authority never recreated; marker backfill |
| test_effect_fence.py | `gap_o16` (545, 568) | Claim root/target binding |
| test_retry_budget.py | counts across restart (135), `..._is_unwired` (208) | Persisted counts; no consumer |
| test_nomination_tracer.py | `gap_o02` (178, 338, 422), `review_b1` (201) | Unconfirmed terminal state finishes nothing |
| test_nomination_tracer.py | `gap_o09` (484, 573), `review_b3` (630, 655, 668) | Recovery settles only its own record; refusal text; legacy recovery leaves store byte-identical |
| test_nomination_store.py | `review_b3` (380), `gap_o02` (487, 510), `review_b1` (617), staged/marker tests (249, ~297) | Reconcile, retention and marker reads |
| test_phase8_scenarios.py | `..._new_path_inactive_create_and_jobs` (131) | Legacy create unchanged; `all_jobs` ignores `.local-state` |
| test_capacity_safety.py | whole file, esp. `running` / `require_slot` (173-325) | AST-extracted capacity functions (K12) |
| test_disposition_integration_offline.py, test_disposition_marker_fixture.py | AST-extracted `job` functions | `save_durable`, `cmd_create`, `require_slot`, `capacity_busy`, `main` (K12) |
| test_factory.py | `cmd_create` and concurrency tests | Ordinary creation with no safety state |
| test_effect_callsites.py, test_effect_checkpoint.py | call-site guard and unmarked no-op | Checkpoint ordering in `job` |

The 31 test files of commit `0c96594` are also checked byte-identical (`tests/phase8_report.py:348-358`).

## No Analog Found

| Need | Why | Nearest partial pattern |
|---|---|---|
| Second existence record and agreement between the two (D-03) | No paired-record state exists | authority file + marker |
| Maintainer-approved, logged reset with admission cutoff (D-05) | No reset exists (P8-D3) | exclusive per-event files |
| "No factory process is running" across checkouts | Existing locks are per checkout (`.creation.lock`, job `.lock`, run lock); `claim.lock` is unconnected | `locked_run(..., nonblocking=True)`; `_nomination_store._require_lock` |
| Adopting a pre-existing replay ledger into new state | Ledger self-creates today | none |

## Metadata

**Analog search scope:** `factory/bin/`, `tests/`, `scripts/`, planning inputs
**Read in part, not whole:** `job`, `_nomination_store.py`, `_validation_state.py`, `_nominated_validation.py`,
and most test files (targeted ranges and searches). The pinned-test table may be incomplete; the full suite is
the check. `_effect_fence.py` and `_effect_checkpoint.py` were searched only.
**Also for this phase's review:** the replay ledger's final code, `_nominated_ledger.py` (39 lines), has not had
an independent re-review (ROADMAP Phase 10 notes).
