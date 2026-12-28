# Phase 06-03 readiness — BLOCKED

Read-only review recorded at 2026-12-27T14:32:43Z. Scope: one ordinary attempt on the existing same-Mac v1 runner. No retry, queue intake, or hosted recovery. The shared credential arrangement remains an accepted local residual risk, not isolation.

Target repository: jasonpanggit/software-factory-v2-sandbox
Base branch: main
Issue number: 30
Required check: factory-required-check
Required check app ID: 15368

| Readiness item | Status | Sanitized evidence or blocker |
|---|---|---|
| Target and issue | EVIDENCED | The maintainer's run request nominates the just-created [issue 30](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/30). The approved read-only GitHub check confirmed the public sandbox, its `main` default branch, and the open ordinary issue with the expected task and two fixture paths. |
| Operator, runner, reviewer, and permissions | UNKNOWN | The read-only GitHub CLI identity matched `jasonpanggit`; repository metadata reports admin and push roles. This does not verify the exact runner checkout, its effective Copilot account or repository-write capabilities, or the pinned reviewer configuration. |
| Exact source path grant | MISSING | `fixture/arithmetic.py` and `fixture/test_arithmetic.py` exist on `main`; `integer_sign` is not already defined. `job create --nominated` and `job candidate` do not enforce a positive `source_paths` grant. The existing grant-bound driver enforces that scope, but it starts with the intentional-failure scenario and reaches clean verification only through a retry. There is no supported one-attempt route with the required grant enforcement. See `factory/bin/job:780`, `factory/bin/job:1070`, `factory/bin/_nominated_grant.py:354`, and `factory/bin/_nominated_validation.py:18`. |
| Model, entitlement, and usage ceiling | MISSING | No operator-supplied finite ceiling is recorded for this attempt. The project checkout's config pins the nominated legacy model to `gpt-6-luna`; the planned proof model is `gpt-6.2-sol`. The exact sandbox runner policy and its account-bound entitlement have not been verified. No model was invoked or substituted. |
| Check and repository policy | EVIDENCED | Read-only metadata matched the active push workflow and known blob, required check and app, PR protection with administrator enforcement, disabled force pushes/deletions, zero required GitHub approvals, no additional active branch rules, enabled merge commits, and disabled GitHub auto-merge. This is configuration evidence, not a check result on a new candidate. |
| Scoped effects and evidence verifier | MISSING | The intended one-attempt operation approvals remain separate and ungranted. The plan verifier reads `job.repository`, which the nominated job schema does not persist; it cannot bind a normal job to readiness even if the run succeeds. See `06-03-PLAN.md:208` and `factory/bin/job:804`. Rubber Duck independently confirmed both runner/plan mismatches. |
| Rendered dashboard evidence | UNKNOWN | There is no attempt, candidate, or rendered outcome to bind. No dashboard was opened. |

Gate B is not eligible. No factory job, model invocation, credentials inspection, check trigger, or sandbox write was performed during this readiness review. The previous issue-creation exception and older pilot receipts do not grant run authority.
