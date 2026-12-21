"""Check resolved Cargo identities and registry archives before packaging."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from coverage_binding import CRATES_IO_SOURCE, locked_crates_io_checksums
from publication_contract import VERSION, PublicationError, _object
import publication_registry
from publication_workspace import cargo_resolution_metadata


def _resolved_owner_dependencies(
    package: dict[str, Any], metadata: dict[str, Any],
) -> dict[tuple[str, str | None, str | None], set[str]]:
    owner = package.get("id")
    nodes = metadata["resolve"].get("nodes")
    if not isinstance(owner, str) or not isinstance(nodes, list):
        raise PublicationError("Cargo owner identity or resolve nodes are invalid")
    matches = [node for node in nodes if isinstance(node, dict) and node.get("id") == owner]
    if len(matches) != 1 or not isinstance(matches[0].get("deps"), list):
        raise PublicationError(f"Cargo resolve graph has no unique owner: {package.get('name')}")
    bindings: dict[tuple[str, str | None, str | None], set[str]] = {}
    for value in matches[0]["deps"]:
        edge = _object(value, "invalid resolved Cargo dependency")
        alias, identity, kinds = edge.get("name"), edge.get("pkg"), edge.get("dep_kinds")
        if not isinstance(alias, str) or not isinstance(identity, str) or not isinstance(kinds, list) or not kinds:
            raise PublicationError("Cargo dependency edge is invalid")
        for value in kinds:
            kind_row = _object(value, "invalid resolved Cargo dependency kind")
            kind, target = kind_row.get("kind"), kind_row.get("target")
            if kind not in (None, "dev", "build") or (target is not None and not isinstance(target, str)):
                raise PublicationError("Cargo dependency kind or target is invalid")
            key = (alias.replace("-", "_"), kind, target)
            bindings.setdefault(key, set()).add(identity)
    return bindings


def _owner_alias(declaration: dict[str, Any], predecessor: dict[str, Any] | None) -> str:
    alias = declaration.get("rename")
    if alias is None and predecessor is not None:
        # Cargo の解決グラフは依存名を明示しなかった場合だけライブラリのターゲット名を使う。
        libraries = [
            target["name"] for target in predecessor.get("targets", [])
            if set(target["kind"]) & {"lib", "rlib", "dylib", "staticlib", "cdylib", "proc-macro"}
        ]
        if len(libraries) == 1:
            alias = libraries[0]
    if alias is None:
        alias = declaration["name"]
    if not isinstance(alias, str) or not alias:
        raise PublicationError(f"invalid Cargo alias for {declaration['name']}")
    return alias.replace("-", "_")


def _verify_predecessor(
    entry: dict[str, Any] | None, declaration: dict[str, Any], predecessors: dict[str, dict[str, Any]],
) -> None:
    name = declaration["name"]
    predecessor = predecessors.get(name)
    if (entry is None or predecessor is None or entry.get("source") is not None
            or any(entry.get(field) != predecessor.get(field) for field in ("id", "name", "version", "manifest_path"))
            or Path(entry["manifest_path"]).resolve().parent != Path(declaration["path"]).resolve()):
        raise PublicationError(f"locked Cargo dependency does not match workspace predecessor: {name}")


def verify_owner_registry_dependencies(workspace: Path, packages: list[dict[str, Any]]) -> None:
    metadata = cargo_resolution_metadata(workspace)
    resolved = metadata.get("packages")
    if not isinstance(resolved, list):
        raise PublicationError("Cargo dependency metadata has no package list")
    by_id: dict[str, dict[str, Any]] = {}
    for value in resolved:
        entry = _object(value, "invalid resolved Cargo package")
        identity = entry.get("id")
        if not isinstance(identity, str) or identity in by_id:
            raise PublicationError("Cargo dependency package identity is invalid or duplicated")
        by_id[identity] = entry

    dependencies: set[tuple[str, str]] = set()
    predecessors: dict[str, dict[str, Any]] = {}
    for package in packages:
        bindings = _resolved_owner_dependencies(package, metadata)
        for declaration in package["dependencies"]:
            name = declaration.get("name")
            local = declaration.get("path") is not None
            if not isinstance(name, str) or (not local and not name.startswith("katana-")):
                continue
            if not local and declaration.get("source") != CRATES_IO_SOURCE:
                raise PublicationError(f"owner dependency must use crates.io: {name}")
            alias = _owner_alias(declaration, predecessors.get(name) if local else None)
            key = (alias, declaration.get("kind"), declaration.get("target"))
            identities = bindings.get(key, set())
            if len(identities) != 1:
                raise PublicationError(f"Cargo dependency has no unique locked resolution: {name}")
            entry = by_id.get(next(iter(identities)))
            if local:
                _verify_predecessor(entry, declaration, predecessors)
                continue
            if entry is None or entry.get("name") != name or entry.get("source") != CRATES_IO_SOURCE:
                raise PublicationError(f"locked Cargo dependency must use crates.io: {name}")
            version = entry.get("version")
            if not isinstance(version, str) or not VERSION.fullmatch(version):
                raise PublicationError(f"invalid locked Cargo dependency version: {name}")
            dependencies.add((name, version))
        predecessors[package["name"]] = package
    if dependencies:
        for (name, version), digest in locked_crates_io_checksums(workspace, dependencies).items():
            publication_registry._verify_registry_checksum(name, version, digest, download=True)
