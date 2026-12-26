from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import tomllib
from typing import Any

from coverage_receipt import (
    BRIDGE_PACKAGE, SHA1, SHA256, SVG_PACKAGE, VERSION,
    CoverageBindingError as CoverageBindingError,
    _object, _receipt, _sha, _string,
)


CRATES_IO_SOURCE = "registry+https://github.com/rust-lang/crates.io-index"
ROLE_REPOSITORIES = {
    "yukiyukiyukihiro/katana-svg-engine": "svg",
    "yukiyukiyukihiro/katana-diagram-bridge": "bridge",
    "yukiyukiyukihiro/katana-render-html": "html",
}


@dataclass(frozen=True)
class CoverageBinding:
    own_package: str | None
    own_sha256: str | None
    prerequisites: tuple[tuple[str, str, str], ...]


def _packages(packages: list[dict[str, Any]]) -> dict[str, str]:
    found: dict[str, str] = {}
    for package in packages:
        item = _object(package, "release package")
        name = _string(item.get("name"), "release package name")
        version = _string(item.get("version"), f"release package version for {name}")
        if name in found:
            raise CoverageBindingError(f"duplicate release package: {name}")
        found[name] = version
    return found


def _cargo_lock(workspace: Path) -> tuple[dict[str, Any], str]:
    path = workspace / "Cargo.lock"
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
            raise CoverageBindingError("Cargo.lock must be canonical")
        raw = path.read_bytes()
        lock = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise CoverageBindingError("Cargo.lock is unavailable or invalid") from error
    if not isinstance(lock, dict) or not isinstance(lock.get("package"), list):
        raise CoverageBindingError("Cargo.lock package list is invalid")
    return lock, hashlib.sha256(raw).hexdigest()


def _lock_rows(lock: dict[str, Any], name: str) -> list[dict[str, Any]]:
    rows = [row for row in lock["package"] if isinstance(row, dict) and row.get("name") == name]
    if any(not isinstance(row, dict) for row in lock["package"]):
        raise CoverageBindingError("Cargo.lock package entry is invalid")
    return rows


def _registry_row(lock: dict[str, Any], name: str, version: str) -> dict[str, Any]:
    rows = [row for row in _lock_rows(lock, name) if row.get("version") == version]
    if len(rows) != 1:
        raise CoverageBindingError(f"Cargo.lock must contain one {name} {version} row")
    row = rows[0]
    if row.get("source") != CRATES_IO_SOURCE:
        raise CoverageBindingError(f"Cargo.lock {name} source is not crates.io")
    _sha(row.get("checksum"), f"Cargo.lock checksum for {name}", SHA256)
    return row


def locked_crates_io_checksums(
    workspace: Path, dependencies: set[tuple[str, str]],
) -> dict[tuple[str, str], str]:
    lock, _ = _cargo_lock(workspace)
    checksums: dict[tuple[str, str], str] = {}
    for name, version in sorted(dependencies):
        rows = [row for row in _lock_rows(lock, name) if row.get("version") == version]
        registry = [row for row in rows if row.get("source") == CRATES_IO_SOURCE]
        if len(registry) != 1:
            if rows and not registry:
                raise CoverageBindingError(f"Cargo.lock {name} source is not crates.io")
            raise CoverageBindingError(f"Cargo.lock must contain one crates.io {name} {version} row")
        checksums[name, version] = _sha(registry[0].get("checksum"), f"Cargo.lock checksum for {name}", SHA256)
    return checksums


def _single_registry_row(lock: dict[str, Any], name: str) -> dict[str, Any]:
    rows = _lock_rows(lock, name)
    if len(rows) != 1:
        raise CoverageBindingError(f"Cargo.lock must contain one {name} registry row")
    row = rows[0]
    if row.get("source") != CRATES_IO_SOURCE:
        raise CoverageBindingError(f"Cargo.lock {name} source is not crates.io")
    if VERSION.fullmatch(_string(row.get("version"), f"Cargo.lock version for {name}")) is None:
        raise CoverageBindingError(f"Cargo.lock version for {name} is invalid")
    _sha(row.get("checksum"), f"Cargo.lock checksum for {name}", SHA256)
    return row


def bind_candidate_coverage(
    repository: str,
    source_sha: str,
    workspace: Path,
    packages: list[dict[str, Any]],
    receipt_path: Path | None,
) -> CoverageBinding | None:
    """Bind publication packages to the exact SVG/bridge/HTML coverage receipt."""
    role = ROLE_REPOSITORIES.get(repository)
    if role is None:
        return None
    _sha(source_sha, "current source SHA", SHA1)
    package_versions = _packages(packages)
    if receipt_path is None:
        raise CoverageBindingError(f"coverage receipt is required for {role} publication")
    receipt = _receipt(receipt_path)
    commits = _object(receipt["ownerCommits"], "coverage owner commits")
    if commits[role] != source_sha:
        raise CoverageBindingError(f"coverage source SHA differs for {role}")
    pair = _object(receipt["pair"], "coverage pair")
    pair_version = str(pair["version"])
    pair_archive = str(pair["archiveSha256"])
    bridge_archive = str(receipt["bridgeArchiveSha256"])
    if pair["ownerCommit"] != commits["svg"] or pair["htmlCommit"] != commits["html"]:
        raise CoverageBindingError("coverage pair owner commits differ")

    if role == "svg":
        if package_versions.get(SVG_PACKAGE) != pair_version or len(package_versions) != 1:
            raise CoverageBindingError("SVG package does not match coverage pair")
        return CoverageBinding(SVG_PACKAGE, pair_archive, ())

    lock, lock_sha = _cargo_lock(workspace)
    svg_row = _single_registry_row(lock, SVG_PACKAGE)
    if svg_row.get("version") != pair_version:
        raise CoverageBindingError("Cargo.lock SVG predecessor version differs")
    if svg_row.get("checksum") != pair_archive:
        raise CoverageBindingError("bridge SVG predecessor checksum differs")
    if role == "bridge":
        bridge_version = package_versions.get(BRIDGE_PACKAGE)
        if (bridge_version is None or VERSION.fullmatch(bridge_version) is None
                or len(package_versions) != 1):
            raise CoverageBindingError("bridge package version is invalid")
        return CoverageBinding(BRIDGE_PACKAGE, bridge_archive,
                               ((SVG_PACKAGE, pair_version, pair_archive),))

    if lock_sha != pair["lockSha256"]:
        raise CoverageBindingError("HTML Cargo.lock differs from coverage pair")
    bridge_row = _single_registry_row(lock, BRIDGE_PACKAGE)
    bridge_version = str(bridge_row["version"])
    if bridge_row.get("checksum") != bridge_archive:
        raise CoverageBindingError("HTML bridge prerequisite checksum differs")
    return CoverageBinding(None, None, (
        (SVG_PACKAGE, pair_version, pair_archive),
        (BRIDGE_PACKAGE, bridge_version, bridge_archive),
    ))
