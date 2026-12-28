# Offline draft publication recovery

Gate A covers this synthetic tracer only. The live nominated driver, grants,
and existing job records do not opt in.

- **REC-T01:** Start from an already confirmed push. Bind the approved action
  to the synthetic job snapshot, exact source ref and candidate, repository,
  base and actor. Persist intent before passing the action marker to create.
- **REC-T02:** Reconcile only one complete, exact, open draft plus the exact
  source ref. Absence, drift, ambiguity or unavailable evidence blocks without
  retry. Confirm in the run journal before projecting to the job; advance the
  cursor only after projection. Resume using the same action identifier.
- **REC-T03:** Inject crashes and remote read failures offline. Verify one
  create, no writes during recovery, and one local confirmation and advance.
- **REC-T04:** Independently review the offline results. Live adapters, push
  recovery, automatic retries, and merge remain outside this slice.

## Offline result

The synthetic tracer recovered the exact draft after both a lost response and
termination of the writing process. Repeated and competing resumes did not
create a second draft or advance the cursor twice. False-empty and unavailable
reads, ambiguous matches, drift, and changed local evidence did not advance
the run. Independent review found no blocker in the offline slice; the
completed-record path was then tightened to reject a changed job projection.
All 202 factory tests passed. This does not qualify a GitHub read adapter or
prove recovery against the live GitHub API.
