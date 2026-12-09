from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
FIXTURE_MANIFEST = """\
[package]
name = "katana-svg-engine"
version = "0.1.0"
edition = "2024"

[workspace]

[profile.krr-coverage]
inherits = "dev"
debug = 0
incremental = false
"""
FIXTURE_SOURCE = """\
pub fn value() -> u8 {
    3
}

#[cfg(test)]
#[test]
fn checks_value() {
    assert_eq!(value(), 3);
}
"""


class InstalledOwnerCoverageTests(unittest.TestCase):
    def test_installed_runner_and_validator_enforce_the_same_coverage_policy(self) -> None:
        with tempfile.TemporaryDirectory(prefix="krr-nextest-owner-") as temporary:
            root = Path(temporary).resolve()
            installed = root / "node_modules/katana-render-validation/scripts"
            shutil.copytree(REPO / "scripts", installed,
                            ignore=shutil.ignore_patterns("__pycache__"))
            baseline = Path(os.environ.get("KATANA_VALIDATION_BASELINE", str(REPO)))
            reference = Path("scripts/build/capacity-reference.json")
            (root / reference).parent.mkdir(parents=True)
            shutil.copyfile(baseline / reference, root / reference)
            (root / "src").mkdir()
            (root / "src/lib.rs").write_text(FIXTURE_SOURCE, encoding="utf-8")
            (root / "Cargo.toml").write_text(FIXTURE_MANIFEST, encoding="utf-8")
            (root / ".gitignore").write_text("/target/\n/tmp/\n/node_modules/\n", encoding="utf-8")
            env = dict(os.environ, CARGO_HOME=str(root / "tmp/cargo-home"), TEST_THREADS="2")

            def run(*argv: str) -> str:
                result = subprocess.run(argv, cwd=root, env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            run("git", "init", "--quiet")
            run("cargo", "generate-lockfile", "--offline")
            run("git", "add", ".gitignore", "Cargo.toml", "Cargo.lock", str(reference), "src/lib.rs")
            owner = ["--repo", str(root), "--owner", "svg"]
            release = installed / "release"
            run(sys.executable, str(release / "native_nextest_root_coverage.py"), *owner)
            receipt = run(sys.executable, str(release / "native_coverage_result_cli.py"),
                          *owner, "local-validate", "--producer", "root")
            self.assertIs(json.loads(receipt)["valid"], True)
            wrong_owner = [sys.executable, str(release / "native_coverage_result_cli.py"),
                           "--repo", str(root), "--owner", "js", "local-validate", "--producer", "root"]
            rejected = subprocess.run(wrong_owner, cwd=root, env=env, text=True, capture_output=True)
            self.assertEqual(rejected.returncode, 1)
            self.assertEqual(json.loads(rejected.stdout)["failure"], "invalid-collection")
