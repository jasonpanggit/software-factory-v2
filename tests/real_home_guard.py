"""Run the offline suite and fail when a safety-state reader falls back to the account's home.

With HOME unset, `Path.home()` asks the password database. Here that answer is a directory that does not exist,
so nothing under the real home can be read or written in this process, and a fallback made from a state reader is
counted. Only this process is covered: a subprocess relies on the controller check refusing when HOME is unset.

Usage (from the repository root):
  HOME="$(mktemp -d)" PYTHONPATH=tests python3 -B tests/real_home_guard.py [--self-test]
"""

import os
import pwd
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
STATE_READERS = frozenset({"_safety_state.py", "_controller_claim.py", "_nominated_ledger.py", "_retry_budget.py"})
MISSING_HOME = "/nonexistent-factory-real-home-guard"
HITS = []
_getpwuid = pwd.getpwuid


def _guarded_getpwuid(uid):
    entry = _getpwuid(uid)
    if "HOME" in os.environ:
        return entry
    frame = sys._getframe(1)
    while frame is not None:
        name = os.path.basename(frame.f_code.co_filename)
        if name in STATE_READERS:
            HITS.append(name)
            break
        frame = frame.f_back
    return pwd.struct_passwd((entry.pw_name, entry.pw_passwd, entry.pw_uid, entry.pw_gid, entry.pw_gecos,
                              MISSING_HOME, entry.pw_shell))


pwd.getpwuid = _guarded_getpwuid  # before any factory or test module is imported


def report(tests):
    print(f"tests: {tests}; real-home fallbacks: {len(HITS)}")


def self_test():
    sys.path.insert(0, str(ROOT / "factory" / "bin"))
    import _safety_state

    os.environ.pop("HOME", None)
    try:
        _safety_state.read_record()
        nothing_read = False
    except _safety_state.StateError as error:
        nothing_read = error.category == "unreadable"  # "not set up" would mean a home was looked into
    report(0)
    return 0 if len(HITS) == 1 and nothing_read else 1


def main(argv):
    if argv == ["--self-test"]:
        return self_test()
    if argv:
        print("usage: real_home_guard.py [--self-test]", file=sys.stderr)
        return 2
    home = os.environ.get("HOME")
    if not home or Path(home).resolve() == Path(_getpwuid(os.getuid()).pw_dir).resolve():
        print("real_home_guard: set HOME to a new temporary directory", file=sys.stderr)
        return 2
    sys.path.insert(0, str(TESTS))
    suite = unittest.defaultTestLoader.discover(str(TESTS), top_level_dir=str(TESTS))
    result = unittest.TextTestRunner().run(suite)
    report(result.testsRun)
    return 0 if result.wasSuccessful() and result.testsRun and not HITS else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
