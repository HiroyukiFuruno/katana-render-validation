from __future__ import annotations

import unittest
from typing import cast

from review_head_threads import _complete_thread_pages, unresolved_thread_count
from review_head_types import ReviewAdmissionError


def page(nodes: list[dict[str, object]], has_next: bool, cursor: str | None) -> dict[str, object]:
    return {"data": {"repository": {"pullRequest": {"reviewThreads": {
        "nodes": nodes, "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
    }}}}}


class ReviewHeadThreadsTest(unittest.TestCase):
    def test_complete_pages_count_only_unresolved_threads(self) -> None:
        pages = [page([{"id": "t1", "isResolved": True}], True, "c1"),
                 page([{"id": "t2", "isResolved": False}], False, "c2")]
        self.assertEqual(unresolved_thread_count(pages), 1)
        self.assertTrue(_complete_thread_pages(pages))

    def test_empty_response_is_rejected(self) -> None:
        with self.assertRaises(ReviewAdmissionError):
            unresolved_thread_count([])

    def test_graphql_errors_and_missing_data_are_rejected(self) -> None:
        with self.assertRaises(ReviewAdmissionError):
            unresolved_thread_count([{ "errors": [{"message": "denied"}]}])
        with self.assertRaises(ReviewAdmissionError):
            unresolved_thread_count([{}])

    def test_page_info_and_thread_types_are_strict(self) -> None:
        invalid = [
            page([], cast(bool, 1), "c1"),
            page([], False, cast(str | None, 1)),
            page([{"id": "t1", "isResolved": 0}], False, None),
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ReviewAdmissionError):
                unresolved_thread_count(value)

    def test_page_count_cursor_and_thread_ids_are_checked(self) -> None:
        cases = [
            [page([], True, "c1")],
            [page([], True, "c1"), page([], True, "c2")],
            [page([], True, "c1"), page([], False, "c1")],
            [page([{"id": "t1", "isResolved": False}], True, "c1"),
             page([{"id": "t1", "isResolved": True}], False, "c2")],
        ]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(ReviewAdmissionError):
                unresolved_thread_count(value)

    def test_complete_pages_returns_false_for_invalid_input(self) -> None:
        self.assertFalse(_complete_thread_pages([]))


if __name__ == "__main__":
    unittest.main()
