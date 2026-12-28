"""Offline tests for single-issue worktree candidate validation."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "factory" / "bin"))

from _worktree import WorktreeError, commit_candidate


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "main"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Factory Test")
        self.git("config", "user.email", "factory-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        hooks = self.repo / "empty-hooks"
        hooks.mkdir()
        self.git("config", "core.hooksPath", str(hooks))
        (self.repo / "source.py").write_text("value = 1\n")
        (self.repo / "protected").mkdir()
        (self.repo / "protected" / "checks.sh").write_text("exit 0\n")
        self.git("add", "source.py", "protected/checks.sh")
        self.git("commit", "-qm", "Baseline")
        self.base = self.git("rev-parse", "HEAD")
        worktree = Path(self.temp.name) / "job"
        self.git("worktree", "add", "-qb", "factory/test", str(worktree), self.base)
        self.repo = worktree

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def commit(self):
        return commit_candidate(self.repo, "factory/test", self.base, ["protected/*"], "Implement feature")

    def test_commits_actual_source_and_test_changes(self):
        (self.repo / "source.py").write_text("value = 2\n")
        (self.repo / "test_source.py").write_text("assert value == 2\n")
        head = self.commit()
        self.assertNotEqual(head, self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(set(self.git("diff", "--name-only", self.base, head).splitlines()),
                         {"source.py", "test_source.py"})
        self.assertIn("Co-authored-by: Copilot App <223556219+Copilot@users.noreply.github.com>",
                      self.git("log", "-1", "--format=%B"))

    def test_refuses_protected_additions_and_deletions(self):
        (self.repo / "protected" / "checks.sh").unlink()
        (self.repo / "protected" / "new.sh").write_text("exit 1\n")
        with self.assertRaisesRegex(WorktreeError, "protected paths"):
            self.commit()
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_refuses_preexisting_stage_and_changed_base(self):
        (self.repo / "source.py").write_text("value = 2\n")
        self.git("add", "source.py")
        with self.assertRaisesRegex(WorktreeError, "runner owns staging"):
            self.commit()
        self.git("commit", "-qm", "Unexpected builder commit")
        with self.assertRaisesRegex(WorktreeError, "starting commit"):
            self.commit()

    def test_refuses_empty_or_wrong_branch(self):
        with self.assertRaisesRegex(WorktreeError, "no committable changes"):
            self.commit()
        self.git("switch", "-qc", "other")
        with self.assertRaisesRegex(WorktreeError, "different branch"):
            self.commit()


if __name__ == "__main__":
    unittest.main()
