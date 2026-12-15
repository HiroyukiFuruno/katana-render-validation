"""Exercise local Cargo output isolation without changing a checkout."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


driver = runpy.run_path(str(Path(__file__).with_name("dev-cargo.py")))


class DevCargoTests(unittest.TestCase):
    def test_preserve_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key in ("RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "SCCACHE_DIR"):
                self.assertEqual(driver["cache_settings"](root, {key: "explicit"}), {})
            (root / ".cargo").mkdir()
            (root / ".cargo/config.toml").write_text('[build]\nrustc-wrapper = "local"\n')
            self.assertEqual(driver["cache_settings"](root, {}), {})

    def test_changed_source_and_failed_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            (root / "src").mkdir()
            (root / "Cargo.toml").write_text('[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n')
            src = root / "src/lib.rs"
            src.write_text('#[test] fn result() { assert_eq!(1,1); }')
            evidence = root / "target/evidence.txt"
            evidence.parent.mkdir()
            evidence.write_text("keep")
            subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
            before = set(root.iterdir())
            old = os.environ.copy()
            try:
                for key in ("CI", "CARGO_TARGET_DIR", "CARGO_BUILD_TARGET_DIR", "CARGO_BUILD_BUILD_DIR"):
                    os.environ.pop(key, None)
                os.environ["WORKSPACE_RUST_CACHE"] = "0"
                os.environ["TMPDIR"] = tmp
                previous = tempfile.tempdir
                tempfile.tempdir = tmp
                for actual, expected in [(1, 0), (2, 101), (1, 0)]:
                    src.write_text(f'#[test] fn result() {{ assert_eq!({actual},1); }}')
                    self.assertEqual(driver["run"](root, ["test", "--offline", "--lib"]), expected)
                    self.assertEqual(set(root.iterdir()), before)
                    self.assertEqual(list(Path(tmp).glob("dev-cargo-*")), [])
                    self.assertEqual(evidence.read_text(), "keep")
            finally:
                tempfile.tempdir = previous
                os.environ.clear()
                os.environ.update(old)


if __name__ == "__main__":
    unittest.main()
