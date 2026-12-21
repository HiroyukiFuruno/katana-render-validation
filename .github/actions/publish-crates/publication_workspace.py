"""Resolve the registered workspace members in publication order."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from publication_contract import VERSION, PublicationError, _object
from publication_manifest import verify_manifest_edges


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
        verify_manifest_edges(workspace, expected, package, predecessors)
        allowed_registries = package.get("publish")
        if allowed_registries is not None and (not isinstance(allowed_registries, list) or "crates-io" not in allowed_registries):
            raise PublicationError(f"package is not publishable to crates.io: {name}")
        resolved.append(package)
        if owner_workspace:
            predecessors[expected.parent] = (name, package_version)
    return resolved
