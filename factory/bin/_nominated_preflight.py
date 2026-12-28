"""Read-only preflight for the approved sandbox validation path."""

import json
from urllib.parse import quote

from _config import load_config, nominated_policy
from _intake_admission import staged_run
from _nominated_validation import checkout_context
from _proof import evidence_digest
from _validation_state import ORDINARY, ValidationError, model_binding, require, run_policy


SANDBOX = "jasonpanggit/software-factory-v2-sandbox"


def preflight(root, run, invoke):
    require(run["repository"].lower() == SANDBOX, "validation is restricted to the sandbox")
    checkout = checkout_context(root, run)
    try:
        config = load_config(root / "factory")
        if (run.get("mode") == ORDINARY or "model_policy" not in run
                or not run["scenarios"]["failing-check"].get("job")):
            require(nominated_policy(config) == run_policy(run), "factory model policy changed")
    except (OSError, ValueError) as exc:
        raise ValidationError("factory configuration is unavailable or invalid") from exc
    require(config.get("base_branch") == run["base"]
            and config.get("single_issue_check") == run["check"],
            "factory base or required check changed")
    if run.get("mode") == ORDINARY:
        require(config.get("merge_method") == "merge", "ordinary validation requires a merge commit")
    prefix = f"repos/{run['repository']}"
    try:
        issue = json.loads(invoke(root, "issue", ["gh", "api", "--hostname", "github.com", "--method", "GET",
                                                  f"{prefix}/issues/{run['issue']}"]))
        protection = json.loads(invoke(root, "protection",
                                       ["gh", "api", "--hostname", "github.com", "--method", "GET",
                                        f"{prefix}/branches/{quote(run['base'], safe='')}/protection"]))
    except (ValueError, TypeError) as exc:
        raise ValidationError("GitHub preflight response is invalid") from exc
    require(isinstance(issue, dict) and issue.get("number") == run["issue"]
            and issue.get("state") == "open" and not issue.get("pull_request")
            and isinstance(issue.get("title"), str) and issue["title"].strip()
            and isinstance(issue.get("body"), str) and issue["body"].strip()
            and isinstance(issue.get("html_url"), str) and issue["html_url"].lower()
            == f"https://github.com/{run['repository']}/issues/{run['issue']}".lower(),
            "the nominated issue is not eligible")
    require(isinstance(protection, dict), "branch protection evidence is invalid")
    required = protection.get("required_status_checks")
    admins = protection.get("enforce_admins")
    require(isinstance(required, dict) and isinstance(admins, dict),
            "branch protection evidence is invalid")
    checks = required.get("checks")
    expected = {"context": run["check"]["name"], "app_id": run["check"]["app_id"]}
    require(isinstance(checks, list) and expected in checks
            and admins.get("enabled") is True,
            "required check or administrator enforcement is missing")
    if staged_run(run):
        response = invoke(root, "base", ["gh", "api", "--hostname", "github.com", "--method", "GET",
                                         f"{prefix}/branches/{quote(run['base'], safe='')}", "--jq", ".commit.sha"])
        base = response.strip()
        author = issue.get("user")
        login = author.get("login") if isinstance(author, dict) else None
        require(isinstance(login, str) and login and not any(c.isspace() for c in login),
                "nominated issue author is unavailable")
        run["intake_snapshot"] = {"number": issue["number"], "title": issue["title"], "body": issue["body"],
                                  "url": issue["html_url"], "author": {"login": login}, "comments": []}
    else:
        output = invoke(root, "base", ["git", "ls-remote", "--heads", "origin", f"refs/heads/{run['base']}"])
        fields = output.split()
        require(len(fields) == 2 and fields[1] == f"refs/heads/{run['base']}",
                "local base is stale or remote base is unavailable")
        base = fields[0]
    require(base == checkout["tracked_base"], "local base is stale or remote base is unavailable")
    run["preflight"] = {"base": base, "repository": run["repository"],
                        "operator": run["operator"], **model_binding(run),
                        "issue_digest": evidence_digest({"title": issue["title"], "body": issue["body"]}),
                        "check": dict(run["check"])}
