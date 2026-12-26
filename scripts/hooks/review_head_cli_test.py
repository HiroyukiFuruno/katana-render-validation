from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import call, patch

import review_head_cli as cli


class ReviewCliTest(unittest.TestCase):
    def test_source_precedes_live_review_and_final_checkout(self) -> None:
        root, executable, git = Path("/candidate"), Path("/trusted/gh"), Path("/trusted/git")
        events: list[str] = []

        def checkout(*args: object, **kwargs: object) -> int | None:
            if kwargs.get("verify_source") is True:
                events.append("source")
                return 7
            events.append("checkout")
            return None

        def review(*args: object, **kwargs: object) -> dict[str, object]:
            events.append("review")
            return {"repository": "owner/repo"}

        with (patch.object(cli, "require_github_cli") as binary,
              patch.object(cli, "require_git") as git_binary,
              patch.object(cli, "require_checkout", side_effect=checkout) as check,
              patch.object(cli, "authenticate_review", side_effect=review)):
            result = cli.verify(root, executable, "c" * 64, git, "e" * 64, "d" * 64, 7, 9,
                                "a" * 40, "b" * 40, "validation")
        self.assertEqual(events, ["source", "review", "checkout"])
        self.assertEqual(check.call_args_list, [call(root, "b" * 40, git_executable=git, verify_source=True),
                                                call(root, "b" * 40, "owner/repo", git_executable=git)])
        self.assertEqual(binary.call_count, 2)
        self.assertEqual(git_binary.call_count, 2)
        self.assertEqual(result["gitSha256"], "e" * 64)
        self.assertEqual(result["verifiedSourceFiles"], 7)
        self.assertIs(result["ignoredInputsVerified"], False)


if __name__ == "__main__":
    unittest.main()
