# Phase 06 scope dispositions

## Reporting-only scope

The maintainer approved `approve_reporting_only` in the structured **Phase 06 local reporting** decision. It covers the named local reads, static parsing of the two Phase 05 manifests, the five reporting files, and the pinned digest helper and three report verifiers. No protected checkpoint was presented. This is not a Gate B response.

| Branch | Disposition | Blocker |
|---|---|---|
| T005 | NOT_ELIGIBLE | Reporting-only scope; readiness is BLOCKED. |
| T006 | NOT_ELIGIBLE | Reporting-only scope; T005 did not run. |
| T006-AC08-CLOSURE | NOT_ELIGIBLE | Reporting-only scope; no authorized legacy audit or independently evidenced guard and runner controls. |

```json
{
  "T005": {"human_response": null, "human_disposition": "NOT_ELIGIBLE", "scope_match": "INCOMPLETE", "blocker_refs": ["06-GATEB-DECISIONS.md#reporting-only-scope", "06-READINESS.md#decision"]},
  "T006": {"human_response": null, "human_disposition": "NOT_ELIGIBLE", "scope_match": "INCOMPLETE", "blocker_refs": ["06-GATEB-DECISIONS.md#reporting-only-scope", "06-T005-REPORT.md#scenario-outcomes"]},
  "T006-AC08-CLOSURE": {"human_response": null, "human_disposition": "NOT_ELIGIBLE", "scope_match": "INCOMPLETE", "blocker_refs": ["06-GATEB-DECISIONS.md#reporting-only-scope", "06-T006-REPORT.md#offline-fixture-ac-08-closure"]}
}
```

## One-time read-only target metadata inspection

On 2026-12-24, the maintainer separately authorized a one-time sanitized, read-only inspection of `jasonpanggit/software-factory-v2-sandbox@main` for repository metadata, branch protection/rules, and required-check identity/trigger metadata. The inspection found a public, active repository with default branch `main`; classic protection requires `factory-required-check` from Actions app ID `15368` with strict checks disabled; no active ruleset required-check entries were returned; and the active `.github/workflows/factory-check.yml` includes a `fixture` job.

At the time of this authorization, it was not a Gate B response, target selection, T005/T006 grant, or live acceptance, and no PR-head observation had yet been made. The later planned-target selection and separately authorized existing-PR check read are recorded below. No credential values or authentication output were inspected or recorded; no permissions changed, GitHub writes, Actions/model runs, sandbox activity, or T005/T006 observations occurred.

## Successful normalized qualification record

The successful normalized one-time qualification inspected `jasonpanggit/software-factory-v2-sandbox@main`. The active branch-rules response was an empty list. Classic branch protection requires `factory-required-check` from Actions app ID `15368`, with `strict=false`. The Actions workflow list had `total_count=1`; its sole active workflow was ID `462161995`, name `Factory fixture`, path `.github/workflows/factory-check.yml`, blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, event `push`, and job ID `fixture`. The run made four read-only API requests, made no model calls, and persisted no response data.

An earlier normalization attempt stopped with the fixed category `WORKFLOW_SHAPE_UNRECOGNIZED`; it emitted no policy facts and retained no raw response. Fresh explicit authorization permitted the successful run described above. This policy metadata read alone did not prove that the required check attaches to an actual PR head. The later separately authorized read below provides one existing PR-head observation. This qualification itself is not target selection, a Gate B response, a T005/T006 grant, or live acceptance.

## Maintainer-Selected Planned v0.2 Target — 2026-12-24

This prose-only addendum records the maintainer's selection of `jasonpanggit/software-factory-v2-sandbox@main` as a planned v0.2 proof target. It is not a Gate B response, does not alter any structured disposition or existing authorization, and grants no readiness clearance, proof acceptance, or T005/T006 authority.

The supplied workflow identity is workflow `Factory fixture`, blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, event `push`, job ID `fixture`, display name `factory-required-check`. One existing same-repository open, non-draft PR `#3` targets `main`, at exact head SHA `1e4682ce2a949f39716fb1031002e7dbfeb4216e`. A completed `factory-required-check` run from Actions app ID `15368` is attached to that exact head and concluded `failure`. No check logs or failure details were inspected. The exact check name/source and attachment to this actual PR head are evidenced, but success is not. The `push` trigger is not by itself disqualifying because it can run on a same-repository PR branch push.

The existing structured Gate B dispositions remain unchanged. The frozen readiness snapshot still records no selected target and cannot consume this planning decision; a new reviewed readiness snapshot is required before T005 may consume the planned target.

### Current target branch-policy read (2026-12-24)

A separately authorized, read-only policy check matched GitHub CLI identity `jasonpanggit`. For `jasonpanggit/software-factory-v2-sandbox@main`, the active branch-rules read returned zero rules; classic branch protection requires `factory-required-check` from Actions app ID `15368`, with strict checks disabled, administrator enforcement enabled, zero approving reviews required, and force pushes/deletions disabled. The read did not inspect workflows, pull requests, or check runs and made no changes.

This is current target-policy metadata only, not a Gate B response, T005/T006 grant, successful trigger observation, publisher qualification, or proof acceptance. All structured dispositions and frozen reports remain unchanged; a new reviewed readiness snapshot is still required before T005 can consume the planned target.

### Existing PR-head check-step metadata (2026-12-24)

A separately authorized, read-only read verified PR `#3` still targeted `main` at exact head `1e4682ce2a949f39716fb1031002e7dbfeb4216e`. Its matching `factory-required-check` from Actions app ID `15368` completed with failure; the job metadata shows `Check synthetic fixture` as the failed step and the other reported steps succeeded. No logs, annotations, or artifacts were read, so the cause and whether the failure was expected remain unknown. This does not establish a successful check or grant Gate B/T005/T006 authority.

### Workflow-blob inspection (2026-12-24)

The separately authorized source read matched blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`. It identifies workflow `Factory fixture`, job `fixture`, and the previously recorded `push` event. The workflow declares `Check synthetic fixture` and `Check for first-attempt failure marker`; a limited static scan found a run block for the failed step but no standalone unconditional nonzero-exit or `false` command. The second declared step was absent from the returned run metadata. The cause and intent remain unknown; no code was executed, no run was repeated, and no authority or readiness status changes.

### Existing check summary read (2026-12-24)

The separately authorized read matched the exact check and head, but both provider output fields were empty (`NO_SUMMARY`). No logs, annotations, or artifacts were read. The failed check remains unexplained; the read grants no Gate B, T005/T006, or rerun authority.

### Sanitized failed-step diagnostic outcome

`SENSITIVE_OR_UNCLASSIFIED`
