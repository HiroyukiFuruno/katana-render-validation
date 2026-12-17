from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from reference_cache import COMPLETE, input_key
from reference_cache_test_support import ReferenceCacheTestCase


class ReferenceCacheOwnerTests(ReferenceCacheTestCase):
    @unittest.skipIf(os.name == "nt", "symlink fixture requires POSIX semantics")
    def test_existing_unowned_root_and_dangling_marker_are_preserved(self) -> None:
        self.root.mkdir()
        unowned = self.root / "unowned.bin"
        unowned.write_bytes(b"keep")
        result = self.run_owner([{"op": "key", "inputs": self.inputs}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(unowned.exists())
        self.temp.cleanup()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "cache"
        self.root.mkdir()
        self.root.joinpath(".reference-cache-owner.json").symlink_to("missing-owner-marker")
        result = self.run_owner([{"op": "key", "inputs": self.inputs}])
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.root.joinpath(".reference-cache-owner.json").is_symlink())

    def test_interrupted_owner_marker_initialization_is_resumed(self) -> None:
        self.root.mkdir()
        self.root.joinpath(".reference-cache-owner.json.pending").write_text(
            json.dumps({"schema": "katana-reference-cache-entry-v1", "root": str(self.root.resolve())})
        )
        result = self.run_owner([{"op": "key", "inputs": self.inputs}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.root.joinpath(".reference-cache-owner.json").is_file())
        self.assertFalse(self.root.joinpath(".reference-cache-owner.json.pending").exists())

    def test_empty_or_partial_owner_pending_is_recreated_only_in_empty_root(self) -> None:
        for content in ("", '{"schema":'):
            with self.subTest(content=content):
                self.root.mkdir()
                self.root.joinpath(".reference-cache-owner.json.pending").write_text(content)
                result = self.run_owner([{"op": "key", "inputs": self.inputs}])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(self.root.joinpath(".reference-cache-owner.json").is_file())
                self.temp.cleanup()
                self.temp = tempfile.TemporaryDirectory()
                self.root = Path(self.temp.name) / "cache"

    def test_key_operation_and_implicit_key_use_same_canonical_contract(self) -> None:
        result = self.run_owner([{"op": "key", "inputs": self.inputs}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["results"], [self.key])
        operation = self.publish_operation()
        operation.pop("key")
        result = self.run_owner([operation])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_publish_materialize_and_hashes_are_streamed(self) -> None:
        result = self.run_owner([self.publish_operation()])
        self.assertEqual(result.returncode, 0, result.stderr)
        destination = Path(self.temp.name) / "materialized"
        result = self.run_owner([{"op": "materialize", "key": self.key, "inputs": self.inputs,
                                 "expectedFiles": ["a.png"], "destination": str(destination)}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(destination.joinpath("a.png").read_bytes(), self.source.read_bytes())
        self.assertTrue(self.root.joinpath(self.key, COMPLETE).is_file())

    def test_retain_slot_keeps_current_and_protected_old_generation(self) -> None:
        first_inputs = {**self.inputs, "slot": {"renderer": "drawio", "fixture": "basic", "environment": "mac-arm64"}}
        second_inputs = {**first_inputs, "fixtureSha256": "e" * 64}
        first_key, second_key = input_key(first_inputs), input_key(second_inputs)
        first = {"op": "publish", "key": first_key, "inputs": first_inputs, "protectedKeys": [], "files": [{"name": "a.png", "source": str(self.source)}]}
        second = {"op": "publish", "key": second_key, "inputs": second_inputs, "protectedKeys": [first_key], "files": [{"name": "a.png", "source": str(self.source)}]}
        self.assertEqual(self.run_owner([first, second]).returncode, 0)
        result = self.run_owner([{"op": "retain", "slot": first_inputs["slot"], "currentKey": second_key, "protectedKeys": [first_key]}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.root.joinpath(first_key).is_dir())
        result = self.run_owner([{"op": "retain", "slot": first_inputs["slot"], "currentKey": second_key}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.root.joinpath(first_key).exists())
