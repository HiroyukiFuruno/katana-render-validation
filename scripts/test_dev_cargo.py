"""Exercise local Cargo output isolation without changing a checkout."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


driver = runpy.run_path(str(Path(__file__).with_name("dev-cargo.py")))


class DevCargoTests(unittest.TestCase):
    def test_missing_cleanup_tools_fail_before_build(self):
        import shutil
        from unittest.mock import patch

        ps = shutil.which("ps")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PATH": tmp}):
            Path(tmp, "ps").symlink_to(ps)
            with self.assertRaisesRegex(SystemExit, "requires ps and lsof"):
                driver["run_isolated"](["cargo", "build"], Path(tmp), os.environ.copy())
            self.assertEqual([Path(tmp, "ps")], list(Path(tmp).iterdir()))

    @unittest.skipUnless(hasattr(os, "WNOWAIT"), "waitid with WNOWAIT required")
    def test_exited_group_is_not_live(self):
        import shutil
        import sys

        ps = shutil.which("ps")
        with subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True) as child:
            os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
            self.assertFalse(driver["live_group"](child.pid, ps))

    @unittest.skipUnless(os.name == "posix", "POSIX signals")
    def test_interrupt_preserves_live_target(self):
        import signal
        self.check_interruption(signal.SIGINT)

    def test_hangup_preserves_live_target(self):
        import signal
        self.check_interruption(signal.SIGHUP)

    def check_interruption(self, number):
        import sys
        import time

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "src").mkdir()
            (root / "Cargo.toml").write_text('[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n')
            (root / "src/main.rs").write_text("fn main() {}")
            (root / "build.rs").write_text("""
use std::{env, fs, path::Path, thread, time::Duration};
extern "C" { fn signal(sig: i32, handler: usize) -> usize; }
fn main() {
    unsafe { signal(2, 1); signal(1, 1); }
    let target = env::var("CARGO_TARGET_DIR").unwrap();
    fs::write("ready", &target).unwrap();
    for _ in 0..1000 {
        if Path::new("finish").exists() { break; }
        thread::sleep(Duration::from_millis(20));
    }
    fs::write("result", if Path::new(&target).exists() { "kept" } else { "lost" }).unwrap();
}
""")
            env = os.environ.copy()
            for key in ("CI", "CARGO_TARGET_DIR", "CARGO_BUILD_TARGET_DIR", "CARGO_BUILD_BUILD_DIR"):
                env.pop(key, None)
            env.update(TMPDIR=tmp, WORKSPACE_RUST_CACHE="0")
            subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, env=env, check=True)
            runner = ("import pathlib, runpy, sys; "
                      "sys.exit(runpy.run_path(sys.argv[1])['run'](pathlib.Path.cwd(), sys.argv[2:]))")
            script = str(Path(__file__).with_name("dev-cargo.py").resolve())
            process = subprocess.Popen([sys.executable, "-B", "-c", runner, script, "build", "--offline"],
                                       cwd=root, env=env, start_new_session=True)
            try:
                deadline = time.monotonic() + 45
                while not (root / "ready").exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue((root / "ready").exists())
                target = Path((root / "ready").read_text())
                os.killpg(process.pid, number)
                with self.assertRaises(subprocess.TimeoutExpired):
                    process.wait(timeout=1)
                self.assertTrue(target.is_dir())
            finally:
                (root / "finish").touch()
                status = process.wait(timeout=30)
            self.assertEqual(128 + number, status)
            self.assertEqual("kept", (root / "result").read_text())
            self.assertFalse(target.exists())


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
