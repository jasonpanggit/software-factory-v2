"""Offline evidence screening, not a recovery or authorization mechanism.

Inputs are caller-supplied observations, not verified GitHub facts. Reads are
never modified or collapsed; callers retain the original per-read records.
Read results correspond to input order, not an atomic snapshot or freshness
guarantee. Every result blocks protected actions and uncertain-write replay.

Evidence inventory (all identity and freshness claims remain unqualified):
* first-push: repository/ref and base ref/sha reads; a ref has no pusher or
  request attribution.
* create-draft: paginated PR-list candidates plus separate PR and ref reads;
  creator and marker identify content, not the request that created it.
* mark-ready: PR/ref reads and paginated issue timeline; a ready event's actor
  is not proof of request causation or the PR head at the event.
* merge-ready: PR/ref reads and paginated timeline; a merged event's actor and
  commit are not proof of request causation, exact head at event, or approval.
All require exact approved inputs, complete stable traversals where applicable,
identity binding, and revalidation at the next protected action. None is
established merely by a synthetic response, equal reads, a terminal page,
event IDs, timestamps, or an empty result.

Reference shapes and limitations:
https://docs.github.com/en/rest/git/refs#get-a-reference
https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request
https://docs.github.com/en/rest/pulls/pulls#list-pull-requests
https://docs.github.com/en/rest/issues/timeline
https://docs.github.com/en/rest/using-the-rest-api/issue-event-types
https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api
https://docs.github.com/en/rest/guides/using-the-rest-api-to-interact-with-your-git-database
The GitHub Git database guide notes that retrieving a pull request can initiate
test merge-commit creation; even a read is not necessarily side-effect-free.
This module performs no reads and makes no live-behavior guarantees.
"""

import re


_OPERATIONS = {"first-push", "create-draft", "mark-ready", "merge-ready"}
_SHA = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")


def _result(reason, reads=()):
    return {
        "status": "blocked",
        "reason": reason,
        "read_results": list(reads),
        "request_attribution": "unknown",
        "protected_action": "blocked",
        "replay": "forbidden",
        "revalidation_required": True,
    }


def _text(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _positive(value):
    return type(value) is int and value > 0


def _valid_intent(operation, intent):
    if not isinstance(intent, dict):
        return False
    names = ("action_id", "repository", "head_ref", "base_ref", "head", "base_sha")
    if not all(_text(intent.get(name)) for name in names):
        return False
    if not (_SHA.fullmatch(intent["head"]) and _SHA.fullmatch(intent["base_sha"])
            and len(intent["head"]) == len(intent["base_sha"])
            and intent["head_ref"].startswith("refs/heads/")
            and intent["base_ref"].startswith("refs/heads/")
            and len(intent["head_ref"]) > len("refs/heads/")
            and len(intent["base_ref"]) > len("refs/heads/")
            and intent["head_ref"] != intent["base_ref"]):
        return False
    if operation != "first-push":
        if not (_positive(intent.get("pr")) and _positive(intent.get("pr_id"))
                and _positive(intent.get("actor_id"))
                and intent.get("actor_type") in ("User", "Bot")):
            return False
    if operation == "create-draft" and not _text(intent.get("marker")):
        return False
    return True


def _ref_matches(response, ref, sha):
    return (isinstance(response, dict) and response.get("ref") == ref
            and isinstance(response.get("object"), dict)
            and response["object"].get("sha") == sha
            and response["object"].get("type") == "commit")


def _pull_matches(response, operation, intent):
    if not isinstance(response, dict):
        return False
    head, base = response.get("head"), response.get("base")
    if not isinstance(head, dict) or not isinstance(base, dict):
        return False
    head_repo, base_repo = head.get("repo"), base.get("repo")
    if not isinstance(head_repo, dict) or not isinstance(base_repo, dict):
        return False
    if not (type(response.get("id")) is int and response["id"] == intent["pr_id"]
            and type(response.get("number")) is int and response["number"] == intent["pr"]
            and head_repo.get("full_name") == intent["repository"]
            and base_repo.get("full_name") == intent["repository"]
            and head.get("ref") == intent["head_ref"][len("refs/heads/"):]
            and head.get("sha") == intent["head"]
            and base.get("ref") == intent["base_ref"][len("refs/heads/"):]
            and base.get("sha") == intent["base_sha"]):
        return False
    if operation == "create-draft":
        user = response.get("user")
        return (response.get("state") == "open" and response.get("draft") is True
                and isinstance(user, dict) and type(user.get("id")) is int
                and user["id"] == intent["actor_id"]
                and user.get("type") == intent["actor_type"]
                and isinstance(response.get("body"), str)
                and intent["marker"] in response["body"])
    if operation == "mark-ready":
        return response.get("state") == "open" and response.get("draft") is False
    return (response.get("state") == "closed" and _text(response.get("merged_at"))
            and isinstance(response.get("merge_commit_sha"), str)
            and _SHA.fullmatch(response["merge_commit_sha"]) is not None)


def _pages(collection):
    """Validate a supplied traversal, not service completeness or ordering."""
    if not isinstance(collection, dict) or not isinstance(collection.get("pages"), list):
        return None, "collection-missing"
    pages = collection["pages"]
    if not pages:
        return None, "collection-incomplete"
    items = []
    for index, page in enumerate(pages, 1):
        if (not isinstance(page, dict) or type(page.get("page")) is not int
                or page["page"] != index or not isinstance(page.get("items"), list)):
            return None, "collection-incomplete"
        next_page = page.get("next")
        if index < len(pages):
            if type(next_page) is not int or next_page != index + 1:
                return None, "collection-incomplete"
        elif next_page is not None or "next" not in page:
            return None, "collection-incomplete"
        items.extend(page["items"])
    return items, None


def _collection_matches(operation, intent, collection, pull):
    items, reason = _pages(collection)
    if reason:
        return reason
    if (collection.get("repository") != intent["repository"]
            or (operation == "create-draft"
                and collection.get("head_ref") != intent["head_ref"])
            or (operation != "create-draft"
                and (type(collection.get("pr")) is not int
                     or collection["pr"] != intent["pr"]))):
        return "collection-identity-mismatch"
    if not all(isinstance(item, dict) for item in items):
        return "collection-malformed"
    if operation == "create-draft":
        matches = [item for item in items if _pull_matches(item, operation, intent)]
        if len(matches) != 1 or matches[0] != pull:
            return "draft-candidate-unconfirmed"
        # A marker is not a uniqueness guarantee. More than one same-branch
        # candidate is ambiguous even if only one has all expected fields.
        same_branch = [item for item in items if isinstance(item.get("head"), dict)
                       and item["head"].get("ref") == intent["head_ref"][len("refs/heads/"):]]
        if len(same_branch) != 1:
            return "draft-candidate-ambiguous"
        return None

    ids = [item.get("id") for item in items]
    if any(not _positive(event_id) for event_id in ids) or len(set(ids)) != len(ids):
        return "event-identity-ambiguous"
    relevant = [item for item in items if item.get("event") in
                ("ready_for_review", "converted_to_draft", "merged")]
    kind = "ready_for_review" if operation == "mark-ready" else "merged"
    candidates = [item for item in relevant if item.get("event") == kind]
    if len(candidates) != 1 or len(relevant) != 1:
        return "event-ambiguous"
    event = candidates[0]
    actor = event.get("actor")
    if (not isinstance(actor, dict) or type(actor.get("id")) is not int
            or actor["id"] != intent["actor_id"]
            or actor.get("type") != intent["actor_type"]):
        return "event-actor-mismatch"
    if operation == "merge-ready" and event.get("commit_id") != pull["merge_commit_sha"]:
        return "merge-commit-mismatch"
    return None


def qualify(operation, intent, approval, reads, collection=None):
    """Screen synthetic per-read data; never authorize or confirm an operation.

    reads is a list of exactly two observations for each required kind. Each
    observation has repository, kind, and response; errors (including timeout)
    are represented with an error key, never by running an injected callback.
    approval is an exact copy of the proposed intent plus its operation. It is
    only an input comparison, not proof of a genuine or currently valid grant.
    The draft marker is a caller-chosen content tag, not proof of action identity.
    Page numbers/next are synthetic traversal metadata, not GitHub fields.
    """
    if (not isinstance(operation, str) or operation not in _OPERATIONS
            or not _valid_intent(operation, intent)):
        return _result("invalid-intent")
    if not isinstance(approval, dict) or approval != {**intent, "operation": operation}:
        return _result("approval-stale-or-unproven")
    if not isinstance(reads, list):
        return _result("reads-missing")
    kinds = {"head_ref", "base_ref"}
    if operation != "first-push":
        kinds.add("pull")
    results = []
    grouped = {kind: [] for kind in kinds}
    for read in reads:
        if (not isinstance(read, dict) or not isinstance(read.get("kind"), str)
                or read["kind"] not in kinds):
            return _result("read-malformed", results)
        if read.get("error") is not None:
            return _result("read-unavailable", results + ["unavailable"])
        if read.get("repository") != intent["repository"]:
            return _result("read-identity-mismatch", results + ["mismatch"])
        kind, response = read["kind"], read.get("response")
        if kind == "head_ref":
            matches = _ref_matches(response, intent["head_ref"], intent["head"])
        elif kind == "base_ref":
            matches = _ref_matches(response, intent["base_ref"], intent["base_sha"])
        else:
            matches = _pull_matches(response, operation, intent)
        results.append("match" if matches else "mismatch")
        if not matches:
            return _result("read-mismatch", results)
        grouped[kind].append(response)
    if any(len(grouped[kind]) != 2 for kind in kinds):
        return _result("reads-incomplete", results)
    if any(grouped[kind][0] != grouped[kind][1] for kind in kinds):
        return _result("reads-inconsistent", results)
    if operation != "first-push":
        reason = _collection_matches(operation, intent, collection, grouped["pull"][0])
        if reason:
            return _result(reason, results)
    # Even successful shape checks establish neither causal attribution nor
    # freshness. Timeline ordering/completeness and event-to-head binding
    # additionally remain unproven for ready/merge. Never offer a write.
    return _result("qualification-unproven", results)
