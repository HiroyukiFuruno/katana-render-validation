"""Strictly validate paginated GitHub review-thread responses."""
from __future__ import annotations

from collections.abc import Mapping

from review_head_types import ReviewAdmissionError


def _error(message: str) -> ReviewAdmissionError:
    return ReviewAdmissionError("GitHub review threads: " + message)


def _page_parts(page: object) -> tuple[list[object], Mapping[str, object]]:
    if not isinstance(page, Mapping):
        raise _error("page is invalid")
    errors = page.get("errors")
    if errors not in (None, []):
        raise _error("GraphQL returned errors")
    data = page.get("data")
    repository = data.get("repository") if isinstance(data, Mapping) else None
    pull_request = repository.get("pullRequest") if isinstance(repository, Mapping) else None
    threads = pull_request.get("reviewThreads") if isinstance(pull_request, Mapping) else None
    if not isinstance(threads, Mapping):
        raise _error("reviewThreads data is missing")
    nodes = threads.get("nodes")
    page_info = threads.get("pageInfo")
    if not isinstance(nodes, list) or not isinstance(page_info, Mapping):
        raise _error("nodes or pageInfo is missing")
    return nodes, page_info


def unresolved_thread_count(pages: object) -> int:
    """Validate every GraphQL page and return its unresolved-thread count."""
    if not isinstance(pages, list) or not pages:
        raise _error("response has no pages")
    seen_cursors: set[str] = set()
    seen_ids: set[str] = set()
    unresolved = 0
    for index, page in enumerate(pages):
        nodes, page_info = _page_parts(page)
        has_next = page_info.get("hasNextPage")
        if type(has_next) is not bool:
            raise _error("hasNextPage is not boolean")
        if has_next != (index < len(pages) - 1):
            raise _error("page count disagrees with hasNextPage")
        if "endCursor" not in page_info:
            raise _error("endCursor is missing")
        cursor = page_info["endCursor"]
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise _error("endCursor is invalid")
        if cursor is not None:
            if cursor in seen_cursors:
                raise _error("cursor is reused")
            seen_cursors.add(cursor)
        if has_next and cursor is None:
            raise _error("next page has no endCursor")
        for node in nodes:
            if not isinstance(node, Mapping):
                raise _error("thread node is invalid")
            thread_id = node.get("id")
            resolved = node.get("isResolved")
            if not isinstance(thread_id, str) or not thread_id:
                raise _error("thread id is invalid")
            if thread_id in seen_ids:
                raise _error("thread id is duplicated")
            if type(resolved) is not bool:
                raise _error("thread state is not boolean")
            seen_ids.add(thread_id)
            unresolved += not resolved
    return unresolved


def _unresolved_thread_count(pages: object) -> int:
    return unresolved_thread_count(pages)


def _complete_thread_pages(pages: object) -> bool:
    try:
        unresolved_thread_count(pages)
    except ReviewAdmissionError:
        return False
    return True
