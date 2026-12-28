"""Predecessor bindings for the combined synthetic publication proof."""

from _proof import evidence_digest
from _validation_state import require


def approved_predecessor(run, action, operation, receipt):
    """Check the exact preceding confirmation bound into this action."""
    ctx = action["context"]
    previous = [item for item in run["history"] if item.get("cursor") == action["cursor"] - 1]
    require(len(previous) == 1, "publication predecessor is missing or ambiguous")
    previous = previous[0]
    require(previous.get("operation") == operation and previous.get("outcome") == "confirmed"
            and previous.get("run") == action["run"]
            and previous.get("repository") == action["repository"]
            and previous.get("scenario") == action["scenario"]
            and previous.get("base") == action["base"]
            and isinstance(previous.get(receipt), dict)
            and ctx.get("predecessor") == evidence_digest(previous),
            "publication predecessor changed")
    return previous


def verify_ready_predecessor(run, action):
    draft = approved_predecessor(run, action, "create-draft", "draft_confirmation")
    ctx = action["context"]
    proof = draft["draft_confirmation"]
    require(ctx.get("pr") == proof.get("number") and type(ctx.get("pr")) is int
            and ctx.get("pr_id") == proof.get("pr_id")
            and ctx.get("head") == draft["context"].get("head")
            and ctx.get("job") == draft["context"].get("job")
            and ctx.get("base_sha") == draft["context"].get("base_sha"),
            "ready identity differs from confirmed draft")


def verify_merge_predecessor(run, action):
    ready = approved_predecessor(run, action, "mark-ready", "ready_confirmation")
    ctx = action["context"]
    require(all(ctx.get(key) is not None and ctx[key] == ready["context"].get(key)
                for key in ("pr", "pr_id", "head", "job", "base_sha")),
            "merge identity differs from confirmed ready action")
