from __future__ import annotations

import json
import os
from unittest.mock import patch

import publish as publish_crates
from coverage_binding import CoverageBinding
from publication_test_support import PublicationTestSupport


class PublicationCommandTest(PublicationTestSupport):
    def test_mismatched_candidate_archive_stops_before_cargo_publish(self) -> None:
        self.write_metadata()
        metadata_path = self.root / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        target = self.root / "target"
        (target / "package").mkdir(parents=True)
        (target / "package/drawio-assets-0.1.0.crate").write_bytes(b"unverified package")
        metadata["target_directory"] = str(target)
        metadata_path.write_text(json.dumps(metadata))
        binding = CoverageBinding("drawio-assets", "a" * 64, ())
        with (patch.dict(os.environ, self.env),
              patch.object(publish_crates, "bind_candidate_coverage", return_value=binding),
              patch.object(publish_crates, "publish") as publish):
            exit_code = publish_crates.main(["publish", "--owners", str(self.owner)])
        self.assertEqual(exit_code, 1)
        publish.assert_not_called()

    def test_check_packages_without_registry_token(self) -> None:
        self.write_metadata()
        result = self.invoke("check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"command":"check"', result.stdout)
        self.assertIn("package --locked --registry crates-io -p drawio-assets", self.log.read_text())

    def test_publish_preserves_owner_order_and_skips_existing(self) -> None:
        self.write_metadata()
        self.published.write_text("drawio-assets\n", encoding="utf-8")
        result = self.invoke("publish", token="opaque-test-token")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("publish", self.log.read_text())

    def test_root_and_assets_manifests_publish_in_declared_order(self) -> None:
        root_manifest = self.workspace / "Cargo.toml"
        assets_manifest = self.workspace / "assets-crate" / "Cargo.toml"
        assets_manifest.parent.mkdir()
        root_manifest.write_text("[package]\n", encoding="utf-8")
        assets_manifest.write_text("[package]\n", encoding="utf-8")
        packages = [
            {
                "id": "path+file:///fixture#katana-render-drawio-assets@0.1.0",
                "name": "katana-render-drawio-assets",
                "version": "0.1.0",
                "manifest_path": str(assets_manifest),
                "dependencies": [],
            },
            {
                "id": "path+file:///fixture#katana-render-drawio@0.1.0",
                "name": "katana-render-drawio",
                "version": "0.1.0",
                "manifest_path": str(root_manifest),
                "dependencies": [],
            },
        ]
        (self.root / "metadata.json").write_text(json.dumps({
            "workspace_root": str(self.workspace),
            "workspace_members": [package["id"] for package in packages],
            "packages": packages,
        }), encoding="utf-8")
        self.owner.write_text(json.dumps({
            "yukiyukiyukihiro/katana-render-drawio": {
                "packages": ["katana-render-drawio-assets", "katana-render-drawio"],
                "manifests": ["assets-crate/Cargo.toml", "Cargo.toml"],
                "checks": ["required-ci"],
            }
        }), encoding="utf-8")
        result = self.invoke("publish", token="opaque-test-token")
        self.assertEqual(result.returncode, 0, result.stderr)
        published = self.published.read_text(encoding="utf-8").splitlines()
        self.assertEqual(published, ["katana-render-drawio-assets", "katana-render-drawio"])

    def test_package_selects_only_registered_manifest(self) -> None:
        self.write_metadata()
        result = self.invoke("check", package="drawio-assets")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text(encoding="utf-8").count("package --locked --registry crates-io -p drawio-assets"), 1)

    def test_package_rejects_unregistered_name(self) -> None:
        self.write_metadata()
        result = self.invoke("check", package="foreign-crate")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not registered", result.stderr)

    def test_publish_requires_token_without_printing_value(self) -> None:
        self.write_metadata()
        result = self.invoke("publish")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CARGO_REGISTRY_TOKEN is required", result.stderr)
        self.assertNotIn("opaque", result.stderr)

    def test_external_path_dependency_is_rejected_before_package(self) -> None:
        self.write_metadata(path_dependency=True)
        result = self.invoke("check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("external git/path dependency", result.stderr)
        self.assertNotIn("package", self.log.read_text() if self.log.exists() else "")
