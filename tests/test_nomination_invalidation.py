"""AC-303 and AC-317: the single active nomination authority, invalidation and the transition.

Offline; fakes and fabricated values only. The authority module runs against a fake
provider, a fake permission reader and a real temporary directory; the real store
runs under a real creation lock. No effect is dispatched and no executor is
involved: every resume line here is "contract only (fake executor); real
cmd_publish re-entry not changed" (P8-D2). Real deletion semantics and the edit
marker's reliability are live-only and UNKNOWN (U-06, U-10).
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FIRST_ACTOR, FIRST_COMMENT, FIRST_ISSUE, FIXTURE_EPOCH, Crash, FakePermissionReader,
                                 FakeProvider, FixtureClock, bound_job, created_event, creation_lock,
                                 crash_after_writes, fixture_allowlist_check, fixture_nomination, make_store,
                                 offline_effect_guard)
import _nomination_store
from _nomination_authority import AuthorityError, NominationAuthority
from _nomination_store import IGNORED_DUPLICATE, RESUME, TRANSITION, NominationBindingError

SECOND_ACTOR = 7002
FRESH_COMMENT = FIRST_COMMENT + 1
LAUNCH, PUSH, MERGE = "launch", "push", "merge"


class Sandbox:
    """One store, provider, reader and authority on a real temporary directory."""

    def __init__(self, test, name="box"):
        self.directory = test.directory / name
        self.directory.mkdir()
        self.clock = FixtureClock()
        self.lock_path = self.directory / ".creation.lock"
        self.jobs = self.directory / "jobs"
        self.provider = FakeProvider()
        self.reader = FakePermissionReader("write")
        self.restart()

    def restart(self):
        """A new store and authority on the same directories: a restart."""
        self.store = make_store(self.directory, self.clock, self.lock_path, self.jobs,
                                tombstone_ceiling=30, resume_headroom=2)
        _nomination_store.configure_gate(self.store)
        self.authority = NominationAuthority(self.store, self.provider, self.reader, fixture_allowlist_check)
        return self.authority

    def add_job(self, index=0):
        nomination = fixture_nomination(FIRST_COMMENT + 10 * index, issue=FIRST_ISSUE + index,
                                        provider=self.provider)
        return bound_job(self.store, self.lock_path, nomination, f"{index + 1:03d}-fixture-job"), nomination

    def fresh(self, comment_id=FRESH_COMMENT, *, actor=SECOND_ACTOR, issue=FIRST_ISSUE, created_at=None):
        """A fresh created comment and the pointer event that announces it."""
        self.provider.seed(comment_id, issue=issue, author=actor,
                           created_at=self.clock.now if created_at is None else created_at)
        return created_event(comment_id, issue=issue, actor=actor)

    def authority_path(self, job):
        return self.directory / "authority" / f"a-{job['id']}.json"

    def raw(self, job):
        return json.loads(self.authority_path(job).read_text())

    def intents(self):
        directory = self.directory / "authority"
        return sorted(name for name in os.listdir(directory) if name.startswith("t-")) if directory.exists() else []

    def transitions(self):
        return [item for item in self.store.audit_records() if item["category"] == TRANSITION]


class AuthorityTestCase(unittest.TestCase):
    def setUp(self):
        _nomination_store.reset_gate()
        self.addCleanup(_nomination_store.reset_gate)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    # ---- helpers ------------------------------------------------------------

    def revision(self, box, job):
        return box.authority.load(job)["revision"]

    def refused(self, category, call, *args, **kwargs):
        with self.assertRaises(AuthorityError) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.category, category)
        return caught.exception

    def pause_by_deletion(self, box, job, comment_id=FIRST_COMMENT):
        box.provider.delete(comment_id)
        self.refused("nomination deleted", box.authority.revalidate, job, revision=self.revision(box, job))
        state = box.authority.load(job)
        self.assertEqual((state["paused"], state["pause_reason"]), (True, "nomination deleted"))
        return state

    def transition(self, box, job, event, revision, *, confirmed=lambda: True):
        with creation_lock(box.lock_path) as handle:
            return box.authority.supersede_and_install(job, event, revision=revision, creation_lock=handle,
                                                       in_flight_confirmed=confirmed)

    # ---- scenarios ----------------------------------------------------------

    def test_scenario_edited_request_invalidation(self):
        box = Sandbox(self)
        dispatched = []
        # A changed body blocks the START of an effect.
        job, nomination = box.add_job(0)
        box.provider.edit(nomination.comment_id, "/factory run now", FIXTURE_EPOCH + 10)
        self.refused("nomination edited", box.authority.begin_effect, job, LAUNCH, revision=self.revision(box, job))
        state = box.authority.load(job)
        self.assertEqual((state["paused"], state["pause_reason"], state["ledger"]), (True, "nomination edited", {}))
        # Once paused, a RESUME of the same authority is blocked too, without another re-fetch.
        reads = box.provider.reads
        self.refused("paused", box.authority.revalidate, job, revision=state["revision"])
        self.assertEqual(box.provider.reads, reads)
        # A changed edit marker alone (the body is unchanged) blocks the RESUME check.
        job2, nomination2 = box.add_job(1)
        box.provider.edit(nomination2.comment_id, "/factory run", FIXTURE_EPOCH + 5)
        self.refused("nomination edited", box.authority.revalidate, job2, revision=self.revision(box, job2))
        state2 = box.authority.load(job2)
        self.assertEqual((state2["paused"], state2["pause_reason"]), (True, "nomination edited"))
        self.refused("paused", box.authority.begin_effect, job2, LAUNCH, revision=state2["revision"])
        self.assertEqual(box.authority.load(job2)["ledger"], {})
        self.assertEqual(dispatched, [])  # nothing dispatches (no dispatch happens at this layer)
        self.assertEqual(box.provider.posts, [])

    def test_scenario_deleted_request_invalidation(self):
        box = Sandbox(self)
        variants = (("deleted", "nomination deleted"), ("unavailable", "re-fetch unavailable"),
                    ("ambiguous", "re-fetch ambiguous"))
        for index, (variant, expected) in enumerate(variants):
            with self.subTest(variant=variant):
                job, nomination = box.add_job(index)
                if variant == "deleted":
                    box.provider.delete(nomination.comment_id)
                elif variant == "unavailable":
                    box.provider.unavailable = True
                else:
                    box.provider.comments[nomination.comment_id]["author_id"] = 9999
                try:
                    self.refused(expected, box.authority.begin_effect, job, LAUNCH,
                                 revision=self.revision(box, job))
                finally:
                    box.provider.unavailable = False
                state = box.authority.load(job)
                self.assertEqual((state["paused"], state["pause_reason"], state["ledger"]), (True, expected, {}))
                # The resume check is blocked as well, and no effect was ever started.
                self.refused("paused", box.authority.revalidate, job, revision=state["revision"])
        jobs = [box.add_job(3 + offset)[0] for offset in range(3)]
        results = dict(zip((FIRST_COMMENT + 30, FIRST_COMMENT + 40, FIRST_COMMENT + 50), (None, [], "comment")))
        real = box.provider.get_comment
        box.provider.get_comment = lambda repository_id, comment_id: (
            results[comment_id] if comment_id in results else real(repository_id, comment_id))
        for job, result in zip(jobs, results.values()):
            with self.subTest(result=result):
                self.refused("re-fetch unavailable", box.authority.revalidate, job,
                             revision=self.revision(box, job))
                self.assertEqual(box.authority.load(job)["pause_reason"], "re-fetch unavailable")

    def test_authority_revalidate_pauses_on_edit(self):
        box = Sandbox(self)
        job, nomination = box.add_job(0)
        auth = box.authority
        state = auth.begin_effect(job, LAUNCH, revision=self.revision(box, job))
        self.assertEqual(state["ledger"], {LAUNCH: "started"})
        self.refused("effect already begun", auth.begin_effect, job, LAUNCH, revision=state["revision"])  # no replay
        state = auth.confirm_effect(job, LAUNCH, revision=state["revision"])
        self.refused("effect already begun", auth.begin_effect, job, LAUNCH, revision=state["revision"])
        # The ledger refuses nonsense: settle an effect that never started, refuse a begun one.
        self.refused("effect not started", auth.confirm_effect, job, PUSH, revision=state["revision"])
        self.refused("effect not refusable", auth.refuse_effect, job, LAUNCH, revision=state["revision"])
        self.refused("invalid effect", auth.begin_effect, job, "Not A Name", revision=state["revision"])
        state = auth.begin_effect(job, MERGE, revision=state["revision"])
        state = auth.mark_unknown(job, MERGE, revision=state["revision"])
        self.assertEqual(state["ledger"], {LAUNCH: "confirmed", MERGE: "unknown"})
        self.refused("effect already begun", auth.begin_effect, job, MERGE, revision=state["revision"])
        state = auth.refuse_effect(job, PUSH, revision=state["revision"])
        self.assertEqual(state["ledger"][PUSH], "refused")
        state = auth.begin_effect(job, "pr", revision=state["revision"])  # started, outcome not yet known
        # An edit between two effects pauses the authority before the next effect starts.
        box.provider.edit(nomination.comment_id, "/factory run please", FIXTURE_EPOCH + 20)
        reads = box.provider.reads
        self.refused("nomination edited", auth.begin_effect, job, PUSH, revision=state["revision"])
        self.assertEqual(box.provider.reads, reads + 1)  # re-fetched immediately before the effect
        paused = auth.load(job)
        self.assertEqual((paused["paused"], paused["pause_reason"]), (True, "nomination edited"))
        self.assertEqual(paused["ledger"], {LAUNCH: "confirmed", MERGE: "unknown", PUSH: "refused", "pr": "started"})
        # Recording the outcome of an effect that was already started stays possible while paused;
        # starting any further effect does not.
        settled = auth.confirm_effect(job, "pr", revision=paused["revision"])
        self.assertEqual((settled["ledger"]["pr"], settled["paused"]), ("confirmed", True))
        self.refused("paused", auth.begin_effect, job, "status", revision=settled["revision"])
        self.assertNotIn("status", auth.load(job)["ledger"])

    def test_scenario_resume_after_deletion(self):
        """Contract only (fake executor); real cmd_publish re-entry not changed."""
        box = Sandbox(self)
        job, nomination = box.add_job(0)
        state = box.authority.begin_effect(job, LAUNCH, revision=self.revision(box, job))
        state = box.authority.confirm_effect(job, LAUNCH, revision=state["revision"])
        box.provider.delete(nomination.comment_id)
        self.refused("nomination deleted", box.authority.begin_effect, job, PUSH, revision=state["revision"])
        paused = box.authority.load(job)
        self.assertTrue(paused["paused"])
        box.clock.advance(30)
        event = box.fresh(FRESH_COMMENT, actor=SECOND_ACTOR)  # a different eligible maintainer
        state = self.transition(box, job, event, paused["revision"])
        new_key = f"9001:{FIRST_ISSUE}:{FRESH_COMMENT}"
        self.assertEqual((state["active"]["key"], state["active"]["author_id"], state["paused"],
                          state["pause_reason"], state["revision"]), (new_key, SECOND_ACTOR, False, None,
                                                                       paused["revision"] + 1))
        self.assertEqual(state["history"], [{
            "key": nomination.key, "digest": nomination.digest, "comment_id": FIRST_COMMENT,
            "author_id": FIRST_ACTOR, "reason": "nomination deleted", "superseded_by": new_key}])
        self.assertEqual(state["ledger"], {LAUNCH: "confirmed"})  # the confirmed effect is not forgotten
        record = box.store.read_record(new_key)
        self.assertEqual((record["disposition"], record["job_id"], record["nomination"]["author_id"]),
                         (RESUME, job["id"], SECOND_ACTOR))
        entries = box.transitions()  # exactly one audit entry naming both comments and both authors
        self.assertEqual(len(entries), 1)
        self.assertEqual({k: entries[0][k] for k in ("from_key", "from_author", "to_key", "to_author")},
                         {"from_key": nomination.key, "from_author": FIRST_ACTOR, "to_key": new_key,
                          "to_author": SECOND_ACTOR})
        self.assertEqual(box.intents(), [])
        self.assertEqual(box.provider.posts, [])  # no issue comment; no effect was dispatched
        # The original stays in the store as history (its record is unchanged).
        self.assertEqual(box.store.read_record(nomination.key)["disposition"], "ADMITTED")
        box.authority.begin_effect(job, PUSH, revision=state["revision"])  # the job is no longer blocked

    def test_scenario_per_effect_checks_after_transition(self):
        box = Sandbox(self)
        job, nomination = box.add_job(0)
        paused = self.pause_by_deletion(box, job)
        box.clock.advance(30)
        state = self.transition(box, job, box.fresh(), paused["revision"])
        box.provider.requested.clear()
        state = box.authority.begin_effect(job, PUSH, revision=state["revision"])
        self.assertEqual(box.provider.requested, [FRESH_COMMENT])  # only the new nomination is consulted
        state = box.authority.confirm_effect(job, PUSH, revision=state["revision"])
        # Even a recreated, unedited original is never consulted: it is superseded history.
        box.provider.seed(FIRST_COMMENT)
        box.provider.requested.clear()
        state = box.authority.begin_effect(job, MERGE, revision=state["revision"])
        self.assertEqual(box.provider.requested, [FRESH_COMMENT])
        state = box.authority.confirm_effect(job, MERGE, revision=state["revision"])
        # Deleting the NEW nomination blocks the next effect again.
        box.provider.delete(FRESH_COMMENT)
        box.provider.requested.clear()
        self.refused("nomination deleted", box.authority.begin_effect, job, "status", revision=state["revision"])
        self.assertEqual(box.provider.requested, [FRESH_COMMENT])
        blocked = box.authority.load(job)
        self.assertEqual((blocked["paused"], blocked["pause_reason"]), (True, "nomination deleted"))
        self.assertNotIn("status", blocked["ledger"])

    def test_remediation_w_a_a_stale_transition_does_not_consume_the_fresh_resume_record(self):
        box = Sandbox(self, "w-a")
        job, nomination = box.add_job(0)
        paused = self.pause_by_deletion(box, job)
        box.clock.advance(30)
        event = box.fresh()
        new_key = f"9001:{FIRST_ISSUE}:{FRESH_COMMENT}"
        real = box.store.check_resume
        moved = []

        def racing(candidate, *, creation_lock):
            # A concurrent writer moves the authority's revision after the transition checked it and before
            # the transition applies (a settled outcome stays recordable while paused).
            result = real(candidate, creation_lock=creation_lock)
            moved.append(box.authority.refuse_effect(job, PUSH, revision=paused["revision"])["revision"])
            return result

        with self.subTest("a stale transition is a conflict and the fresh resume identity stays unconsumed"):
            with patch.object(box.store, "check_resume", racing):
                with creation_lock(box.lock_path) as handle:
                    with self.assertRaises(AuthorityError) as caught:
                        box.authority.supersede_and_install(job, event, revision=paused["revision"],
                                                            creation_lock=handle, in_flight_confirmed=lambda: True)
            self.assertEqual(moved, [paused["revision"] + 1])  # the race really happened
            self.assertEqual(caught.exception.category, "transition conflict")
            self.assertIsNone(box.store.read_record(new_key))  # not consumed by the stale transition
            self.assertEqual([e for e in box.store.entries().values() if e["disposition"] == RESUME], [])
            self.assertEqual(box.transitions(), [])
            state = box.authority.load(job)
            self.assertEqual((state["active"]["key"], state["paused"], state["pause_reason"]),
                             (nomination.key, True, "transition conflict"))
        with self.subTest("positive control: the same transition without a race still installs"):
            control = Sandbox(self, "w-a-control")
            other_job, other_nomination = control.add_job(0)
            other_paused = self.pause_by_deletion(control, other_job)
            control.clock.advance(30)
            installed = self.transition(control, other_job, control.fresh(), other_paused["revision"])
            self.assertEqual(installed["active"]["key"], new_key)
            self.assertEqual(control.store.read_record(new_key)["disposition"], RESUME)

    def test_scenario_authority_transition_crash(self):
        """Contract only (fake executor): the transition is a write-ahead intent plus idempotent steps."""
        cases = ((0, False), (1, False), (2, False), (3, False), (4, True))
        for completed, before_removal in cases:
            with self.subTest(completed_writes=completed):
                box = Sandbox(self, f"crash{completed}")
                job, nomination = box.add_job(0)
                state = box.authority.begin_effect(job, LAUNCH, revision=self.revision(box, job))
                box.authority.confirm_effect(job, LAUNCH, revision=self.revision(box, job))
                paused = self.pause_by_deletion(box, job)
                box.clock.advance(30)
                event = box.fresh()
                new_key = f"9001:{FIRST_ISSUE}:{FRESH_COMMENT}"
                with creation_lock(box.lock_path) as handle:
                    with crash_after_writes(completed, before_intent_removal=before_removal) as seen:
                        with self.assertRaises(Crash):
                            box.authority.supersede_and_install(
                                job, event, revision=paused["revision"], creation_lock=handle,
                                in_flight_confirmed=lambda: True)
                    self.assertEqual(seen["count"], completed)
                    auth = box.restart()  # the process died; a new one opens the same state
                    if completed == 0:
                        # Crash before the intent: nothing changed, the old authority is still the one active.
                        after = auth.load(job)
                        self.assertEqual((after["active"]["key"], after["paused"], after["revision"]),
                                         (nomination.key, True, paused["revision"]))
                        self.assertEqual((box.intents(), box.transitions(), box.store.read_record(new_key)),
                                         ([], [], None))
                        self.assertEqual(auth.recover(job, creation_lock=handle)["active"]["key"], nomination.key)
                        continue
                    # The intent exists, so every ordinary use is blocked until recovery: nothing can run.
                    self.assertEqual(len(box.intents()), 1)
                    self.refused("transition pending", auth.load, job)
                    self.refused("transition pending", auth.begin_effect, job, PUSH, revision=paused["revision"])
                    recovered = auth.recover(job, creation_lock=handle)
                    again = auth.recover(job, creation_lock=handle)  # idempotent
                self.assertEqual(recovered, again)
                raw = box.raw(job)
                self.assertEqual(raw, recovered)
                # Exactly one active authority, the new one; the original is history; never both, never none.
                self.assertEqual((raw["active"]["key"], raw["paused"], raw["revision"]),
                                 (new_key, False, paused["revision"] + 1))
                self.assertEqual([item["key"] for item in raw["history"]], [nomination.key])
                self.assertEqual(raw["ledger"], {LAUNCH: "confirmed"})
                records = [e for e in box.store.entries().values() if e["disposition"] == RESUME]
                self.assertEqual([(e["key"], e["job_id"]) for e in records], [(new_key, job["id"])])
                self.assertEqual(len(box.transitions()), 1)  # one audit entry, however often it rolled forward
                self.assertEqual(box.intents(), [])
        # When on-disk state contradicts the intent, recovery cannot establish completion: the job stays paused.
        for variant in ("record-conflict", "corrupt-intent"):
            with self.subTest(variant=variant):
                box = Sandbox(self, variant)
                job, nomination = box.add_job(0)
                paused = self.pause_by_deletion(box, job)
                box.clock.advance(30)
                event = box.fresh()
                new_key = f"9001:{FIRST_ISSUE}:{FRESH_COMMENT}"
                with creation_lock(box.lock_path) as handle:
                    with crash_after_writes(1):  # only the intent reaches the disk
                        with self.assertRaises(Crash):
                            box.authority.supersede_and_install(
                                job, event, revision=paused["revision"], creation_lock=handle,
                                in_flight_confirmed=lambda: True)
                    auth = box.restart()
                    if variant == "record-conflict":  # the new identity became a consumed one meanwhile
                        other = fixture_nomination(FRESH_COMMENT, issue=FIRST_ISSUE, actor=SECOND_ACTOR,
                                                   created_at=box.clock.now, provider=FakeProvider())
                        box.store.admit(other, creation_lock=handle, active_jobs=lambda issue: [job["id"]],
                                        capacity=lambda: False)
                        self.assertEqual(box.store.read_record(new_key)["disposition"], IGNORED_DUPLICATE)
                    else:
                        intent = box.directory / "authority" / f"t-{job['id']}.json"
                        intent.unlink()
                        intent.write_text("not json")
                        intent.chmod(0o600)
                    self.refused("transition conflict", auth.recover, job, creation_lock=handle)
                state = auth.load(job)  # one active (the old one), paused, and not pending any more
                self.assertEqual((state["active"]["key"], state["paused"], state["pause_reason"]),
                                 (nomination.key, True, "transition conflict"))
                self.assertEqual(state["revision"], paused["revision"] + 1)
                self.assertEqual((box.transitions(), [i for i in box.intents() if not i.endswith(".conflict.json")]),
                                 ([], []))
                self.assertEqual(len(box.intents()), 1)  # the intent is kept for forensics under another name

    def test_scenario_invalid_resume_nomination(self):
        box = Sandbox(self)
        job, nomination = box.add_job(0)
        paused = self.pause_by_deletion(box, job)
        box.clock.advance(30)
        before = box.authority_path(job).read_bytes()

        def unchanged():
            self.assertEqual(box.authority_path(job).read_bytes(), before)
            self.assertEqual((box.intents(), box.transitions()), ([], []))
            self.assertEqual({e["disposition"] for e in box.store.entries().values()}, {"ADMITTED"})
            state = box.authority.load(job)
            self.assertEqual((state["paused"], state["active"]["key"]), (True, nomination.key))

        # A transition while in-flight outcomes are not confirmed is refused, before any re-fetch.
        event = box.fresh()
        reads = box.provider.reads

        def raising():
            raise RuntimeError("boom")

        for predicate in (lambda: False, lambda: None, lambda: "yes", lambda: 1, raising):
            with self.subTest(predicate=predicate):
                self.refused("in-flight unconfirmed", self.transition, box, job, event, paused["revision"],
                             confirmed=predicate)
        self.assertEqual(box.provider.reads, reads)
        unchanged()
        # A fresh nomination that fails provenance or eligibility replaces nothing.
        box.provider.edit(FRESH_COMMENT, "/factory run", box.clock.now + 5)  # edited before admission
        self.refused("invalid resume nomination", self.transition, box, job, event, paused["revision"])
        self.assertEqual(box.store.audit_records()[-1]["category"],
                         "edited or edit marker not equal to creation time")
        unchanged()
        event = box.fresh(FRESH_COMMENT + 1)
        box.reader.role = "read"
        self.refused("invalid resume nomination", self.transition, box, job, event, paused["revision"])
        self.assertEqual(box.store.audit_records()[-1]["category"], "ineligible")
        box.reader.role = "write"
        unchanged()
        other_issue = box.fresh(FRESH_COMMENT + 2, issue=FIRST_ISSUE + 50)  # a comment on some other issue
        self.refused("invalid resume nomination", self.transition, box, job, other_issue, paused["revision"])
        self.assertEqual(box.store.audit_records()[-1]["category"], "target mismatch")
        unchanged()
        stale = box.fresh(FRESH_COMMENT + 3, created_at=box.clock.now - 901)  # outside the admission window
        self.refused("invalid resume nomination", self.transition, box, job, stale, paused["revision"])
        self.assertEqual(box.store.audit_records()[-1]["category"], "stale")
        unchanged()
        # A consumed identity: the original's own comment (recreated, unedited) and an ignored duplicate.
        box.provider.seed(FIRST_COMMENT)
        self.refused("consumed identity", self.transition, box, job, created_event(FIRST_COMMENT), paused["revision"])
        unchanged_store = {e["key"] for e in box.store.entries().values()}
        self.assertEqual(unchanged_store, {nomination.key})
        box.provider.delete(FIRST_COMMENT)
        event = box.fresh(FRESH_COMMENT + 4)
        duplicate = fixture_nomination(FRESH_COMMENT + 4, issue=FIRST_ISSUE, actor=SECOND_ACTOR,
                                       created_at=box.clock.now, provider=FakeProvider())
        with creation_lock(box.lock_path) as handle:
            box.store.admit(duplicate, creation_lock=handle, active_jobs=lambda issue: [job["id"]],
                            capacity=lambda: False)
        self.refused("consumed identity", self.transition, box, job, event, paused["revision"])
        self.assertEqual(box.authority_path(job).read_bytes(), before)
        self.assertEqual(box.intents(), [])
        self.assertEqual(box.transitions(), [])
        state = box.authority.load(job)
        self.assertEqual((state["paused"], state["active"]["key"]), (True, nomination.key))
        # A transition on an authority that is not paused is refused as well.
        job2, _ = box.add_job(1)
        self.refused("not paused", self.transition, box, job2, box.fresh(FRESH_COMMENT + 5, issue=FIRST_ISSUE + 1),
                     self.revision(box, job2))

    def test_authority_stale_revision_refused(self):
        box = Sandbox(self)
        job, nomination = box.add_job(0)
        auth = box.authority
        first = auth.load(job)["revision"]
        paused = auth.pause(job, "eligibility lost", revision=first)
        self.assertEqual((paused["revision"], paused["paused"]), (first + 1, True))
        before = box.authority_path(job).read_bytes()
        self.refused("stale revision", auth.pause, job, "nomination edited", revision=first)
        self.refused("stale revision", auth.begin_effect, job, LAUNCH, revision=first)
        self.refused("stale revision", auth.confirm_effect, job, LAUNCH, revision=first)
        self.refused("stale revision", auth.refuse_effect, job, LAUNCH, revision=first)
        self.refused("stale revision", auth.revalidate, job, revision=first)
        self.refused("stale revision", self.transition, box, job, box.fresh(), first)
        for bad in (None, "1", 1.0, True):
            with self.subTest(revision=bad):
                self.refused("stale revision", auth.pause, job, "nomination edited", revision=bad)
        self.assertEqual(box.authority_path(job).read_bytes(), before)  # nothing changed
        self.assertEqual(auth.load(job)["pause_reason"], "eligibility lost")
        # A race: the caller read the state, another writer committed, then the caller writes with the
        # revision it read. The pre-checks pass on the stale snapshot; the commit itself must refuse.
        snapshot = auth.load(job)
        other = auth.refuse_effect(job, PUSH, revision=snapshot["revision"])  # the competing writer wins
        self.assertEqual(other["revision"], snapshot["revision"] + 1)
        after_winner = box.authority_path(job).read_bytes()
        with patch.object(auth, "_active_state", return_value=snapshot):
            self.refused("stale revision", auth.refuse_effect, job, MERGE, revision=snapshot["revision"])
            self.refused("stale revision", auth.pause, job, "nomination edited", revision=snapshot["revision"])
        self.assertEqual(box.authority_path(job).read_bytes(), after_winner)  # the loser changed nothing

    def test_authority_inactive_and_fail_closed(self):
        box = Sandbox(self)
        spy = Mock(side_effect=AssertionError("the store must not be read for an unmarked job"))
        unmarked = {"id": "009-no-marker", "issue": FIRST_ISSUE, "stage": "running"}
        box.store.read_record = spy
        try:
            self.assertIsNone(box.authority.load(unmarked))
            self.assertIsNone(box.authority.recover(unmarked, creation_lock=None))
            self.refused("inactive", box.authority.begin_effect, unmarked, LAUNCH, revision=1)
        finally:
            del box.store.read_record
        spy.assert_not_called()
        self.assertEqual(box.provider.reads, 0)
        self.assertFalse((box.directory / "authority").exists())  # zero reads, zero writes
        # A marker that does not match its record fails closed (the plan 08-01 contract).
        job, nomination = box.add_job(0)
        with self.assertRaises(NominationBindingError):
            box.authority.load({**job, "nomination": {"key": nomination.key, "digest": "0" * 64}})
        with self.assertRaises(NominationBindingError):
            box.authority.load({**job, "nomination": {"key": "9001:1:1", "digest": nomination.digest}})
        # A marker is present and the authority record is unreadable: refused, never guessed.
        state = box.authority.load(job)
        path = box.authority_path(job)
        good = path.read_text()
        variants = {}

        def garbage():
            path.unlink()
            path.write_text("not json at all")
            path.chmod(0o600)

        def wrong_schema():
            path.unlink()
            path.write_text(json.dumps({**state, "revision": "one"}))
            path.chmod(0o600)

        def wrong_job():
            path.unlink()
            path.write_text(json.dumps({**state, "job_id": "002-other"}))
            path.chmod(0o600)

        def symlink():
            path.unlink()
            (box.directory / "elsewhere.json").write_text(good)
            os.symlink(box.directory / "elsewhere.json", path)

        def open_permissions():
            path.unlink()
            path.write_text(good)
            path.chmod(0o644)

        def not_bound():  # a well-formed record for a different nomination
            path.unlink()
            other = json.loads(good)
            other["active"].update(key="9001:301:6", comment_id=6)
            path.write_text(json.dumps(other))
            path.chmod(0o600)

        for name, damage in (("garbage", garbage), ("wrong schema", wrong_schema), ("wrong job", wrong_job),
                             ("symlink", symlink), ("open permissions", open_permissions)):
            with self.subTest(damage=name):
                damage()
                self.refused("authority unreadable", box.authority.load, job)
                self.refused("authority unreadable", box.authority.begin_effect, job, LAUNCH, revision=1)
                variants[name] = True
        with self.subTest(damage="bound to a different nomination"):
            not_bound()
            self.refused("authority mismatch", box.authority.load, job)
        # A missing authority record is not silently re-created once a transition happened.
        path.unlink(missing_ok=True)
        path.write_text(good)
        path.chmod(0o600)
        paused = self.pause_by_deletion(box, job)
        box.clock.advance(30)
        self.transition(box, job, box.fresh(), paused["revision"])
        path.unlink()
        self.refused("authority unreadable", box.authority.load, job)


    def test_remediation_f3_missing_authority_file_is_never_recreated(self):
        """Remediation A, F3: once a job's authority was initialised (an initialisation marker exists beside it),
        a MISSING authority file is refused with a fixed category and is never recreated with an empty ledger and
        an unpaused state, whether or not a transition ever happened. Creation is allowed only for a job that has
        no marker yet."""
        box = Sandbox(self)
        job, _ = box.add_job(0)
        first = box.authority.load(job)  # initialisation: creation by the nomination gate's new job
        self.assertEqual((first["revision"], first["ledger"], first["paused"]), (1, {}, False))
        started = box.authority.begin_effect(job, LAUNCH, revision=first["revision"])  # replay history exists
        self.assertEqual(started["ledger"], {LAUNCH: "started"})
        path = box.authority_path(job)
        self.assertEqual(box.authority.load(job)["ledger"], {LAUNCH: "started"})  # positive control: loads again
        directory = path.parent
        names_before = sorted(os.listdir(directory))
        path.unlink()
        names_after_loss = sorted(os.listdir(directory))
        for label, call in (("load", lambda: box.authority.load(job)),
                            ("a restarted authority", lambda: box.restart().load(job)),
                            ("begin_effect", lambda: box.authority.begin_effect(job, "push-aaaa", revision=1)),
                            ("pause", lambda: box.authority.pause(job, "eligibility lost", revision=1))):
            with self.subTest(label):
                self.refused("authority unreadable", call)
                self.assertFalse(path.exists())  # nothing recreated, no ledger reset, no unpaused state
                self.assertEqual(sorted(os.listdir(directory)), names_after_loss)
        with self.subTest("the loss removed exactly the authority file"):
            self.assertEqual(sorted(set(names_before) - set(names_after_loss)), [path.name])
        with self.subTest("a legacy authority file with no marker is accepted once, and then it is protected too"):
            other, _ = box.add_job(1)
            box.authority.load(other)
            (directory / f"m-{other['id']}.json").unlink(missing_ok=True)  # as if written before markers existed
            self.assertEqual(box.authority.load(other)["revision"], 1)  # the file existed: a marker is backfilled
            box.authority_path(other).unlink()
            self.refused("authority unreadable", box.authority.load, other)
            self.assertFalse(box.authority_path(other).exists())


if __name__ == "__main__":
    unittest.main()
