"""The status view of nominated work: `factory/jobs/intake-status.json` and its page (plan 12-09, DASH-04).

Command cases run the checkout's real `job` and `dispatch`. The page cases run the page's own script under node
with a fake `document` and `fetch`. Offline: fakes and fabricated values only.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from intake_fixtures import (  # first: it puts factory/bin on sys.path
    AUTHOR_ID, ISSUE, LOGIN, REPOSITORY, REPOSITORY_ID, ROOT, IntakeCase, LaunchCase, write_owner)

import _nominated_runner as runner

PAGE_FILE = ROOT / "factory" / "dashboard.html"
STATUS = "jobs/intake-status.json"
AS_OF = "2027-01-01T10:00:00Z"
COMMENT_URL = f"https://github.com/{REPOSITORY}/issues/{ISSUE}#issuecomment-500"
HELD, WAITING = "held — your decision", "waiting for you"

# Runs the page's whole script. argv: the page, {url: body} and the page's path, which selects snapshot mode.
PAGE = r"""
const fs = require('fs')
const [page, files, pathname] = [process.argv[1], JSON.parse(process.argv[2]), process.argv[3]]
const script = fs.readFileSync(page, 'utf8').split('<script>')[1].split('</script>')[0]
const elements = {}
const element = () => ({ addEventListener() {}, replaceChildren() {}, dataset: {} })
globalThis.document = {
  addEventListener() {}, createElement: element, body: element(),
  getElementById: (id) => (elements[id] ||= element()),
}
globalThis.location = { pathname }
globalThis.setInterval = () => {}
globalThis.DOMParser = class {
  parseFromString(text) {
    return { querySelectorAll: () => JSON.parse(text).map((href) => ({ getAttribute: () => href })) }
  }
}
const fetched = []
globalThis.fetch = async (url) => {
  fetched.push(url)
  return { ok: url in files, status: url in files ? 200 : 404, text: async () => files[url] }
}
new Function(script)()
setTimeout(() => console.log(JSON.stringify({
  board: elements.board?.innerHTML ?? '', queue: elements.queue?.innerHTML ?? '',
  hidden: elements.queue?.hidden ?? null, status: elements.status?.innerHTML ?? '', fetched,
})), 50)
"""


def run_page(files, pathname="/dashboard.html"):
    with tempfile.TemporaryDirectory(prefix="factory-page-") as home:
        result = subprocess.run(["node", "-e", PAGE, str(PAGE_FILE), json.dumps(files), pathname],
                                capture_output=True, text=True, timeout=60,
                                env={"HOME": home, "PATH": os.environ["PATH"]})
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def cards(page):
    """job id -> the HTML of its card."""
    found = {}
    for part in page["board"].split("<article")[1:]:
        found[part.split('data-job="')[1].split('"')[0]] = part.split("</article>")[0]
    return found


def page_job(job_id, stage="build", *, marked=True, **fields):
    job = {"id": job_id, "title": f"Title of {job_id}", "stage": stage, "round": 0, "issue": ISSUE,
           "pipeline": "nominated", "started": AS_OF, **fields}
    return {**job, "nomination": {"key": "k", "digest": "d"}} if marked else job


def entry(state, job=None, **fields):
    return {"issue": ISSUE, "comment_url": COMMENT_URL, "requester_id": AUTHOR_ID, "requester_login": LOGIN,
            "state": state, "job": job, "position": None, "reason": None, "since": AS_OF, **fields}


def view(*entries, **fields):
    return {"version": 1, "as_of": AS_OF, "repository": REPOSITORY, "entries": list(entries), **fields}


def page_files(jobs, status=None):
    files = {"jobs/": json.dumps([f"{job['id']}/" for job in jobs])}
    for job in jobs:
        files[f"jobs/{job['id']}/job.json"] = json.dumps(job)
    if status is not None:
        files[STATUS] = status if isinstance(status, str) else json.dumps(status)
    return files


class StatusMixin:
    def status(self):
        return json.loads((self.jobs / "intake-status.json").read_text())

    def entry_of(self, job_id):
        [found] = [item for item in self.status()["entries"] if item["job"] == job_id]
        return found

    def served(self):
        """What the page's server would answer for the checkout's jobs folder."""
        entries = sorted(self.jobs.iterdir())
        files = {"jobs/": json.dumps([path.name + ("/" if path.is_dir() else "") for path in entries])}
        for path in self.jobs.rglob("*"):
            if path.is_file():
                files[f"jobs/{path.relative_to(self.jobs).as_posix()}"] = path.read_text()
        return files


class QueuedStatusTests(StatusMixin, IntakeCase):
    def test_intake_writes_a_queued_entry_with_requester_position_and_since(self):
        self.activate()
        self.comments(self.comment(5001))

        result = self.job("intake", ISSUE)

        self.assertEqual((result.returncode, result.stderr), (0, ""))
        status = self.status()
        self.assertEqual((status["version"], status["repository"]), (1, REPOSITORY))
        self.assertRegex(status["as_of"], runner.STATUS_TIME)
        [found] = status["entries"]
        self.assertRegex(found.pop("since"), runner.STATUS_TIME)
        self.assertEqual(found, {
            "issue": ISSUE, "comment_url": f"https://github.com/{REPOSITORY}/issues/{ISSUE}#issuecomment-5001",
            "requester_id": AUTHOR_ID, "requester_login": LOGIN, "state": "queued", "job": None, "position": 1,
            "reason": None})

    def test_a_write_failure_warns_once_and_the_command_succeeds(self):
        self.activate()
        self.comments(self.comment(5001))
        (self.jobs / "intake-status.json").mkdir(parents=True)

        result = self.job("intake", ISSUE)

        self.assertEqual((result.returncode, result.stdout), (0, "comment 5001: QUEUED\n"), result.stderr)
        self.assertEqual(result.stderr, "factory: warning: the intake status view was not written\n")

    def test_an_unactivated_account_writes_no_status_and_leaves_the_jobs_tree(self):
        folder = self.jobs / "001-label"
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({"id": "001-label", "issue": 3, "stage": "build", "round": 1}))

        def tree():
            return {path.relative_to(self.jobs).as_posix(): path.read_bytes() if path.is_file() else None
                    for path in self.jobs.rglob("*")}

        before = tree()

        self.ok("controller-check")
        self.refused("intake is inactive", "intake", ISSUE)

        self.assertEqual(tree(), before)


class JobStatusTests(StatusMixin, LaunchCase):
    """One admitted nomination job."""

    def set_job(self, **values):
        path = self.jobs / self.job_id / "job.json"
        path.write_text(json.dumps({**self.job_json(self.job_id), **values}))

    def second_nomination(self):
        state = self.gh_state()
        state["issues"]["8"] = {"title": "Add a letter", "body": "Another offline fixture."}
        state["comments"]["8"] = [self.comment(800)]
        self.put_gh(state)
        self.ok("intake", 8)

    def test_a_paused_job_and_a_queued_nomination_are_written_and_shown_on_the_page(self):
        self.second_nomination()
        running = self.entry_of(self.job_id)
        self.assertEqual((running["state"], running["requester_login"], running["comment_url"]),
                         ("running", LOGIN, COMMENT_URL))
        with (self.root / "factory" / "checks.sh").open("a") as handle:
            handle.write("\n# changed\n")

        self.ok("controller-check")  # its sweep pauses the job

        queued, paused = self.status()["entries"]
        self.assertEqual((queued["state"], queued["issue"], queued["position"], queued["job"]),
                         ("queued", 8, 1, None))
        self.assertEqual((paused["state"], paused["job"], paused["reason"], paused["requester_id"]),
                         ("paused", self.job_id, "factory code changed", AUTHOR_ID))
        self.assertRegex(paused["since"], runner.STATUS_TIME)
        if not shutil.which("node"):
            self.skipTest("node runs the page script")
        page = run_page(self.served())
        as_of = self.status()["as_of"]
        for text in (f"as of {as_of}", "position 1", "issue #8", "#issuecomment-800", LOGIN, queued["since"]):
            self.assertIn(text, page["queue"])
        self.assertNotIn("data-job", page["queue"])
        card = cards(page)[self.job_id]
        for text in ("paused · factory code changed", f'href="{COMMENT_URL}"', paused["since"], f"As of: {as_of}"):
            self.assertIn(text, card)
        self.assertNotIn('class="pulse"', card)

    def test_a_held_job_says_merge_decision_or_approver_escalated(self):
        folder = self.jobs / self.job_id
        for decision, reason, shown in (("APPROVE", "merge-decision", "merge decision"),
                                        ("ESCALATE", "escalated", "approver escalated")):
            with self.subTest(reason=reason):
                self.set_job(stage="approve")
                (folder / "decision.md").write_text(decision + "\n")

                self.ok("hold", self.job_id, reason)

                found = self.entry_of(self.job_id)
                self.assertEqual((found["state"], found["reason"], found["since"]),
                                 ("held", shown, self.job_json(self.job_id)["hold"]["at"]))

    def test_needs_human_and_needs_info_are_waiting(self):
        for stage in ("needs-human", "needs-info"):
            with self.subTest(stage=stage):
                self.set_job(stage=stage)
                self.ok("controller-check")
                self.assertEqual(self.entry_of(self.job_id)["state"], "waiting")

    def test_a_finished_job_has_no_entry_and_an_unmarked_or_unreadable_one_is_unknown(self):
        def put(job_id, content):
            (self.jobs / job_id).mkdir()
            (self.jobs / job_id / "job.json").write_text(content)

        put("002-unmarked", json.dumps({"id": "002-unmarked", "issue": 9, "stage": "build",
                                        "pipeline": "nominated"}))
        put("003-done", json.dumps({"id": "003-done", "issue": 10, "stage": "merged", "pipeline": "nominated"}))
        put("004-label", json.dumps({"id": "004-label", "issue": 11, "stage": "build"}))
        put("005-broken", "{")

        self.ok("controller-check")

        found = {item["job"]: item["state"] for item in self.status()["entries"]}
        self.assertEqual(found, {self.job_id: "running", "002-unmarked": "UNKNOWN", "005-broken": "UNKNOWN"})
        (self.state / "authority" / f"a-{self.job_id}.json").write_text("{")

        self.ok("controller-check")

        self.assertEqual(self.entry_of(self.job_id)["state"], "UNKNOWN")

    def test_dispatch_writes_running_before_the_role_runs(self):
        self.to_spec()
        (self.jobs / "intake-status.json").unlink()
        self.on_copilot(role={"kill": True})  # no exit sweep runs, so only the launch can have written it

        self.assertNotEqual(self.dispatch("spec-writer").returncode, 0)

        self.assertEqual(self.entry_of(self.job_id)["state"], "running")

    def test_a_takeover_writes_the_view(self):
        (self.jobs / "intake-status.json").unlink()
        status = dict(line.split(": ", 1) for line in self.ok("controller-status").splitlines() if ": " in line)
        approval = self.operator_approval("controller-takeover", replaces=json.loads(status["replaces"]),
                                          checkout=str(self.root), old_session_stopped=True)

        self.ok("controller-takeover", approval)

        self.assertEqual([item["job"] for item in self.status()["entries"]], [self.job_id])


class WriterTests(unittest.TestCase):
    """`write_intake_status` with a fake store and authority, for the rows that need no command."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="factory-status-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.root, self.jobs, state_root = root, root / "factory" / "jobs", root / "state"
        self.jobs.mkdir(parents=True)
        state_root.mkdir(mode=0o700)
        (state_root / "intake").mkdir(mode=0o700)
        self.states, self.queue = {}, []
        shared = patch("_controller_claim.shared_pause_state", return_value=None)  # a bare folder reads unreadable
        shared.start()
        self.addCleanup(shared.stop)
        self.context = SimpleNamespace(
            store=SimpleNamespace(queued=lambda: self.queue), state_root=state_root, unreadable=set(),
            authority=SimpleNamespace(load=lambda job: self.states[job["id"]]),
            record={"repository": REPOSITORY, "repository_id": REPOSITORY_ID})

    def put(self, job_id, *, reason=None, paused=False, **fields):
        (self.jobs / job_id).mkdir()
        (self.jobs / job_id / "job.json").write_text(json.dumps(page_job(job_id, **fields)))
        self.states[job_id] = {"paused": paused, "pause_reason": reason,
                               "active": {"key": "k", "comment_id": 500, "author_id": AUTHOR_ID}}

    def written(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            runner.write_intake_status(self.root, self.context)
        self.assertEqual(errors.getvalue(), "")
        return json.loads((self.jobs / "intake-status.json").read_text())["entries"]

    def test_each_pause_reason_is_one_of_the_six_labels_or_unknown(self):
        expected = {**runner.PAUSE_LABELS, "transition conflict": "UNKNOWN", "something else": "UNKNOWN"}
        for number, reason in enumerate(expected, 1):
            self.put(f"{number:03}-job", paused=True, reason=reason)
            if reason == "eligibility lost":  # shown only when the note says that it was lost
                write_owner(self.context.state_root / "intake" / f"p-{number:03}-job.json",
                            {"version": 1, "paused_at": 5, "cause": "eligibility lost", "active": "k"})

        found = self.written()

        self.assertEqual([(item["state"], item["reason"]) for item in found],
                         [("paused", label) for label in expected.values()])
        self.assertEqual(len(set(runner.PAUSE_LABELS.values())), 6)

    def test_a_pause_note_gives_since_and_cause_only_for_the_current_pause(self):
        self.put("001-job", paused=True, reason="eligibility lost")
        self.put("002-job", paused=True, reason="eligibility lost")
        for job_id, active in (("001-job", "k"), ("002-job", "earlier")):
            write_owner(self.context.state_root / "intake" / f"p-{job_id}.json",
                        {"version": 1, "paused_at": 0, "cause": "permission uncertain", "active": active})

        current, stale = self.written()

        self.assertEqual((current["reason"], current["since"]),
                         ("GitHub check unavailable or unclear", "1970-01-01T00:00:00Z"))
        self.assertEqual((stale["reason"], stale["since"]), ("UNKNOWN", None))

    def test_a_pause_whose_note_cannot_be_read_has_no_known_cause(self):
        notes = self.context.state_root / "intake"
        contents = ("not a note\n", "[]\n", {"version": 1, "paused_at": 5, "cause": 7, "active": "k"})
        for number, content in enumerate(contents, 1):
            self.put(f"{number:03}-job", paused=True, reason="eligibility lost")
            write_owner(notes / f"p-{number:03}-job.json", content)

        self.assertEqual([(item["state"], item["reason"]) for item in self.written()],
                         [("paused", "UNKNOWN")] * len(contents))

    def test_a_view_that_cannot_be_written_anew_leaves_one_that_reads_as_unknown(self):
        self.put("001-job")
        self.written()
        errors = io.StringIO()
        with patch.object(runner, "_status_entries", side_effect=OSError("injected")), \
                contextlib.redirect_stderr(errors):
            runner.write_intake_status(self.root, self.context)

        self.assertEqual(errors.getvalue(), "factory: warning: the intake status view was not written\n")
        left = (self.jobs / "intake-status.json").read_text()
        self.assertEqual(json.loads(left), {})
        if shutil.which("node"):
            page = run_page({"jobs/": json.dumps([]), STATUS: left})
            self.assertIn("Nomination queue: UNKNOWN", page["queue"])

    def test_what_is_unconfirmed_restricted_or_unexpected_is_unknown(self):
        self.put("001-push", candidate={"publication": "push-started"})
        self.put("002-merge", stage="approve", hold={"reason": "merge-decision"},
                 candidate={"publication": "confirmed", "merge": "started"})
        self.put("003-write", writes=[{"state": "sent"}])
        self.put("004-restricted", abandon_only="nomination unreadable at takeover")
        self.put("005-stage", stage="accepted")
        self.put("006-hold", stage="approve", hold={"reason": "other"})
        self.put("007-malformed", candidate="x")
        self.put("008-unreadable")
        self.context.unreadable.add("008-unreadable")

        self.assertEqual({item["state"] for item in self.written()}, {"UNKNOWN"})

    def test_a_shared_pause_stops_a_running_job_and_is_named_for_a_queued_one(self):
        self.put("001-job")
        self.queue = [{"issue": 8, "comment_id": 800, "key": "q", "recorded_at": 0,
                       "nomination": {"author_id": AUTHOR_ID}}]

        with patch("_controller_claim.shared_pause_state", return_value="active"):
            queued, job = self.written()

        self.assertEqual((queued["state"], queued["reason"], queued["requester_login"]),
                         ("queued", "shared safety pause", None))
        self.assertEqual((job["state"], job["reason"]), ("paused", "shared safety pause"))

    def test_an_unreadable_queue_is_an_unknown_entry(self):
        def unreadable():
            raise OSError("injected")

        self.context.store.queued = unreadable

        [found] = self.written()

        self.assertEqual((found["state"], found["job"]), ("UNKNOWN", None))


@unittest.skipUnless(shutil.which("node"), "node runs the page script")
class PageTests(unittest.TestCase):
    def assert_unknown(self, card):
        self.assertIn(">UNKNOWN</span>", card)
        self.assertNotIn('class="pulse"', card)
        self.assertNotIn('class="card live', card)

    def test_every_state_shows_its_label_and_only_running_pulses(self):
        rows = [("running", "running", None), ("paused", "paused", "shared safety pause"),
                ("held", HELD, "merge decision"), ("waiting", WAITING, None), ("UNKNOWN", "UNKNOWN", None)]
        jobs = [page_job(f"00{number}-job", stage="approve") for number in range(1, 6)]
        status = view(*(entry(state, job["id"], reason=reason) for job, (state, _, reason) in zip(jobs, rows)),
                      entry("queued", position=2, issue=8))

        page = run_page(page_files(jobs, status))

        for job, (state, label, reason) in zip(jobs, rows):
            with self.subTest(state=state):
                card = cards(page)[job["id"]]
                self.assertIn(f">{label}</span>", card)
                self.assertIn(f"<strong>{label}{f' · {reason}' if reason else ''}</strong>", card)
                self.assertEqual('class="pulse"' in card, state == "running")
        self.assertIn("queued · position 2", page["queue"])
        self.assertNotIn("data-job", page["queue"])
        self.assertFalse(page["hidden"])

    def test_each_pause_label_and_a_paused_entry_without_a_reason_are_shown(self):
        reasons = [*dict.fromkeys(runner.PAUSE_LABELS.values()), "UNKNOWN", None]
        jobs = [page_job(f"00{number}-job") for number in range(1, len(reasons) + 1)]
        page = run_page(page_files(jobs, view(*(entry("paused", job["id"], reason=reason)
                                                for job, reason in zip(jobs, reasons)))))

        for job, reason in zip(jobs, reasons):
            with self.subTest(reason=reason):
                self.assertIn(f"paused · {(reason or 'UNKNOWN').replace(chr(39), '&#39;')}</strong>",
                              cards(page)[job["id"]])

    def test_a_job_without_an_entry_and_a_missing_or_malformed_file_show_unknown(self):
        jobs = [page_job("001-job"), page_job("002-label", marked=False, pipeline="label")]
        good = entry("running", "001-job")
        broken = ["{", "null", view(good, version=2), view(good, as_of="now"), view(good, entries={}),
                  view({**good, "state": "busy"}), view({**good, "state": ["running"]}),
                  view({**good, "issue": "7"}), view({k: v for k, v in good.items() if k != "reason"}),
                  view(good, good)]
        for status in (None, view(), *broken):
            with self.subTest(status=status):
                page = run_page(page_files(jobs, status))
                self.assert_unknown(cards(page)["001-job"])
                self.assertIn('class="pulse"', cards(page)["002-label"])
        self.assertIn("Nomination queue: UNKNOWN", run_page(page_files(jobs, "{"))["queue"])

    def test_an_unmarked_nominated_job_is_unknown_once_there_is_a_view(self):
        jobs = [page_job("001-old", marked=False), page_job("002-done", "merged"),
                page_job("003-label", marked=False, pipeline=None)]
        page = run_page(page_files(jobs, view()))

        self.assert_unknown(cards(page)["001-old"])
        before = cards(run_page(page_files(jobs)))
        for job_id in ("002-done", "003-label"):
            self.assertEqual(cards(page)[job_id], before[job_id])

    def test_without_the_file_an_account_the_intake_admitted_for_shows_unavailable(self):
        admitted = page_job("001-job", "merged", request={"comment_id": 500})
        jobs = [admitted, page_job("002-old", marked=False)]

        page = run_page(page_files(jobs))

        self.assertIn("Nomination queue: UNKNOWN", page["queue"])
        self.assertIn("jobs/intake-status.json is missing", page["queue"])
        self.assertFalse(page["hidden"])
        self.assert_unknown(cards(page)["002-old"])

    def test_without_the_file_an_activated_account_with_no_admitted_job_still_shows_unavailable(self):
        files = page_files([page_job("002-old", marked=False)])
        files["jobs/.intake-active.json"] = '{"version": 1}\n'

        page = run_page(files)

        self.assertIn("Nomination queue: UNKNOWN", page["queue"])
        self.assertIn("jobs/intake-status.json is missing", page["queue"])
        self.assertFalse(page["hidden"])
        self.assert_unknown(cards(page)["002-old"])

    def test_an_unreadable_job_record_is_unknown_whatever_the_older_view_says(self):
        rows = [("running", None), ("paused", "shared safety pause"), ("held", "merge decision"), ("waiting", None)]
        jobs = [page_job(f"00{number}-job") for number in range(1, 5)]
        files = page_files(jobs, view(*(entry(state, job["id"], reason=reason)
                                        for job, (state, reason) in zip(jobs, rows))))
        for job in jobs:
            files[f"jobs/{job['id']}/job.json"] = "{"

        page = run_page(files)

        for job, (state, _) in zip(jobs, rows):
            with self.subTest(state=state):
                card = cards(page)[job["id"]]
                self.assert_unknown(card)
                self.assertIn("<strong>UNKNOWN</strong>", card)

    def test_without_the_file_the_page_has_no_queue_and_keeps_its_pulse(self):
        page = run_page(page_files([page_job("001-old", marked=False)]))

        self.assertEqual((page["queue"], page["hidden"]), ("", True))
        self.assertIn('class="pulse"', cards(page)["001-old"])
        self.assertNotIn('class="intake"', page["board"])

    def test_a_running_entry_never_overrides_what_the_job_record_says(self):
        jobs = [page_job("001-human", "needs-human"), page_job("002-held", "approve", hold={"reason": "escalated"}),
                page_job("003-push", candidate={"publication": "push-started"}),
                page_job("004-other", "cancel-requested-elsewhere")]
        jobs[3]["stage"] = "unconfirmed"
        page = run_page(page_files(jobs, view(*(entry("running", job["id"]) for job in jobs))))

        found = cards(page)
        for job_id, label in (("001-human", WAITING), ("002-held", HELD), ("003-push", "UNKNOWN"),
                              ("004-other", "UNKNOWN")):
            with self.subTest(job=job_id):
                self.assertIn(f">{label}</span>", found[job_id])
                self.assertNotIn('class="pulse"', found[job_id])
        self.assertIn("outcome unconfirmed", found["003-push"])

    def test_hostile_login_and_url_text_is_escaped_and_unlinked(self):
        hostile = '"><img src=x onerror=alert(1)>'
        url = "javascript:alert('x')"
        status = view(entry("queued", position=1, requester_login=hostile, comment_url=url),
                      entry("paused", "001-job", requester_login=hostile, reason=hostile,
                            comment_url=COMMENT_URL + hostile))
        page = run_page(page_files([page_job("001-job")], status))

        for part in (page["queue"], cards(page)["001-job"]):
            self.assertNotIn("<img", part)
            self.assertNotIn("<a href", part)
            self.assertIn("&lt;img", part)
        self.assertIn("Comment: javascript:alert(&#39;x&#39;)", page["queue"])

    def test_an_unreadable_job_record_the_view_names_keeps_the_other_cards(self):
        jobs = [page_job("001-job"), page_job("002-job")]
        files = page_files(jobs, view(entry("UNKNOWN", "001-job"), entry("running", "002-job")))
        files["jobs/001-job/job.json"] = "{"

        page = run_page(files)

        self.assert_unknown(cards(page)["001-job"])
        self.assertIn('class="pulse"', cards(page)["002-job"])

    def test_snapshot_mode_fetches_no_view_and_keeps_the_nominator_card(self):
        run = "a" * 32
        job = page_job("001-job", nominator={
            "admission_record": "matched", "actor_login": LOGIN, "actor_id": AUTHOR_ID, "comment_id": 500,
            "comment_url": COMMENT_URL})
        files = {"validation.json": json.dumps({"run_id": run, "checkpoint": "first", "jobs": ["001-job"]}),
                 "jobs/001-job/job.json": json.dumps(job), "report.md": "report",
                 STATUS: json.dumps(view(entry("paused", "001-job")))}

        page = run_page(files, f"/validation/{run}/{'b' * 32}/dashboard.html")

        self.assertNotIn(STATUS, page["fetched"])
        self.assertEqual(page["queue"], "")
        card = cards(page)["001-job"]
        self.assertIn('class="pulse"', card)
        self.assertIn(f"Nominator: {LOGIN} (id {AUTHOR_ID})", card)
        self.assertNotIn('class="intake"', card)

    def test_the_comment_pattern_is_the_one_nominator_uses(self):
        pattern = r"/^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/issues\/[1-9]\d*#issuecomment-[1-9]\d*$/"
        self.assertEqual(PAGE_FILE.read_text().count(pattern), 2)


if __name__ == "__main__":
    unittest.main()
