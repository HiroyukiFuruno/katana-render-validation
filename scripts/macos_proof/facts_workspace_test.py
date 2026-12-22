import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from facts_workspace import facts_workspace


class FactsWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self._git("init", "-q")
        self._git("config", "user.email", "test@example.invalid")
        self._git("config", "user.name", "Test")
        (self.root / "tracked.txt").write_text("original\n", encoding="utf-8")
        (self.root / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        os.chmod(self.root / "run.sh", 0o755)
        (self.root / "untracked.txt").write_text("ignore\n", encoding="utf-8")
        self._git("add", "tracked.txt", "run.sh")
        self.tree = self._git("write-tree").strip()

    def tearDown(self):
        self.temp.cleanup()

    def _git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(self.root), *args], text=True,
        )

    def test_copies_tracked_only_and_collects_after_context(self):
        with facts_workspace(self.root, self.tree) as workspace:
            self.assertEqual((workspace / "tracked.txt").read_text(), "original\n")
            self.assertTrue((workspace / "run.sh").stat().st_mode & stat.S_IXUSR)
            self.assertFalse((workspace / "untracked.txt").exists())
            held = workspace
        self.assertFalse(held.exists())

    def test_collects_failed_build_and_rejects_changed_staged_input(self):
        with self.assertRaisesRegex(RuntimeError, "build failed"):
            with facts_workspace(self.root, self.tree) as workspace:
                (workspace / "target").mkdir()
                raise RuntimeError("build failed")
        self.assertFalse(workspace.exists())
        with self.assertRaisesRegex(ValueError, "differs from Git tree"):
            with facts_workspace(self.root, self.tree) as workspace:
                (workspace / "tracked.txt").write_text("changed")
        self.assertFalse(workspace.exists())
        self.assertEqual((self.root / "tracked.txt").read_text(), "original\n")

    def test_rejects_modified_content_and_mode(self):
        (self.root / "tracked.txt").write_text("changed\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            with facts_workspace(self.root, self.tree):
                pass
        (self.root / "tracked.txt").write_text("original\n", encoding="utf-8")
        os.chmod(self.root / "run.sh", 0o644)
        with self.assertRaises(ValueError):
            with facts_workspace(self.root, self.tree):
                pass

    def test_rejects_symlink_and_invalid_tree(self):
        (self.root / "tracked.txt").unlink()
        (self.root / "tracked.txt").symlink_to("run.sh")
        with self.assertRaises(ValueError):
            with facts_workspace(self.root, self.tree):
                pass
        with self.assertRaises(ValueError):
            with facts_workspace(self.root, "not-a-tree"):
                pass


if __name__ == "__main__":
    unittest.main()
