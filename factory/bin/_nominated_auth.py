"""Account-bound environment for separately authorized nominated validation."""

import os
import subprocess
from pathlib import Path

from _proof import Blocked
from _proof_cli import TOKEN_NAMES, acp_has_model
from _validation_state import ValidationError, require, run_policy


def command(args, env):
    try:
        result = subprocess.run(args, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, check=False, timeout=15)
    except subprocess.TimeoutExpired:
        raise ValidationError("GitHub CLI authentication check timed out") from None
    except OSError as exc:
        raise ValidationError("GitHub CLI authentication check could not start") from exc
    require(result.returncode == 0, "GitHub CLI authentication check failed")
    return result.stdout.strip()


def bound_environment(run, *, source=None, invoke=command, model_probe=acp_has_model,
                      root=None, check_model=False):
    """Use one verified gh credential for Copilot and gh without persisting it."""
    source = dict(os.environ if source is None else source)
    require(not any(value for key, value in source.items()
                    if key.startswith("COPILOT_PROVIDER_") or key == "COPILOT_PROVIDERS_CONFIG"),
            "custom Copilot provider configuration requires separate inspection")
    require(source.get("COPILOT_OFFLINE", "").lower() not in {"true", "1"},
            "offline provider configuration cannot verify the Copilot account")
    home = Path(source.get("COPILOT_HOME") or Path.home() / ".copilot")
    require(not os.path.lexists(home / "providers.json"),
            "saved custom Copilot providers require separate inspection")
    token = source.get("GH_TOKEN") or source.get("GITHUB_TOKEN")
    if not token:
        token = invoke(["gh", "auth", "token", "--hostname", "github.com", "--no-refresh"], source)
    require(isinstance(token, str) and 0 < len(token) <= 8192
            and "\n" not in token and "\r" not in token,
            "GitHub CLI did not provide a usable credential")
    environment = {key: value for key, value in source.items() if key not in TOKEN_NAMES}
    environment.update(GH_HOST="github.com", COPILOT_GH_HOST="github.com",
                       GH_TOKEN=token, COPILOT_GITHUB_TOKEN=token)
    account = invoke(["gh", "api", "--hostname", "github.com", "user", "--jq", ".login"], environment)
    require(isinstance(account, str) and account.lower() == run["operator"].lower(),
            "effective GitHub account does not match the operator")
    default_account = invoke(["gh", "api", "--hostname", "github.com", "user", "--jq", ".login"], source)
    require(isinstance(default_account, str) and default_account.lower() == account.lower(),
            "GitHub CLI execution account does not match the bound Copilot account")
    if check_model:
        require(root is not None, "validation checkout is required for model preflight")
        for model in sorted(set(run_policy(run)["roles"].values())):
            try:
                available = model_probe(root, environment, model=model)
            except Blocked as exc:
                raise ValidationError("Copilot model preflight did not complete") from exc
            require(available, "selected model is unavailable in the account-bound Copilot context")
    return environment
