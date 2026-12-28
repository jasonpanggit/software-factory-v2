# Offline nominated-runner uncertainty handling

## Baseline

The nominated runner records `push-started`, `pr-started`, `ready-started`,
or merge `started` before the corresponding remote operation. Normal publish
and merge entry points refuse to repeat an already-started operation. Before
this change, the dashboard showed the raw marker and the summary showed only
the stage. A started marker can mean a call is in progress, that the process
stopped before the write, or that the write occurred without a confirmed
result. It does not distinguish those cases.

The job store uses per-job locks and atomic rename, but rename alone does not
establish that a marker has been flushed to durable storage before a write.
The generic stage-transition path also needs an explicit guard against
advancing a nominated job whose remote outcome remains unconfirmed. A missing
or corrupt job record must not become evidence that a job never existed.

## Requirements

- Preserve the existing journal format, normal successful paths, and exact
  action approvals. No existing live record is migrated or resumed.
- Report each started remote operation prominently as **unconfirmed: in
  progress or interrupted**, not as failed, successful, or safe to retry.
  Readers cannot infer that a writer is interrupted merely from its marker.
- Persist and flush nominated intent before dispatching a remote write.
  Persistence failures refuse dispatch. Any outcome without a verified
  confirmation remains blocked and cannot silently progress, be overwritten
  by a new candidate, or be replayed. A later recovery procedure requires
  its own authorization and qualified evidence.
- Missing, malformed, contradictory or inaccessible relevant job records
  block rather than creating a fresh job. Protect current valid records and
  do not infer a remote outcome from an invalid local record.
- Cover all four operations and relevant crash, retry, concurrency,
  identity, and approval boundaries with synthetic fixtures and mocked
  transports. A passing fixture demonstrates local runner behavior only.
- Display uncertainty in CLI and dashboard without claiming the remote
  result; do not offer a retry. Preserve existing stage and evidence.

This Gate A authorizes offline work only. It does not authorize GitHub calls,
sandbox access, factory model calls, remote mutation, policy changes, live
validation, live-runner recovery, or merging.

## Offline result and limitations

The runner flushes started markers before the associated write, blocks
advancement of unconfirmed nominated operations, rejects missing or unreadable
numbered job records, and identifies unconfirmed outcomes in summary and
dashboard views. A failed-check result is not erased by a later
retry read error or passing recheck. Tests use synthetic data and mocked
transports, including two competing publisher processes.

After the runner verifies a successful push, draft creation, ready transition
or merge, it atomically saves the confirmation and flushes the job record and
containing directory before printing success. A confirmation-flush failure
refuses the command without reporting success; the remote action may already
have succeeded, so the outcome remains subject to inspection and must not be
replayed automatically. File and directory flushes do not establish
guarantees for every filesystem or hardware failure.
Separate concurrent creation of new jobs is not coordinated by the per-job
lock; cross-job allocation remains outside this scope. No GitHub behavior or
autonomous recovery was tested or established.
A failed retry attempt has no supported automatic retry or feedback path;
operator-led resolution remains a separate product and authorization decision.
