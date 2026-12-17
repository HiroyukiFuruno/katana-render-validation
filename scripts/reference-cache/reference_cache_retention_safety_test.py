from __future__ import annotations

import json
from pathlib import Path

from cache_types import SCHEMA, stable_json, input_key
from cache_retention_journal import JOURNAL_SCHEMA, reserve
from reference_cache_test_support import ReferenceCacheTestCase


class ReferenceCacheRetentionSafetyTests(ReferenceCacheTestCase):
    def test_materialize_rejects_symlinked_uncreated_parent(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        linked_parent = Path(self.temp.name) / "linked-parent"
        linked_parent.symlink_to(outside, target_is_directory=True)
        destination = linked_parent / "missing" / "materialized"
        result = self.run_owner([{
            "op": "materialize",
            "key": self.key,
            "inputs": self.inputs,
            "expectedFiles": ["a.png"],
            "destination": str(destination),
        }])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((outside / "missing").exists())
        self.assertFalse(destination.exists())

    def test_entry_referenced_by_another_slot_is_retained(self) -> None:
        first_inputs = self.inputs
        second_inputs = {**first_inputs, "fixtureSha256": "f" * 64}
        first_key = input_key(first_inputs)
        second_key = input_key(second_inputs)
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        second = self.publish_operation()
        second["key"] = second_key
        second["inputs"] = second_inputs
        self.assertEqual(self.run_owner([second]).returncode, 0)
        other_slot = {"renderer": "plantuml", "fixture": "other", "environment": "test"}
        (self.root / ".reference-cache-slots.json").write_text(json.dumps({
            "schema": SCHEMA,
            "slots": {stable_json(other_slot): first_key},
        }))
        result = self.run_owner([{
            "op": "retain",
            "slot": first_inputs["slot"],
            "currentKey": second_key,
        }])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.root.joinpath(first_key).is_dir())

    def test_prune_rejects_symlinked_retention_registry(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        entry = self.root / self.key
        info = entry.lstat()
        target = self.root.parent / "foreign-retention.json"
        target.write_text(json.dumps({
            "schema": JOURNAL_SCHEMA,
            "identity": {"schema": SCHEMA, "root": str(self.root.resolve())},
            "entries": [{"key": self.key, "dev": info.st_dev, "ino": info.st_ino, "mode": info.st_mode & 0o7777}],
        }))
        registry = self.root / ".reference-cache-retention.json"
        registry.symlink_to(target)
        original = target.read_bytes()
        result = self.run_owner([{"op": "prune", "maxBytes": 0, "protectedKeys": []}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(entry.is_dir())
        self.assertTrue(registry.is_symlink())
        self.assertEqual(target.read_bytes(), original)

    def test_retention_pending_symlink_does_not_overwrite_external_file(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        external = self.root.parent / "foreign-retention-pending.json"
        external.write_text("keep-retention")
        pending = self.root / "..reference-cache-retention.json.pending"
        pending.symlink_to(external)
        reserve(self.root, [self.root / self.key])
        self.assertEqual(external.read_text(), "keep-retention")
        self.assertTrue(pending.is_symlink())

    def test_stale_pending_file_does_not_block_later_writes(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        pending = self.root / "..reference-cache-retention.json.pending"
        pending.write_text("interrupted-write")
        reserve(self.root, [self.root / self.key])
        reserve(self.root, [self.root / self.key])
        self.assertEqual(pending.read_text(), "interrupted-write")
