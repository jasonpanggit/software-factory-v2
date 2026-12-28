"""Anonymous observation of a calibration draft and its native required check."""

import json
import time
from pathlib import Path
import importlib.util
import sys

_spec = importlib.util.spec_from_file_location("calibration_publisher", Path(__file__).resolve().with_name("publisher.py"))
p = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(p)
gh, member, need = p.gh, p.member, p.need

AGE_LIMIT = 300
CHECK_URL = f"https://{gh.HOST}{gh.PREFIX}/check-runs/"


def projection(value, now, cached=None):
    def valid(record):
        gh.exact_keys(record, "attempt status pr last_known_stage heartbeat", "SOURCE_UNAVAILABLE")
        heartbeat = record["heartbeat"]
        need(gh.matches(gh.ATTEMPT, record["attempt"])
             and record["status"] in ("PREPARED", "RUNNING", "HELD", "DONE", "RECONCILED")
             and (record["pr"] is None or gh.positive(record["pr"]))
             and record["last_known_stage"] in ("reserve", *p.STAGES)
             and (heartbeat is None or type(heartbeat) is int and 0 < heartbeat <= now),
             "SOURCE_UNAVAILABLE")
        return record

    refreshed, stage = None, None
    if isinstance(value, dict):
        try:
            stage = valid(value)
        except gh.Refused:
            value = None
        else:
            refreshed = now
    elif value == []:
        refreshed = now
    else:
        value = None
    if refreshed is None:
        if cached is not None:
            gh.exact_keys(cached, "record refreshed_at", "SOURCE_UNAVAILABLE")
            refreshed = cached["refreshed_at"]
            need(type(refreshed) is int and 0 < refreshed <= now, "SOURCE_UNAVAILABLE")
            stage = valid(cached["record"])
    heartbeat = member(stage, "heartbeat")
    return {
        "source": "UNAVAILABLE" if value is None else ("EMPTY" if value == [] else "AVAILABLE"),
        "source_age": None if refreshed is None else now - refreshed,
        "source_stale": refreshed is not None and now - refreshed > AGE_LIMIT,
        "last_known_stage": member(stage, "last_known_stage"),
        "heartbeat_age": None if heartbeat is None else now - heartbeat,
        "liveness": "UNKNOWN" if heartbeat is None else ("STALE" if now - heartbeat > AGE_LIMIT else "LIVE"),
        "cache": None if stage is None else {"record": stage, "refreshed_at": refreshed},
    }


def listed(value, key):
    items = member(value, key)
    count = member(value, "total_count")
    need(isinstance(items, list) and type(count) is int and count == len(items) <= 30, "EVIDENCE_INCOMPLETE")
    return items


def link_matches(item, m, pr):
    return (gh.id_matches(member(item, "number"), pr) and member(item, "head", "sha") == m["head"]
            and gh.id_matches(member(item, "head", "repo", "id"), m["repo_id"])
            and gh.id_matches(member(item, "base", "repo", "id"), m["repo_id"])
            and member(item, "base", "ref") == gh.BASE)


def includes_pr(value, m, pr):
    links = member(value, "pull_requests")
    return (isinstance(links, list) and 0 < len(links) <= 30
            and sum(link_matches(link, m, pr) for link in links) == 1)


def check_identity(job):
    url = member(job, "check_run_url")
    need(isinstance(url, str) and url.startswith(CHECK_URL), "EVIDENCE_INCOMPLETE")
    number = url.removeprefix(CHECK_URL)
    need(0 < len(number) <= 19 and number.isascii() and number.isdecimal(), "EVIDENCE_INCOMPLETE")
    number = int(number)
    need(url == f"{CHECK_URL}{number}" and gh.positive(number), "EVIDENCE_INCOMPLETE")
    return number


class Observer:
    def __init__(self, reader, m, clock=time.time):
        self.reader, self.m, self.clock = reader, m, clock
        self.reads = 0

    def read(self, op, arg=None):
        remaining = self.m["expires"] - self.clock()
        need(remaining > 0 and self.reads < p.MAX_OBSERVE_READS, "OBSERVATION_LIMIT")
        self.reads += 1
        return self.reader.request(op, arg, seconds=min(remaining, gh.CALL_TIMEOUT))

    def attach(self):
        m = self.m
        need(gh.id_matches(member(self.read("repo"), "id"), m["repo_id"]), "REPOSITORY_MISMATCH")
        matches = self.read("drafts", p.branch_for(m))
        need(isinstance(matches, list) and len(matches) == 1 and p.pr_matches(matches[0], m), "PR_UNCONFIRMED")
        number = matches[0]["number"]
        p.check_commit(self.read("commit", m["head"]), m)
        candidate = p.parse_tree(self.read("tree", m["tree"]), m["tree"])
        need(candidate.get(gh.WORKFLOW) == ("100644", m["workflow"]), "WORKFLOW_UNCONFIRMED")
        runs = listed(self.read("runs", m["head"]), "workflow_runs")
        prs = [run for run in runs if member(run, "event") == "pull_request"]
        need(len(prs) == 1, "RUN_UNCONFIRMED")
        run = prs[0]
        run_id = member(run, "id")
        need(gh.positive(run_id) and member(run, "workflow_id") == gh.WORKFLOW_ID
             and member(run, "path") == gh.WORKFLOW
             and member(run, "head_sha") == m["head"]
             and gh.id_matches(member(run, "head_repository", "id"), m["repo_id"])
             and member(run, "head_branch") == p.branch_for(m) and includes_pr(run, m, number)
             and type(member(run, "run_attempt")) is int and run["run_attempt"] == 1
             and member(run, "status") == "completed" and member(run, "conclusion") == "success",
             "RUN_UNCONFIRMED")
        jobs = listed(self.read("jobs", run_id), "jobs")
        eligible = [job for job in jobs if member(job, "name") == gh.CHECK]
        need(len(eligible) == 1, "JOB_UNCONFIRMED")
        job = eligible[0]
        need(gh.positive(member(job, "id")) and gh.id_matches(member(job, "run_id"), run_id)
             and member(job, "head_sha") == m["head"]
             and member(job, "status") == "completed" and member(job, "conclusion") == "success",
             "JOB_UNCONFIRMED")
        check_id = check_identity(job)
        check = self.read("check", check_id)
        suite = member(run, "check_suite_id")
        need(gh.positive(suite) and gh.id_matches(member(check, "check_suite", "id"), suite)
             and gh.id_matches(member(check, "id"), check_id) and member(check, "head_sha") == m["head"]
             and member(check, "name") == gh.CHECK and member(check, "app", "id") == gh.APP_ID
             and member(check, "status") == "completed" and member(check, "conclusion") == "success",
             "CHECK_UNCONFIRMED")
        current = self.read("pr", number)
        need(p.pr_matches(current, m) and current["number"] == number
             and p.ref_matches(self.read("base"), gh.BASE, m["base"]), "PR_UNCONFIRMED")
        return {"pr": number, "head": m["head"], "run": run_id, "job": job["id"], "check": check_id}

    def status(self):
        try:
            attachment = self.attach()
        except gh.Refused as exc:
            return {"attachment": "UNAVAILABLE", "reason": str(exc), "execution": "EXECUTION_UNVERIFIED"}
        return {"attachment": "ATTACHMENT_CONFIRMED", "evidence": attachment,
                "execution": "EXECUTION_UNVERIFIED"}


def run(argv=None):
    parser = p.Parser(allow_abbrev=False)
    parser.add_argument("command", choices=("observe",))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--approval-digest", required=True)
    parser.add_argument("--cached-projection")
    args = parser.parse_args(argv)
    io, digest_fn = p.v1_helpers()
    m = gh.decode(p.read_input(io, args.manifest, p.MAX_RECORD, private=False))
    p.validate_manifest(m, args.approval_digest, digest_fn, time.time())

    def local_json(path):
        try:
            return gh.decode(p.read_input(io, path, p.MAX_RECORD, private=False))
        except (gh.Refused, OSError, io.ValidationError):
            return None

    prior = local_json(args.cached_projection) if args.cached_projection is not None else None
    current = local_json(p.projection_path(m))
    if isinstance(current, dict) and member(current, "attempt") != m["attempt"]:
        current = None
    if prior is not None and member(prior, "record", "attempt") != m["attempt"]:
        prior = None
    view = projection(current, int(time.time()), prior)
    return {"projection": view, "provider": Observer(gh.Client(), m).status()}


def main():
    try:
        print(json.dumps(run(), separators=(",", ":"), sort_keys=True))
    except gh.Refused as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from None
    except (OSError, ValueError, UnicodeError, KeyError, TypeError):
        print("LOCAL_INPUT_OR_STATE_UNAVAILABLE", file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
