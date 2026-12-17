"""Owned materialization registry persistence."""
from __future__ import annotations

import json
import os
from pathlib import Path

from cache_types import KEY_RE, MATERIALIZE_REGISTRY, REGISTRY_TEMP, SCHEMA, CacheInputError, stable_json
from cache_validation import require_regular


def read_materialize_registry(root: Path) -> list[dict[str, object]]:
    registry = root / MATERIALIZE_REGISTRY
    if not registry.exists() and not registry.is_symlink():
        return []
    try:
        require_regular(registry, "materialize registry")
        value = json.loads(registry.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CacheInputError("materialize registry is unreadable") from error
    if not isinstance(value, dict) or value.get("schema") != SCHEMA or not isinstance(value.get("runs"), list):
        raise CacheInputError("materialize registry is corrupt")
    records = value["runs"]
    for row in records:
        if not isinstance(row, dict) or any(
            not isinstance(row.get(field), str) or not row[field]
            for field in ("root", "key", "destination")
        ) or row["root"] != str(root.resolve()) or KEY_RE.fullmatch(row["key"]) is None or not Path(row["destination"]).is_absolute():
            raise CacheInputError("materialize registry contains an invalid run")
        temporary_identity = row.get("temporaryIdentity")
        if temporary_identity is not None and (
            not isinstance(temporary_identity, dict)
            or any(type(temporary_identity.get(field)) is not int for field in ("dev", "ino", "mode"))
        ):
            raise CacheInputError("materialize registry contains an invalid temporary identity")
    return records


def update_materialize_registry(
    root: Path,
    key: str,
    destination: Path,
    *,
    remove: bool,
    temporary: Path | None = None,
    sidecar: Path | None = None,
    temporary_identity: dict[str, int] | None = None,
) -> None:
    registry, records = root / MATERIALIZE_REGISTRY, read_materialize_registry(root)
    identity = {"root": str(root.resolve()), "key": key, "destination": str(destination.resolve())}
    records = [row for row in records if not all(row.get(name) == value for name, value in identity.items())]
    if not remove:
        row = {**identity}
        if temporary is not None and sidecar is not None:
            row.update({"temporary": str(temporary.resolve()), "sidecar": str(sidecar.resolve())})
        if temporary_identity is not None:
            row["temporaryIdentity"] = temporary_identity
        records.append(row)
    temporary_registry = root / REGISTRY_TEMP
    if temporary_registry.exists() or temporary_registry.is_symlink():
        raise CacheInputError("registry temporary path is already present")
    descriptor: int | None = None
    temporary_identity: tuple[int, int] | None = None
    try:
        try:
            descriptor = os.open(temporary_registry, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as error:
            raise CacheInputError("registry temporary path is already present") from error
        stat_result = os.fstat(descriptor)
        temporary_identity = (stat_result.st_dev, stat_result.st_ino)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            descriptor = None
            stream.write(stable_json({"schema": SCHEMA, "runs": records}) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        current = temporary_registry.lstat()
        if (current.st_dev, current.st_ino) != temporary_identity:
            raise CacheInputError("registry temporary identity changed")
        os.replace(temporary_registry, registry)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if temporary_identity is not None and temporary_registry.exists():
            try:
                current = temporary_registry.lstat()
                if (current.st_dev, current.st_ino) == temporary_identity:
                    temporary_registry.unlink()
            except OSError:
                pass


def recover_registry_temps(root: Path) -> int:
    owner_marker, temporary = root / ".reference-cache-owner.json", root / REGISTRY_TEMP
    if not owner_marker.exists() or owner_marker.is_symlink() or not temporary.exists():
        return 0
    require_regular(owner_marker, "cache owner marker")
    identity = {"schema": SCHEMA, "root": str(root.resolve())}
    if json.loads(owner_marker.read_text(encoding="utf-8")) != identity:
        raise CacheInputError("cache owner marker identity changed")
    if temporary.is_symlink() or not temporary.is_file():
        raise CacheInputError("registry temporary path is not owner-controlled")
    temporary.unlink()
    return 1
