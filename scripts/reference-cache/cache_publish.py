"""Reference entry publication primitives."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable

from cache_types import CHUNK, COMPLETE, SCHEMA, CacheInputError, stable_json
from cache_entry import parse_entry, read_entry
from cache_retention import protected_cache_keys
from cache_retention_journal import read_pending, write_pending
from cache_types import input_key, require_key, require_name
from cache_validation import require_regular, safe_entry_directory


def copy_file(source: Path, destination: Path) -> tuple[str, int]:
    require_regular(source, "cache source")
    before = source.stat()
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as source_stream, destination.open("xb") as destination_stream:
        while chunk := source_stream.read(CHUNK):
            destination_stream.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    after = source.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise CacheInputError(f"cache source changed while copying: {source}")
    return digest.hexdigest(), size


def create_owned_temp(
    parent: Path,
    prefix: str,
    identity: dict[str, str],
    before_create: Callable[[Path, Path], None] | None = None,
    after_create: Callable[[Path, Path], None] | None = None,
) -> tuple[Path, Path]:
    marker: Path | None = None
    temporary: Path | None = None
    try:
        for _ in range(100):
            token = next(tempfile._get_candidate_names())
            candidate = parent / f"{prefix}{token}.marker"
            if not candidate.exists() and not candidate.with_name(candidate.name[:-len(".marker")]).exists():
                marker = candidate
                break
        if marker is None:
            raise CacheInputError("unable to allocate owned temporary output")
        temporary = marker.with_name(marker.name[:-len(".marker")])
        if before_create is not None:
            before_create(temporary, marker)
        descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(stable_json(identity) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.mkdir(mode=0o700)
        if after_create is not None:
            after_create(temporary, marker)
        return temporary, marker
    except BaseException:
        if marker is not None:
            marker.unlink(missing_ok=True)
        if temporary is not None and temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)
        raise


def publish(root: Path, operation: dict[str, object]) -> bool:
    inputs, files = operation.get("inputs"), operation.get("files")
    if not isinstance(inputs, dict) or not isinstance(files, list) or not files:
        raise CacheInputError("publish requires inputs and files")
    slot, protected_keys = inputs.get("slot"), operation.get("protectedKeys")
    valid_slot = isinstance(slot, dict) and all(
        isinstance(slot.get(name), str) and slot[name]
        for name in ("renderer", "fixture", "environment")
    )
    valid_protected = isinstance(protected_keys, list) and all(
        isinstance(item, str)
        and len(item) == 64
        and all(char in "0123456789abcdef" for char in item)
        for item in protected_keys
    )
    if not valid_slot or not valid_protected:
        raise CacheInputError("publish requires a stable slot and protectedKeys")
    key = require_key(operation.get("key", input_key(inputs)))
    if input_key(inputs) != key:
        raise CacheInputError("cache key does not match inputs")
    expected = sorted(require_name(file.get("name")) for file in files if isinstance(file, dict))
    if len(expected) != len(files) or len(set(expected)) != len(expected):
        raise CacheInputError("publish file inventory is invalid")
    if os.environ.get("CARGO_CAPACITY_PROTECTED_REFS") not in (None, "", "[]") and not protected_keys:
        raise CacheInputError("cannot map protected file references to cache keys; old entries were retained")
    if read_entry(root, key, inputs, expected) is not None:
        return False
    directory = safe_entry_directory(root, key)
    if directory.exists():
        if key in protected_cache_keys(root, protected_keys):
            raise CacheInputError("protected cache entry cannot be replaced")
        if not directory.is_dir() or directory.is_symlink():
            raise CacheInputError("invalid cache entry path cannot be replaced")
        manifest = directory / COMPLETE
        try:
            require_regular(manifest, "cache completion manifest")
            owned = parse_entry(json.loads(manifest.read_text(encoding="utf-8")))
            if owned["key"] != key or stable_json(owned["inputs"]) != stable_json(inputs):
                raise CacheInputError("existing cache entry ownership does not match publish inputs")
        except (CacheInputError, OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise CacheInputError("existing cache entry ownership cannot be proven") from error
        pending = read_pending(root)
        if key in pending:
            pending.pop(key)
            write_pending(root, pending)
        shutil.rmtree(directory)
    temporary, marker = create_owned_temp(
        root,
        f".{key}.{os.getpid()}-",
        {"schema": SCHEMA, "kind": "entry", "root": str(root.resolve()), "key": key},
    )
    try:
        records = []
        for file in files:
            if not isinstance(file, dict):
                raise CacheInputError("invalid publish file")
            name = require_name(file.get("name"))
            source_value = file.get("source")
            if not isinstance(source_value, str) or not Path(source_value).is_absolute():
                raise CacheInputError("publish source must be an absolute path")
            digest, size = copy_file(Path(source_value), temporary / name)
            records.append({"name": name, "sha256": digest, "bytes": size})
        records.sort(key=lambda row: row["name"])
        (temporary / COMPLETE).write_text(stable_json({"schema": SCHEMA, "key": key, "inputs": inputs, "files": records}) + "\n", encoding="utf-8")
        os.replace(temporary, directory)
        return True
    finally:
        marker.unlink(missing_ok=True)
        if temporary.exists(): shutil.rmtree(temporary, ignore_errors=True)
