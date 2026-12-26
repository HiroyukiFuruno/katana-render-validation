from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import MagicMock, patch

import review_head_trusted_runner as runner
from review_head_origin_test import tool_digest


class IsolatedFlags:
    isolated = 1

    def __init__(self, original: object) -> None:
        self.original = original

    def __getattr__(self, name: str) -> object:
        return cast(object, getattr(self.original, name))


class TrustedRunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name).resolve()
        self.tool, self.target = root / "tool", root / "target"
        self.tool.mkdir()
        self.target.mkdir()
        source = Path(__file__).resolve().parent
        for name in runner.MODULES:
            (self.tool / (name + ".py")).write_bytes((source / (name + ".py")).read_bytes())
        self.digest = tool_digest()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_exact_tool_and_rejects_extra_or_modified_files(self) -> None:
        self.assertEqual(runner.measure_tool(self.tool, self.target, self.digest, 1), self.digest)
        extra = self.tool / "hashlib.py"
        extra.write_text("unexpected")
        with self.assertRaises(ValueError):
            runner.measure_tool(self.tool, self.target, self.digest, 1)
        extra.unlink()
        (self.tool / "review_head_formal.py").write_text("changed")
        with self.assertRaises(ValueError):
            runner.measure_tool(self.tool, self.target, self.digest, 1)

    def test_rejects_candidate_inside_tool_or_unisolated_execution(self) -> None:
        with self.assertRaises(ValueError):
            runner.measure_tool(self.tool, self.tool.parent, self.digest, 1)
        with self.assertRaises(ValueError):
            runner.measure_tool(self.tool, self.target, self.digest, 0)

    def test_runner_checks_verified_result(self) -> None:
        head, base = "a" * 40, "b" * 40
        result: dict[str, object] = {"repositoryId": 7, "repository": "owner/repo", "pullRequest": 9,
                                    "baseSha": base, "headSha": head, "purpose": "validation",
                                    "reviewSnapshotSha256": "c" * 64, "toolSourceSha256": self.digest,
                                    "reviewComplete": True, "unresolvedThreads": 0, "changesRequested": 0,
                                    "verifiedSourceFiles": 1, "githubCliSha256": "d" * 64, "gitSha256": "e" * 64,
                                    "ignoredInputsVerified": False}
        argv = ["runner", "--repository-id", "7", "--pull-request", "9", "--base-sha", base,
                "--head-sha", head, "--purpose", "validation", "--target-root", str(self.target),
                "--tool-source-sha256", self.digest, "--github-cli", "/trusted/gh",
                "--github-cli-sha256", "d" * 64, "--git-executable", "/trusted/git", "--git-sha256", "e" * 64]
        cli = MagicMock()
        cli.verify.return_value = result
        output = io.StringIO()
        with (patch.object(sys, "argv", argv), patch.object(sys, "flags", IsolatedFlags(sys.flags)),
              patch.object(runner, "__file__", str(self.tool / "review_head_trusted_runner.py")),
              patch.object(runner, "_load_verified_cli", return_value=cli) as loader,
              contextlib.redirect_stdout(output)):
            self.assertEqual(runner.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), result)
        loader.assert_called_once()
        cli.verify.assert_called_once()
        cli.require_checkout.assert_called_once_with(self.target, head, "owner/repo", git_executable=Path("/trusted/git"))
        cli.verify.return_value = {**result, "headSha": "d" * 40}
        errors = io.StringIO()
        with (patch.object(sys, "argv", argv), patch.object(sys, "flags", IsolatedFlags(sys.flags)),
              patch.object(runner, "__file__", str(self.tool / "review_head_trusted_runner.py")),
              patch.object(runner, "_load_verified_cli", return_value=cli), contextlib.redirect_stderr(errors)):
            self.assertEqual(runner.main(), 1)
        self.assertIn("review admission failed", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
