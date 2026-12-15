#!/usr/bin/env python3
"""Run a disposable local Cargo check or test with bounded registry reuse."""
import os
from pathlib import Path
import platform
import shutil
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
        "SCCACHE_CACHE_SIZE": "8G",
    }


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
    # 個別ビルドの出力だけを所有し、別の実行や共有キャッシュの内容には触れない。
    with tempfile.TemporaryDirectory(prefix="dev-cargo-") as scratch:
        env.update(CARGO_TARGET_DIR=scratch, CARGO_BUILD_TARGET_DIR=scratch, CARGO_BUILD_BUILD_DIR=scratch)
        command = ["cargo", args[0], "--locked", *args[1:]]
        return subprocess.call(command, cwd=cwd, env=env)


if __name__ == "__main__":
    sys.exit(run(PACKAGE, sys.argv[1:]))
