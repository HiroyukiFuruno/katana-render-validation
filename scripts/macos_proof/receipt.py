"""Validate the compact receipt posted for a local macOS proof."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
import owner_identity
from score_receipt import additional_fields

MARKER = "<!-- katana-macos-proof:v1 -->"
DAY = 24 * 60 * 60
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA64 = re.compile(r"^[0-9a-f]{64}$")
OS_VERSION = re.compile(r"^macOS (?:26|27)(?:\.\d+)*$")
EXPECTED_KEYS = {
    "repo", "pr", "base", "head", "tree", "workflow",
    "workflow_sha256", "plan_sha256", "commands",
}
PAYLOAD_KEYS = EXPECTED_KEYS | {
    "platform", "os_version", "start", "end", "results", "tools_sha256",
}
RESULT_KEYS = {"name", "exit", "stdout", "stderr", "elapsed_ns"}


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{label} must be an object")
    return value


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _integer(value: object, label: str) -> int:
    if type(value) is not int:
        raise ValueError(f"{label} must be an integer")
    return value


def _keys(value: dict[str, object], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValueError(f"{label} has unexpected fields")


def _sha(value: object, label: str, pattern: re.Pattern[str]) -> str:
    text = _text(value, label)
    if pattern.fullmatch(text) is None:
        raise ValueError(f"{label} has an invalid digest")
    return text


def _validate_expected(value: object) -> dict[str, object]:
    expected = _object(value, "expected")
    _keys(expected, EXPECTED_KEYS, "expected")
    _text(expected["repo"], "repo")
    if _integer(expected["pr"], "pr") <= 0:
        raise ValueError("pr must be positive")
    for key in ("base", "head", "tree"):
        _sha(expected[key], key, SHA40)
    _text(expected["workflow"], "workflow")
    for key in ("workflow_sha256", "plan_sha256"):
        _sha(expected[key], key, SHA64)
    commands = expected["commands"]
    if not isinstance(commands, list) or not commands or any(
        type(command) is not str or not command for command in commands
    ) or len(set(commands)) != len(commands):
        raise ValueError("commands must be unique, non-empty strings")
    return expected


def _validate_payload(value: object) -> dict[str, object]:
    payload = _object(value, "payload")
    _keys(payload, PAYLOAD_KEYS | additional_fields(payload), "payload")
    expected = _validate_expected({key: payload[key] for key in EXPECTED_KEYS})
    if payload["platform"] != "darwin-arm64":
        raise ValueError("platform must be darwin-arm64")
    os_version = _text(payload["os_version"], "os_version")
    if OS_VERSION.fullmatch(os_version) is None:
        raise ValueError("os_version must be a macOS 26 or 27 version")
    start = _integer(payload["start"], "start")
    end = _integer(payload["end"], "end")
    if start <= 0 or end < start:
        raise ValueError("invalid proof interval")
    _sha(payload["tools_sha256"], "tools_sha256", SHA64)
    results = payload["results"]
    commands = expected["commands"]
    if not isinstance(results, list) or len(results) != len(commands):
        raise ValueError("results must match commands")
    names: list[str] = []
    for result_value, command in zip(results, commands, strict=True):
        result = _object(result_value, "result")
        _keys(result, RESULT_KEYS, "result")
        name = _text(result["name"], "result.name")
        if name != command or name in names:
            raise ValueError("results must match commands in unique order")
        names.append(name)
        if _integer(result["exit"], "result.exit") != 0:
            raise ValueError("result.exit must be zero")
        _sha(result["stdout"], "result.stdout", SHA64)
        _sha(result["stderr"], "result.stderr", SHA64)
        if _integer(result["elapsed_ns"], "result.elapsed_ns") <= 0:
            raise ValueError("result.elapsed_ns must be positive")
    return payload


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return result


def body(payload: dict[str, object]) -> str:
    """Return the only accepted comment body for a validated receipt."""
    return MARKER + "\n" + _canonical(_validate_payload(payload))


def _time(value: object) -> int:
    if not isinstance(value, str):
        raise ValueError("timestamp must be text")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return int(parsed.timestamp())


def _comment_payload(comment: dict[str, object], expected: dict[str, object]) -> dict[str, object]:
    user = comment.get("user")
    if not isinstance(user, dict) or user.get("login") != owner_identity.LOGIN or user.get("type") != "User":
        raise ValueError("comment author is not the owner")
    if comment.get("author_association") != "OWNER":
        raise ValueError("comment author association is not OWNER")
    created = comment.get("created_at")
    if created != comment.get("updated_at"):
        raise ValueError("comment was edited")
    created_at = _time(created)
    now = _integer(expected["_now"], "now")
    if not now - DAY <= created_at <= now:
        raise ValueError("comment is outside the freshness window")
    raw = comment.get("body")
    if not isinstance(raw, str) or not raw.startswith(MARKER + "\n"):
        raise ValueError("comment marker is missing")
    encoded = raw[len(MARKER) + 1:]
    if _canonical(json.loads(encoded)) != encoded:
        raise ValueError("comment JSON is not canonical")
    payload = _validate_payload(json.loads(encoded, object_pairs_hook=_pairs))
    if {key: payload[key] for key in EXPECTED_KEYS} != {
        key: expected[key] for key in EXPECTED_KEYS
    }:
        raise ValueError("receipt does not match expected identity")
    if not now - DAY <= payload["start"] <= now or not now - DAY <= payload["end"] <= now:
        raise ValueError("proof interval is outside the freshness window")
    if not payload["start"] <= payload["end"] <= created_at:
        raise ValueError("proof ended after the comment was posted")
    return payload


def matching_receipt(
    comments: list[dict[str, object]], expected: dict[str, object], now: int,
) -> dict[str, object] | None:
    """Return the sole valid owner comment so its identity can be checked twice."""
    if type(now) is not int or now <= 0:
        return None
    try:
        checked = dict(expected)
        checked["_now"] = now
        _validate_expected(expected)
        selected = None
        for comment in comments:
            if not isinstance(comment, dict):
                continue
            try:
                _comment_payload(comment, checked)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if selected is not None:
                return None
            selected = comment
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if selected is None:
        return None
    key = selected.get("id")
    if type(key) is not int or key <= 0:
        return None
    if sum(1 for c in comments if isinstance(c, dict) and c.get("id") == key) != 1:
        return None
    return selected


def accepted(comments: list[dict[str, object]], expected: dict[str, object], now: int) -> bool:
    return matching_receipt(comments, expected, now) is not None
