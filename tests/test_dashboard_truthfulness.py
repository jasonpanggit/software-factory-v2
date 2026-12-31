"""The dashboard must not show things that are not true: a failed load, Enter on a link, a missing
duration and a gate report for another commit. Node runs the page's own script with stubs."""

import shutil
import subprocess
import unittest
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "factory" / "dashboard.html"

# A fake page and file server. `site` is {url: body}; `failures` is {url: HTTP status}.
STUBS = r"""
const assert = require('assert')
const elements = {}
const element = () => ({ innerHTML: '', textContent: '', className: '', dataset: {}, parentElement: { scrollTop: 0 } })
const listeners = {}
globalThis.document = {
  getElementById: (id) => (elements[id] ||= element()),
  addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn) },
  body: { classList: { add() {}, remove() {} } },
}
globalThis.DOMParser = class {
  parseFromString(html) {
    const anchorsFound = [...html.matchAll(/<a\s+href="([^"]+)"/g)]
      .map(([, href]) => ({ getAttribute: (name) => name === 'href' ? href : null }))
    return { querySelectorAll: () => anchorsFound }
  }
}
const site = {}
const failures = {}
const server = { dead: false }
const requests = []
globalThis.fetch = async (url) => {
  requests.push(url)
  if (server.dead) throw new TypeError('fetch failed')
  const status = url in failures ? failures[url] : url in site ? 200 : 404
  return { ok: status === 200, status, text: async () => status === 200 ? site[url] : 'error page' }
}
let clock = '10:00:00'
Date.prototype.toLocaleTimeString = () => clock

const ID = '001-first'
const STARTED = '2026-01-01T00:00:00Z'
const ENDED = '2026-01-01T01:05:00Z'
const record = (extra = {}) =>
  ({ id: ID, title: 'First job', stage: 'build', started: STARTED, ended: ENDED, ...extra })
const anchors = (names) => names.map((n) => `<a href="${n}">${n}</a>`).join('')
function serve(...all) {
  site['jobs/'] = anchors(all.map((r) => `${r.id}/`))
  for (const r of all) site[`jobs/${r.id}/job.json`] = JSON.stringify(r)
}
// The drawer files of one job, with the directory indexes that list them.
function put(id, files) {
  const dirs = { '': [] }
  for (const [path, text] of Object.entries(files)) {
    const [name, dir] = path.split('/').reverse()
    const key = dir ? `${dir}/` : ''
    if (!dirs[key]) { dirs[key] = []; dirs[''].push(key) }
    dirs[key].push(name)
    site[`jobs/${id}/${path}`] = text
  }
  for (const [dir, names] of Object.entries(dirs)) site[`jobs/${id}/${dir}`] = anchors(names)
}
const board = () => elements.board?.innerHTML || ''
const doc = () => elements['d-doc']?.innerHTML || ''
const statusText = () => elements.status.innerHTML + elements.status.textContent
function dot(path) {
  const found = elements['d-files'].innerHTML.match(new RegExp(`data-file="${path}">\\s*<span class="v ([^"]*)">`))
  assert(found, `no dot for ${path}`)
  return found[1]
}
// An event target; each key of `inside` is a selector that matches the target or an ancestor.
const target = (inside) => ({ closest: (selector) => inside[selector] || null })
const click = (inside) => Promise.resolve(listeners.click[0]({ target: target(inside) })).catch(() => {})
function press(key, inside) {
  let prevented = false
  listeners.keydown[0]({ key, target: target(inside), preventDefault: () => { prevented = true } })
  return prevented
}
"""


@unittest.skipUnless(shutil.which("node"), "node runs the page script")
class PageTestCase(unittest.TestCase):
    def run_page(self, driver):
        script = PAGE.read_text().split("<script>", 1)[1].split("const snapshotPath", 1)[0]
        js = (STUBS + script + "\n;(async () => {\n" + driver + "\nconsole.log('driver finished')\n"
              "})().catch((err) => { console.error(err.stack || err); process.exitCode = 1 })\n")
        result = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "driver finished\n", result.stderr)


class FailedLoadTests(PageTestCase):
    def stale_after(self, break_the_server):
        self.run_page("""
serve(record())
await poll()
assert.strictEqual(elements.status.className, 'status')
const before = board()
assert(before.includes('data-job="001-first"'))
clock = '11:11:11'
""" + break_the_server + """
await poll()
assert.strictEqual(board(), before, 'the last rendered board must stay')
assert.strictEqual(elements.status.className, 'status error')
assert(statusText().includes('stale data'), statusText())
assert(statusText().includes('10:00:00'), statusText())
assert(!statusText().includes('11:11:11'), statusText())
""")

    def test_a_server_error_keeps_the_board_and_marks_it_stale(self):
        self.stale_after("failures['jobs/'] = 500")

    def test_a_dead_server_keeps_the_board_and_marks_it_stale(self):
        self.stale_after("server.dead = true")

    def test_a_404_after_jobs_were_loaded_keeps_the_board_and_marks_it_stale(self):
        self.stale_after("failures['jobs/'] = 404")

    def test_a_failed_first_load_renders_no_board(self):
        self.run_page("""
failures['jobs/'] = 500
await poll()
assert.strictEqual(elements.status.className, 'status error')
assert(statusText().includes('no data loaded'), statusText())
assert.strictEqual(board(), '', 'no board may be rendered')
assert(!(elements.totals?.textContent || '').includes('holding slots'))
""")

    def test_a_first_404_is_an_empty_board_that_says_jobs_was_not_found(self):
        self.run_page("""
await poll()
assert(board().includes('class="empty"'))
assert(!board().includes('data-job='))
assert.strictEqual(elements.status.className, 'status')
assert(statusText().includes('jobs/ not found'), statusText())
""")

    def test_the_status_recovers_after_the_next_good_load(self):
        self.run_page("""
serve(record())
await poll()
failures['jobs/'] = 500
await poll()
assert.strictEqual(elements.status.className, 'status error')
delete failures['jobs/']
await poll()
assert.strictEqual(elements.status.className, 'status')
""")

    def test_a_404_after_jobs_then_an_empty_listing_is_stale(self):
        self.run_page("""
serve(record())
await poll()
site['jobs/'] = ''
await poll()
assert.strictEqual(elements.status.className, 'status')
failures['jobs/'] = 404
await poll()
assert.strictEqual(elements.status.className, 'status error')
assert(statusText().includes('stale data'), statusText())
""")

    def test_a_failed_drawer_refresh_on_poll_removes_the_earlier_content(self):
        self.run_page("""
serve(record())
put(ID, {'issue.md': 'Earlier issue text'})
await poll()
await click({'[data-job]': {dataset: {job: ID}}})
assert(doc().includes('Earlier issue text'))
failures[`jobs/${ID}/`] = 500
await poll()
assert(!doc().includes('Earlier issue text'), doc())
assert(doc().includes('Could not refresh this job'), doc())
assert.strictEqual(elements['d-files'].innerHTML, '')
delete failures[`jobs/${ID}/`]
await poll()
assert(doc().includes('Earlier issue text'), doc())
""")

    def test_a_failed_file_click_removes_the_earlier_content(self):
        self.run_page("""
serve(record())
put(ID, {'issue.md': 'Earlier issue text', 'spec.md': 'Spec text'})
await poll()
await click({'[data-job]': {dataset: {job: ID}}})
assert(doc().includes('Earlier issue text'))
failures[`jobs/${ID}/spec.md`] = 500
await click({'[data-file]': {dataset: {file: 'spec.md'}}})
assert(!doc().includes('Earlier issue text'), doc())
assert(doc().includes('Could not refresh this job'), doc())
""")

    def test_a_failed_card_open_removes_the_other_jobs_content(self):
        self.run_page("""
serve(record(), record({id: '002-second'}))
put(ID, {'issue.md': 'Earlier issue text'})
await poll()
await click({'[data-job]': {dataset: {job: ID}}})
assert(doc().includes('Earlier issue text'))
failures['jobs/002-second/'] = 500
await click({'[data-job]': {dataset: {job: '002-second'}}})
assert(!doc().includes('Earlier issue text'), doc())
assert(doc().includes('Could not refresh this job'), doc())
""")

    def test_guard_a_pending_round_does_not_request_checks_md(self):
        self.run_page("""
serve(record({pipeline: 'nominated', stage: 'gate', round: 1, agents: {reviewers: {}},
              candidate: {head: 'abc', publication: 'confirmed'}}))
put(ID, {'issue.md': 'Issue text'})
await poll()
requests.length = 0
await click({'[data-job]': {dataset: {job: ID}}})
assert(doc().includes('Issue text'), doc())
assert(!requests.includes(`jobs/${ID}/round-1/checks.md`), requests.join(' '))
""")


class KeyboardTests(PageTestCase):
    def key_on_a_link(self, key):
        self.run_page(f"""
jobs = [record()]
const prevented = press('{key}', {{'a': {{}}, '[data-job]': {{dataset: {{job: ID}}}}}})
assert.strictEqual(prevented, false, 'the browser must keep its own link behaviour')
assert.strictEqual(openJobId, null)
""")

    def test_enter_on_a_link_in_a_card_is_left_to_the_browser(self):
        self.key_on_a_link("Enter")

    def test_space_on_a_link_in_a_card_is_left_to_the_browser(self):
        self.key_on_a_link(" ")

    def test_guard_enter_on_a_card_opens_the_drawer(self):
        self.run_page("""
jobs = [record()]
put(ID, {'issue.md': 'Issue text'})
const prevented = press('Enter', {'[data-job]': {dataset: {job: ID}}})
assert.strictEqual(prevented, true)
assert.strictEqual(openJobId, ID)
""")


# The record loadJobs builds for an unconfirmed intake, then unusable `started` and `ended` values.
NO_DURATION = r"""
const unconfirmed = {id: ID, issue: 7, title: 'Intake publication unconfirmed', stage: 'unconfirmed'}
const records = [unconfirmed, {...unconfirmed, started: null}, {...unconfirmed, started: 'soon'},
                 {...unconfirmed, started: STARTED, ended: 'later'}]
"""


class DurationTests(PageTestCase):
    def test_a_card_without_a_valid_start_says_duration_unavailable(self):
        self.run_page(NO_DURATION + """
for (const job of records) {
  const html = card(job, [])
  assert(html.includes('duration unavailable'), JSON.stringify(job) + html)
  assert(!html.includes('NaN'), html)
}
""")

    def test_the_drawer_header_without_a_valid_start_says_duration_unavailable(self):
        self.run_page(NO_DURATION + """
put(ID, {})
for (const job of records) {
  jobs = [job]
  openJobId = ID
  await refreshDrawer()
  const header = elements['d-num'].textContent
  assert(header.includes('duration unavailable'), JSON.stringify(job) + header)
  assert(!header.includes('NaN'), header)
}
""")

    def test_guard_a_valid_start_still_shows_the_duration(self):
        self.run_page("""
assert(card(record(), []).includes('<span>1h05m</span>'))
""")


# A nominated job on round 1 whose candidate head is "abc", with its drawer open on `file`.
NOMINATED = r"""
const nominated = (extra = {}) => record({pipeline: 'nominated', stage: 'needs-human', round: 1, issue: 7,
  agents: {reviewers: {}}, candidate: {head: 'abc', publication: 'confirmed'}, ...extra})
const CHECKS = 'round-1/checks.md'
const report = (gate, commit) => `GATE: ${gate}\n${commit ? `COMMIT: ${commit}\n` : ''}\n`
async function refresh() {
  await render()
  await refreshDrawer()
}
async function show(job, text, file = CHECKS) {
  put(ID, {'issue.md': 'Issue text', [CHECKS]: text})
  jobs = [job]
  openJobId = ID
  openPath = file
  openText = undefined
  await refresh()
}
function assertGreen() {
  assert(doc().includes('<div class="verdict good">GATE: PASS</div>'), doc())
  assert.strictEqual(dot(CHECKS), 'good')
}
"""


class GateReportTests(PageTestCase):
    def mismatched(self, gate, commit, mismatch):
        self.run_page(NOMINATED + f"""
await show(nominated(), report('{gate}', {commit!r}))
assert(board().includes('Check: {mismatch}'), board())
assert(!doc().includes('verdict good'), doc())
assert(!doc().includes('>GATE: {gate}<'), doc())
assert(doc().includes('<div class="verdict stop">GATE: {mismatch} (report says {gate})</div>'), doc())
assert.strictEqual(dot(CHECKS), 'stop')
""")

    def test_a_pass_for_another_commit_is_shown_as_stale(self):
        self.mismatched("PASS", "other", "stale")

    def test_a_pass_without_a_commit_is_shown_as_unverified(self):
        self.mismatched("PASS", "", "unverified")

    def test_a_fail_for_another_commit_is_shown_as_stale(self):
        self.mismatched("FAIL", "other", "stale")

    def test_the_dot_is_not_green_while_another_file_is_open(self):
        self.run_page(NOMINATED + """
await show(nominated(), report('PASS', 'other'), 'issue.md')
assert(board().includes('Check: stale'), board())
assert(doc().includes('Issue text'), doc())
assert.strictEqual(dot(CHECKS), 'stop')
""")

    def test_a_new_candidate_head_updates_an_unchanged_report(self):
        self.run_page(NOMINATED + """
await show(nominated(), report('PASS', 'abc'))
assertGreen()
jobs[0].candidate.head = 'def'
await refresh()
assert(board().includes('Check: stale'), board())
assert(!doc().includes('verdict good'), doc())
assert(doc().includes('stale'), doc())
assert.strictEqual(dot(CHECKS), 'stop')
""")

    def test_the_dot_follows_a_rewritten_report_while_another_file_is_open(self):
        self.run_page(NOMINATED + """
await show(nominated(), report('PASS', 'abc'), 'issue.md')
assert.strictEqual(dot(CHECKS), 'good')
site[`jobs/${ID}/${CHECKS}`] = report('FAIL', 'abc')
await refresh()
assert(board().includes('Check: FAIL'), board())
assert.strictEqual(dot(CHECKS), 'stop')
""")

    def test_guard_a_report_for_the_candidate_head_stays_green(self):
        self.run_page(NOMINATED + """
await show(nominated(), report('PASS', 'abc'))
assert(board().includes('Check: PASS'), board())
assertGreen()
""")

    def test_guard_an_earlier_round_stays_green(self):
        self.run_page(NOMINATED + """
await show(nominated({round: 2}), report('PASS', 'other'))
assertGreen()
""")

    def test_guard_a_job_that_is_not_nominated_stays_green(self):
        self.run_page(NOMINATED + """
await show(nominated({pipeline: 'single-issue'}), report('PASS', 'other'))
assertGreen()
""")


if __name__ == "__main__":
    unittest.main()
