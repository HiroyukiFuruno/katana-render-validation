"""Match the instrumented library units reported by two real Cargo builds."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import cast

from native_coverage_dependency_llvm import FileBinding, _verify_stable
from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_coverage_result import JsonObject


class CargoCoverageArtifactError(ValueError):
    """Raised when the measured Cargo library unit is missing or differs by owner."""


@dataclass(frozen=True)
class LibraryCompilation:
    target: str
    features: tuple[str, ...]
    opt_level: str
    debuginfo: str | int | None
    debug_assertions: bool
    overflow_checks: bool


def _object(value: object, label: str) -> JsonObject:
    if not isinstance(value, dict):
        raise CargoCoverageArtifactError(f"invalid {label}")
    return cast(JsonObject, value)


def _unique_fields(pairs: list[tuple[str, object]]) -> JsonObject:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise CargoCoverageArtifactError("Cargo output contains duplicate JSON fields")
    return fields


def _load_object(raw: str, label: str) -> JsonObject:
    try:
        return _object(json.loads(raw, object_pairs_hook=_unique_fields), label)
    except json.JSONDecodeError as error:
        raise CargoCoverageArtifactError(f"invalid {label} JSON") from error


def _package(metadata: JsonObject, name: str, version: str, manifest: Path, source: str | None) -> JsonObject:
    packages = metadata.get("packages")
    if not isinstance(packages, list) or any(not isinstance(row, dict) for row in packages):
        raise CargoCoverageArtifactError("invalid Cargo packages")
    matches = [row for row in packages if (row.get("name"), row.get("version")) == (name, version)]
    if len(matches) != 1:
        raise CargoCoverageArtifactError("measured Cargo package is not unique")
    package = matches[0]
    if (package.get("source") != source or package.get("manifest_path") != str(manifest)
            or not isinstance(package.get("id"), str) or not package["id"]):
        raise CargoCoverageArtifactError("measured Cargo package origin differs")
    return package


def _library(package: JsonObject, manifest: Path) -> JsonObject:
    targets = package.get("targets")
    if not isinstance(targets, list) or any(not isinstance(target, dict) for target in targets):
        raise CargoCoverageArtifactError("invalid Cargo targets")
    libraries = [target for target in targets if target.get("kind") == ["lib"]]
    if len(libraries) != 1:
        raise CargoCoverageArtifactError("measured Cargo library target is not unique")
    library = libraries[0]
    source = library.get("src_path")
    if (not isinstance(source, str) or not Path(source).is_relative_to(manifest.parent)
            or not isinstance(library.get("name"), str)):
        raise CargoCoverageArtifactError("library target is outside the admitted source")
    return library


def _compiled_library(events: FileBinding, package: JsonObject, library: JsonObject) -> JsonObject:
    artifact = None
    finished = False
    with events.path.open(encoding="utf-8") as records:
        for line in records:
            if not line.strip():
                continue
            row = _load_object(line, "Cargo build event")
            if finished:
                raise CargoCoverageArtifactError("Cargo output continues after the terminal build event")
            if row.get("reason") == "build-finished":
                if row.get("success") is not True:
                    raise CargoCoverageArtifactError("Cargo build did not finish successfully")
                finished = True
            if row.get("reason") != "compiler-artifact" or row.get("package_id") != package["id"]:
                continue
            if row.get("target") != library:
                continue
            profile = _object(row.get("profile"), "Cargo profile")
            if profile.get("test") is True:
                continue
            if artifact is not None or profile.get("test") is not False:
                raise CargoCoverageArtifactError("production library artifact is ambiguous")
            artifact = row
    if artifact is None or not finished:
        raise CargoCoverageArtifactError("production library artifact or terminal build event is absent")
    return artifact


def read_library_compilation(
    *, metadata: FileBinding, events: FileBinding, manifest: Path,
    package: str, version: str, target: str, output_root: Path, registry_dependency: bool,
    explicit_target: bool = True,
) -> LibraryCompilation:
    """Read Cargo's selected production unit from an exact captured invocation."""
    if re.fullmatch(r"[a-zA-Z0-9_]+(?:-[a-zA-Z0-9_]+)+", target) is None:
        raise CargoCoverageArtifactError("invalid measured Rust target")
    if (not manifest.is_absolute() or manifest.resolve(strict=True) != manifest
            or not manifest.is_file() or manifest.name != "Cargo.toml"
            or not output_root.is_absolute() or output_root.resolve(strict=True) != output_root):
        raise CargoCoverageArtifactError("Cargo compile input paths are not canonical")
    _verify_stable((metadata, events))
    source = CRATES_IO_SOURCE if registry_dependency else None
    package_data = _package(_load_object(metadata.path.read_text(encoding="utf-8"), "Cargo metadata"),
                            package, version, manifest, source)
    artifact = _compiled_library(events, package_data, _library(package_data, manifest))
    if artifact.get("manifest_path") != str(manifest) or artifact.get("executable") is not None:
        raise CargoCoverageArtifactError("Cargo artifact is not the admitted library")
    profile = _object(artifact["profile"], "Cargo profile")
    debug = profile.get("debuginfo")
    if (set(profile) != {"opt_level", "debuginfo", "debug_assertions", "overflow_checks", "test"}
            or profile["opt_level"] not in ("0", "1", "2", "3", "s", "z")
            or not (debug is None or type(debug) is int and debug in (0, 1, 2)
                    or debug in ("none", "limited", "full", "line-directives-only", "line-tables-only"))
            or type(profile["debug_assertions"]) is not bool or type(profile["overflow_checks"]) is not bool):
        raise CargoCoverageArtifactError("invalid selected Cargo profile")
    features = artifact.get("features")
    if (not isinstance(features, list) or any(not isinstance(name, str) or not name for name in features)
            or len(features) != len(set(features))):
        raise CargoCoverageArtifactError("invalid selected Cargo features")
    filenames = artifact.get("filenames")
    if not isinstance(filenames, list) or any(not isinstance(path, str) for path in filenames):
        raise CargoCoverageArtifactError("invalid Cargo artifact files")
    libraries = [Path(path) for path in filenames if Path(path).suffix == ".rlib"]
    cargo_root = output_root / target if explicit_target else output_root
    expected = cargo_root / "krr-coverage" / "deps"
    if (len(libraries) != 1 or libraries[0].parent != expected or not libraries[0].is_file()
            or libraries[0].resolve(strict=True) != libraries[0]):
        raise CargoCoverageArtifactError("library was not built in the fixed target/profile output")
    _verify_stable((metadata, events))
    return LibraryCompilation(target, tuple(sorted(features)), cast(str, profile["opt_level"]),
                              cast(str | int | None, debug), cast(bool, profile["debug_assertions"]),
                              cast(bool, profile["overflow_checks"]))


def require_same_library_compilation(owner: LibraryCompilation, dependency: LibraryCompilation) -> None:
    if owner != dependency:
        raise CargoCoverageArtifactError("owner and registry library target, profile, or effective features differ")
