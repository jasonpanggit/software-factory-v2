# Phase 11: Single-Host Controller Safety and Operator Exits - Discussion Log

> Audit trail only. Planning and implementation agents use `11-CONTEXT.md`.

**Date:** 2026-12-30
**Areas discussed:** Controller, Interrupted ordinary runs, Existing tests, Operator exits (all four selected)

## Controller

| Question | Options | Selected |
|----------|---------|----------|
| What is "one controller"? | Orchestrator session with a lasting claim (recommended) / Checkout / Background holder process | Session |
| How is a second session stopped from launching a model in an ordinary run? | Commands refuse, skill stops spawning, limit recorded (recommended) / All roles through `dispatch` | Commands and skill |
| Runs in other repositories? | Refuse, one target (recommended) / Several targets / Unprotected, narrow HOST-03 | Refuse |
| Release the claim after a clean finish? | Yes (recommended) / No | Yes |
| May another checkout claim while the previous one has unfinished jobs? | No, with logged override (recommended) / Yes after approval | No |

## Interrupted ordinary runs

| Question | Options | Selected |
|----------|---------|----------|
| Job whose builder was running at takeover? | Continue only with proof (recommended) / Always abandon | Proof |

## Existing tests

| Question | Options | Selected |
|----------|---------|----------|
| Edit tests so ordinary runs require safety state? | Setup-only edits (recommended) / No edits, unprotected | Setup only |
| Retry limit? | Narrow the test and wire the budget (recommended) / Keep the test, clause unproven | Narrow |
| May the setup steps also take the session claim? | Yes, same conditions (recommended) / State creation only | Yes |

## Operator exits

| Question | Options | Selected |
|----------|---------|----------|
| Abandon and GitHub? | Write nothing, report leftovers (recommended) / Close PR and remove labels | Write nothing |
| New job after abandon? | Only after approval (recommended) / Automatically | Approval |
| Does an abandoned UNKNOWN job block a clear? | No (recommended) / Yes | No |

## the agent's Discretion

File, record and command names; token passing; how the Phase 8 claim serves short-lived commands; limit numbers.

## Deferred Ideas

Several targets per account; all roles through `dispatch`; GitHub cleanup on abandon.
