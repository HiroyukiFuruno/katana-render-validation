"""Match registered local Cargo dependency declarations against Cargo metadata."""
from __future__ import annotations

from pathlib import Path
import re
import tomllib
from typing import Any

from publication_contract import PublicationError, _object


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


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise PublicationError(f"cannot read manifest for {path}") from error


def _inherited_dependencies(workspace: Path) -> dict[str, Any]:
    root = _read_manifest(workspace / "Cargo.toml")
    table = _object(root.get("workspace"), "invalid workspace table")
    return _object(table.get("dependencies"), "invalid workspace dependencies")


def verify_manifest_edges(
    workspace: Path, manifest: Path, package: dict[str, Any], predecessors: Predecessors,
) -> None:
    paths = _metadata_paths(package, predecessors)
    package_name = package["name"]
    document = _read_manifest(manifest)
    inherited: dict[str, Any] | None = None
    targets = _object(document.get("target", {}), "invalid manifest target dependencies")
    tables = [(None, document), *targets.items()]
    for target, table in tables:
        dependency_table = _object(table, "invalid manifest dependency table")
        for section_name, kind in (("dependencies", None), ("dev-dependencies", "dev"), ("build-dependencies", "build")):
            # 旧editionでは Cargo は下線表記も読み、両方ある場合はハイフン表記を優先する。
            key = section_name if section_name in dependency_table else section_name.replace("-", "_")
            section = _object(dependency_table.get(key, {}), f"invalid {key} for {package_name}")
            for dependency, specification in section.items():
                if not isinstance(specification, dict):
                    continue
                error = f"external git/path dependency is not publishable: {package_name}:{dependency}"
                base = manifest.parent
                if specification.get("workspace") is True:
                    if specification.keys() & {"path", "git", "package", "version", "registry"}:
                        raise PublicationError(error)
                    if inherited is None:
                        inherited = _inherited_dependencies(workspace)
                    if dependency not in inherited:
                        raise PublicationError(error)
                    # 継承元での相対パスはメンバーの配置に依存しない。
                    base = workspace
                    specification = inherited[dependency]
                    if isinstance(specification, str):
                        continue
                    specification = _object(specification, error)
                if specification.get("git") is not None:
                    raise PublicationError(error)
                path = specification.get("path")
                if path is None:
                    continue
                if not isinstance(path, str):
                    raise PublicationError(error)
                edge = _path_edge(
                    base / path, specification.get("package", dependency), dependency, kind,
                    target, specification.get("version"), predecessors, error, manifest=True,
                )
                if edge not in paths:
                    raise PublicationError(error)
                paths.remove(edge)
    if paths:
        raise PublicationError(f"external git/path dependency is not publishable: {package_name}")
