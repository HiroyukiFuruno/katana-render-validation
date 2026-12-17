"""Atomic materialization and recovery of cached reference files."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from cache_types import SCHEMA, TEMP_MARKER, CacheInputError, KEY_RE, input_key, require_key
from cache_entry import read_entry
from cache_validation import cache_root, reject_symlink, reject_symlink_ancestors, require_regular, safe_entry_directory
from cache_publish import copy_file, create_owned_temp
from cache_registry import read_materialize_registry, recover_registry_temps, update_materialize_registry


def reject_destination_ancestors(path: Path) -> None:
    try:
        reject_symlink_ancestors(path)
    except CacheInputError as error:
        # macOS exposes /var as a system symlink; validate below that boundary.
        if str(error).endswith(": /var"):
            return
        raise


def fresh_destination(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise CacheInputError(f"destination must be fresh: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    reject_symlink(path.parent, "destination parent")


def remove_materialize_temps(root: Path, key: str, destination: Path) -> int:
    prefix = f".{destination.name}.cache-"
    suffix = re.compile(r"^[0-9]+-[A-Za-z0-9_-]+$")
    removed = 0
    if not destination.parent.exists():
        if destination.parent.is_symlink():
            reject_destination_ancestors(destination.parent)
        return 0
    records = read_materialize_registry(root)
    for child in sorted(destination.parent.iterdir(), key=lambda item: not item.name.endswith(".marker")):
        if not child.name.startswith(prefix) or child.is_symlink():
            continue
        candidate = child.name[:-len(".marker")] if child.name.endswith(".marker") else child.name
        if suffix.fullmatch(candidate[len(prefix):]) is None:
            continue
        marker = child if child.name.endswith(".marker") else child / TEMP_MARKER
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            identity = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        expected = {"schema": SCHEMA, "kind": "materialize", "root": str(root.resolve()), "key": key, "destination": str(destination.resolve())}
        if identity != expected:
            continue
        sibling = child.with_name(candidate)
        row = next((item for item in records if item.get("key") == key and item.get("destination") == str(destination.resolve()) and item.get("temporary") == str(sibling.resolve())), None)
        expected_identity = row.get("temporaryIdentity") if row is not None else None
        if not isinstance(expected_identity, dict) or any(type(expected_identity.get(field)) is not int for field in ("dev", "ino", "mode")):
            raise CacheInputError("materialize temporary ownership cannot be proven")
        info = sibling.lstat()
        if {"dev": info.st_dev, "ino": info.st_ino, "mode": info.st_mode & 0o7777} != expected_identity:
            raise CacheInputError("materialize temporary ownership changed")
        marker.unlink()
        removed += 1
        sibling = child.with_name(candidate)
        if sibling.is_dir() and not sibling.is_symlink():
            shutil.rmtree(sibling)
            removed += 1
    return removed


def cleanup_registered_materialize(root: Path) -> int:
    recover_registry_temps(root)
    records = read_materialize_registry(root)
    removed = 0
    for row in records:
        if row.get("root") != str(root.resolve()):
            continue
        key, destination_value = row.get("key"), row.get("destination")
        if not isinstance(key, str) or not KEY_RE.fullmatch(key) or not isinstance(destination_value, str) or not Path(destination_value).is_absolute():
            continue
        destination = Path(destination_value)
        reject_destination_ancestors(destination.parent)
        temporary_value, sidecar_value = row.get("temporary"), row.get("sidecar")
        if isinstance(temporary_value, str) and isinstance(sidecar_value, str):
            temporary, sidecar = Path(temporary_value), Path(sidecar_value)
            if not temporary.exists() and not temporary.is_symlink() and not sidecar.exists() and not sidecar.is_symlink():
                update_materialize_registry(root, key, destination, remove=True)
                continue
            expected_identity = row.get("temporaryIdentity")
            if expected_identity is None:
                continue
            if not isinstance(expected_identity, dict) or any(type(expected_identity.get(field)) is not int for field in ("dev", "ino", "mode")):
                raise CacheInputError("materialize temporary ownership cannot be proven")
            try:
                info = temporary.lstat()
                current_identity = {"dev": info.st_dev, "ino": info.st_ino, "mode": info.st_mode & 0o7777}
            except FileNotFoundError:
                current_identity = None
            if current_identity is not None and current_identity != expected_identity:
                raise CacheInputError("materialize temporary ownership changed")
            if temporary.parent == destination.parent and sidecar == temporary.with_name(temporary.name + ".marker") and not temporary.is_symlink() and not sidecar.is_symlink():
                marker_identity = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else None
                expected_marker = {"schema": SCHEMA, "kind": "materialize", "root": str(root.resolve()), "key": key, "destination": str(destination.resolve())}
                if marker_identity != expected_marker:
                    raise CacheInputError("materialize temporary marker ownership cannot be proven")
                if sidecar.is_file():
                    sidecar.unlink()
                if temporary.is_dir():
                    shutil.rmtree(temporary)
                removed += 1
            elif temporary.exists() or sidecar.exists():
                raise CacheInputError("materialize temporary ownership paths are invalid")
        removed += remove_materialize_temps(root, key, destination)
        update_materialize_registry(root, key, destination, remove=True)
    return removed


def cleanup_materialize(root: Path, operation: dict[str, Any]) -> int:
    key, inputs, destination_value = require_key(operation.get("key")), operation.get("inputs"), operation.get("destination")
    if not isinstance(inputs, dict) or input_key(inputs) != key or not isinstance(destination_value, str) or not Path(destination_value).is_absolute():
        raise CacheInputError("cleanup requires matching inputs and absolute destination")
    destination = Path(destination_value)
    if destination.parent.exists():
        reject_symlink_ancestors(destination.parent)
        return remove_materialize_temps(root, key, destination)
    return 0


def materialize(root: Path, operation: dict[str, Any]) -> bool:
    inputs, destination_value, expected = operation.get("inputs"), operation.get("destination"), operation.get("expectedFiles")
    if not isinstance(expected, list) or not expected or any(not isinstance(item, str) for item in expected) or len(set(expected)) != len(expected):
        raise CacheInputError("materialize requires a non-empty unique expectedFiles list")
    if not isinstance(inputs, dict) or not isinstance(destination_value, str) or not Path(destination_value).is_absolute():
        raise CacheInputError("materialize requires inputs and absolute destination")
    key = require_key(operation.get("key", input_key(inputs)))
    if key != input_key(inputs):
        raise CacheInputError("cache key does not match inputs")
    entry = read_entry(root, key, inputs, sorted(expected))
    if entry is None:
        return False
    destination = Path(destination_value)
    reject_destination_ancestors(destination.parent)
    destination.parent.mkdir(parents=True, exist_ok=True)
    reject_destination_ancestors(destination.parent)
    remove_materialize_temps(root, key, destination)
    fresh_destination(destination)
    update_materialize_registry(root, key, destination, remove=False)
    def register(temporary: Path, marker: Path) -> None:
        update_materialize_registry(root, key, destination, remove=False, temporary=temporary, sidecar=marker)
    def register_identity(temporary: Path, _marker: Path) -> None:
        info = temporary.lstat()
        update_materialize_registry(
            root, key, destination, remove=False,
            temporary=temporary, sidecar=temporary.with_name(temporary.name + ".marker"),
            temporary_identity={"dev": info.st_dev, "ino": info.st_ino, "mode": info.st_mode & 0o7777},
        )
    temporary, marker = create_owned_temp(
        destination.parent,
        f".{destination.name}.cache-{os.getpid()}-",
        {
            "schema": SCHEMA,
            "kind": "materialize",
            "root": str(root.resolve()),
            "key": key,
            "destination": str(destination.resolve()),
        },
        register,
        register_identity,
    )
    published = False
    try:
        source = safe_entry_directory(root, key)
        for file in entry["files"]:
            copy_file(source / file["name"], temporary / file["name"])
        os.replace(temporary, destination)
        published = True
        return True
    finally:
        marker.unlink(missing_ok=True)
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)
        try:
            update_materialize_registry(root, key, destination, remove=True)
        except (CacheInputError, OSError):
            if published and destination.exists():
                if destination.is_dir() and not destination.is_symlink():
                    shutil.rmtree(destination)
            raise
