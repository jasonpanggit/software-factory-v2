"""Bounded loopback presentation and actual-browser nominated dashboard proof."""

import base64
import hashlib
import json
import os
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from _validation_report import (HEAD, JOB_ID, MAX_REPORT_BYTES, MAX_SCREENSHOT_BYTES,
                                PARKED, REPO, checkpoints_for, matches, positive, render_report, scenarios_for)
from _validation_state import (DIR_FLAGS, HOOK_MODES, RUN_ID, ValidationError, open_directory, read_regular,
                               ORDINARY, require)

DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard.html"
MAX_SOURCE = 1024 * 1024
MAX_MESSAGE = 3 * 1024 * 1024
STAGES = ("intake", "accepted", "needs-info", "spec", "build", "gate", "review", "approve",
          "merging", "needs-human", "merged", "rejected", "cancelled", "abandoned")
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})")
BLOCKER_TEXT = (PARKED,)
LOCAL_RISK_NOTICE = ("Local-risk: Hooks may access credentials, act outside candidate paths, "
                     "and influence the reviewer. Effects are not contained.")


def dashboard_asset():
    with open_directory(DASHBOARD.parent) as fd:
        return read_regular(fd, DASHBOARD.name, MAX_SOURCE)


def _nominator(run, block, intake):
    """What the view may say about a bound nomination, and the provenance it may keep.

    "matched" means only that the job record captured in this snapshot equals the block stored in run
    state at init: the view reads no grant file and no GitHub."""
    from _nominated_grant import LOGIN, nomination_provenance  # nomination path only

    view = {"pause_protection": "unavailable"}
    provenance = (intake.get("provenance")
                  if isinstance(intake, dict) and intake.get("source") == "maintainer" else None)
    try:
        bound = nomination_provenance(block)
    except (KeyError, TypeError):
        return {**view, "admission_record": "differs"}, None
    if not (all(positive(bound[key]) for key in
                ("repository_id", "issue", "comment_id", "author_id", "created_at"))
            and matches(LOGIN, bound["author_login"]) and matches(REPO, run.get("repository"))
            and isinstance(provenance, dict)
            and json.dumps(provenance, sort_keys=True) == json.dumps(bound, sort_keys=True)):
        return {**view, "admission_record": "differs"}, None
    url = (f"https://github.com/{run['repository']}/issues/{bound['issue']}"
           f"#issuecomment-{bound['comment_id']}")
    return {**view, "admission_record": "matched", "actor_id": bound["author_id"],
            "actor_login": bound["author_login"], "comment_id": bound["comment_id"],
            "comment_url": url}, bound


def _safe_job(source, run, job_id):
    if not isinstance(source, dict) or (source.get("id"), source.get("pipeline")) != (
            job_id, "nominated"):
        return None
    fields = {"id": job_id, "pipeline": "nominated", "title": "Nominated validation job",
              "agents": {"reviewers": {"code": True}}, "round": 0}
    for key, allowed in (("stage", STAGES), ("remote_gate", ("PASS", "FAIL")),
                         ("blocker", BLOCKER_TEXT), ("merge", ("confirmed", "not attempted"))):
        if source.get(key) in allowed:
            fields[key] = source[key]
    for key in ("started", "ended", "updated"):
        if matches(TIMESTAMP, source.get(key)):
            fields[key] = source[key]
    if type(source.get("round")) is int and 0 < source["round"] <= 1000:
        fields["round"] = source["round"]
    intake, admission = source.get("intake"), source.get("admission")
    if isinstance(intake, dict) and intake.get("source") == "maintainer":
        fields["intake"] = {"source": "maintainer"}
        effect = admission.get("effect") if isinstance(admission, dict) else None
        if effect in ("not-started", "started", "cancelled"):
            fields["admission"] = {"effect": effect}
    block = (run.get("grant") or {}).get("nomination")
    if block is not None:
        fields["nominator"], provenance = _nominator(run, block, intake)
        if provenance is not None:
            fields["intake"]["provenance"] = provenance
    for key, route in (("issue", "issues"), ("pr", "pull")):
        if positive(source.get(key)):
            fields[key] = source[key]
            url = f"https://github.com/{run['repository']}/{route}/{fields[key]}"
            if matches(REPO, run.get("repository")) and source.get(f"{key}_url") == url:
                fields[f"{key}_url"] = url
    candidate = source.get("candidate")
    if isinstance(candidate, dict):
        fields["candidate"] = {}
        if matches(HEAD, candidate.get("head")):
            fields["candidate"]["head"] = candidate["head"]
        # In-progress values are kept: dropping one hides an interrupted push or merge.
        for key, allowed in (("publication", ("not-started", "push-started", "pr-started", "confirmed")),
                             ("merge", ("ready-started", "started", "confirmed", "not attempted"))):
            if candidate.get(key) in allowed:
                fields["candidate"][key] = candidate[key]
    reviews = source.get("reviews")
    if isinstance(reviews, dict) and reviews.get("code") in ("PASS", "CHANGES", "FAIL"):
        fields["reviews"] = {"code": reviews["code"]}
    usage = source.get("usage")
    if (isinstance(usage, dict) and usage.get("status") in ("complete", "partial")
            and type(usage.get("nano_credits")) is int and 0 <= usage["nano_credits"] < 2**53):
        fields["usage"] = {key: usage[key] for key in ("status", "nano_credits")}
    return fields


def _safe_header(text, name):
    if not isinstance(text, str):
        return None
    lines = text.splitlines()
    kind = "GATE" if name == "checks.md" else "VERDICT"
    if not lines or lines[0].strip() not in tuple(f"{kind}: {v}" for v in ("PASS", "CHANGES", "FAIL")):
        return None
    data = [lines[0].strip()]
    for line in lines[1:]:
        if not line.strip():
            break
        key, _, value = line.partition(":")
        if key.strip().upper() == "COMMIT" and matches(HEAD, value.strip()):
            data.append(f"COMMIT: {value.strip()}")
    return "\n".join(data) + "\n" if len(data) <= 2 else None


def _capture_job(jobs_fd, run, job_id):
    folder = os.open(job_id, DIR_FLAGS, dir_fd=jobs_fd)
    try:
        job = _safe_job(json.loads(read_regular(folder, "job.json", MAX_SOURCE)), run, job_id)
        if job is None:
            return None
        result = {"job": job, "checks.md": None, "review-code.md": None}
        if job["round"]:
            try:
                round_fd = os.open(f"round-{job['round']}", DIR_FLAGS, dir_fd=folder)
            except FileNotFoundError:
                return result
            try:
                for name in ("checks.md", "review-code.md"):
                    try:
                        text = read_regular(round_fd, name, MAX_SOURCE).decode()
                    except FileNotFoundError:
                        continue
                    result[name] = _safe_header(text, name)
            finally:
                os.close(round_fd)
        return result
    finally:
        os.close(folder)


def capture_ui_snapshot(root, run, checkpoint):
    """Freeze redacted UI inputs read independently of verified scenario facts."""
    names = scenarios_for(run)
    if checkpoint != "final":
        names = names[:1]
    ids = [run["scenarios"][name].get("job") for name in names]
    require(all(matches(JOB_ID, item) for item in ids) and len(set(ids)) == len(ids),
            "snapshot job identity unavailable")
    snapshot = {"job_ids": ids, "jobs": {}}
    with open_directory(Path(root) / "factory" / "jobs") as fd:
        for job_id in ids:
            try:
                item = _capture_job(fd, run, job_id)
            except FileNotFoundError:
                continue
            if item is not None:
                snapshot["jobs"][job_id] = item
    return snapshot


def _route_bytes(run, record):
    require(run["version"] in (2, 3) and matches(RUN_ID, run["id"]),
            "invalid dashboard run identity")
    html = dashboard_asset()
    scripts = re.findall(br"<script>(.*?)</script>", html, flags=re.DOTALL)
    require(len(scripts) == 1, "trusted dashboard script is unavailable")
    digest = hashlib.sha256(html).hexdigest()
    if record is not None:
        require(record.get("dashboard_digest") == digest, "dashboard snapshot asset changed")
        snapshot = record["ui_snapshot"]
        checkpoint = record["checkpoint"]
        require(checkpoint in checkpoints_for(run), "invalid dashboard checkpoint")
    elif (run.get("mode") == ORDINARY and (run.get("grant") or {}).get("nomination")
          and run["scenarios"][ORDINARY].get("job")):
        # A nominated job is shown before any checkpoint, from a capture of its record now.
        snapshot, checkpoint = capture_ui_snapshot(run["checkout"], run, "none"), "none"
    else:
        snapshot, checkpoint = {"job_ids": [], "jobs": {}}, "none"
    ids = snapshot["job_ids"]
    require(isinstance(ids, list) and len(ids) <= 2 and all(matches(JOB_ID, i) for i in ids)
            and len(set(ids)) == len(ids), "invalid dashboard snapshot")
    if run.get("mode") == ORDINARY and (run.get("grant") or {}).get("hook_mode") in HOOK_MODES:
        anchor = b'<div id="validation-summary" hidden></div>'
        require(html.count(anchor) == 1, "local-risk dashboard notice is unavailable")
        notice = f'<p id="validation-local-risk">{LOCAL_RISK_NOTICE}</p>'.encode("ascii")
        html = html.replace(anchor, anchor + b"\n" + notice)
    if run.get("mode") == ORDINARY and checkpoint == "final":
        row = run["scenarios"][ORDINARY]
        issue_state = (row.get("evidence") or {}).get("issue_state")
        anchor = b'<div id="validation-summary" hidden></div>'
        require(ids == [row.get("job")] and issue_state in ("OPEN", "CLOSED")
                and positive(run.get("issue")) and html.count(anchor) == 1,
                "ordinary dashboard issue outcome is unavailable")
        issue = (f'<p id="validation-issue" data-job="{ids[0]}">'
                 f'Issue #{run["issue"]}: {issue_state}</p>').encode("ascii")
        html = html.replace(anchor, anchor + b"\n" + issue)
    index = {"run_id": run["id"], "checkpoint": checkpoint, "jobs": ids}
    report = render_report(run).encode()
    require(len(report) <= MAX_REPORT_BYTES, "validation report is too large")
    routes = {"dashboard.html": ("text/html", html),
              "validation.json": ("application/json", json.dumps(index).encode()),
              "report.md": ("text/plain", report)}
    for job_id in ids:
        item = snapshot["jobs"].get(job_id)
        if not isinstance(item, dict):
            continue
        job = _safe_job(item.get("job"), run, job_id)
        if job is None:
            continue
        prefix = f"jobs/{job_id}/"
        routes[prefix + "job.json"] = ("application/json", json.dumps(job).encode())
        for name in ("checks.md", "review-code.md"):
            header = _safe_header(item.get(name), name)
            if job["round"] and header is not None:
                routes[f"{prefix}round-{job['round']}/{name}"] = ("text/plain", header.encode())
    script_hash = base64.b64encode(hashlib.sha256(scripts[0]).digest()).decode("ascii")
    csp = ("default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; "
           f"script-src 'sha256-{script_hash}'; frame-ancestors 'none'; "
           "base-uri 'none'; form-action 'none'")
    return routes, csp


@contextmanager
def serve_snapshot(run, checkpoint):
    """Serve exact, immutable responses on a temporary loopback listener."""
    content, csp = _route_bytes(run, checkpoint)
    prefix = f"/validation/{run['id']}/{uuid.uuid4().hex}/"
    routes = {prefix + path: response for path, response in content.items()}

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(1.0)
            super().setup()

        def log_message(self, *_):
            return

        def send_error(self, code, *_):
            self.send_response_only(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def respond(self, body):
            origin = self.headers.get_all("Origin", [])
            host = self.headers.get_all("Host", [])
            request = self.requestline.split()
            if (host != [authority] or origin not in ([], [f"http://{authority}"])
                    or len(request) != 3 or request[1] != self.path or self.path not in routes):
                self.send_error(404)
                return
            kind, data = routes[self.path]
            self.send_response_only(200)
            for name, value in (
                    ("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(data))),
                    ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                    ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy", csp),
                    ("Cross-Origin-Resource-Policy", "same-origin")):
                self.send_header(name, value)
            self.end_headers()
            if body:
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, TimeoutError):
                    return

        def do_GET(self):
            self.respond(True)

        def do_HEAD(self):
            self.respond(False)

    class Server(ThreadingHTTPServer):
        def handle_error(self, *_):
            # No request or private path is logged by the temporary view.
            return

    with Server(("127.0.0.1", 0), Handler) as server:
        authority = f"127.0.0.1:{server.server_port}"
        origin = f"http://{authority}"
        allowed = frozenset(origin + path for path in routes)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05},
                                  daemon=True)
        thread.start()
        try:
            yield origin + prefix + "dashboard.html", allowed
        finally:
            server.shutdown()
            thread.join()


def find_browser():
    locations = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 *(shutil.which(name) for name in ("google-chrome", "chromium", "chromium-browser"))]
    for path in locations:
        if not path:
            continue
        try:
            resolved = Path(path).resolve(strict=True)
            for item in (resolved, *resolved.parents):
                metadata = item.stat()
                if metadata.st_uid not in (0, os.getuid()) or metadata.st_mode & 0o002:
                    break
            else:
                if stat.S_ISREG(resolved.stat().st_mode) and os.access(resolved, os.X_OK):
                    return str(resolved)
        except OSError:
            continue
    return None


_EXEC_CHROME = """
import fcntl, os, sys
descriptors = [int(value) for value in sys.argv[1:3]]
copies = [fcntl.fcntl(fd, fcntl.F_DUPFD, 10) for fd in descriptors]
for source, target in zip(copies, (3, 4)):
    os.dup2(source, target)
for fd in set(descriptors + copies) - {3, 4}:
    os.close(fd)
os.execve(sys.argv[3], sys.argv[3:], os.environ)
"""


@contextmanager
def _chromium(browser, origin):
    with tempfile.TemporaryDirectory(prefix="validation-browser-") as profile:
        read_cmd, write_cmd = os.pipe()
        read_reply, write_reply = os.pipe()
        proc = None
        try:
            flags = ("--headless", "--use-mock-keychain", "--remote-debugging-pipe", f"--user-data-dir={profile}/profile",
                     "--no-first-run", "--disable-extensions", "--disable-background-networking",
                     "--disable-component-update", "--disable-sync",
                     "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                     f"--proxy-server={origin}", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                     "--no-default-browser-check", "--window-size=1280,900", "about:blank")
            proc = subprocess.Popen(
                [sys.executable, "-I", "-c", _EXEC_CHROME, str(read_cmd), str(write_reply),
                 browser, *flags], cwd=profile,
                env={"HOME": profile, "TMPDIR": profile, "PATH": os.defpath, "LANG": "C"},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                pass_fds=(read_cmd, write_reply), start_new_session=True)
            for fd in (read_cmd, write_reply):
                os.close(fd)
            read_cmd = write_reply = None
            for fd in (read_reply, write_cmd):
                os.set_blocking(fd, False)
            yield write_cmd, read_reply
        finally:
            for fd in (read_cmd, write_cmd, read_reply, write_reply):
                if fd is not None:
                    os.close(fd)
            if proc is not None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(timeout=2)


class _BrowserUnavailable(Exception):
    pass


class _DevTools:
    def __init__(self, output, source, allowed):
        self.output, self.source, self.allowed = output, source, allowed
        self.buffer = bytearray()
        self.counter = 0

    @staticmethod
    def _remaining(deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _BrowserUnavailable("browser-timeout")
        return remaining

    def send(self, method, params, deadline, session=None):
        self.counter += 1
        request = {"id": self.counter, "method": method, "params": params}
        if session is not None:
            request["sessionId"] = session
        data = json.dumps(request).encode() + b"\0"
        while data:
            if not select.select([], [self.output], [], self._remaining(deadline))[1]:
                raise _BrowserUnavailable("browser-timeout")
            data = data[os.write(self.output, data):]
        return self.counter

    def receive(self, deadline):
        while True:
            self._remaining(deadline)
            offset = self.buffer.find(b"\0")
            if offset >= 0:
                data = json.loads(self.buffer[:offset])
                del self.buffer[:offset + 1]
                if not isinstance(data, dict):
                    raise _BrowserUnavailable("invalid-browser-response")
                return data
            if not select.select([self.source], [], [], self._remaining(deadline))[0]:
                raise _BrowserUnavailable("browser-timeout")
            incoming = os.read(self.source, 65536)
            if not incoming:
                raise _BrowserUnavailable("browser-closed")
            self.buffer.extend(incoming)
            if len(self.buffer) > MAX_MESSAGE:
                raise _BrowserUnavailable("invalid-browser-response")

    def call(self, method, params, deadline, session=None):
        number = self.send(method, params, deadline, session)
        while True:
            event = self.receive(deadline)
            if event.get("method") == "Fetch.requestPaused":
                if session is None or event.get("sessionId") != session:
                    raise _BrowserUnavailable("browser-requests-not-bound")
                details = event["params"]
                request = details["request"]
                args = {"requestId": details["requestId"]}
                if request["url"] in self.allowed and request["method"] in ("GET", "HEAD"):
                    self.send("Fetch.continueRequest", args, deadline, session)
                else:
                    self.send("Fetch.failRequest", {**args, "errorReason": "BlockedByClient"},
                              deadline, session)
            if event.get("id") == number:
                if "error" in event or not isinstance(event.get("result"), dict):
                    raise _BrowserUnavailable("browser-command-failed")
                return event["result"]


_PROBE = r"""
(() => {
  const visible = (element) => element && element.getClientRects().length &&
    getComputedStyle(element).visibility === 'visible'
  const summary = document.querySelector('#validation-summary[data-ready="true"]')
  if (!visible(summary)) return null
  const cards = [...document.querySelectorAll('article.card[data-job]')].filter(visible).map(card => {
    const lines = (card.querySelector('.hint')?.innerText || '').split('\n')
    const values = Object.fromEntries(lines[0].split(' · ').map(text => text.split(': ', 2)))
    const identity = lines[1]?.match(/^Head: ([a-f0-9]{40}) · Publication: (\S+)$/) || []
    const links = [...card.querySelectorAll('.links a')].filter(visible)
    const issue = links.find(link => /^issue #\d+$/.test(link.innerText))
    const outcome = document.querySelector('#validation-issue')
    const issueState = visible(outcome) && outcome.dataset.job === card.dataset.job &&
      outcome.innerText.match(/^Issue #(\d+): (OPEN|CLOSED)$/)
    const pr = links.find(link => /^PR #\d+$/.test(link.innerText))
    const stage = ['intake', 'needs-info', 'spec', 'build', 'gate', 'review', 'approve',
      'merging', 'needs-human', 'merged', 'rejected'].find(item => card.classList.contains(item))
    return {
      job: card.dataset.job, column: card.closest('.col')?.querySelector('h2')?.innerText || '',
      stage: stage || '', pr: pr ? Number(pr.innerText.slice(4)) : null,
      issue_url: issue?.href || '', pr_url: pr?.href || '',
      head: identity[1] || '', publication: identity[2] || '',
      check: values.Check || '', github: values.GitHub || '',
      review: values.Review || '', merge: values.Merge || '',
      blocker: lines.slice(2).filter(line => !line.startsWith('Updated: ') &&
        line !== '10-invocation advisory reached').join('\n'),
      ...(issueState && issue?.innerText === `issue #${issueState[1]}`
        ? {issue_state: issueState[2]} : {})
    }
  })
  const reportURL = new URL('report.md', document.URL).href
  const reports = [...document.querySelectorAll('a')].filter(a =>
    a.href === reportURL || a.innerText === 'Validation report')
  const report = reports.length === 1 && summary.contains(reports[0]) &&
    Boolean(visible(reports[0])) && reports[0].href === reportURL &&
    reports[0].innerText === 'Validation report'
  const risk = document.querySelector('#validation-local-risk')
  return {run: summary.dataset.run, checkpoint: summary.dataset.checkpoint, report, cards,
    localRisk: visible(risk) ? risk.innerText : ''}
})()
"""


def _observe(cdp, url, deadline):
    # The default Chrome context can stall before emitting the intercepted navigation.
    origin = "/".join(url.split("/")[:3])
    context = cdp.call("Target.createBrowserContext",
                       {"disposeOnDetach": True, "proxyServer": origin}, deadline)
    target = cdp.call("Target.createTarget", {"url": "about:blank",
                                             "browserContextId": context["browserContextId"]},
                      deadline)
    session = cdp.call("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True},
                       deadline)["sessionId"]
    cdp.call("Page.enable", {}, deadline, session)
    cdp.call("Network.enable", {}, deadline, session)
    cdp.call("Network.setCacheDisabled", {"cacheDisabled": True}, deadline, session)
    cdp.call("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]},
             deadline, session)
    # Generous on purpose: a loaded machine's first Chrome and page load took longer than 5 s and 15 s allowed.
    # Running out only ever gives UNKNOWN.
    ready = min(deadline, time.monotonic() + 30)
    result = cdp.call("Page.navigate", {"url": url}, ready, session)
    if result.get("errorText"):
        raise _BrowserUnavailable("dashboard-navigation-failed")
    while time.monotonic() < ready:
        answer = cdp.call("Runtime.evaluate", {"expression": _PROBE, "returnByValue": True},
                          ready, session)
        if "exceptionDetails" in answer:
            raise _BrowserUnavailable("dashboard-probe-failed")
        value = answer["result"].get("value")
        if isinstance(value, dict):
            return session, value
        time.sleep(0.035)
    raise _BrowserUnavailable("dashboard-not-ready")


def _input_complete(record):
    snapshot = record.get("ui_snapshot") or {}
    ids, jobs = snapshot.get("job_ids", []), snapshot.get("jobs", {})
    expected = record.get("expected") or []
    if not expected or set(ids) != {card["job"] for card in expected}:
        return False
    for card in expected:
        job_id = card["job"]
        captured = jobs.get(job_id) or {}
        job = captured.get("job") or {}
        candidate = job.get("candidate") or {}
        if (not all(job.get(field) for field in ("stage", "pr", "pr_url", "issue_url", "remote_gate"))
                or not candidate.get("head") or not candidate.get("publication")
                or f"COMMIT: {candidate['head']}\n" not in (captured.get("checks.md") or "")):
            return False
        if card["review"] != "pending" and (
                f"COMMIT: {candidate['head']}\n" not in (captured.get("review-code.md") or "")
                or "code" not in (job.get("reviews") or {})):
            return False
    return True


def observe_checkpoint(run, checkpoint):
    """Compare actual DOM against bound evidence, and optionally capture a PNG."""
    browser = find_browser()
    if browser is None:
        return {"result": "UNKNOWN", "reason": "browser-unavailable"}
    if not _input_complete(checkpoint):
        return {"result": "UNKNOWN", "reason": "dashboard-input-unavailable"}
    try:
        deadline = time.monotonic() + 60
        with serve_snapshot(run, checkpoint) as (url, allowed):
            origin = "/".join(url.split("/")[:3])
            with _chromium(browser, origin) as (out, stream):
                cdp = _DevTools(out, stream, allowed)
                session, dom = _observe(cdp, url, deadline)
                if (dom.get("run"), dom.get("checkpoint")) != (run["id"], checkpoint["checkpoint"]):
                    return {"result": "UNKNOWN", "reason": "dashboard-not-bound"}
                expected = checkpoint["expected"]
                order = {item["job"]: index for index, item in enumerate(expected)}
                cards = dom["cards"]
                if not isinstance(cards, list) or len(cards) > 12 or not all(
                        isinstance(item, dict) for item in cards):
                    return {"result": "UNKNOWN", "reason": "invalid-browser-response"}
                observed = {"report": dom["report"] is True,
                            "cards": sorted(cards, key=lambda row: order.get(row.get("job"), 2))}
                risk_required = (run.get("mode") == ORDINARY
                                 and (run.get("grant") or {}).get("hook_mode") in HOOK_MODES)
                expected_observed = {"report": True, "cards": expected}
                if risk_required:
                    observed["local_risk_disclosure"] = dom.get("localRisk") == LOCAL_RISK_NOTICE
                    expected_observed["local_risk_disclosure"] = True
                passed = observed == expected_observed
                result = {"result": "PASS" if passed else "FAIL", "observed": observed}
                if not passed:
                    result["reason"] = "dashboard-contradiction"
                try:
                    png = cdp.call("Page.captureScreenshot", {"format": "png"},
                                   min(deadline, time.monotonic() + 3), session)["data"]
                    data = base64.b64decode(png, validate=True)
                    if len(data) > MAX_SCREENSHOT_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
                        raise _BrowserUnavailable("invalid-screenshot")
                    result["png"] = data
                except (OSError, ValueError, KeyError, _BrowserUnavailable):
                    result["warning"] = "screenshot-unavailable"
                return result
    except _BrowserUnavailable as exc:
        return {"result": "UNKNOWN", "reason": str(exc)}
    except (OSError, ValueError, KeyError, ValidationError, subprocess.TimeoutExpired, HTTPException):
        return {"result": "UNKNOWN", "reason": "dashboard-observation-unavailable"}
