"""Validated cache-entry reading and atomic JSON writes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from cache_types import CHUNK, COMPLETE, SCHEMA, CacheInputError, KEY_RE, stable_json, require_key, require_name
from cache_validation import require_regular, safe_entry_directory


def hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def parse_entry(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise CacheInputError("invalid cache entry schema")
    key = require_key(value.get("key"))
    inputs, files = value.get("inputs"), value.get("files")
    if not isinstance(inputs, dict) or not isinstance(files, list) or not files:
        raise CacheInputError("cache entry requires inputs and non-empty files")
    names: set[str] = set()
    for file in files:
        if not isinstance(file, dict):
            raise CacheInputError("invalid cache file record")
        name = require_name(file.get("name"))
        if name in names:
            raise CacheInputError("duplicate cache file name")
        names.add(name)
        if not isinstance(file.get("sha256"), str) or re.fullmatch(r"[a-f0-9]{64}", file["sha256"]) is None:
            raise CacheInputError("invalid cache file digest")
        if type(file.get("bytes")) is not int or file["bytes"] < 0:
            raise CacheInputError("invalid cache file size")
    return {"schema": SCHEMA, "key": key, "inputs": inputs, "files": files}


def read_entry(root: Path, key: str, inputs: dict[str, Any] | None, expected: list[str] | None = None) -> dict[str, Any] | None:
    directory = safe_entry_directory(root, key)
    if not directory.exists():
        return None
    try:
        manifest = directory / COMPLETE
        require_regular(manifest, "cache completion manifest")
        entry = parse_entry(json.loads(manifest.read_text(encoding="utf-8")))
        if entry["key"] != key or (inputs is not None and stable_json(entry["inputs"]) != stable_json(inputs)):
            return None
        names = sorted(row["name"] for row in entry["files"])
        if expected is not None and names != sorted(set(expected)):
            return None
        actual = [child.name for child in directory.iterdir() if child.name != COMPLETE]
        if sorted(actual) != names or any((directory / name).is_symlink() or not (directory / name).is_file() for name in actual):
            return None
        for row in entry["files"]:
            artifact = directory / row["name"]
            require_regular(artifact, "cache artifact")
            sha, size = hash_file(artifact)
            if sha != row["sha256"] or size != row["bytes"]:
                return None
        return entry
    except (CacheInputError, OSError, json.JSONDecodeError):
        return None


def atomic_json_write(path: Path, value: Any) -> None:
    descriptor, temporary_value = tempfile.mkstemp(prefix=f".{path.name}.pending-", dir=path.parent)
    temporary = Path(temporary_value)
    info = os.fstat(descriptor)
    identity = (info.st_dev, info.st_ino)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(stable_json(value) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        current = temporary.lstat()
        if (current.st_dev, current.st_ino) != identity:
            raise CacheInputError("JSON temporary identity changed")
        os.replace(temporary, path)
    finally:
        try:
            current = temporary.lstat()
            if (current.st_dev, current.st_ino) == identity:
                temporary.unlink()
        except FileNotFoundError:
            pass
