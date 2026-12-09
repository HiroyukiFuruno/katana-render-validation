"""Shared immutable record and JSON boundary checks for capacity evidence."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import BinaryIO

from cargo_capacity_guard import JsonObject, _integer, _object, _text


def require(ok: bool, label: str) -> None:
    if not ok:
        raise RuntimeError(label)


def exact(value: object, fields: frozenset[str] | set[str], label: str) -> JsonObject:
    result = _object(value, label)
    require(set(result) == fields, label + " field set differs")
    return result


def unique_object(pairs: list[tuple[str, object]]) -> JsonObject:
    result: JsonObject = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def parse_json(raw: bytes) -> JsonObject:
    try:
        return _object(json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object), "JSON")
    except (ValueError, UnicodeError) as error:
        raise RuntimeError("invalid UTF-8 JSON") from error


def digest(value: object) -> str:
    text = _text(value, "SHA256")
    require(re.fullmatch(r"[0-9a-f]{64}", text) is not None, "invalid SHA256")
    return text


def canonical(value: object, *, regular: bool = False) -> Path:
    text = _text(value, "canonical path")
    path = Path(text)
    require(path.is_absolute() and str(path) == text and ".." not in path.parts,
            "path must be absolute without traversal")
    require(path.resolve() == path, "path is not canonical")
    for ancestor in (path, *path.parents):
        require(not ancestor.is_symlink(), "symlink path component")
    if regular:
        require(stat.S_ISREG(path.lstat().st_mode), "path is not a regular file")
    return path


def file_record(path: Path) -> JsonObject:
    canonical(str(path), regular=True)
    before = path.stat()
    raw = path.read_bytes()
    after = path.stat()
    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
            "file changed during observation")
    return {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}


def validate_record(value: object, *, expected: Path | None = None) -> JsonObject:
    record = exact(value, {"path", "sha256", "size"}, "file record")
    path_text = _text(record["path"], "file path")
    digest(record["sha256"])
    require(_integer(record["size"], "file size") >= 0, "negative file size")
    if expected is not None:
        require(path_text == str(expected), "file path differs from required role")
    path = canonical(path_text, regular=True)
    require(file_record(path) == record, "pinned file changed")
    return record


def identity(path: Path) -> JsonObject:
    record = file_record(path)
    value = path.stat()
    return {**record, "device": value.st_dev, "inode": value.st_ino,
            "mtimeNs": str(value.st_mtime_ns), "ctimeNs": str(value.st_ctime_ns)}


def environment_digest(environment: Mapping[str, str]) -> str:
    raw = json.dumps(dict(environment), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def environment_record(value: object) -> dict[str, str]:
    return {key: _text(item, "environment value") for key, item in _object(value, "environment").items()}


def decimal(value: object, label: str) -> int:
    text = _text(value, label)
    require(re.fullmatch(r"0|[1-9][0-9]*", text) is not None, label + " is not decimal ns")
    return int(text)


def source_digest(records: list[JsonObject]) -> str:
    material = "".join(f"{row['path']}\0{row['sha256']}\0{row['size']}\n" for row in records)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def protected_identity(value: object) -> JsonObject:
    record = exact(value, {"path", "sha256", "size", "dev", "ino", "mode"}, "protected identity")
    pin = validate_record({name: record[name] for name in ("path", "sha256", "size")})
    actual = Path(_text(pin["path"], "protected path")).stat()
    for key, expected in (("dev", actual.st_dev), ("ino", actual.st_ino), ("mode", actual.st_mode)):
        require(_integer(record[key], "protected " + key) == expected, "protected identity differs")
    return record


def exclusive_json(path: Path, value: object) -> JsonObject:
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode), "output FD is not regular")
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    return file_record(path)


def raw_output(path: Path) -> BinaryIO:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(descriptor).st_mode), "raw FD is not regular")
        return os.fdopen(descriptor, "wb")
    except BaseException:
        os.close(descriptor)
        raise
