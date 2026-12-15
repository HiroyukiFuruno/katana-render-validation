#!/usr/bin/env python3
"""Run a disposable local Cargo check or test with bounded registry reuse."""
import os
from pathlib import Path
import platform
import shutil
import signal
import time
import subprocess
import sys
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "rust-facts"
EXPLICIT = {"RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "CARGO_BUILD_RUSTC_WRAPPER",
            "CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER", "CARGO_BUILD_TARGET"}


def has_config(cwd, home):
    for directory in [home, *(path / ".cargo" for path in (cwd, *cwd.parents))]:
        for name in ("config", "config.toml"):
            file = directory / name
            if file.is_file():
                config = tomllib.loads(file.read_text(encoding="utf-8"))
                if "include" in config or {"rustc-wrapper", "rustc-workspace-wrapper",
                                          "build-dir", "target-dir"} & config.get("build", {}).keys():
                    return True
    return False


def cache_settings(cwd, env):
    if (env.get("WORKSPACE_RUST_CACHE", "1") != "1" or EXPLICIT.intersection(env)
            or any(key.startswith("SCCACHE_") for key in env)):
        return {}
    cargo_home = Path(env.get("CARGO_HOME", Path.home() / ".cargo")).expanduser().resolve()
    if has_config(cwd, cargo_home):
        return {}
    binary = shutil.which("sccache")
    if not binary:
        print("sccache unavailable; running Cargo directly", file=sys.stderr)
        return {}
    cache = Path.home() / ".cache" / "katana" / f"sccache-{sys.platform}-{platform.machine()}"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    return {
        "RUSTC_WRAPPER": str(Path(__file__).with_name("rust-registry-wrapper.sh").resolve()),
        "WORKSPACE_REGISTRY_SRC": str(cargo_home / "registry/src"),
        "WORKSPACE_SCCACHE": binary,
        "SCCACHE_SERVER_UDS": str(cache / "server.sock"),
        "SCCACHE_CONF": os.devnull,
        "SCCACHE_DIR": str(cache / "objects"),
        "SCCACHE_CACHE_SIZE": "4G",
    }


def live_group(group, ps):
    # 終了済みの子孫を PID 1 が回収しない環境でも、ゾンビは待機対象にしない。
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # macOS ではゾンビだけのグループに対する存在確認が EPERM になる。
        pass
    states = subprocess.check_output([ps, "-A", "-o", "pgid=", "-o", "stat="], text=True)
    if not states.strip():
        raise RuntimeError("Cannot verify process groups")
    for line in states.splitlines():
        pgid, state = line.split()
        if int(pgid) == group and not state.startswith("Z"):
            return True
    return False


def run_isolated(command, cwd, env):
    ps, lsof = shutil.which("ps"), shutil.which("lsof")
    if not ps or not lsof:
        raise SystemExit("dev-cargo requires ps and lsof for temporary output cleanup")
    # guard が転送した中断も、Cargo と同じグループの子孫まで届ける。
    child = None
    interrupted = []

    def forward(number, _frame):
        interrupted.append(number)
        if child is not None:
            try:
                os.killpg(child.pid, number)
            except ProcessLookupError:
                pass

    handlers = {n: signal.signal(n, forward) for n in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        directory = Path(tempfile.mkdtemp(prefix="dev-cargo-")).resolve()
        entry = directory.stat()
        env.update(CARGO_TARGET_DIR=str(directory), CARGO_BUILD_TARGET_DIR=str(directory),
                   CARGO_BUILD_BUILD_DIR=str(directory))
        try:
            child = subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True)
        except OSError:
            directory.rmdir()
            raise
        if interrupted:
            forward(interrupted.pop(0), None)
        status = child.wait()
        # Cargo 本体の終了後も build.rs やテストが処理を続ける場合がある。
        while live_group(child.pid, ps):
            time.sleep(0.05)
        if interrupted:
            status = 128 + interrupted[0]
        elif status < 0:
            status = 128 - status
        current = directory.lstat()
        if (current.st_dev, current.st_ino) != (entry.st_dev, entry.st_ino):
            raise RuntimeError(f"Temporary target changed: {directory}")
        check = subprocess.run([lsof, "-t", "+D", str(directory)], capture_output=True)
        if check.returncode != 1 or check.stdout or check.stderr:
            print(f"Temporary target still in use or unverified: {directory}", file=sys.stderr)
            return status or 1
        shutil.rmtree(directory)
        return status
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)



def run(cwd, args):
    if not args or args[0] not in ("check", "test", "clippy", "build"):
        raise SystemExit("usage: python3 scripts/dev-cargo.py {check,test,clippy,build} [options]")
    flags = args[:args.index("--")] if "--" in args else args
    excluded = {"--release", "-r", "--profile", "--target", "--config", "--manifest-path",
                "--target-dir", "--no-run", "--artifact-dir", "--out-dir", "-C"}
    if any(arg.split("=", 1)[0] in excluded for arg in flags):
        raise SystemExit("Use the regular Cargo command for custom outputs or release builds")
    env = os.environ.copy()
    if "CI" in env or any(key in env for key in ("CARGO_TARGET_DIR", "CARGO_BUILD_TARGET_DIR",
                                                 "CARGO_BUILD_BUILD_DIR")):
        raise SystemExit("Use the regular Cargo command for CI or a preconfigured build directory")
    env.update(cache_settings(cwd, env))
    return run_isolated(["cargo", args[0], "--locked", *args[1:]], cwd, env)


if __name__ == "__main__":
    sys.exit(run(PACKAGE, sys.argv[1:]))
