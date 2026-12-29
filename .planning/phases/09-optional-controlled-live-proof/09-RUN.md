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
