"""Apply the existing owner coverage policy to two source-bound collections."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import cast

from native_coverage_cargo_artifact import (
    read_library_compilation,
    require_same_library_compilation,
    verify_resolved_dependency_closure,
)
from native_coverage_dependency_llvm import FileBinding, _verify_stable, merge_and_export
from native_coverage_dependency_report import validate_dependency_union_report
from native_coverage_dependency_source import verify_dependency_source
from native_coverage_nextest_recording import read_recording
from native_coverage_result import JsonObject


@dataclass(frozen=True)
class PackageInputs:
    package: str
    version: str
    owner_commit: str
    lockfile: Path
    archive: Path
    owner_root: Path
    dependency_root: Path


@dataclass(frozen=True)
class Collection:
    """Files captured by a single producer run under its repository lock."""

    cargo_metadata: FileBinding
    cargo_events: FileBinding
    nextest_archive: FileBinding
    nextest_run_id: str
    target_directory: Path
    profiles: tuple[FileBinding, ...]
    explicit_target: bool = True
    rustc_facts: FileBinding | None = None
    rustc_target_cfg: FileBinding | None = None


def _record(binding: FileBinding) -> str:
    return f"{binding.path}={binding.digest}"


def _recorded_binaries(collection: Collection) -> list[str]:
    proof = read_recording(collection.nextest_archive.path, collection.nextest_archive.digest,
                           collection.nextest_run_id, collection.target_directory)
    rows = cast(list[JsonObject], proof["binaries"])
    return [f"{row['binaryPath']}={row['binarySha256']}" for row in rows]


def verify_dependency_pair(
    *, package: PackageInputs, owner: Collection, dependency: Collection, target: str,
    llvm_profdata: FileBinding, llvm_cov: FileBinding, output: Path,
) -> JsonObject:
    """Verify authenticated runs; the callers still own run creation and resource admission."""
    if (not output.is_absolute() or output.resolve(strict=True) != output or not output.is_dir()
            or any(output.iterdir())):
        raise ValueError("coverage pair output must be an empty canonical directory")
    if owner.nextest_run_id == dependency.nextest_run_id or owner.target_directory == dependency.target_directory:
        raise ValueError("coverage pair must come from distinct owner and consumer runs")
    if owner.explicit_target != dependency.explicit_target:
        raise ValueError("coverage pair must use the same Cargo target selection mode")
    if not owner.profiles or not dependency.profiles:
        raise ValueError("both coverage runs must have physical LLVM profiles")

    files = (owner.cargo_metadata, owner.cargo_events, owner.nextest_archive, *owner.profiles,
             dependency.cargo_metadata, dependency.cargo_events, dependency.nextest_archive, *dependency.profiles,
             llvm_profdata, llvm_cov)
    if owner.rustc_facts is not None or dependency.rustc_facts is not None:
        if (owner.rustc_facts is None or dependency.rustc_facts is None
                or owner.rustc_facts.digest != dependency.rustc_facts.digest):
            raise ValueError("coverage owner and consumer used different Rust toolchains")
        files += (owner.rustc_facts, dependency.rustc_facts)
    _verify_stable(files)
    if owner.rustc_facts is not None:
        host = [line for line in owner.rustc_facts.path.read_text().splitlines() if line.startswith("host: ")]
        if host != [f"host: {target}"]:
            raise ValueError("coverage target differs from the recorded Rust host")
    source = verify_dependency_source(**asdict(package))
    native = read_library_compilation(
        metadata=owner.cargo_metadata, events=owner.cargo_events,
        manifest=package.owner_root / "Cargo.toml", package=package.package, version=package.version,
        target=target, output_root=owner.target_directory, registry_dependency=False,
        explicit_target=owner.explicit_target,
    )
    external = read_library_compilation(
        metadata=dependency.cargo_metadata, events=dependency.cargo_events,
        manifest=package.dependency_root / "Cargo.toml", package=package.package, version=package.version,
        target=target, output_root=dependency.target_directory, registry_dependency=True,
        explicit_target=dependency.explicit_target,
    )
    owner_dependencies = verify_resolved_dependency_closure(
        metadata=owner.cargo_metadata, events=owner.cargo_events,
        lockfile=package.owner_root / "Cargo.lock", package=package.package,
        version=package.version, manifest=package.owner_root / "Cargo.toml",
    )
    external_dependencies = verify_resolved_dependency_closure(
        metadata=dependency.cargo_metadata, events=dependency.cargo_events,
        lockfile=package.lockfile, package=package.package,
        version=package.version, manifest=package.dependency_root / "Cargo.toml", lock_sha256=source.lock_sha256,
    )
    if owner_dependencies != external_dependencies:
        raise ValueError("owner and registry resolved dependency closures differ")
    require_same_library_compilation(native, external)
    owner_objects = _recorded_binaries(owner)
    dependency_objects = _recorded_binaries(dependency)

    def export(name: str, profiles: tuple[FileBinding, ...], binaries: list[str]) -> object:
        destination = output / name
        destination.mkdir()
        result = merge_and_export(
            profdata=[_record(profile) for profile in profiles], binary=binaries,
            llvm_profdata=_record(llvm_profdata), llvm_cov=_record(llvm_cov), output_dir=destination,
        )
        with Path(cast(str, result["export"])).open("rb") as stream:
            return json.load(stream)

    native_report = export("owner", owner.profiles, owner_objects)
    dependency_report = export("consumer", dependency.profiles, dependency_objects)
    combined = export("combined", owner.profiles + dependency.profiles, owner_objects + dependency_objects)
    _verify_stable(files)
    totals = validate_dependency_union_report(
        native_report, dependency_report, combined, virtual_root=f"/krr/coverage/{package.package}",
        source_paths=source.rust_sources, owner=package.package,
        physical_roots=(str(package.owner_root), str(package.dependency_root)),
    )
    return {"schema": "krr-native-dependency-coverage-pair-v1", "package": source.package,
            "version": source.version, "ownerCommit": source.owner_commit, "sourceSha256": source.source_sha256,
            "archiveSha256": source.archive_sha256, "lockSha256": source.lock_sha256,
            "ownerRunId": owner.nextest_run_id, "dependencyRunId": dependency.nextest_run_id,
            "rustcFactsSha256": owner.rustc_facts.digest if owner.rustc_facts is not None else None,
            "compilation": asdict(native), "lines": totals}
