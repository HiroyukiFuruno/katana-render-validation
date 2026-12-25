"""Fail-closed aggregation of a GitHub pull request's formal reviews."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime


DECISIONS = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
NON_DECISIONS = {"COMMENTED", "PENDING"}


def _review_time(value: object, *, required: bool) -> datetime | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError("formal review timestamp is invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("formal review timestamp is invalid") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("formal review timestamp must include a timezone")
    return parsed


def formal_changes_requested(reviews: Iterable[object]) -> int:
    """Count reviewers whose latest submitted formal decision blocks the PR.

    COMMENTED and PENDING reviews are valid history entries, but cannot clear a
    prior decision. Every entry still needs a unique positive GitHub review ID,
    reviewer login, and recognized state; malformed API data is rejected.
    """
    latest: dict[int, tuple[datetime, int, str]] = {}
    seen_ids: set[int] = set()
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError("formal review is invalid")
        review_id = review.get("id")
        user = review.get("user")
        login = user.get("login") if isinstance(user, dict) else None
        user_id = user.get("id") if isinstance(user, dict) else None
        state = review.get("state")
        if (type(review_id) is not int or review_id <= 0 or review_id in seen_ids
                or not isinstance(login, str) or not login
                or type(user_id) is not int or user_id <= 0
                or not isinstance(state, str)
                or state not in DECISIONS | NON_DECISIONS):
            raise ValueError("formal review is invalid")
        seen_ids.add(review_id)
        timestamp = _review_time(review.get("submitted_at"), required=state in DECISIONS)
        if state in NON_DECISIONS:
            continue
        assert timestamp is not None
        candidate = (timestamp, review_id, state)
        previous = latest.get(user_id)
        if previous is None or previous[:2] < candidate[:2]:
            latest[user_id] = candidate
    return sum(state == "CHANGES_REQUESTED" for _time, _id, state in latest.values())
