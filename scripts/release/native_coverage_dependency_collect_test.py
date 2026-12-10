from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_nextest_coverage_commands import (
    paired_metadata_arguments, paired_nextest_arguments, shared_nextest_arguments,
)
from native_nextest_dependency_collect import (
    DependencyCollectionError, _reject_shared_target_overrides, _remap_flags,
    _shared_compiler_configs, _verify_cargo_source, _verify_shared_workspace_metadata,
)


class DependencyCollectorTest(unittest.TestCase):
    def test_shared_collector_uses_cargos_effective_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            workspace = root / "workspace"
            workspace.mkdir()
            cargo_home = root / "cargo-home"
            cargo_home.mkdir()
            config = cargo_home / "config.toml"
            config.write_text('[source.crates-io]\nreplace-with = "fixture"\n', encoding="utf-8")
            environment = {"CARGO_HOME": str(cargo_home)}
            before = _shared_compiler_configs(workspace, environment)
            self.assertEqual([binding.path for binding in before], [config])
            config.write_text('[source.crates-io]\nreplace-with = "different-fixture"\n', encoding="utf-8")
            self.assertNotEqual(_shared_compiler_configs(workspace, environment), before)
            config.write_text('[build]\nrustc = "alternate-rustc"\n', encoding="utf-8")
            with self.assertRaisesRegex(DependencyCollectionError, "configured Cargo compiler"):
                _shared_compiler_configs(workspace, environment)

    @patch("native_nextest_dependency_collect.shutil.which", return_value="/tool/bin/cargo")
    def test_shared_collector_cannot_add_cargo_configuration_arguments(self, _which: object) -> None:
        _reject_shared_target_overrides({}, ["cargo"])
        _reject_shared_target_overrides({}, ["/tool/bin/cargo"])
        with self.assertRaisesRegex(DependencyCollectionError, "default Cargo command"):
            _reject_shared_target_overrides({}, ["cargo", "--config", "build.rustc='alternate-rustc'"])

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

    def test_shared_nextest_uses_two_member_workspace_without_dependency_coverage(self) -> None:
        arguments = shared_nextest_arguments(Path("/repo"), "1")
        self.assertIn("--workspace", arguments)
        self.assertIn("--all-targets", arguments)
        self.assertIn("--all-features", arguments)
        self.assertIn("--locked", arguments)
        self.assertIn("--cargo-message-format", arguments)
        self.assertIn("json", arguments)
        self.assertNotIn("--dep-coverage", arguments)

    def test_shared_metadata_requires_exact_svg_and_html_members(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = root / "svg"
            metadata = root / "metadata.json"
            expected = [
                {"id": "path+svg", "name": "katana-svg-engine", "manifest_path": str(svg / "Cargo.toml")},
                {"id": "path+html", "name": "katana-render-html", "manifest_path": str(root / "html/Cargo.toml")},
            ]
            metadata.write_text(json.dumps({
                "workspace_root": str(root), "workspace_members": ["path+svg", "path+html"],
                "packages": expected,
            }))
            _verify_shared_workspace_metadata(metadata, root, svg)
            expected[1]["manifest_path"] = str(root / "wrong/Cargo.toml")
            metadata.write_text(json.dumps({
                "workspace_root": str(root), "workspace_members": ["path+svg", "path+html"],
                "packages": expected,
            }))
            with self.assertRaisesRegex(DependencyCollectionError, "do not match the admitted owner set"):
                _verify_shared_workspace_metadata(metadata, root, svg)

    def test_shared_metadata_accepts_the_optional_local_bridge_member(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = root / "svg"
            bridge = root / "bridge"
            metadata = root / "metadata.json"
            expected = [
                {"id": "path+svg", "name": "katana-svg-engine", "manifest_path": str(svg / "Cargo.toml")},
                {"id": "path+html", "name": "katana-render-html", "manifest_path": str(root / "html/Cargo.toml")},
                {"id": "path+bridge", "name": "katana-diagram-bridge", "manifest_path": str(bridge / "Cargo.toml")},
            ]
            metadata.write_text(json.dumps({
                "workspace_root": str(root), "workspace_members": [row["id"] for row in expected],
                "packages": expected,
            }))
            _verify_shared_workspace_metadata(metadata, root, svg, include_bridge=True)


if __name__ == "__main__":
    unittest.main()
