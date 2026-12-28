---
phase: 03-automated-end-to-end-validation
plan: "01"
subsystem: validation
tags: [offline, nominated, dashboard, chromium]
provides:
  - Private Markdown validation report and read-only loopback view
  - Durable before-retry and after-retry rendered dashboard evidence
  - Offline verification and a readiness proposal for AV-T08
affects: [03-02]
requirements-completed: []
completed: 2026-12-22
status: complete
---

# Phase 03 Plan 01: Offline Validation Summary

**The nominated controller now durably records both dashboard checkpoints and
projects a private Markdown report. The browser and pipeline evidence were
verified offline only. AV-T08 and Phase 03 remain open.**

## Scope and results

- The maintainer approved `approve_offline_03_01` after independent plan review.
  Only AV-T06 and AV-T07 executed. No factory model calls, credential access,
  GitHub requests, target writes, dependency installs, or historical proof
  modifications occurred under this approval.
- Confirmation and checkpoint intent are saved before presentation. `prepare`
  can repair a report or observe a stranded checkpoint without replaying an
  action. A diagnostic retry cannot promote an earlier UNKNOWN to PASS.
- Reports distinguish operation status, both scenario and DOM verdicts, exact-head
  evidence, first PR recheck, and incomplete usage. A wrong ready DOM or a
  typed exact-identity verifier contradiction is FAIL. If `park` refuses
  before the verifier runs, retain its blocker and UNKNOWN unless verified
  evidence establishes a contradiction.
- Rubber Duck found no blocking regression in its independent read-only
  review of the runner and evidence boundaries. It recommended a separate
  read-only readiness exception, not a live run.

| Offline verification | Result |
| --- | --- |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_dashboard_proof.py -v` | 9 passed. Installed Chrome rendered the parked first card and both final cards, and correctly rejected a final card with the wrong rendered PR number. |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_nominated*.py' -v` | 50 passed, including confirmation ordering, report repair, retry refusal, interrupted/uncertain usage and read-only status/view. |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_validation_state.py -v` | 9 passed. |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_nominated_evidence.py -v` | 6 passed, including contrary exact-head evidence and the unchanged-first retry guard. |
| `bash factory/checks.sh` | 178 passed, with all three real-browser fixtures run and no skips. |

Chrome initially stalled before its first intercepted navigation. A dedicated
browser context with the same non-forwarding proxy, default sandbox, and
request allowlist resolved the observed failures. The browser fixtures used
temporary profiles and records, not live job data. Screenshot capture/write
failures remain warnings; DOM assertions determine the browser verdict.
Task and metadata commits: `skipped (non-commit local policy)`.

## AV-T07: Gate B readiness proposal

| Gate B item | Proposed scope and current status |
| --- | --- |
| Disposable target | Reuse the previously authorized sandbox only if inspected and separately approved for this run. Use a fresh isolated checkout, distinct from this factory checkout and earlier run evidence; its exact path and clean baseline are unresolved. |
| Target identity and base | `github.com/jasonpanggit/software-factory-v2-sandbox`, `main`. Current target identity and full base SHA are unverified for this proof. |
| Visibility | Historically public; reconfirm both current visibility and approval to use that context. Do not publish private source or data. |
| Test identities | Proposed operator `jasonpanggit`. Keep the reviewer a separate same-model invocation in the normal environment, not another account or OS isolation boundary. The effective runner credential and review launch context are unverified. |
| Effective permissions | Verify the intended context's actual issue, branch/PR, check-read and merge authority. A scoped metadata GET cannot establish every operation's authorization. |
| Repository protections and merge | Proposed existing check `factory-required-check` from GitHub Actions app `15368`. Reconfirm baseline check logic, current rule and required approvals. No bypass or policy changes. Request normal exact-head `merge` only after checks, independent review, technical approval, and separate explicit ready and merge approvals. |
| Model and policy | Proposed `gpt-6.2-sol` for every model role, subject to actual CLI account, entitlement, organization policy and hook context. Current local development config is `gpt-6-luna`; do not silently substitute it or change configuration under this proposal. |
| Usage and attempt limit | One intentional failure and one explicitly authorized fresh retry on the same still-eligible issue; no automatic reruns. The 10-start advisory is not a spend cap. Explicit usage authorization and any additional limits are unresolved. |

A **new, pre-created issue number and exact fixture** are still required. The
fixture must name the allowed source and tests, approved normal check command,
and deterministic failure marker used only on the first attempt with no workflow
or protection changes. Do not reuse issue 9 or its supervised results. Use a new
owner-only evidence path outside the target checkout, with the Markdown and
unique checkpoint PNGs beside the private state under `validation-<run-id>/`;
the exact location must be approved for this run.

**Recommended exception, not Gate B:** authorize only authenticated GitHub
GETs on `github.com`: `user` and the named sandbox's repository metadata,
`branches/main`, `branches/main/protection`, and `rules/branches/main`.
If the maintainer supplies a pre-created issue number, also permit GET of
that exact issue only. Use existing `gh` sign-in without reading or exposing
tokens. Do not use the controller's live preflight, run Copilot CLI, read
credentials, create an issue, clone or modify a checkout, change settings, or
perform any target mutation. Keep other readiness items unresolved and obtain
a new exact Gate B receipt before opening Wave 2.
