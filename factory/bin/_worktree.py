"""Validate and commit a single-issue builder's local worktree changes."""

import fnmatch
import hashlib
import os
import re
import stat
import subprocess
from pathlib import Path

from _nominated_git_guard import check as guard_git

FAILURE_MARKER = "fixture/fail-ci-first-attempt"
FAILURE_MARKER_CONTENT = "Authorized first-attempt CI failure fixture.\n"


class WorktreeError(Exception):
    pass


def git(worktree, *args, allowed=(0,)):
    guard_git(worktree)
    result = subprocess.run(
        ["git", *args], cwd=worktree, capture_output=True, check=False
    )
    if result.returncode not in allowed:
        raise WorktreeError(f"git {args[0]} failed with exit {result.returncode}")
    return result


def text(result):
    return result.stdout.decode("utf-8", errors="strict").strip()


def names(result):
    return {entry.decode("utf-8", errors="strict") for entry in result.stdout.split(b"\0") if entry}


def inspect_worktree(worktree, branch, base, protected_paths):
    """Validate the branch, base, index and changed paths without modifying them."""
    worktree = Path(worktree).resolve(strict=True)
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
        raise WorktreeError("base must be a full commit SHA")
    if not branch:
        raise WorktreeError("branch is required")
    if Path(text(git(worktree, "rev-parse", "--show-toplevel"))).resolve() != worktree:
        raise WorktreeError("worktree must be a repository root")
    if text(git(worktree, "branch", "--show-current")) != branch:
        raise WorktreeError("builder is on a different branch")
    if text(git(worktree, "rev-parse", "HEAD")) != base:
        raise WorktreeError("builder changed the starting commit")
    if git(worktree, "diff", "--cached", "--quiet", allowed=(0, 1)).returncode:
        raise WorktreeError("builder staged changes; runner owns staging")

    changed = names(git(worktree, "diff", "--no-renames", "--name-only", "-z", "HEAD", "--"))
    changed |= names(git(worktree, "ls-files", "--others", "--exclude-standard", "-z"))
    if not changed:
        raise WorktreeError("builder made no committable changes")
    protected = sorted(path for path in changed
                       if any(fnmatch.fnmatch(path, pattern) for pattern in protected_paths))
    if protected:
        raise WorktreeError("builder changed protected paths: " + ", ".join(protected))
    return worktree, changed


def worktree_contents(worktree):
    """Fingerprint worktree content, including ignored files, without following symlinks."""
    digest = hashlib.sha256()

    def add(data):
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)

    try:
        def fail(exc):
            raise exc

        for root, dirs, files in os.walk(worktree, topdown=True, followlinks=False, onerror=fail):
            if Path(root) == worktree:
                dirs[:] = [name for name in dirs if name != ".git"]
            dirs.sort()
            files.sort()
            for name in [*dirs, *files]:
                path = Path(root) / name
                relative = path.relative_to(worktree)
                if relative == Path(".git"):
                    continue
                info = path.lstat()
                if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                    raise WorktreeError("runner checks require a worktree without symlinks or special files")
                add(os.fsencode(str(relative)))
                add(str(stat.S_IMODE(info.st_mode)).encode())
                if stat.S_ISREG(info.st_mode):
                    add(b"file")
                    with path.open("rb") as source:
                        digest.update(info.st_size.to_bytes(8, "big"))
                        while True:
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            digest.update(chunk)
                else:
                    add(b"directory")
    except OSError as exc:
        raise WorktreeError("cannot fingerprint the complete worktree") from exc
    return digest.hexdigest()


def snapshot_worktree(worktree, branch, base, protected_paths):
    worktree, _ = inspect_worktree(worktree, branch, base, protected_paths)
    return worktree_contents(worktree)


def commit_candidate(worktree, branch, base, protected_paths, message, expected_snapshot=None):
    """Commit only the builder's changed paths after verifying the trusted base."""
    if not message.strip() or "\n" in message:
        raise WorktreeError("a one-line commit message is required")
    worktree, changed = inspect_worktree(worktree, branch, base, protected_paths)
    if expected_snapshot is not None and worktree_contents(worktree) != expected_snapshot:
        raise WorktreeError("runner check evidence is stale")

    git(worktree, "--literal-pathspecs", "add", "--all", "--", *sorted(changed))
    if expected_snapshot is not None and worktree_contents(worktree) != expected_snapshot:
        raise WorktreeError("worktree changed during staging; inspect before recovery")
    git(worktree, "commit", "-m", message, "-m",
        "Co-authored-by: Copilot App <223556219+Copilot@users.noreply.github.com>")
    if expected_snapshot is not None and worktree_contents(worktree) != expected_snapshot:
        raise WorktreeError("worktree changed during commit; inspect before recovery")
    head = text(git(worktree, "rev-parse", "HEAD"))
    if head == base or text(git(worktree, "branch", "--show-current")) != branch:
        raise WorktreeError("commit did not remain on the expected branch")
    if git(worktree, "status", "--porcelain", "--untracked-files=all", "-z").stdout:
        raise WorktreeError("commit left the worktree dirty")
    committed = names(git(worktree, "diff", "--no-renames", "--name-only", "-z", base, head, "--"))
    if committed != changed:
        raise WorktreeError("committed paths differ from the validated builder changes")
    return head
