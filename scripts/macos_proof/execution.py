"""Run a fixed local macOS proof command set and retain private raw output."""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
from pathlib import Path
import subprocess
import time


def _inside(root: Path, value: str) -> bool:
    if "://" in value:
        return True
    candidate = value.split("=", 1)[-1] if value.startswith("-") and "=" in value else value
    if not (candidate.startswith("/") or "/" in candidate or candidate.startswith(".")):
        return True
    path = Path(candidate)
    if not path.is_absolute():
        path = root / path
    try:
        path.resolve(strict=False).relative_to(root)
    except ValueError:
        return False
    return True


def _validate(root: Path, output: Path, commands: list[tuple[str, tuple[str, ...]]]) -> list[tuple[str, tuple[str, ...], Path, Path, Path, Path]]:
    if not root.is_dir() or not root.is_absolute() or root.resolve() != root:
        raise ValueError("root must be an existing canonical directory")
    if not output.is_dir() or not output.is_absolute() or output.resolve() != output:
        raise ValueError("output must be an existing canonical directory")
    if not commands:
        raise ValueError("commands must not be empty")
    seen: set[str] = set()
    prepared = []
    for index, (name, argv) in enumerate(commands):
        if not isinstance(name, str) or not name or name in seen or "/" in name or "\\" in name:
            raise ValueError("command labels must be unique and path-free")
        if not argv or any(not isinstance(item, str) or not item for item in argv):
            raise ValueError("command argv must be non-empty strings")
        if any(not _inside(root, item) for item in argv[1:]):
            raise ValueError("command path escapes repository root")
        seen.add(name)
        prefix = f"{index:03d}-{name}"
        paths = tuple(output / f"{prefix}.{suffix}" for suffix in ("argv", "stdout", "stderr", "json"))
        if any(path.exists() or path.is_symlink() for path in paths):
            raise FileExistsError(f"execution output already exists: {prefix}")
        prepared.append((name, argv, *paths))
    manifest = output / "execution.json"
    if manifest.exists() or manifest.is_symlink():
        raise FileExistsError("execution manifest already exists")
    return prepared


def _file_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def run_commands(root: Path, output: Path, commands: list[tuple[str, tuple[str, ...]]], env: dict[str, str],
                 *, after_success: Callable[[str, dict[str, str]], None] | None = None) -> list[dict[str, object]]:
    """Execute commands through rtk proxy and return only successful public summaries."""
    prepared = _validate(root, output, commands)
    if not isinstance(env, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in env.items()):
        raise TypeError("env must contain only string keys and values")
    env = dict(env)
    results: list[dict[str, object]] = []
    for name, argv, argv_path, stdout_path, stderr_path, record_path in prepared:
        started = time.monotonic_ns()
        full_argv = ("rtk", "proxy", *argv)
        with argv_path.open("x", encoding="utf-8") as argv_file:
            argv_file.write(json.dumps(list(full_argv), ensure_ascii=True) + "\n")
        exit_code: int | None = None
        error: BaseException | None = None
        try:
            with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
                process = subprocess.Popen(full_argv, cwd=root, env=dict(env), shell=False, stdout=stdout, stderr=stderr)
                exit_code = process.wait()
        except BaseException as exc:
            error = exc
        elapsed = time.monotonic_ns() - started
        record = {"name": name, "argv": list(full_argv), "exit": exit_code, "elapsed_ns": elapsed}
        with record_path.open("x", encoding="utf-8") as report:
            print(json.dumps(record, ensure_ascii=True), file=report)
        if error is not None:
            raise error
        if exit_code != 0:
            raise subprocess.CalledProcessError(exit_code or 1, full_argv)
        results.append({"name": name, "exit": 0, "stdout": _file_sha(stdout_path), "stderr": _file_sha(stderr_path), "elapsed_ns": elapsed})
        if after_success is not None:
            after_success(name, env)
    manifest = output / "execution.json"
    with manifest.open("x", encoding="utf-8") as report:
        print(json.dumps({"commands": results}, ensure_ascii=True), file=report)
    return results
