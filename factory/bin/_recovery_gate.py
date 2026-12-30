"""Recovery gating, same-host exclusion evidence, the recovery-attempt bound and the resume contract
(AC-305, AC-310, AC-317; D-05, D-06, D-07; DR-03, DR-11; plan 08-07).

LOCAL SAME-HOST EXCLUSION ONLY. There is no cross-host guarantee, no fence mechanism exists (DR-06
stays UNRESOLVED) and recovery across hosts is BLOCKED and not claimed. Phase 8 delivers recovery
against fakes: it is NOT a usable production recovery path, and nothing in production calls evaluate or
resume (P8-D1). The takeover entry alone has a caller, `job controller-takeover` (Phase 11, D-16).
Complete INTAKE-01 and HOST-02 stay unmet in v0.3.

Resume is a contract only (fake executor); real cmd_publish re-entry not changed (P8-D2). `resume`
computes the last-confirmed resume point from the effect ledger and hands it to an injected executor;
cmd_publish, which requires publication to be not-started, is untouched, and no real executor is called.

What the gate decides. Recovery of a paused nomination-bound job is allowed only when every blocker is
absent. The blocker categories are a closed set (BLOCKERS), evaluated and reported in this order:

- claim not held: this process does not hold the controller claim for the state root;
- shared pause active: a shared pause record exists (it is cleared only by a successful resume, and
  only when it names this one job and no state-loss kind). It is a barrier at admission AND at each effect
  boundary (the checkpoint refuses while any shared pause exists). If the clear fails after the transition,
  nothing is dispatched, the authority is paused again and the attempt stays counted (remediation A, F4).
  When the decision relied on no clearable pause, the record is read again just before the transition (then
  nothing is installed and the reservation is released) and just after it (then nothing is dispatched, the
  authority is paused again and the attempt stays counted) (O-15). A decision that relied on a clearable
  pause is bound to that record's generation: another generation found before the transition installs
  nothing, and one found under the clearing lock is not cleared and dispatches nothing;
- exclusion not established: the run lock is held by someone else or cannot be probed, or an attempt
  identity of a previous controller epoch is still unspent;
- in-flight unconfirmed: an effect is started or unknown and no read-back was available to ask;
- escaped effect not terminal: an effect that may have escaped was read back as absent (or the read-back
  was unavailable). An absent read-back is an observation at one instant and is NEVER terminal;
- no fresh nomination: no distinct, fresh, eligible nomination was presented (restored permission alone,
  or the original request again, is refused by the authority transition and lands here);
- recovery limit reached: the per-job attempt bound is spent. It is reported even when every other
  condition holds, and Phase 8 has NO reset and NO abandon (P8-D3; P-03(b) stays open).

An effect is terminal only when a read-back says completed or a definitive refusal is recorded. A (fake)
fence reporting the old path excluded means no LATE write can land; it does NOT show the effect did not
already happen, so it is never terminal and never authorizes re-dispatching an UNKNOWN or STARTED effect
(D-07; remediation A, F1). No timeout, lease, heartbeat or revision is ever an input:
the gate consults no clock for any decision.

Same-host exclusion (take_over): the replacement takes the run lock without contention (the existing
locked_run semantics, non-blocking), then takes the claim for a new epoch through the transfer
authorizer of plan 08-05 (the evidence is same-host exclusion: the run lock was free), then spends the
previous epochs' attempt identities. Any failure to establish it is evidence of non-exclusion.

Counted attempts. An evaluation counts toward the per-job limit only when (a) it proceeds to dispatch
(the transition succeeded and the resume is handed to the executor), or (b) every read it made was
available (ledger readable, every read-back determinate, claim held, run lock determinate) AND its
evidence snapshot digest differs from the snapshot of the last counted evaluation. Repeated blocked
polls with the same snapshot, and any evaluation with an unavailable read or without the claim, record
a last-poll marker and are not counted. A blocked poll is also not counted once the limit is reached,
judged under the counter lock (O-18). The counter persists per job in its own file.

Durable accounting (remediation A, F7): an attempt that proceeds to dispatch is RESERVED in the counter before the new
authority is installed (record, then act), so a crash between the two leaves it counted; only a clean refusal of
the transition, which changed nothing, releases that reservation. A witness (`<state root>/witness/c-<job>`) and a
`c-<job>.started` history marker are written before the first counter, so a counter that was written and is now
missing, also with its whole directory, is refused ('state unreadable'), never read as zero. The counter is also
cross-checked against the authority's own history (every installed resume was reserved first). A job that never
had a record starts at zero.

A counter carries the store's genesis header (both absent is the legacy shape) and is refused when it differs.
The counters are not a family of plan 08-06's consistency check, and lock files carry no state and no header.
No network, environment, subprocess or wall clock: the clock is injected.
"""

import fcntl
import hashlib
import json
import os
import re
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from _controller_claim import (CLAIM_DIRECTORY, SHARED_PAUSE_NAME, ClaimError, acquire, clear_shared_pause,
                               held_state_root, require_held, reset_claim, shared_pause_record)
from _effect_checkpoint import bind_digest, effect_name
from _effect_fence import FenceDescription, FenceError, authorize_transfer, reconcile, same_host_evidence
from _nomination_authority import (CONFIRMED, STARTED, UNKNOWN, AuthorityError, NominationAuthority, record_witness,
                                   witness_present)
from _nomination_store import JOB_ID, NominationBindingError, NominationStoreError, gate_store
from _validation_state import ValidationError, locked_run, open_directory, read_regular, write_private

BLOCKERS = ("claim not held", "shared pause active", "exclusion not established", "in-flight unconfirmed",
            "escaped effect not terminal", "no fresh nomination", "recovery limit reached")
# The ledger order of a nomination-bound job's remote effects; the resume point follows the last confirmed.
RESUME_ORDER = ("launch", "push", "pr_create", "check_status", "merge")
STATE_KINDS = ("genesis lost", "state divergence")
GATE_CATEGORIES = ("invalid argument", "not paused", "state unreadable", "authority refused")
RECOVERY_DIRECTORY = "recovery"
SHA256 = re.compile(r"[a-f0-9]{64}")
MAX_BYTES = 4096
COUNTER_KEYS = frozenset({"version", "attempts", "last_counted", "last_poll"})
CONTRACT_LABEL = "contract only (fake executor); real cmd_publish re-entry not changed"


class GateError(Exception):
    """The gate refused a request that is not a recovery decision; only fixed categories are carried."""

    def __init__(self, category, detail=None):
        if category not in GATE_CATEGORIES:
            category = "state unreadable"
        super().__init__(f"recovery gate refused: {category}")
        self.category = category
        self.detail = detail


@dataclass(frozen=True)
class Decision:
    """The outcome of one evaluation or resume. `blocker` is one of BLOCKERS, or None when allowed."""

    allowed: bool
    blocker: object = None
    counted: bool = False
    attempts: int = 0
    snapshot: str = ""
    resume_point: object = None
    executed: bool = False
    unknown_effects: tuple = ()
    cleared_shared_pause: bool = False


def _int(value):
    return type(value) is int and value > 0


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), default=repr)


def resume_point(ledger):
    """The effect class a resume continues from: the one AFTER the last confirmed class in RESUME_ORDER
    (the first class when none is confirmed; None when the last class is confirmed). Ledger names are
    `<class>-<digest16>`; only CONFIRMED entries count. It is computed from the ledger alone."""
    confirmed = {name.partition("-")[0] for name, status in ledger.items() if status == CONFIRMED}
    last = max((index for index, name in enumerate(RESUME_ORDER) if name in confirmed), default=-1)
    return RESUME_ORDER[last + 1] if last + 1 < len(RESUME_ORDER) else None


class RecoveryGate:
    """Recovery decisions for the nomination-bound jobs of one state root, bounded per job."""

    def __init__(self, state_root, target, authority, registry, clock, *, attempt_limit):
        if not (_int(attempt_limit) and callable(clock) and isinstance(authority, NominationAuthority)):
            raise GateError("invalid argument")
        self.state_root = Path(os.path.abspath(state_root))
        self.target = target
        self.authority = authority
        self.registry = registry
        self.clock = clock
        self.attempt_limit = attempt_limit

    # ---- the per-job attempt counter (its own file) ---------------------------------

    @staticmethod
    def _job_id(job):
        job_id = job.get("id") if isinstance(job, dict) else None
        if not (isinstance(job_id, str) and JOB_ID.fullmatch(job_id) and "nomination" in job):
            raise GateError("invalid argument")
        return job_id

    @staticmethod
    def _valid_counter(data):
        return (isinstance(data, dict) and set(data) - {"genesis_id"} == COUNTER_KEYS and data["version"] == 1
                and type(data["attempts"]) is int and data["attempts"] >= 0
                and all(data[key] is None or (isinstance(data[key], str) and SHA256.fullmatch(data[key]))
                        for key in ("last_counted", "last_poll")))

    def _header(self):
        try:
            return self.authority.store.genesis_id()
        except NominationStoreError:
            raise GateError("state unreadable") from None

    def _read_counter(self, job_id):
        zero = {"version": 1, "attempts": 0, "last_counted": None, "last_poll": None}

        def never_written():
            """Zero only when nothing was witnessed: a witnessed counter that is missing is lost accounting."""
            if witness_present(self.state_root, f"c-{job_id}"):
                raise GateError("state unreadable")
            return zero

        path = self.state_root / RECOVERY_DIRECTORY
        try:
            if not path.is_dir():
                return never_written()
            with open_directory(path) as handle:
                try:
                    data = json.loads(read_regular(handle, f"c-{job_id}.json", MAX_BYTES, private=True))
                except FileNotFoundError:
                    # A counter that was never written is zero; one that WAS written (its history marker or
                    # witness exists) and is now missing is lost accounting, never a reset (remediation A, F7).
                    try:
                        os.stat(f"c-{job_id}.started", dir_fd=handle, follow_symlinks=False)
                    except FileNotFoundError:
                        return never_written()
                    raise GateError("state unreadable") from None
        except (OSError, ValueError, ValidationError):
            raise GateError("state unreadable") from None
        if not self._valid_counter(data) or data.get("genesis_id") != self._header():
            raise GateError("state unreadable")
        return data

    def _checked_counter(self, job_id, job):
        """The counter, cross-checked against the authority's own history: every installed resume was reserved
        in the counter first, so fewer counted attempts than recorded resumes means the counter was lost or
        rolled back (including a deleted recovery directory, which takes its history marker with it)."""
        counter = self._read_counter(job_id)
        state = self._load(job)
        if state is not None and counter["attempts"] < len(state["history"]):
            raise GateError("state unreadable")
        return counter

    def attempts(self, job):
        """The persisted counter of one job (read only): attempts, last counted snapshot, last poll."""
        return dict(self._checked_counter(self._job_id(job), job))

    def _update(self, job_id, change):
        """Apply `change(data)` to the job's counter under its lock and persist it; returns change's result.
        The witness and the history marker are written before the counter, so a counter that later goes missing
        is detected rather than read as zero."""
        path = self.state_root / RECOVERY_DIRECTORY
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open_directory(path) as handle:
                metadata = os.fstat(handle)
                if metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                    raise GateError("state unreadable")
                lock = os.open(f".c-{job_id}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=handle)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    data = self._read_counter(job_id)
                    result = change(data)
                    header = self._header()
                    if header is not None:
                        data["genesis_id"] = header
                    record_witness(self.state_root, f"c-{job_id}")
                    try:
                        write_private(handle, f"c-{job_id}.started", b"1\n", replace=False)
                    except FileExistsError:
                        pass
                    write_private(handle, f"c-{job_id}.json", (json.dumps(data, sort_keys=True) + "\n").encode(),
                                  replace=True)
                finally:
                    os.close(lock)
        except (OSError, ValidationError):
            raise GateError("state unreadable") from None
        return result

    def _record(self, job_id, snapshot, *, dispatch, available):
        """Persist one evaluation. Returns (counted, attempts). A dispatch always counts; a blocked
        evaluation counts only when every read was available, the snapshot is a new one and, judged under the
        counter lock, an attempt is still left: concurrent polls never pass the limit (O-18)."""
        def change(data):
            counted = dispatch or (available and snapshot != data["last_counted"]
                                   and data["attempts"] < self.attempt_limit)
            data["last_poll"] = snapshot
            if counted:
                data["attempts"] += 1
                data["last_counted"] = snapshot
            return counted, data["attempts"]

        return self._update(job_id, change)

    def _reserve(self, job_id, snapshot):
        """Record the attempt durably BEFORE the new authority is installed (record, then act). Under the
        counter lock the limit is RECHECKED against the counter as it is now (remediation C, C4): two
        evaluations that both passed the earlier check cannot both reserve, so only the one that finds an
        attempt left takes it. Returns None when the limit is already reached, else the new attempt count and
        the counter as it was, so a transition that provably changed nothing can release exactly this
        reservation."""
        def change(data):
            if data["attempts"] >= self.attempt_limit:
                return None
            prior = dict(data)
            data["attempts"] += 1
            data["last_counted"] = data["last_poll"] = snapshot
            return data["attempts"], prior

        return self._update(job_id, change)

    def _release(self, job_id, snapshot, prior):
        """Undo one reservation, only when it is still the latest one (a clean refusal of the transition, which
        changed nothing). Anything else (a crash, an unknown failure) leaves the attempt counted."""
        def change(data):
            if data["attempts"] == prior["attempts"] + 1 and data["last_counted"] == snapshot:
                data.update(prior)

        self._update(job_id, change)

    # ---- same-host exclusion ------------------------------------------------------------

    def take_over_or_release(self, controller_id, jobs, run_path, *, confirm=None):
        """The ONLY sanctioned takeover entry: take_over, releasing the claim it took after any failed step
        (O-05), so a replacement that could not establish exclusion does not keep holding it. The durable
        epoch stays advanced. A claim this process held before the call is left alone. Returns take_over's
        result unchanged. Its one caller in factory/bin is `job controller-takeover` (D-16)."""
        root = str(self.state_root)
        held_before = held_state_root() == root

        def taken_here():
            return not held_before and held_state_root() == root

        try:
            result = self.take_over(controller_id, jobs, run_path, confirm=confirm)
        except BaseException:
            if taken_here():
                reset_claim()
            raise
        # taken_here: take_over reads an OSError raised while spending as a run lock problem and tries again,
        # which is refused without an epoch while this process already holds the new claim.
        if not result["established"] and (result["epoch"] is not None or taken_here()):
            reset_claim()
        return result

    def take_over(self, controller_id, jobs, run_path, *, confirm=None):
        """Same-host replacement: take the run lock without contention, take the claim for a new epoch
        through the transfer authorizer (the evidence is same-host exclusion: the run lock was free),
        then spend every previous epoch's attempt identity of the given jobs.

        Returns {established, excluded, epoch, category, spent}. Any failure to establish exclusion (the
        run lock held by a survivor or not probeable, a claim still held by another process) is
        evidence of NON-exclusion: the claim is refused and nothing is replayed. When no prior epoch
        exists (epoch 0) the claim has no previous holder and takes no authorizer, as in plan 08-04.

        INTERPRETATION (remediation A, F2; maintainer confirmation required, it differs from the literal
        AC-310 wording "the evidence required before transfer"): the claim EPOCH changes on same-host
        exclusion evidence alone (the run lock was free), BEFORE escaped effects are known terminal. It
        cannot be otherwise: every read-back writes the ledger and `reconcile` requires the claim held, so
        terminality can only be established by the new epoch holder. The transfer of the authority TO
        DISPATCH is what is gated: `evaluate` and `resume` dispatch nothing while any escaped effect is not
        terminal or any previous epoch's identity is unspent, and the previous epochs' identities are
        spent here (a late result is quarantined). Where spending fails, the result is not established and
        the gate stays blocked ('exclusion not established').

        `confirm(previous record)`, when given, is asked under claim.lock immediately before a transfer, only
        once the exclusion evidence is granted, and must return exactly True. It is not asked when no prior
        epoch exists."""
        for job in jobs:
            self._job_id(job)
        try:
            with locked_run(run_path, nonblocking=True):
                return self._take(controller_id, jobs, True, confirm=confirm)
        except (ValidationError, OSError) as error:
            excluded = False if isinstance(getattr(error, "__cause__", None), BlockingIOError) else None
        return self._take(controller_id, jobs, excluded, confirm=confirm)

    def _take(self, controller_id, jobs, excluded, *, confirm=None):
        def authorizer(previous, _controller_id):
            granted = authorize_transfer(same_host_evidence(previous["epoch"], excluded), previous).granted is True
            return granted and (confirm is None or confirm(previous) is True)

        try:
            claim = acquire(self.state_root, self.target, controller_id, clock=self.clock, authorizer=authorizer)
        except ClaimError as error:
            return {"established": False, "excluded": excluded, "epoch": None, "category": error.category,
                    "spent": 0}
        spent = 0
        try:
            for job in jobs:
                for epoch in range(1, claim["epoch"]):
                    spent += self.registry.spend_epoch(job, epoch)
        except FenceError as error:
            return {"established": False, "excluded": excluded, "epoch": claim["epoch"],
                    "category": error.category, "spent": spent}
        return {"established": excluded is True, "excluded": excluded, "epoch": claim["epoch"], "category": None,
                "spent": spent}

    # ---- the shared pause record ---------------------------------------------------------

    def _shared_pause(self):
        """None when there is none, the record as the claim module's STRICT reader validates it, or
        'unreadable' (remediation C, C2: one validator for every reader and for the clearing path)."""
        return shared_pause_record(self.state_root)

    @staticmethod
    def _clearable(record, job_id):
        """A shared pause this job's own recovery may clear: it names exactly this job and carries no
        state-integrity kind. Judged on a record the strict validator already accepted."""
        return (isinstance(record, dict) and record["jobs"] == [job_id]
                and not any(kind in STATE_KINDS for kind in record["kinds"]))

    def _clear_shared_pause(self, job_id, generation=None):
        """Clear the shared pause under its lock, rechecking the FRESH record with the same predicate the
        decision used (remediation C, C2) and requiring the generation the decision evaluated (None: a record
        without one). False when it cannot be cleared for any reason."""
        return clear_shared_pause(self.state_root, lambda record: self._clearable(record, job_id)
                                  and record.get("generation") == generation)

    def _pause_changed(self, clear_shared, generation):
        """Before the resume write: True when a shared pause exists that the decision did not evaluate. A
        decision that relied on no clearable pause refuses any record; one that did refuses another generation."""
        current = self._shared_pause()
        if current is None:
            return False
        return not clear_shared or current == "unreadable" or current.get("generation") != generation

    # ---- evaluation and resume ----------------------------------------------------------------

    def evaluate(self, job, run_path, *, event=None, read_back=None, fence=None):
        """Decide whether recovery would be allowed now. Never dispatches and never installs anything;
        read-backs requested through `read_back` are recorded in the ledger by the reconcile."""
        return self._process(job, run_path, event, read_back, fence, None)

    def resume(self, job, event, run_path, *, creation_lock, executor, read_back=None, fence=None):
        """Evaluate and, only when allowed, replace the authority through the plan 08-02 transition with
        the confirmed-in-flight predicate bound to this decision, count the attempt, clear a clearable
        shared pause, and hand the last-confirmed resume point to the injected executor.

        Contract only (fake executor); real cmd_publish re-entry not changed. No capacity or slot is
        requested: the paused job keeps its own slot (P-05), and resume never calls the store's admit."""
        if not callable(executor):
            raise GateError("invalid argument")
        return self._process(job, run_path, event, read_back, fence, (creation_lock, executor))

    def _process(self, job, run_path, event, read_back, fence, dispatch):
        job_id = self._job_id(job)
        if event is not None and not isinstance(event, dict):
            raise GateError("invalid argument")
        if read_back is not None and not callable(read_back):
            raise GateError("invalid argument")
        counter = self._checked_counter(job_id, job)
        if counter["attempts"] >= self.attempt_limit:
            return Decision(False, "recovery limit reached", False, counter["attempts"])
        stack = ExitStack()
        try:
            stack.enter_context(locked_run(run_path, nonblocking=True))
            lock = "free"
        except (ValidationError, OSError) as error:
            lock = "contended" if isinstance(getattr(error, "__cause__", None), BlockingIOError) else "unavailable"
        with stack:
            return self._inner(job, job_id, event, read_back, fence, dispatch, lock)

    def _inner(self, job, job_id, event, read_back, fence, dispatch, lock):
        blockers, available = set(), True
        parts = {"job": job_id, "lock": lock, "fresh": event is not None, "readbacks": {}}
        claim = None
        if held_state_root() == str(self.state_root):
            try:
                claim = require_held()
            except ClaimError:
                claim = None
        if claim is None:
            blockers.add("claim not held")
            available = False
        else:
            parts["epoch"] = claim["epoch"]
        shared = self._shared_pause()
        clear_shared, generation = False, None
        if shared is not None:
            parts["shared"] = True
            clearable = shared != "unreadable" and self._clearable(shared, job_id)
            if clearable:
                clear_shared, generation = True, shared.get("generation")
            else:
                blockers.add("shared pause active")
                available = available and shared != "unreadable"
        if lock != "free":
            blockers.add("exclusion not established")
            available = available and lock == "contended"
        if claim is not None:
            try:
                identities = self.registry._peek(job)["identities"]
            except FenceError:
                blockers.add("exclusion not established")
                available = False
            else:
                unspent = any(not item["spent"] and item["epoch"] < claim["epoch"] for item in identities.values())
                parts["unspent_previous"] = unspent
                if unspent:
                    blockers.add("exclusion not established")
        state = self._load(job)
        if state is None:
            blockers.add("in-flight unconfirmed")
            available = False
        else:
            if not state["paused"]:
                raise GateError("not paused")
            fenced = (claim is not None and isinstance(fence, FenceDescription) and fence.excluded is True
                      and claim["epoch"] > 1 and fence.epoch == claim["epoch"] - 1)
            if fenced:
                parts["fenced"] = True
            for name in sorted(n for n, s in state["ledger"].items() if s in (STARTED, UNKNOWN)):
                # A fence report that the old path is excluded means no LATE write can land. It does NOT
                # show that the effect did not already happen, so it never makes an in-doubt effect
                # terminal and never authorizes re-dispatching it (D-07; remediation A, F1): only an
                # authoritative read-back (completed, or a definitive refusal) does.
                if read_back is None or claim is None:
                    blockers.add("escaped effect not terminal" if fenced else "in-flight unconfirmed")
                    available = False
                    continue
                try:
                    result = reconcile(self.authority, job, name, read_back, clock=self.clock)
                except FenceError:
                    blockers.add("in-flight unconfirmed")
                    available = False
                    continue
                parts["readbacks"][name] = result["observed"]
                if result["status"] not in (CONFIRMED, "refused"):
                    blockers.add("escaped effect not terminal")
                    available = available and result["observed"] != "unavailable"
            state = self._load(job) or state
            parts["ledger"] = dict(sorted(state["ledger"].items()))
            if any(status in (STARTED, UNKNOWN) for status in state["ledger"].values()):
                blockers.add("escaped effect not terminal")  # never allowed with an in-doubt effect left
        if event is None:
            blockers.add("no fresh nomination")
        decision_blocker = min(blockers, key=BLOCKERS.index) if blockers else None
        digest = lambda: hashlib.sha256(_canonical(parts).encode()).hexdigest()  # noqa: E731
        snapshot = digest()
        reservation = None
        if decision_blocker is None and dispatch is not None:
            # Record, then act (remediation A, F7): the attempt is durable BEFORE the authority is installed,
            # so a crash or failure between the two leaves it counted. Only a clean refusal of the transition
            # (it changed nothing) releases exactly this reservation.
            reservation = self._reserve(job_id, snapshot)
            if reservation is None:
                # Another evaluation took the last attempt between the limit check and now: nothing is
                # installed, dispatched or counted by this one (remediation C, C4).
                return Decision(False, "recovery limit reached", False, self._read_counter(job_id)["attempts"],
                                snapshot, None, False, self._unknown(state))
            # O-15: a shared pause recorded after the decision stops the resume write. A clearable pause the
            # decision evaluated is left to _clear_shared_pause, but any later report changes its generation.
            if self._pause_changed(clear_shared, generation):
                self._release(job_id, snapshot, reservation[1])
                parts["shared"] = True
                snapshot = digest()
                _, attempts = self._record(job_id, snapshot, dispatch=False, available=False)  # last poll only
                return Decision(False, "shared pause active", False, attempts, snapshot, None, False,
                                self._unknown(state))
            decision_blocker = self._install(job, state, event, dispatch[0], parts)
            if decision_blocker is not None:
                self._release(job_id, snapshot, reservation[1])
                snapshot = digest()
        if decision_blocker is not None:
            counted, attempts = self._record(job_id, snapshot, dispatch=False, available=available)
            return Decision(False, decision_blocker, counted, attempts, snapshot, None, False,
                            self._unknown(state) if state is not None else ())
        if dispatch is None:
            self._record(job_id, snapshot, dispatch=False, available=False)
            return Decision(True, None, False, self._read_counter(job_id)["attempts"], snapshot,
                            resume_point(state["ledger"]), False, self._unknown(state))
        counted, attempts = True, reservation[0]
        cleared = False
        if clear_shared:
            cleared = self._clear_shared_pause(job_id, generation)
            if not cleared:
                # The shared pause could not be cleared: nothing is dispatched (remediation A, F4). The attempt
                # stays counted (the transition happened); the authority is paused again so the state stays
                # coherent and a later fresh nomination can retry, and the barrier (may_progress, the
                # checkpoint) keeps every effect refused meanwhile.
                self._repause(job)
                return Decision(False, "shared pause active", True, attempts, snapshot, None, False,
                                self._unknown(self._load(job) or state))
        elif self._shared_pause() is not None:
            # O-15: recorded during or after the resume write. Nothing is dispatched, the authority is paused
            # again and the attempt stays counted (the transition happened). A pause recorded after this read
            # is stopped by the effect checkpoint.
            self._repause(job)
            return Decision(False, "shared pause active", True, attempts, snapshot, None, False,
                            self._unknown(self._load(job) or state))
        after = self._load(job) or state
        point = resume_point(after["ledger"])
        if point is not None:
            dispatch[1](point)
        return Decision(True, None, counted, attempts, snapshot, point, point is not None, self._unknown(after),
                        cleared)

    def _repause(self, job):
        """Best effort: pause the authority again after a resume that could not complete. A failure here changes
        nothing else: the unpaused job is still held back by the shared pause barrier."""
        for _ in range(2):  # one retry when a concurrent writer moved the revision
            try:
                current = self._load(job)
                if current is None or current["paused"]:
                    return
                self.authority.pause(job, "transition conflict", revision=current["revision"])
                return
            except AuthorityError as error:
                if error.category != "stale revision":
                    return

    @staticmethod
    def _unknown(state):
        return tuple(sorted(name for name, status in state["ledger"].items() if status == UNKNOWN))

    def _load(self, job):
        try:
            return self.authority.load(job)
        except (AuthorityError, NominationBindingError, NominationStoreError):
            return None

    def _install(self, job, state, event, creation_lock, parts):
        """The authority transition, with the confirmed-in-flight predicate bound to THIS decision (it is
        true only for this job at the revision the decision was made on). A refusal for the nomination
        (not distinct, consumed, not eligible) is the blocker 'no fresh nomination'."""
        revision = state["revision"]

        def confirmed():
            current = self._load(job)
            return current is not None and current["revision"] == revision and current["paused"] is True

        try:
            self.authority.supersede_and_install(job, event, revision=revision, creation_lock=creation_lock,
                                                 in_flight_confirmed=confirmed)
        except AuthorityError as error:
            if error.category in ("invalid resume nomination", "consumed identity"):
                parts["fresh"] = False
                return "no fresh nomination"
            if error.category == "in-flight unconfirmed":
                return "in-flight unconfirmed"
            raise GateError("authority refused", error.category) from None
        except (NominationStoreError, NominationBindingError):
            raise GateError("authority refused", "authority unreadable") from None
        return None


def record_merge_read_back(job, repository, recorded, observed, *, clock):
    """Record an interrupted-merge read-back result in the effect ledger through the plan 08-05
    reconcile, for a nomination-bound job only (the runner calls this and nothing else here).

    `observed` is 'completed' (the merge was verified or acknowledged), 'refused' or anything else (the
    result is then recorded as unavailable: the runner cannot tell a definitive absence from an
    unavailable read, and both leave the effect UNKNOWN). Returns the reconcile result, or None when the
    merge effect is not started or unknown in the ledger (nothing to reconcile). Raises FenceError when
    the claim is not held or the ledger cannot be updated: the caller must not replay."""
    name = effect_name("merge", bind_digest("merge", job["id"], {
        "pr": recorded["merge_pr"], "head": recorded["head"], "repository": repository,
        "method": recorded["merge_method"]}))
    answer = observed if observed in ("completed", "refused") else "unavailable"
    authority = NominationAuthority(gate_store(), None, None, None)  # the ledger hooks never use a provider
    try:
        return reconcile(authority, job, name, lambda effect: answer, clock=clock)
    except FenceError as error:
        if error.category == "nothing to reconcile":
            return None
        raise
