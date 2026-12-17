"""Filesystem ownership and path validation for the reference cache."""
from __future__ import annotations

import json
import os
from pathlib import Path

from cache_types import CACHE_OWNER_MARKER, SCHEMA, CacheInputError, stable_json, require_key


def reject_symlink(path: Path, description: str) -> None:
    try:
        if path.is_symlink():
            raise CacheInputError(f"{description} must not be a symlink: {path}")
    except OSError as error:
        raise CacheInputError(f"cannot inspect {description}: {path}") from error


def require_regular(path: Path, description: str) -> None:
    reject_symlink(path, description)
    try:
        if not path.is_file() or not path.resolve().samefile(path):
            raise CacheInputError(f"{description} must be a regular file: {path}")
    except FileNotFoundError as error:
        raise CacheInputError(f"{description} does not exist: {path}") from error


def cache_root(path: str) -> Path:
    root = Path(path)
    if not root.is_absolute():
        raise CacheInputError("cache root must be absolute")
    _reject_root_ancestors(root.parent)
    if root.exists():
        reject_symlink(root, "cache root")
        if not root.is_dir():
            raise CacheInputError("cache root must be a directory")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    reject_symlink(root, "cache root")
    owner_marker = root / CACHE_OWNER_MARKER
    if owner_marker.is_symlink():
        raise CacheInputError("cache owner marker is a symlink")
    identity = {"schema": SCHEMA, "root": str(root.resolve())}
    if owner_marker.exists():
        require_regular(owner_marker, "cache owner marker")
        try:
            value = json.loads(owner_marker.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise CacheInputError("cache owner marker is corrupt") from error
        if value != identity:
            raise CacheInputError("cache owner marker identity changed")
        return root.resolve()
    pending = root / f"{CACHE_OWNER_MARKER}.pending"
    pending_ready = False
    if pending.exists() or pending.is_symlink():
        if pending.is_symlink() or not pending.is_file():
            raise CacheInputError("cache owner marker initialization is incomplete")
        try:
            pending_value = json.loads(pending.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            if any(item.name not in (".cache.lock", pending.name) for item in root.iterdir()):
                raise CacheInputError("cache owner marker initialization is incomplete") from error
            pending.unlink()
            pending_value = identity
        if pending_value != identity:
            raise CacheInputError("cache owner marker identity changed")
        pending_ready = pending.exists()
    elif any(item.name != ".cache.lock" for item in root.iterdir()):
        raise CacheInputError("existing cache root has no owner marker")
    if pending_ready:
        os.replace(pending, owner_marker)
        return root.resolve()
    try:
        descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(stable_json(identity) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, owner_marker)
    except FileExistsError as error:
        raise CacheInputError("cache owner marker initialization raced") from error
    finally:
        pending.unlink(missing_ok=True)
    return root.resolve()


def _reject_root_ancestors(path: Path) -> None:
    try:
        reject_symlink_ancestors(path)
    except CacheInputError as error:
        if str(error).endswith(": /var"):
            return
        raise


def reject_symlink_ancestors(path: Path) -> None:
    current = path
    while True:
        if current.is_symlink():
            raise CacheInputError(f"path ancestor must not be a symlink: {current}")
        if current == current.parent:
            return
        current = current.parent


def safe_entry_directory(root: Path, key: str) -> Path:
    require_key(key)
    directory = root / key
    if directory.parent != root:
        raise CacheInputError("cache entry escapes cache root")
    reject_symlink(directory, "cache entry")
    return directory
