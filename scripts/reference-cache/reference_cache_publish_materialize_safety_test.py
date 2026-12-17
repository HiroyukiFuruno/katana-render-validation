from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import cache_materialize
from cache_retention_journal import reserve
from cache_types import CacheInputError
from reference_cache_test_support import ReferenceCacheTestCase


class ReferenceCachePublishMaterializeSafetyTests(ReferenceCacheTestCase):
    def test_publish_rejects_unmanaged_same_key_directory(self) -> None:
        entry = self.root / self.key
        entry.mkdir(parents=True)
        user_file = entry / "user-data.bin"
        user_file.write_bytes(b"must-not-be-removed")
        inode = user_file.stat().st_ino
        result = self.run_owner([self.publish_operation()])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(user_file.read_bytes(), b"must-not-be-removed")
        self.assertEqual(user_file.stat().st_ino, inode)

    def test_registry_oserror_after_publish_removes_destination(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        destination = Path(self.temp.name) / "materialized"
        registry = self.root / ".materialize-runs.json"
        operation = {
            "op": "materialize",
            "key": self.key,
            "inputs": self.inputs,
            "expectedFiles": ["a.png"],
            "destination": str(destination),
        }
        published = False
        original = cache_materialize.update_materialize_registry

        def replace_registry(root: Path, key: str, path: Path, *, remove: bool,
                             temporary: Path | None = None, sidecar: Path | None = None,
                             temporary_identity: dict[str, int] | None = None) -> None:
            nonlocal published
            if remove:
                published = destination.is_dir()
                self.assertTrue(registry.is_file())
                registry.unlink()
                registry.mkdir()
            original(root, key, path, remove=remove, temporary=temporary, sidecar=sidecar,
                     temporary_identity=temporary_identity)

        with patch.object(cache_materialize, "update_materialize_registry", replace_registry):
            with self.assertRaises(CacheInputError):
                cache_materialize.materialize(self.root, operation)
        self.assertTrue(published, "registry failure did not occur after publication")
        self.assertFalse(destination.exists())

    def test_publish_replacement_clears_old_retention_journal(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        (self.root / self.key / "a.png").write_bytes(b"corrupt")
        reserve(self.root, [self.root / self.key])
        result = self.run_owner([self.publish_operation()])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / ".reference-cache-retention.json").exists())
