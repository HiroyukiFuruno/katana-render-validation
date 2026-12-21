"""Resolve the registered workspace members in publication order."""
from __future__ import annotations

import json
import re
from pathlib import Path
import subprocess
import tomllib
from typing import Any

from publication_contract import VERSION, PublicationError, _object


def _run_cargo(workspace: Path, args: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["cargo", *args],
        cwd=workspace,
        check=False,
        text=True,
        capture_output=capture,
    )


def cargo_metadata(workspace: Path) -> dict[str, Any]:
    result = _run_cargo(workspace, ["metadata", "--locked", "--no-deps", "--format-version", "1"], capture=True)
    if result.returncode:
        raise PublicationError("cargo metadata --locked failed")
    try:
        return _object(json.loads(result.stdout), "invalid cargo metadata")
    except json.JSONDecodeError as error:
        raise PublicationError("cargo metadata was not JSON") from error


def cargo_resolution_metadata(workspace: Path) -> dict[str, Any]:
    """Read Cargo's locked, fully resolved package graph for publication checks."""
    result = _run_cargo(workspace, ["metadata", "--locked", "--all-features", "--format-version", "1"], capture=True)
    if result.returncode:
        raise PublicationError("cargo metadata --locked dependency resolution failed")
    try:
        metadata = _object(json.loads(result.stdout), "invalid cargo dependency metadata")
    except json.JSONDecodeError as error:
        raise PublicationError("cargo dependency metadata was not JSON") from error
    if not isinstance(metadata.get("resolve"), dict):
        raise PublicationError("cargo dependency metadata has no resolve graph")
    return metadata

# Cargo は通常の版指定を metadata で caret 表記に正規化する。
PathEdge = tuple[str, str | None, str | None, Path, str, str]
Predecessors = dict[Path, tuple[str, str]]


def _target_condition(value: str | None) -> str | None:
    # Cargo が変換する cfg の空白だけを除き、引用符内の値は保持する。
    if value is None or not value.startswith("cfg("):
        return value
    return re.sub(r'"(?:\\.|[^"\\])*"|\s+', lambda m: m[0] if m[0].startswith('"') else "", value)


def _path_edge(
    path: Path, name: str, alias: str, kind: str | None, target: str | None,
    requirement: Any, predecessors: Predecessors, error: str, *, manifest: bool,
) -> PathEdge:
    root = path.resolve()
    expected = predecessors.get(root)
    if not expected or expected[0] != name or not isinstance(alias, str):
        raise PublicationError(error)
    version = expected[1]
    if manifest and requirement == version:
        requirement = f"^{version}"
    if requirement not in (f"={version}", f"^{version}"):
        raise PublicationError(error)
    return alias, kind, _target_condition(target), root, name, requirement


def _metadata_paths(package: dict[str, Any], predecessors: Predecessors) -> list[PathEdge]:
    dependencies = package.get("dependencies", [])
    if not isinstance(dependencies, list):
        raise PublicationError(f"invalid dependencies for {package.get('name')}")
    paths: list[PathEdge] = []
    error = f"external git/path dependency is not publishable: {package.get('name')}"
    for dependency in dependencies:
        item = _object(dependency, "invalid cargo dependency")
        source = item.get("source")
        if item.get("git") is not None or isinstance(source, str) and source.startswith(("git+", "path+")):
            raise PublicationError(error)
        path = item.get("path")
        if path is not None:
            if not isinstance(path, str) or not Path(path).is_absolute() or source is not None:
                raise PublicationError(error)
            paths.append(_path_edge(
                Path(path), item["name"], item.get("rename") or item["name"], item.get("kind"),
                item.get("target"), item.get("req"), predecessors, error, manifest=False,
            ))
    return paths


def _verify_manifest(manifest: Path, package: str, predecessors: Predecessors, paths: list[PathEdge]) -> None:
    try:
        document = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise PublicationError(f"cannot read manifest for {package}") from error
    targets = _object(document.get("target", {}), "invalid manifest target dependencies")
    tables = [(None, document), *targets.items()]
    for target, table in tables:
        dependency_table = _object(table, "invalid manifest dependency table")
        for section_name, kind in (("dependencies", None), ("dev-dependencies", "dev"), ("build-dependencies", "build")):
            section = _object(dependency_table.get(section_name, {}), f"invalid {section_name} for {package}")
            for dependency, specification in section.items():
                if not isinstance(specification, dict):
                    continue
                error = f"external git/path dependency is not publishable: {package}:{dependency}"
                if specification.get("git") is not None:
                    raise PublicationError(error)
                path = specification.get("path")
                if path is None:
                    continue
                if not isinstance(path, str):
                    raise PublicationError(error)
                edge = _path_edge(
                    manifest.parent / path, specification.get("package", dependency), dependency, kind,
                    target, specification.get("version"), predecessors, error, manifest=True,
                )
                if edge not in paths:
                    raise PublicationError(error)
                paths.remove(edge)
    if paths:
        raise PublicationError(f"external git/path dependency is not publishable: {package}")


def resolve_packages(
    workspace: Path,
    metadata: dict[str, Any],
    names: list[str],
    manifests: list[str],
    *,
    owner_workspace: bool,
) -> list[dict[str, Any]]:
    root = metadata.get("workspace_root")
    packages = metadata.get("packages")
    members = metadata.get("workspace_members")
    if not isinstance(root, str) or not Path(root).is_absolute() or Path(root).resolve() != workspace.resolve():
        raise PublicationError("cargo metadata workspace root differs from GITHUB_WORKSPACE")
    if not isinstance(packages, list) or not isinstance(members, list):
        raise PublicationError("invalid cargo workspace metadata")
    by_name: dict[str, dict[str, Any]] = {}
    for value in packages:
        package = _object(value, "invalid cargo package")
        name = package.get("name")
        if isinstance(name, str):
            if name in by_name:
                raise PublicationError(f"duplicate package identity: {name}")
            by_name[name] = package
    resolved: list[dict[str, Any]] = []
    predecessors: dict[Path, tuple[str, str]] = {}
    for name, relative_manifest in zip(names, manifests, strict=True):
        package = by_name.get(name)
        if package is None:
            raise PublicationError(f"release package is not a workspace member: {name}")
        if package.get("id") not in members:
            raise PublicationError(f"release package is not a workspace member: {name}")
        package_version = package.get("version")
        manifest = package.get("manifest_path")
        expected = (workspace / relative_manifest).resolve()
        if not expected.is_relative_to(workspace):
            raise PublicationError(f"release manifest escapes workspace: {name}")
        if not isinstance(package_version, str) or not VERSION.fullmatch(package_version):
            raise PublicationError(f"invalid release version for {name}")
        if not owner_workspace and resolved and package_version != resolved[0]["version"]:
            raise PublicationError(f"release package version differs for {name}")
        if not isinstance(manifest, str) or Path(manifest).resolve() != expected.resolve() or not expected.is_file():
            raise PublicationError(f"invalid release manifest path for {name}")
        _verify_manifest(expected, name, predecessors, _metadata_paths(package, predecessors))
        allowed_registries = package.get("publish")
        if allowed_registries is not None and (not isinstance(allowed_registries, list) or "crates-io" not in allowed_registries):
            raise PublicationError(f"package is not publishable to crates.io: {name}")
        resolved.append(package)
        if owner_workspace:
            predecessors[expected.parent] = (name, package_version)
    return resolved
