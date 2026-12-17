from __future__ import annotations

import json
import os
from pathlib import Path

from reference_cache_test_support import ReferenceCacheTestCase


class ReferenceCacheMaterializeTests(ReferenceCacheTestCase):
    def test_materialize_requires_complete_expected_inventory_and_matching_key(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        destination = Path(self.temp.name) / "missing-expected"
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs,
                                 "destination": str(destination)}])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(destination.exists())
        result = self.run_owner([{"op": "materialize", "key": "0" * 64, "inputs": self.inputs,
                                 "expectedFiles": ["a.png"], "destination": str(Path(self.temp.name) / "wrong-key")}])
        self.assertNotEqual(result.returncode, 0)

    def test_corrupt_entry_is_never_materialized(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        self.root.joinpath(self.key, "a.png").write_bytes(b"corrupt")
        destination = Path(self.temp.name) / "materialized"
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs,
                                 "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["results"], [False])
        self.assertFalse(destination.exists())

    def test_corrupt_registry_blocks_unmanaged_materialize(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        self.root.joinpath(".materialize-runs.json").write_text("{")
        destination = Path(self.temp.name) / "blocked"
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs,
                                 "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(destination.exists())

    def test_registry_invalid_run_is_not_silently_dropped(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry = self.root / ".materialize-runs.json"
        registry.write_text(json.dumps({"schema": "katana-reference-cache-v1",
                                        "runs": [{"root": str(self.root), "key": self.key}, "bad"]}))
        corrupt = registry.read_bytes()
        result = self.run_owner([self.publish_operation()])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(registry.read_bytes(), corrupt)

    def test_registry_identity_fields_fail_closed_for_recover_and_publish(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry = self.root / ".materialize-runs.json"
        invalid_rows = (
            {"root": "/foreign", "key": self.key, "destination": "/tmp/output"},
            {"root": str(self.root), "key": "bad", "destination": "/tmp/output"},
            {"root": str(self.root), "key": self.key, "destination": "relative-output"},
        )
        for row in invalid_rows:
            with self.subTest(row=row):
                registry.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": [row]}))
                original = registry.read_bytes()
                for operation in ({"op": "recover"}, {"op": "publish", **self.publish_operation()}):
                    result = self.run_owner([operation])
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(registry.read_bytes(), original)

    def test_registry_symlink_and_target_are_unchanged(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry = self.root / ".materialize-runs.json"
        target = Path(self.temp.name) / "registry-target.json"
        target.write_text("{\"runs\": []}\n")
        os.symlink(target, registry)
        original = target.read_bytes()
        result = self.run_owner([self.publish_operation()])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(registry.is_symlink())
        self.assertEqual(target.read_bytes(), original)

    def test_recover_rejects_registry_symlink_and_preserves_target(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry = self.root / ".materialize-runs.json"
        target = Path(self.temp.name) / "recover-registry-target.json"
        target.write_text("{\"schema\": \"katana-reference-cache-entry-v1\", \"runs\": []}\n")
        registry.symlink_to(target)
        original = target.read_bytes()
        result = self.run_owner([{"op": "recover"}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(registry.is_symlink())
        self.assertEqual(target.read_bytes(), original)

    def test_recover_rejects_invalid_registry_row(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry = self.root / ".materialize-runs.json"
        registry.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": ["bad"]}))
        original = registry.read_bytes()
        result = self.run_owner([{"op": "recover"}])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(registry.read_bytes(), original)

    def test_corrupt_or_surplus_entry_is_repaired_by_publish(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        self.root.joinpath(self.key, "unexpected.bin").write_bytes(b"surplus")
        destination = Path(self.temp.name) / "repaired"
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs,
                                 "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertEqual(json.loads(result.stdout)["results"], [False])
        self.assertFalse(destination.exists())
        result = self.run_owner([self.publish_operation()])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["results"], [True])
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs,
                                 "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(destination.joinpath("a.png").is_file())

    def test_prune_counts_manifest_and_preserves_protected(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        registry_temp = self.root / ".materialize-runs.pending"
        registry_temp.write_text("")
        result = self.run_owner([{"op": "prune", "maxBytes": 0, "protectedKeys": [self.key]}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(registry_temp.exists())
        self.assertTrue(self.root.joinpath(self.key).is_dir())
