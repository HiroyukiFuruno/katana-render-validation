from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cache_entry import atomic_json_write
from cache_registry import update_materialize_registry
from cache_types import REGISTRY_TEMP
from cache_types import CacheInputError


class RegistryTemporarySafetyTests(unittest.TestCase):
    def test_hardlinked_pending_file_is_rejected_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external-sentinel"
            external.write_text("EXTERNAL-SENTINEL\n", encoding="utf-8")
            pending = root / REGISTRY_TEMP
            os.link(external, pending)

            with self.assertRaises(CacheInputError):
                update_materialize_registry(
                    root,
                    "a" * 64,
                    root / "destination",
                    remove=False,
                )

            self.assertEqual(external.read_text(encoding="utf-8"), "EXTERNAL-SENTINEL\n")
            self.assertTrue(pending.is_file())
            self.assertEqual(pending.stat().st_ino, external.stat().st_ino)

    def test_replaced_pending_symlink_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external-sentinel"
            external.write_text("EXTERNAL-SENTINEL\n", encoding="utf-8")
            pending = root / REGISTRY_TEMP
            original_fsync = os.fsync

            def replace_pending(descriptor: int) -> None:
                original_fsync(descriptor)
                pending.unlink()
                pending.symlink_to(external)

            with patch("cache_registry.os.fsync", side_effect=replace_pending):
                with self.assertRaisesRegex(CacheInputError, "identity changed"):
                    update_materialize_registry(root, "a" * 64, root / "destination", remove=False)
            self.assertTrue(pending.is_symlink())
            self.assertEqual(external.read_text(encoding="utf-8"), "EXTERNAL-SENTINEL\n")

    def test_replaced_json_temporary_symlink_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external-sentinel"
            external.write_text("EXTERNAL-SENTINEL\n", encoding="utf-8")
            original_fsync = os.fsync
            swapped: list[Path] = []

            def replace_pending(descriptor: int) -> None:
                original_fsync(descriptor)
                pending = next(root.glob(".registry.json.pending-*"))
                pending.unlink()
                pending.symlink_to(external)
                swapped.append(pending)

            with patch("cache_entry.os.fsync", side_effect=replace_pending):
                with self.assertRaisesRegex(CacheInputError, "identity changed"):
                    atomic_json_write(root / "registry.json", {"value": 1})
            self.assertTrue(swapped[0].is_symlink())
            self.assertEqual(external.read_text(encoding="utf-8"), "EXTERNAL-SENTINEL\n")


if __name__ == "__main__":
    unittest.main()
