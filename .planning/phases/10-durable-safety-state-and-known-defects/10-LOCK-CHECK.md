# Phase 10 lock check (O-17)

- **Date:** 2026-12-30
- **Commit:** `f501ddf` (the script itself is from `25f6096`)
- **Command, as typed:** `python3 -B scripts/check-lock-semantics.py "$HOME"`
- **Maintainer's answer to plan 10-04 Task 2:** "approve" (run it once under the real HOME), given in a form on
  2026-12-30. This is a receipt of the decision, not proof of identity.
- **Times run under the real HOME:** once.

## Observed under HOME

Exit status 0. Output:

```
operating system: Darwin 27.3.0
python: 3.14.7
filesystem: apfs
second-descriptor-refused: PASS
holder-rerequest-stays-exclusive: PASS
non-holder-refused: PASS
other-close-keeps-lock: PASS
inherited-descriptor-keeps-lock: PASS
killed-holder-releases: PASS
shared-locks-coexist: PASS
exclusive-refused-under-shared: PASS
shared-refused-under-exclusive: PASS
```

No `state device` line was printed, so the script found no existing safety state on another device than HOME. The
script exits non-zero when it cannot remove its `.factory-lock-check-` directory; it exited 0.

State filesystem result: PASS

## Temporary directory

`python3 -B scripts/check-lock-semantics.py "${TMPDIR:-/tmp}"`, same commit: exit status 0, the same operating
system, Python and filesystem lines, the same nine probes all `PASS`. No `.factory-lock-check-` directory was left
in that directory.

## What this shows

One host and one filesystem only. It does not cover another host, operating system, Python version or filesystem,
or a state directory later moved to another one. It shows the behaviour at the time of the run.
