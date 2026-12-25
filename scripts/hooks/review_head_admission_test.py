from __future__ import annotations

import unittest

from review_head_admission import pull_identity, review_decision
from review_head_receipts_test import AUTHOR, BOT, HEAD, MARKER, PULL, comment, summary
from review_head_threads_test import page
from review_head_types import ReviewAdmissionError

BASE = "b" * 40
REPO = 1234
PULL_DATA: dict[str, object] = {
    "number": 42, "base": {"sha": BASE, "repo": {"id": REPO}}, "head": {"sha": HEAD},
    "state": "open", "draft": True, "updated_at": "2026-01-01T00:03:00Z",
    "merged_at": None, **PULL,
}


class ReviewAdmissionTest(unittest.TestCase):
    def test_pr_identity_requires_expected_repo_head_and_base(self) -> None:
        self.assertEqual(pull_identity(PULL_DATA, REPO, 42, BASE, HEAD, "validation")[:4],
                         (REPO, 42, BASE, HEAD))
        for value in ({**PULL_DATA, "number": True}, {**PULL_DATA, "head": {"sha": "c" * 40}},
                      {**PULL_DATA, "base": {"sha": BASE, "repo": {"id": 1}}},
                      {**PULL_DATA, "draft": 0}, {**PULL_DATA, "state": "closed"},
                      {**PULL_DATA, "user": {"id": None}}):
            with self.subTest(value=value), self.assertRaises(ReviewAdmissionError):
                pull_identity(value, REPO, 42, BASE, HEAD, "validation")

    def test_draft_can_be_validated_but_not_authorize_release(self) -> None:
        with self.assertRaisesRegex(ReviewAdmissionError, "draft"):
            pull_identity(PULL_DATA, REPO, 42, BASE, HEAD, "release")
        ready = {**PULL_DATA, "draft": False}
        self.assertEqual(pull_identity(ready, REPO, 42, BASE, HEAD, "release")[:4],
                         (REPO, 42, BASE, HEAD))

    def test_resolved_summary_is_accepted(self) -> None:
        result = review_decision([comment(summary())], [], [page([], False, None)], PULL_DATA, HEAD)
        self.assertEqual(result, {"reviewComplete": True, "unresolvedThreads": 0, "changesRequested": 0})

    def test_rejects_unresolved_thread_and_change_request(self) -> None:
        review = {"id": 9, "user": {"login": "reviewer", "id": 99}, "state": "CHANGES_REQUESTED",
                  "submitted_at": "2026-01-01T00:00:00Z"}
        with self.assertRaises(ReviewAdmissionError):
            review_decision([comment(summary())], [], [page([{"id": "x", "isResolved": False}], False, None)],
                            PULL_DATA, HEAD)
        with self.assertRaises(ReviewAdmissionError):
            review_decision([comment(summary())], [review], [page([], False, None)], PULL_DATA, HEAD)

    def test_rejects_spoofed_or_currently_running_review(self) -> None:
        marker = comment(MARKER, identity=AUTHOR, identifier=3, when="2026-01-01T00:00:00Z")
        receipt = ('<!-- codex-review-receipt:v1 -->\n\nCodex Review: Didn\'t find any major issues.\n\n'
                   f'**Reviewed commit:** `{HEAD[:10]}`')
        prior = comment(receipt, identifier=4, when="2026-01-01T00:01:00Z")
        active = comment(summary(status="running"), identifier=5, when="2026-01-01T00:02:00Z")
        with self.assertRaises(ReviewAdmissionError):
            review_decision([marker, prior, active], [], [page([], False, None)], PULL_DATA, HEAD)
        with self.assertRaises(ReviewAdmissionError):
            review_decision([comment(summary(), identity={"login": "fake", "type": "Bot"})], [],
                            [page([], False, None)], PULL_DATA, HEAD)

    def test_formal_findings_do_not_override_unresolved_summary(self) -> None:
        marker = comment(MARKER, identity=AUTHOR, identifier=3, when="2026-01-01T00:00:00Z")
        unresolved = comment(summary(unresolved="true"), identifier=5, when="2026-01-01T00:01:00Z")
        review = {"id": 8, "user": BOT, "state": "COMMENTED", "commit_id": HEAD,
                  "body": '<!-- codex-review-receipt:v1 -->\n\n### Findings\n\n'
                          f'**Reviewed commit:** `{HEAD[:10]}`',
                  "submitted_at": "2026-01-01T00:02:00Z"}
        with self.assertRaises(ReviewAdmissionError):
            review_decision([marker, unresolved], [review], [page([], False, None)], PULL_DATA, HEAD)


if __name__ == "__main__":
    unittest.main()
