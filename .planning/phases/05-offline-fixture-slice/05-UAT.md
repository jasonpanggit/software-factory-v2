---
status: complete
phase: 05-offline-fixture-slice
source:
  - 05-01-SUMMARY.md
  - 05-02-SUMMARY.md
started: 2026-12-23T08:37:20Z
updated: 2026-12-23T10:01:00Z
---

## Current Test
<!-- OVERWRITE each test - shows where we are -->

number: [testing complete]

## Tests

### 1. Offline report status and scope
expected: The Phase 05 report has 33 ordered rows, exactly 32 PASS/ASSERTIONS_MET and one UNKNOWN/LEGACY_SCOPE_UNCONFIRMED, exits 2, and declares live_acceptance=false; no legacy suite, route probe, sandbox, or live validation was run.
result: pass

### 2. Controller assertion coverage
expected: The stale-observation test exercises each supported observation and their combined mapping through `dispatch_effect`, confirms the unchanged in-flight refusal and no state/effect changes, and rejects malformed inputs before the in-flight return. The genesis test uses a barrier-controlled concurrent interleaving and confirms a stale observation cannot overwrite the winner's advanced state. These are offline fixture assertions only; they do not establish live safety.
result: pass
source: automated

### 3. Synthetic nomination, confirmed stub effect, and sanitized projection tracer.
expected: Synthetic nomination, confirmed stub effect, and sanitized projection tracer.
result: pass
source: automated
coverage_id: D1

### 4. Created-only admission, durable deduplication, bounded audit, and request revalidation.
expected: Created-only admission, durable deduplication, bounded audit, and request revalidation.
result: pass
source: automated
coverage_id: D2

### 5. Bounded synthetic controller reservations, pauses, retries, and recovery refusals.
expected: Bounded synthetic controller reservations, pauses, retries, and recovery refusals.
result: pass
source: automated
coverage_id: D3

### 6. Adopted 58-file baseline
expected: The read-only baseline check matches the adopted 58-file snapshot, confirming the scoped legacy files remain unchanged.
result: pass
evidence: BASELINE_MATCH, exit 0.

## Summary

total: 6
passed: 6
issues: 0
pending: 0
skipped: 0
blocked: 0

## Gaps

- gap_id: G-05-2
  truth: "Controller tests demonstrate that stale timeout, heartbeat, and Actions-concurrency observations cannot authorize handoff or replay, and that concurrent genesis interleaving preserves exclusive initialization."
  status: closed
  reason: "Closed within the offline fixture scope by Plan 05-03. Both targeted tests and the corrected six-unit offline suite passed; the user accepted Test 2."
  severity: major
  test: 2
  root_cause: "test_timeout_and_heartbeat_takeover_refusal constructs stale_signals but calls dispatch_effect without passing or evaluating them, so its UNKNOWN result is explained by the pre-existing in-flight reservation. test_state_genesis obtains two virgin observations and initializes the stores sequentially; no barrier-controlled concurrent interleaving occurs."
  artifacts:
    - path: offline_fixtures/phase05/test_controller.py
      issue: "Original gap; corrected by exercising stale observations through dispatch_effect and using barrier-controlled concurrent genesis assertions."
    - path: offline_fixtures/phase05/_controller.py
      issue: "Original gap; corrected with a bounded optional observation seam that validates input without changing the in-flight refusal."
  missing: []
  closure_evidence:
    - ".planning/phases/05-offline-fixture-slice/05-03-SUMMARY.md"
    - "STALE_OBSERVATION_REFUSAL_PASS"
    - "CONCURRENT_GENESIS_PASS"
    - "PHASE05_OFFLINE_SUITE_PASS"
  scope_limit: "Fixture-only evidence; no live fencing, HOST-01/HOST-02 proof, Gate B approval, or live acceptance."
  debug_session: ""
