from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tomllib
from typing import Any
import uuid


SHA1 = re.compile(r"[0-9a-f]{40}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
CRATES_IO_SOURCE = "registry+https://github.com/rust-lang/crates.io-index"
SVG_PACKAGE = "katana-svg-engine"
BRIDGE_PACKAGE = "katana-diagram-bridge"
ROLE_REPOSITORIES = {
    "HiroyukiFuruno/katana-svg-engine": "svg",
    "HiroyukiFuruno/katana-diagram-bridge": "bridge",
    "HiroyukiFuruno/katana-render-html": "html",
}


class CoverageBindingError(ValueError):
    """Raised when a publication coverage receipt is not bound to this source."""


@dataclass(frozen=True)
class CoverageBinding:
    own_package: str | None
    own_sha256: str | None
    prerequisites: tuple[tuple[str, str, str], ...]


def _object(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise CoverageBindingError(f"{label} must be an object")
    return value


def _string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise CoverageBindingError(f"{label} must be a non-empty string")
    return value


def _sha(value: object, label: str, pattern: re.Pattern[str]) -> str:
    text = _string(value, label)
    if pattern.fullmatch(text) is None:
        raise CoverageBindingError(f"{label} is invalid")
    return text


def _uuid(value: object, label: str) -> str:
    text = _string(value, label)
    try:
        if str(uuid.UUID(text)) != text:
            raise ValueError
    except ValueError as error:
        raise CoverageBindingError(f"{label} is invalid") from error
    return text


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


def _receipt(path: Path) -> dict[str, Any]:
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
            raise CoverageBindingError("coverage receipt must be canonical")
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CoverageBindingError("coverage receipt is unavailable or invalid") from error
    root = _object(value, "coverage receipt")
    schema = root.get("schema")
    if not isinstance(schema, str) or schema not in {
        "krr-svg-html-candidate-coverage-v1", "krr-svg-html-candidate-coverage-v2",
        "krr-svg-html-candidate-coverage-v3",
    }:
        raise CoverageBindingError("coverage receipt schema differs")
    if set(root) != {"schema", "validationCommit", "ownerCommits", "bridgeArchiveSha256", "pair"}:
        raise CoverageBindingError("coverage receipt shape differs")
    _sha(root.get("validationCommit"), "validation commit", SHA1)
    commits = _object(root.get("ownerCommits"), "coverage owner commits")
    if set(commits) != {"svg", "bridge", "html"}:
        raise CoverageBindingError("coverage owner commit set differs")
    for role in commits:
        _sha(commits[role], f"coverage owner commit {role}", SHA1)
    _sha(root.get("bridgeArchiveSha256"), "bridge archive checksum", SHA256)
    pair = _object(root.get("pair"), "coverage pair")
    common = {"schema", "package", "version", "archiveSha256", "ownerCommit", "htmlCommit",
              "lockSha256", "sourceSha256", "rustcFactsSha256", "compilation", "lines"}
    if schema == "krr-svg-html-candidate-coverage-v1":
        required = common | {"ownerRunId", "dependencyRunId"}
        pair_schema = "krr-native-dependency-coverage-pair-v1"
    else:
        required = common | {"runId", "suiteCounts", "sharedLockSha256", "dependencyGraphSha256"}
        pair_schema = f"krr-native-shared-dependency-coverage-{schema.rsplit('-', 1)[-1]}"
        if schema == "krr-svg-html-candidate-coverage-v3":
            required |= {"bridgeCommit", "bridgeArchiveSha256", "bridgeSourceSha256"}
    if set(pair) != required or pair.get("schema") != pair_schema:
        raise CoverageBindingError("coverage pair schema differs")
    if pair.get("package") != SVG_PACKAGE:
        raise CoverageBindingError("coverage pair package differs")
    if VERSION.fullmatch(_string(pair.get("version"), "coverage pair version")) is None:
        raise CoverageBindingError("coverage pair version is invalid")
    _sha(pair.get("archiveSha256"), "coverage pair archive checksum", SHA256)
    _sha(pair.get("ownerCommit"), "coverage pair owner commit", SHA1)
    _sha(pair.get("htmlCommit"), "coverage pair HTML commit", SHA1)
    _sha(pair.get("lockSha256"), "coverage pair lock checksum", SHA256)
    if schema == "krr-svg-html-candidate-coverage-v1":
        owner_run = _uuid(pair.get("ownerRunId"), "coverage owner run ID")
        dependency_run = _uuid(pair.get("dependencyRunId"), "coverage dependency run ID")
        if owner_run == dependency_run:
            raise CoverageBindingError("coverage owner and dependency runs must differ")
    else:
        _uuid(pair.get("runId"), "coverage run ID")
        suite_counts = _object(pair.get("suiteCounts"), "coverage suite counts")
        expected_suites = {SVG_PACKAGE, "katana-render-html"}
        if schema == "krr-svg-html-candidate-coverage-v3":
            expected_suites.add(BRIDGE_PACKAGE)
            if (pair["bridgeCommit"] != commits["bridge"]
                    or pair["bridgeArchiveSha256"] != root["bridgeArchiveSha256"]):
                raise CoverageBindingError("coverage pair Bridge predecessor differs")
            _sha(pair["bridgeSourceSha256"], "coverage Bridge source checksum", SHA256)
        if set(suite_counts) != expected_suites or any(
            type(value) is not int or value <= 0 for value in suite_counts.values()
        ):
            raise CoverageBindingError("coverage suite counts are invalid")
        _sha(pair.get("sharedLockSha256"), "shared Cargo.lock checksum", SHA256)
        _sha(pair.get("dependencyGraphSha256"), "dependency graph checksum", SHA256)
    _sha(pair.get("sourceSha256"), "coverage source checksum", SHA256)
    _sha(pair.get("rustcFactsSha256"), "coverage Rust facts checksum", SHA256)
    compilation = _object(pair.get("compilation"), "coverage compilation")
    if compilation.get("target") != "x86_64-unknown-linux-gnu":
        raise CoverageBindingError("coverage compilation target differs")
    lines = _object(pair.get("lines"), "coverage lines")
    if (set(lines) != {"count", "covered", "percent", "unmeasured"}
            or type(lines["count"]) is not int or lines["count"] <= 0
            or type(lines["covered"]) is not int or lines["covered"] <= 0
            or lines["covered"] != lines["count"]
            or lines["percent"] != 100 or lines["unmeasured"] != 0):
        raise CoverageBindingError("coverage lines do not satisfy the 100/0 gate")
    return root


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
