from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_nextest_coverage_commands import paired_metadata_arguments, paired_nextest_arguments
from native_nextest_dependency_collect import DependencyCollectionError, _remap_flags, _verify_cargo_source


class DependencyCollectorTest(unittest.TestCase):
    def test_remap_preserves_cargos_encoded_flag_precedence(self) -> None:
        source = Path("/tmp/physical fixture")
        mapping = "--remap-path-prefix=/tmp/physical fixture=/krr/coverage/katana-svg-engine"
        raw = _remap_flags({"RUSTFLAGS": "-D warnings"}, source)
        self.assertEqual(raw, {"CARGO_ENCODED_RUSTFLAGS": f"-D\x1fwarnings\x1f{mapping}"})
        encoded = _remap_flags({"RUSTFLAGS": "-D warnings", "CARGO_ENCODED_RUSTFLAGS": "-C\x1fopt-level=0"}, source)
        self.assertEqual(encoded, {"CARGO_ENCODED_RUSTFLAGS": f"-C\x1fopt-level=0\x1f{mapping}"})
        with self.assertRaisesRegex(DependencyCollectionError, "conflict"):
            _remap_flags({"RUSTFLAGS": "--remap-path-prefix=/tmp/physical=/elsewhere"}, source)

    def test_verifies_the_registry_package_before_running_the_heavy_collection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "registry"
            metadata = root / "metadata.json"
            package = {"name": "katana-svg-engine", "source": CRATES_IO_SOURCE,
                       "manifest_path": str(source / "Cargo.toml")}
            record = {"workspace_root": str(root), "packages": [package]}
            metadata.write_text(json.dumps(record))
            _verify_cargo_source(metadata, root, "html", source)
            with self.assertRaisesRegex(DependencyCollectionError, "different SVG source"):
                _verify_cargo_source(metadata, root, "html", root / "unrelated")
            package["source"] = "git+https://example.invalid/svg-engine"
            metadata.write_text(json.dumps(record))
            with self.assertRaisesRegex(DependencyCollectionError, "different SVG source"):
                _verify_cargo_source(metadata, root, "html", source)

    def test_metadata_and_nextest_share_all_features_resolution(self) -> None:
        cargo = ["cargo"]
        metadata = paired_metadata_arguments(cargo, "x86_64-unknown-linux-gnu")
        nextest = paired_nextest_arguments(Path("/repo"), "html", "1")
        self.assertIn("--all-features", metadata)
        self.assertIn("--all-features", nextest)
        self.assertEqual(metadata[:4], ["cargo", "metadata", "--format-version", "1"])
        with self.assertRaisesRegex(ValueError, "requires Cargo"):
            paired_metadata_arguments(cargo, "")


if __name__ == "__main__":
    unittest.main()
