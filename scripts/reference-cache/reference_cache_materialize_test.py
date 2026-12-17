from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import cache_materialize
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

    def test_recover_rejects_replaced_registered_temporary(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        destination = Path(self.temp.name) / "materialized"
        temporary = destination.parent / ".materialized.cache-1-token"
        temporary.mkdir()
        original_identity = temporary.stat()
        temporary.rmdir()
        temporary.mkdir()
        marker = temporary.with_name(temporary.name + ".marker")
        marker.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "kind": "materialize", "root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve())}))
        (self.root / ".materialize-runs.json").write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": [{"root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve()), "temporary": str(temporary.resolve()), "sidecar": str(marker.resolve()), "temporaryIdentity": {"dev": original_identity.st_dev, "ino": original_identity.st_ino, "mode": original_identity.st_mode & 0o7777}}]}))
        result = self.run_owner([{"op": "recover"}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(temporary.is_dir())
        self.assertTrue(marker.is_file())

    def test_recover_clears_record_when_destination_parent_is_gone(self) -> None:
        destination = Path(self.temp.name) / "gone" / "materialized"
        registry = self.root / ".materialize-runs.json"
        self.assertEqual(self.run_owner([{"op": "key", "inputs": self.inputs}]).returncode, 0)
        registry.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": [{"root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve())}]}))
        result = self.run_owner([{"op": "recover"}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(registry.read_text())["runs"], [])

    def test_retry_recovers_marker_created_before_temporary(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        destination = Path(self.temp.name) / "marker-only"
        temporary = destination.parent / ".marker-only.cache-1-token"
        marker = temporary.with_name(temporary.name + ".marker")
        marker.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "kind": "materialize", "root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve())}))
        (self.root / ".materialize-runs.json").write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": [{"root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve()), "temporary": str(temporary.resolve()), "sidecar": str(marker.resolve())}]}))
        self.assertEqual(self.run_owner([{"op": "recover"}]).returncode, 0)
        self.assertTrue(marker.is_file())
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs, "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(marker.is_file())

    def test_retry_recovers_temporary_before_identity_record(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        destination = Path(self.temp.name) / "temporary-only"
        temporary = destination.parent / ".temporary-only.cache-1-token"
        temporary.mkdir()
        marker = temporary.with_name(temporary.name + ".marker")
        marker.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "kind": "materialize", "root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve())}))
        (self.root / ".materialize-runs.json").write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": [{"root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve()), "temporary": str(temporary.resolve()), "sidecar": str(marker.resolve())}]}))
        self.assertEqual(self.run_owner([{"op": "recover"}]).returncode, 0)
        self.assertTrue(temporary.is_dir())
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs, "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(temporary.is_dir())
        self.assertTrue(marker.is_file())

    def test_marker_survives_directory_cleanup_failure(self) -> None:
        self.assertEqual(self.run_owner([self.publish_operation()]).returncode, 0)
        destination = Path(self.temp.name) / "cleanup-failure"
        temporary = destination.parent / ".cleanup-failure.cache-1-token"
        temporary.mkdir()
        marker = temporary.with_name(temporary.name + ".marker")
        marker.write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "kind": "materialize", "root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve())}))
        info = temporary.stat()
        (self.root / ".materialize-runs.json").write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "runs": [{"root": str(self.root.resolve()), "key": self.key, "destination": str(destination.resolve()), "temporary": str(temporary.resolve()), "sidecar": str(marker.resolve()), "temporaryIdentity": {"dev": info.st_dev, "ino": info.st_ino, "mode": info.st_mode & 0o7777}}]}))
        with patch("cache_materialize.shutil.rmtree", side_effect=OSError("injected cleanup failure")):
            with self.assertRaises(OSError):
                cache_materialize.remove_materialize_temps(self.root, self.key, destination)
        self.assertTrue(marker.is_file())
        self.assertTrue(temporary.is_dir())
        self.assertEqual(cache_materialize.remove_materialize_temps(self.root, self.key, destination), 2)
        self.assertFalse(marker.exists())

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
