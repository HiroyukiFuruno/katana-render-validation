#!/usr/bin/env python3
"""Collect and verify the complete SVG/HTML dependency coverage pair in one runner."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tomllib

from native_coverage_dependency_llvm import FileBinding, _bound_file
from native_coverage_dependency_pair import Collection, PackageInputs, verify_dependency_pair
from native_coverage_dependency_source import CRATES_IO_SOURCE, HEX40, VERSION, verify_dependency_source
from native_coverage_result import JsonObject
from native_coverage_shared_dependency import verify_shared_dependency, verify_shared_lock
from native_coverage_shared_workspace import prepare_shared_workspace, verify_shared_workspace
from native_nextest_coverage_commands import OWNER_PACKAGES, REPORT_DIRECTORY, paired_metadata_arguments
from native_nextest_dependency_collect import _binding, _canonical_directory, _cargo_command, _run

SVG_PACKAGE = OWNER_PACKAGES["svg"]
BRIDGE_PACKAGE = OWNER_PACKAGES["bridge"]


def _registry_source(metadata: Path, html_repo: Path, version: str, *, package: str = SVG_PACKAGE) -> Path:
    parsed = json.loads(metadata.read_bytes())
    if not isinstance(parsed, dict) or parsed.get("workspace_root") != str(html_repo):
        raise ValueError("Cargo metadata is outside the HTML workspace")
    packages = parsed.get("packages")
    if not isinstance(packages, list) or any(not isinstance(entry, dict) for entry in packages):
        raise ValueError("Cargo metadata has an invalid package list")
    selected = [entry for entry in packages if entry.get("name") == package]
    if len(selected) != 1:
        raise ValueError(f"HTML must select a single {package} package")
    crate = selected[0]
    if crate.get("source") != CRATES_IO_SOURCE:
        raise ValueError(f"HTML {package} package source is not crates.io")
    if crate.get("version") != version:
        raise ValueError(f"HTML selected a different {package} package version")
    manifest_path = crate.get("manifest_path")
    if not isinstance(manifest_path, str):
        raise ValueError(f"Cargo metadata is missing the {package} manifest path")
    manifest = Path(manifest_path)
    source = _canonical_directory(manifest.parent, "Cargo registry SVG source")
    if manifest.name != "Cargo.toml" or not stat.S_ISREG(manifest.lstat().st_mode):
        raise ValueError(f"Cargo selected a noncanonical {package} manifest")
    return source


def _registry_directory(registry_source: Path, cargo_home: Path, package: str = SVG_PACKAGE) -> tuple[Path, Path]:
    source = _canonical_directory(registry_source, "Cargo registry SVG source")
    home = _canonical_directory(cargo_home, "Cargo home")
    try:
        relative = source.relative_to(home / "registry/src")
    except ValueError as error:
        raise ValueError("SVG source is outside Cargo's registry source directory") from error
    matches = re.fullmatch(rf"{re.escape(package)}-([0-9]+\.[0-9]+\.[0-9]+)", relative.name)
    if len(relative.parts) != 2 or matches is None:
        raise ValueError("SVG source is outside the selected Cargo registry index")
    return home, relative


def _cache_archive(registry_source: Path, cargo_home: Path, package: str = SVG_PACKAGE) -> Path:
    home, relative = _registry_directory(registry_source, cargo_home, package)
    archive = home / "registry/cache" / relative.parent / f"{relative.name}.crate"
    if not archive.is_file() or archive.resolve(strict=True) != archive:
        raise ValueError("SVG archive is missing from the selected Cargo cache or is noncanonical")
    return archive


def _clean_revision(output: Path, stage: str, repo: Path, environment: dict[str, str]) -> str:
    status = _run(output, f"{stage}-status", ["git", "status", "--porcelain=v1", "--untracked-files=normal"],
                  repo, environment)
    if status.stat().st_size:
        raise ValueError(f"{stage} must use a clean checkout")
    revision = _run(output, f"{stage}-revision", ["git", "rev-parse", "--verify", "HEAD"], repo, environment)
    actual = revision.read_text().strip()
    if HEX40.fullmatch(actual) is None:
        raise ValueError(f"{stage} requires a full Git revision")
    return actual


def _owner_version(repo: Path, package_name: str) -> str:
    with (repo / "Cargo.toml").open("rb") as manifest:
        package = tomllib.load(manifest).get("package")
    if not isinstance(package, dict) or package.get("name") != package_name:
        raise ValueError(f"coverage owner does not declare the {package_name} package")
    version = package.get("version")
    if not isinstance(version, str) or VERSION.fullmatch(version) is None:
        raise ValueError(f"{package_name} manifest must declare the exact release version")
    return version


def _host_and_llvm_bin(output: Path, repo: Path, environment: dict[str, str]) -> tuple[str, Path]:
    facts = _run(output, "host-rustc", ["rustc", "-vV"], repo, environment)
    hosts = [line[6:] for line in facts.read_text().splitlines() if line.startswith("host: ")]
    if len(hosts) != 1 or re.fullmatch(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)+", hosts[0]) is None:
        raise ValueError("Rust compiler did not declare a single host")
    libdir = _run(output, "host-target-libdir", ["rustc", "--print", "target-libdir"], repo, environment)
    path = _canonical_directory(Path(libdir.read_text().strip()), "Rust target library directory")
    if path.parent.name != hosts[0]:
        raise ValueError("LLVM tool directory differs from the Rust host")
    return hosts[0], _canonical_directory(path.parent / "bin", "Rust LLVM tools")


def _receipt_binding(row: object, parent: Path, label: str) -> FileBinding:
    if not isinstance(row, dict) or set(row) != {"path", "digest", "stamp"}:
        raise ValueError(f"{label} has an invalid collection binding")
    path, digest, stamp = row["path"], row["digest"], row["stamp"]
    if not isinstance(path, str) or not isinstance(digest, str) or not isinstance(stamp, list):
        raise ValueError(f"{label} has invalid collection fields")
    if not Path(path).is_relative_to(parent):
        raise ValueError(f"{label} is outside the admitted collection directory")
    binding = _bound_file(f"{path}={digest}", label)
    if list(binding.stamp) != stamp:
        raise ValueError(f"{label} physical identity changed after collection")
    return binding


def _collect(output: Path, repo: Path, owner: str, environment: dict[str, str],
             *, source: Path | None = None, include_bridge: bool = False) -> Collection:
    if include_bridge and owner != "shared":
        raise ValueError("Bridge coverage is only valid for the shared collection")
    script = repo / "node_modules/katana-render-validation/scripts/release/native_nextest_dependency_collect.py"
    receipt = output / f"{owner}-collection.json"
    command = [sys.executable, "-B", str(script), "--repo", str(repo), "--owner", owner,
               "--receipt-file", str(receipt)]
    if source is not None:
        source_option = "--shared-svg-source" if owner == "shared" else "--html-source-root"
        command.extend((source_option, str(source)))
    if include_bridge:
        command.append("--include-bridge")
    _run(output, f"collect-{owner}", command, repo, environment)
    row = json.loads(receipt.read_bytes())
    target = repo / "target/llvm-cov-target"
    if (not isinstance(row, dict) or row.get("schema") != "krr-native-dependency-collection-v1"
            or row.get("target_directory") != str(target) or row.get("explicit_target") is not False
            or not isinstance(row.get("profiles"), list) or not isinstance(row.get("nextest_run_id"), str)):
        raise ValueError(f"{owner} collection receipt is invalid")
    reports = repo / REPORT_DIRECTORY / "root-nextest-attempts"
    events = _receipt_binding(row.get("cargo_events"), reports, "Cargo machine events")
    attempt = events.path.parent.parent
    if attempt.parent != reports:
        raise ValueError(f"{owner} collection must use a single admitted attempt")
    target_cfg = (_receipt_binding(row.get("rustc_target_cfg"), attempt, "Rust target cfg")
                  if owner == "shared" else None)
    if target_cfg is not None and target_cfg.path != attempt / "rustc-target-cfg/stdout.raw":
        raise ValueError("Rust target cfg does not come from the admitted compiler probe")
    return Collection(
        cargo_metadata=_receipt_binding(row.get("cargo_metadata"), attempt, "Cargo metadata"),
        cargo_events=events,
        nextest_archive=_receipt_binding(row.get("nextest_archive"), attempt, "Nextest archive"),
        nextest_run_id=row["nextest_run_id"],
        target_directory=target,
        profiles=tuple(_receipt_binding(profile, target, "LLVM profile") for profile in row["profiles"]),
        explicit_target=False,
        rustc_facts=_receipt_binding(row.get("rustc_facts"), attempt, "Rust compiler facts"),
        rustc_target_cfg=target_cfg,
    )


def _prepare_collection_workspace(
    workspace: Path, svg: Path, html: Path, host: str, output: Path, environment: dict[str, str],
    *, bridge: Path | None = None,
) -> tuple[Path, str]:
    prepared = prepare_shared_workspace(workspace, svg, html, bridge=bridge)
    svg_source = prepared[0]
    capacity_reference = Path("scripts/build/capacity-reference.json")
    policy = (html / capacity_reference).read_bytes()
    if not policy or policy != (svg / capacity_reference).read_bytes():
        raise ValueError("coverage owners have different capacity references")
    (workspace / capacity_reference).parent.mkdir(parents=True)
    with (workspace / capacity_reference).open("xb") as capacity:
        capacity.write(policy)

    # 元HTMLの固定lockを解決開始点にし、両所有repoのlockにない取得元・版・checksumを拒否する。
    lock = workspace / "Cargo.lock"
    with lock.open("xb") as dest:
        dest.write((html / "Cargo.lock").read_bytes())
    resolve = [*_cargo_command(), "metadata", "--offline", "--all-features", "--format-version", "1",
               "--filter-platform", host]
    _run(output, "resolve-shared-workspace", resolve, workspace, environment)
    lock_sha256 = verify_shared_lock(lock, svg / "Cargo.lock", html / "Cargo.lock",
                                     bridge / "Cargo.lock" if bridge is not None else None)
    _run(output, "admit-shared-workspace-lock", [*resolve, "--locked"], workspace, environment)

    validation = Path("node_modules/katana-render-validation")
    installed = _canonical_directory(html / validation, "installed validation package")
    (workspace / validation).parent.mkdir()
    shutil.copytree(installed, workspace / validation, symlinks=True)
    verify_shared_workspace(workspace, svg, html, bridge=bridge)
    return svg_source, lock_sha256


def run_pair(*, svg_repo: Path, html_repo: Path, output: Path, svg_archive: Path | None,
             shared_workspace: bool = False, bridge_repo: Path | None = None,
             bridge_archive: Path | None = None, include_bridge: bool = False) -> JsonObject:
    svg_repo = _canonical_directory(svg_repo, "SVG checkout")
    html_repo = _canonical_directory(html_repo, "HTML checkout")
    if include_bridge and not shared_workspace:
        raise ValueError("Bridge coverage requires the shared workspace")
    if include_bridge and bridge_repo is None:
        raise ValueError("shared Bridge coverage requires a Bridge checkout")
    if not include_bridge and (bridge_repo is not None or bridge_archive is not None):
        raise ValueError("Bridge inputs require --include-bridge")
    if bridge_repo is not None:
        bridge_repo = _canonical_directory(bridge_repo, "Bridge checkout")
    repos = tuple(repo for repo in (svg_repo, html_repo, bridge_repo) if repo is not None)
    if any(left.is_relative_to(right) or right.is_relative_to(left)
           for index, left in enumerate(repos) for right in repos[index + 1:]):
        raise ValueError("coverage requires two independent owner checkouts")
    if (not output.is_absolute() or output.resolve() != output
            or any(output.is_relative_to(repo) for repo in repos)):
        raise ValueError("pair evidence requires a canonical path outside both checkouts")
    output.mkdir(mode=0o700)
    environment = dict(os.environ)
    cargo_home = Path(environment.get("CARGO_HOME", str(Path.home() / ".cargo")))
    owner_commit = _clean_revision(output, "svg-before", svg_repo, environment)
    html_commit = _clean_revision(output, "html-before", html_repo, environment)
    version = _owner_version(svg_repo, SVG_PACKAGE)
    bridge_version = _owner_version(bridge_repo, BRIDGE_PACKAGE) if bridge_repo is not None else None
    host, llvm_bin = _host_and_llvm_bin(output, html_repo, environment)
    suffix = ".exe" if os.name == "nt" else ""
    profdata = _binding(llvm_bin / f"llvm-profdata{suffix}", "Rust llvm-profdata")
    cov = _binding(llvm_bin / f"llvm-cov{suffix}", "Rust llvm-cov")
    argv = paired_metadata_arguments(_cargo_command(), host)
    metadata = _run(output, "html-locked-metadata", argv, html_repo, environment)
    source = _registry_source(metadata, html_repo, version)
    bridge_source = (_registry_source(metadata, html_repo, bridge_version, package=BRIDGE_PACKAGE)
                     if bridge_version is not None else None)
    if svg_archive is None:
        svg_archive = _cache_archive(source, cargo_home)
    else:
        _registry_directory(source, cargo_home)
    package = PackageInputs(SVG_PACKAGE, version, owner_commit, html_repo / "Cargo.lock",
                            svg_archive, svg_repo, source)
    verified = verify_dependency_source(**asdict(package))
    bridge_commit = _clean_revision(output, "bridge-before", bridge_repo, environment) if bridge_repo else None
    bridge_verified = None
    if include_bridge:
        assert (bridge_repo is not None and bridge_version is not None
                and bridge_source is not None and bridge_commit is not None)
        if bridge_archive is None:
            bridge_archive = _cache_archive(bridge_source, cargo_home, BRIDGE_PACKAGE)
        else:
            _registry_directory(bridge_source, cargo_home, BRIDGE_PACKAGE)
        bridge_verified = verify_dependency_source(
            package=BRIDGE_PACKAGE, version=bridge_version, owner_commit=bridge_commit,
            lockfile=html_repo / "Cargo.lock", archive=bridge_archive,
            owner_root=bridge_repo, dependency_root=bridge_source,
        )

    verification = output / "verification"
    verification.mkdir()
    if shared_workspace:
        workspace = output / "workspace"
        svg_source, lock_sha256 = _prepare_collection_workspace(
            workspace, svg_repo, html_repo, host, output, environment,
            bridge=bridge_repo if include_bridge else None,
        )
        shared = _collect(output, workspace, "shared", environment, source=svg_source,
                          include_bridge=include_bridge)
        verify_shared_workspace(workspace, svg_repo, html_repo,
                               bridge=bridge_repo if include_bridge else None)
        result = verify_shared_dependency(package=package, collection=shared, workspace=workspace,
                                          lock_sha256=lock_sha256, target=host,
                                          llvm_profdata=profdata, llvm_cov=cov, output=verification,
                                          include_bridge=include_bridge,
                                          bridge_lock=bridge_repo / "Cargo.lock" if bridge_repo is not None else None)
        verify_shared_workspace(workspace, svg_repo, html_repo,
                               bridge=bridge_repo if include_bridge else None)
    else:
        owner = _collect(output, svg_repo, "svg", environment)
        consumer = _collect(output, html_repo, "html", environment, source=source)
        result = verify_dependency_pair(package=package, owner=owner, dependency=consumer, target=host,
                                        llvm_profdata=profdata, llvm_cov=cov, output=verification)
    if (_clean_revision(output, "svg-after", svg_repo, environment) != owner_commit
            or _clean_revision(output, "html-after", html_repo, environment) != html_commit
            or (bridge_repo is not None
                and _clean_revision(output, "bridge-after", bridge_repo, environment) != bridge_commit)):
        raise ValueError("an owner revision changed during paired collection")
    if result["sourceSha256"] != verified.source_sha256 or result["lockSha256"] != verified.lock_sha256:
        raise ValueError("locked package inputs changed during paired collection")
    result["htmlCommit"] = html_commit
    if bridge_verified is not None:
        result["bridgeCommit"] = bridge_commit
        result["bridgeArchiveSha256"] = bridge_verified.archive_sha256
        result["bridgeSourceSha256"] = bridge_verified.source_sha256
    receipt = output / "result.json"
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True)
        stream.write("\n")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg-repo", required=True, type=Path)
    parser.add_argument("--html-repo", required=True, type=Path)
    parser.add_argument("--svg-archive", type=Path, help="override the Cargo cache with the exact candidate archive")
    parser.add_argument("--bridge-repo", type=Path)
    parser.add_argument("--bridge-archive", type=Path)
    parser.add_argument("--include-bridge", action="store_true")
    parser.add_argument("--shared-workspace", action="store_true", help="measure both suites in one Cargo context")
    parser.add_argument("--output", required=True, type=Path, help="new evidence directory")
    args = parser.parse_args(argv)
    try:
        result = run_pair(svg_repo=args.svg_repo, html_repo=args.html_repo, output=args.output,
                          svg_archive=args.svg_archive, shared_workspace=args.shared_workspace,
                          bridge_repo=args.bridge_repo, bridge_archive=args.bridge_archive,
                          include_bridge=args.include_bridge)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError) as error:
        print(f"paired coverage gate failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
