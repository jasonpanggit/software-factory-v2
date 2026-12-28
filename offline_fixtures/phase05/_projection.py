"""Pure synthetic exact-head and dashboard projection predicates."""

import re
from datetime import datetime, timezone


HOSTS = frozenset({"LOCAL", "ACTIONS"})
STAGES = frozenset({
    "INTAKE", "EXECUTING", "GATE", "REVIEW", "DONE", "FAILED", "PAUSED",
})
SOURCE_STATES = frozenset({"SUCCESS_EMPTY", "SUCCESS_DATA", "UNAVAILABLE"})
SHA = re.compile(r"[0-9a-f]{40}\Z")
UTC_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z", re.ASCII
)
PROJECTION_KEYS = frozenset({
    "host", "source_status", "source_refreshed_at", "source_age_seconds",
    "stale_source", "heartbeat_at", "heartbeat_age_seconds", "liveness",
    "last_known_stage",
})


def _valid_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def evaluate_head_gate(expected_sha, evidence, check_name, check_source):
    """Return true only for independent, policy-allowed evidence on one exact head."""
    if (not _valid_sha(expected_sha) or not isinstance(evidence, dict)
            or not all(type(value) is str and value.strip()
                       for value in (check_name, check_source))):
        return False
    check = evidence.get("check")
    review = evidence.get("review")
    policy = evidence.get("policy")
    if not all(isinstance(item, dict) for item in (check, review, policy)):
        return False
    return (
        check.get("sha") == expected_sha
        and check.get("name") == check_name
        and check.get("source") == check_source
        and check.get("conclusion") == "success"
        and review.get("sha") == expected_sha
        and review.get("independent") is True
        and review.get("decision") == "approved"
        and policy.get("sha") == expected_sha
        and policy.get("allowed") is True
    )


def _timestamp(value):
    if not isinstance(value, str) or not UTC_TIMESTAMP.fullmatch(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _age(timestamp, now):
    parsed = _timestamp(timestamp)
    if parsed is None or parsed > now:
        return None
    return int((now - parsed).total_seconds())


def project_job(host, job, now, source_status, source_refreshed_at=None,
                last_success_at=None):
    """Return only typed, allowlisted host/source/liveness fixture fields."""
    if type(host) is not str or host not in HOSTS or not isinstance(job, dict):
        return None
    current_time = _timestamp(now)
    if current_time is None:
        return None
    stage = job.get("stage")
    stage = stage if type(stage) is str and stage in STAGES else None
    heartbeat = job.get("heartbeat_at")
    heartbeat_age = _age(heartbeat, current_time)
    if heartbeat_age is None:
        heartbeat = None
        liveness = "UNKNOWN"
    elif heartbeat_age <= 300:
        liveness = "LIVE"
    else:
        liveness = "STALE"

    if type(source_status) is not str or source_status not in SOURCE_STATES:
        source_status = "UNAVAILABLE"
    refreshed_age = _age(source_refreshed_at, current_time)
    if source_status == "UNAVAILABLE" or refreshed_age is None:
        source_status = "UNAVAILABLE"
        refreshed_age = _age(last_success_at, current_time)
        source_refreshed_at = last_success_at if refreshed_age is not None else None
    stale_source = None if refreshed_age is None else refreshed_age > 300

    return {
        "host": host,
        "source_status": source_status,
        "source_refreshed_at": source_refreshed_at,
        "source_age_seconds": refreshed_age,
        "stale_source": stale_source,
        "heartbeat_at": heartbeat,
        "heartbeat_age_seconds": heartbeat_age,
        "liveness": liveness,
        "last_known_stage": stage,
    }
