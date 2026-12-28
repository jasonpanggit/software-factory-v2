# Offline interrupted-merge recovery

Gate A covers a synthetic, already-ready PR and merge commits only. The live
publisher and exact per-merge approval requirement are unchanged.

- **MR-T01:** Bind the approval to the run and job, repository and PR, reviewed
  head, pinned base ref and SHA, stable actor type and ID, merge method, and
  checks and review evidence. Confirm those preconditions before dispatch.
  Durably record intent before issuing one synthetic merge.
- **MR-T02:** Reconcile by read-back only. Require an exact merged PR, a unique
  matching merge event with stable identity and actor, the resulting merge
  commit with ordered parents `[pinned base, reviewed head]`, and positive
  ancestry evidence tied to the exact target tip observed. A later target tip
  is fine if it still contains the merge. Block on missing or conflicting
  evidence, wrong actor, base drift at merge, or a merge commit absent from
  the target history at reconciliation. A completed journal receipt records
  that observation, not ongoing monitoring of the target ref.
- **MR-T03:** Verify lost responses and process death with synthetic transport,
  including crashes around intent and confirmation persistence, competing
  resumes, and negative evidence. Final confirmation and cursor advance are
  one atomic journal update; this tracer does not change production job state.
- **MR-T04:** Independently review the offline results. Matching evidence
  establishes the observed actor and merge, not which request caused it.
  Fakes do not qualify GitHub timeline, ancestry, or attribution semantics.
  The tracer trusts the synthetic transport's parent and ancestry evidence;
  a live adapter must derive these from commit objects and the exact target tip.
  No live adapter, ready transition, queue, retry, or policy change is in scope.

## Offline result

The tracer recovered a simulated merge after a lost response and after the
writing process died. The tests reject mismatched evidence and confirm that
repeated or competing resumes neither reissue a merge nor advance twice.
Rubber Duck found no blocking design issue; the follow-up clarified that
merge evidence is point-in-time and expanded malformed-evidence coverage.
All 219 offline factory tests passed. No live behavior was exercised.
