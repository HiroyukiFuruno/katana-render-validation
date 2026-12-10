#!/usr/bin/env python3
"""Stage exact crates.io packages into a private Cargo registry snapshot."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import tomllib
from urllib.request import Request, urlopen

from native_coverage_dependency_source import CRATES_IO_SOURCE, HEX64, NAME
from native_coverage_dependency_tree import _file_identity

INDEX_BASE = "https://index.crates.io"
ARCHIVE_BASE = "https://static.crates.io/crates"
MAX_INDEX_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
REGISTRY_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?\Z")


class PublishedRegistryError(ValueError):
    """Raised when a published registry snapshot cannot be authenticated."""


def _lock_record(path: Path) -> tuple[list[object], str]:
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
        raise PublishedRegistryError("Cargo.lock must be a canonical regular file")
    with path.open("rb") as stream:
        before = _file_identity(os.fstat(stream.fileno()))
        raw = stream.read()
        if _file_identity(path.lstat()) != before:
            raise PublishedRegistryError("Cargo.lock changed during verification")
    try:
        packages = tomllib.loads(raw.decode("utf-8")).get("package")
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise PublishedRegistryError("Cargo.lock is invalid") from error
    if not isinstance(packages, list):
        raise PublishedRegistryError("Cargo.lock package list is invalid")
    return packages, hashlib.sha256(raw).hexdigest()


def _packages(
    lockfiles: tuple[Path, ...], candidates: frozenset[tuple[str, str]],
) -> tuple[dict[str, dict[str, str]], list[dict[str, str]]]:
    found: dict[str, dict[str, str]] = {}
    lock_records = []
    for lockfile in lockfiles:
        packages, digest = _lock_record(lockfile)
        lock_records.append({"path": str(lockfile), "sha256": digest})
        for raw in packages:
            if not isinstance(raw, dict):
                raise PublishedRegistryError("Cargo.lock package entry is invalid")
            source = raw.get("source")
            if source is None:
                continue
            name, version, checksum = raw.get("name"), raw.get("version"), raw.get("checksum")
            if source != CRATES_IO_SOURCE:
                raise PublishedRegistryError("candidate lock contains a dependency outside crates.io")
            if (not isinstance(name, str) or NAME.fullmatch(name) is None
                    or not isinstance(version, str) or REGISTRY_VERSION.fullmatch(version) is None
                    or not isinstance(checksum, str) or HEX64.fullmatch(checksum) is None):
                raise PublishedRegistryError("Cargo.lock registry package identity or checksum is invalid")
            versions = found.setdefault(name, {})
            if versions.setdefault(version, checksum) != checksum:
                raise PublishedRegistryError(f"checksum differs for {name} {version}")
    if len({name.lower() for name in found}) != len(found):
        raise PublishedRegistryError("crate names collide in the sparse index")
    for name, version in candidates:
        found.get(name, {}).pop(version, None)
    return {name: versions for name, versions in found.items() if versions}, lock_records


def _index_path(name: str) -> Path:
    name = name.lower()
    if len(name) <= 2:
        return Path(str(len(name))) / name
    if len(name) == 3:
        return Path("3") / name[0] / name
    return Path(name[:2]) / name[2:4] / name


def _index_lines(name: str, versions: dict[str, str]) -> bytes:
    url = f"{INDEX_BASE}/{_index_path(name).as_posix()}"
    try:
        with urlopen(Request(url), timeout=30) as response:
            raw = response.read(MAX_INDEX_BYTES + 1)
    except OSError as error:
        raise PublishedRegistryError(f"published index download failed: {name}") from error
    if len(raw) > MAX_INDEX_BYTES:
        raise PublishedRegistryError("published registry index exceeds its limit")
    matches: dict[str, bytes] = {}
    for line in raw.splitlines():
        try:
            record = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PublishedRegistryError("crates.io index contains invalid JSON") from error
        if not isinstance(record, dict) or not isinstance(record.get("vers"), str):
            raise PublishedRegistryError("crates.io index contains an invalid entry")
        version = record["vers"]
        if version in versions:
            if record.get("name") != name or record.get("cksum") != versions[version] or version in matches:
                raise PublishedRegistryError(f"crates.io index differs for {name} {version}")
            matches[version] = line + b"\n"
    if matches.keys() != versions.keys():
        raise PublishedRegistryError(f"crates.io index is missing a locked version of {name}")
    return b"".join(matches[version] for version in sorted(matches))


def _write_archive(path: Path, name: str, checksum: str) -> None:
    url = f"{ARCHIVE_BASE}/{name}/{path.name}"
    digest = hashlib.sha256()
    size = 0
    try:
        with urlopen(Request(url), timeout=30) as response, path.open("xb") as archive:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    raise PublishedRegistryError("published registry archive exceeds its limit")
                digest.update(chunk)
                archive.write(chunk)
    except OSError as error:
        raise PublishedRegistryError(f"published registry download failed: {path.name}") from error
    if digest.hexdigest() != checksum:
        raise PublishedRegistryError(f"crates.io archive checksum differs: {path.name}")


def _stage_package(staging: Path, name: str, versions: dict[str, str]) -> None:
    contents = _index_lines(name, versions)
    for version, digest in sorted(versions.items()):
        _write_archive(staging / f"{name}-{version}.crate", name, digest)
    index = staging / "index" / _index_path(name)
    index.parent.mkdir(parents=True, exist_ok=True)
    with index.open("xb") as stream:
        stream.write(contents)


def stage_published_dependencies(
    registry: Path,
    lockfiles: tuple[Path, ...],
    candidates: frozenset[tuple[str, str]],
) -> dict[str, object]:
    """Create one complete registry snapshot or leave no partial registry behind."""
    if not lockfiles:
        raise PublishedRegistryError("at least one Cargo.lock is required")
    if not registry.is_absolute() or registry.resolve() != registry or registry.exists():
        raise PublishedRegistryError("registry must be a new canonical absolute path")
    records, lock_records = _packages(lockfiles, candidates)

    staging = Path(tempfile.mkdtemp(prefix=f".{registry.name}-", dir=registry.parent))
    try:
        (staging / "index").mkdir()
        with ThreadPoolExecutor(max_workers=6) as pool:
            downloads = [pool.submit(_stage_package, staging, name, versions)
                         for name, versions in sorted(records.items())]
            for download in downloads:
                download.result()
        for lock_file, record in zip(lockfiles, lock_records, strict=True):
            if _lock_record(lock_file)[1] != record["sha256"]:
                raise PublishedRegistryError("Cargo.lock changed while staging the registry")
        if registry.exists():
            raise PublishedRegistryError("registry appeared during staging")
        staging.rename(registry)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    packages = [{"name": name, "version": version, "checksum": checksum}
                for name, versions in sorted(records.items()) for version, checksum in sorted(versions.items())]
    return {"schema": "krr-published-registry-v1", "lockfiles": lock_records,
            "count": len(packages), "packages": packages}
