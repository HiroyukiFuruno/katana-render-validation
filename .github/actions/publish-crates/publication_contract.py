from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


SHA = re.compile(r"[0-9a-f]{40}\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")


class PublicationError(RuntimeError):
    pass


def _object(value: Any, message: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise PublicationError(message)
    return value


def _strings(value: Any, message: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise PublicationError(message)
    return value


def load_owner(owners_path: Path, repository: str) -> tuple[list[str], list[str], list[str]]:
    try:
        owners = _object(json.loads(owners_path.read_text(encoding="utf-8")), "invalid release owners")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PublicationError(f"cannot read release owners: {error}") from error
    entry = _object(owners.get(repository), f"repository is not registered: {repository}")
    packages = _strings(entry.get("packages"), "owner packages must be an ordered list")
    checks = _strings(entry.get("checks"), "owner checks must be a non-empty list")
    manifests = _strings(entry.get("manifests"), "owner manifests must be an ordered list")
    if len(manifests) != len(packages):
        raise PublicationError("owner manifests must match package order")
    if len(set(packages)) != len(packages):
        raise PublicationError("owner package order contains duplicates")
    if len(set(manifests)) != len(manifests):
        raise PublicationError("owner manifest order contains duplicates")
    return packages, checks, manifests


def load_coverage_mode(owners_path: Path, repository: str) -> str:
    """Return the explicitly registered coverage admission mode for an owner."""
    try:
        owners = _object(json.loads(owners_path.read_text(encoding="utf-8")), "invalid release owners")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PublicationError(f"cannot read release owners: {error}") from error
    entry = _object(owners.get(repository), f"repository is not registered: {repository}")
    mode = entry.get("coverageMode", "paired")
    if mode not in ("paired", "owner-workspace"):
        raise PublicationError("owner coverage mode is not admitted")
    return mode
