"""GET-only GitHub reads and the operator's allowlist for a nomination (plan 08.2-01).

Every request is one explicit GET with a fixed argv, no shell and no retry. gh's
standard error is never stored, returned or printed. Nothing here writes to GitHub
or to disk, and this module imports no Phase 8 module.
"""

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from _nominated_grant import LOGIN, _no_duplicate_keys
from _validation_state import ValidationError, open_directory, read_regular, require

TIMEOUT = 15
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_ALLOWLIST_BYTES = 65536
REPOSITORY = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")
ISSUE_URL = re.compile(r"https://api\.github\.com/repos/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/([1-9][0-9]*)")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
THIS_REPOSITORY = Path(__file__).resolve().parents[2]


def _positive(value):
    return type(value) is int and value > 0


def _epoch(value):
    """Epoch seconds for exactly YYYY-MM-DDTHH:MM:SSZ; None for every other value."""
    if not isinstance(value, str) or TIMESTAMP.fullmatch(value) is None:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return int(parsed.replace(tzinfo=timezone.utc).timestamp())


class Source:
    """The provider and permission reader of validate_event, for one repository."""

    def __init__(self, repository):
        require(isinstance(repository, str) and REPOSITORY.fullmatch(repository),
                "repository must be owner/name")
        self.repository = repository
        self.login = None  # author login of the fetched comment
        self.issue = None  # title and body of the commented issue

    def _same_repository(self, name):
        return isinstance(name, str) and name.isascii() and name.lower() == self.repository.lower()

    def _get(self, endpoint):
        argv = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
        try:
            result = subprocess.run(argv, capture_output=True, check=False, timeout=TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            raise ValidationError("GitHub read failed") from None
        require(result.returncode == 0 and len(result.stdout) <= MAX_RESPONSE_BYTES, "GitHub read failed")
        try:
            value = json.loads(result.stdout)
        except ValueError:
            raise ValidationError("GitHub read failed") from None
        require(isinstance(value, dict), "GitHub read failed")
        return value

    def repository_id(self):
        value = self._get(f"repos/{self.repository}")
        require(self._same_repository(value.get("full_name")) and _positive(value.get("id")),
                "GitHub repository answer is invalid")
        return value["id"]

    def get_comment(self, repository_id, comment_id):
        """The comment as it is now. The returned repository id is the current one, not the argument."""
        require(_positive(comment_id), "comment id must be a positive integer")
        comment = self._get(f"repos/{self.repository}/issues/comments/{comment_id}")
        require(type(comment.get("id")) is int and comment["id"] == comment_id, "another comment was returned")
        current = self.repository_id()
        url = comment.get("issue_url")
        match = ISSUE_URL.fullmatch(url) if isinstance(url, str) else None
        require(match is not None and self._same_repository(match[1]), "comment issue address is invalid")
        number = int(match[2])
        issue = self._get(f"repos/{self.repository}/issues/{number}")
        require(type(issue.get("number")) is int and issue["number"] == number, "another issue was returned")
        user = comment.get("user")
        user = user if isinstance(user, dict) else {}
        self.login = user.get("login")
        self.issue = {"title": issue.get("title"), "body": issue.get("body")}
        return {"id": comment["id"], "repository_id": current, "issue_number": number,
                "author_id": user.get("id"), "body": comment.get("body"),
                "created_at": _epoch(comment.get("created_at")), "updated_at": _epoch(comment.get("updated_at")),
                "is_pull_request": "pull_request" in issue}

    def permission(self, repository_id, actor_id):
        """The fetched author's role_name, which is what distinguishes maintain."""
        require(isinstance(self.login, str) and LOGIN.fullmatch(self.login), "author login is unavailable")
        value = self._get(f"repos/{self.repository}/collaborators/{self.login}/permission")
        user = value.get("user")
        require(isinstance(user, dict) and type(user.get("id")) is int and user["id"] == actor_id,
                "permission answer is for another user")
        return value.get("role_name")


def allowlisted(path, checkout, user_id):
    """Read the operator's allowlist now and say whether the numeric user id is on it."""
    require(isinstance(path, str) and os.path.isabs(path) and os.path.normpath(path) == path,
            "allowlist path must be absolute and normal")
    path = Path(path)
    resolved = path.resolve()
    require(not resolved.is_relative_to(Path(checkout).resolve())
            and not resolved.is_relative_to(THIS_REPOSITORY), "allowlist must be outside the repository")
    with open_directory(path.parent) as directory:
        raw = read_regular(directory, path.name, MAX_ALLOWLIST_BYTES, private=True)
    value = json.loads(raw, object_pairs_hook=_no_duplicate_keys)
    require(isinstance(value, dict) and set(value) == {"version", "users"}
            and type(value["version"]) is int and value["version"] == 1
            and isinstance(value["users"], list) and all(_positive(item) for item in value["users"]),
            "allowlist is invalid")
    return user_id in value["users"]
