---
phase: 03-automated-end-to-end-validation
plan: "03"
subsystem: validation
tags: [offline, nominated, autonomy, restart]
requirements-completed: [BA-01, BA-02, BA-03, BA-04, BA-05, BA-06]
completed: 2026-12-22
status: complete
---

# Phase 03 Plan 03: Offline Bounded-Autonomy Proof

**Offline proof passed.** Live acceptance was outside this approval and was
later verified under separate authority; see the [live proof](03-02-SUMMARY.md).

The maintainer's `approve_offline_bounded_autonomy` decision covered reviewed
plan revision `66c58f4d1e72aace792891b08d158a671f90bc0792dfddd59f5db1f0eabbc285`.
The opt-in v3 driver preserves the supervised contract and older read-only
records. No factory model launches, GitHub requests, sandbox activity,
credential access, or hook changes occurred under this approval. Task and
metadata commits: `skipped (non-commit local policy)`.

| Task | Offline evidence |
| --- | --- |
| BA-T01 | The two-attempt fixture covered 36 distinct slots: 33 effect dispatches and three recorded READY-derived no-ops. It stopped for four matching human receipts with both builders READY. The grant never dispatched protected actions. |
| BA-T02 | Fixtures rejected out-of-scope diffs, wrong or missing marker contents, and exhausted or incomplete role usage. Exact-head polling waited on missing or pending checks, refused conflicting evidence, retained limits across restart, and rechecked the expected result before the stage transition. Eight simulated role launches stayed within their scenario limits. |
| BA-T03 | Separate processes confirmed progress without replay after a completed effect and after a recorded READY skip. An interrupted effect without confirmation stayed blocked without redispatch. Losing the state file did not reopen the claimed grant. Actual local Chrome rendered both v3 dashboard checkpoints using synthetic data. |

`PYTHONDONTWRITEBYTECODE=1 bash factory/checks.sh`: **193 passed, no skips**.
Independent Rubber Duck review of the implementation and the follow-up claim,
malformed check and restart changes returned **GO for offline proof only**.
Provider pins cover the resolved CLI entry file, discovered hook manifests
and individually attested dependencies, not their entire transitive closure
or sponsoring policy. An errored check read stops rather than retrying the
read automatically. If initialization is interrupted after claiming the run,
do not remove the claim or reuse the grant. An unclear live effect would stop
the pilot; the offline fault test proves no replay, not what happened remotely.

The existing supervised sandbox result establishes pipeline feasibility
with `gpt-6-luna`, not live execution of this v3 driver. The private issue 12
checkout was refreshed under a separate readiness approval; see
[project state](../../STATE.md) for results. Each live pilot needs verified
CLI account/model/hook and sponsoring policy context, effective operation
permissions, numeric usage authorization, and an independently reviewed grant
bound to a fresh Gate B receipt. Keep the
[live plan](03-02-PLAN.md) blocked until those conditions are met. At live
acceptance, use a normal process exit at a protected checkpoint to test resume,
not an intentional failure during a remote write.
