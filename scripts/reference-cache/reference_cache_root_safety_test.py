from __future__ import annotations

from pathlib import Path

from cache_types import CacheInputError
from cache_validation import cache_root
from reference_cache_test_support import ReferenceCacheTestCase


class ReferenceCacheRootSafetyTests(ReferenceCacheTestCase):
    def test_uncreated_root_rejects_existing_symlink_ancestor(self) -> None:
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        linked_parent = Path(self.temp.name) / "linked-parent"
        linked_parent.symlink_to(outside, target_is_directory=True)
        root = linked_parent / "new-cache"
        with self.assertRaises(CacheInputError):
            cache_root(str(root))
        self.assertTrue(linked_parent.is_symlink())
        self.assertFalse(root.exists())
        self.assertFalse((outside / ".reference-cache-owner.json").exists())
        self.assertFalse((outside / ".reference-cache-owner.json.pending").exists())
