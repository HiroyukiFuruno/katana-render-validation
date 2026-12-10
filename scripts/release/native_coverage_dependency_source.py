"""Bind cross-repository coverage to the exact Cargo package and both source trees."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tarfile
import tomllib
from typing import BinaryIO

from native_coverage_dependency_tree import _file_identity


CRATES_IO_SOURCE = "registry+https://github.com/rust-lang/crates.io-index"
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
CARGO_METADATA = frozenset({".cargo_vcs_info.json", "Cargo.lock", "Cargo.toml"})


class DependencySourceError(ValueError):
    """Raised when the owner and registry source cannot be bound to the same crate."""


@dataclass(frozen=True)
class DependencySource:
    package: str
    version: str
    owner_commit: str
    lock_sha256: str
    archive_sha256: str
    source_sha256: str
    rust_sources: tuple[str, ...]


def _locked_package(lockfile: Path, package: str, version: str) -> tuple[str, str]:
    if not lockfile.is_absolute() or lockfile.resolve(strict=True) != lockfile or not lockfile.is_file():
        raise DependencySourceError("Cargo.lock is not canonical")
    with lockfile.open("rb") as stream:
        stamp = _file_identity(os.fstat(stream.fileno()))
        raw = stream.read()
        if _file_identity(lockfile.lstat()) != stamp:
            raise DependencySourceError("Cargo.lock changed during verification")
    lock = tomllib.loads(raw.decode("utf-8"))
    rows = lock.get("package")
    if not isinstance(rows, list) or any(not isinstance(entry, dict) for entry in rows):
        raise DependencySourceError("Cargo.lock has an invalid package list")
    matches = [entry for entry in rows if entry.get("name") == package and entry.get("version") == version]
    if len(matches) != 1 or matches[0].get("source") != CRATES_IO_SOURCE:
        raise DependencySourceError("Cargo.lock does not uniquely resolve the crate from crates.io")
    digest = matches[0].get("checksum")
    if not isinstance(digest, str) or HEX64.fullmatch(digest) is None:
        raise DependencySourceError("Cargo.lock is missing the crate checksum")
    return hashlib.sha256(raw).hexdigest(), digest


def _digest(stream: BinaryIO) -> str:
    return hashlib.file_digest(stream, "sha256").hexdigest()


def _canonical_file(root: Path, path: str) -> Path:
    result = root.joinpath(*PurePosixPath(path).parts)
    if result.resolve(strict=True) != result or not stat.S_ISREG(result.lstat().st_mode):
        raise DependencySourceError(f"noncanonical package source file: {path}")
    return result


def _checked_digest(root: Path, path: str) -> str:
    physical = _canonical_file(root, path)
    with physical.open("rb") as stream:
        stamp = _file_identity(os.fstat(stream.fileno()))
        digest = _digest(stream)
        if _file_identity(physical.lstat()) != stamp:
            raise DependencySourceError(f"package source changed during hashing: {path}")
    return digest


def _archive_files(archive: BinaryIO, prefix: str) -> tuple[dict[str, str], object]:
    files: dict[str, str] = {}
    seen: set[str] = set()
    source_info: object = None
    with tarfile.open(fileobj=archive, mode="r|gz") as package:
        for member in package:
            name = member.name
            path = PurePosixPath(name)
            if (path.is_absolute() or path.as_posix() != name or ".." in path.parts
                    or "\\" in name or not path.parts or path.parts[0] != prefix or name in seen):
                raise DependencySourceError("unsafe or duplicate crate archive member")
            seen.add(name)
            if member.isdir():
                continue
            if len(path.parts) < 2 or not member.isfile():
                raise DependencySourceError("crate archive contains a non-regular file")
            relative = PurePosixPath(*path.parts[1:]).as_posix()
            content = package.extractfile(member)
            if content is None:
                raise DependencySourceError("crate archive file cannot be read")
            with content:
                if relative == ".cargo_vcs_info.json":
                    data = content.read(16_385)
                    if len(data) > 16_384:
                        raise DependencySourceError("crate version-control record is too large")
                    source_info = json.loads(data)
                    files[relative] = hashlib.sha256(data).hexdigest()
                else:
                    files[relative] = _digest(content)
    return files, source_info


def _extracted_files(root: Path) -> set[str]:
    actual: set[str] = set()
    for current, directories, files in os.walk(root, followlinks=False):
        directory = Path(current)
        for name in directories:
            if (directory / name).is_symlink():
                raise DependencySourceError("extracted crate contains a symlink directory")
        for name in files:
            path = (directory / name).relative_to(root).as_posix()
            _canonical_file(root, path)
            if path != ".cargo-ok":
                actual.add(path)
    return actual


def verify_dependency_source(
    *, package: str, version: str, owner_commit: str, lockfile: Path,
    archive: Path, owner_root: Path, dependency_root: Path,
) -> DependencySource:
    """Validate an actual Cargo extraction against the locked archive and its owner checkout."""
    if NAME.fullmatch(package) is None or VERSION.fullmatch(version) is None or HEX40.fullmatch(owner_commit) is None:
        raise DependencySourceError("invalid crate name, version, or owner revision")
    try:
        for root in (owner_root, dependency_root):
            if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
                raise DependencySourceError("package source root is not canonical")
        if not archive.is_absolute() or archive.resolve(strict=True) != archive or not archive.is_file():
            raise DependencySourceError("crate archive is not canonical")
        lock_sha256, expected = _locked_package(lockfile, package, version)
        with archive.open("rb") as stream:
            stamp = _file_identity(os.fstat(stream.fileno()))
            if _digest(stream) != expected:
                raise DependencySourceError("crate archive does not match Cargo.lock")
            stream.seek(0)
            files, source_info = _archive_files(stream, f"{package}-{version}")
            if _file_identity(archive.lstat()) != stamp:
                raise DependencySourceError("crate archive changed during verification")
        if source_info != {"git": {"sha1": owner_commit}, "path_in_vcs": ""}:
            raise DependencySourceError("crate version-control revision differs from the owner")
        if not CARGO_METADATA.union({"Cargo.toml.orig"}).issubset(files):
            raise DependencySourceError("Cargo package metadata is incomplete")
        if _extracted_files(dependency_root) != files.keys():
            raise DependencySourceError("extracted crate file inventory differs from the locked archive")
        for name, digest in files.items():
            if _checked_digest(dependency_root, name) != digest:
                raise DependencySourceError(f"extracted crate source differs: {name}")
            if name not in CARGO_METADATA:
                owner_path = "Cargo.toml" if name == "Cargo.toml.orig" else name
                if _checked_digest(owner_root, owner_path) != digest:
                    raise DependencySourceError(f"coverage owner source differs: {owner_path}")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, tarfile.TarError, tomllib.TOMLDecodeError) as error:
        raise DependencySourceError("locked crate sources could not be verified") from error

    rust_sources = tuple(sorted(name for name in files if name.endswith(".rs")))
    if not rust_sources:
        raise DependencySourceError("crate archive contains no Rust sources")
    source_digest = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return DependencySource(package, version, owner_commit, lock_sha256, expected, source_digest, rust_sources)
