#!/usr/bin/env python3
"""Validate and publish the crates owned by one canonical renderer repository."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import tomllib
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from coverage_binding import (
    CRATES_IO_SOURCE,
    CoverageBinding,
    CoverageBindingError,
    bind_candidate_coverage,
    locked_crates_io_checksums,
)


SHA = re.compile(r"[0-9a-f]{40}\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")


class PublicationError(RuntimeError):
    pass


def _object(value: Any, message: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise PublicationError(message)
    return value


def _strings(value: Any, message: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise PublicationError(message)
    return value


def load_owner(owners_path: Path, repository: str) -> tuple[list[str], list[str], list[str]]:
    try:
        owners = _object(json.loads(owners_path.read_text(encoding="utf-8")), "invalid release owners")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PublicationError(f"cannot read release owners: {error}") from error
    entry = _object(owners.get(repository), f"repository is not registered: {repository}")
    packages = _strings(entry.get("packages"), "owner packages must be an ordered list")
    checks = _strings(entry.get("checks"), "owner checks must be a non-empty list")
    manifests = _strings(entry.get("manifests"), "owner manifests must be an ordered list")
    if len(manifests) != len(packages):
        raise PublicationError("owner manifests must match package order")
    if len(set(packages)) != len(packages):
        raise PublicationError("owner package order contains duplicates")
    if len(set(manifests)) != len(manifests):
        raise PublicationError("owner manifest order contains duplicates")
    return packages, checks, manifests


def load_coverage_mode(owners_path: Path, repository: str) -> str:
    """Return the explicitly registered coverage admission mode for an owner."""
    try:
        owners = _object(json.loads(owners_path.read_text(encoding="utf-8")), "invalid release owners")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PublicationError(f"cannot read release owners: {error}") from error
    entry = _object(owners.get(repository), f"repository is not registered: {repository}")
    mode = entry.get("coverageMode", "paired")
    if mode not in ("paired", "owner-workspace"):
        raise PublicationError("owner coverage mode is not admitted")
    return mode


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


def _workspace_dependency(
    path: Path, name: Any, requirement: Any, predecessors: dict[Path, tuple[str, str]],
) -> bool:
    expected = predecessors.get(path.resolve())
    return expected is not None and (name, requirement) == (expected[0], f"={expected[1]}")


def _reject_external_dependencies(
    package: dict[str, Any], predecessors: dict[Path, tuple[str, str]],
) -> None:
    dependencies = package.get("dependencies", [])
    if not isinstance(dependencies, list):
        raise PublicationError(f"invalid dependencies for {package.get('name')}")
    for dependency in dependencies:
        item = _object(dependency, "invalid cargo dependency")
        source = item.get("source")
        error = f"external git/path dependency is not publishable: {package.get('name')}"
        if isinstance(source, str) and source.startswith(("git+", "path+")):
            raise PublicationError(error)
        if item.get("git") is not None:
            raise PublicationError(error)
        path = item.get("path")
        if path is not None and (
            not isinstance(path, str) or not _workspace_dependency(
                Path(path), item.get("name"), item.get("req"), predecessors,
            )
        ):
            raise PublicationError(error)


def _reject_manifest_dependencies(
    manifest: Path, package: str, predecessors: dict[Path, tuple[str, str]],
) -> None:
    try:
        document = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise PublicationError(f"cannot read manifest for {package}") from error
    targets = _object(document.get("target", {}), "invalid manifest target dependencies")
    for table in [document, *targets.values()]:
        dependency_table = _object(table, "invalid manifest dependency table")
        for section_name in ("dependencies", "dev-dependencies", "build-dependencies"):
            section = _object(dependency_table.get(section_name, {}), f"invalid {section_name} for {package}")
            for dependency, specification in section.items():
                if not isinstance(specification, dict):
                    continue
                error = f"external git/path dependency is not publishable: {package}:{dependency}"
                if specification.get("git") is not None:
                    raise PublicationError(error)
                path = specification.get("path")
                if path is not None and (
                    not isinstance(path, str) or not _workspace_dependency(
                        manifest.parent / path, specification.get("package", dependency),
                        specification.get("version"), predecessors,
                    )
                ):
                    raise PublicationError(error)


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
        _reject_external_dependencies(package, predecessors)
        _reject_manifest_dependencies(expected, name, predecessors)
        allowed_registries = package.get("publish")
        if allowed_registries is not None and (not isinstance(allowed_registries, list) or "crates-io" not in allowed_registries):
            raise PublicationError(f"package is not publishable to crates.io: {name}")
        resolved.append(package)
        if owner_workspace:
            predecessors[expected.parent] = (name, package_version)
    return resolved


def _registry_version(package: str, version: str) -> dict[str, Any] | None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{3,63}", package) or not VERSION.fullmatch(version):
        raise PublicationError("invalid crate identity for registry verification")
    request = Request(f"https://index.crates.io/{package[:2]}/{package[2:4]}/{package}", headers={
        "User-Agent": "KatanA owner publication verification",
        "Cache-Control": "no-cache",
    })
    try:
        with urlopen(request, timeout=15) as response:
            rows = [json.loads(line) for line in response if line.strip()]
    except HTTPError as error:
        if error.code == 404:
            return None
        raise PublicationError(f"public sparse index could not be verified for {package}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise PublicationError(f"public sparse index could not be verified for {package}") from error
    if not rows or not all(isinstance(row, dict) for row in rows):
        raise PublicationError(f"public sparse index is malformed for {package}")
    for row in rows:
        if (row.get("name") != package
                or not isinstance(row.get("vers"), str) or not row["vers"]
                or not isinstance(row.get("yanked"), bool)
                or not isinstance(row.get("cksum"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["cksum"])):
            raise PublicationError(f"public sparse index is malformed for {package}")
    matches = [row for row in rows if row["vers"] == version]
    if len(matches) > 1:
        raise PublicationError(f"public sparse index is ambiguous for {package} {version}")
    return matches[0] if matches else None


def _published(package: str, version: str) -> bool:
    entry = _registry_version(package, version)
    if entry is None:
        return False
    if entry["yanked"]:
        raise PublicationError(f"published crate version is yanked: {package} {version}")
    return True


def _package_archive_checksum(target: Path, name: str, version: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{3,63}", name) or not VERSION.fullmatch(version):
        raise PublicationError("invalid crate identity for registry verification")
    archive = target / "package" / f"{name}-{version}.crate"
    with archive.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verify_registry_checksum(name: str, version: str, digest: str, *, download: bool = False) -> None:
    entry = _registry_version(name, version)
    if entry is None or entry["yanked"] or entry["cksum"] != digest:
        raise PublicationError(f"published bytes differ from the verified package: {name} {version}")
    if download:
        url = f"https://static.crates.io/crates/{name}/{name}-{version}.crate"
        try:
            with urlopen(Request(url, headers={"Cache-Control": "no-cache"}), timeout=30) as archive:
                received = hashlib.file_digest(archive, "sha256").hexdigest()
        except OSError as error:
            raise PublicationError(f"public crate download could not be verified for {name}") from error
        if received != digest:
            raise PublicationError(f"downloaded bytes differ from the verified package: {name} {version}")


def verify_registry_archive(target: Path, name: str, version: str, *, download: bool = False) -> str:
    digest = _package_archive_checksum(target, name, version)
    _verify_registry_checksum(name, version, digest, download=download)
    return digest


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
    for package in packages:
        bindings = _resolved_owner_dependencies(package, metadata)
        for declaration in package["dependencies"]:
            name = declaration.get("name")
            if not isinstance(name, str) or not name.startswith("katana-") or declaration.get("path") is not None:
                continue
            if declaration.get("source") != CRATES_IO_SOURCE:
                raise PublicationError(f"owner dependency must use crates.io: {name}")
            alias = declaration.get("rename") or name
            if not isinstance(alias, str):
                raise PublicationError(f"invalid Cargo alias for {name}")
            key = (alias.replace("-", "_"), declaration.get("kind"), declaration.get("target"))
            identities = bindings.get(key, set())
            if len(identities) != 1:
                raise PublicationError(f"Cargo dependency has no unique locked resolution: {name}")
            entry = by_id.get(next(iter(identities)))
            if entry is None or entry.get("name") != name or entry.get("source") != CRATES_IO_SOURCE:
                raise PublicationError(f"locked Cargo dependency must use crates.io: {name}")
            version = entry.get("version")
            if not isinstance(version, str) or not VERSION.fullmatch(version):
                raise PublicationError(f"invalid locked Cargo dependency version: {name}")
            dependencies.add((name, version))
    if dependencies:
        for (name, version), digest in locked_crates_io_checksums(workspace, dependencies).items():
            _verify_registry_checksum(name, version, digest, download=True)


def _verify_candidate_package(
    target: Path, packages: list[dict[str, Any]], binding: CoverageBinding,
) -> None:
    if binding.own_package is None:
        return
    package = next((item for item in packages if item["name"] == binding.own_package), None)
    if package is None:
        raise PublicationError("paired coverage owns a different package")
    checksum = _package_archive_checksum(target, package["name"], package["version"])
    if checksum != binding.own_sha256:
        raise PublicationError(f"local package differs from paired coverage: {binding.own_package}")


def package_check(workspace: Path, names: list[str]) -> None:
    arguments = ["package", "--locked", "--registry", "crates-io"]
    for name in names:
        arguments.extend(["-p", name])
    result = _run_cargo(workspace, arguments)
    if result.returncode:
        raise PublicationError(f"cargo package failed for {', '.join(names)}")


def check(workspace: Path, packages: list[dict[str, Any]], *, checked_target: Path | None) -> list[str]:
    package_check(workspace, [str(package["name"]) for package in packages])
    published: list[str] = []
    for package in packages:
        name = str(package["name"])
        version = str(package["version"])
        if _published(name, version):
            if checked_target is not None:
                verify_registry_archive(checked_target, name, version, download=True)
            published.append(name)
    return published


def publish(
    workspace: Path, packages: list[dict[str, Any]], *, checked_target: Path | None = None,
) -> tuple[list[str], list[str]]:
    if not os.environ.get("CARGO_REGISTRY_TOKEN"):
        raise PublicationError("CARGO_REGISTRY_TOKEN is required only for publish")
    attempts = int(os.environ.get("PUBLISH_ATTEMPTS", "3"))
    delay = int(os.environ.get("PUBLISH_RETRY_DELAY_SECONDS", "10"))
    visibility_delay = int(os.environ.get("PUBLISH_VISIBILITY_DELAY_SECONDS", "10"))
    if attempts < 1 or delay < 0 or visibility_delay < 0:
        raise PublicationError("invalid publication retry settings")
    checked_digests = {package["name"]: _package_archive_checksum(checked_target, package["name"], package["version"])
                       for package in packages} if checked_target is not None else {}
    already_published: list[str] = []
    newly_published: list[str] = []
    for package in packages:
        name = str(package["name"])
        version = str(package["version"])
        if _published(name, version):
            if name in checked_digests:
                _verify_registry_checksum(name, version, checked_digests[name], download=True)
            already_published.append(name)
            continue
        for attempt in range(1, attempts + 1):
            result = _run_cargo(workspace, ["publish", "--locked", "--registry", "crates-io", "-p", name])
            if result.returncode == 0:
                break
            if attempt == attempts:
                raise PublicationError(f"cargo publish failed for {name}")
            time.sleep(delay * attempt)
        newly_published.append(name)
        time.sleep(visibility_delay)
        for index in range(30):
            if _published(name, version):
                break
            if index < 29:
                time.sleep(10)
        else:
            raise PublicationError(f"published crate did not become visible: {name}")
        if name in checked_digests:
            _verify_registry_checksum(name, version, checked_digests[name], download=True)
    return already_published, newly_published


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("check", "publish", "verify"))
    parser.add_argument("--owners", type=Path, default=Path(__file__).with_name("release-owners.json"))
    parser.add_argument("--package")
    parser.add_argument("--coverage-receipt", default="")
    args = parser.parse_args(argv)
    try:
        repository = os.environ["GITHUB_REPOSITORY"]
        workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        source_sha = os.environ["GITHUB_SHA"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not SHA.fullmatch(source_sha):
            raise PublicationError("invalid GitHub repository or source SHA")
        names, _checks, manifests = load_owner(args.owners, repository)
        coverage_mode = load_coverage_mode(args.owners, repository)
        owner_workspace = coverage_mode == "owner-workspace"
        if args.package and args.package not in names:
            raise PublicationError(f"package is not registered for repository: {args.package}")
        if args.package and owner_workspace and len(names) > 1:
            raise PublicationError("individually selecting a package would omit its workspace release checks")
        if args.package:
            selected = names.index(args.package)
            names = [names[selected]]
            manifests = [manifests[selected]]
        metadata = cargo_metadata(workspace)
        packages = resolve_packages(workspace, metadata, names, manifests, owner_workspace=owner_workspace)
        receipt = Path(args.coverage_receipt) if args.coverage_receipt else None
        if owner_workspace and receipt is not None:
            raise PublicationError("owner-workspace publication does not accept paired coverage")
        checked_target: Path | None = None
        if owner_workspace:
            checked_target = Path(metadata["target_directory"]).resolve()
            verify_owner_registry_dependencies(workspace, packages)
        binding = (None if owner_workspace else
                   bind_candidate_coverage(repository, source_sha, workspace, packages, receipt))
        if binding is not None:
            for name, version, checksum in binding.prerequisites:
                _verify_registry_checksum(name, version, checksum, download=True)
            if args.command != "check":
                _verify_candidate_package(Path(metadata["target_directory"]), packages, binding)
        if args.command == "verify":
            target = Path(metadata["target_directory"])
            checksums = {entry["name"]: verify_registry_archive(target, entry["name"], entry["version"],
                                                                download=binding is not None or owner_workspace)
                         for entry in packages}
            print(json.dumps({"publishedChecksums": checksums}, separators=(",", ":")))
            return 0
        if args.command == "check":
            already_published = check(workspace, packages, checked_target=checked_target)
            if binding is not None:
                _verify_candidate_package(Path(metadata["target_directory"]), packages, binding)
            newly_published: list[str] = []
        else:
            already_published, newly_published = publish(workspace, packages, checked_target=checked_target)
        print(json.dumps({"command": args.command, "packages": [item["name"] for item in packages], "already_published": already_published, "newly_published": newly_published}, separators=(",", ":")))
        return 0
    except (KeyError, OSError, CoverageBindingError, PublicationError) as error:
        print(f"publish check failed: {error}", file=os.sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
