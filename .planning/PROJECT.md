# Copilot CLI Software Factory

## What This Is

This project is a GitHub Copilot CLI-native software factory for maintainers who want eligible repository work implemented, checked, independently reviewed, and merged without a routine human approval step. The first milestone is to validate one complete job locally against a separate disposable GitHub repository and make its progress and outcome visible in the existing dashboard.

## Core Value

A maintainer can nominate a well-scoped issue and see it carried through implementation, verification, review, and an accurately reported merge outcome.

## Requirements

### Validated

(None yet — the existing prototype has not been validated through a live Copilot CLI and GitHub end-to-end run.)

### Active

- [ ] One maintainer-nominated issue can pass through intake, spec, build, the target repository's normal checks, one independent code review, and automatic merge when repository policy permits.
- [ ] Automated validation demonstrates the successful end-to-end path and confirms that a failed required check does not become a successful merge.
- [ ] The dashboard reflects persisted job progress, current stage, PR and check/review/merge outcomes, blockers, and available artifacts; unavailable per-job usage remains explicitly unavailable.
- [ ] The first proof runs locally against a separate disposable GitHub repository; later work can carry the verified pipeline contract to GitHub Actions.
- [ ] The eventual factory supports explicit jobs and eligible issue-queue work for one target repository, with one active controller per target and bounded multi-job coordination.
- [ ] GitHub Copilot subscription models are used where available. Model selection and any Claude-to-Copilot mapping must be based on observed entitlement and validation, not assumed equivalence from model names.

### Out of Scope

- Copilot App as an execution runtime — the selected target is Copilot CLI.
- A mechanical port of every upstream Zazencodes feature — retain only what the validated pipeline needs.
- Multiple specialist reviewer roles, broad model benchmarks, cross-host failover, and a large fault-injection matrix in the first proof — defer until evidence shows they are needed.
- GitHub Actions execution in the first end-to-end proof — validate the local path first, without dropping Actions from the eventual direction.
- Routine human approval for each eligible PR — automatic merge is a project goal when checks, review, and repository policy permit it.

## Context

- This is a brownfield planning workspace with a Python standard-library prototype, file-backed job state, Copilot role prompts, and a static dashboard. The codebase map describes these as existing artifacts, not as verified live factory behavior.
- The current dashboard already presents pipeline stages, PR/issue links, gate and reviewer outcomes, elapsed time, and job artifacts. It polls for updates; per-job usage is not currently available, and dashboard behavior has no automated test coverage.
- No live Copilot model call, GitHub write, end-to-end job, or merge has been performed. Existing mocked tests are not evidence of live integration.
- The first test target must be separate from this project repository. Its identity, visibility, test identities, repository protections, and live usage budget remain undecided.
- The eventual installation targets one repository. Local execution is the first proof; GitHub Actions, explicit jobs plus issue-queue work, one active controller per target, and multi-job coordination are later requirements.
- Use GSD for project context, phase sequencing, and verification. Use Spec Kit for detailed feature specifications and implementation tasks; keep them at different levels rather than maintaining duplicate authoritative backlogs.

## Constraints

- **Execution surface**: GitHub Copilot CLI — the user selected CLI over the App for this project.
- **Initial validation**: Local runner and a separate disposable GitHub repository — a real PR, repository checks, review, merge, and dashboard outcome are required to establish feasibility.
- **Planning boundary**: Do not start implementation, make live model calls, or write to a test repository until the detailed plan is reviewed and the required test target and usage authorization are established.
- **Scope**: Keep the initial proof to one issue, one code review, the target repository's normal checks, automatic merge, and dashboard visibility; add complexity only when the evidence requires it.
- **Model claims**: Use only models actually available through the user's Copilot subscription, and treat model equivalence as unproven until measured.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Focus the first proof on one complete local factory job plus dashboard observability. | Validates the central behavior without broadening into platform coverage or production hardening. | — Pending |
| Keep the first pipeline to one independent code review and the target repository's normal checks. | These are the minimum stated conditions for an automatically merged, verified change. | — Pending |
| Defer GitHub Actions, specialized reviewer sets, model benchmarking, cross-host failover, and broad fault testing. | They are not required to prove the local end-to-end path and can be revisited using evidence. | — Pending |
| Use GSD and Spec Kit at complementary planning levels. | GSD manages project context and phases; Spec Kit defines feature-level specifications and tasks. | — Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition**:
1. Move validated requirements to Validated and explain the evidence.
2. Move invalidated requirements to Out of Scope with a reason.
3. Add newly discovered requirements and decisions.
4. Recheck that the project description and core value remain accurate.

**After each milestone**:
1. Review the project scope and core value.
2. Reassess deferred work and constraints using observed results.
3. Update context with current evidence, user feedback, and known gaps.

---
*Last updated: 2026-12-21 after project scope approval*
