"""Validate the small public projection of Mermaid full-score evidence."""

from __future__ import annotations

import json
import math
import re


SCHEMA = "krr-mermaid-owner-full-score-v1"
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _object(value: object, keys: set[str]) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("projection object keys or type are invalid")
    return value


def _text(value: object, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ValueError("projection digest or commit is invalid")
    return value


def _score(value: object) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("projection score type is invalid")
    try:
        finite = math.isfinite(value)
    except OverflowError as error:
        raise ValueError("projection score is not finite") from error
    if not finite or not 99 <= value <= 100:
        raise ValueError("projection score is outside the accepted range")
    return value


def validate_projection(value: object, head: str, html: str) -> dict:
    """Return a validated copy of the public Mermaid score projection."""
    root = _object(
        value,
        {"schema", "mermaidCommit", "htmlCommit", "receiptSha256", "sourceDigest", "languages"},
    )
    if root["schema"] != SCHEMA:
        raise ValueError("projection schema is invalid")
    if not isinstance(head, str) or not _COMMIT.fullmatch(head):
        raise ValueError("head commit is invalid")
    if not isinstance(html, str) or not _COMMIT.fullmatch(html):
        raise ValueError("HTML commit is invalid")
    if root["mermaidCommit"] != head or root["htmlCommit"] != html:
        raise ValueError("projection commits do not match the requested heads")
    _text(root["mermaidCommit"], _COMMIT)
    _text(root["htmlCommit"], _COMMIT)
    _text(root["receiptSha256"], _SHA256)
    _text(root["sourceDigest"], _SHA256)
    languages = root["languages"]
    if not isinstance(languages, list) or len(languages) != 2:
        raise ValueError("projection language inventory is invalid")
    expected = [("en", 59), ("ja", 58)]
    for item, (language, count) in zip(languages, expected, strict=True):
        row = _object(item, {"language", "fixtureCount", "minimumScore"})
        if row["language"] != language or row["fixtureCount"] != count:
            raise ValueError("projection language order or count is invalid")
        if isinstance(row["fixtureCount"], bool) or not isinstance(row["fixtureCount"], int):
            raise ValueError("projection fixture count type is invalid")
        _score(row["minimumScore"])
    if sum(row["fixtureCount"] for row in languages) != 117:
        raise ValueError("projection fixture total is invalid")
    return dict(root)


def projection_bytes(value: dict) -> bytes:
    """Serialize only an already validated projection, rejecting non-JSON numbers."""
    if not isinstance(value, dict):
        raise ValueError("projection must be an object")
    try:
        return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    except (TypeError, ValueError) as error:
        raise ValueError("projection is not safely serializable") from error
