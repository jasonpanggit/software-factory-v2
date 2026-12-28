# Phase 05: Offline Fixture Slice - Pattern Map

**Mapped:** 2026-12-23  
**Authorized slice:** G-05-2 gap-planning only  
**Files analyzed:** 2  
**Analogs found:** 0 / 2

> `05-RESEARCH.md` is older than `05-CONTEXT.md` in the deterministic drift check. Its phase-wide proposals are not treated here as current decisions. This map is limited to the authorized G-05-2 findings: stale signals are constructed but not supplied to the controller, and genesis initialization is tested sequentially rather than through a controlled concurrent interleaving.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `offline_fixtures/phase05/test_controller.py` | test | request-response; file-I/O and concurrent state interleaving | None eligible | no tracked analog |
| `offline_fixtures/phase05/_controller.py` | controller | request-response; synthetic state/file-I/O | None eligible | no tracked analog |

## Pattern Assignments

### `offline_fixtures/phase05/test_controller.py` (test, request-response; file-I/O and concurrent interleaving)

**Analog:** None eligible. The worktree contains the test file, but it is not git-tracked and is the repair target, not an analog. The tracked-source gate excludes it as a pattern source.

**Gap-specific assertions for the planner:**

- Exercise the refusal path with the timeout, lease-expiry, heartbeat, and apparent Actions-concurrency observations actually passed to/evaluated by the controller seam. Assert the existing owner and in-flight attempt remain unchanged, and there is no replacement dispatch, cancellation, or mutation.
- Make the genesis race deterministic with explicit synchronization (a barrier or equivalent controlled release), not timing sleeps. Have both store instances participate in the contested initialization, then assert exactly one creates the state and the other cannot overwrite it using an earlier virgin observation.
- Keep all observations and effects synthetic and local. These assertions are not evidence of live fencing or distributed takeover safety.

The G-05-2 UAT finding identifies the present weakness: the stale-signal mapping is unused by the controller invocation, while the two genesis observations are obtained before sequential initialization. No eligible tracked test excerpt can be supplied.

### `offline_fixtures/phase05/_controller.py` (controller, request-response; synthetic state/file-I/O)

**Analog:** None eligible. The on-disk fixture controller is untracked and is part of the target change. No tracked controller implementation with a matching offline-fixture data flow was found.

**Gap-specific pattern guidance:**

- If the test needs an observation seam, keep it explicit and fixture-only: the controller must consume the supplied observations rather than accepting a test mapping that does not affect its decision.
- Preserve refusal semantics: timeout, lease age, heartbeat loss, and apparent Actions concurrency do not independently grant handoff, replay, cancellation, or mutation authority.
- Keep the effect boundary synthetic/local. The phase context forbids live or external effects in this slice.

No imports, controller implementation excerpt, or error-handling excerpt is assigned: there is no eligible tracked source analog to copy.

## Shared Patterns

### Synthetic-only boundaries
**Apply to:** Both files.

All inputs and effects for this G-05-2 slice remain synthetic and local. Do not run the legacy suite, a route probe, a sandbox, live validation, or any external action. Do not treat local fixture results as proof of production or distributed guarantees.

### Refusal assertions
**Apply to:** Controller refusal and genesis tests.

Assert state before and after the attempted takeover/initialization, along with zero forbidden effect-recorder activity. A result label alone is insufficient to demonstrate no owner transfer, replay, cancellation, or overwrite.

### Deterministic interleaving
**Apply to:** Concurrent genesis test.

Use explicit synchronization to arrange the competing initializers' observations and writes. Avoid sleeps or scheduler-dependent assumptions; assert both participants' outcomes and the final durable state.

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `offline_fixtures/phase05/test_controller.py` | test | request-response; file-I/O/concurrent interleaving | The inspected fixture test is untracked and is itself the repair target; no tracked offline-fixture/controller test analog exists. |
| `offline_fixtures/phase05/_controller.py` | controller | request-response; file-I/O | The inspected fixture controller is untracked; no tracked controller source with the needed fixture-only refusal seam was found. |

## Metadata

**Analog search scope:** tracked repository sources and tests relevant to offline controller fixtures and deterministic concurrency; worktree fixture files checked for relevance but excluded as analogs because they are untracked.  
**Tracked-source inventory:** 29 tracked files; 0 tracked Python files.  
**Pattern extraction date:** 2026-12-23
