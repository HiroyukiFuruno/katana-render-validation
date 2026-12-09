from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os
import subprocess

from coverage_cargo_subcommand import inspect_cargo_subcommand


class CargoSubcommandTests(TestCase):
    def test_cargo_home_precedence_respects_an_explicit_path_entry(self) -> None:
        with TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            home = repo / "cargo-home/bin/cargo-nextest"
            from_path = repo / "bin/cargo-nextest"
            for executable in (home, from_path):
                executable.parent.mkdir(parents=True)
                executable.write_text("#!/bin/sh\n", encoding="utf-8")
                executable.chmod(0o755)

            result = subprocess.CompletedProcess([], 0, "cargo-nextest 1.2.3", "")
            for path, expected in (("bin", home), (os.pathsep.join(("bin", str(home.parent))), from_path)):
                with self.subTest(path=path), patch.dict(os.environ, {"CARGO_HOME": "cargo-home", "PATH": path}), \
                     patch("coverage_cargo_subcommand.subprocess.run", return_value=result) as run:
                    self.assertEqual(inspect_cargo_subcommand("nextest", repo, timeout=10), (expected, result))
                    run.assert_called_once_with(["cargo", "nextest", "--version"], cwd=repo, text=True,
                                                capture_output=True, check=False, timeout=10)

    def test_successful_alias_cannot_replace_the_external_subcommand(self) -> None:
        with TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            tool = repo / "bin/cargo-llvm-cov"
            tool.parent.mkdir()
            tool.write_text("#!/bin/sh\n", encoding="utf-8")
            tool.chmod(0o755)
            result = subprocess.CompletedProcess([], 0, "same version 1.2.3",
                                                  "user-defined alias `llvm-cov` is shadowing an external subcommand")
            with patch.dict(os.environ, {"CARGO_HOME": str(repo), "PATH": "bin"}), \
                 patch("coverage_cargo_subcommand.subprocess.run", return_value=result):
                with self.assertRaisesRegex(ValueError, "did not execute"):
                    inspect_cargo_subcommand("llvm-cov", repo, timeout=10)
