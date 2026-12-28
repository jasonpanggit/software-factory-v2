# Phase 03: Automated End-to-End Validation - Pattern Map

**Mapped:** 2026-12-22  
**Files classified:** 10 (6 existing touchpoints, 4 proposed splits)  
**Git-tracked source analogs:** 0 / 10; current checkout seams are mapped below.

## Scope and Checkout Provenance

This map covers reporting and rendered proof for the existing nominated validator (D-01–D-11, TEST-01–03, AV-07/AV-T06). It does not reopen orchestration or merge policy. `.planning/STATE.md` still places the project at Phase 02 verification with Gate B unresolved. The supervised run is prior evidence, not proof of this automated entry point or authorization to run it again. No phase research was supplied. Use the nominated contract in `specs/001-single-issue-pipeline/automation-plan.md` for this work; the synthetic examples in AC-10/T004/T005 are not instructions to change or run that interface.

`git ls-files` returned no tracked implementation or test sources under `factory/` or `tests/`, and no submodule or tracked code origin was found. `git ls-files --others --exclude-standard` lists the relevant files there as **pre-existing, non-ignored working-tree source**, not installed mirrors. The implementation paths below are local edit targets, current contracts, or test seams, **not tracked copy-from assignments**. By contrast, `factory/jobs/` and `.worktrees/` are ignored runtime data, not source. Nothing was staged. The tracked `.planning/codebase/CONVENTIONS.md` and `.planning/codebase/TESTING.md` are convention references, not substitutes for the current code.

## File Classification

Proposed names indicate separable responsibilities, not required new modules or a prescribed artifact layout.

| New / Modified File | Role | Data Flow | Closest Tracked Source Analog | Match Quality |
|---|---|---|---|---|
| `tests/nominated_validation.py` | controller | request-response | None | Current CLI integration seam |
| `factory/bin/_validation_state.py` | store | file-I/O | None | Current manifest integration seam |
| `factory/bin/_nominated_runner.py` | service | event-driven | None | Current checkpoint integration seam |
| `factory/dashboard.html` | component | request-response | None | Current static dashboard integration seam |
| `factory/bin/_validation_report.py` (proposed) | utility | transform | None | No run-level renderer; local formatting seam below |
| `factory/bin/_dashboard_proof.py` (proposed) | service | request-response | None | No browser harness; existing DOM and checkpoint seams below |
| `tests/test_nominated_integration.py` | test | batch | None | Current CLI and two-attempt test seam |
| `tests/test_validation_state.py` | test | file-I/O | None | Current persistence test seam |
| `tests/test_validation_report.py` (proposed) | test | transform | None | Existing offline evidence and usage fixtures |
| `tests/test_dashboard_proof.py` (proposed) | test | request-response | None | Existing render tests are Node-only, not browser proof |

## Pattern Assignments

### Run report and manifest — `tests/nominated_validation.py`, `factory/bin/_validation_state.py`, proposed `factory/bin/_validation_report.py`

- **CLI shape:** `tests/nominated_validation.py:9–23,71–82,103–135` uses `argparse`, `Path`, and local modules via the `factory/bin` path. `envelope(root, run)` exposes `run_id`, `status`, `active`, `pending`, `approval_fields`, `scenarios`, `dashboard`, `usage`, `blocker`, and `recovery`. `main()` reloads under `locked_run` after `prepare`/`resume`, prints one JSON object to stdout, and uses JSON on stderr for errors. Add report path and concise verdict/status summary without making stdout unparsable; an added JSON field or a separate human-readable stderr line fits the existing interface. `status` is a read path, not a reason to resume an action, launch a browser, or regenerate evidence.
- **Storage:** `tests/nominated_validation.py:26–57` requires a pre-existing state directory, the state file outside the nominated checkout, and creates it with exclusive `0600` access. `factory/bin/_validation_state.py:26–45,103–154` creates version 1 with `failing-check` and `success` entries (`result: UNKNOWN`, `job: None`), a top-level `dashboard: UNKNOWN`, and separate operation `status`. `locked_run` checks owner-only regular files and takes the sidecar lock. `save_run` writes a same-directory temporary file, flushes and fsyncs, replaces, and syncs the directory. Use that persistence boundary for run evidence; a derived artifact is not a second ledger. Missing fields on older records mean not observed, not PASS; do not backfill old proof.
- **Evidence inputs:** `factory/bin/_nominated_remote.py:43–74` (`verify_failure`, `verify_success`) adds `result="PASS", evidence=...` to the run only after the corresponding predicate passes. `factory/bin/_nominated_evidence.py:26–45,48–121` returns job ID, PR number, full head/base, required check name/app, `remote_check`, and `pr_state`; retry evidence also records `first_pr`. The failure scenario's PASS means the required check actually **failed** at the original head and the PR was OPEN, not that the check passed. Retry verification requires a distinct job/branch/PR/head, exact-head gate/review/decision reports, authorized confirmed merge, and an unchanged failing first attempt.
- **Schema gap:** The verified scenario dictionaries do not separately store PR URL, local gate, review verdict, technical decision, or merge detail. The run has a single top-level blocker, and CLI usage is computed from job sidecars, not persisted by `envelope()`. To make Markdown a manifest projection, any additional display facts needed must come from the existing bound observations and be recorded with their attempt/head, or be shown as absent/unverified. Do not scrape mutable UI text, dump approval contexts or builder reports, or fetch fresh GitHub data to format Markdown. For usage use the `report_usage` result (`factory/bin/_nominated_usage.py:13–54`), which distinguishes complete/partial/unavailable and invocation-count completeness, rejects duplicate invocation IDs, and labels units CLI-reported, not an invoice. A measured zero is not missing usage.
- **Local formatting seam:** `factory/bin/gate:78–94` (`gate`) produces a compact evidence artifact with a verdict, commit, `## Summary` bullets, and a short console line. Reuse that organization, not the job-local path, log dump, truncated commit, or gate execution:

  ```python
  f"GATE: {verdict}\nCOMMIT: {commit}\n\n"
  "## Summary\n" + "\n".join(f"- {s}" for s in summary) + "\n\n"
  ```

  The run report should name both scenarios, verdicts, exact PRs/heads, local and remote check/review/decision/merge evidence as available, blockers, usage availability, and dashboard checkpoint outcomes. Show `PAUSED` separately. Refresh from the committed run snapshot after confirmed actions and pauses, including pending-action preparation. A report write/display error must not turn a confirmed factory action into an uncertain action or make it eligible for replay.

### Checkpoint persistence — `factory/bin/_nominated_runner.py`, proposed `factory/bin/_dashboard_proof.py`

- **Hook boundaries:** `factory/bin/_nominated_validation.py:16–27` orders the first attempt through `remote-check`, `park`, `verify-failure`; retry ends `merge`, `verify-success`. `factory/bin/_nominated_runner.py:9–25` (`prepare`) saves a pending action without running it. `execute` at lines 28–60 injects `operation_executor` and `context_reader`, saves the start before external effects, then saves the outcome. The existing confirmed branch ends with:

  ```python
  if expected == "verify-failure":
      run["scenario"], run["cursor"] = "success", 0
  elif expected == "verify-success":
      run["status"] = "COMPLETE"
  else:
      run["cursor"] += 1
  save_run(path, run)
  ```

  Identify the checkpoint by the confirmed operation, not the now-advanced `run["scenario"]`. Observe the failure board after `park` and confirmed failure verification, **before retry executes**. Observe the final board after confirmed retry verification, asserting both cards again. Bind observations to each confirmed snapshot (run, checkpoint, job/PR/head); retain separate records so the final observation cannot overwrite or impersonate the earlier one. Do not put proof collection in a path that catches an observation failure as an uncertain GitHub mutation. Persist browser failures separately from `active`, the approval digest, and action history.
- **What the browser proves:** Wait for the real dashboard to finish its async job/round reads and show the expected run rather than sleeping for one interval. Assert the actual job elements, placement, PR/issue links, full heads, and displayed check/review/merge evidence against the bound expectations below. Save the assertion outcomes and observed values (or a structured reason why they could not be observed) to the run evidence, with checkpoint/time and screenshot reference or warning. Use distinct screenshot artifacts for the two checkpoints. A screenshot is supporting evidence; a screenshot error after successful DOM assertions is a warning, not a verdict downgrade. A supported browser actually observing contradictory UI is a failed assertion; missing browser, inaccessible page/artifacts, or no verified DOM is `UNKNOWN`, not a successful check or a manufactured mismatch.
- **Roll-up:** `COMPLETE` currently means the operation sequence finished, not that the dashboard or overall result passed. Keep scenario results, per-checkpoint dashboard results, dashboard roll-up, and operation state separate. Both pipeline scenarios passing without both required DOM proofs cannot yield overall PASS; when proof is unavailable, overall is `UNKNOWN`. Do not overwrite a known `FAIL` or `SKIP` with `UNKNOWN`. Pausing for approval is neither SKIP nor a scenario verdict.

### Static dashboard run link and rendered assertions — `factory/dashboard.html`

- **Placement and fetch:** The header/status, banner, board, and footer are separate at lines 257–268. `fetchText` at 312–321 uses `fetch(url, { cache: 'no-store' })`, checks `res.ok`, and `fetchFirst` treats a missing artifact as no verdict. `poll()`/`loadJobs()` at 469–494 read a relative `jobs/` directory listing and its `job.json` files; `render()` at 436–467 replaces board HTML when it changes. Polls start at 710–711 with a two-second interval. Add one independent run-level summary/link outside the per-job card and drawer. Missing report discovery must not break the existing board or multiply links across polls.
- **Path boundary:** The working-tree `README.md:144–151` documents loopback serving from the `factory/` directory. That document root cannot fetch an external manifest path by default. Plan an explicit browser-resolvable, local report reference or narrow presentation handoff; keep the private manifest/approval files out of the served surface and do not widen the entire document root to reach them. A CLI filesystem path is not a browser URL. `listFiles`/`refreshDrawer` at 499–573 only discover a job's Markdown, and are not the run report mechanism. The page's existing `esc` (302–303) and `link` (395–402; `rel="noopener"`) show the presentation convention; escaping display text alone does not select a valid local report URL.
- **Selectors and visible semantics:** `COLUMNS` at 288–296 sends `needs-human` to **Needs human** and `merged` to **Done**. `card` at 404–434 gives each card an `article.card[data-job]` with its stage class; `links()` supplies actual anchors only when URLs exist. Select by exact job ID, then check the column/stage, link `href`s, full `Head:`, and that card's `.hint`/gate/review chips, not a global substring or order.
  - **Failure checkpoint:** The first parked card must show Needs human, its PR/issue links and exact first head, `GitHub: FAIL`, the blocker, and no confirmed merge. `factory/bin/job:1173–1180` (`cmd_park_check`) writes that stage and the explicit-retry blocker. The local committed-head check is distinct and can be PASS; do not require the local gate to fail or conflate a pending review with a failed review. The DOM does not directly display GitHub's `OPEN` state; the manifest predicate establishes it.
  - **Final checkpoint:** Assert the same failure card again against its original identity. Assert the distinct retry card in Done/`merged`, its own PR/head, local `Check: PASS`, `GitHub: PASS`, code `Review: PASS`, and confirmed merge. The card renders merge from `job.merge` or `candidate.merge`; the nominated job persists `candidate.merge = "confirmed"` and `stage = "merged"` only after confirmation (`factory/bin/job:1134–1146`). Also check that the single run-level report link points to the expected artifact and isn't repeated on either card.
- **Exact-head limit:** `gateVerdict`/`roundVerdicts` (330–363) require the current nominated `checks.md` header `COMMIT` to match the candidate head; missing report is `pending`, missing binding `unverified`, and mismatched binding `stale`. Reviewer chips come from first lines and the `.hint` reads `job.reviews?.code`. A displayed review label doesn't verify the review's `COMMIT` or independent invocation; assert what the page shows and retain the separate exact-head validation from `verify_successful_attempt`.

### Offline regression seams

| Current local seam | What it can verify for Phase 03 |
|---|---|
| `tests/test_nominated_integration.py:20–48,50–87,102–160` — `NominatedIntegrationTests` uses a temp checkout and an external `run.json`. `test_cli_status_and_prepare_do_not_start_live_actions` parses stdout as JSON. `test_two_mock_attempts_require_each_action_and_end_with_unknown_dashboard` injects `fake_action` into `execute`. | Add report path/refresh and separate status/verdict assertions. Use two identity-bound mock checkpoints, assert ordering, reopen persistence, and exercise unavailable observation without replay. The existing fake only sets scenario `result` at verification; extend the fixtures with evidence rather than treating those stub PASS values as proof. |
| `tests/test_validation_state.py:32–54,77–104` — interrupted action, one-use approval, uncertain blocker, and private non-symlink state. `tests/test_nominated_validation.py:20–39,114–134` uses a temp job fixture and asserts no invocation for a prior failed check. | Retain coverage that persists and reopens real temp files, keeps the first observation after final observation, and never lets a proof error reset started/confirmed actions. |
| `tests/test_nominated_evidence.py:16–57,64–101` and `tests/test_nominated_usage.py:17–58` — exact, wrong, and missing evidence; confirmed retry reports; partial usage and duplicate invocation fixtures. | Test deterministic Markdown from snapshots: full identities, expected remote failure, separate local/review/merge facts, incomplete states, explicit blocker, missing screenshot warning, and zero vs unavailable usage. No GitHub request or model invocation is needed. |
| `tests/test_proof.py:396–451` — `test_dashboard_card_reports_the_actual_blocker_and_partial_usage` and `test_nominated_dashboard_uses_only_current_head_gate_report` extract page JS, run optional `node -` with a timeout, and use string assertions or a stubbed `fetch`. | Existing fast seam for render, stale/unverified/pending gate, and escaped blocker; the same style can cover the new single report link. It does **not** load a browser or prove rendered DOM or screenshots. Keep synthetic tests and CLI (`tests/live_validation.py:17–40`) intact; use nominated-specific coverage for new behavior. |

## Shared Patterns

- **Ownership and guards:** Only `factory/bin/job` writes `job.json`; `current_job()` in `factory/bin/_nominated_validation.py:35–56` verifies job ID, nominated pipeline, issue, and repository before using job evidence. Observation/reporting may read the result, not sync, repair, or advance a factory job. Keep `begin`/`finish` and one-use approvals in `_validation_state.py:67–100` unchanged in meaning. Do not infer live permission from a verdict, successful browser check, or prior run.
- **Test boundary:** Follow standard-library `unittest`, real temporary file I/O, and injected substitutes for external actions. A browser-observer substitute can test checkpoint handling and UNKNOWN propagation, not AV-07 browser proof. For a later approved browser test, use the real static page and local fixtures; do not count raw JSON inspection or optional Node tests as rendered proof.

## No Analog Found

| Gap | Reason / Planning reference |
|---|---|
| Manifest-to-Markdown run report and dashboard run discovery | Per-job Markdown, job discovery, and a JSON CLI envelope exist in the working tree; no run projection or run-link discovery exists. Use D-04–D-07 with the local seams above. |
| Persisted two-checkpoint browser proof | No current source harness for rendered assertions, screenshots, or proof persistence. Use D-08–D-11 and AV-07/AV-T06; no browser, package, or serving mechanism is assumed by this map. |
| Tracked copy patterns for other classified files | None are tracked in this checkout; the exact working-tree integration points are documented above. |

## Metadata

**Analog search scope:** `factory/bin/`, `factory/dashboard.html`, `tests/`, plus local operator documentation and tracked planning conventions.  
**Source and test files inspected:** 18 (including focused ranges).  
**Pattern extraction date:** 2026-12-22. No code, tests, service, factory operation, or live validation was run.
