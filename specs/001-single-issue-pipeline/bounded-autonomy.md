# Bounded autonomy amendment

Applies only to the opt-in version 3 nominated sandbox validator. The supervised
version 2 and synthetic interfaces keep their existing contracts. This
amendment makes a limited exception to AV-03: the exact run grant may authorize
specific runner checks, publication, retry, and ready/merge operations after
their guards pass. It does not open Gate B or alter RC-05, checks-only attestation,
operation eligibility, evidence, repository protections, or confirmation
requirements.

| ID | Requirement |
| --- | --- |
| BA-01 | One nominated low-risk arithmetic fixture, two attempts, same first/final dashboard observations. No general queue or automatic host restart. |
| BA-02 | An owner-only Gate B receipt binds the exact grant digest and run ID. Recheck identity, exact pinned base SHA, reviewed issue content, check/app, checkout/private state, trusted tool/profile digests, provider inputs, and per-role write flags before use. Drift invalidates the grant. This is an operator-controlled file boundary, not authentication against the same OS user. |
| BA-03 | Lock and persist action ID, context digest, scenario/cursor and grant or human authority before effects; confirm before advance. Refuse replay of an uncertain action. Record READY-derived runner-check skips with the report digest, advancing atomically without consuming authority. |
| BA-04 | Require the two fixture source/test paths, plus the exact runner-owned failure marker only in the first attempt. Check working changes before a candidate and the committed diff at its exact HEAD before publication. Renames account for both sides. |
| BA-05 | Read check evidence without mutating job state. Absent or uniquely matching nonterminal check is pending; wrong identities, duplicates, invalid results or the wrong terminal direction stop. Reserve each sample against persisted count and deadline; no restart resets them. Once the expected terminal check is observed, the real transition independently reconfirms it. |
| BA-06 | A maximum of three role starts on attempt one and five on the retry. Require complete evidence for all prior starts and total CLI-reported nano-credits below the approved threshold before the next. One invocation can overshoot; this is not a hard spend cap. |
| BA-07 | The exact one-use grant may also cover publication of the validated candidate, retry of the same eligible issue after confirmed failure and an acceptable first dashboard disposition, and exact-head ready/merge after required checks, independent review, technical approval, and repository policy pass. These operations remain protected outside their explicit grant slots; preserve the manual one-use receipt path and stop without replay on drift or uncertain outcomes. |
| BA-08 | Opt in by listing both first-attempt runner check slots and the retry's one runner check slot in the exact grant's `steps`. Each slot requires a verified unchanged `STATUS: BLOCKED` report with `HANDOFF: checks-only/v1` on its second line and the expected fixture paths and marker for that slot. Use the existing exact-input runner and single-use action ID. |

## Authority partition

The grant covers preflight, local creation, role work, routing, advances,
first-only marker, candidate, local check, the bounded remote check and its
transition, park, verification, and the guarded publication, retry, and
ready/merge slots as applicable in `FIRST` and `RETRY`. Candidate identity and
cleanliness are rechecked before publication and ready/merge; retry remains
bound to the same eligible issue, confirmed first failure, and recorded
acceptable dashboard disposition. Existing factory commands remain
authoritative for remote eligibility, required checks, review, technical
approval, repository policy, and post-effect confirmation. The positive list
and refusal conditions are asserted in offline tests.

The grantable operations remain in `PROTECTED`; only `drive` may run them
without a fresh receipt, and only when their exact run slots and safeguards
pass. The manual one-use receipt path remains available for BLOCKED reports
without an eligible handoff or a grant covering those checks. READY builders
still skip these checks. A grant with both eligible handoffs needs no
mid-run receipts, but the checks still execute in the runner environment; a
grant is not a sandbox for model-authored code.

The live v3 pilot on sandbox issue 18 confirmed the expected failed check,
successful retry merge, and both rendered checkpoints. It consumed three
checks-only receipts and predates the opt-in handoff; it is not evidence of
unattended live execution.

The replacement grant for [sandbox issue 21](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/21)
passed the live unattended path. All three runner checks were grant-owned,
both rendered checkpoints passed, and the 36-operation run consumed zero
mid-run human receipts. The
[first PR](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/22)
failed the required exact-head check and remains open and unmerged.
The [retry PR](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/23)
passed the required exact-head check and independent review, merged, and closed
the issue. Eight GPT-6.2 Sol role starts reported 59.70985 AI credits. This run
did not exercise a live restart or reconcile an uncertain remote write.

The claim is separate from the run state so accidental state loss cannot reset
the same run's allowances. Keep both files. The provider pin checks the resolved
CLI entry file, discovered hook manifests and explicitly attested dependencies.
It does not discover transitive dependencies or prove the sponsoring Copilot
policy. Those live facts must be verified independently before Gate B.

## Acceptance

Offline: prove the grant partition, guarded automatic continuation, manual
receipt fallback, and refusal before dispatch on scope/evidence drift; also
prove bounded polling, safe restart after confirmation, and no automatic
replay after an uncertain effect. Use offline effect fixtures for fault
injection; this does not show whether a real remote effect happened. Preserve
the existing dashboard proofs.

Separately live-authorized: observe bounded continuation with no routine
prompts, including a normal exit and resume at a protected step. Record live
pipeline and browser results separately. No live crash or reconciliation is
planned. Missing readiness, usage, check or browser evidence is not a PASS.
