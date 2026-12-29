---
phase: 08-offline-intake-controller-safety
plan: "REMEDIATION-C"
subsystem: intake
tags: [v0.3, intake-01, host-02, remediation, shared-pause, claim-ownership, checkpoint-binding, attempt-limit, offline, fixture-only, gate-a]
requires:
  - phase: 08-offline-intake-controller-safety
    provides: "08-REMEDIATION-A and 08-REMEDIATION-B; 08-04 claim and shared pause; 08-07 recovery gate"
provides:
  - "C1: a shared pause blocks admission and queue promotion; the pause record survives an enumeration filesystem error"
  - "C2: clearing the shared pause reads, rechecks and unlinks under shared-pause.lock with the strict validator"
  - "C3: require_held proves that the registered descriptor, not another descriptor of the file, owns the lock"
  - "C4: the effect checkpoint is bound to the claim's root and target at every boundary; the recovery attempt limit is rechecked under the counter lock"
  - "D1 to D4: dated corrections to earlier claims and the register of items NOT fixed (08-OPEN-ITEMS.md)"
affects: [08-02, 08-03, 08-04, 08-07, 08-08]
status: complete
actuals:
  tokens: 0
  tasks: 8
  commits: 10
plan_head_before: db414ce
plan_head_after: 75f8776
key-files:
  modified: [factory/bin/_controller_claim.py, factory/bin/_nomination_store.py, factory/bin/_nomination_queue.py, factory/bin/_recovery_gate.py, factory/bin/_effect_checkpoint.py, tests/test_controller_claim.py, tests/test_recovery_gate.py, tests/test_state_genesis.py, tests/phase8_report.py]
  created: [.planning/phases/08-offline-intake-controller-safety/08-REMEDIATION-C.md, .planning/phases/08-offline-intake-controller-safety/08-OPEN-ITEMS.md]
---

# Phase 8 Remediation C: shared pause at admission, clear locking, claim ownership, checkpoint binding, attempt limit

Scope: offline fakes only, under Gate A for Phase 8. No push, no model call, no network, no sandbox or GitHub
write, no live runner, no merge, no `gh`, no Copilot. Gate B is neither granted nor implied. Complete INTAKE-01 and
HOST-02 stay unmet in v0.3. This is the final bounded round; nothing beyond C1 to C4 and D1 to D4 was started, and
what I noticed on the way is in 08-OPEN-ITEMS.md.

`commits: 10` is measured (`git rev-list --count db414ce..HEAD` taken before this document was committed, so it
does not include this document's own commit). `git diff --name-only db414ce HEAD` lists only the files in the
frontmatter plus the earlier summaries and reports that received dated corrections. `factory/bin/job`,
`_nominated_runner.py`, `_validation_state.py`, `dispatch`, `_intake_admission.py` and every legacy test file are
untouched.

## Findings addressed, with evidence

Each code item was checked against the code first. None of the four was wrong. Each new test was run on the code as
it was and FAILED before the fix (the outputs were shown in the session), then passed, then guard mutations proved it
can fail.

### C1 (confirmed): a shared pause did not block admission

Before: `NominationStore.admit` and `promote_queued` consulted only the claim check. The pause record was read by
`may_progress` and the effect checkpoint, not by admission. Demonstrated on the old code: a new nomination admitted
under a pause (`NominationStoreError not raised`) and the wake-up pass ran, read and tried to promote a queued
nomination under a pause.

Fix (commit `a729918`):

- `require_held` returns the verified claim carrying `shared_pause` (None, `active` or `unreadable`), read in the
  same verification. The store imports nothing upward (the import-direction rule in `tests/test_nomination_imports.py`
  and `MODULE_RANKS` is unchanged): it only reads the attribute of what the existing `claim_check` returned. A claimed
  result that carries no `shared_pause` attribute is refused too (fail closed).
- `NominationStore._require_claim` (used by both `admit` and `promote_queued`) raises the new `NominationPaused`, a
  `NominationDeferred` with the category `shared pause active`: nothing is written and nothing is audited.
- `wake_up` reads the claim result first and returns `PassResult(False, "shared pause active", 0, ...)`: nothing is
  read, revalidated, consumed or promoted.
- `report_failure` catches any exception from the enumeration of the active jobs (not only `NominationStoreError`),
  so a `PermissionError`, a `FileNotFoundError`, a `ValidationError` or a removed `nominations/` directory no longer
  escapes before the pause record is written; the failure is reported afterwards as `ClaimError("record unreadable")`.

A missing controller directory (the claim directory itself) keeps its existing behavior: there is nothing to write the
record into, so it is a categorized refusal after every job's authority has been paused (the existing assertion in
`test_scenario_shared_authority_pause` expects that). That is the "record a categorized refusal" half of the item.

### C2 (confirmed): the clear was not locked and used a looser validator

Before: `RecoveryGate._shared_pause` validated only that `kinds` and `jobs` were lists, and `_clear_shared_pause`
unlinked without the lock. Demonstrated: a record with empty kinds, an unknown kind, duplicate kinds, an extra key or
a non-integer time naming this job was cleared and the resume dispatched (`(True, None, True, True) != (False, "shared
pause active", False, False)`); a report injected between the read and the clear was erased; a concurrent report did
not wait for the clear.

Fix (commit `8b49150`): `_controller_claim.clear_shared_pause(state_root, may_clear)` takes `shared-pause.lock`,
reads the record with the strict validator, asks `may_clear(record)` about that FRESH record and only then unlinks
(a record that does not validate is never cleared; a record that is already gone counts as cleared). The gate reads
the record with the same strict validator (`shared_pause_record`) and passes its clearable predicate
(`jobs == [job]` and no state-integrity kind) to the clear. The decision's read and the clear's recheck use the same
predicate.

### C3 (confirmed): the claim proved that someone held the lock, not that this descriptor did

Before: `_verify_held_descriptor` probed the lock file with a fresh open; a refused probe was read as "the claim holds
the lock". Reproduced on this macOS machine: descriptor A unlocked, descriptor B of the same file locked, and
`require_held` still verified.

Fix (commit `4b344ac`): after the existing identity and probe checks, the registered descriptor itself is asked. The
probe must be REFUSED (someone holds the lock), and then the registered descriptor re-requests its own exclusive lock
non-blockingly: that succeeds as a no-op when this open file description owns the lock and is refused when another
description does. The registration (the existing module-level `_HELD` entry: pid, fd, root, target, identity) carries
a per-description token, the file offset set at acquire time with `lseek`; verification requires the same offset, so a
closed descriptor number reused by another open of the same lock file (even one that holds the lock) no longer
passes. A forked child still fails (pid check; tested). Release drops the entry and closes the descriptor (tested).

### C4(a) (confirmed): the checkpoint was not bound to the claim's root and target

Before: `effect_checkpoint` called `require_held()` and used the authority it was configured for, so a claim for root A
began an effect of an authority configured for root B (`CheckpointRefused not raised`), and confirmed or closed one.

Fix (commit `cf44234`): after the existing claim, argument and configuration checks, and before anything is read or
consulted, `NominationStore.verify_claim_binding(claim)` (a new strict, read-only public method that reuses the G5
binding) is called at every boundary (before, confirm, after). A claim for another root or another target refuses
with the new category `claim not bound to this store`, nothing is written.

### C4(b) (confirmed): the attempt limit was checked, then reserved without a recheck

Before: `_process` checked the limit, and `_reserve` incremented unconditionally under the counter lock. With the
interleaving injected between the check and the reservation (a second evaluator on its own run state ran completely),
the old code reserved a second attempt past the limit of 1 and the stale evaluation went on to install (it raised
`authority refused`): the counter exceeded the limit.

Fix (commit `d6da0ec`): `_reserve` rechecks `attempts >= limit` under the counter lock and returns None when an attempt
is no longer available; the evaluation then returns `recovery limit reached` without installing, dispatching or
counting. The attempt is still reserved before the authority is installed (record, then act).

## Tests added (8; baseline 801, final 809)

| Item | Test |
| --- | --- |
| C1 | `tests/test_controller_claim.py` `test_remediation_c1_a_shared_pause_blocks_admission_and_queue_promotion` |
| C1 | `tests/test_controller_claim.py` `test_remediation_c1_the_pause_record_is_written_when_enumeration_raises_a_filesystem_error` |
| C2 | `tests/test_recovery_gate.py` `test_remediation_c2_a_malformed_shared_pause_record_is_never_cleared` |
| C2 | `tests/test_recovery_gate.py` `test_remediation_c2_a_report_between_the_read_and_the_clear_is_not_erased` |
| C2 | `tests/test_recovery_gate.py` `test_remediation_c2_the_clear_holds_the_lock_so_a_concurrent_report_cannot_be_erased` |
| C3 | `tests/test_controller_claim.py` `test_remediation_c3_require_held_proves_that_the_registered_descriptor_owns_the_lock` |
| C4(a) | `tests/test_controller_claim.py` `test_remediation_c4_checkpoint_refuses_a_claim_for_another_root_or_target_at_every_boundary` |
| C4(b) | `tests/test_recovery_gate.py` `test_remediation_c4_the_attempt_limit_is_rechecked_when_the_attempt_is_reserved` |

Each carries positive controls (the sound behavior still works) beside the refusals. The C3 test also holds
characterization subtests that pass on the old code (fork, release, and "verification never drops the lock", which
runs 300 verifications while a competitor probes the lock and the competitor never takes it); that is stated here
because only the competing-holder and reused-number subtests failed first. The interleavings are injected, not timed:
C2 patches the clear between the decision and the unlink and, for the lock, starts the competing report from inside the
unlink and asserts that it was still blocked (a one-half-second join is used only to observe that it is blocked); C4(b)
injects the second evaluation at the reservation.

None is named `test_scenario_*`, so `tests/phase8_report.py` is unaffected for scenario mapping; `--scenarios` still
prints `PASS 71, FAIL 0, SKIP 0, UNKNOWN 0` (run after the generator change).

## Mutations run on the final code (each by the edit tool, then reverted; `grep MUTATION` is empty and `git status` is clean)

| # | Mutation | Result |
| --- | --- | --- |
| C1-a | the store ignores `shared_pause` | killed: admission, promotion and unreadable-record subtests (3 failures, 1 error) |
| C1-b | the wake-up pass ignores the pause | killed: the wake-up subtest |
| C1-c | the enumeration catch narrowed back to `NominationStoreError` | killed: 4 subtests (PermissionError, FileNotFoundError, ValidationError, removed directory) |
| C1-d | an unreadable pause record read as no pause | killed: the unreadable-record subtest |
| C2-a | the clear takes no lock | killed: the lock test |
| C2-b | the clear does not recheck the fresh record | killed: the read-and-clear interleaving test and the "another job set" subtest |
| C2-c | a malformed record treated as clearable | killed: all 5 malformed-record subtests |
| C3-a | the registered descriptor is never asked to re-take its lock | killed: the competing-holder subtest |
| C3-b | the description token is not compared | killed: the reused-number subtest |
| C4a-1 | the checkpoint does not check the binding | killed: 5 failures and 2 errors in the checkpoint test |
| C4a-2 | the binding is checked at `before` only | killed: the confirm, after and other-target subtests, and the positive control that confirms |
| C4b | no limit recheck at the reservation | killed (the stale evaluation errors out with `authority refused`; the test errors rather than fails) |

Which code state each ran on: C1 and C2 were first run on their own commits and then re-run on the final code (the
results above are the re-run); C3-a and C3-b ran on `_controller_claim.py` as committed in `4b344ac`, which has not
changed since (the final tree equals HEAD); C4 ran on the final checkpoint, store and gate.

Honesty notes on the mutation work: four of my first mutation edits were malformed or unfaithful (two left a `try`
without its `except` clause, one removed the read lines as well as the lock, one made the code always raise). Each
was detected before any result was used, rewritten as a single-line mutation that keeps the syntax valid, and the
broken text was reverted. C4b is "killed" by an error, not an assertion;
the C4(b) test shows the exceeded counter only in its failing assertions on the code before the fix (`2 != 1`, in an
earlier form of the interleaving that was blocked by the run lock); in its final form the old code errors out with
`authority refused` after having reserved the extra attempt.

## Existing assertions changed

None deleted, skipped or loosened. One classification set was extended because a new public store method requires it:

1. `tests/test_state_genesis.py` `test_remediation_g6_every_store_mutator_verifies_the_genesis`: `verify_claim_binding`
   added to the `read_only` set (the new public method reads and writes nothing; the "writes nothing" subtest still
   scans its source for write primitives and passes). The full suite caught this; it is the only failure the first
   full run had.

One slip of mine was repaired: the C2 test edit replaced the `def test_scenario_recovery_attempt_limit(self):` line, so
that existing scenario test's body ran inside the C2 lock test and the scenario name disappeared. No assertion
changed and the body kept running, but it was no longer its own test. Commit `fcce8f6` restores the def line (the
diff of `tests/test_recovery_gate.py` against the start of the round shows no removed line); the test count confirms
it (21 tests at the start of the round in that file, 24 after the three C2 tests, 25 with C4(b)).

## Interpretations (differences from the literal task wording)

- C1 pause check: the task offered "a call argument or the existing claim-check mechanism". I used the existing
  claim check: the verified claim now carries the pause state. A store configured with a test double that returns no
  claim carries no pause information (as before for the binding); only the real `require_held` result does.
- C1 missing store or controller directory: "create what is needed or record a categorized refusal": I kept the
  categorized refusal for a missing controller directory (an existing test requires it) and made every other
  enumeration failure fall through to writing the record.
- C1 wake-up result: the reason `shared pause active` is a new fixed string; the `STOPS` vocabulary describes stops
  inside a pass and is unchanged.
- C2: a record that is already gone when the clear takes the lock counts as cleared (the goal state holds).
- C3: the task suggested a registry of the acquiring file object; the registry is the existing `_HELD` entry, and
  the "file object identity" is the per-open-file-description offset token (the OS offers no portable description
  identity). The lock ownership is tested by asking the registered descriptor itself, not only by a fresh probe.
- C4(a): the binding check runs after the argument and configuration checks and before the shared-pause read, so a
  mismatched claim never consults any root's pause.
- C4(b): the nested evaluation in the test uses its own run state because the run lock already excludes two
  evaluators of one run path; the counter recheck is the second line of defence for evaluators the lock does not
  exclude.

## Maintainer-confirmation items

1. The shared pause blocks admission and queue promotion for EVERY new or queued nomination, whichever jobs it names.
2. `shared_pause` is carried on the verified claim object (`require_held`'s return value); a result without it is
   refused by the store. A new category `shared pause active` (store) and `claim not bound to this store` (checkpoint).
3. New public functions: `shared_pause_record`, `clear_shared_pause` (claim module) and `verify_claim_binding`
   (store).
4. C3 relies on a file-offset token and on an exclusive-lock re-request being a no-op for the owning descriptor
   (verified on this macOS machine only, see O-17).
5. The F2 and F1 interpretations in 08-REMEDIATION-A.md still await confirmation.

## Limitations (not fixed; see 08-OPEN-ITEMS.md)

- O-14: the pause is read once at the start of an admission; a pause written before the admission write is not blocked.
- O-16: fence `reconcile` and the epoch read still use `require_held` without a root and target binding.
- O-17: the lock-ownership proof is verified on macOS only; the token is a convention.
- O-18: counted blocked polls are not capped at the limit.
- A shared pause that names more than one job cannot be cleared through the gate (O-03).
- D3: the new generator lines (the PASS meaning and the historical-count label) have no dedicated test; the existing
  allowlist test validates their format and the generator test suite passes. The measured Phase 8 count (148) is computed
  at run time, never hard-coded.
- Everything the earlier remediation documents state as not provable offline stays so (no cross-host guarantee, no
  fence mechanism, DR-06 UNRESOLVED, real `cmd_publish` re-entry unchanged).

## Document corrections (D1 to D4)

- D1: 08-REMEDIATION-A.md carries a dated correction: the shared pause was not a barrier at admission then; C1 makes it so.
- D2: dated corrections in 08-REMEDIATION-A.md, 08-REMEDIATION-B.md and the summaries 08-02, 08-03, 08-04, 08-06, 08-07
  and 08-08: legacy paths (`cmd_publish`, `cmd_merge_nominated`, the launch boundary, `_reconcile_interrupted_merge`) import and
  call the hooks, which return immediately for a job without the nomination marker; inactivity is argued and tested,
  not proven. The import closure of `job` and `dispatch` (read-only, 2026-12-29) reaches the store, authority,
  provenance, claim, checkpoint, fence and recovery gate, and not the queue, retry budget or genesis modules.
  In 08-03 I first wrote that a marked job "refuses as `unconfigured`" in production; the claim check comes first, so
  it refuses as `claim not held`, and I corrected that sentence in the same document.
- D3: 08-OFFLINE-REPORT.md has a dated correction (71 PASS means the mapped tests pass and does not close the open
  items; 784 is the figure at plan 08-08, not the current count). `tests/phase8_report.py` prints a statement of what
  PASS means, a line that the totals do not close the open items, the Phase 8 test count measured at run time (148 in the
  last run, derived from the loaded test modules, never hard-coded) or "not measured by this build", and a line that
  784 is historical and the full-suite count is measured only with `--full`.
- D4: 08-OPEN-ITEMS.md (19 items).

## Deviations from the instructions

- Everything in the repository was written with the edit and create tools. Three non-repository helpers were used:
  test and suite output was redirected into `/tmp` files, and one short read-only Python script (run with a heredoc) computed
  the import closure of `job` and `dispatch`; it wrote nothing.
- A test I wrote for C4(b) deadlocked on its first run (the nested evaluation tried to take the creation lock the
  outer one held); I stopped it by its process id, found that no process was left, and changed the nested call to reuse
  the held handle. This was a test defect, not a product defect.
- The two repair items above (the dropped scenario header, the classification set) were caught by the diff check and the
  full suite, not by me at the time of the edit.
- `git diff --name-only db414ce HEAD` shows the documents corrected under D1 to D3 are earlier artifacts; the earlier text
  was not rewritten, notes were added.

## Results

- Baseline: 801 tests OK as given in the instructions (661 legacy + 140 Phase 8). I did not re-run the baseline at the
  start; my first full run was after C1.
- After C1: Ran 803 tests in 301.071s, OK (801 + 2).
- After C2 to C4(b), first full run: Ran 809 tests in 204.082s, FAILED (failures=1): the G6 classification set did not
  know `verify_claim_binding`; fixed in commit `f2a8ef8`.
- Final full suite (`python3 -m unittest discover -s tests`, timeout 900 s): **Ran 809 tests in 198.450s, OK**
  (801 + 8 new tests; wall time 3 min 18 s).
- Phase 8 tests discovered by the generator: 148 (140 + 8).
- Commits (all local on `planning/v0.3-milestone`, none pushed): `a729918` (C1), `8b49150` (C2), `4b344ac` (C3),
  `fcce8f6` (repair), `cf44234` (C4a), `d6da0ec` (C4b), `f2a8ef8` (classification), `ea81609` (D3 generator),
  `8a95bd5` (D1 to D3 documents), `75f8776` (D4 register), plus the commit of this document.

## Self-Check: PASSED

The files named above exist, the ten fix and document commits are ancestors of HEAD, the final suite is OK (809) and no
mutation marker remains in `factory/` or `tests/`.
