"""AC-301 and AC-304: nomination provenance and eligibility, exercised against fakes.

Offline; fakes and fabricated values only. The real validator (the Phase 8
provenance module) runs against a fake provider and a fake permission reader.
Every rejection yields only a fixed-category audit record: no issue comment, no
record, no job. Real delivery authenticity, the real permission query and the
reliability of the edit marker are live-only and UNKNOWN (U-06, U-07, U-10).
"""

import json
import runpy
import sys
import tempfile
import traceback
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from nomination_fixtures import (FABRICATED_SECRET, FIRST_ACTOR, FIRST_COMMENT, FIRST_ISSUE, FIXTURE_EPOCH,
                                 REPOSITORY_ID, FakePermissionReader, FakeProvider, FixtureClock,
                                 ProviderUnavailable, admit_under_lock, created_event, fixture_allowlist_check, fixture_nomination,
                                 make_store, offline_effect_guard, rejection_category)
import _nomination_store
from _nomination_provenance import CATEGORIES, WRITE_ROLES, Nomination, Rejected, bound_digest, validate_event
from _nomination_store import AUDIT_CATEGORIES, ADMITTED, NominationRefused

ROOT = Path(__file__).resolve().parents[1]
OTHER_REPOSITORY = REPOSITORY_ID + 1
NON_ALLOWLISTED = 7003
SECOND_ALLOWLISTED = 7002


class ScriptedProvider(FakeProvider):
    """Returns exactly what the test scripts instead of a seeded comment."""

    def __init__(self, result):
        super().__init__()
        self.result = result

    def get_comment(self, repository_id, comment_id):
        self.reads += 1
        return self.result


class ProvenanceTestCase(unittest.TestCase):
    def setUp(self):
        self.clock = FixtureClock()
        _nomination_store.reset_gate()
        self.addCleanup(_nomination_store.reset_gate)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.lock_path = self.directory / ".creation.lock"
        self.jobs = self.directory / "jobs"
        guard = offline_effect_guard()
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        self.store = make_store(self.directory, self.clock, self.lock_path, self.jobs)
        self.audited = 0

    # ---- helpers ------------------------------------------------------------

    def seeded(self, **kwargs):
        provider = FakeProvider()
        provider.seed(**kwargs)
        return provider

    def reject(self, expected, event, provider, reader=None, **kwargs):
        """The request is rejected with the fixed category; only an audit record results."""
        reader = reader if reader is not None else FakePermissionReader("write")
        category = rejection_category(event, provider, reader, **kwargs)
        self.assertEqual(category, expected)
        self.assertIn(category, CATEGORIES)
        self.store.audit(category)
        self.audited += 1
        records = self.store.audit_records()
        self.assertLessEqual(len(records), self.store.limits.audit_retention)  # bounded
        self.assertEqual((records[-1]["seq"], records[-1]["category"]), (self.audited, category))
        self.assertEqual(set(records[-1]), {"seq", "at", "category"})  # nothing else is recorded
        self.assertEqual(self.store.entries(), {})  # no record, no tombstone
        self.assertFalse(self.jobs.exists())  # no job
        self.assertEqual(provider.posts, [])  # no issue comment
        return reader

    def accept(self, event, provider, reader=None, **kwargs):
        reader = reader if reader is not None else FakePermissionReader("write")
        return validate_event(event, provider, reader, kwargs.get("allowlist", fixture_allowlist_check),
                              {"repository_id": REPOSITORY_ID})

    # ---- scenarios ----------------------------------------------------------

    def test_scenario_nomination_provenance(self):
        nomination = fixture_nomination()
        self.assertIsInstance(nomination, Nomination)
        bound = nomination.bound()
        self.assertEqual(nomination.digest, bound_digest(bound))
        # The bound record round-trips through the durable store unchanged.
        self.assertEqual(admit_under_lock(self.store, self.lock_path, nomination), ADMITTED)
        stored = self.store.read_record(nomination.key)
        self.assertEqual(stored["nomination"], bound)
        self.assertEqual(stored["digest"], nomination.digest)
        # The digest changes when ANY bound field changes (and when the snapshot changes).
        changed = {"repository_id": 1, "issue": 1, "comment_id": 1, "author_id": 1, "body": "/factory run ",
                   "event_type": "issue_comment.edited", "created_at": 1,
                   "eligibility": [["allowlisted", False], ["role", "write"]]}
        self.assertEqual(set(changed), set(bound))
        for field, value in changed.items():
            with self.subTest(field=field):
                self.assertNotEqual(bound_digest({**bound, field: value}), nomination.digest)
        self.assertEqual(dict(nomination.eligibility), {"allowlisted": True, "role": "write"})

    def test_scenario_spoofed_actor(self):
        # The payload names an allowlisted maintainer; the re-fetched author is someone else.
        for author in (NON_ALLOWLISTED, SECOND_ALLOWLISTED):
            with self.subTest(author=author):
                provider = self.seeded(author=author)
                reader = self.reject("actor mismatch", created_event(actor=FIRST_ACTOR), provider)
                # The permission reader was never asked about the payload's actor.
                self.assertNotIn(FIRST_ACTOR, reader.asked)
        # Control: eligibility is evaluated for the re-fetched author, and only for that author.
        provider = self.seeded(author=SECOND_ALLOWLISTED)
        reader = FakePermissionReader("write")
        nomination = self.accept(created_event(actor=SECOND_ALLOWLISTED), provider, reader)
        self.assertEqual((reader.asked, nomination.author_id), ([SECOND_ALLOWLISTED], SECOND_ALLOWLISTED))

    def test_scenario_mismatched_comment(self):
        for field, value, expected in (("id", FIRST_COMMENT + 1, "comment mismatch"),
                                       ("repository_id", OTHER_REPOSITORY, "comment mismatch"),
                                       ("issue_number", FIRST_ISSUE + 1, "comment mismatch"),
                                       ("author_id", NON_ALLOWLISTED, "actor mismatch"),
                                       ("body", "/factory run now", "body not the exact command")):
            with self.subTest(field=field):
                provider = self.seeded()
                provider.comments[FIRST_COMMENT][field] = value
                self.reject(expected, created_event(), provider)
        # A payload that CLAIMS a body or creation time is only ever compared with the re-fetch.
        for claim, value in (("created_at", FIXTURE_EPOCH + 5), ("body", "/factory run now")):
            with self.subTest(claim=claim):
                self.reject("comment mismatch", {**created_event(), claim: value}, self.seeded())
        matching = {**created_event(), "created_at": FIXTURE_EPOCH, "body": "/factory run"}
        self.assertEqual(self.accept(matching, self.seeded()).key, f"{REPOSITORY_ID}:{FIRST_ISSUE}:{FIRST_COMMENT}")

    def test_scenario_mismatched_target(self):
        # Payload versus the configured target: refused before any re-fetch.
        provider = self.seeded(repository_id=OTHER_REPOSITORY)
        self.reject("target mismatch", created_event(repository_id=OTHER_REPOSITORY), provider)
        self.assertEqual(provider.reads, 0)
        provider = self.seeded()
        self.reject("target mismatch", created_event(), provider,
                    target={"repository_id": REPOSITORY_ID, "issue_number": FIRST_ISSUE + 1})
        self.reject("target mismatch", created_event(), provider, target={"issue_number": FIRST_ISSUE})
        self.reject("target mismatch", created_event(), provider, target={})
        self.assertEqual(provider.reads, 0)
        # Payload versus the re-fetched comment: repository or issue differs.
        for field, value in (("repository_id", OTHER_REPOSITORY), ("issue_number", FIRST_ISSUE + 1)):
            with self.subTest(field=field):
                provider = self.seeded()
                provider.comments[FIRST_COMMENT][field] = value
                self.reject("comment mismatch", created_event(), provider)
        # Control: the configured issue matches.
        ok = self.accept(created_event(), self.seeded())
        self.assertEqual((ok.repository_id, ok.issue), (REPOSITORY_ID, FIRST_ISSUE))

    def test_scenario_unavailable_re_fetch(self):
        provider = self.seeded()
        provider.unavailable = True
        self.reject("re-fetch unavailable", created_event(), provider)
        self.assertEqual(provider.reads, 1)
        for result in (None, [], "comment", 5):
            with self.subTest(result=result):
                self.reject("re-fetch unavailable", created_event(), ScriptedProvider(result))
        gone = self.seeded()
        gone.delete(FIRST_COMMENT)  # the fake raises KeyError
        self.reject("re-fetch unavailable", created_event(), gone)
        # An ambiguous (empty) answer never passes.
        self.reject("provenance unestablished", created_event(), ScriptedProvider({}))
        self.reject("comment mismatch", created_event(), ScriptedProvider({"is_pull_request": False}))

    def test_scenario_forged_created_event(self):
        # The payload says created; the re-fetched edit marker disagrees with the creation time.
        for marker in (FIXTURE_EPOCH + 5, FIXTURE_EPOCH - 5):
            with self.subTest(marker=marker):
                provider = self.seeded(updated_at=marker)
                self.reject("edited or edit marker not equal to creation time", created_event(), provider)

    def test_scenario_edit_before_admission(self):
        provider = self.seeded(body="hello")
        provider.edit(FIRST_COMMENT, "/factory run", FIXTURE_EPOCH + 10)  # edited into the exact command
        self.reject("edited or edit marker not equal to creation time", created_event(), provider)
        # A fresh created comment is required, and is accepted.
        provider.seed(FIRST_COMMENT + 1)
        fresh = self.accept(created_event(FIRST_COMMENT + 1), provider)
        self.assertEqual(fresh.comment_id, FIRST_COMMENT + 1)

    def test_scenario_unestablished_creation_provenance(self):
        missing = object()
        for field in ("created_at", "updated_at"):
            for value in (missing, None, "1800000000", True, 0, -1, 1.5):
                with self.subTest(field=field, value=value):
                    provider = self.seeded()
                    if value is missing:
                        del provider.comments[FIRST_COMMENT][field]
                    else:
                        provider.comments[FIRST_COMMENT][field] = value
                    self.reject("provenance unestablished", created_event(), provider)

    def test_scenario_missing_provenance(self):
        for field in ("event", "action", "comment_id", "repository_id", "issue_number", "actor_id"):
            with self.subTest(missing=field):
                event = created_event()
                del event[field]
                self.reject("missing provenance", event, self.seeded())
        for field in ("comment_id", "repository_id", "issue_number", "actor_id"):
            for value in ("5001", 0, True, None, -3):
                with self.subTest(field=field, value=value):
                    self.reject("missing provenance", {**created_event(), field: value}, self.seeded())
        for event in (None, [], "event", 5):
            with self.subTest(event=event):
                self.reject("missing provenance", event, self.seeded())

    def test_scenario_pull_request_comment_rejection(self):
        # Even with the exact command and an eligible author.
        self.reject("not an issue", {**created_event(), "is_pull_request": True}, self.seeded())
        self.reject("not an issue", {**created_event(), "is_pull_request": "yes"}, self.seeded())
        # The payload says nothing or false; the re-fetched record says the issue number is a pull request.
        self.reject("not an issue", created_event(), self.seeded(is_pull_request=True))
        self.reject("not an issue", {**created_event(), "is_pull_request": False},
                    self.seeded(is_pull_request=True))
        # An ambiguous re-fetched answer is unestablished, never a pass.
        for value in (None, "false", 0):
            with self.subTest(value=value):
                provider = self.seeded()
                provider.comments[FIRST_COMMENT]["is_pull_request"] = value
                self.reject("provenance unestablished", created_event(), provider)
        provider = self.seeded()
        del provider.comments[FIRST_COMMENT]["is_pull_request"]
        self.reject("provenance unestablished", created_event(), provider)

    def test_scenario_reaction_and_label_authority(self):
        base = created_event()
        events = (({**base, "event": "reaction", "action": "created"}, "not a created event"),
                  ({**base, "event": "issues", "action": "labeled"}, "not a created event"),
                  ({**base, "event": "issues", "action": "unlabeled"}, "not a created event"),
                  ({**base, "action": "edited"}, "not a created event"),
                  ({**base, "action": "deleted"}, "not a created event"),
                  ({"event": "reaction", "action": "created", "actor_id": FIRST_ACTOR}, "missing provenance"),
                  ({"event": "issues", "action": "labeled", "label": "factory:queued"}, "missing provenance"))
        for event, expected in events:
            with self.subTest(event=event):
                provider = self.seeded()
                reader = self.reject(expected, event, provider)
                self.assertEqual((provider.reads, reader.reads), (0, 0))  # rejected before any read
        # Regression pin (true at HEAD by design): job.creation_issue demands the queue label for a
        # non-nominated request and ignores it for a nominated one.
        namespace = runpy.run_path(str(ROOT / "factory" / "bin" / "job"))["main"].__globals__
        queue = namespace["LABELS"]["queue"]

        def issue(labels):
            return {"number": FIRST_ISSUE, "title": "Add a number", "body": "An offline fixture.",
                    "state": "OPEN", "labels": [{"name": name} for name in labels]}

        original = namespace["fetch_issue"]
        self.addCleanup(namespace.__setitem__, "fetch_issue", original)
        namespace["fetch_issue"] = lambda number: issue([])
        with self.assertRaises(SystemExit):
            namespace["creation_issue"](FIRST_ISSUE, False)
        self.assertEqual(namespace["creation_issue"](FIRST_ISSUE, True)["number"], FIRST_ISSUE)
        namespace["fetch_issue"] = lambda number: issue([queue])
        self.assertEqual(namespace["creation_issue"](FIRST_ISSUE, False)["number"], FIRST_ISSUE)

    def test_scenario_permission_denial(self):
        for role in ("read", "triage", "none"):
            with self.subTest(role=role):
                provider = self.seeded()
                reader = self.reject("ineligible", created_event(), provider, FakePermissionReader(role))
                self.assertEqual(reader.asked, [FIRST_ACTOR])
        # A missing allowlist entry (a write role is not enough).
        provider = self.seeded(author=NON_ALLOWLISTED)
        self.reject("ineligible", created_event(actor=NON_ALLOWLISTED), provider)
        # With no allowlist injected every request is denied, whatever the role.
        for role in sorted(WRITE_ROLES):
            with self.subTest(no_allowlist=role):
                self.reject("ineligible", created_event(), self.seeded(), FakePermissionReader(role),
                            allowlist_check=None)
        records = self.store.audit_records()  # one bounded record per rejection
        self.assertEqual(len(records), self.audited)
        self.assertLessEqual(len(records), self.store.limits.audit_retention)

    def test_scenario_permission_uncertainty(self):
        for error in (ProviderUnavailable(FABRICATED_SECRET), RuntimeError("boom"), OSError("denied")):
            with self.subTest(error=type(error).__name__):
                self.reject("permission uncertain", created_event(), self.seeded(),
                            FakePermissionReader(error=error))
        for role in (None, 5, ["write"], b"write", "owner", "WRITE", "", " write"):
            with self.subTest(role=role):
                self.reject("permission uncertain", created_event(), self.seeded(), FakePermissionReader(role))
        # An allowlist that raises or answers anything but exactly True denies.
        def raising(actor):
            raise RuntimeError("allowlist unavailable")

        for check in (raising, lambda actor: 1, lambda actor: "yes", lambda actor: None):
            with self.subTest(check=check):
                self.reject("ineligible", created_event(), self.seeded(), allowlist_check=check)
        # Only write, maintain and admin pass, and only together with allowlist membership.
        for role in sorted(WRITE_ROLES):
            with self.subTest(passes=role):
                nomination = self.accept(created_event(), self.seeded(), FakePermissionReader(role))
                self.assertEqual(dict(nomination.eligibility), {"allowlisted": True, "role": role})
        self.assertEqual(WRITE_ROLES, frozenset({"write", "maintain", "admin"}))

    def test_audit_never_contains_body_or_secret(self):
        body = "please run " + FABRICATED_SECRET
        provider = self.seeded(body=body, author=NON_ALLOWLISTED)
        reader = FakePermissionReader(error=ProviderUnavailable(FABRICATED_SECRET))
        cases = ((created_event(actor=NON_ALLOWLISTED), provider, FakePermissionReader("write")),
                 (created_event(), self.seeded(body=body), FakePermissionReader("write")),
                 (created_event(), self.seeded(), reader))
        for event, case_provider, case_reader in cases:
            with self.assertRaises(Rejected) as caught:
                validate_event(event, case_provider, case_reader, fixture_allowlist_check,
                               {"repository_id": REPOSITORY_ID})
            exception = caught.exception
            self.assertEqual(str(exception), exception.category)
            rendered = "".join(traceback.format_exception(exception)) + repr(exception) + repr(exception.args)
            for forbidden in (FABRICATED_SECRET, "please run", "fixture-actor"):
                self.assertNotIn(forbidden, rendered)
            self.store.audit(exception.category)
        # Nothing the store wrote (audit file, any temporary or record file) holds the body or the secret.
        written = "".join(path.read_text() for path in sorted(self.store.directory.rglob("*")) if path.is_file())
        for forbidden in (FABRICATED_SECRET, "please run", "fixture-actor", str(NON_ALLOWLISTED), "/factory run"):
            self.assertNotIn(forbidden, written)
        records = json.loads((self.store.directory / "audit.json").read_text())["records"]
        self.assertEqual({record["category"] for record in records} - set(AUDIT_CATEGORIES), set())
        with self.assertRaises(ValueError):
            self.store.audit(body)  # free text is refused outright
        self.assertEqual(NominationRefused("stale").category, "stale")


if __name__ == "__main__":
    unittest.main()
