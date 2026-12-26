from __future__ import annotations

import unittest

from receipt import MARKER, accepted, body


SHA40 = "a" * 40
SHA64 = "b" * 64


def expected() -> dict[str, object]:
    return {
        "repo": "yukiyukiyukihiro/katana-render-validation", "pr": 101,
        "base": SHA40, "head": "c" * 40, "tree": "d" * 40,
        "workflow": ".github/workflows/macos.yml",
        "workflow_sha256": SHA64, "plan_sha256": "e" * 64,
        "commands": ["lint", "test"],
    }


def payload() -> dict[str, object]:
    return {
        **expected(), "platform": "darwin-arm64", "os_version": "macOS 26.0",
        "start": 1_000, "end": 1_100,
        "results": [
            {"name": "lint", "exit": 0, "stdout": SHA64, "stderr": SHA64, "elapsed_ns": 1},
            {"name": "test", "exit": 0, "stdout": SHA64, "stderr": SHA64, "elapsed_ns": 1},
        ],
        "tools_sha256": "f" * 64,
    }


def comment() -> dict[str, object]:
    return {
        "id": 101,
        "body": body(payload()), "user": {"login": "yukiyukiyukihiro", "type": "User"},
        "author_association": "OWNER", "created_at": "1970-01-01T00:18:20Z",
        "updated_at": "1970-01-01T00:18:20Z",
    }


class ReceiptTests(unittest.TestCase):
    def test_body_is_marker_and_compact_canonical_json(self) -> None:
        result = body(payload())
        self.assertTrue(result.startswith(MARKER + "\n{"))
        self.assertNotIn('", ', result)
        self.assertNotIn('": ', result)

    def test_accepts_one_fresh_owner_comment(self) -> None:
        self.assertTrue(accepted([comment()], expected(), 1_100))

    def test_rejects_edited_or_duplicate_comments(self) -> None:
        edited = comment()
        edited["updated_at"] = "1970-01-01T00:18:21Z"
        self.assertFalse(accepted([edited], expected(), 1_100))
        self.assertFalse(accepted([comment(), comment()], expected(), 1_100))
        self.assertFalse(accepted([comment(), edited], expected(), 1_100))
        for bad_id in (None, False, 0, "101"):
            self.assertFalse(accepted([dict(comment(), id=bad_id)], expected(), 1_100))

    def test_ignores_unrelated_comments_and_accepts_the_single_matching_owner(self) -> None:
        unrelated = {"body": "ordinary discussion", "user": {"login": "someone", "type": "User"}}
        other_owner = dict(comment(), id=102)
        other_owner["user"] = {"login": "yukiyukiyukihiro", "type": "Bot", "id": 1}
        wrong_workflow = payload()
        wrong_workflow["workflow"] = "other.yml"
        wrong = dict(comment(), id=103)
        wrong["body"] = body(wrong_workflow)
        self.assertTrue(accepted([unrelated, other_owner, wrong, comment()], expected(), 1_100))


if __name__ == "__main__":
    unittest.main()
