from __future__ import annotations

import json

from cache_types import SCHEMA, input_key, stable_json
from reference_cache_test_support import ReferenceCacheTestCase


class ReferenceCachePruneSlotSafetyTests(ReferenceCacheTestCase):
    def write_slots(self, slots: list[tuple[dict[str, str], str]]) -> None:
        self.root.joinpath(".reference-cache-slots.json").write_text(json.dumps({
            "schema": SCHEMA,
            "slots": {stable_json(slot): key for slot, key in slots},
        }))

    def test_prune_preserves_current_slot_key_at_zero_limit(self) -> None:
        key = self.key
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        self.write_slots([(self.inputs["slot"], key)])
        result = self.run_owner([{"op": "prune", "maxBytes": 0, "protectedKeys": []}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.root.joinpath(key).is_dir())

    def test_prune_preserves_current_keys_from_all_slots(self) -> None:
        first_inputs = self.inputs
        second_inputs = {**first_inputs, "fixtureSha256": "f" * 64}
        second_inputs["slot"] = {"renderer": "plantuml", "fixture": "other", "environment": "test"}
        first_key = input_key(first_inputs)
        second_key = input_key(second_inputs)
        second = self.publish_operation()
        second["key"] = second_key
        second["inputs"] = second_inputs
        self.assertEqual(self.run_owner([self.publish_operation(), second]).returncode, 0)
        self.write_slots([(first_inputs["slot"], first_key), (second_inputs["slot"], second_key)])
        result = self.run_owner([{"op": "prune", "maxBytes": 0, "protectedKeys": []}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.root.joinpath(first_key).is_dir())
        self.assertTrue(self.root.joinpath(second_key).is_dir())

    def test_prune_rejects_corrupt_slot_registry_before_deletion(self) -> None:
        second_inputs = {**self.inputs, "fixtureSha256": "f" * 64}
        second = self.publish_operation()
        second["key"] = input_key(second_inputs)
        second["inputs"] = second_inputs
        self.assertEqual(self.run_owner([self.publish_operation(), second]).returncode, 0)
        first_key = self.key
        second_key = input_key(second_inputs)
        self.root.joinpath(".reference-cache-slots.json").write_text("{")
        result = self.run_owner([{"op": "prune", "maxBytes": 0, "protectedKeys": []}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.root.joinpath(first_key).is_dir())
        self.assertTrue(self.root.joinpath(second_key).is_dir())

    def test_slot_registry_symlink_is_rejected_by_prune_and_retain(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry = self.root / ".reference-cache-slots.json"
        target = self.root.parent / "foreign-slots.json"
        target.write_text(json.dumps({"schema": SCHEMA, "slots": {"foreign": self.key}}))
        registry.symlink_to(target)
        original = target.read_bytes()
        prune = self.run_owner([{"op": "prune", "maxBytes": 0, "protectedKeys": []}])
        self.assertNotEqual(prune.returncode, 0)
        self.assertTrue((self.root / self.key).is_dir())
        self.assertEqual(target.read_bytes(), original)
        retain = self.run_owner([{"op": "retain", "slot": self.inputs["slot"], "currentKey": self.key}])
        self.assertNotEqual(retain.returncode, 0)
        self.assertTrue(registry.is_symlink())

    def test_slot_pending_symlink_does_not_overwrite_external_file(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        external = self.root.parent / "foreign-slot-pending.json"
        external.write_text("keep-slot")
        pending = self.root / "..reference-cache-slots.json.pending"
        pending.symlink_to(external)
        result = self.run_owner([{"op": "retain", "slot": self.inputs["slot"], "currentKey": self.key}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(external.read_text(), "keep-slot")
        self.assertTrue(pending.is_symlink())
