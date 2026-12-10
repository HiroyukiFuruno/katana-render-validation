"""Match the instrumented library units reported by two real Cargo builds."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tomllib
from typing import cast

from native_coverage_dependency_llvm import FileBinding, _file_stamp, _verify_stable
from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_coverage_result import JsonObject
from native_coverage_target_cfg import CargoTargetCfg


class CargoCoverageArtifactError(ValueError):
    """Raised when the measured Cargo library unit is missing or differs by owner."""


@dataclass(frozen=True)
class LibraryCompilation:
    target: str
    features: tuple[str, ...]
    opt_level: str
    debuginfo: str | int | None
    debug_assertions: bool
    overflow_checks: bool


def _object(value: object, label: str) -> JsonObject:
    if not isinstance(value, dict):
        raise CargoCoverageArtifactError(f"invalid {label}")
    return cast(JsonObject, value)


def _unique_fields(pairs: list[tuple[str, object]]) -> JsonObject:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise CargoCoverageArtifactError("Cargo output contains duplicate JSON fields")
    return fields


def _load_object(raw: str, label: str) -> JsonObject:
    try:
        return _object(json.loads(raw, object_pairs_hook=_unique_fields), label)
    except json.JSONDecodeError as error:
        raise CargoCoverageArtifactError(f"invalid {label} JSON") from error


def _package(
    metadata: JsonObject, name: str, version: str, manifest: Path, source: str | None,
    *, select_by_identity: bool = False,
) -> JsonObject:
    packages = metadata.get("packages")
    if not isinstance(packages, list) or any(not isinstance(row, dict) for row in packages):
        raise CargoCoverageArtifactError("invalid Cargo packages")
    matches = [row for row in packages if (row.get("name"), row.get("version")) == (name, version)]
    if select_by_identity:
        matches = [row for row in matches
                   if row.get("source") == source and row.get("manifest_path") == str(manifest)]
    if len(matches) != 1:
        raise CargoCoverageArtifactError("measured Cargo package is not unique")
    package = matches[0]
    if (package.get("source") != source or package.get("manifest_path") != str(manifest)
            or not isinstance(package.get("id"), str) or not package["id"]):
        raise CargoCoverageArtifactError("measured Cargo package origin differs")
    return package


def _library(package: JsonObject, manifest: Path) -> JsonObject:
    targets = package.get("targets")
    if not isinstance(targets, list) or any(not isinstance(target, dict) for target in targets):
        raise CargoCoverageArtifactError("invalid Cargo targets")
    libraries = [target for target in targets if target.get("kind") == ["lib"]]
    if len(libraries) != 1:
        raise CargoCoverageArtifactError("measured Cargo library target is not unique")
    library = libraries[0]
    source = library.get("src_path")
    if (not isinstance(source, str) or not Path(source).is_relative_to(manifest.parent)
            or not isinstance(library.get("name"), str)):
        raise CargoCoverageArtifactError("library target is outside the admitted source")
    return library


def _compiled_library(events: FileBinding, package: JsonObject, library: JsonObject) -> JsonObject:
    artifact = None
    finished = False
    with events.path.open(encoding="utf-8") as records:
        for line in records:
            if not line.strip():
                continue
            row = _load_object(line, "Cargo build event")
            if finished:
                raise CargoCoverageArtifactError("Cargo output continues after the terminal build event")
            if row.get("reason") == "build-finished":
                if row.get("success") is not True:
                    raise CargoCoverageArtifactError("Cargo build did not finish successfully")
                finished = True
            if row.get("reason") != "compiler-artifact" or row.get("package_id") != package["id"]:
                continue
            if row.get("target") != library:
                continue
            profile = _object(row.get("profile"), "Cargo profile")
            if profile.get("test") is True:
                continue
            if artifact is not None or profile.get("test") is not False:
                raise CargoCoverageArtifactError("production library artifact is ambiguous")
            artifact = row
    if artifact is None or not finished:
        raise CargoCoverageArtifactError("production library artifact or terminal build event is absent")
    return artifact


def read_library_compilation(
    *, metadata: FileBinding, events: FileBinding, manifest: Path,
    package: str, version: str, target: str, output_root: Path, registry_dependency: bool,
    explicit_target: bool = True, select_by_identity: bool = False,
) -> LibraryCompilation:
    """Read Cargo's selected production unit from an exact captured invocation."""
    if re.fullmatch(r"[a-zA-Z0-9_]+(?:-[a-zA-Z0-9_]+)+", target) is None:
        raise CargoCoverageArtifactError("invalid measured Rust target")
    if (not manifest.is_absolute() or manifest.resolve(strict=True) != manifest
            or not manifest.is_file() or manifest.name != "Cargo.toml"
            or not output_root.is_absolute() or output_root.resolve(strict=True) != output_root):
        raise CargoCoverageArtifactError("Cargo compile input paths are not canonical")
    _verify_stable((metadata, events))
    source = CRATES_IO_SOURCE if registry_dependency else None
    package_data = _package(_load_object(metadata.path.read_text(encoding="utf-8"), "Cargo metadata"),
                            package, version, manifest, source, select_by_identity=select_by_identity)
    artifact = _compiled_library(events, package_data, _library(package_data, manifest))
    if artifact.get("manifest_path") != str(manifest) or artifact.get("executable") is not None:
        raise CargoCoverageArtifactError("Cargo artifact is not the admitted library")
    profile = _object(artifact["profile"], "Cargo profile")
    debug = profile.get("debuginfo")
    if (set(profile) != {"opt_level", "debuginfo", "debug_assertions", "overflow_checks", "test"}
            or profile["opt_level"] not in ("0", "1", "2", "3", "s", "z")
            or not (debug is None or type(debug) is int and debug in (0, 1, 2)
                    or debug in ("none", "limited", "full", "line-directives-only", "line-tables-only"))
            or type(profile["debug_assertions"]) is not bool or type(profile["overflow_checks"]) is not bool):
        raise CargoCoverageArtifactError("invalid selected Cargo profile")
    features = artifact.get("features")
    if (not isinstance(features, list) or any(not isinstance(name, str) or not name for name in features)
            or len(features) != len(set(features))):
        raise CargoCoverageArtifactError("invalid selected Cargo features")
    filenames = artifact.get("filenames")
    if not isinstance(filenames, list) or any(not isinstance(path, str) for path in filenames):
        raise CargoCoverageArtifactError("invalid Cargo artifact files")
    libraries = [Path(path) for path in filenames if Path(path).suffix == ".rlib"]
    cargo_root = output_root / target if explicit_target else output_root
    expected = cargo_root / "krr-coverage" / "deps"
    if (len(libraries) != 1 or libraries[0].parent != expected or not libraries[0].is_file()
            or libraries[0].resolve(strict=True) != libraries[0]):
        raise CargoCoverageArtifactError("library was not built in the fixed target/profile output")
    _verify_stable((metadata, events))
    return LibraryCompilation(target, tuple(sorted(features)), cast(str, profile["opt_level"]),
                              cast(str | int | None, debug), cast(bool, profile["debug_assertions"]),
                              cast(bool, profile["overflow_checks"]))


def require_same_library_compilation(owner: LibraryCompilation, dependency: LibraryCompilation) -> None:
    if owner != dependency:
        raise CargoCoverageArtifactError("owner and registry library target, profile, or effective features differ")


def _package_rows(document: JsonObject) -> dict[str, JsonObject]:
    rows = document.get("packages")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise CargoCoverageArtifactError("Cargo metadata package list is invalid")
    result = {row.get("id"): row for row in rows if isinstance(row.get("id"), str)}
    if len(result) != len(rows):
        raise CargoCoverageArtifactError("Cargo package identities are missing or duplicated")
    return cast(dict[str, JsonObject], result)


def _resolve_nodes(document: JsonObject) -> dict[str, JsonObject]:
    resolve = _object(document.get("resolve"), "Cargo resolve")
    rows = resolve.get("nodes")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise CargoCoverageArtifactError("Cargo resolve node list is invalid")
    result = {row.get("id"): row for row in rows if isinstance(row.get("id"), str)}
    if len(result) != len(rows):
        raise CargoCoverageArtifactError("Cargo resolve node identities are missing or duplicated")
    return cast(dict[str, JsonObject], result)


def _activated_optional_dependencies(package: JsonObject, active_features: set[str]) -> set[str] | None:
    features = package.get("features")
    if not isinstance(features, dict):
        return None
    activated: set[str] = set()
    for feature in active_features:
        entries = features.get(feature)
        if not isinstance(entries, list) or any(not isinstance(entry, str) for entry in entries):
            return None
        for entry in entries:
            dependency, separator, _ = entry.partition("/")
            if entry.startswith("dep:"):
                activated.add(entry[4:])
            elif separator and not dependency.endswith("?"):
                activated.add(dependency)
    return activated


def _inactive_optional_edge(package: JsonObject, target: JsonObject, alias: str,
                            kinds: tuple[tuple[str, str], ...], activated: set[str] | None) -> bool:
    declarations = package.get("dependencies")
    if activated is None or not isinstance(declarations, list):
        return False
    matched: set[tuple[str, str]] = set()
    for dependency in declarations:
        if not isinstance(dependency, dict):
            return False
        name = dependency.get("name")
        key = dependency.get("rename") or name
        if name != target.get("name") or not isinstance(key, str) or key.replace("-", "_") != alias:
            continue
        kind = dependency.get("kind") or "normal"
        platform = dependency.get("target") or ""
        if not isinstance(kind, str) or not isinstance(platform, str):
            return False
        if (kind, platform) not in kinds:
            continue
        if dependency.get("optional") is not True or key in activated:
            return False
        matched.add((kind, platform))
    return matched == set(kinds)


def _production_edges(
    node: JsonObject, nodes: dict[str, JsonObject], target_cfg: CargoTargetCfg | None = None,
) -> list[tuple[str, str, tuple[tuple[str, str], ...]]]:
    dependencies = node.get("deps")
    if not isinstance(dependencies, list):
        raise CargoCoverageArtifactError("Cargo resolve dependency edges are invalid")
    edges: list[tuple[str, str, tuple[tuple[str, str], ...]]] = []
    for dependency in dependencies:
        if not isinstance(dependency, dict) or set(dependency) != {"name", "pkg", "dep_kinds"}:
            raise CargoCoverageArtifactError("Cargo resolve dependency edge shape is invalid")
        alias, target_id, kinds = dependency["name"], dependency["pkg"], dependency["dep_kinds"]
        if (not isinstance(alias, str) or not alias or not isinstance(target_id, str)
                or target_id not in nodes or not isinstance(kinds, list) or not kinds):
            raise CargoCoverageArtifactError("Cargo resolve dependency edge is invalid")
        selected: list[tuple[str, str]] = []
        for kind in kinds:
            if (not isinstance(kind, dict) or set(kind) != {"kind", "target"}
                    or kind["kind"] not in (None, "normal", "build", "dev")
                    or (kind["target"] is not None and not isinstance(kind["target"], str))):
                raise CargoCoverageArtifactError("Cargo resolve dependency kind or target is invalid")
            platform = kind["target"] or ""
            if (kind["kind"] in (None, "normal", "build")
                    and (target_cfg is None or target_cfg.includes(platform))):
                selected.append((kind["kind"] or "normal", platform))
        if selected:
            edges.append((alias, target_id, tuple(sorted(selected))))
    return edges


def _lock_rows(lockfile: Path, expected_sha256: str | None) -> list[JsonObject]:
    if (not lockfile.is_absolute() or lockfile.resolve(strict=True) != lockfile
            or not lockfile.is_file() or lockfile.name != "Cargo.lock"):
        raise CargoCoverageArtifactError("Cargo.lock path is not canonical")
    try:
        stamp = _file_stamp(lockfile, "Cargo.lock")
        raw = lockfile.read_bytes()
        if _file_stamp(lockfile, "Cargo.lock") != stamp:
            raise CargoCoverageArtifactError("Cargo.lock changed during verification")
        if expected_sha256 is not None and hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise CargoCoverageArtifactError("coverage lock differs from the verified source lock")
        lock = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise CargoCoverageArtifactError("Cargo.lock cannot be read") from error
    rows = lock.get("package")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise CargoCoverageArtifactError("Cargo.lock package list is invalid")
    return cast(list[JsonObject], rows)


def _package_identity(row: JsonObject, is_root: bool) -> tuple[str, str, str]:
    name, version = row.get("name"), row.get("version")
    source = row.get("source")
    if (not isinstance(name, str) or not isinstance(version, str)
            or (source is not None and not isinstance(source, str))):
        raise CargoCoverageArtifactError("Cargo package identity is invalid")
    if is_root:
        return name, version, "root"
    if source != CRATES_IO_SOURCE:
        raise CargoCoverageArtifactError("coverage dependency source is not the published registry")
    return name, version, source


def _compiler_unit(row: JsonObject) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    target = row.get("target")
    if not isinstance(target, dict) or not isinstance(target.get("name"), str):
        raise CargoCoverageArtifactError("compiler artifact target identity is invalid")
    kinds = target.get("kind")
    if (not isinstance(kinds, list) or not kinds
            or any(not isinstance(kind, str) or not kind for kind in kinds)
            or len(kinds) != len(set(kinds))):
        raise CargoCoverageArtifactError("compiler artifact target kind is invalid")
    features = row.get("features")
    if (not isinstance(features, list) or any(not isinstance(name, str) or not name for name in features)
            or len(features) != len(set(features))):
        raise CargoCoverageArtifactError("compiler artifact effective features are invalid")
    return target["name"], tuple(sorted(kinds)), tuple(sorted(features))


def verify_resolved_dependency_closure(
    *, metadata: FileBinding, events: FileBinding, lockfile: Path,
    package: str, version: str, manifest: Path, lock_sha256: str | None = None,
    target_cfg: CargoTargetCfg | None = None,
) -> tuple[tuple[object, ...], ...]:
    """Bind normal/build resolved edges to lock rows and real compiler artifacts."""
    _verify_stable((metadata, events))
    document = _load_object(metadata.path.read_text(encoding="utf-8"), "Cargo metadata")
    packages, nodes = _package_rows(document), _resolve_nodes(document)
    selected = [row for row in packages.values() if row.get("name") == package
                and row.get("version") == version and row.get("manifest_path") == str(manifest)]
    if len(selected) != 1:
        raise CargoCoverageArtifactError("resolved owner package is not unique")
    root_id = cast(str, selected[0]["id"])
    artifacts: dict[str, list[JsonObject]] = {}
    with events.path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = _load_object(line, "Cargo build event")
            if row.get("reason") != "compiler-artifact":
                continue
            artifact_id = row.get("package_id")
            if not isinstance(artifact_id, str):
                raise CargoCoverageArtifactError("compiler artifact package identity is invalid")
            artifacts.setdefault(artifact_id, []).append(row)
    reachable: set[str] = set()
    edge_map: dict[str, list[tuple[str, str, tuple[tuple[str, str], ...]]]] = {}
    compiler_features: dict[str, set[tuple[str, tuple[str, ...], tuple[str, ...]]]] = {}
    pending = [root_id]
    while pending:
        node_id = pending.pop()
        if node_id in reachable:
            continue
        if node_id not in nodes or node_id not in packages:
            raise CargoCoverageArtifactError("Cargo resolve references an unknown package")
        reachable.add(node_id)
        rows = artifacts.get(node_id, [])
        if node_id == root_id:
            # 本体のテストtargetの機能を通常ライブラリの依存選択へ混ぜない。
            rows = [row for row in rows if isinstance(row.get("target"), dict)
                    and cast(JsonObject, row["target"]).get("kind") in (["lib"], ["rlib"])
                    and isinstance(row.get("profile"), dict) and cast(JsonObject, row["profile"]).get("test") is False]
        units = {_compiler_unit(row) for row in rows}
        if node_id != root_id and units:
            compiler_features[node_id] = units
        # Cargoの解決一覧には、実効featureが要求しない任意依存も残ることがある。
        active_features = {feature for _, _, features in units for feature in features}
        activated = _activated_optional_dependencies(packages[node_id], active_features) if units else None
        edges = [
            (alias, destination, kinds)
            for alias, destination, kinds in _production_edges(nodes[node_id], nodes, target_cfg)
            if destination not in packages
            or not _inactive_optional_edge(packages[node_id], packages[destination], alias, kinds, activated)
        ]
        edge_map[node_id] = edges
        pending.extend(target for _, target, _ in edges)

    lock_rows = _lock_rows(lockfile, lock_sha256)
    checksums: dict[str, str] = {}
    identities: dict[str, tuple[str, str, str]] = {}
    for node_id in reachable:
        identity = _package_identity(packages[node_id], node_id == root_id)
        name, node_version, source = identity
        raw_source = packages[node_id].get("source")
        expected_source = None if raw_source is None or (
            isinstance(raw_source, str) and raw_source.startswith("path+")
        ) else raw_source
        matches = [row for row in lock_rows if row.get("name") == name
                   and row.get("version") == node_version
                   and row.get("source") == expected_source]
        if len(matches) != 1:
            raise CargoCoverageArtifactError("Cargo.lock does not bind the resolved dependency source")
        checksum = matches[0].get("checksum")
        if source != "root":
            if not isinstance(checksum, str) or re.fullmatch(r"[0-9a-f]{64}", checksum) is None:
                raise CargoCoverageArtifactError("Cargo.lock registry checksum is invalid")
            checksums[node_id] = checksum
        else:
            checksums[node_id] = "root"
        identities[node_id] = identity

    if compiler_features.keys() != reachable - {root_id}:
        raise CargoCoverageArtifactError("resolved dependency lacks a compiler artifact")
    records: list[tuple[object, ...]] = []
    for node_id in reachable:
        name, node_version, source = identities[node_id]
        edges = []
        for alias, target_id, kinds in edge_map[node_id]:
            target_name, target_version, target_source = identities[target_id]
            edges.append((alias, target_name, target_version, target_source, kinds))
        records.append((name, node_version, source, checksums[node_id],
                        tuple(sorted(compiler_features.get(node_id, ()))), tuple(sorted(edges))))
    _verify_stable((metadata, events))
    return tuple(sorted(records, key=lambda row: (str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[5]))))
