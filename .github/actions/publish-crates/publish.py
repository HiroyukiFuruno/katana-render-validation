#!/usr/bin/env python3
"""Validate and publish the crates owned by one canonical renderer repository."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from coverage_binding import CoverageBinding, CoverageBindingError, bind_candidate_coverage
from publication_contract import SHA, PublicationError, load_coverage_mode, load_owner
from publication_registry import (
    _package_archive_checksum,
    _published,
    _verify_registry_checksum,
    verify_registry_archive,
)
from publication_resolution import verify_owner_registry_dependencies
from publication_workspace import _run_cargo, cargo_metadata, resolve_packages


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
