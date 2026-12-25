from __future__ import annotations

import unittest

from review_head_formal import formal_changes_requested


def review(review_id: int, login: str, state: str, submitted_at: str | None) -> dict[str, object]:
    return {"id": review_id, "user": {"login": login, "id": ord(login[0])}, "state": state,
            "submitted_at": submitted_at}


class FormalReviewTest(unittest.TestCase):
    def test_latest_decision_per_reviewer(self) -> None:
        reviews = [
            review(1, "a", "CHANGES_REQUESTED", "2026-01-03T00:00:00Z"),
            review(2, "a", "APPROVED", "2026-01-04T00:00:00Z"),
            review(3, "b", "APPROVED", "2026-01-01T00:00:00+00:00"),
            review(4, "b", "CHANGES_REQUESTED", "2026-01-02T00:00:00+00:00"),
        ]
        self.assertEqual(formal_changes_requested(reviews), 1)

    def test_dismiss_clears_but_comment_and_pending_do_not(self) -> None:
        reviews = [
            review(1, "a", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
            review(2, "a", "COMMENTED", "2026-01-02T00:00:00Z"),
            review(3, "b", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
            review(4, "b", "PENDING", None),
            review(5, "c", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
            review(6, "c", "DISMISSED", "2026-01-02T00:00:00Z"),
        ]
        self.assertEqual(formal_changes_requested(reviews), 2)

    def test_same_timestamp_uses_review_id(self) -> None:
        reviews = [
            review(9, "a", "APPROVED", "2026-01-01T00:00:00Z"),
            review(10, "a", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z"),
        ]
        self.assertEqual(formal_changes_requested(reviews), 1)

    def test_renamed_reviewer_is_matched_by_stable_user_id(self) -> None:
        original = review(1, "a", "CHANGES_REQUESTED", "2026-01-01T00:00:00Z")
        renamed = {**review(2, "z", "APPROVED", "2026-01-02T00:00:00Z"),
                   "user": {"login": "z", "id": ord("a")}}
        self.assertEqual(formal_changes_requested([original, renamed]), 0)

    def test_rejects_missing_or_malformed_reviews(self) -> None:
        invalid = [
            {"id": 1, "user": {"login": "a"}, "state": "APPROVED"},
            review(2, "a", "APPROVED", "2026-01-01T00:00:00"),
            review(3, "a", "UNKNOWN", "2026-01-01T00:00:00Z"),
            review(4, "a", "APPROVED", "not-a-time"),
            {"id": 6, "user": {"login": "a"}, "state": "PENDING"},
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                formal_changes_requested([value])
        duplicate = [review(5, "a", "APPROVED", "2026-01-01T00:00:00Z"),
                     review(5, "b", "APPROVED", "2026-01-02T00:00:00Z")]
        with self.assertRaises(ValueError):
            formal_changes_requested(duplicate)

    def test_rejects_duplicate_ids_across_history(self) -> None:
        values = [review(1, "a", "APPROVED", "2026-01-01T00:00:00Z"),
                  review(1, "b", "APPROVED", "2026-01-02T00:00:00Z")]
        with self.assertRaises(ValueError):
            formal_changes_requested(values)


if __name__ == "__main__":
    unittest.main()
