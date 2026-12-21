# Phase 1: Planning & Validation Readiness - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-12-21
**Phase:** 1-Planning & Validation Readiness
**Areas discussed:** Issue input and re-runs, Model selection and role mapping

---

## Issue input and re-runs

### Issue source

| Option | Description | Selected |
|--------|-------------|----------|
| Pre-created issue number | Maintainer supplies an issue number; reusable queue intake stays v2. | [x] |
| Factory label queue | Use the `factory` label as the first-proof queue. | |
| Other | Use another approach. | |

### Repository scope

| Option | Description | Selected |
|--------|-------------|----------|
| Explicit repository and issue | Require `--repo OWNER/REPO` and `--issue N` per run. | |
| Preconfigured repository | Configure the repository in advance and pass only the issue number. | [x] |
| Other | Use another approach. | |

### Ineligible issue

| Option | Description | Selected |
|--------|-------------|----------|
| Stop with blocker | Do not select another issue automatically. | [x] |
| Skip and continue | Continue to another eligible issue. | |
| Other | Use another behavior. | |

### Repeat issue

| Option | Description | Selected |
|--------|-------------|----------|
| Refuse by default | Require an explicit retry action to process the same issue again. | [x] |
| Allow repeats | Treat every submission as a new run. | |
| Other | Use another policy. | |

**Notes:** The choices support a single-issue proof without introducing v2 queue behavior.

---

## Model selection and role mapping

### First-proof model lineup

| Option | Description | Selected |
|--------|-------------|----------|
| One model throughout | Reduce variables in the first proof. | [x] |
| Role/risk-based models | Keep separate model assignments and validate each required model. | |
| Other | Use another lineup. | |

### Reviewer independence

| Option | Description | Selected |
|--------|-------------|----------|
| Same model, clean reviewer context | Use a separate reviewer context; model identity may match the builder. | [x] |
| Different model | Require a different review model when available. | |
| Other | Use another rule. | |

### Unavailable model

| Option | Description | Selected |
|--------|-------------|----------|
| Stop and remap | Stop before work; require explicit remapping and restart. | [x] |
| Prompt and continue | Ask for an explicit replacement before continuing the same run. | |
| Other | Use another policy. | |

### Candidate model

| Option | Description | Selected |
|--------|-------------|----------|
| `gpt-6.2-sol` candidate | Name it for every role, subject to an entitlement check; block if unavailable. | [x] |
| Choose later | Select from models shown as available to the account at readiness review. | |
| Other | Use another selection rule. | |

**Notes:** The candidate and role mapping do not establish quality equivalence or account entitlement.

---

## The agent's Discretion

None.

## Deferred Ideas

- Reusable issue-queue/label intake remains v2 scope.
- Role-specific model routing and broad model benchmarking remain deferred from the lean first proof.
