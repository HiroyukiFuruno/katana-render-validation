from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cache_retention_journal import read_pending
from cache_types import CacheInputError, RETENTION_REGISTRY


class RetentionJournalValidationTests(unittest.TestCase):
    def test_duplicate_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / RETENTION_REGISTRY).write_text(json.dumps({
                "schema": "katana-reference-cache-retention-v2",
                "identity": {"schema": "katana-reference-cache-v1", "root": str(root.resolve())},
                "entries": [
                    {"key": "a" * 64, "dev": 1, "ino": 2, "mode": 448},
                    {"key": "a" * 64, "dev": 1, "ino": 3, "mode": 448},
                ],
            }))
            with self.assertRaises(CacheInputError):
                read_pending(root)

    def test_non_string_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / RETENTION_REGISTRY).write_text(json.dumps({
                "schema": "katana-reference-cache-retention-v2",
                "identity": {"schema": "katana-reference-cache-v1", "root": str(root.resolve())},
                "entries": [{"key": 1, "dev": 1, "ino": 2, "mode": 448}],
            }))
            with self.assertRaises(CacheInputError):
                read_pending(root)


if __name__ == "__main__":
    unittest.main()
