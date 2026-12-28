# Phase 06-03 readiness R2: BLOCKED

Read-only observation: 2026-12-27T15:08:54Z. The maintainer selected
`allow_read_only_observation` in the session's structured R2 decision for the
existing same-Mac runner, issue 30, and the two fixture paths below. The
optional usage threshold was initially left blank. The maintainer then
selected `inspect_and_set_70`, authorizing read-only inspection of
`merge-readback-next-checkout` and setting `usage_nano_credits` to
`70000000000` (70 CLI-reported AI credits) for this one attempt. Neither
decision authorizes spending, preparation writes, or Gate B entry.

Designated checkout:
`/Users/jasonmba/.copilot/session-state/4ccd485a-cec9-42c4-ac06-d2086d4dabba/files/merge-readback-next-checkout`.
Local observation: 2026-12-27T15:11:22Z. Scoped GitHub account and base
readback from this checkout: 2026-12-27T15:11:43Z.

Target repository: jasonpanggit/software-factory-v2-sandbox  
Base branch: main  
Issue number: 30  
Required check: factory-required-check  
Required check app ID: 15368

| Readiness item | Status | Sanitized evidence or blocker |
|---|---|---|
| Corrected controller | EVIDENCED | The reviewed 06-04 plan (`32a1b445329002e1aeed402ec03b5612d89020e7`) completed under Gate A. The final offline self-check passed 351 tests; Rubber Duck passed the implementation and exact-check-readback follow-up. No install or live behavior was verified. |
| Target, issue and base | EVIDENCED | Scoped GitHub metadata confirmed the public sandbox and default branch `main`, tip `aafe3acf979a0f38f10fbb37007cffc44ab254c0`, and [the open ordinary issue 30](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/30). Its title/body digest is `f7c603cbf38e53ca9dbbb53b5d01d1e79bf8c0696591315f17e33dd174be5f3b`. |
| Path envelope and grant | MISSING | The approved observation envelope names only `fixture/arithmetic.py` and `fixture/test_arithmetic.py`. Both are regular repository files at the observed base, with no `integer_sign` definition in the source file. The controller's positive-path guard passed offline; no runnable grant has been issued or bound to a selected checkout. |
| Checkout identity | EVIDENCED | The designated path is the checkout root and its origin matches the sandbox. Both local fixture paths exist and are canonical. |
| Local base | STALE | `HEAD`, local `main` and `origin/main` all resolve to `39785f3ff82da41f26553c3c449d151d8017fc84`, which does not match the confirmed current remote base above. No fetch, checkout update or install occurred. |
| Trusted live inputs and independent reviewer | MISSING | All five installed role profiles match the reviewed workspace. Seven installed runtime inputs differ; compatibility and exact live pins are unverified, and no independent live reviewer is bound or invoked. |
| GitHub CLI account and metadata permissions | EVIDENCED | The default GitHub CLI account matches the operator and GitHub reports repository read, push and admin permissions. This does not verify the bound Copilot account or an actual Git push. |
| Configured models and usage threshold | EVIDENCED | Installed configuration selects `gpt-6.2-sol` for all five roles and matches the base, merge and required-check settings. The threshold is `70000000000` nano-credits, checked between launches, not a hard cap. |
| Effective Copilot account and model entitlement | UNKNOWN | Prompt-free entitlement for the bound account is unverified; no Copilot session or model was started while prerequisites were blocked. |
| Check and repository policy | EVIDENCED | Observed policy matches the required check/app, admin enforcement, disabled force pushes/deletions, no required GitHub approving review or extra active branch rules, enabled merge commits and disabled GitHub auto-merge. The active normal push-triggered workflow at the observed base has blob `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`. This is metadata, not a check result. |
| Existing hook configuration | EVIDENCED | No active Git hooks or filesystem monitor were detected at the designated checkout. No checkout Copilot manifests were found, but the effective Copilot home contains hook manifests, which the ordinary controller rejects regardless of their contents. No hooks were executed, disabled or bypassed. |
| Future worktree hook configuration | UNKNOWN | No new worktree was created or inspected. |
| Dashboard evidence source | EVIDENCED | The reviewed workspace dashboard asset and a local browser are present; matching single-job rendering passed offline. No live job or rendered candidate outcome exists. |

Gate B is **NOT_ELIGIBLE**. Updating the stale base alone would not resolve
the Copilot hook restriction. The checkout requires separately authorized
preparation and a reviewed resolution of the hook restriction before a fresh
pin and entitlement check. Shared credentials are an accepted local residual
risk, not isolation. The original no-run records remain unchanged.
