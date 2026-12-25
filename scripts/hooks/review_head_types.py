"""Shared, strict input handling for GitHub review admission."""
from __future__ import annotations

import json
from datetime import datetime
from typing import NoReturn, cast


class ReviewAdmissionError(ValueError):
    """The review cannot be authenticated from the supplied evidence."""


TRUSTED_BOT = "chatgpt-codex-connector[bot]"
TRUSTED_BOT_ID = 199175422
TRUSTED_BOT_NODE_ID = "BOT_kgDOC98s_g"


def strict_json(raw: str) -> object:
    def pairs(entries: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in entries:
            if key in result:
                raise ReviewAdmissionError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_value: str) -> NoReturn:
        raise ReviewAdmissionError("nonstandard JSON number")

    try:
        return cast(object, json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant))
    except (ValueError, TypeError) as error:
        raise ReviewAdmissionError("invalid GitHub JSON") from error


def trusted_bot(value: object) -> bool:
    return (isinstance(value, dict) and value.get("login") == TRUSTED_BOT
            and value.get("type") == "Bot" and type(value.get("id")) is int
            and value.get("id") == TRUSTED_BOT_ID
            and value.get("node_id") == TRUSTED_BOT_NODE_ID)


def timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ReviewAdmissionError("review timestamp is missing")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ReviewAdmissionError("review timestamp is invalid") from error
    if result.tzinfo is None or result.utcoffset() is None:
        raise ReviewAdmissionError("review timestamp has no timezone")
    return result
