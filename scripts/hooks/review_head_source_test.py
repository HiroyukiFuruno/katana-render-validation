from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from review_head_checkout import _git
from review_head_source import verify_tracked_tree
from review_head_types import ReviewAdmissionError

GIT = Path(shutil.which("git") or "").resolve(strict=True)


def git(root: Path, *arguments: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *arguments], text=True).strip()


class ReviewSourceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        git(self.root, "config", "user.email", "test@example.com")
        git(self.root, "config", "user.name", "Test")
        git(self.root, "config", "commit.gpgsign", "false")
        self.file = self.root / "worker.py"
        self.file.write_bytes(b"original\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "initial")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.tree = _git(self.root, GIT, "ls-tree", "-r", "-z", self.head)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_exact_tree_and_changed_file(self) -> None:
        self.assertEqual(verify_tracked_tree(self.root, self.tree), 1)
        self.file.write_bytes(b"changed!\n")
        with self.assertRaises(ReviewAdmissionError):
            verify_tracked_tree(self.root, self.tree)

    def test_rejects_incomplete_duplicate_and_escaping_tree(self) -> None:
        for tree in (b"", self.tree[:-1], self.tree + self.tree,
                     b"100644 blob " + b"a" * 40 + b"\t../escape\0"):
            with self.subTest(tree=tree), self.assertRaises(ReviewAdmissionError):
                verify_tracked_tree(self.root, tree)

    @unittest.skipIf(os.name == "nt", "Windows does not preserve POSIX executable mode")
    def test_rejects_changed_executable_mode(self) -> None:
        self.file.chmod(0o755)
        with self.assertRaises(ReviewAdmissionError):
            verify_tracked_tree(self.root, self.tree)

    @unittest.skipIf(os.name == "nt", "creating symlinks may require Windows privileges")
    def test_symlink_blob_and_retarget(self) -> None:
        link = self.root / "link"
        link.symlink_to("worker.py")
        git(self.root, "add", "link")
        git(self.root, "commit", "-qm", "link")
        head = git(self.root, "rev-parse", "HEAD")
        tree = _git(self.root, GIT, "ls-tree", "-r", "-z", head)
        self.assertEqual(verify_tracked_tree(self.root, tree), 2)
        link.unlink()
        link.symlink_to("other")
        with self.assertRaises(ReviewAdmissionError):
            verify_tracked_tree(self.root, tree)


if __name__ == "__main__":
    unittest.main()
