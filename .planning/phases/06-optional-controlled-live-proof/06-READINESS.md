# Phase 06 readiness

## Phase 05 Entry Evidence

**MATCHED, offline only.** The accepted Phase 05-02 fixture-directory run had 19 passing test IDs after the frozen repo-root commands failed. T004b's import failed; standalone collection of the inner canary was a selector finding, not a separate observed run. Both T004 entry points agreed on 33 ordered rows: 32 PASS and one `UNKNOWN/LEGACY_SCOPE_UNCONFIRMED`, exit 2, and `live_acceptance=false`. Phase 05-03 closed the subsequent offline gap; it did not replace that run. UAT and verification accepted 6/6. The ordered rows below are reconstructed from the accepted summary and the two fixed static manifests, not a new test or raw-report replay.

## Phase 01 Readiness Reconciliation

The eight historical items below map to the v0.2 inputs; none carries over as a selected identity, policy, budget, permission or authorization. In particular, the v0.1 sandbox was not selected for v0.2. Phase 04 settled D-05/D-06 as design: stop future effects on loss of eligibility and resume the same job only with fresh eligibility and confirmed outcomes. This clarifies the older STATE wording, not the evidence or grant.

## One-time target metadata observation

**Initial read-only observation, 2026-12-24; at that time the repository was a candidate only.** The approved inspection found `jasonpanggit/software-factory-v2-sandbox` is public, active, and has default branch `main`. Classic branch protection on `main` requires `factory-required-check` from Actions app ID `15368`; strict checks are false. The branch-rules endpoint returned an empty active response. The candidate's `.github/workflows/factory-check.yml` is push-triggered.

These are repository and workflow metadata only. At the time of this initial observation, they did not prove that the required check attaches to a normal PR head, establish a compliant publisher identity or permissions, or select this repository as the final v0.2 target; no PR-head observation had yet been made. The later selection and PR-head evidence are recorded in the prose addendum below the frozen snapshot. This initial observation does not clear a readiness row or grant Gate B.

The successful normalized one-time qualification on 2026-12-24 inspected `jasonpanggit/software-factory-v2-sandbox@main`. The active branch-rules response was an empty list. Classic branch protection requires `factory-required-check` from Actions app ID `15368`, with `strict=false`. The Actions workflow list had `total_count=1`; its sole active workflow was ID `462161995`, name `Factory fixture`, at `.github/workflows/factory-check.yml`, with blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, event `push`, and job ID `fixture`. The run made four read-only API requests, made no model calls, and persisted no response data.

An earlier normalization attempt stopped with the fixed category `WORKFLOW_SHAPE_UNRECOGNIZED`; it emitted no policy facts and retained no raw response. Fresh explicit authorization permitted the successful run described above. This policy metadata read alone did not prove that the required check attaches to an actual PR head. The later separately authorized PR-head observation and maintainer selection are recorded in the prose addendum below the frozen snapshot.

## Readiness Matrix

| Area | Missing input |
|---|---|
| HOST-01 | The prose addendum records the planned target and one existing PR-head check that completed with failure; no successful check is observed. Publisher identity/permissions, canonical source, read-only collector, and freshness policy remain missing. |
| HOST-02 | Controller identity/authority, sole genesis and divergence policy, effect-exclusion and recovery evidence. Timing, CAS and host concurrency are not a fence. |
| INTAKE-01 | Permission-query identity/provenance, stable allowlist ownership/change process, durable nomination and revalidation policy. |
| Shared gates | T005 is fixed at zero model calls. T006 entitlement and usage budget remain unselected. No sandbox scope or Gate B grant. |

## Decision (frozen pre-T005 snapshot)

**BLOCKED.** At the time of this frozen snapshot, the candidate was not selected and no PR-head observation had been made. The later prose addendum records the planned target and one existing PR-head check with a failed conclusion; a successful check and the other required T005 bindings remain unevidenced. `PENDING_T005` and `PENDING_T006` are unobserved states, not execution or acceptance.

## Requirement Status

HOST-01 and HOST-02 are **BLOCKED**. INTAKE-01 is **PENDING_CONTROLLED_ACCEPTANCE**. Historical AC-08 remains **INCOMPLETE**; legacy suite and route probe remain **UNKNOWN/unrun**.

```json
{
  "decision": "BLOCKED",
  "gate_b": "NOT_GRANTED",
  "target_selection": {"v2_target_ref": null, "v01_reuse": false, "v01_reuse_explicitly_selected": false},
  "requirements": {"HOST-01": "BLOCKED", "HOST-02": "BLOCKED", "INTAKE-01": "PENDING_CONTROLLED_ACCEPTANCE"},
  "legacy_suite": "UNKNOWN/unrun",
  "route_probe": "UNKNOWN/unrun",
  "decision_reconciliation": {
    "topic": "D-05/D-06",
    "status": "SELECTED_DESIGN_NOT_AUTHORITY",
    "source_refs": [".planning/STATE.md:80", ".planning/phases/04-design-readiness/04-CONTEXT.md:31-32", ".planning/phases/04-design-readiness/04-READINESS.md:3"]
  },
  "phase01_reconciliation": [
    {"id": "disposable_target", "source_item": "Disposable target repository", "historical": true, "maps_to": ["target_branch_policy"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:25"]},
    {"id": "target_identity", "source_item": "Target identity", "historical": true, "maps_to": ["target_branch_policy"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:26"]},
    {"id": "target_visibility", "source_item": "Target visibility", "historical": true, "maps_to": ["target_branch_policy"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:27"]},
    {"id": "test_identities", "source_item": "Test identities", "historical": true, "maps_to": ["publisher_check_path", "intake_permission_query", "allowlist_identity", "controller_shared_authority", "read_only_collector"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:28"]},
    {"id": "permissions", "source_item": "Permissions", "historical": true, "maps_to": ["publisher_check_path", "intake_permission_query", "controller_shared_authority", "effect_fence_recovery", "read_only_collector"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:29"]},
    {"id": "repo_policy", "source_item": "Repository protections and policy (including merge authority)", "historical": true, "maps_to": ["target_branch_policy", "publisher_check_path", "gate_b_scope"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:30"]},
    {"id": "model_entitlement", "source_item": "Copilot CLI model entitlement (active account and organization)", "historical": true, "maps_to": ["t006_model_usage"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:31"]},
    {"id": "usage_limit", "source_item": "Authorized usage limit", "historical": true, "maps_to": ["t005_model_calls", "t006_model_usage"], "source_refs": [".planning/phases/01-planning-validation-readiness/01-READINESS.md:32"]}
  ],
  "readiness": [
    {"id": "target_branch_policy", "input_status": "MISSING", "observation_status": "PENDING_T005", "bindings": {}, "affected_requirements": ["HOST-01", "HOST-02", "INTAKE-01"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:9"]},
    {"id": "publisher_check_path", "input_status": "MISSING", "observation_status": "PENDING_T005", "bindings": {}, "affected_requirements": ["HOST-01"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:10-11"]},
    {"id": "intake_permission_query", "input_status": "MISSING", "observation_status": "PENDING_T006", "bindings": {}, "affected_requirements": ["INTAKE-01", "HOST-02"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:12"]},
    {"id": "allowlist_identity", "input_status": "MISSING", "observation_status": "PENDING_T006", "bindings": {}, "affected_requirements": ["INTAKE-01"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:13"]},
    {"id": "durable_request", "input_status": "MISSING", "observation_status": "PENDING_T006", "bindings": {}, "affected_requirements": ["INTAKE-01", "HOST-02"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:14"]},
    {"id": "controller_shared_authority", "input_status": "MISSING", "observation_status": "PENDING_T005", "bindings": {}, "affected_requirements": ["HOST-02"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:15-16"]},
    {"id": "genesis_divergence", "input_status": "MISSING", "observation_status": "PENDING_T006", "bindings": {}, "affected_requirements": ["HOST-02"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:16"]},
    {"id": "effect_fence_recovery", "input_status": "MISSING", "observation_status": "PENDING_T005", "bindings": {}, "affected_requirements": ["HOST-02", "INTAKE-01"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:17"]},
    {"id": "canonical_source", "input_status": "MISSING", "observation_status": "PENDING_T005", "bindings": {}, "affected_requirements": ["HOST-01", "HOST-02"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:16-18"]},
    {"id": "read_only_collector", "input_status": "MISSING", "observation_status": "PENDING_T005", "bindings": {}, "affected_requirements": ["HOST-01"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:19"]},
    {"id": "source_freshness_liveness", "input_status": "MISSING", "observation_status": "PENDING_T006", "bindings": {}, "affected_requirements": ["HOST-01"], "source_refs": [".planning/phases/04-design-readiness/04-READINESS.md:20"]},
    {"id": "t005_model_calls", "input_status": "EVIDENCED", "observation_status": "NOT_APPLICABLE", "model_calls": "ZERO", "affected_requirements": ["HOST-01", "HOST-02", "INTAKE-01"], "source_refs": ["specs/002-controlled-multi-host-proof/tasks.md:59"]},
    {"id": "t006_model_usage", "input_status": "MISSING", "observation_status": "PENDING_T006", "bindings": {}, "affected_requirements": ["HOST-01", "HOST-02", "INTAKE-01"], "source_refs": [".planning/ROADMAP.md:137"]},
    {"id": "sandbox_scope", "input_status": "MISSING", "observation_status": "NOT_RUN", "affected_requirements": [], "source_refs": [".planning/phases/06-optional-controlled-live-proof/06-01-PLAN.md#closed-scenario-inventory"]},
    {"id": "gate_b_scope", "input_status": "MISSING", "observation_status": "NOT_RUN", "affected_requirements": ["HOST-01", "HOST-02", "INTAKE-01"], "source_refs": [".planning/ROADMAP.md:137", ".planning/phases/06-optional-controlled-live-proof/06-GATEB-DECISIONS.md#reporting-only-scope"]}
  ],
  "phase05": {
    "reconciliation": {"status": "MATCHED", "blocker_refs": []},
    "verification": "passed",
    "uat": "complete",
    "ac08_status": "INCOMPLETE",
    "live_acceptance": false,
    "t004_source_refs": [".planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md", ".planning/phases/05-offline-fixture-slice/05-03-SUMMARY.md", ".planning/phases/05-offline-fixture-slice/05-UAT.md", ".planning/phases/05-offline-fixture-slice/05-VERIFICATION.md"],
    "t004_manifest_refs": ["offline_fixtures/phase05/_report.py", "offline_fixtures/phase05/test_report.py"],
    "ac08_source_refs": [".planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md", ".planning/phases/05-offline-fixture-slice/05-UAT.md", ".planning/phases/05-offline-fixture-slice/05-VERIFICATION.md"],
    "accepted_deviation_ref": ".planning/phases/05-offline-fixture-slice/05-02-SUMMARY.md#accepted-verification-deviation",
    "t004_inventory_digest": "2612598b66e2d41fd21ce2db80b2d65e8dbcb238c09a846ab6ee48d33a84587f",
    "t004_deviation_digest": "5c5212e7e2fc729833819507d987cb9bc5e2191ffb65be8f4142dc2820238ce5",
    "t004_total_rows": 33,
    "t004_pass_count": 32,
    "t004_unknown_count": 1,
    "t004_unknown_id": "UNKNOWN/LEGACY_SCOPE_UNCONFIRMED",
    "t004_verification_deviation": {
      "root_command_outcomes": {"T003": "PROJECTION_NOT_PASS", "T004a": "FIXTURE_IMPORT_FAILURE", "T004b": "FIXTURE_IMPORT_FAILURE"},
      "t004b_selector_finding": "WOULD_COLLECT_INNER_CANARY_NOT_OBSERVED_STANDALONE",
      "accepted_run_cwd": "offline_fixtures/phase05",
      "accepted_run_command": "python3 -B -E -s -m unittest -v test_projection.ProjectionTests test_tracer.TracerTests test_isolation.Phase05BoundaryTests test_report.ReportContractTests",
      "accepted_run_exit_code": 0,
      "accepted_run_stdout": "EMPTY",
      "accepted_test_ids": [
        "test_projection.ProjectionTests.test_stale_head_evidence",
        "test_projection.ProjectionTests.test_successful_empty",
        "test_projection.ProjectionTests.test_stale_source",
        "test_projection.ProjectionTests.test_unavailable_source",
        "test_projection.ProjectionTests.test_active_job_liveness",
        "test_projection.ProjectionTests.test_five_minute_heartbeat_and_source_boundary",
        "test_projection.ProjectionTests.test_last_known_stage",
        "test_tracer.TracerTests.test_end_to_end_verdicts",
        "test_isolation.Phase05BoundaryTests.test_legacy_isolation_is_fixed_unknown_without_launching",
        "test_isolation.Phase05BoundaryTests.test_unrelated_exception_is_not_reclassified",
        "test_report.ReportContractTests.test_typed_unknown_is_nonzero",
        "test_report.ReportContractTests.test_wrong_policy_result_is_fail",
        "test_report.ReportContractTests.test_failures_errors_and_subtests",
        "test_report.ReportContractTests.test_skip_and_missing_counts",
        "test_report.ReportContractTests.test_phase05_legacy_unknown_never_launches",
        "test_report.ReportContractTests.test_progress_without_footer_is_unknown",
        "test_report.ReportContractTests.test_inventory_executes_named_selectors",
        "test_report.ReportContractTests.test_full_inventory_reports_32_pass_one_legacy_unknown",
        "test_report.ReportContractTests.test_envelope_and_canonical_entry"
      ],
      "accepted_test_count": 19,
      "maintainer_accepted_fixture_scope": true,
      "report_entrypoint_count": 2,
      "report_exit_code": 2,
      "live_acceptance": false
    },
    "t004_rows": [
      {"name": "Nomination provenance", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Deduplication", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Edited-request invalidation", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Deleted-request invalidation", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "PR-comment rejection", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Permission denial", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Permission uncertainty", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Fresh nomination after terminal completion", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Pause on permission loss", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Fresh authorized resume", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "UNKNOWN outcome", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Unbound effect permission", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Bounded retry", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Unique attempt identities", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Late-write quarantine", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Controller contention", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Stale revisions", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "State genesis", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "State divergence", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "CAS-only handoff refusal", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Ambiguous-effect replay refusal", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Timeout and heartbeat takeover refusal", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Job-failure isolation", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Shared-authority pause", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Wake-up-only reconciliation", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Stale-head evidence", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Successful-empty", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Stale source", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Unavailable source", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Active-job liveness", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Five-minute heartbeat and source boundary", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "Last-known stage", "verdict": "PASS", "reason": "ASSERTIONS_MET"},
      {"name": "v0.1 regression isolation", "verdict": "UNKNOWN", "reason": "LEGACY_SCOPE_UNCONFIRMED"}
    ]
  }
}
```

## Maintainer-Selected Planned v0.2 Target — 2026-12-24

**Prose addendum only; outside the frozen pre-T005 machine-readable snapshot above.** The maintainer selected `jasonpanggit/software-factory-v2-sandbox@main` as the planned v0.2 proof target. The supplied workflow identity is workflow `Factory fixture`, blob SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, event `push`, job ID `fixture`, display name `factory-required-check`. One existing same-repository open, non-draft PR `#3` targets `main`; its exact head SHA is `1e4682ce2a949f39716fb1031002e7dbfeb4216e`. A completed `factory-required-check` run from Actions app ID `15368` is attached to that exact head and concluded `failure`.

No check logs or failure details were inspected. The exact check name/source and its attachment to this actual PR head are evidenced; a successful check is not. The `push`-triggered workflow metadata is not by itself disqualifying because it can run on a same-repository PR branch push.

This is a planning selection and evidence record only. It implies no proof acceptance, successful check, readiness clearance, or Gate B authority. The frozen JSON must retain `target_selection.v2_target_ref: null` and all its bytes; the old snapshot remains a historical pre-T005 record and cannot consume this new selection. A new reviewed readiness snapshot is required before T005 may consume the planned target. Readiness remains `BLOCKED`, Gate B remains `NOT_GRANTED`, HOST-01/HOST-02 remain `BLOCKED`, INTAKE-01 remains `PENDING_CONTROLLED_ACCEPTANCE`, AC-08 remains `INCOMPLETE`, and the legacy suite and route probe remain `UNKNOWN/unrun`; every other readiness status is unchanged.

### Current target branch-policy read (2026-12-24)

**Separately authorized, read-only policy metadata.** The GitHub CLI identity matched the planned operator `jasonpanggit`. The active branch-rules read for `jasonpanggit/software-factory-v2-sandbox@main` returned zero rules. Classic branch protection requires `factory-required-check` from Actions app ID `15368`; strict checks are false, administrator enforcement is enabled, zero approving reviews are required, and force pushes and deletions are disabled. This matches the earlier recorded policy metadata.

This read did not inspect workflow files, pull requests, or check runs. It does not establish a successful normal PR-head trigger, publisher eligibility, or merge authority. It does not change the frozen readiness JSON or any status, and grants no Gate B, T005/T006, or live-work authority. Publisher identity/trigger, controller/fence/recovery, canonical source/collector/freshness, intake permission/allowlist, and T006 model/usage evidence remain unresolved.

### Existing PR-head check-step metadata (2026-12-24)

**Separately authorized, read-only check metadata.** PR `#3` still targeted `main` at exact head `1e4682ce2a949f39716fb1031002e7dbfeb4216e`. The matching `factory-required-check` from Actions app ID `15368` was completed with conclusion `failure`. Its job had the same name; `Set up job`, checkout, post-checkout, and job completion succeeded, while `Check synthetic fixture` failed. No logs, annotations, or artifacts were read.

This identifies the failed step label only; the cause and whether the failure was expected remain unknown. It is one failed exact-head run, not a successful check, publisher qualification, proof acceptance, or readiness clearance. No readiness status or frozen record changes.

### Workflow definition at the recorded blob (2026-12-24)

**Separately authorized, read-only source inspection; no execution.** The fetched blob matched SHA `4bd017b4c5e099c2957bbc96fb57a6b71ce67df0`, with workflow name `Factory fixture` and job ID `fixture`; its event was previously recorded as `push`. The source declares steps `Check synthetic fixture` and `Check for first-attempt failure marker`. The failed step has a `run` block; the limited static scan did not identify a standalone unconditional nonzero-exit or `false` command. The second declared step was absent from the returned run-step metadata; the reason is unknown.

This limited inspection does not establish the failure cause or whether the failure was expected. No workflow code was executed or changed, and the run was not repeated. The single failed check remains insufficient for readiness clearance or Gate B.

### Existing check summary read (2026-12-24)

**Separately authorized, read-only metadata.** The exact check and head binding matched, but the provider returned no title or summary (`NO_SUMMARY`). No logs, annotations, or artifacts were read. The failure cause remains unknown; this result does not change readiness or authorize a rerun.

### Sanitized failed-step diagnostic outcome

`SENSITIVE_OR_UNCLASSIFIED`
