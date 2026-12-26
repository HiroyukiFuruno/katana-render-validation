from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
import json
import os
from unittest.mock import patch

import publish as publish_crates
import publication_registry
from publication_contract import PublicationError, load_owner
from publication_test_support import PublicationTestSupport


class PublicationRegistryTest(PublicationTestSupport):
    def test_real_cargo_locked_metadata_exposes_resolved_deps(self) -> None:
        fixture = self.root / "cargo-fixture"
        engine = fixture / "svg"
        engine.mkdir(parents=True)
        (fixture / "Cargo.toml").write_text(
            '[package]\nname = "consumer"\nversion = "0.1.0"\nedition = "2021"\n\n'
            '[dependencies]\nsvg_alias = { package = "katana-svg-engine", path = "svg", version = "~0.4.26" }\n',
            encoding="utf-8",
        )
        (engine / "Cargo.toml").write_text(
            '[package]\nname = "katana-svg-engine"\nversion = "0.4.26"\nedition = "2021"\n',
            encoding="utf-8",
        )
        (fixture / "src").mkdir()
        (fixture / "src/lib.rs").write_text("pub fn fixture() {}\n", encoding="utf-8")
        (engine / "src").mkdir()
        (engine / "src/lib.rs").write_text("pub fn fixture() {}\n", encoding="utf-8")
        first = subprocess.run(
            ["cargo", "metadata", "--format-version", "1"], cwd=fixture,
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        locked = subprocess.run(
            ["cargo", "metadata", "--locked", "--all-features", "--format-version", "1"],
            cwd=fixture, check=False, capture_output=True, text=True,
        )
        self.assertEqual(locked.returncode, 0, locked.stderr)
        graph = json.loads(locked.stdout)["resolve"]
        consumer = next(node for node in graph["nodes"] if node["id"].endswith("#consumer@0.1.0"))
        self.assertTrue(consumer["dependencies"])
        self.assertTrue(consumer["deps"])
        self.assertEqual(consumer["deps"][0]["name"], "svg_alias")
        self.assertIn("kind", consumer["deps"][0]["dep_kinds"][0])

    def test_owner_workspace_refuses_to_publish_after_mismatched_existing_predecessor(self) -> None:
        self.write_renderer_workspace()
        package = self.workspace / "target" / "package"
        package.mkdir(parents=True)
        (package / "katana-svg-engine-0.4.26.crate").write_bytes(b"workspace SVG")
        (package / "katana-diagram-bridge-0.1.0.crate").write_bytes(b"workspace Bridge")
        row = {"name": "katana-svg-engine", "vers": "0.4.26", "yanked": False, "cksum": "0" * 64}
        packages = [{"name": "katana-svg-engine", "version": "0.4.26"},
                    {"name": "katana-diagram-bridge", "version": "0.1.0"}]
        with (patch.dict(os.environ, {"CARGO_REGISTRY_TOKEN": "opaque-test-token"}),
              patch.object(publication_registry, "urlopen", side_effect=lambda *_args, **_kwargs: BytesIO(json.dumps(row).encode())),
              patch.object(publish_crates, "_run_cargo") as cargo):
            with self.assertRaisesRegex(PublicationError, "published bytes differ"):
                publish_crates.publish(self.workspace, packages, checked_target=package.parent)
        cargo.assert_not_called()

    def test_unregistered_bridge_repository_cannot_publish_separately(self) -> None:
        with self.assertRaisesRegex(PublicationError, "repository is not registered"):
            load_owner(
                Path(__file__).with_name("release-owners.json"),
                "yukiyukiyukihiro/katana-diagram-bridge",
            )

    def test_published_version_must_match_packaged_bytes(self) -> None:
        target = self.root / "target"
        package = target / "package"
        package.mkdir(parents=True)
        (package / "drawio-assets-0.1.0.crate").write_bytes(b"verified package bytes")
        row = {"name": "drawio-assets", "vers": "0.1.0", "yanked": False, "cksum": "0" * 64}
        with patch.object(publication_registry, "urlopen", return_value=BytesIO(json.dumps(row).encode())):
            with self.assertRaisesRegex(PublicationError, "published bytes differ"):
                publication_registry.verify_registry_archive(target, "drawio-assets", "0.1.0")

    def test_actual_download_must_match_the_paired_package_checksum(self) -> None:
        package = b"checked coverage package"
        digest = hashlib.sha256(package).hexdigest()
        row = {"name": "katana-svg-engine", "vers": "0.4.26", "yanked": False, "cksum": digest}
        with patch.object(publication_registry, "urlopen", side_effect=[
            BytesIO(json.dumps(row).encode()), BytesIO(b"unexpected package bytes"),
        ]):
            with self.assertRaisesRegex(PublicationError, "downloaded bytes differ"):
                publication_registry._verify_registry_checksum("katana-svg-engine", "0.4.26", digest, download=True)

    def test_missing_sparse_index_version_is_not_published_even_if_cargo_info_succeeds(self) -> None:
        with (patch.object(publish_crates, "_run_cargo") as cargo,
              patch.object(publication_registry, "urlopen", return_value=BytesIO(
                  json.dumps({"name": "drawio-assets", "vers": "0.1.1", "yanked": False,
                              "cksum": "0" * 64}).encode()))):
            cargo.return_value.returncode = 0
            self.assertFalse(publication_registry._published("drawio-assets", "0.1.0"))
            cargo.assert_not_called()

    def test_sparse_index_404_is_not_published_but_transient_failure_is_fatal(self) -> None:
        from urllib.error import HTTPError

        missing = HTTPError("https://index.crates.io/dr/aw/drawio-assets", 404, "missing", {}, BytesIO())
        with patch.object(publication_registry, "urlopen", side_effect=missing):
            self.assertFalse(publication_registry._published("drawio-assets", "0.1.0"))
        transient = HTTPError("https://index.crates.io/dr/aw/drawio-assets", 503, "busy", {}, BytesIO())
        with patch.object(publication_registry, "urlopen", side_effect=transient):
            with self.assertRaisesRegex(PublicationError, "could not be verified"):
                publication_registry._published("drawio-assets", "0.1.0")

    def test_yanked_sparse_index_version_cannot_be_republished(self) -> None:
        row = {"name": "drawio-assets", "vers": "0.1.0", "yanked": True, "cksum": "0" * 64}
        with patch.object(publication_registry, "urlopen", return_value=BytesIO(json.dumps(row).encode())):
            with self.assertRaisesRegex(PublicationError, "yanked"):
                publication_registry._published("drawio-assets", "0.1.0")

    def test_malformed_sparse_index_is_fail_safe(self) -> None:
        with patch.object(publication_registry, "urlopen", return_value=BytesIO(b"not-json\n")):
            with self.assertRaisesRegex(PublicationError, "could not be verified"):
                publication_registry._published("drawio-assets", "0.1.0")
