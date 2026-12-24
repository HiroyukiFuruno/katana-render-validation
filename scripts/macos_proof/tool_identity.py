"""Identify compilers and tools before and after a local validation run."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from java_runtime import java_runtime_identity
from plan import Plan


def rust_environment(plan: Plan, env: dict[str, str]) -> dict[str, str]:
    # 一時ディレクトリに移動しても、手順で検証したRustupの版を使う。
    tools = dict(plan.tools)
    if "rustc" not in tools and "cargo" not in tools:
        return env
    if not tools.get("rustc") or tools["rustc"] != tools.get("cargo"):
        raise ValueError("validation requires one Rust toolchain")
    return dict(env, RUSTUP_TOOLCHAIN=tools["rustc"])


def tool_identity(plan: Plan, env: dict[str, str]) -> str:
    observed = {}
    for name, expected in plan.tools:
        program = shutil.which(name, path=env["PATH"])
        if not program:
            raise ValueError("missing tool " + name)
        command = [program, "-vV" if name == "rustc" else "--version"]
        if name == "cargo-llvm-cov":
            command.insert(1, "llvm-cov")
        raw = subprocess.check_output(command, text=True, env=env, timeout=30)
        actual = raw.split()[{"bun": 0, "node": 0, "magick": 2, "bash": 3}.get(name, 1)]
        if not (actual.startswith(expected) if expected.endswith(".") else actual == expected):
            raise ValueError("version mismatch for " + name)
        if name == "rustc" and "host: aarch64-apple-darwin" not in raw.splitlines():
            raise ValueError("Rust compiler is not native Apple Silicon")
        if name == "java":
            if "Temurin" not in raw:
                raise ValueError("Temurin is required")
            observed[name] = (raw, java_runtime_identity(env))
            continue
        with Path(program).open("rb") as src:
            observed[name] = (raw, hashlib.file_digest(src, "sha256").hexdigest())
    return hashlib.sha256(json.dumps(observed, sort_keys=True).encode()).hexdigest()
