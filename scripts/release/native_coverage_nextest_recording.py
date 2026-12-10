#!/usr/bin/env python3
"""Read a bounded Nextest store export and bind its selected binaries."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import uuid
import zipfile
from pathlib import Path
from typing import cast

from native_coverage_dependency_tree import _file_identity


class NextestRecordingError(ValueError):
    """Raised when a Nextest recording is not an authenticated reusable run."""


MAX_MANIFEST_BYTES = 1024 * 1024
MAX_TEST_LIST_BYTES = 64 * 1024 * 1024
EXPECTED_NEXTEST_VERSION = "0.9.148"


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise NextestRecordingError(f"{label} must be an object")
    return cast(dict[str, object], value)


def _string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise NextestRecordingError(f"{label} must be a non-empty string")
    return value


def _sha256(path: Path) -> str:
    with path.open("rb") as source:
        before = _file_identity(os.fstat(source.fileno()))
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        if _file_identity(path.lstat()) != before:
            raise NextestRecordingError("bound Nextest file changed during hashing")
    return digest


def _canonical_file(path: Path, label: str) -> Path:
    if not path.is_absolute():
        raise NextestRecordingError(f"{label} must be absolute")
    try:
        metadata = path.lstat()
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise NextestRecordingError(f"{label} is unavailable") from error
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode) or resolved != path:
        raise NextestRecordingError(f"{label} must be a canonical regular file")
    cursor = Path(path.anchor)
    try:
        for part in path.relative_to(cursor).parts[:-1]:
            cursor /= part
            if stat.S_ISLNK(cursor.lstat().st_mode):
                raise NextestRecordingError(f"{label} has a symlink parent")
    except OSError as error:
        raise NextestRecordingError(f"{label} parent is unavailable") from error
    return path


def _canonical_directory(path: Path, label: str) -> Path:
    if not path.is_absolute():
        raise NextestRecordingError(f"{label} must be absolute")
    try:
        metadata = path.lstat()
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise NextestRecordingError(f"{label} is unavailable") from error
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode) or resolved != path:
        raise NextestRecordingError(f"{label} must be a canonical directory")
    return path


def _manifest_run(manifest: dict[str, object], run_id: str) -> dict[str, object]:
    if set(manifest) != {"format-version", "run"}:
        raise NextestRecordingError("unknown Nextest manifest schema")
    format_version = _object(manifest["format-version"], "Nextest format version")
    if set(format_version) != {"major", "minor"} or format_version != {"major": 1, "minor": 0}:
        raise NextestRecordingError("Nextest format version differs from the fixed producer")
    run = _object(manifest["run"], "Nextest run")
    expected_run_fields = {"run-id", "store-format-version", "store-format-minor-version", "nextest-version",
                           "started-at", "last-written-at", "duration-secs", "cli-args", "build-scope-args",
                           "env-vars", "parent-run-id", "sizes", "status"}
    if set(run) != expected_run_fields or run["run-id"] != run_id:
        raise NextestRecordingError("Nextest run identity differs from the requested UUID")
    try:
        if str(uuid.UUID(run_id)) != run_id:
            raise ValueError
    except ValueError as error:
        raise NextestRecordingError("run UUID is not canonical") from error
    if run["nextest-version"] != EXPECTED_NEXTEST_VERSION or run["store-format-version"] != 2 or run["store-format-minor-version"] != 1:
        raise NextestRecordingError("Nextest version differs from the fixed producer")
    if run["parent-run-id"] is not None:
        raise NextestRecordingError("retry recordings are not reusable by this reader")
    status = _object(run["status"], "Nextest status")
    if set(status) != {"status", "initial-run-count", "passed", "failed", "exit-code"}:
        raise NextestRecordingError("Nextest status schema differs from the fixed producer")
    if (status["status"] != "completed" or type(status["initial-run-count"]) is not int
            or status["initial-run-count"] <= 0 or type(status["passed"]) is not int
            or type(status["failed"]) is not int or status["passed"] < 0 or status["failed"] < 0
            or status["passed"] + status["failed"] != status["initial-run-count"]
            or status["failed"] != 0 or status["passed"] != status["initial-run-count"]
            or status["exit-code"] != 0):
        raise NextestRecordingError("Nextest run status is not a completed successful run")
    return status


def _member(archive: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
    matches = [info for info in archive.infolist() if info.filename == name]
    if len(matches) != 1 or matches[0].is_dir():
        raise NextestRecordingError(f"Nextest recording must contain one {name}")
    return matches[0]


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise NextestRecordingError("Nextest JSON has duplicate fields")
    return fields


def _json_member(archive: zipfile.ZipFile, name: str, limit: int) -> dict[str, object]:
    info = _member(archive, name)
    if info.file_size > limit:
        raise NextestRecordingError(f"Nextest {name} exceeds its size limit")
    with archive.open(info) as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise NextestRecordingError(f"Nextest {name} exceeds its size limit")
    return _object(json.loads(data, object_pairs_hook=_unique_fields), name)


def _archive_metadata(path: Path) -> tuple[dict[str, object], dict[str, object]]:
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = _json_member(archive, "manifest.json", MAX_MANIFEST_BYTES)
            with archive.open(_member(archive, "store.zip")) as stream, zipfile.ZipFile(stream) as store:
                listing = _json_member(store, "meta/test-list.json", MAX_TEST_LIST_BYTES)
            return manifest, listing
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile, json.JSONDecodeError) as error:
        raise NextestRecordingError("Nextest recording metadata is invalid") from error


def read_recording(archive: Path, archive_sha256: str, run_id: str, target: Path) -> dict[str, object]:
    """Return only safe binary/run fields from a completed non-retry store export."""
    if len(archive_sha256) != 64 or any(char not in "0123456789abcdef" for char in archive_sha256):
        raise NextestRecordingError("archive SHA-256 is invalid")
    archive = _canonical_file(archive, "Nextest archive")
    target = _canonical_directory(target, "coverage target")
    archive_identity = _file_identity(archive.lstat())
    if _sha256(archive) != archive_sha256:
        raise NextestRecordingError("Nextest archive SHA-256 differs from its binding")
    manifest, listing = _archive_metadata(archive)
    expected = _manifest_run(manifest, run_id)["initial-run-count"]
    build = _object(listing.get("rust-build-meta"), "Nextest Rust build metadata")
    if build.get("target-directory") != str(target):
        raise NextestRecordingError("Nextest target directory differs from its binding")
    suites = _object(listing.get("rust-suites"), "Nextest Rust suites")
    binaries: list[dict[str, object]] = []
    identities: set[tuple[int, int]] = set()
    total = 0
    for suite_id, raw_suite in sorted(suites.items()):
        suite = _object(raw_suite, "Rust suite")
        if not suite_id or suite.get("binary-id") != suite_id:
            raise NextestRecordingError("Rust suite schema is unknown")
        testcases = _object(suite.get("testcases"), "Rust suite testcases")
        matches = 0
        for raw_case in testcases.values():
            case = _object(raw_case, "Nextest testcase")
            filter_match = _object(case.get("filter-match"), "Nextest filter match")
            status = filter_match.get("status")
            if status == "matches":
                matches += 1
            elif status != "mismatch":
                raise NextestRecordingError("unknown Nextest filter-match status")
        if not matches:
            continue
        binary = _canonical_file(Path(_string(suite.get("binary-path"), "binary path")), "Nextest binary")
        if not binary.is_relative_to(target):
            raise NextestRecordingError("Nextest binary is outside the coverage target")
        identity = _file_identity(binary.lstat())
        key = identity[:2]
        if key in identities:
            raise NextestRecordingError("duplicate Nextest binary identity")
        identities.add(key)
        digest = _sha256(binary)
        if _file_identity(binary.lstat()) != identity:
            raise NextestRecordingError("Nextest binary changed during receipt collection")
        binaries.append({"binaryId": suite_id, "binaryPath": str(binary),
                         "binarySha256": digest, "matchedTests": matches})
        total += matches
    if total != expected or not binaries:
        raise NextestRecordingError("Nextest run summary does not match suite filter counts")
    if _sha256(archive) != archive_sha256 or _file_identity(archive.lstat()) != archive_identity:
        raise NextestRecordingError("recording input changed while reading")
    return {"schema": "krr-native-nextest-recording-v1", "runId": run_id,
            "nextestVersion": EXPECTED_NEXTEST_VERSION, "binaries": binaries, "matchedTests": total}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--target", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(read_recording(args.archive, args.archive_sha256, args.run_id, args.target), sort_keys=True))
        return 0
    except (NextestRecordingError, OSError) as error:
        print(f"Nextest recording rejected: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
