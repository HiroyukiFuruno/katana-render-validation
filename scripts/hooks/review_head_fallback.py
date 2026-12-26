"""Validate the established final-review marker and trusted bot receipts."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from review_head_types import ReviewAdmissionError, timestamp, trusted_bot


def _final_marker(comments: list[object], pull: dict[str, object], head: str) -> datetime | None:
    author, body = pull.get("user"), pull.get("body")
    if not isinstance(author, dict) or type(author.get("id")) is not int or not isinstance(body, str):
        raise ReviewAdmissionError("pull request author or body is invalid")
    expected = (f"<!-- krr-review phase=final head={head} "
                f"body-sha256={hashlib.sha256(body.encode('utf-8')).hexdigest()} -->")
    latest: tuple[datetime, int, str] | None = None
    for item in comments:
        if not isinstance(item, dict):
            raise ReviewAdmissionError("invalid GitHub comment")
        user, text = item.get("user"), item.get("body")
        if (not isinstance(user, dict) or user.get("id") != author["id"]
                or user.get("type") != "User" or not isinstance(text, str)
                or "<!-- krr-review phase=final " not in text):
            continue
        comment_id = item.get("id")
        if type(comment_id) is not int or comment_id <= 0:
            raise ReviewAdmissionError("invalid final marker identity")
        created = timestamp(item.get("created_at"))
        updated = timestamp(item.get("updated_at"))
        if updated < created:
            raise ReviewAdmissionError("final marker timestamps differ")
        candidate = (updated, comment_id, text)
        if latest is None or candidate[:2] > latest[:2]:
            latest = candidate
    return None if latest is None or expected not in latest[2] else latest[0]


def _formal_time(reviews: list[object], head: str, marker: datetime) -> list[datetime]:
    accepted: list[datetime] = []
    for item in reviews:
        if not isinstance(item, dict) or not trusted_bot(item.get("user")):
            continue
        if item.get("commit_id") != head or item.get("state") != "COMMENTED":
            continue
        body = item.get("body")
        if not isinstance(body, str):
            continue
        clean = re.fullmatch(
            r"<!-- codex-review-receipt:v1 -->\n\n"
            r"Codex Review: Didn't find any major issues\.(?: [^<>\r\n]{1,160})?\n\n"
            r"\*\*Reviewed commit:\*\* `([0-9a-f]{10,40})`\n?", body)
        if clean is not None and head.startswith(clean.group(1)):
            submitted = timestamp(item.get("submitted_at"))
            if submitted > marker:
                accepted.append(submitted)
    return accepted


def _comment_time(comments: list[object], head: str, marker: datetime) -> list[datetime]:
    pattern = re.compile(
        r"\A<!-- codex-review-receipt:v1 -->\n\n"
        r"Codex Review: Didn't find any major issues\.(?: [^<>\r\n]{1,160})?\n\n"
        r"\*\*Reviewed commit:\*\* `([0-9a-f]{10,40})`(?:\n|\Z)"
    )
    accepted: list[datetime] = []
    for item in comments:
        if not isinstance(item, dict) or not trusted_bot(item.get("user")):
            continue
        body = item.get("body")
        if not isinstance(body, str):
            raise ReviewAdmissionError("invalid trusted bot comment")
        match = pattern.match(body)
        if (match is None or body.count("**Reviewed commit:**") != 1
                or body.count("<!-- codex-review-receipt:v1 -->") != 1 or not head.startswith(match.group(1))):
            continue
        created, updated = timestamp(item.get("created_at")), timestamp(item.get("updated_at"))
        if marker < created <= updated:
            accepted.append(created)
    return accepted


def latest_final_receipt(comments: list[object], reviews: list[object],
                         pull: dict[str, object], head: str) -> datetime | None:
    marker = _final_marker(comments, pull, head)
    if marker is None:
        return None
    receipts = _formal_time(reviews, head, marker) + _comment_time(comments, head, marker)
    return max(receipts) if receipts else None
