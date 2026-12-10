#!/usr/bin/env python3
"""Add one exact SVG or bridge release candidate to a local Cargo registry."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile

from native_coverage_dependency_llvm import _bound_file, _verify_stable
from native_coverage_dependency_source import CRATES_IO_SOURCE, HEX40, HEX64, NAME, VERSION, _archive_files
from native_nextest_dependency_collect import _canonical_directory, _cargo_command, _run
from native_nextest_root_coverage import _root_lock

CANDIDATE_PACKAGES = frozenset({"katana-svg-engine", "katana-diagram-bridge"})


def _feature_names(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _index_dependency(dependency: object) -> dict[str, object]:
    if not isinstance(dependency, dict):
        raise ValueError("candidate metadata dependency must be an object")
    name, alias, req = dependency.get("name"), dependency.get("rename"), dependency.get("req")
    kind, target = dependency.get("kind"), dependency.get("target")
    optional, default = dependency.get("optional"), dependency.get("uses_default_features")
    features = dependency.get("features")
    if (not isinstance(name, str) or NAME.fullmatch(name) is None
            or (alias is not None and (not isinstance(alias, str) or NAME.fullmatch(alias) is None))
            or not isinstance(req, str) or not req or kind not in (None, "normal", "dev", "build")
            or (target is not None and not isinstance(target, str))
            or not isinstance(optional, bool) or not isinstance(default, bool) or not _feature_names(features)):
        raise ValueError("candidate metadata dependency fields are invalid")
    if (dependency.get("source") not in (None, CRATES_IO_SOURCE)
            or dependency.get("path") is not None or dependency.get("registry") is not None):
        raise ValueError("candidate dependency must use the default crates.io source")
    return {"name": alias if alias is not None else name, "package": name if alias is not None else None,
            "req": req, "features": features, "optional": optional, "default_features": default,
            "target": target, "kind": kind if kind is not None else "normal", "registry": None}


def _index_record(package: dict[str, object], digest: str) -> dict[str, object]:
    name, version = package.get("name"), package.get("version")
    if (not isinstance(name, str) or name not in CANDIDATE_PACKAGES
            or not isinstance(version, str) or VERSION.fullmatch(version) is None
            or HEX64.fullmatch(digest) is None):
        raise ValueError("candidate name, version or checksum is invalid")
    dependencies, features = package.get("dependencies"), package.get("features")
    links, rust_version = package.get("links"), package.get("rust_version")
    if (not isinstance(dependencies, list) or not isinstance(features, dict)
            or any(not isinstance(k, str) or not _feature_names(v) for k, v in features.items())
            or (links is not None and not isinstance(links, str))
            or (rust_version is not None and not isinstance(rust_version, str))):
        raise ValueError("candidate metadata features, dependencies or Rust requirements are invalid")
    return {"name": name, "vers": version, "deps": [_index_dependency(item) for item in dependencies],
            "cksum": digest, "features": features, "yanked": False, "links": links, "rust_version": rust_version}


def _candidate_record(
    archive: Path, name: str, version: str, owner_commit: str, digest: str, output: Path,
) -> dict[str, object]:
    prefix = f"{name}-{version}"
    with archive.open("rb") as stream:
        files, vcs = _archive_files(stream, prefix)
        if vcs != {"git": {"sha1": owner_commit}, "path_in_vcs": ""} or "Cargo.toml" not in files:
            raise ValueError("candidate archive does not identify the exact owner revision and packaged manifest")
        stream.seek(0)
        with tempfile.TemporaryDirectory(prefix="krr-candidate-metadata-") as directory:
            unpacked = Path(directory).resolve()
            with tarfile.open(fileobj=stream, mode="r|gz") as contents:
                contents.extractall(unpacked, filter="data")
            package = unpacked / prefix
            command = [*_cargo_command(), "metadata", "--format-version", "1", "--no-deps", "--offline"]
            raw = _run(output, "manifest-metadata", command, package, dict(os.environ))
            metadata = json.loads(raw.read_bytes())
            if not isinstance(metadata, dict) or metadata.get("workspace_root") != str(package):
                raise ValueError("candidate metadata differs from the extracted workspace")
            packages = metadata.get("packages")
            if not isinstance(packages, list) or len(packages) != 1 or not isinstance(packages[0], dict):
                raise ValueError("candidate archive must contain one root Cargo package")
            manifest = packages[0]
            if (manifest.get("name") != name or manifest.get("version") != version
                    or manifest.get("manifest_path") != str(package / "Cargo.toml")):
                raise ValueError("candidate archive identity differs from its packaged manifest")
            return _index_record(manifest, digest)


def _append_candidate(registry: Path, archive: Path, record: dict[str, object]) -> tuple[Path, str]:
    name = str(record["name"])
    version = str(record["vers"])
    index = registry / "index" / name[:2] / name[2:4] / name
    destination = registry / archive.name
    with _root_lock(registry / ".krr-candidate-registry.lock"):
        if index.resolve() != index or destination.is_symlink():
            raise ValueError("candidate registry contains a noncanonical destination")
        index.parent.mkdir(parents=True, exist_ok=True)
        previous = index.read_bytes() if index.exists() else b""
        rows = [json.loads(line) for line in previous.splitlines()]
        if any(not isinstance(row, dict) or row.get("name") != name for row in rows):
            raise ValueError("existing registry index has an unexpected package")
        if any(row.get("vers") == version for row in rows):
            raise ValueError("candidate version already exists in the local registry")
        line = json.dumps(record, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"
        with tempfile.TemporaryDirectory(prefix=".candidate-", dir=registry) as directory:
            staging = Path(directory)
            staged_index = staging / "index"
            staged_index.write_bytes(previous + (b"\n" if previous and not previous.endswith(b"\n") else b"") + line)
            new_archive = not destination.exists()
            if new_archive:
                staged_archive = staging / archive.name
                shutil.copyfile(archive, staged_archive)
                _bound_file(f"{staged_archive}={record['cksum']}", "staged candidate archive")
                os.link(staged_archive, destination)
            else:
                # 前回の停止でindexの更新だけが残った場合は、同じ配布物を保持して再開する。
                _bound_file(f"{destination}={record['cksum']}", "existing candidate archive")
            try:
                staged_index.replace(index)
            except OSError:
                if new_archive:
                    destination.unlink()
                raise
    return index, hashlib.sha256(line).hexdigest()


def stage_candidate(
    *, registry: Path, archive: Path, package: str, version: str, owner_commit: str, sha256: str, output: Path,
) -> dict[str, object]:
    if (package not in CANDIDATE_PACKAGES or VERSION.fullmatch(version) is None
            or HEX40.fullmatch(owner_commit) is None or archive.name != f"{package}-{version}.crate"):
        raise ValueError("candidate package, archive name, version or revision is invalid")
    registry = _canonical_directory(registry, "local Cargo registry")
    _canonical_directory(registry / "index", "local Cargo registry index")
    source = _bound_file(f"{archive}={sha256}", "candidate archive")
    if not output.is_absolute() or output.resolve() != output or output.is_relative_to(registry):
        raise ValueError("candidate evidence requires a canonical path outside the registry")
    output.mkdir(mode=0o700)
    index_record = _candidate_record(archive, package, version, owner_commit, source.digest, output)
    _verify_stable((source,))
    index, index_entry_digest = _append_candidate(registry, archive, index_record)
    recorded = {"schema": "krr-coverage-candidate-registry-v1", "package": package, "version": version,
                "ownerCommit": owner_commit, "archiveSha256": source.digest,
                "indexEntrySha256": index_entry_digest,
                "indexPath": index.relative_to(registry).as_posix()}
    with (output / "result.json").open("x", encoding="utf-8") as stream:
        json.dump(recorded, stream, sort_keys=True)
        stream.write("\n")
    return recorded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--package", choices=sorted(CANDIDATE_PACKAGES), required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--owner-commit", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(stage_candidate(registry=args.registry, archive=args.archive, package=args.package,
                                         version=args.version, owner_commit=args.owner_commit,
                                         sha256=args.sha256, output=args.output), sort_keys=True))
        return 0
    except (OSError, ValueError, tarfile.TarError) as error:
        print(f"candidate registry staging failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
