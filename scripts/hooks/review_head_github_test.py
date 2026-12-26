from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from review_head_admission_test import BASE, PULL_DATA, REPO
from review_head_github import _pages, _request, _snapshot_sha256, authenticate_review
from review_head_receipts_test import HEAD, comment, summary
from review_head_threads_test import page
from review_head_types import ReviewAdmissionError

GH = Path("/trusted/gh")


def responses() -> list[object]:
    snapshot: list[object] = [[[comment(summary())]], [[]], [page([], False, None)]]
    return [{"id": REPO, "full_name": "owner/repo"}, PULL_DATA,
            *snapshot, PULL_DATA, *snapshot, PULL_DATA]


class GitHubReviewAdmissionTest(unittest.TestCase):
    def test_authenticated_data_and_fixed_query_scope(self) -> None:
        with patch("review_head_github._request", side_effect=responses()) as request:
            result = authenticate_review(GH, REPO, 42, BASE, HEAD, "validation")
        snapshot: tuple[list[object], list[object], object] = (
            [comment(summary())], [], [page([], False, None)],
        )
        self.assertEqual(result, {"repositoryId": REPO, "repository": "owner/repo", "pullRequest": 42, "baseSha": BASE,
                                  "headSha": HEAD, "purpose": "validation",
                                  "reviewSnapshotSha256": _snapshot_sha256(snapshot), "reviewComplete": True,
                                  "unresolvedThreads": 0, "changesRequested": 0})
        self.assertEqual(request.call_count, 10)
        self.assertEqual(request.call_args_list[0].args, (GH, [f"repositories/{REPO}"]))
        self.assertEqual(request.call_args_list[-1].args, (GH, ["repos/owner/repo/pulls/42"]))

    def test_rejects_stale_or_changed_pull(self) -> None:
        values = responses()
        values[-1] = {**PULL_DATA, "head": {"sha": "c" * 40}}
        with patch("review_head_github._request", side_effect=values), self.assertRaises(ReviewAdmissionError):
            authenticate_review(GH, REPO, 42, BASE, HEAD, "validation")
        values = responses()
        values[-1] = {**PULL_DATA, "updated_at": "2026-01-01T00:04:00Z"}
        with patch("review_head_github._request", side_effect=values), self.assertRaises(ReviewAdmissionError):
            authenticate_review(GH, REPO, 42, BASE, HEAD, "validation")

    def test_rejects_review_changed_during_authentication(self) -> None:
        values = responses()
        values[6] = [[comment(summary(status="running"))]]
        with patch("review_head_github._request", side_effect=values), self.assertRaises(ReviewAdmissionError):
            authenticate_review(GH, REPO, 42, BASE, HEAD, "validation")

    def test_rejects_bad_repo_pagination_and_graphql_errors(self) -> None:
        values = responses()
        values[0] = {"id": REPO, "full_name": "owner/repo?unsafe"}
        with patch("review_head_github._request", side_effect=values), self.assertRaises(ReviewAdmissionError):
            authenticate_review(GH, REPO, 42, BASE, HEAD, "validation")
        invalid_pages: tuple[object, ...] = ([], [{}], [[], {}])
        for value in invalid_pages:
            with self.subTest(value=value), self.assertRaises(ReviewAdmissionError):
                _pages(value)
        for value in ([[{"id": 1}], [{"id": 1}]], [[{"id": True}]], [[{}]]):
            with self.subTest(value=value), self.assertRaises(ReviewAdmissionError):
                _pages(value)
        values = responses()
        values[4] = [{"errors": [{"message": "denied"}]}]
        with patch("review_head_github._request", side_effect=values), self.assertRaises(ReviewAdmissionError):
            authenticate_review(GH, REPO, 42, BASE, HEAD, "validation")

    def test_network_failures_do_not_expose_stderr(self) -> None:
        failed = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="secret")
        with patch("review_head_github.subprocess.run", return_value=failed):
            with self.assertRaises(ReviewAdmissionError) as error:
                _request(GH, ["repos/owner/repo"])
        self.assertNotIn("secret", str(error.exception))
        with patch("review_head_github.subprocess.run", side_effect=subprocess.TimeoutExpired("gh", 60)):
            with self.assertRaises(ReviewAdmissionError):
                _request(GH, ["repos/owner/repo"])


if __name__ == "__main__":
    unittest.main()
