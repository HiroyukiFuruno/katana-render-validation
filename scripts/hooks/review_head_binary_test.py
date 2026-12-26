from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from review_head_binary import require_git, require_github_cli
from review_head_types import ReviewAdmissionError


class GithubCliIdentityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name).resolve()
        self.target = self.root / "candidate"
        self.target.mkdir()
        self.binary = self.root / "gh"
        self.binary.write_bytes(b"trusted executable")
        self.binary.chmod(0o755)
        self.digest = hashlib.sha256(self.binary.read_bytes()).hexdigest()

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_accepts_exact_external_binary(self) -> None:
        require_github_cli(self.binary, self.digest, self.target)
        require_git(self.binary, self.digest, self.target)

    def test_rejects_changed_content_and_wrong_digest(self) -> None:
        with self.assertRaises(ReviewAdmissionError):
            require_github_cli(self.binary, "0" * 64, self.target)
        with self.assertRaises(ReviewAdmissionError):
            require_git(self.binary, "0" * 64, self.target)
        self.binary.write_bytes(b"different executable")
        with self.assertRaises(ReviewAdmissionError):
            require_github_cli(self.binary, self.digest, self.target)

    def test_rejects_candidate_binary_and_relative_path(self) -> None:
        candidate = self.target / "gh"
        candidate.write_bytes(self.binary.read_bytes())
        candidate.chmod(0o755)
        with self.assertRaises(ReviewAdmissionError):
            require_github_cli(candidate, self.digest, self.target)
        with self.assertRaises(ReviewAdmissionError):
            require_github_cli(Path("gh"), self.digest, self.target)

    @unittest.skipIf(os.name == "nt", "POSIX executable permissions and symlinks")
    def test_rejects_symlink_and_non_executable(self) -> None:
        alias = self.root / "alias"
        alias.symlink_to(self.binary)
        with self.assertRaises(ReviewAdmissionError):
            require_github_cli(alias, self.digest, self.target)
        self.binary.chmod(0o644)
        with self.assertRaises(ReviewAdmissionError):
            require_github_cli(self.binary, self.digest, self.target)


if __name__ == "__main__":
    unittest.main()
