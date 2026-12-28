#!/usr/bin/env python3
"""Gate B entry point; never invoked by offline test discovery."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))

from _proof import Blocked, run_proof
from _proof_cli import CopilotRoles, GitHub, authorize


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument("--scenario", choices=["failing-check", "success"], required=True)
    parser.add_argument("--explicit-retry", action="store_true")
    parser.add_argument("--authorization", type=Path, help="Local approval for this exact Gate B attempt")
    args = parser.parse_args(argv)
    if args.issue <= 0 or args.explicit_retry != (args.scenario == "success"):
        parser.error("supply a positive issue; success requires --explicit-retry")
    try:
        authorize(args.authorization, args.issue, args.explicit_retry)
    except Blocked as exc:
        print(f"SKIP: {exc}")
        return 2
    try:
        remote = GitHub()
        remote.require_merge_policy()
        job = run_proof(ROOT / "factory" / "jobs", remote, CopilotRoles(ROOT, remote),
                        args.issue, args.scenario, args.explicit_retry)
    except (Blocked, OSError, ValueError, KeyError) as exc:
        print(f"UNKNOWN: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({key: job[key] for key in ("id", "result", "pr_url", "head", "gate",
                                               "merge", "usage", "invocation_count", "blocker")}))
    return {"PASS": 0, "FAIL": 1, "UNKNOWN": 2}[job["result"]]


if __name__ == "__main__":
    sys.exit(main())
