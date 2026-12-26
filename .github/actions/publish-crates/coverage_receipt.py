from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any
import uuid


SHA1 = re.compile(r"[0-9a-f]{40}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
SVG_PACKAGE = "katana-svg-engine"
BRIDGE_PACKAGE = "katana-diagram-bridge"


class CoverageBindingError(ValueError):
    """Raised when a publication coverage receipt is not bound to this source."""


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
