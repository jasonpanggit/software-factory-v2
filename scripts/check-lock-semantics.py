"""Show the flock behaviour the controller claim and the safety-state lock depend on (O-17).

    check-lock-semantics.py DIRECTORY

Runs on the filesystem of DIRECTORY, inside one temporary `.factory-lock-check-` subdirectory that is
removed afterwards, also after a failed probe (a killed process can leave it behind). Prints fixed
fields and PASS or FAIL per probe, never a path. Exit 0 only when every probe passes. A PASS covers
this host and this filesystem only. Safety state on another device than DIRECTORY is not probed.
"""

import fcntl
import os
import platform
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

NAME = "check-lock-semantics"
PREFIX = ".factory-lock-check-"
STATE_NAMES = (".factory-safety-state", ".factory-nomination-ledger")  # as in factory/bin/_safety_state.py
REREQUESTS = 300
WAIT_SECONDS = 10

# Second processes. Each prints READY once it is in place; they always use the real flock.
CONTENDER = """
import fcntl, os, select, sys
fd = os.open(sys.argv[1], os.O_RDWR)
def attempt():
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True
got = attempt()
os.write(1, b"READY\\n")
while not got:
    stop = select.select([0], [], [], 0)[0]
    got = attempt()
    if stop:
        break
os.write(1, b"GOT" if got else b"NEVER")
"""
HOLDER = """
import fcntl, os, sys
fd = os.open(sys.argv[1], os.O_RDWR)
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
os.write(1, b"READY\\n")
os.read(0, 1)
"""
INHERITOR = """
import os, sys
os.fstat(int(sys.argv[1]))
os.write(1, b"READY\\n")
os.read(0, 1)
"""


def take(fd, mode=fcntl.LOCK_EX):
    """True when fd got the lock, False when it was refused. Any other error propagates."""
    try:
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextmanager
def opened(path, access=os.O_RDWR):
    """One more open file description of the lock file."""
    fd = os.open(path, access | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def child(code, argument, pass_fds=()):
    """A second process that has reported READY. It is always killed and reaped."""
    process = subprocess.Popen([sys.executable, "-I", "-B", "-c", code, str(argument)], pass_fds=pass_fds,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               bufsize=0)
    try:
        ready, _, _ = select.select([process.stdout], [], [], WAIT_SECONDS)
        if not ready or process.stdout.readline() != b"READY\n":
            raise OSError("second process not ready")
        yield process
    finally:
        process.kill()
        process.wait(timeout=WAIT_SECONDS)
        process.stdin.close()
        process.stdout.close()


def second_descriptor_refused(path):
    with opened(path) as first, opened(path, os.O_RDONLY) as second:  # read only, as the claim's own probe
        return take(first) and not take(second)


def holder_rerequest_stays_exclusive(path):
    with opened(path) as holder:
        if not take(holder):
            return False
        with child(CONTENDER, path) as contender:
            for _ in range(REREQUESTS):
                if not take(holder):
                    return False
                time.sleep(0.001)
            output, _ = contender.communicate(b"stop", timeout=WAIT_SECONDS)
        return contender.returncode == 0 and output == b"NEVER"


def non_holder_refused(path):
    with opened(path) as former, opened(path) as holder:
        if not take(former):
            return False
        fcntl.flock(former, fcntl.LOCK_UN)
        return take(holder) and not take(former)


def other_close_keeps_lock(path):
    with opened(path) as holder:
        if not take(holder):
            return False
        with opened(path) as other:
            if take(other):
                return False
        with opened(path) as later:
            return not take(later)


def inherited_descriptor_keeps_lock(path):
    holder = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        if not take(holder):
            return False
        with child(INHERITOR, holder, pass_fds=(holder,)):
            os.close(holder)
            holder = None
            with opened(path) as other:
                if take(other):
                    return False
        with opened(path) as after:
            return take(after)  # the child is gone, so the refusal above came from its descriptor
    finally:
        if holder is not None:
            os.close(holder)


def killed_holder_releases(path):
    with opened(path) as other:
        with child(HOLDER, path) as holder:
            if take(other):
                return False
            holder.kill()
            holder.wait(timeout=WAIT_SECONDS)
            return take(other)


def shared_locks_coexist(path):
    with opened(path) as first, opened(path) as second:
        return take(first, fcntl.LOCK_SH) and take(second, fcntl.LOCK_SH)


def exclusive_refused_under_shared(path):
    with opened(path) as first, opened(path) as second:
        return take(first, fcntl.LOCK_SH) and not take(second)


def shared_refused_under_exclusive(path):
    with opened(path) as first, opened(path) as second:
        return take(first) and not take(second, fcntl.LOCK_SH)


PROBES = (second_descriptor_refused, holder_rerequest_stays_exclusive, non_holder_refused,
          other_close_keeps_lock, inherited_descriptor_keeps_lock, killed_holder_releases,
          shared_locks_coexist, exclusive_refused_under_shared, shared_refused_under_exclusive)


def filesystem_type(directory):
    """Only the type, from `mount` output on macOS; 'unknown' when it cannot be told."""
    if platform.system() != "Darwin":
        return "unknown"
    try:
        device = os.stat(directory).st_dev
        table = subprocess.run(["/sbin/mount"], capture_output=True, text=True, timeout=WAIT_SECONDS,
                               check=True).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unknown"
    for line in table.splitlines():
        entry = re.fullmatch(r".+? on (/.*) \(([\w.-]+)[,)].*", line)
        if entry:
            try:
                if os.stat(entry[1]).st_dev == device:  # by device: macOS firmlinks hide the mount point
                    return entry[2]
            except OSError:
                continue
    return "unknown"


def state_device(directory):
    """None when no existing state is elsewhere, else 'DIFFERENT' or 'UNKNOWN'. Never reads contents."""
    device = os.stat(directory).st_dev
    for name in STATE_NAMES:
        try:
            found = os.lstat(os.path.join(directory, name)).st_dev
        except FileNotFoundError:
            continue
        except OSError:
            return "UNKNOWN"
        if found != device:
            return "DIFFERENT"
    return None


def refuse(message):
    print(message, file=sys.stderr)
    return 2


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        return refuse(f"usage: {NAME}.py DIRECTORY")
    directory = arguments[0]
    try:
        if not os.path.isdir(directory):
            return refuse(f"{NAME}: cannot use the directory")
        print(f"operating system: {platform.system()} {platform.release()}")
        print(f"python: {platform.python_version()}")
        print(f"filesystem: {filesystem_type(directory)}")
        elsewhere = state_device(directory)
        if elsewhere:
            print(f"state device: {elsewhere}")
            return 1
        scratch = tempfile.mkdtemp(prefix=PREFIX, dir=directory)
    except OSError:
        return refuse(f"{NAME}: cannot use the directory")
    passed = True
    try:
        for probe in PROBES:
            name = probe.__name__.replace("_", "-")
            try:
                held = probe(os.path.join(scratch, name))
            except Exception:  # an error message could carry a path; the probe is simply not passed
                held = False
            print(f"{name}: {'PASS' if held else 'FAIL'}", flush=True)
            passed = passed and held
    finally:
        try:
            shutil.rmtree(scratch)
        except OSError:
            passed = False
            print(f"{NAME}: a {PREFIX} directory was not removed", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
