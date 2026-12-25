"""Read the authenticated Codex review summary for one exact commit."""
from __future__ import annotations

from datetime import datetime
from typing import cast

from review_head_types import ReviewAdmissionError, strict_json, timestamp, trusted_bot

MARKER = "<!-- codex-review-state:v1 "


def review_receipt_state(body: str) -> dict[str, object] | None:
    if MARKER not in body:
        return None
    if body.count(MARKER) != 1:
        raise ReviewAdmissionError("ambiguous review summary")
    start = body.index(MARKER) + len(MARKER)
    end = body.find(" -->", start)
    if end < 0:
        raise ReviewAdmissionError("incomplete review summary")
    value = strict_json(body[start:end])
    if not isinstance(value, dict) or not isinstance(value.get("code_review"), dict):
        raise ReviewAdmissionError("invalid review summary")
    return cast(dict[str, object], value["code_review"])


def latest_summary(comments: list[object], head: str) -> tuple[bool, datetime] | None:
    latest: tuple[datetime, int, bool] | None = None
    for item in comments:
        if not isinstance(item, dict):
            raise ReviewAdmissionError("invalid GitHub comment")
        if not trusted_bot(item.get("user")):
            continue
        body = item.get("body")
        if not isinstance(body, str):
            raise ReviewAdmissionError("invalid trusted bot comment")
        state = review_receipt_state(body)
        if state is None or state.get("commit_sha") != head:
            continue
        comment_id = item.get("id")
        if type(comment_id) is not int or comment_id <= 0:
            raise ReviewAdmissionError("invalid review summary identity")
        updated = timestamp(item.get("updated_at"))
        accepted = state.get("status") == "completed" and state.get("has_unresolved_findings") is False
        candidate = (updated, comment_id, accepted)
        if latest is None or candidate[:2] > latest[:2]:
            latest = candidate
    return None if latest is None else (latest[2], latest[0])
