"""Shared constants and validation primitives for the reference cache."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

SCHEMA = "katana-reference-cache-entry-v1"
COMPLETE = ".complete.json"
TEMP_MARKER = ".reference-cache-temp.json"
MATERIALIZE_REGISTRY = ".materialize-runs.json"
RETENTION_REGISTRY = ".reference-cache-retention.json"
REGISTRY_TEMP = ".materialize-runs.pending"
CACHE_OWNER_MARKER = ".reference-cache-owner.json"
KEY_RE = re.compile(r"^[a-f0-9]{64}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
TEMP_RE = re.compile(r"^\.(?P<key>[a-f0-9]{64})\.[0-9]+-[A-Za-z0-9_-]+$")
CHUNK = 1024 * 1024


class CacheInputError(ValueError):
    pass


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def input_key(inputs: dict[str, Any]) -> str:
    return digest_bytes(stable_json(inputs).encode("utf-8"))


def require_key(value: Any) -> str:
    if not isinstance(value, str) or KEY_RE.fullmatch(value) is None:
        raise CacheInputError("invalid reference cache key")
    return value


def require_name(value: Any) -> str:
    if not isinstance(value, str) or value == COMPLETE or NAME_RE.fullmatch(value) is None:
        raise CacheInputError(f"invalid cache file name: {value!r}")
    return value
