# Phase 3: Automated End-to-End Validation - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-22
**Phase:** 3-Automated End-to-End Validation
**Areas discussed:** Validation report, Dashboard proof

---

## Validation report

### Human-readable output

| Option | Description | Selected |
|--------|-------------|----------|
| Markdown report + CLI summary | Generate a Markdown report from the machine-readable manifest and show a concise CLI summary. | ✓ |
| CLI + manifest only | Keep the CLI summary and machine-readable record, with no separate Markdown report. | |

**User's choice:** Markdown report generated from the manifest, plus a concise CLI summary.
**Notes:** The manifest remains the machine-readable source of truth.

### Report detail

| Option | Description | Selected |
|--------|-------------|----------|
| Concise evidence summary | Show scenario verdicts, exact PR/head identities, check/review/merge evidence, blockers, and usage. | ✓ |
| Full timeline | Include the complete chronological action timeline and each approval pause. | |

**User's choice:** Concise evidence summary.
**Notes:** The manifest retains the full action-by-action record.

### Report surfacing

| Option | Description | Selected |
|--------|-------------|----------|
| Run-level link | Link once from the run-level dashboard summary and print its path in the CLI. | ✓ |
| Scenario job links | Also link the report from each scenario's job card. | |
| CLI path only | Keep it alongside the manifest and surface only its path in the CLI. | |

**User's choice:** Run-level dashboard summary link and CLI path.
**Notes:** The report is a run-level artifact, not a replacement for per-job evidence.

### Report update timing

| Option | Description | Selected |
|--------|-------------|----------|
| Update on confirmed actions/pauses | Refresh after each confirmed action or pause, keeping PAUSED separate from scenario verdicts. | ✓ |
| Final only | Generate only after both scenarios have final results. | |

**User's choice:** Refresh after each confirmed action or pause.
**Notes:** `PAUSED` remains an operation status, not a scenario verdict.

---

## Dashboard proof

### Dashboard pass criterion

| Option | Description | Selected |
|--------|-------------|----------|
| DOM + screenshot support | Require browser DOM assertions for both outcomes; retain a screenshot as supporting evidence. | ✓ |
| DOM only | Use browser DOM assertions as the criterion; screenshot is optional. | |
| DOM + visual review | Require DOM assertions and human visual screenshot review. | |

**User's choice:** DOM assertions decide dashboard PASS; screenshots support the evidence.
**Notes:** Persisted JSON alone is not rendered proof.

### Dashboard check timing

| Option | Description | Selected |
|--------|-------------|----------|
| After each scenario | Check and retain evidence after the failure and again after the retry. | ✓ |
| Final only | Check once after both scenario rows are visible. | |

**User's choice:** Check after failure and retry, retaining both snapshots.
**Notes:** Both outcomes must be observed.

### Screenshot capture failure

| Option | Description | Selected |
|--------|-------------|----------|
| DOM decides | DOM assertions may pass; record a screenshot failure as a warning. | ✓ |
| Image required | Missing screenshot makes dashboard evidence UNKNOWN. | |

**User's choice:** DOM assertions determine PASS; record screenshot failure as a warning.
**Notes:** Screenshot is supporting rather than decisive evidence.

### Overall result when dashboard proof is unavailable

| Option | Description | Selected |
|--------|-------------|----------|
| Overall UNKNOWN | Overall validation remains UNKNOWN unless scenario evidence and dashboard evidence both pass. | ✓ |
| Separate results only | Report scenario verdicts separately and omit an aggregate result. | |

**User's choice:** Overall validation must be UNKNOWN unless both scenario evidence and dashboard evidence pass.
**Notes:** This choice addresses passing pipeline scenarios with unavailable dashboard proof. Preserve any known FAIL or SKIP rather than rewriting it as UNKNOWN.

---

## the agent's Discretion

None.

## Deferred Ideas

None.
