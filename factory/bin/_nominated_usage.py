"""Conservative CLI-reported usage aggregation for two nominated attempts."""

import json
import re
import uuid
from collections import Counter

from _nominated_validation import ROLES
from _proof import usage_summary
from _proof_cli import reported_credits
from _validation_state import ORDINARY, ValidationError, require, run_policy


def role_incomplete(run):
    return ((run.get("active") or {}).get("operation") in ROLES
            or any(item.get("operation") in ROLES and item.get("outcome") == "uncertain"
                   for item in run["history"]))


def report_usage(root, run, *, expected_roles=None):
    records = []
    seen = set()
    roles = Counter()
    models = run_policy(run)["roles"]
    for scenario in ((ORDINARY,) if run.get("mode") == ORDINARY else ("failing-check", "success")):
        job_id = run["scenarios"][scenario].get("job")
        if job_id is None:
            continue
        require(isinstance(job_id, str) and re.fullmatch(r"[0-9]{3,}-[a-z0-9-]+", job_id),
                "invalid job identifier in usage report")
        folder = root / "factory" / "jobs" / job_id
        usage = folder / "usage"
        require(not folder.is_symlink() and not folder.parent.is_symlink() and not usage.is_symlink(),
                "usage evidence contains a symlink")
        require(folder.is_dir(), "job usage directory is unavailable")
        for path in sorted(usage.glob("*.meta.json")):
            require(not path.is_symlink() and path.is_file(), "invalid invocation evidence")
            try:
                metadata = json.loads(path.read_text())
                invocation_id = str(uuid.UUID(metadata["id"]))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise ValidationError("invalid invocation evidence") from exc
            role = metadata.get("role")
            require(invocation_id not in seen and isinstance(role, str) and role in ROLES
                    and metadata.get("model") == models[role]
                    and metadata.get("status") in {"started", "complete", "failed", "unverified"},
                    "duplicate or mismatched invocation evidence")
            seen.add(invocation_id)
            roles[scenario, role] += 1
            measured_path = path.with_name(path.name.removesuffix(".meta.json") + ".json")
            require(not measured_path.is_symlink(), "usage measurement must not be a symlink")
            try:
                measured = json.loads(measured_path.read_text())
            except FileNotFoundError:
                measured = None
            except (OSError, ValueError) as exc:
                raise ValidationError("invalid CLI usage measurement") from exc
            records.append({"status": metadata["status"],
                            "nano_credits": reported_credits(measured, models[role])})
    summary = usage_summary(records)
    if expected_roles is not None:
        require(roles == Counter(expected_roles), "usage does not match recorded role slots")
    incomplete = role_incomplete(run)
    if incomplete and summary["status"] == "complete":
        summary["status"] = "partial"
    summary["invocation_count"] = len(records)
    summary["invocation_count_status"] = "partial" if incomplete else "complete"
    summary["units"] = "CLI-reported nano-credits, not an invoice"
    return summary
