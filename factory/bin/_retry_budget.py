"""Bounded retry budget for confirmed pre-dispatch failures (AC-311, D-07, DR-12; plan 08-07; D-11, plan 11-04).

Two budgets. `OrdinaryRetries` counts the retries of an ordinary job's GitHub writes that were recorded as not
sent; its one consumer is `factory/bin/job` (D-11). `RetryBudget`, for nomination-bound jobs, stays a STANDALONE,
UNWIRED API and the text below is about it.

UNWIRED BY MAINTAINER DECISION (P8-D3). No module under factory/bin uses `RetryBudget`: the
failure-recording path of the runner (a PreDispatchRefused is recorded as a refused action and the run
becomes BLOCKED) has no narrow, real consult point and no consumer, because re-dispatch after a refusal
would need a BLOCKED-to-PAUSED transition and a new proposal of the same operation inside a digest-bound
run state machine. The budget is therefore evidence of an API CONTRACT only, not of a wired retry. Evidence
row E-14 stays NOT PRODUCED (UNKNOWN). The classification of real GitHub failures is UNKNOWN (U-08).

The tension with DR-12 is flagged, not solved: `require_first_creation` (unchanged) forbids replaying a
recorded create, including a pre-dispatch refusal, so a create is never retried and nothing here may touch
it. Phase 8 builds no abandon and no counter reset (P8-D3; P-03(b) stays open).

Contract:
- `classify` returns retry-eligible ONLY for a PreDispatchRefused. An UncertainAction, a generic
  ValidationError, a timeout, an unavailable read-back and anything else are never retry-eligible.
- `take` is the only way to spend a retry: it refuses an ambiguous effect (started or unknown in the
  ledger), a confirmed effect, a missing claim and the declared limit; otherwise it persists the
  incremented count FIRST, then takes a NEW attempt identity from the attempt registry (plan 08-05).
- The count lives per job and per effect in this module's own file (`<state root>/retry/b-<job>.json`),
  persists across restart, and is never touched by reconcile. A witness (`<state root>/witness/b-<job>`) is
  recorded before the first write, so a count that was written and is now missing is refused ('state
  unreadable'), never read as zero. The file carries the store's genesis header (both absent is the legacy
  shape). The lock file carries no state and no header.

No network, environment, subprocess or wall clock.
"""

import fcntl
import json
import os
from pathlib import Path

from _controller_claim import ClaimError, require_held
from _effect_fence import EFFECT, FenceError
from _nomination_authority import CONFIRMED, STARTED, UNKNOWN, AuthorityError, record_witness, witness_present
from _nomination_store import JOB_ID, NominationBindingError, NominationStoreError
from _validation_state import PreDispatchRefused, ValidationError, open_directory, read_regular, write_private

RETRY_ELIGIBLE, NOT_ELIGIBLE = "retry-eligible", "not retry-eligible"
CATEGORIES = ("invalid argument", "not retry-eligible", "ambiguous effect", "effect not retryable",
              "retry limit reached", "claim not held", "state unreadable")
RETRY_DIRECTORY = "retry"
MAX_BYTES = 8192
MAX_EFFECTS = 64


class RetryError(Exception):
    """The retry budget refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "state unreadable"
        super().__init__(f"retry budget refused: {category}")
        self.category = category


def classify(error):
    """retry-eligible only for a PreDispatchRefused (a read-only guard stopped the action before any
    factory command was dispatched). Everything else, including None, is not eligible."""
    return RETRY_ELIGIBLE if isinstance(error, PreDispatchRefused) else NOT_ELIGIBLE


def _valid(data):
    return (isinstance(data, dict) and set(data) - {"genesis_id"} == {"version", "retries"} and data["version"] == 1
            and isinstance(data["retries"], dict) and len(data["retries"]) <= MAX_EFFECTS
            and all(isinstance(name, str) and EFFECT.fullmatch(name) and type(count) is int and count >= 0
                    for name, count in data["retries"].items()))


class RetryBudget:
    """Per-job, per-effect retries against a declared finite limit (no default)."""

    def __init__(self, state_root, authority, registry, *, retry_limit):
        if not (type(retry_limit) is int and retry_limit > 0):
            raise RetryError("invalid argument")
        self.state_root = Path(os.path.abspath(state_root))
        self.authority = authority
        self.registry = registry
        self.retry_limit = retry_limit

    @staticmethod
    def _names(job, effect):
        job_id = job.get("id") if isinstance(job, dict) else None
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id) and "nomination" in job
                and isinstance(effect, str) and EFFECT.fullmatch(effect)):
            raise RetryError("invalid argument")
        return job_id

    def _header(self):
        try:
            return self.authority.store.genesis_id()
        except NominationStoreError:
            raise RetryError("state unreadable") from None

    def _witnessed(self, job_id):
        try:
            return witness_present(self.state_root, f"b-{job_id}")
        except OSError:
            raise RetryError("state unreadable") from None

    def _missing(self, job_id):
        """No count on disk: empty only when none was ever written."""
        if self._witnessed(job_id):
            raise RetryError("state unreadable")
        return {"version": 1, "retries": {}}

    def _read(self, handle, job_id):
        try:
            data = json.loads(read_regular(handle, f"b-{job_id}.json", MAX_BYTES, private=True))
        except FileNotFoundError:
            return self._missing(job_id)
        except (OSError, ValueError, ValidationError):
            raise RetryError("state unreadable") from None
        if not _valid(data) or data.get("genesis_id") != self._header():
            raise RetryError("state unreadable")
        return data

    def used(self, job, effect):
        """The persisted number of retries already taken for one effect of one job (read only)."""
        job_id = self._names(job, effect)
        path = self.state_root / RETRY_DIRECTORY
        if not path.is_dir():
            return self._missing(job_id)["retries"].get(effect, 0)
        try:
            with open_directory(path) as handle:
                return self._read(handle, job_id)["retries"].get(effect, 0)
        except OSError:
            raise RetryError("state unreadable") from None

    def take(self, job, effect, error):
        """Spend one retry of `effect` after `error` and return the NEW attempt identity for it.

        Refusals (fixed categories, nothing spent): not retry-eligible, ambiguous effect (started or
        unknown in the ledger: never retried), effect not retryable (confirmed), claim not held, retry
        limit reached. The count is persisted before the identity is taken."""
        job_id = self._names(job, effect)
        if classify(error) != RETRY_ELIGIBLE:
            raise RetryError("not retry-eligible")
        try:
            state = self.authority.load(job)
        except (AuthorityError, NominationBindingError, NominationStoreError):
            raise RetryError("state unreadable") from None
        if state is None:
            raise RetryError("invalid argument")
        status = state["ledger"].get(effect)
        if status in (STARTED, UNKNOWN):
            raise RetryError("ambiguous effect")
        if status == CONFIRMED:
            raise RetryError("effect not retryable")
        try:
            require_held()
        except ClaimError:
            raise RetryError("claim not held") from None
        path = self.state_root / RETRY_DIRECTORY
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open_directory(path) as handle:
                metadata = os.fstat(handle)
                if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                    raise RetryError("state unreadable")
                lock = os.open(f".b-{job_id}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    data = self._read(handle, job_id)
                    count = data["retries"].get(effect, 0)
                    if count >= self.retry_limit:
                        raise RetryError("retry limit reached")
                    if effect not in data["retries"] and len(data["retries"]) >= MAX_EFFECTS:
                        raise RetryError("state unreadable")
                    data["retries"][effect] = count + 1
                    header = self._header()
                    if header is not None:
                        data["genesis_id"] = header
                    record_witness(self.state_root, f"b-{job_id}")  # before the count: a lost count is refused
                    write_private(handle, f"b-{job_id}.json", (json.dumps(data, sort_keys=True) + "\n").encode(),
                                  replace=True)
                finally:
                    os.close(lock)
        except (OSError, ValidationError):
            raise RetryError("state unreadable") from None
        try:
            return self.registry.issue(job, effect)
        except FenceError as fence:
            raise RetryError("claim not held" if fence.category == "claim not held" else "state unreadable") from None


class OrdinaryRetries:
    """Retries of one ordinary job's writes against a declared finite limit (D-11). It has no authority, registry
    or claim object: the caller's controller command already holds the target. Only a PreDispatchRefused is
    eligible. The count is per job and name, in `retry/o-<job>.json` with the witness `o-<job>`, and is never
    reset."""

    def __init__(self, state_root, *, retry_limit):
        if not (type(retry_limit) is int and retry_limit > 0):
            raise RetryError("invalid argument")
        self.state_root = Path(os.path.abspath(state_root))
        self.retry_limit = retry_limit

    @staticmethod
    def _check(job_id, name):
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id) and isinstance(name, str)
                and EFFECT.fullmatch(name)):
            raise RetryError("invalid argument")

    def _missing(self, job_id):
        """No count on disk: empty only when none was ever written."""
        try:
            witnessed = witness_present(self.state_root, f"o-{job_id}")
        except OSError:
            raise RetryError("state unreadable") from None
        if witnessed:
            raise RetryError("state unreadable")
        return {"version": 1, "retries": {}}

    def _read(self, handle, job_id):
        try:
            data = json.loads(read_regular(handle, f"o-{job_id}.json", MAX_BYTES, private=True))
        except FileNotFoundError:
            return self._missing(job_id)
        except (OSError, ValueError, ValidationError):
            raise RetryError("state unreadable") from None
        if not (_valid(data) and "genesis_id" not in data and type(data["version"]) is int):
            raise RetryError("state unreadable")
        return data

    def used(self, job_id, name):
        """The persisted number of retries already taken under `name` (read only)."""
        self._check(job_id, name)
        path = self.state_root / RETRY_DIRECTORY
        if not path.is_dir():
            return self._missing(job_id)["retries"].get(name, 0)
        try:
            with open_directory(path) as handle:
                return self._read(handle, job_id)["retries"].get(name, 0)
        except OSError:
            raise RetryError("state unreadable") from None

    def take(self, job_id, name, error):
        """Spend one retry of `name` after `error` and return how many are now used. Refused (nothing spent):
        not retry-eligible, retry limit reached, state unreadable. The count is durable on return."""
        self._check(job_id, name)
        if classify(error) != RETRY_ELIGIBLE:
            raise RetryError("not retry-eligible")
        path = self.state_root / RETRY_DIRECTORY
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open_directory(path) as handle:
                metadata = os.fstat(handle)
                if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                    raise RetryError("state unreadable")
                lock = os.open(f".o-{job_id}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    data = self._read(handle, job_id)
                    count = data["retries"].get(name, 0)
                    if count >= self.retry_limit:
                        raise RetryError("retry limit reached")
                    if name not in data["retries"] and len(data["retries"]) >= MAX_EFFECTS:
                        raise RetryError("state unreadable")
                    data["retries"][name] = count + 1
                    record_witness(self.state_root, f"o-{job_id}")  # before the count: a lost count is refused
                    write_private(handle, f"o-{job_id}.json", (json.dumps(data, sort_keys=True) + "\n").encode(),
                                  replace=True)
                finally:
                    os.close(lock)
        except (OSError, ValidationError):
            raise RetryError("state unreadable") from None
        return count + 1
