---
phase: "05"
slug: "offline-fixture-slice"
status: verified
threats_open: 0
asvs_level: 1
created: "2026-12-23"
---

# Phase 05 — Security

> Phase-scoped verification of offline fixtures only. This is not certification, live acceptance, or Gate B approval.

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| Synthetic event and permission input to fixture ledger | Offline fixture checks attribution, eligibility, and original request evidence. | Synthetic event identifiers and permission observations |
| Fixture ledger, controller, and observations to recording stub | Offline controller checks effect binding and safe handling of uncertain results. | Synthetic state and effect outcomes |
| Fabricated source and review/check observations to projection | Projection checks exact-head evidence, source freshness, and heartbeat independently. | Synthetic evidence and timestamps |
| Assertion results to report | Runner reports allowlisted names, verdicts, and fixed reason codes. | Offline test outcomes |
| Phase 05 to deferred Phase 06 work | Legacy routing, regression, and any confined child work are transferred to separately planned and authorized work. | No Phase 05 live or sandbox effects |

## Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation | Status |
|-----------|----------|-----------|----------|-------------|------------|--------|
| T-05-01 | Spoofing | Admission | high | mitigate | Exact synthetic event identifiers, bound actor, role and allowlist checks; negative provenance and permission assertions. | closed |
| T-05-02 | Tampering | Store | high | mitigate | Exclusive genesis, persisted request keys, revision checks, and assertions for stale state, competing genesis, and divergence. | closed |
| T-05-03 | Elevation | Stub effects and recovery | high | mitigate | Fresh effect binding, UNKNOWN pause, attempt-bound results, and assertions against unauthorized calls, takeover, or replay. Fixture evidence only. | closed |
| T-05-04 | Information disclosure / denial of service | Audit, retries, and hint observer | medium | mitigate | Fixed audit values, bounded retention and attempts, and bounded observation/execution slots. | closed |
| T-05-05 | Tampering / spoofing | Evidence and clock inputs | high | mitigate | Exact-head, independent-review, policy, and timestamp predicates with negative evidence and clock-boundary assertions. | closed |
| T-05-06 | Information disclosure | Projection and report | high | mitigate | Allowlisted projection and report fields, serialized-output checks, and captured CLI output. | closed |
| T-05-07 | Elevation | Deferred legacy routing/discovery and regression | high | transfer | Phase 05 has no legacy launcher or sandbox child. Transferred to Phase 06 for separately scoped route/regression work, Gate B, and resolved readiness. Live isolation and egress safety remain unverified. | closed |
| T-05-08 | Repudiation | Evidence runner and report | medium | mitigate | Exact inventory and actual started/completed IDs; fail-closed handling for incomplete, unknown, skipped, or failed outcomes. | closed |
| T-05-09 | Information disclosure | Future confined legacy child | high | transfer | Broad host-file and credential-store reads are not mitigated or tested in Phase 05. Transferred to Phase 06 for explicit confinement assessment before any sandbox work. | closed |
| T-05-SC | Tampering | Dependencies | low | mitigate | Standard-library-only fixtures; no new package installation. | closed |

T-05-07 and T-05-09 are closed only as Phase 05 transfers. They remain unresolved for Phase 06 live acceptance; no sandbox confinement, egress safety, or credential-store read safety is claimed. The Phase 05 `v0.1 regression isolation` scenario remains `UNKNOWN/LEGACY_SCOPE_UNCONFIRMED`.

## Accepted Risks Log

No accepted risks.

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-12-23 | 10 | 10 | 0 | Phase 05 security verification |

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed for Phase 05 scope
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-12-23 for the offline Phase 05 scope only; not Gate B or live acceptance.
