"""Make the final admission decision from independently fetched GitHub data."""
from __future__ import annotations

import re
from typing import cast

from review_head_fallback import latest_final_receipt
from review_head_formal import formal_changes_requested
from review_head_receipts import latest_summary
from review_head_threads import unresolved_thread_count
from review_head_types import ReviewAdmissionError, timestamp


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ReviewAdmissionError(label + " is invalid")
    return cast(dict[str, object], value)


def pull_identity(value: object, repository_id: int, number: int,
                  base_sha: str, head_sha: str, purpose: str) -> tuple[object, ...]:
    if (type(repository_id) is not int or repository_id <= 0 or type(number) is not int or number <= 0
            or purpose not in {"validation", "release"}
            or re.fullmatch(r"[0-9a-f]{40}", base_sha) is None
            or re.fullmatch(r"[0-9a-f]{40}", head_sha) is None):
        raise ReviewAdmissionError("expected PR identity is invalid")
    pull = _object(value, "pull request")
    base, head = _object(pull.get("base"), "PR base"), _object(pull.get("head"), "PR head")
    repository = _object(base.get("repo"), "base repository")
    author_id = _object(pull.get("user"), "PR author").get("id")
    state = pull.get("state")
    if (type(pull.get("number")) is not int or pull.get("number") != number
            or type(repository.get("id")) is not int or repository.get("id") != repository_id
            or base.get("sha") != base_sha or head.get("sha") != head_sha
            or not isinstance(state, str) or state not in {"open", "closed"}
            or type(author_id) is not int or author_id <= 0 or type(pull.get("draft")) is not bool):
        raise ReviewAdmissionError("pull request identity differs")
    if pull.get("state") == "closed" and not isinstance(pull.get("merged_at"), str):
        raise ReviewAdmissionError("closed pull request was not merged")
    if purpose == "release" and pull.get("draft") is not False:
        raise ReviewAdmissionError("draft pull request cannot authorize release")
    updated = timestamp(pull.get("updated_at"))
    return (repository_id, number, base_sha, head_sha, pull["state"], pull["draft"], updated,
            pull.get("merged_at"), pull.get("body"), author_id)


def review_decision(comments: list[object], reviews: list[object], pages: object,
                    pull: dict[str, object], head: str) -> dict[str, object]:
    unresolved = unresolved_thread_count(pages)
    changes = formal_changes_requested(reviews)
    if unresolved or changes:
        raise ReviewAdmissionError("pull request has unresolved review findings")
    summary = latest_summary(comments, head)
    accepted = bool(summary and summary[0])
    if not accepted:
        final = latest_final_receipt(comments, reviews, pull, head)
        accepted = final is not None and (summary is None or final > summary[1])
    if not accepted:
        raise ReviewAdmissionError("review for the expected HEAD is incomplete")
    return {"reviewComplete": True, "unresolvedThreads": unresolved, "changesRequested": changes}
