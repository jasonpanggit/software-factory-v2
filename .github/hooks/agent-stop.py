#!/usr/bin/env python3
"""Provide bounded, credential-safe check feedback at a CLI agent stop."""

import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or type(event.get("stop_hook_active")) is not bool:
            raise ValueError("invalid stop event")
    except (ValueError, TypeError):
        print("agent-stop: invalid event", file=sys.stderr)
        return 2

    if event["stop_hook_active"]:
        print("{}")
        return 0

    root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run(
            ["bash", str(root / "factory" / "checks.sh")],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=540,
            env={**os.environ, "FACTORY_PYTHON": sys.executable},
        )
    except (OSError, subprocess.TimeoutExpired):
        print(json.dumps({"decision": "block", "reason": "Factory checks could not complete. "
                          "Stop and report the failure; the outer verifier decides the result."}))
        return 0
    if result.returncode:
        print(json.dumps({"decision": "block", "reason": "Factory checks failed. "
                          "Address the failure or report it; the outer verifier decides the result."}))
    else:
        print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
