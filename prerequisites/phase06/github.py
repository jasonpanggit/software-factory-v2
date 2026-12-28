"""Closed, bounded GitHub transport for the Phase 06 calibration."""

import base64
import http.client
import json
import re
import ssl
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

HOST = "api.github.com"
OWNER = "jasonpanggit"
REPO = f"{OWNER}/software-factory-v2-sandbox"
PREFIX = f"/repos/{REPO}"
BASE = "main"
WORKFLOW = ".github/workflows/factory-check.yml"
WORKFLOW_ID = 462161995
CHECK = "factory-required-check"
APP_ID = 15368
MARKER = "fixture/fail-ci-first-attempt"
MAX_BLOB = 4096
MAX_RESPONSE = 256 * 1024
CALL_TIMEOUT = 7
SHA = re.compile(r"[0-9a-f]{40}")
ATTEMPT = re.compile(r"[0-9a-f]{32}")
BRANCH = re.compile(r"factory-phase06-[0-9a-f]{32}")
FILE = re.compile(r"[a-zA-Z0-9_.-]{1,96}(?:/[a-zA-Z0-9_.-]{1,96}){0,7}")
TOKEN = re.compile(r"[A-Za-z0-9_]{16,512}")
WRITES = frozenset(("new_blob", "new_tree", "new_commit", "new_ref", "new_draft"))


class Refused(Exception):
    """An expected failure with an allowlisted category."""


def need(condition, category):
    if not condition:
        raise Refused(category)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def positive(value):
    return type(value) is int and 0 < value <= (2**63 - 1)


def id_matches(value, expected):
    return positive(value) and value == expected


def file_path(value):
    return (matches(FILE, value)
            and not any(p in (".", "..") or p.lower() == ".git" for p in value.split("/")))


def exact_keys(value, keys, category="INPUT_INVALID"):
    need(isinstance(value, dict) and value.keys() == set(keys.split()), category)


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            need(key not in result, "JSON_INVALID")
            result[key] = value
        return result

    def invalid(_value):
        raise Refused("JSON_INVALID")

    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    except (ValueError, UnicodeError, RecursionError):
        raise Refused("JSON_INVALID") from None


def encoded(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode("ascii")


def draft_fields(branch):
    return {
        "title": "Phase 06 publisher calibration",
        "body": f"Disposable calibration attempt {branch.removeprefix('factory-phase06-')}. Do not merge.",
        "base": BASE,
        "head": branch,
        "draft": True,
    }


def _route(operation, argument, body):
    plain = {"repo": "", "base": "/git/ref/heads/main"}
    objects = {"blob": "blobs", "tree": "trees", "commit": "commits"}
    writes = {
        "new_blob": "/git/blobs", "new_tree": "/git/trees", "new_commit": "/git/commits",
        "new_ref": "/git/refs", "new_draft": "/pulls",
    }
    if operation in writes:
        need(argument is None, "REQUEST_REFUSED")
        _write_shape(operation, body)
        return "POST", PREFIX + writes[operation]
    need(body is None, "REQUEST_REFUSED")
    if operation == "identity":
        need(argument is None, "REQUEST_REFUSED")
        return "GET", "/user"
    if operation in plain:
        need(argument is None, "REQUEST_REFUSED")
        suffix = plain[operation]
    elif operation in objects:
        need(matches(SHA, argument), "REQUEST_REFUSED")
        suffix = f"/git/{objects[operation]}/{argument}"
        if operation == "tree":
            suffix += "?recursive=1"
    elif operation in ("ref", "drafts"):
        need(matches(BRANCH, argument), "REQUEST_REFUSED")
        suffix = f"/git/ref/heads/{argument}" if operation == "ref" else "/pulls?" + urlencode(
            {"state": "all", "head": f"{OWNER}:{argument}", "base": BASE, "per_page": 30})
    elif operation == "runs":
        need(matches(SHA, argument), "REQUEST_REFUSED")
        suffix = f"/actions/workflows/{WORKFLOW_ID}/runs?" + urlencode(
            {"head_sha": argument, "event": "pull_request", "per_page": 30})
    elif operation in ("pr", "jobs", "check"):
        need(positive(argument), "REQUEST_REFUSED")
        suffix = {
            "pr": f"/pulls/{argument}",
            "jobs": f"/actions/runs/{argument}/attempts/1/jobs?per_page=30",
            "check": f"/check-runs/{argument}",
        }[operation]
    else:
        raise Refused("REQUEST_REFUSED")
    return "GET", PREFIX + suffix


def _write_shape(operation, body):
    category = "REQUEST_REFUSED"
    if operation == "new_blob":
        exact_keys(body, "content encoding", category)
        need(body["encoding"] == "base64" and isinstance(body["content"], str)
             and len(body["content"]) <= 5464, category)
        try:
            content = base64.b64decode(body["content"], validate=True)
        except ValueError:
            raise Refused(category) from None
        need(0 < len(content) <= MAX_BLOB, category)
    elif operation == "new_tree":
        exact_keys(body, "base_tree tree", category)
        need(matches(SHA, body["base_tree"]) and isinstance(body["tree"], list)
             and len(body["tree"]) == 1, category)
        item = body["tree"][0]
        exact_keys(item, "path mode type sha", category)
        need(file_path(item["path"]) and item["mode"] == "100644"
             and item["type"] == "blob" and matches(SHA, item["sha"]), category)
    elif operation == "new_commit":
        exact_keys(body, "author committer message parents tree", category)
        need(isinstance(body["parents"], list) and len(body["parents"]) == 1
             and matches(SHA, body["parents"][0]) and matches(SHA, body["tree"])
             and body["message"] == "Phase 06 publisher calibration", category)
        for key in ("author", "committer"):
            exact_keys(body[key], "date email name", category)
            need(matches(re.compile(r"[A-Za-z0-9 ._-]{1,80}"), body[key]["name"])
                 and matches(re.compile(r"[A-Za-z0-9._+-]{1,80}@[A-Za-z0-9.-]{1,80}"), body[key]["email"])
                 and matches(re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"), body[key]["date"]), category)
    elif operation == "new_ref":
        exact_keys(body, "ref sha", category)
        need(isinstance(body["ref"], str) and body["ref"].startswith("refs/heads/")
             and matches(BRANCH, body["ref"].removeprefix("refs/heads/"))
             and matches(SHA, body["sha"]), category)
    else:
        exact_keys(body, "title body head base draft", category)
        need(matches(BRANCH, body["head"]) and body["draft"] is True
             and body == draft_fields(body["head"]), category)


def _request(operation, argument, body, token):
    method, path = _route(operation, argument, body)
    needs_auth = method == "POST" or operation == "identity"
    need((matches(TOKEN, token) if needs_auth else token is None), "REQUEST_REFUSED")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "software-factory-phase06-calibration",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if needs_auth:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    connection = http.client.HTTPSConnection(HOST, timeout=CALL_TIMEOUT, context=ssl.create_default_context())
    try:
        connection.request(method, path, body=None if body is None else encoded(body), headers=headers)
        with connection.getresponse() as response:
            if response.status == 404 and operation == "ref":
                return None
            need(response.status == (201 if method == "POST" else 200), "PROVIDER_UNAVAILABLE")
            link = response.getheader("Link", "")
            need(not link, "PROVIDER_INCOMPLETE")
            data = response.read(MAX_RESPONSE + 1)
            need(len(data) <= MAX_RESPONSE, "PROVIDER_INCOMPLETE")
            result = decode(data)
            need(isinstance(result, (list, dict)), "PROVIDER_INCOMPLETE")
            if operation == "identity":
                need(isinstance(result, dict) and positive(result.get("id")), "PROVIDER_INCOMPLETE")
                return {"id": result["id"]}
            return None if method == "POST" else result
    finally:
        connection.close()


def _isolated_exchange(operation, argument, body, token, seconds):
    try:
        output = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--transport"],
            input=encoded({"operation": operation, "argument": argument, "body": body, "token": token}),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={}, timeout=seconds, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Refused("PROVIDER_UNAVAILABLE") from None
    need(output.returncode == 0 and len(output.stdout) <= MAX_RESPONSE * 6 + 1024, "PROVIDER_UNAVAILABLE")
    envelope = decode(output.stdout)
    exact_keys(envelope, "ok result", "PROVIDER_UNAVAILABLE")
    need(envelope["ok"] is True, "PROVIDER_UNAVAILABLE")
    return envelope["result"]


class Client:
    def __init__(self, *, token=None, exchange=_isolated_exchange):
        self._token = token
        self._exchange = exchange

    def request(self, operation, argument=None, body=None, *, seconds=CALL_TIMEOUT):
        method, _path = _route(operation, argument, body)
        needs_auth = method == "POST" or operation == "identity"
        token = self._token if needs_auth else None
        need((matches(TOKEN, token) if needs_auth else self._token is None)
             and 0 < seconds <= CALL_TIMEOUT, "REQUEST_REFUSED")
        return self._exchange(operation, argument, body, token, seconds)


if __name__ == "__main__":
    try:
        need(sys.argv[1:] == ["--transport"], "REQUEST_REFUSED")
        raw = sys.stdin.buffer.read(8193)
        need(len(raw) <= 8192, "REQUEST_REFUSED")
        value = decode(raw)
        exact_keys(value, "operation argument body token")
        result = _request(value["operation"], value["argument"], value["body"], value["token"])
        sys.stdout.buffer.write(encoded({"ok": True, "result": result}))
    except (Refused, OSError, http.client.HTTPException, ValueError, TypeError):
        raise SystemExit(1) from None
