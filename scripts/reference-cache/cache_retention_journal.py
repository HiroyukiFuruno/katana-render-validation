"""Crash-safe pending retention journal with physical ownership checks."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

from cache_entry import atomic_json_write
from cache_types import RETENTION_REGISTRY, SCHEMA, CacheInputError, KEY_RE
from cache_validation import require_regular

JOURNAL_SCHEMA = "katana-reference-cache-retention-v2"


def _identity(path: Path) -> dict[str, int]:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path.is_symlink():
        raise CacheInputError("pending retention target is not an owned directory")
    return {"dev": info.st_dev, "ino": info.st_ino, "mode": stat.S_IMODE(info.st_mode)}


def read_pending(root: Path) -> dict[str, dict[str, int]]:
    registry = root / RETENTION_REGISTRY
    if not registry.exists() and not registry.is_symlink():
        return {}
    try:
        require_regular(registry, "retention registry")
        value: Any = json.loads(registry.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CacheInputError("retention registry is unreadable") from error
    expected = {"schema": SCHEMA, "root": str(root.resolve())}
    if not isinstance(value, dict) or value.get("schema") != JOURNAL_SCHEMA:
        raise CacheInputError("retention registry requires physical ownership records")
    if value.get("identity") != expected or not isinstance(value.get("entries"), list):
        raise CacheInputError("retention registry is corrupt")
    records: dict[str, dict[str, int]] = {}
    for item in value["entries"]:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str) or KEY_RE.fullmatch(item["key"]) is None:
            raise CacheInputError("retention registry contains an invalid key")
        if any(type(item.get(field)) is not int for field in ("dev", "ino", "mode")):
            raise CacheInputError("retention registry contains an invalid identity")
        if item["key"] in records:
            raise CacheInputError("retention registry contains a duplicate key")
        records[item["key"]] = {field: item[field] for field in ("dev", "ino", "mode")}
    return records


def write_pending(root: Path, records: dict[str, dict[str, int]]) -> None:
    registry = root / RETENTION_REGISTRY
    if not records:
        registry.unlink(missing_ok=True)
        return
    entries = [{"key": key, **records[key]} for key in sorted(records)]
    atomic_json_write(registry, {
        "schema": JOURNAL_SCHEMA,
        "identity": {"schema": SCHEMA, "root": str(root.resolve())},
        "entries": entries,
    })


def reserve(root: Path, paths: list[Path]) -> dict[str, dict[str, int]]:
    records = read_pending(root)
    for path in paths:
        key = path.name
        if KEY_RE.fullmatch(key) is None:
            raise CacheInputError("cannot reserve an invalid retention key")
        records[key] = _identity(path)
    write_pending(root, records)
    return records


def verify_owned(root: Path, key: str, record: dict[str, int]) -> Path | None:
    target = root / key
    if not os.path.lexists(target):
        return None
    try:
        current = _identity(target)
    except (OSError, CacheInputError) as error:
        raise CacheInputError(f"retention target ownership changed: {key}") from error
    if current != record:
        raise CacheInputError(f"retention target identity changed: {key}")
    return target
