---
phase: 11-single-host-controller-safety-and-operator-exits
plan: 09
status: complete
requirements-completed: []
---

# 11-09: limits, open items and the independent review

## Done

- `README.md`: every run needs safety state and a controller session; session commands, operator exits and
  claim limits (`fa4b273`, adjusted in `f30dfb4` and `daf5202`).
- `08-OPEN-ITEMS.md`: dated "Phase 11 status" section (`fa4b273`).
- `11-REVIEW.md`: one independent review, one re-check, dispositions.
- Review fixes: `f30dfb4` (findings 1, 2, 4), `daf5202` (the re-check's remaining part of finding 1).

## Not as planned

- The plan asks for blocking findings to be fixed. Findings 3 and 5 are open (design changes beyond the
  approved plans); findings 6 to 8 are recorded instead of fixed. The maintainer was asked and was not
  available, so no design change was made.
- `daf5202` has no independent check.
- One reference in the factory skill was edited outside the plan's file list (the README heading changed).

## Result

1183 tests OK, 0 real-home fallbacks, 1187 s at `daf5202` (macOS arm64, Python 3.14.7). Edit gate 14 of 14.

## Claim limits

See the README and `11-REVIEW.md`. Agent spawns and the orchestrator's and builder's own GitHub writes are
controlled by instruction only; role internals stay UNKNOWN; same OS user, another HOME and another host are
out of scope.

## NOT RUN

Linux, Python 3.10, CI, any real GitHub behaviour, `state-setup` or a lock check against the real HOME.
