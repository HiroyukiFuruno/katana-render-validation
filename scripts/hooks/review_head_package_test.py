from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_head_origin_test import tool_digest
from review_head_package import package_tool
from review_head_trusted_runner import MODULES, measure_tool


class ReviewToolPackageTest(unittest.TestCase):
    def test_creates_only_expected_modules_in_external_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target, output = root / "candidate", root / "tool"
            target.mkdir()
            digest = package_tool(Path(__file__).resolve().parent, target, output)
            self.assertEqual(digest, tool_digest())
            self.assertEqual({item.name for item in output.iterdir()}, {name + ".py" for name in MODULES})
            self.assertEqual(measure_tool(output, target, digest, 1), digest)
            with self.assertRaises(FileExistsError):
                package_tool(Path(__file__).resolve().parent, target, output)

    def test_rejects_candidate_containment_and_cleans_failed_package(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target, source = root / "candidate", root / "source"
            target.mkdir()
            source.mkdir()
            with self.assertRaises(ValueError):
                package_tool(Path(__file__).resolve().parent, target, target / "tool")
            output = root / "tool"
            with self.assertRaises(FileNotFoundError):
                package_tool(source, target, output)
            self.assertFalse(output.exists())

    def test_external_runner_rejects_non_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target, output = root / "candidate", root / "tool"
            target.mkdir()
            digest = package_tool(Path(__file__).resolve().parent, target, output)
            executable = Path(sys.executable).resolve(strict=True)
            executable_sha = hashlib.sha256(executable.read_bytes()).hexdigest()
            result = subprocess.run(
                [str(executable), "-I", "-B", str(output / "review_head_trusted_runner.py"),
                 "--repository-id", "7", "--pull-request", "9", "--base-sha", "a" * 40,
                 "--head-sha", "b" * 40, "--purpose", "validation", "--target-root", str(target),
                 "--tool-source-sha256", digest, "--github-cli", str(executable),
                 "--github-cli-sha256", executable_sha, "--git-executable", str(executable),
                 "--git-sha256", executable_sha],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("review admission failed", result.stderr)


if __name__ == "__main__":
    unittest.main()
