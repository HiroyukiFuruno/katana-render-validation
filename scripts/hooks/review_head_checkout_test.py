from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from review_head_checkout import require_checkout
from review_head_types import ReviewAdmissionError

GIT = Path(shutil.which("git") or "").resolve(strict=True)


def git(root: Path, *arguments: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *arguments], text=True).strip()


class ReviewCheckoutTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        git(self.root, "config", "user.email", "test@example.com")
        git(self.root, "config", "user.name", "Test")
        git(self.root, "config", "commit.gpgsign", "false")
        self.file = self.root / "worker.py"
        self.file.write_text("original\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "initial")
        git(self.root, "remote", "add", "origin", "https://github.com/owner/repo.git")
        self.head = git(self.root, "rev-parse", "HEAD")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_matches_reviewed_repo_and_head(self) -> None:
        require_checkout(self.root, self.head, "owner/repo", git_executable=GIT)
        self.assertEqual(require_checkout(self.root, self.head, "owner/repo", git_executable=GIT, verify_source=True), 1)
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(self.root, "a" * 40, "owner/repo", git_executable=GIT)
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(self.root, self.head, "owner/other", git_executable=GIT)

    def test_rejects_dirty_and_untracked_files(self) -> None:
        self.file.write_text("changed\n")
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(self.root, self.head, git_executable=GIT)
        self.file.write_text("original\n")
        extra = self.root / "untracked"
        extra.write_text("extra")
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(self.root, self.head, git_executable=GIT)

    def test_rejects_hidden_index_flags_and_replacement_refs(self) -> None:
        for flag, undo in (("--assume-unchanged", "--no-assume-unchanged"),
                           ("--skip-worktree", "--no-skip-worktree")):
            git(self.root, "update-index", flag, "worker.py")
            with self.subTest(flag=flag), self.assertRaises(ReviewAdmissionError):
                require_checkout(self.root, self.head, git_executable=GIT)
            git(self.root, "update-index", undo, "worker.py")
        git(self.root, "update-ref", "refs/replace/" + self.head, self.head)
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(self.root, self.head, git_executable=GIT)

    def test_rejects_non_github_remote_and_nested_directory(self) -> None:
        git(self.root, "remote", "set-url", "origin", "https://example.com/owner/repo.git")
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(self.root, self.head, git_executable=GIT)
        nested = self.root / "nested"
        nested.mkdir()
        with self.assertRaises(ReviewAdmissionError):
            require_checkout(nested, self.head, git_executable=GIT)

    @unittest.skipIf(os.name == "nt", "POSIX fake executable fixture")
    def test_candidate_path_cannot_replace_trusted_git(self) -> None:
        trusted = Path(shutil.which("git") or "").resolve(strict=True)
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / "git"
            marker = Path(directory) / "invoked"
            fake.write_text(f"#!/bin/sh\ntouch '{marker}'\necho spoofed\n")
            fake.chmod(0o755)
            with patch.dict(os.environ, {"PATH": directory + os.pathsep + os.environ.get("PATH", "")}):
                require_checkout(self.root, self.head, "owner/repo", git_executable=trusted)
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
