"""Operation dispatch and cache pruning."""
from __future__ import annotations
import json
import shutil
from pathlib import Path
from typing import Any
from cache_types import COMPLETE, SCHEMA, TEMP_MARKER, TEMP_RE, CacheInputError, KEY_RE, input_key
from cache_entry import read_entry
from cache_materialize import cleanup_materialize, cleanup_registered_materialize, materialize
from cache_publish import publish
from cache_retention import _recover_pending, retain_slot, retention_protected_keys
from cache_retention_journal import reserve, verify_owned, write_pending

def prune(root: Path, operation: dict[str, Any]) -> list[str]:
    maximum, explicit = operation.get("maxBytes"), operation.get("protectedKeys", [])
    if type(maximum) is not int or maximum < 0 or not isinstance(explicit, list) or any(not KEY_RE.fullmatch(item) for item in explicit):
        raise CacheInputError("invalid prune arguments")
    protected = retention_protected_keys(root, explicit)
    _recover_pending(root, protected)
    cleanup_registered_materialize(root)
    for child in root.iterdir():
        sidecar = child.name.endswith(".marker")
        candidate = child.name[:-len(".marker")] if sidecar else child.name
        match = TEMP_RE.fullmatch(candidate)
        if match is None or child.is_symlink() or (not sidecar and not child.is_dir()):
            continue
        marker = child if sidecar else child / TEMP_MARKER
        try:
            identity = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        expected = {"schema": SCHEMA, "kind": "entry", "root": str(root.resolve()), "key": match.group("key")}
        if identity != expected:
            continue
        if sidecar:
            child.unlink()
            sibling = child.with_name(candidate)
            if sibling.is_dir() and not sibling.is_symlink():
                shutil.rmtree(sibling)
        else:
            shutil.rmtree(child)
    rows = []
    for child in root.iterdir():
        if not KEY_RE.fullmatch(child.name) or child.is_symlink() or not child.is_dir():
            continue
        entry = read_entry(root, child.name, None, None)
        if entry is not None:
            size = (child / COMPLETE).stat().st_size + sum(int(row["bytes"]) for row in entry["files"])
            rows.append((child.name, size, child.stat().st_mtime_ns))
    total = sum(row[1] for row in rows)
    removed = []
    for key, size, _mtime in sorted(rows, key=lambda row: row[2]):
        if total <= maximum:
            break
        if key in protected:
            continue
        pending = reserve(root, [root / key])
        target = verify_owned(root, key, pending[key])
        if target is None:
            pending.pop(key, None)
            write_pending(root, pending)
            continue
        shutil.rmtree(target)
        pending.pop(key, None)
        write_pending(root, pending)
        total -= size
        removed.append(key)
    return removed

def run_batch(root: Path, operations: list[dict[str, Any]]) -> list[Any]:
    cleanup_registered_materialize(root)
    results = []
    for operation in operations:
        name = operation.get("op")
        if name == "publish":
            results.append(publish(root, operation))
        elif name == "key":
            inputs = operation.get("inputs")
            if not isinstance(inputs, dict):
                raise CacheInputError("key requires inputs")
            results.append(input_key(inputs))
        elif name == "cleanup":
            results.append(cleanup_materialize(root, operation))
        elif name == "recover":
            results.append(cleanup_registered_materialize(root))
        elif name == "retain":
            results.append(retain_slot(root, operation))
        elif name == "materialize":
            results.append(materialize(root, operation))
        elif name == "prune":
            results.append(prune(root, operation))
        else:
            raise CacheInputError(f"unsupported cache operation: {name!r}")
    return results
