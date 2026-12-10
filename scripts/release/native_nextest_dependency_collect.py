#!/usr/bin/env python3
"""Collect one source-bound side of the SVG/HTML dependency coverage pair."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import sys

import native_nextest_retry_artifacts as artifacts
import native_nextest_root_coverage as root_coverage
from native_coverage_dependency_llvm import FileBinding, _bound_file, _verify_stable
from native_coverage_dependency_pair import Collection
from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_coverage_nextest_recording import read_recording
from native_nextest_coverage_commands import (
    OWNER_PACKAGES, REPORT_DIRECTORY, nextest_user_config, owner_package_name,
    paired_metadata_arguments, paired_nextest_arguments, shared_nextest_arguments,
)

PROFILE_PREFIX = "krr-nextest-pair-"
VIRTUAL_SOURCE_ROOT = "/krr/coverage/katana-svg-engine"


class DependencyCollectionError(ValueError):
    """Raised when a paired coverage collection cannot be source-bound."""


def _canonical_directory(path: Path, label: str) -> Path:
    if not path.is_absolute():
        raise DependencyCollectionError(f"{label} must be absolute")
    try:
        metadata = path.lstat()
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise DependencyCollectionError(f"{label} is unavailable") from error
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode) or resolved != path:
        raise DependencyCollectionError(f"{label} must be a canonical physical directory")
    return path


def _remap_flags(environment: dict[str, str], source: Path) -> dict[str, str]:
    """Add exactly one virtual source mapping without changing existing flags."""
    result = dict(environment)
    raw = result.pop("RUSTFLAGS", "")
    encoded = result.get("CARGO_ENCODED_RUSTFLAGS")
    flags = (encoded.split("\x1f") if encoded else []) if encoded is not None else raw.split()
    if any(not flag or flag.startswith("--remap-path-prefix") for flag in flags):
        raise DependencyCollectionError("existing Rust flags conflict with paired coverage remap")
    result["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join((*flags, f"--remap-path-prefix={source}={VIRTUAL_SOURCE_ROOT}"))
    return result


def _reject_shared_target_overrides(environment: dict[str, str], cargo: list[str]) -> None:
    forbidden = {"RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "CARGO_BUILD_TARGET"}
    if any(key in environment for key in forbidden) or any(
            key.startswith(("CARGO_BUILD_RUSTC", "CARGO_UNSTABLE_")) for key in environment
    ):
        raise DependencyCollectionError("shared coverage cannot prove the Cargo target compiler")
    if {"CARGO_ALIAS_LLVM_COV", "CARGO_ALIAS_NEXTEST"}.intersection(environment):
        raise DependencyCollectionError("shared coverage cannot prove the Cargo command")
    default_cargo = shutil.which("cargo", path=environment.get("PATH", os.defpath))
    if default_cargo is None or cargo not in (["cargo"], [default_cargo]):
        raise DependencyCollectionError("shared coverage requires the default Cargo command")
    encoded = environment.get("CARGO_ENCODED_RUSTFLAGS", "")
    flags = encoded.split("\x1f") if encoded else []
    if any(flag == "--target" or flag.startswith("--target=") for flag in flags):
        raise DependencyCollectionError("shared coverage cannot prove the Cargo target flags")


def _binding(path: Path, label: str) -> FileBinding:
    try:
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise DependencyCollectionError(f"{label} is not a physical regular file")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        return _bound_file(f"{path}={digest}", label)
    except OSError as error:
        raise DependencyCollectionError(f"{label} cannot be read") from error


def _shared_compiler_configs(repo: Path, environment: dict[str, str]) -> tuple[FileBinding, ...]:
    build_tools = Path(__file__).resolve().parents[1] / "build"
    sys.path.insert(0, str(build_tools))
    try:
        import cargo_capacity_guard as guard
    finally:
        sys.path.remove(str(build_tools))
    if not guard.__file__ or Path(guard.__file__).resolve() != build_tools / "cargo_capacity_guard.py":
        raise DependencyCollectionError("shared Cargo configuration validator origin differs")
    try:
        selection = guard.validate_build_selection(repo, environment, require_default_compiler=True)
    except RuntimeError as error:
        raise DependencyCollectionError(str(error)) from error
    return tuple(_binding(path, "Cargo configuration") for path in selection)


def _new_run_id(repo: Path, before: set[str]) -> str:
    try:
        added = artifacts.recorded_run_ids(repo) - before
    except (OSError, ValueError) as error:
        raise DependencyCollectionError("Nextest run records could not be enumerated") from error
    if len(added) != 1:
        raise DependencyCollectionError("paired Nextest collection must create exactly one run UUID")
    return next(iter(added))


def _profiles(target: Path, attempt: str) -> tuple[FileBinding, ...]:
    found = sorted(target.glob(f"{PROFILE_PREFIX}{attempt}-*.profraw"))
    if not found:
        raise DependencyCollectionError("paired collection produced no attempt-bound LLVM profiles")
    bindings = tuple(_binding(path, "LLVM profile") for path in found)
    if len({entry.path for entry in bindings}) != len(bindings):
        raise DependencyCollectionError("paired collection contains duplicate LLVM profiles")
    return bindings


def _cargo_command() -> list[str]:
    command = shlex.split(os.environ.get("CARGO", "cargo"))
    if not command:
        raise DependencyCollectionError("CARGO must name the existing Cargo command")
    return command


def _run(attempt: Path, stage: str, argv: list[str], repo: Path, environment: dict[str, str]) -> Path:
    if root_coverage._execute(attempt, stage, argv, repo, environment) != 0:
        raise DependencyCollectionError(f"paired coverage {stage} failed")
    return attempt / stage / "stdout.raw"


def _record_toolchain(attempt: Path, repo: Path, cargo: list[str],
                      environment: dict[str, str]) -> tuple[str, FileBinding]:
    wrapper = _run(attempt, "llvm-cov-version", [*cargo, "llvm-cov", "--version"], repo, environment)
    if wrapper.read_text().strip() != "cargo-llvm-cov 0.9.4":
        raise DependencyCollectionError("paired coverage requires cargo-llvm-cov 0.9.4")
    nextest = _run(attempt, "nextest-version", [*cargo, "nextest", "--version"], repo, environment)
    if nextest.read_text().split()[:2] != ["cargo-nextest", "0.9.148"]:
        raise DependencyCollectionError("paired coverage requires Nextest 0.9.148")
    rustc = _run(attempt, "rustc-version", ["rustc", "-vV"], repo, environment)
    hosts = [line.removeprefix("host: ") for line in rustc.read_text().splitlines() if line.startswith("host: ")]
    if len(hosts) != 1:
        raise DependencyCollectionError("paired coverage cannot determine the Rust host target")
    return hosts[0], _binding(rustc, "Rust compiler facts")


def _record_target_cfg(attempt: Path, repo: Path, host: str,
                       environment: dict[str, str], stage: str) -> FileBinding:
    flags = environment["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
    # llvm-cov 0.9.4 のwrapperはCargoのtarget照会に計測用のflagを加えない。
    output = _run(attempt, stage, ["rustc", "--print", "cfg", "--target", host, *flags], repo, environment)
    return _binding(output, "Rust target cfg")


def _verify_cargo_source(metadata: Path, repo: Path, owner: str, source: Path) -> None:
    parsed = json.loads(metadata.read_bytes())
    if not isinstance(parsed, dict) or parsed.get("workspace_root") != str(repo):
        raise DependencyCollectionError("Cargo metadata is outside the admitted workspace")
    packages = parsed.get("packages")
    if not isinstance(packages, list) or any(not isinstance(row, dict) for row in packages):
        raise DependencyCollectionError("Cargo metadata packages are invalid")
    candidates = [row for row in packages if row.get("name") == OWNER_PACKAGES["svg"]]
    expected_source = None if owner == "svg" else CRATES_IO_SOURCE
    if (len(candidates) != 1 or candidates[0].get("source") != expected_source
            or candidates[0].get("manifest_path") != str(source / "Cargo.toml")):
        raise DependencyCollectionError("Cargo selected a different SVG source than the remap")


def _verify_shared_workspace_metadata(
    metadata: Path, repo: Path, svg_source: Path, *, include_bridge: bool = False,
) -> None:
    parsed = json.loads(metadata.read_bytes())
    if not isinstance(parsed, dict) or parsed.get("workspace_root") != str(repo):
        raise DependencyCollectionError("shared Cargo metadata is outside the admitted workspace")
    packages = parsed.get("packages")
    members = parsed.get("workspace_members")
    if (not isinstance(packages, list) or any(not isinstance(row, dict) for row in packages)
            or not isinstance(members, list) or any(not isinstance(item, str) for item in members)):
        raise DependencyCollectionError("shared Cargo workspace metadata is invalid")
    member_ids = set(members)
    rows = [row for row in packages if row.get("id") in member_ids]
    expected = {
        (OWNER_PACKAGES["svg"], str(svg_source / "Cargo.toml")),
        (OWNER_PACKAGES["html"], str(repo / "html" / "Cargo.toml")),
    }
    if include_bridge:
        expected.add((OWNER_PACKAGES["bridge"], str(repo / "bridge" / "Cargo.toml")))
    actual = {(row.get("name"), row.get("manifest_path")) for row in rows}
    expected_count = 3 if include_bridge else 2
    if (len(members) != expected_count or len(member_ids) != expected_count
            or len(rows) != expected_count or actual != expected):
        raise DependencyCollectionError("shared workspace members do not match the admitted owner set")


def collect_dependency_coverage(
    repo: Path,
    owner: str,
    *,
    html_source_root: Path | None = None,
    threads: str | None = None,
) -> Collection:
    """Run one authenticated SVG/HTML collection and return bound artifacts."""
    if owner not in {"svg", "html"}:
        raise DependencyCollectionError("paired coverage owner must be svg or html")
    repo = _canonical_directory(repo, "coverage repository")
    if owner == "svg":
        source = repo
    else:
        if html_source_root is None:
            raise DependencyCollectionError("HTML Cargo registry source root is required")
        source = _canonical_directory(html_source_root, "HTML Cargo registry source root")

    package = root_coverage._installed_validation(repo)
    if package is None or owner_package_name(repo) != OWNER_PACKAGES[owner]:
        raise DependencyCollectionError("paired coverage requires the installed validation and matching owner")
    root_coverage._initialize_owner_capacity(repo, package)
    root_coverage.local._ensure_report_directory(repo)
    with root_coverage._root_lock(repo / REPORT_DIRECTORY / "root-nextest-producer.lock"):
        target = repo / "target/llvm-cov-target"
        environment = _remap_flags(root_coverage._child_environment(repo), source)
        environment["NEXTEST_EXPERIMENTAL_RECORD"] = "1"
        state = repo / "target/nextest-root-state"
        before = artifacts.recorded_run_ids(repo) if state.is_dir() else set()
        attempt = root_coverage._attempt_directory(repo)
        cargo = _cargo_command()
        host, toolchain = _record_toolchain(attempt, repo, cargo, environment)
        metadata_command = paired_metadata_arguments(cargo, host)
        metadata_path = _run(attempt, "metadata-before", metadata_command, repo, environment)
        _verify_cargo_source(metadata_path, repo, owner, source)
        metadata = _binding(metadata_path, "Cargo metadata")

        environment["LLVM_PROFILE_FILE_NAME"] = f"{PROFILE_PREFIX}{attempt.name}-%4m.profraw"
        arguments = paired_nextest_arguments(
            repo, owner, threads if threads is not None else os.environ.get("TEST_THREADS", "1")
        )
        tests_command = root_coverage._guarded(repo, "--coverage-collection-domain", cargo, arguments)
        events_path = _run(attempt, "tests", tests_command, repo, environment)
        run_id = _new_run_id(repo, before)

        archive = attempt / "nextest-recording.zip"
        export_command = [
            *cargo, "nextest", "store", "export", run_id,
            "--archive-file", str(archive), "--no-pager",
            "--manifest-path", str(repo / "Cargo.toml"),
            "--user-config-file", str(nextest_user_config(repo)),
        ]
        _run(attempt, "nextest-export", export_command, repo, environment)
        target = _canonical_directory(target, "coverage target")
        archive_binding = _binding(archive, "Nextest archive")
        read_recording(archive, archive_binding.digest, run_id, target)

        after = _run(attempt, "metadata-after", metadata_command, repo, environment)
        if _binding(after, "Cargo metadata after collection").digest != metadata.digest:
            raise DependencyCollectionError("Cargo metadata changed during paired coverage")
        events = _binding(events_path, "Cargo machine events")
        profiles = _profiles(target, attempt.name)
        files = (metadata, events, archive_binding, toolchain, *profiles)
        _verify_stable(files)
        return Collection(
            cargo_metadata=metadata,
            cargo_events=events,
            nextest_archive=archive_binding,
            nextest_run_id=run_id,
            target_directory=target,
            profiles=profiles,
            explicit_target=False,
            rustc_facts=toolchain,
        )


def collect_shared_coverage(
    repo: Path,
    svg_source: Path,
    *,
    threads: str | None = None,
    include_bridge: bool = False,
) -> Collection:
    """Collect one normal Nextest run from the admitted two-member workspace."""
    repo = _canonical_directory(repo, "shared coverage repository")
    svg_source = _canonical_directory(svg_source, "shared SVG source")
    _canonical_directory(repo / "html", "shared HTML member")
    if include_bridge:
        _canonical_directory(repo / "bridge", "shared Bridge member")
    package = root_coverage._installed_validation(repo)
    if package is None:
        raise DependencyCollectionError("shared coverage requires the installed validation package")
    root_coverage._initialize_owner_capacity(repo, package)
    root_coverage.local._ensure_report_directory(repo)
    with root_coverage._root_lock(repo / REPORT_DIRECTORY / "root-nextest-producer.lock"):
        target = repo / "target/llvm-cov-target"
        environment = _remap_flags(root_coverage._child_environment(repo), svg_source)
        cargo = _cargo_command()
        _reject_shared_target_overrides(environment, cargo)
        compiler_configs = _shared_compiler_configs(repo, environment)
        environment["NEXTEST_EXPERIMENTAL_RECORD"] = "1"
        state = repo / "target/nextest-root-state"
        before = artifacts.recorded_run_ids(repo) if state.is_dir() else set()
        attempt = root_coverage._attempt_directory(repo)
        host, toolchain = _record_toolchain(attempt, repo, cargo, environment)
        target_cfg = _record_target_cfg(attempt, repo, host, environment, "rustc-target-cfg")
        metadata_command = paired_metadata_arguments(cargo, host)
        metadata_path = _run(attempt, "metadata-before", metadata_command, repo, environment)
        _verify_shared_workspace_metadata(metadata_path, repo, svg_source, include_bridge=include_bridge)
        metadata = _binding(metadata_path, "Cargo metadata")

        environment["LLVM_PROFILE_FILE_NAME"] = f"{PROFILE_PREFIX}{attempt.name}-%4m.profraw"
        arguments = shared_nextest_arguments(
            repo, threads if threads is not None else os.environ.get("TEST_THREADS", "1")
        )
        tests_command = root_coverage._guarded(repo, "--coverage-collection-domain", cargo, arguments)
        events_path = _run(attempt, "tests", tests_command, repo, environment)
        run_id = _new_run_id(repo, before)
        archive = attempt / "nextest-recording.zip"
        export_command = [
            *cargo, "nextest", "store", "export", run_id,
            "--archive-file", str(archive), "--no-pager",
            "--manifest-path", str(repo / "Cargo.toml"),
            "--user-config-file", str(nextest_user_config(repo)),
        ]
        _run(attempt, "nextest-export", export_command, repo, environment)
        target = _canonical_directory(target, "coverage target")
        archive_binding = _binding(archive, "Nextest archive")
        read_recording(archive, archive_binding.digest, run_id, target)
        after = _run(attempt, "metadata-after", metadata_command, repo, environment)
        if _binding(after, "Cargo metadata after collection").digest != metadata.digest:
            raise DependencyCollectionError("Cargo metadata changed during shared coverage")
        events = _binding(events_path, "Cargo machine events")
        profiles = _profiles(target, attempt.name)
        target_cfg_after = _record_target_cfg(attempt, repo, host, environment, "rustc-target-cfg-after")
        if target_cfg_after.digest != target_cfg.digest:
            raise DependencyCollectionError("Rust target cfg changed during shared coverage")
        if _shared_compiler_configs(repo, environment) != compiler_configs:
            raise DependencyCollectionError("Cargo configuration changed during shared coverage")
        files = (metadata, events, archive_binding, toolchain, target_cfg, target_cfg_after,
                 *compiler_configs, *profiles)
        _verify_stable(files)
        return Collection(
            cargo_metadata=metadata,
            cargo_events=events,
            nextest_archive=archive_binding,
            nextest_run_id=run_id,
            target_directory=target,
            profiles=profiles,
            explicit_target=False,
            rustc_facts=toolchain,
            rustc_target_cfg=target_cfg,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--owner", choices=("svg", "html", "shared"), required=True)
    parser.add_argument("--html-source-root", type=Path)
    parser.add_argument("--shared-svg-source", type=Path)
    parser.add_argument("--include-bridge", action="store_true")
    parser.add_argument("--receipt-file", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.owner == "shared":
            if args.shared_svg_source is None:
                raise DependencyCollectionError("shared coverage requires --shared-svg-source")
            collection = collect_shared_coverage(
                args.repo, args.shared_svg_source, include_bridge=args.include_bridge,
            )
        else:
            if args.include_bridge:
                raise DependencyCollectionError("--include-bridge requires --owner shared")
            collection = collect_dependency_coverage(
                args.repo, args.owner, html_source_root=args.html_source_root,
            )
        bindings = asdict(collection)
        if collection.rustc_target_cfg is None:
            bindings.pop("rustc_target_cfg")
        receipt = json.dumps({"schema": "krr-native-dependency-collection-v1", **bindings},
                             default=str, sort_keys=True)
        if args.receipt_file is None:
            print(receipt)
        else:
            with args.receipt_file.open("x", encoding="utf-8") as stream:
                stream.write(receipt + "\n")
        return 0
    except (DependencyCollectionError, OSError, ValueError) as error:
        print(f"dependency coverage collection failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
