# Phase 11 lock check (plan 11-06)

- **Date:** 2026-12-31
- **Commit:** `4d34f2f`
- **Platform:** macOS 27.3.1, arm64 (Darwin), Python 3.14.7. Temporary directories on the APFS data volume.
- **Command, as typed:**
  `HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B -m unittest -v test_controller_session test_controller_plumbing test_controller_claim test_recovery_gate`
- **Result:** exit 0, `Ran 169 tests`, `OK`, no skips (session 114, plumbing 11, claim 14, recovery gate 30).

## Lock cases

The cases below were also run on their own to read each result: 20 ran, 20 passed, 0 skipped.
`session` is `tests/test_controller_session.py`, `plumbing` is `tests/test_controller_plumbing.py`.

| Case | Test | Result |
|------|------|--------|
| Second holder | session `CheckTests.test_one_session_holds_the_target`, `test_a_command_is_reentrant_in_one_process` | PASS |
| Child with the nonce | session `CheckTests.test_factory_children_and_grandchildren_pass_while_the_parent_holds_the_lock` | PASS |
| Child with the nonce, from the factory's own launch sites | plumbing `FactoryChildTests.test_a_factory_child_of_a_running_command_passes_the_check`, `test_the_real_route_child_passes_both_job_calls`, `test_the_merge_gate_child_passes_the_check` | PASS |
| Killed parent with a running child | session `CheckTests.test_a_child_that_outlives_its_parent_keeps_the_child_lock`, `TakeoverCommandTests.test_takeover_is_refused_while_a_factory_child_outlives_its_parent` | PASS |
| Stale nonce | session `CheckTests.test_factory_children_and_grandchildren_pass_while_the_parent_holds_the_lock`, `test_the_nonce_is_replaced_while_the_child_lock_is_held_exclusively` | PASS |
| A sibling's probe is not a living owner | session `CheckTests.test_a_shared_probe_of_another_child_is_not_the_owner` | PASS |
| Killed command frees the lock, keeps the claim | session `CheckTests.test_a_killed_command_frees_the_lock_and_keeps_the_claim` | PASS |
| Reset excluded by a running command, orphan child or lease | session `CheckTests.test_the_account_state_stays_locked_whatever_the_claim_files_are` | PASS |
| Command and lease excluded by a running reset | session `CheckTests.test_a_held_reset_lock_refuses_commands_and_leases` | PASS |
| Init and claim hold the account state lock | session `InitClaimTests.test_the_account_state_is_locked_while_the_record_is_created_and_claimed` | PASS |
| Takeover refused while a command runs | session `TakeoverCommandTests.test_takeover_is_refused_while_a_command_holds_the_lock` | PASS |
| A missing lock file is never created | session `CheckTests.test_a_missing_lock_file_is_never_created` | PASS |
| Reporter in progress against a clear | session `ClearBarrierTests.test_a_report_in_progress_refuses_the_clear`, `test_a_report_still_pausing_jobs_refuses_the_clear`, `test_while_a_clear_runs_no_reporter_can_take_the_lock` | PASS |
| Crash on either side of the barrier conversion | session `ConvertTests.test_a_crash_at_any_step_leaves_every_reader_refusing` | PASS |

The reset cases show the exclusive account state lock, which setup and reset take, being refused `busy` (or
refusing others). No `state-setup --reset` command was run beside a running command here; plan 11-08 adds that.

## NOT RUN

- **Linux:** NOT RUN.
- **Python 3.10:** NOT RUN.
- **CI:** NOT RUN for this branch; it is not pushed.
- **Under the real HOME:** no run. Every run used a new temporary `HOME` and temporary directories.

## What this shows

One host, one operating system, one Python version and one filesystem, at the commit above. It does not cover a
second host, a network filesystem, a reboot, or the same commands once plan 11-08 connects them.
