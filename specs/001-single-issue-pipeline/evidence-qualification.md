# Offline recovery evidence qualification

## Scope and trust boundary

This Gate A contract and implementation do not authorize a GitHub read,
write, retry, protected action, or live validation.
An evidence result is not an approval. Approval remains specific to the
action, target and reviewed head.

The four existing tracers demonstrate behavior under fake-transport
assumptions, not a GitHub guarantee. In particular, a matching ref or event
does not identify the request that caused it, rule out intervening changes,
or make observations taken at different times an atomic snapshot. Timed-out,
missing, partial, contradictory, stale, or otherwise insufficient observations
remain blocked without replay.

## Evidence matrix

| Operation | Necessary observations and binding | What remains to qualify |
|---|---|---|
| First push | Repository, full branch ref and head, target base ref and pinned base SHA, tied to the approved action | A current ref match is state, not actor or request attribution; intermediate changes and consistency with another read are unknown. |
| Draft creation | Exact repository, source ref/head, base, stable PR identity, draft/open state, complete search and approved action | Pagination, concurrent changes and indexing may prevent proving completeness or absence; a matching PR does not attribute creation to the timed-out request. |
| Ready transition | Stable PR identity and reviewed head, state, transition events and actor, bound to approved action | Event IDs alone do not prove a monotonic boundary, a complete ordered suffix, a head at transition time, or causation. Re-drafts and concurrent pushes remain ambiguity. |
| Merge | Stable PR identity, reviewed head and target base, merge state/event, actor, method, merge commit and ancestry, bound to approval | Qualify event completeness and attribution, merge method/parent semantics, target ancestry and consistency across reads. Matching facts alone do not prove which request caused the merge. |

Repository identity, PR identity, candidate head, target base and approval
must agree across observations. Reads need individual provenance; a timestamp
does not make separate reads atomic. Evidence must be revalidated at the next
protected action. Any property required for the proposed decision that is not
established is **unknown**, not true. Invalid, stale or absent approvals
cannot be rebound to a different target or head.
The draft marker is a caller-chosen content tag and is not proof of action
identity or of which request created a PR.

## Public documentation and uncertainty

- The [timeline endpoint](https://docs.github.com/en/rest/issues/timeline)
  documents pagination. Page exhaustion alone does not establish a stable
  snapshot under concurrent mutation.
- [Issue event types](https://docs.github.com/en/rest/using-the-rest-api/issue-event-types)
  describe event identifiers and selected event fields. The inspected
  documentation does not establish that identifiers are monotonic ordering
  boundaries, that a transition event captures the head at that transition,
  or that a matching actor proves which request caused an effect.
- [Git commit objects](https://docs.github.com/en/rest/git/commits) expose
  parents; constructing and validating ancestry, merge method semantics, and
  actor attribution for this use still require qualification.
- The [Git database guide](https://docs.github.com/en/rest/guides/using-the-rest-api-to-interact-with-your-git-database)
  says retrieving a pull request can start a background test merge-commit
  creation. Classify that endpoint as **may cause a server-side effect**;
  other prospective sources are **side effects unqualified**, not presumed
  harmless merely because they use GET. No endpoint is approved here.

## Acceptance

Fixtures represent synthetic observations, not live API behavior. The
offline interface must have no mutation or transport capability, and tests
must guard against real network and subprocess use. Unknown event order,
completeness, actor or head binding, duplicate or missing events, partial
pages, timeouts, changed reads, and stale approvals cannot produce
confirmation when the decision requires those properties. A future adapter
must separately establish its sources, timing, consistency, permissions and
side-effect profile under an explicit live authorization.

## Offline result

The evidence-only prototype screens synthetic per-read observations for all
four operations, but always returns blocked: even matching inputs do not
establish causation, freshness or the other unqualified properties. It cannot
execute a transport or authorize an action and is not wired into the live
runner. Offline factory checks passed. Independent review identified input
validation and test-coverage gaps; follow-up review found those addressed.

## Nominated merge restart

ZazenCodes v2 [reconciles by PR state](https://github.com/zazencodes/zazencodes-season-3/blob/main/src/software-factory-claude-code-v2/factory/bin/job#L548-L555):
it records a merged PR locally, or [re-enters the merge stage](https://github.com/zazencodes/zazencodes-season-3/blob/main/src/software-factory-claude-code-v2/factory/bin/job#L595-L629)
and can submit the mutation again if GitHub does not report it merged.

The bounded v3 runner adopts the recognition pattern without replay. When
the merge subprocess received success and verified the intended PR, head,
and base, it saves an acknowledgement bound to the exact controller action.
On restart, the controller can advance to final verification from that
acknowledgement only when the grant, candidate and frozen evidence still
match. This also covers a failed controller return after the subprocess saved
its acknowledgement. With `merge_readback: true` in a new exact grant, the
controller may reserve one bounded series of GitHub GETs for a matching
recorded merge intent. It checks repository, PR, source branch/head, target
branch, exact merge parents, and reachability from the target tip, and re-reads
the PR and tip for consistency. The normal merge method is required; squash,
rebase, and a different base parent stay blocked. Missing, changed, or
interrupted read-back also stays blocked without another merge request.
If the worker reports an uncertain merge and the controller has saved that
outcome, the same driver invocation can start reconciliation. If the
controller crashes instead, a later invocation can reconcile from disk;
this is not host auto-restart. A preflight refusal is not an uncertain merge.

The local job writer records a verified effect using the digest of the started
action. The controller resumes final verification and the dashboard records
the merge as verified on GitHub, with request attribution unknown. The mapped
GETs require explicit grant authority. A later child acknowledgement can
still be recognized without repeating the read-back.

The scoped live proof for [sandbox issue 27](https://github.com/jasonpanggit/software-factory-v2-sandbox/issues/27)
left [PR 28](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/28)
open with its required check failing as intended. It recovered
[PR 29](https://github.com/jasonpanggit/software-factory-v2-sandbox/pull/29)
in the same driver invocation after the worker exited before acknowledgement.
The exact reviewed PR merged as `aafe3acf979a0f38f10fbb37007cffc44ab254c0`.
Both rendered dashboard checkpoints passed, the issue closed, and the run
recorded one merge action and zero mid-run receipts. GitHub read-back did
not attribute the merge to a specific request.

Eight role starts reported 75.70493 AI credits. Usage before the final
role was 59.44325, below the 66.28974 pre-start threshold. The threshold
is not a hard spend cap. The grant is spent; this does not prove host
auto-restart or recovery of other uncertain operations.
