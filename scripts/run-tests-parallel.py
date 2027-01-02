#!/usr/bin/env python3
"""Run the offline tests in parallel, each shard in its own process with its own temporary HOME.

Usage: python3 -B scripts/run-tests-parallel.py [-j N] [module ...]

Exits non-zero when a shard fails or times out, when no test is found, or when the number of tests run differs
from the number found. A failed test is not run again.
"""

import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Only speed depends on this list: these modules are started first, one test per shard. Others run one class
# per shard.
SLOW_MODULES = ("test_nomination_run", "test_disposition_integration_offline", "test_controller_session",
                "test_factory", "test_nominated_runner", "test_intake_resume", "test_intake_finish",
                "test_intake_merge", "test_intake_receipt", "test_intake_admission", "test_intake_sweep",
                "test_intake_effects", "test_controller_enforcement", "test_operator_exits")
SHARD_SECONDS = 1500
CHILD = """
import sys, unittest
sys.path.insert(0, 'tests')
result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:]))
print('SHARD', result.testsRun, len(result.skipped), flush=True)
sys.exit(0 if result.wasSuccessful() else 1)
"""


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def shards(root, modules):
    """{shard name: number of tests}, in the order to start them."""
    tests = str(root / "tests")
    sys.path.insert(0, tests)
    loader = unittest.defaultTestLoader
    suite = loader.loadTestsFromNames(modules) if modules else loader.discover(tests, top_level_dir=tests)
    found = {}
    for test in flatten(suite):
        module, cls, method = test.id().rsplit(".", 2)
        if module == "unittest.loader":  # a module that could not be imported: its shard imports it and reports
            name = method
        else:
            name = test.id() if module in SLOW_MODULES else f"{module}.{cls}"
        found[name] = found.get(name, 0) + 1

    def order(name):
        module = name.split(".")[0]
        return (SLOW_MODULES.index(module) if module in SLOW_MODULES else len(SLOW_MODULES), name)

    return {name: found[name] for name in sorted(found, key=order)}


def run(root, name, size):
    """(name, passed, tests accounted for, tests skipped, output)."""
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryFile() as log:
        environment = {**os.environ, "HOME": home, "PYTHONPATH": "tests"}
        # A file, not a pipe, and its own process group: a test's leftover child must not hold the shard open.
        process = subprocess.Popen([sys.executable, "-B", "-c", CHILD, name], cwd=root, env=environment,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = process.wait(timeout=SHARD_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            code = None
        log.seek(0)
        output = log.read().decode(errors="replace")
    if code is None:
        output += f"\nshard timed out after {SHARD_SECONDS} s"
    report = re.findall(r"^SHARD (\d+) (\d+)$", output, re.M)
    ran, skipped = map(int, report[-1]) if report else (0, 0)
    if code == 0 and ran == 0 and skipped:  # the whole class was skipped in its set-up
        ran = skipped = size
    return name, code == 0 and bool(report) and ran == size, ran, skipped, output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("modules", nargs="*")
    args = parser.parse_args(argv)
    started = time.monotonic()
    found = shards(args.root.resolve(), args.modules)
    ran = skipped = failed = 0
    with ThreadPoolExecutor(max(args.jobs, 1)) as pool:
        futures = [pool.submit(run, args.root.resolve(), name, size) for name, size in found.items()]
        for future in as_completed(futures):
            name, passed, shard_ran, shard_skipped, output = future.result()
            ran += shard_ran
            skipped += shard_skipped
            if not passed:
                failed += 1
                print(f"===== FAILED {name}\n{output[-6000:]}", flush=True)
    expected = sum(found.values())
    print(f"ran {ran} of {expected} tests; failed shards {failed}; skipped {skipped}; jobs {args.jobs}; "
          f"{time.monotonic() - started:.0f} s")
    return 0 if expected and ran == expected and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
