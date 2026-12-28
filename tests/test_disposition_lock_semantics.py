"""Platform flock probes with fabricated files; not application integration tests."""

import fcntl
import os
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


CHILD = (
    "import fcntl, os, sys\n"
    "fd = int(sys.argv[1])\n"
    "os.fstat(fd)\n"
    "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
    "print('READY', flush=True)\n"
    "sys.stdin.read(1)\n"
)


class PlatformLockInheritanceProbeTests(unittest.TestCase):
    def start_child(self, fd):
        child = subprocess.Popen(
            [sys.executable, "-B", "-c", CHILD, str(fd)],
            pass_fds=(fd,),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop_child, child)
        return child

    @staticmethod
    def stop_child(child):
        if child.poll() is None:
            os.kill(child.pid, signal.SIGKILL)
            child.communicate(timeout=10)
        else:
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream is not None and not stream.closed:
                    stream.close()

    def await_child(self, child):
        ready, _, _ = select.select([child.stdout], [], [], 10)
        self.assertTrue(ready)
        self.assertEqual(child.stdout.readline(), "READY\n")

    def test_inherited_descriptor_retains_lock_after_parent_close(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fabricated.lock"
            parent = path.open("w+")
            try:
                fcntl.flock(parent.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                child = self.start_child(parent.fileno())
                self.await_child(child)
                parent.close()
                with path.open("r+") as contender:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    child.communicate(input="x", timeout=10)
                    self.assertEqual(child.returncode, 0)
                    fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                parent.close()

    def test_explicit_parent_unlock_releases_shared_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fabricated.lock"
            with path.open("w+") as parent:
                fcntl.flock(parent.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                child = self.start_child(parent.fileno())
                self.await_child(child)
                with path.open("r+") as contender:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(parent.fileno(), fcntl.LOCK_UN)
                    fcntl.flock(contender.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    child.communicate(input="x", timeout=10)
                    self.assertEqual(child.returncode, 0)


if __name__ == "__main__":
    unittest.main()
