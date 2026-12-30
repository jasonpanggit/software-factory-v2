---
phase: "10"
slug: "durable-safety-state-and-known-defects"
status: verified
threats_open: 0
asvs_level: 1
block_on: high
audited_head: "814535f"
created: "2026-12-30"
---

# Phase 10 — Security

> Retroactive check that the mitigations declared in the `<threat_model>` blocks of plans 10-01 to 10-04 are in the
> code. It is not a new code review, not acceptance of HOST-06, not live evidence and not Gate B.
> Report by gsd-security-auditor, saved verbatim by the orchestrator (the auditor could not create files).

**Verdict: SECURED.** 23 of 23 threats closed (20 mitigate, 3 accept, 0 transfer).

## Scope of "closed"

- T-10-01 to T-10-08 protect nomination admission and the runner's re-check only. Labeled-queue runs, runs without
  a nomination, and `publish`, merge or `dispatch` run by hand are not stopped (README, "What this does not cover").
- The Phase 8 modules (T-10-09 to T-10-14, T-10-21, T-10-22) have no production builder. Their mitigations are
  shown against fakes only.
- ASVS level 1: presence of each mitigation in the cited code, with a check of its callers. No crash, power-loss,
  Linux or Python 3.10 testing.

## Threat Register

File names without a directory are in `factory/bin/`. T-10-SC is declared in all four plans and counted once.

| Threat ID | Category | Severity | Disposition | Evidence | Status |
|-----------|----------|----------|-------------|----------|--------|
| T-10-01 | Tampering | high | mitigate | `create_genesis` has one caller (`job`, `cmd_state_setup`); `_nominated_ledger.claim` creates no ledger; `_safety_state.finish` writes the record last (`:292`); `require_state` compares the ledger marker with the genesis id | closed |
| T-10-02 | Spoofing | high | mitigate | `_safety_state.py`: `open_directory` with private `read_regular`, `O_NOFOLLOW`, `_owner_directory` (`:86`), `_require_outside` (`:80`) on read, setup and reset; `_state_genesis.verify` applies the same owner and mode checks | closed |
| T-10-03 | Repudiation/Replay | high | mitigate | Cutoff is `now` in `cmd_state_setup` with no option (`job:1089`); `require_newer` in admission (`job:1154` via `require_safety_state`), claim (`_nominated_ledger.py:23`) and re-check (`_nominated_runner.py:158`, called at `:689`). The `ledger unavailable` pass-through for `create` still reaches the claim's check. Trusts the local clock | closed |
| T-10-04 | Elevation of privilege | high | mitigate | `read_reset_approval` (owner-only, outside checkout, repository bound); `use_reset_approval` deletes it first (`:214`), matches `replaces`, refuses `healthy` (`:231`); `retire` writes the reset marker first (`:246`), and `require_fresh` and `read_record` honour it | closed |
| T-10-05 | Denial of service | medium | mitigate | `locked` uses `LOCK_NB` (`_safety_state.py:108`); exclusive in `cmd_state_setup` (`job:1079`), shared in `claim` (`_nominated_ledger.py:21`) | closed |
| T-10-06 | Repudiation | medium | mitigate | `finish` writes one `e-<time>-<uuid>.json` with `replace=False` (`_safety_state.py:288`) | closed |
| T-10-07 | Tampering | medium | accept | AR-10-01 | closed |
| T-10-08 | Information disclosure | low | mitigate | `StateError` and `GenesisError` carry fixed categories only; the claim refusal is fixed text | closed |
| T-10-09 | Tampering | high | mitigate | `record_witness` / `witness_present` (`_nomination_authority.py:91-117`); checked before directory creation (`:191`) and before initialization (`:360`) | closed |
| T-10-10 | Tampering | medium | mitigate | Recovery counter: witness and header, missing refused (`_recovery_gate.py:182`, `:240`). Retry counter: the same (`_retry_budget.py:98`, `:175`) | closed |
| T-10-11 | Tampering | medium | mitigate | `_require_genesis` in initialize, begin, settle, supersede and apply (`_nomination_authority.py:307`, `:463`, `:476`, `:536`, `:595`). See note N-1 | closed |
| T-10-12 | Repudiation | high | mitigate | `_barrier` syncs a pending file before the lock and record, with a mode 0 fallback (`_controller_claim.py:470-501`); all readers use `_read_shared_barrier` (`:347`, `:534`, `:546`, `:567`, `:697`); the clock is called inside the barrier. Crash limit: see accepted limits | closed |
| T-10-13 | Denial of service | medium | mitigate | `take_over_or_release` (`_recovery_gate.py:296`); no caller of it, or of `take_over` outside the wrapper. A direct `take_over` with a failed spend still keeps the claim (recorded under O-05) | closed |
| T-10-14 | Repudiation | medium | accept | AR-10-02 | closed |
| T-10-15 | Tampering | high | mitigate | `running` counts a marked terminal job while `blocks_new_nomination` is true (`job:401-402`); capacity checks and the queue go through `running`. Unmarked (live-path) jobs are unchanged, as recorded under O-23 | closed |
| T-10-16 | Denial of service | medium | mitigate | `except Exception` in `blocks_new_nomination` (`job:991`) and `reconcile_interrupted_nomination` (`job:1285`), keeping the refusal for a marked job | closed |
| T-10-17 | Repudiation | medium | mitigate | README "Safety state" lists the limits named in plan 10-03; the factory skill forbids setup, reset or a lower cutoff without the maintainer's approval | closed |
| T-10-18 | Spoofing | high | mitigate | `scripts/check-lock-semantics.py` (`PROBES`; `state_device` gives `DIFFERENT` or `UNKNOWN` and exit 1); no-op `flock` control in `tests/test_state_lock_semantics.py`; `10-LOCK-CHECK.md` records PASS under HOME | closed |
| T-10-19 | Elevation of privilege | high | mitigate | `gate="blocking-human"` task in `10-04-PLAN.md`; `10-LOCK-CHECK.md` records the answer "approve" and one run. See note N-2 | closed |
| T-10-20 | Information disclosure | low | mitigate | The probe prints fixed fields and no path; the record shows `$HOME` unexpanded and no home directory path | closed |
| T-10-21 | Tampering | medium | mitigate | Stamped registry witness `i-<job>` written before an identity is returned (`_effect_fence.py:534`); a missing registry or directory is refused. Headerless registries have none (recorded) | closed |
| T-10-22 | Tampering | medium | accept | AR-10-03 | closed |
| T-10-SC | Tampering | high | mitigate | No package manifest changed in `4c7f72e..814535f`; the added imports are standard library or local | closed |

## Accepted Risks Log

The dispositions come from the plan threat models; this audit records them. A recorded decision is a receipt, not
proof of identity.

| Risk ID | Threat | Risk | Basis |
|---------|--------|------|-------|
| AR-10-01 | T-10-07 | The same OS user, or a changed HOME, can alter or avoid the state | Plan 10-01 `accept` (Phase 10 Gate A); `REQUIREMENTS.md` v0.4 Out of Scope; README; named as accepted in the audit request |
| AR-10-02 | T-10-14 | When nothing at all can be written, or there is no claim directory, nothing durable blocks beyond jobs that could be paused | Plan 10-02 `accept` (Phase 10 Gate A); O-24 "Remains" in `08-OPEN-ITEMS.md` |
| AR-10-03 | T-10-22 | Hand deletion of `shared-pause.json` or a pending file removes that barrier; paused jobs stay paused | Plan 10-02 `accept` (Phase 10 Gate A); O-24 "Remains"; hand deletions named as accepted in the audit request. README itself names only ledger-entry deletion and links to the open items for Phase 8 limits |

### Other limits the maintainer accepted

Recorded in `08-OPEN-ITEMS.md` as "fix_two_and_close" (2026-12-30). Neither removes a declared mitigation.

- The barrier can be lost in a crash: a failed or impossible sync of the mode 0 change (review CR-03), and a crash
  between a failed job-local pause and its barrier. Relates to T-10-12.
- Loading a Phase 8 authority record writes its witness. Relates to T-10-09.

## Notes (not counted as threats)

- **N-1 (T-10-11), found by reading, not tested:** `recover` with an unreadable transition intent reaches
  `_conflict` (`_nomination_authority.py:577`) without a genesis check. It can only set the job paused and rename
  the intent to `.conflict.json`. This audit reads that as inside the declared "except pause" exception. The guard
  also works only when the store is built with `genesis_check`, and the registry witness only with a `genesis_id`;
  both are already in the Phase 11 handoff.
- **N-2 (T-10-19):** this is a process control. The evidence is the plan's checkpoint and the recorded answer; code
  cannot show that the approval happened.

## Unregistered Flags

None. No `10-0*-SUMMARY.md` has a `## Threat Flags` section. That is not evidence that no new surface exists; this
audit did not scan for it.

## Tests run by this audit

`test_state_lock_semantics`, `test_safety_job_defects` and `test_safety_defects`, with HOME set to a fresh
temporary directory (removed afterwards): 52 tests, OK. `test_safety_state` and the full suite were not run here.

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-12-30 | 23 | 23 | 0 | gsd-security-auditor (retroactive, HEAD `814535f`) |

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed for Phase 10 scope
- [x] `status: verified` set in frontmatter

**Approval:** threat mitigations checked 2026-12-30 for the offline Phase 10 scope only.
