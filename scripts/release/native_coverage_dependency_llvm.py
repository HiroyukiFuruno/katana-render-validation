#!/usr/bin/env python3
"""Run a source-bound LLVM profdata merge and coverage export."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


class DependencyCoverageError(ValueError):
    """Raised when the dependency coverage inputs or LLVM output are untrusted."""


@dataclass(frozen=True)
class FileBinding:
    path: Path
    digest: str
    stamp: tuple[int, int, int, int, int, int]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_stamp(path: Path, label: str) -> tuple[int, int, int, int, int, int]:
    if not path.is_absolute():
        raise DependencyCoverageError(f"{label} must be an absolute path")
    absolute = path
    try:
        metadata = absolute.lstat()
    except OSError as error:
        raise DependencyCoverageError(f"{label} is unavailable") from error
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise DependencyCoverageError(f"{label} must be a regular non-symlink file")
    try:
        if absolute.resolve(strict=True) != absolute:
            raise DependencyCoverageError(f"{label} must be canonical")
        cursor = Path(absolute.anchor)
        for part in absolute.relative_to(cursor).parts[:-1]:
            cursor /= part
            if stat.S_ISLNK(cursor.lstat().st_mode):
                raise DependencyCoverageError(f"{label} contains a symlink parent")
    except OSError as error:
        raise DependencyCoverageError(f"{label} canonical path is unavailable") from error
    return (metadata.st_dev, metadata.st_ino, metadata.st_mode, metadata.st_size,
            metadata.st_mtime_ns, metadata.st_ctime_ns)


def _bound_file(spec: str, label: str) -> FileBinding:
    path_text, separator, expected = spec.rpartition("=")
    if not separator or not path_text or len(expected) != 64:
        raise DependencyCoverageError(f"{label} must be PATH=sha256")
    if any(character not in "0123456789abcdef" for character in expected):
        raise DependencyCoverageError(f"{label} SHA-256 is invalid")
    path = Path(path_text)
    stamp = _file_stamp(path, label)
    try:
        actual = _sha256(path)
    except OSError as error:
        raise DependencyCoverageError(f"{label} cannot be read") from error
    if actual != expected or _file_stamp(path, label) != stamp:
        raise DependencyCoverageError(f"{label} SHA-256 differs from its binding")
    return FileBinding(path, expected, stamp)


def _verify_stable(files: Sequence[FileBinding]) -> None:
    for entry in files:
        if _bound_file(f"{entry.path}={entry.digest}", "bound input") != entry:
            raise DependencyCoverageError("bound input identity changed during LLVM execution")


def _record(output: Path, name: str, data: bytes) -> None:
    path = output / name
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as destination:
            destination.write(data)
    except OSError as error:
        raise DependencyCoverageError(f"coverage execution record already exists or cannot be written: {name}") from error


def _run_recorded(command: list[str], cwd: Path, label: str, output: Path, stem: str) -> Path:
    _record(output, f"{stem}.argv.json", json.dumps(command, ensure_ascii=True, separators=(",", ":")).encode())
    stdout = output / f"{stem}.stdout"
    stderr = output / f"{stem}.stderr"
    try:
        with stdout.open("xb") as out, stderr.open("xb") as err:
            result = subprocess.run(command, cwd=cwd, stdout=out, stderr=err, check=False)
    except OSError as error:
        raise DependencyCoverageError(f"{label} could not be started") from error
    _record(output, f"{stem}.exit", str(result.returncode).encode())
    if result.returncode != 0:
        raise DependencyCoverageError(f"{label} failed with exit {result.returncode}")
    if stderr.stat().st_size:
        raise DependencyCoverageError(f"{label} emitted diagnostics")
    return stdout


def merge_and_export(
    *,
    profdata: Sequence[str],
    binary: str | Sequence[str],
    objects: Sequence[str] = (),
    llvm_profdata: str,
    llvm_cov: str,
    output_dir: Path,
) -> dict[str, object]:
    """Merge bound profraw/profdata files and export a bounded LLVM JSON report."""
    if not profdata:
        raise DependencyCoverageError("at least one profdata input is required")
    if not output_dir.is_absolute():
        raise DependencyCoverageError("output directory must be an absolute path")
    output = output_dir
    try:
        output_stat = output.lstat()
    except OSError as error:
        raise DependencyCoverageError("output directory is unavailable") from error
    if stat.S_ISLNK(output_stat.st_mode) or not stat.S_ISDIR(output_stat.st_mode):
        raise DependencyCoverageError("output directory must be a real directory")
    if output.resolve(strict=True) != output:
        raise DependencyCoverageError("output directory must be canonical")

    inputs = [_bound_file(spec, "profdata input") for spec in profdata]
    binaries = [binary] if isinstance(binary, str) else list(binary)
    if not binaries:
        raise DependencyCoverageError("at least one coverage binary is required")
    binary_bindings = [_bound_file(spec, "coverage binary") for spec in [*binaries, *objects]]
    profdata_tool = _bound_file(llvm_profdata, "llvm-profdata")
    cov_tool = _bound_file(llvm_cov, "llvm-cov")
    all_bound = [*inputs, *binary_bindings, profdata_tool, cov_tool]
    if len({entry.stamp[:2] for entry in all_bound}) != len(all_bound):
        raise DependencyCoverageError("duplicate bound input identity")
    if len({entry.digest for entry in inputs}) != len(inputs):
        raise DependencyCoverageError("duplicate profdata input digest")
    merged = output / "merged.profdata"
    record_names = [
        "llvm-profdata-merge.argv.json", "llvm-profdata-merge.stdout", "llvm-profdata-merge.stderr",
        "llvm-profdata-merge.exit", "llvm-cov-export.argv.json", "llvm-cov-export.stdout",
        "llvm-cov-export.stderr", "llvm-cov-export.exit",
    ]
    if any(os.path.lexists(path) for path in (merged, *(output / name for name in record_names))):
        raise DependencyCoverageError("output file already exists")
    merge_command = [str(profdata_tool.path), "merge", "-sparse", *(str(entry.path) for entry in inputs), "-o", str(merged)]
    _run_recorded(merge_command, output, "llvm-profdata merge", output, "llvm-profdata-merge")
    _verify_stable(all_bound)
    if not merged.is_file() or merged.is_symlink() or merged.stat().st_size <= 0:
        raise DependencyCoverageError("llvm-profdata produced no valid merged profile")
    merged_digest = _sha256(merged)
    merged_binding = _bound_file(f"{merged}={merged_digest}", "merged profile")
    export_command = [str(cov_tool.path), "export", str(binary_bindings[0].path)]
    for binding in binary_bindings[1:]:
        export_command.extend(["--object", str(binding.path)])
    export_command.extend(["-instr-profile", str(merged)])
    export = _run_recorded(export_command, output, "llvm-cov export", output, "llvm-cov-export")
    _verify_stable([*all_bound, merged_binding])
    try:
        with export.open("rb") as source:
            payload = json.load(source)
    except json.JSONDecodeError as error:
        raise DependencyCoverageError("llvm-cov export was not valid JSON") from error
    if not isinstance(payload, dict) or payload.get("type") != "llvm.coverage.json.export":
        raise DependencyCoverageError("llvm-cov export schema is invalid")
    return {"schema": "krr-native-dependency-llvm-export-v1", "merged": str(merged), "export": str(export)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--profdata", action="append", required=True)
    parser.add_argument("--binary", action="append", required=True)
    parser.add_argument("--object", action="append", default=[])
    parser.add_argument("--llvm-profdata", required=True)
    parser.add_argument("--llvm-cov", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(merge_and_export(**vars(args)), sort_keys=True))
        return 0
    except DependencyCoverageError as error:
        print(f"dependency LLVM coverage: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
