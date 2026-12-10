"""Validate the owner-scoped denominator of reports produced by the LLVM union."""

from __future__ import annotations

from collections.abc import Collection
import posixpath
import re

from native_coverage_result import (
    CoverageResultError,
    JsonObject,
    _array,
    _collected_line_totals,
    _object,
    _require_complete_line_totals,
    _summary_line_counts,
)


def _owner_files(
    report: object, root: str, source_paths: frozenset[str], label: str,
    physical_prefixes: tuple[str, ...] = (),
) -> dict[str, tuple[int, int]]:
    _collected_line_totals(report, label)
    files: dict[str, tuple[int, int]] = {}
    prefix = root + "/"
    for raw_data in _array(_object(report, label)["data"], label):
        data = _object(raw_data, label)
        for raw_file in _array(data.get("files"), f"{label} files"):
            entry = _object(raw_file, f"{label} file")
            name = entry.get("filename")
            if not isinstance(name, str) or not name:
                raise CoverageResultError(f"{label} contains an invalid filename")
            canonical = posixpath.normpath(name)
            if canonical.startswith(physical_prefixes):
                raise CoverageResultError(f"{label} still contains the physical source root")
            if not canonical.startswith(prefix):
                if name.startswith(prefix):
                    raise CoverageResultError(f"{label} has a filename escaping the owner root")
                continue
            relative = canonical[len(prefix):]
            if relative not in source_paths or relative in files:
                raise CoverageResultError(f"{label} has an unexpected or duplicate owner file: {relative}")
            files[relative] = _summary_line_counts(entry.get("summary"), f"{label} {relative}")
    if not any(count for count, _ in files.values()):
        raise CoverageResultError(f"{label} has no mappings from the owner source inventory")
    return files


def validate_dependency_union_report(
    baseline: object,
    dependency: object,
    merged: object,
    *,
    virtual_root: str,
    source_paths: Collection[str],
    owner: str,
    physical_roots: Collection[str] = (),
) -> JsonObject:
    """Apply the existing 100/0 policy to a separately authenticated LLVM union."""
    inventory = frozenset(source_paths)
    if (
        not virtual_root.startswith("/")
        or virtual_root.startswith("//")
        or virtual_root == "/"
        or posixpath.normpath(virtual_root) != virtual_root
        or not inventory
        or any(
            not name.endswith(".rs")
            or name.startswith(("/", "../"))
            or posixpath.normpath(name) != name
            for name in inventory
        )
    ):
        raise CoverageResultError("coverage owner source inventory is not canonical")

    physical_prefixes = tuple(root.rstrip("/") + "/" for root in physical_roots)
    native = _owner_files(baseline, virtual_root, inventory, f"{owner} baseline", physical_prefixes)
    external = _owner_files(dependency, virtual_root, inventory, f"{owner} dependency", physical_prefixes)
    combined = _owner_files(merged, virtual_root, inventory, f"{owner} merged", physical_prefixes)
    if combined.keys() != native.keys() | external.keys():
        raise CoverageResultError(f"{owner} merged report changes the measured file inventory")
    for name, (count, covered) in combined.items():
        for before in (native, external):
            before_count, before_covered = before.get(name, (0, 0))
            if count < before_count or covered < before_covered:
                raise CoverageResultError(f"{owner} merged report drops line mappings for {name}")

    if owner == "katana-svg-engine":
        ignored_paths = frozenset(name for name in inventory if _is_default_llvm_ignored_path(name))
        native = {name: value for name, value in native.items() if name not in ignored_paths}
        external = {name: value for name, value in external.items() if name not in ignored_paths}
        combined = {name: value for name, value in combined.items() if name not in ignored_paths}
        if not combined:
            raise CoverageResultError(f"{owner} has no measured production files after default exclusions")

    count = sum(lines[0] for lines in combined.values())
    covered = sum(lines[1] for lines in combined.values())
    totals: JsonObject = {
        "count": count,
        "covered": covered,
        "unmeasured": count - covered,
        "percent": covered * 100.0 / count,
    }
    _require_complete_line_totals(totals, owner)
    return totals


def _is_default_llvm_ignored_path(name: str) -> bool:
    """Match cargo-llvm-cov 0.9.4's default workspace source exclusions."""
    parts = name.split("/")
    if any(part in {"tests", "examples", "benches"} for part in parts[:-1]):
        return True
    filename = parts[-1]
    return filename == "tests.rs" or re.fullmatch(r"[0-9A-Za-z_-]+[_-]tests\.rs", filename) is not None
