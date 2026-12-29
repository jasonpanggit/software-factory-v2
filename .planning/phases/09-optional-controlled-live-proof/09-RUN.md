# Phase 9 live attempt 1 (2026-12-29)

**Result: BLOCKED at `advance-spec`. Phase 9 is not proven.** Gate B allowed one attempt and it is used.

Target `jasonpanggit/software-factory-v2-sandbox`, issue #33, comment 8190101995, run
`ebb6038949d147ab9e485627c9f92f32`, factory files from `9d6b4ba`.

| Step | Result | Note |
|---|---|---|
| Bind the comment (`nominate`) | PASS | numeric user id 73123860 |
| `init`, `preflight` | PASS | issue, protection, base and account read live |
| `create`, `route` | PASS | job `001-add-an-integer-divisibility` admitted |
| `advance-spec` | FAIL | `git fetch` could not run; recorded as not confirmed |
| `spec-writer` to `verify-ordinary` | SKIP | not run; no factory role was launched |
| Dashboard view of the nomination | PASS | nominator, comment link, `matched`, pause protection unavailable |

**Cause (reproduced in a throwaway copy):** the session ran the controller with a stripped environment. The `git`
on its `PATH` is the Copilot app's bundled copy, which needs `GIT_EXEC_PATH` to find `git-remote-https`. With that
variable restored the same `advance` call succeeds in a copy. This was an operator setup error, not a factory
defect.

**Effects left:** sandbox issue #33 and its comment. No branch, PR or merge. The run directory is kept outside the
repository as evidence; do not resume it.

**What the attempt showed**

- The pinned environment must be tested before `init` (`git ls-remote`, the push checks, `gh`, `copilot`). The
  runbook's push check was not run this time.
- The controller discards the failed subprocess's error output, so the cause had to be reproduced by hand.
- Sandbox `main` needs no factory files: the runner checkout carries them, with a sandbox `factory/checks.sh`.
- The dashboard did not get past "connecting…" in the app's browser panel; it rendered in headless Chrome. The
  "Validation report" link is hard to read and the outcome badge overflows the card.

INTAKE-01 and HOST-02 remain unmet.

# Phase 9 live attempt 2 (2026-12-29)

**Result: COMPLETE, overall verdict PASS** for the reduced operator-run nomination path, under the second Gate B.

Run `e4cb68ed128b4c89bd7afcea1eb90661`, job `001-add-an-integer-divisibility`, issue #33, comment 8190101995, new
runner checkout, factory files from `9d6b4ba`, `gpt-6-luna`.

| Scenario | Result | Note |
|---|---|---|
| Comment bound, admitted and built | PASS | builder could not run the tests itself (command permission denied) and reported a checks-only `BLOCKED` |
| Runner check and committed gate | PASS | 23 fixture tests |
| Publish and required check | PASS | sandbox PR #34, head `1ec09ab`, `factory-required-check` |
| Code review and approver | PASS | no findings; `APPROVE` |
| Merge and read-back | PASS | merge commit `736672bb0b5b`; issue #33 closed |
| Dashboard | PASS | nominator, comment link, `matched`, pause protection unavailable, final card under Done |
| Refusal of a removed, edited or revoked nomination | SKIP | not exercised live; offline tests only |
| Pause, resume, claim, queue, recovery, cross-host | SKIP | not part of this path |

Four role launches, 1.898 CLI-reported AI credits. Every protected step was approved by the maintainer through a
form; the session wrote the receipt and approval files and ran the commands.

**Needed outside the factory:** `GIT_EXEC_PATH` kept in the controller's environment; a `gh` credential helper set
in the runner checkout's local git config (the push test failed without it); the sandbox `factory/checks.sh`.

**Dashboard defects seen**

- Fixed afterwards: before publication the view dropped the `not-started` publication value, so a normally paused
  job showed "outcome unconfirmed" and "Invalid operation state". It also dropped the in-progress merge values, so
  an interrupted merge would have read "not attempted". The report link and the card overflow are fixed too.
- Open: the credit total lags the latest role until a later step.
- Open: an unrecognized merge value is still dropped without a warning. No current writer produces one.
- Open: the page did not load its data in the app's browser panel.
- By design: a stored checkpoint view is served only with the dashboard file that produced it, so view an old run
  from its own checkout.

This is live evidence for the reduced slice only. INTAKE-01 and HOST-02 remain unmet.
