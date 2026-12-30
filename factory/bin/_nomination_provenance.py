"""Untrusted nomination events, verified against an authoritative re-fetch.

The event payload is a pointer only (D-01, D-02, DR-02). Every field that is
acted on comes from the re-fetched comment, and eligibility is evaluated for
the re-fetched author only. All collaborators are injected: this module reads
no network, environment or clock of its own.

Phase 8 delivers this contract against fakes. Real delivery authenticity, the
real permission query and the edit marker are live-only and UNKNOWN.
"""

import hashlib
import json
from dataclasses import dataclass

COMMAND = "/factory run"
EVENT_TYPE = "issue_comment.created"
WRITE_ROLES = frozenset({"write", "maintain", "admin"})
KNOWN_ROLES = WRITE_ROLES | {"read", "triage", "none"}

# The closed set of fixed rejection categories. Audit records carry one of
# these and nothing else (no body, no actor name, no free text).
CATEGORIES = (
    "missing provenance",
    "not a created event",
    "not an issue",
    "target mismatch",
    "re-fetch unavailable",
    "comment mismatch",
    "actor mismatch",
    "body not the exact command",
    "edited or edit marker not equal to creation time",
    "provenance unestablished",
    "ineligible",
    "permission uncertain",
    "stale",
)


class Rejected(Exception):
    """A request was refused; only a fixed category is carried."""

    def __init__(self, category):
        if category not in CATEGORIES:
            category = "provenance unestablished"
        super().__init__(category)
        self.category = category


def _is_id(value):
    return type(value) is int and value > 0


def bound_digest(bound):
    """Canonical digest of the bound fields (the only digest definition)."""
    return hashlib.sha256(json.dumps(bound, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Nomination:
    """A bound request: stable identifiers, exact body, event type, creation
    time and the eligibility snapshot. The digest covers every bound field."""

    repository_id: int
    issue: int
    comment_id: int
    author_id: int
    body: str
    event_type: str
    created_at: int
    eligibility: tuple

    @property
    def key(self):
        return f"{self.repository_id}:{self.issue}:{self.comment_id}"

    def bound(self):
        return {"repository_id": self.repository_id, "issue": self.issue,
                "comment_id": self.comment_id, "author_id": self.author_id, "body": self.body,
                "event_type": self.event_type, "created_at": self.created_at,
                "eligibility": [list(item) for item in self.eligibility]}

    @property
    def digest(self):
        return bound_digest(self.bound())


def _eligibility(reader, allowlist_check, repository_id, author_id):
    """Write, maintain or admin AND allowlist membership; anything else is denied."""
    try:
        role = reader.permission(repository_id, author_id) if reader is not None else None
    except Exception:
        raise Rejected("permission uncertain") from None
    if not isinstance(role, str) or role not in KNOWN_ROLES:
        raise Rejected("permission uncertain")
    if role not in WRITE_ROLES:
        raise Rejected("ineligible")
    if allowlist_check is None:
        raise Rejected("ineligible")
    try:
        listed = allowlist_check(author_id)
    except Exception:
        raise Rejected("ineligible") from None
    if listed is not True:
        raise Rejected("ineligible")
    return (("allowlisted", True), ("role", role))


def validate_event(event, provider, reader, allowlist_check, target, clock=None):
    """Validate an untrusted created-comment event; return a bound Nomination.

    `clock` is accepted for the later rejection matrix (plan 08-02); the
    admission-window check lives in the store, so it is not read here.
    """
    fields = ("event", "action", "comment_id", "repository_id", "issue_number", "actor_id")
    if not isinstance(event, dict) or not all(
            key in event for key in fields) or not all(
            _is_id(event[key]) for key in ("comment_id", "repository_id", "issue_number", "actor_id")):
        raise Rejected("missing provenance")
    if event["event"] != "issue_comment" or event["action"] != "created":
        raise Rejected("not a created event")
    if event.get("is_pull_request") is not False and event.get("is_pull_request") is not None:
        raise Rejected("not an issue")
    if not isinstance(target, dict) or not _is_id(target.get("repository_id")) \
            or event["repository_id"] != target["repository_id"] \
            or ("issue_number" in target and event["issue_number"] != target["issue_number"]):
        raise Rejected("target mismatch")
    try:
        comment = provider.get_comment(event["repository_id"], event["comment_id"])
    except Exception:
        raise Rejected("re-fetch unavailable") from None
    if not isinstance(comment, dict):
        raise Rejected("re-fetch unavailable")
    if comment.get("is_pull_request") is True:
        raise Rejected("not an issue")
    if comment.get("is_pull_request") is not False:
        # The re-fetched record must positively say it is an issue; a missing or
        # ambiguous answer is unestablished provenance, never a pass.
        raise Rejected("provenance unestablished")
    if (comment.get("id") != event["comment_id"] or comment.get("repository_id") != event["repository_id"]
            or comment.get("issue_number") != event["issue_number"]):
        raise Rejected("comment mismatch")
    # A payload may optionally CLAIM a body or creation time; a claim is only ever
    # compared with the re-fetch (never trusted), and any difference is a mismatch.
    for claim, actual in (("body", comment.get("body")), ("created_at", comment.get("created_at"))):
        if claim in event and event[claim] != actual:
            raise Rejected("comment mismatch")
    author = comment.get("author_id")
    if not _is_id(author) or author != event["actor_id"]:
        raise Rejected("actor mismatch")
    if comment.get("body") != COMMAND:
        raise Rejected("body not the exact command")
    created, marker = comment.get("created_at"), comment.get("updated_at")
    if not _is_id(created) or not _is_id(marker):
        raise Rejected("provenance unestablished")
    if marker != created:
        raise Rejected("edited or edit marker not equal to creation time")
    snapshot = _eligibility(reader, allowlist_check, event["repository_id"], author)
    return Nomination(repository_id=event["repository_id"], issue=event["issue_number"],
                      comment_id=event["comment_id"], author_id=author, body=comment["body"],
                      event_type=EVENT_TYPE, created_at=created, eligibility=snapshot)
