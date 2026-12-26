"""Slot retention and protected-reference handling."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from cache_types import SCHEMA, CacheInputError, KEY_RE, stable_json, require_key
from cache_entry import atomic_json_write, read_entry
from cache_retention_journal import read_pending, reserve, verify_owned, write_pending
from cache_validation import require_regular


def protected_cache_keys(root: Path, explicit: list[str]) -> list[str]:
    protected = set(explicit)
    raw = os.environ.get("CARGO_CAPACITY_PROTECTED_REFS")
    if raw in (None, "", "[]"):
        return sorted(protected)
    try:
        refs = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CacheInputError("CARGO_CAPACITY_PROTECTED_REFS must be valid JSON") from error
    if not isinstance(refs, list) or any(not isinstance(item, str) or not Path(item).is_absolute() for item in refs):
        raise CacheInputError("CARGO_CAPACITY_PROTECTED_REFS must be an absolute path array")
    paths = [Path(item).resolve(strict=False) for item in refs]
    for child in root.iterdir():
        if not KEY_RE.fullmatch(child.name) or child.is_symlink():
            continue
        resolved = child.resolve(strict=False)
        if any(resolved == ref or resolved in ref.parents or ref in resolved.parents for ref in paths):
            protected.add(child.name)
    return sorted(protected)


def _recover_pending(root: Path, protected: set[str]) -> None:
    pending = read_pending(root)
    for key in sorted(pending):
        if key in protected:
            continue
        target = verify_owned(root, key, pending[key])
        if target is not None:
            shutil.rmtree(target)
        pending.pop(key)
        write_pending(root, pending)


def _current_slot_keys(root: Path) -> set[str]:
    registry = root / ".reference-cache-slots.json"
    if not registry.exists() and not registry.is_symlink():
        return set()
    try:
        require_regular(registry, "slot registry")
        value = json.loads(registry.read_text(encoding="utf-8"))
        slots = value.get("slots") if isinstance(value, dict) else None
        if value.get("schema") != SCHEMA or not isinstance(slots, dict):
            raise CacheInputError("slot registry is corrupt")
        keys = set()
        for key in slots.values():
            if not isinstance(key, str) or KEY_RE.fullmatch(key) is None:
                raise CacheInputError("slot registry contains an invalid current key")
            keys.add(key)
        return keys
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError) as error:
        raise CacheInputError("slot registry is unreadable") from error


def retention_protected_keys(root: Path, explicit: list[str]) -> set[str]:
    """Return explicit, physical, and all active slot-generation protections."""
    protected = set(protected_cache_keys(root, explicit))
    protected.update(_current_slot_keys(root))
    return protected


def retain_slot(root: Path, operation: dict[str, Any]) -> list[str]:
    slot = operation.get("slot")
    current_key = require_key(operation.get("currentKey"))
    explicit = operation.get("protectedKeys", [])
    if (
        not isinstance(slot, dict)
        or not slot
        or not isinstance(explicit, list)
        or any(not isinstance(item, str) or not KEY_RE.fullmatch(item) for item in explicit)
    ):
        raise CacheInputError("invalid slot retention arguments")
    protected_set = retention_protected_keys(root, explicit)
    protected_set.add(current_key)
    protected_set.update(_current_slot_keys(root))
    _recover_pending(root, protected_set)
    current = read_entry(root, current_key, None, None)
    if current is None or current["inputs"].get("slot") != slot:
        raise CacheInputError("current entry does not match retention slot")
    registry = root / ".reference-cache-slots.json"
    previous: dict[str, str] = {}
    if registry.exists() or registry.is_symlink():
        try:
            require_regular(registry, "slot registry")
            value = json.loads(registry.read_text(encoding="utf-8"))
            if value.get("schema") != SCHEMA or not isinstance(value.get("slots"), dict):
                raise CacheInputError("slot registry is corrupt")
            previous = {str(key): str(item) for key, item in value["slots"].items()}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError) as error:
            raise CacheInputError("slot registry is unreadable") from error
    atomic_json_write(registry, {"schema": SCHEMA, "slots": {**previous, stable_json(slot): current_key}})
    doomed = []
    for child in root.iterdir():
        if (
            not KEY_RE.fullmatch(child.name)
            or child.name in protected_set
            or child.name == current_key
            or child.is_symlink()
            or not child.is_dir()
        ):
            continue
        entry = read_entry(root, child.name, None, None)
        if entry is not None and entry["inputs"].get("slot") == slot:
            doomed.append(child)
    pending = reserve(root, doomed)
    removed: list[str] = []
    for child in doomed:
        # Keep the original owner path so SIGKILL leaves an idempotent retry target.
        owned = verify_owned(root, child.name, pending[child.name])
        if owned is None:
            pending.pop(child.name)
            write_pending(root, pending)
            continue
        shutil.rmtree(owned)
        removed.append(child.name)
        pending.pop(child.name, None)
        write_pending(root, pending)
    return removed
