# Offline job-creation serialization

## Baseline

Job creation enumerates existing jobs, checks capacity, allocates a numeric
ID and creates a directory. Before this change, these steps were not protected
by one creation lock. Per-job locks cannot serialize the creation of a job
that does not yet exist. Concurrent processes could both pass the same
duplicate or capacity check; a partial numbered directory must not be
silently treated as absent.

## Requirements

- Serialize creation and explicit retry with a kernel-released lock held
  across duplicate, capacity and allocation checks through initial save.
  Use nonblocking exclusive acquisition and refuse on contention. Job record
  locks also use nonblocking exclusive acquisition, so capacity scans and
  stage transitions refuse rather than waiting on another process's job lock.
  During the protected allocation section, acquire the creation lock before
  acquiring any job locks.
- Retry first reads the existing job and performs read-only remote preflight
  without the creation lock. Both creation and retry validate the issue and
  resolve the operator identity before acquiring it. Retry then releases its
  preflight job lock, acquires the creation lock, reloads the job, and requires
  the persisted record bytes and retry eligibility to remain unchanged before
  allocating the retry.
- Refuse on lock failure, corrupt or missing numbered job state, and
  interrupted partial creation. Never silently delete or repair a job.
- Preserve the current job format, nominated approval requirements and
  normal single-job behavior. No queue/controller or remote recovery.
- Verify same-issue and capacity races, create versus retry, process death,
  lock release, partial records, and cross-job scans using separate processes
  and synthetic fixtures. Force competing processes to overlap inside the
  locked allocation section. These tests do not establish remote service
  behavior.

This Gate A authorizes offline work only. It does not authorize GitHub calls,
sandbox access, credentials, model calls, remote mutation or live validation.

Nonblocking lock contention returns a fixed refusal; the operator may retry
after the active process releases its lock. Acquired locks are held for the
life of the invoking process, except that retry releases its preflight job
lock before acquiring the creation lock to preserve lock order. No automatic
stale lock removal, job repair, or cleanup is performed.

The creation protocol uses local POSIX `flock`; network/synchronized
filesystems are not qualified. A busy job can make a capacity scan or queue
refuse quickly. Retry's remote check, issue validation and operator identity
are snapshots made before the creation lock is acquired; GitHub can change
after those reads, and this local lock cannot make the remote observations
atomic with job creation.
Creation's issue validation and operator identity lookup are likewise
pre-lock snapshots. The validated issue and operator identity are reused to
write `issue.md`, avoiding network reads under the lock and avoiding a second
issue read that could disagree with the preflight data. There is no global
concurrency guarantee for stage transitions outside creation/retry.
