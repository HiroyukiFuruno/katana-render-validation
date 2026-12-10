from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_nextest_dependency_pair_gate import _cache_archive, _receipt_binding, _registry_source
from native_nextest_dependency_collect import _binding


PACKAGE = "katana-svg-engine"
VERSION = "0.4.26"


class DependencyGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="krr-dependency-gate-")
        self.root = Path(self.temporary.name).resolve()
        self.html_repo = self.root / "html"
        self.html_repo.mkdir()
        (self.html_repo / "Cargo.toml").write_text("[package]\nname = 'html'\nversion = '0.1.0'\n", encoding="utf8")
        self.registry_source = self.root / "registry" / f"{PACKAGE}-{VERSION}"
        self.registry_source.mkdir(parents=True)
        (self.registry_source / "Cargo.toml").write_text(
            f"[package]\nname = '{PACKAGE}'\nversion = '{VERSION}'\n",
            encoding="utf8",
        )
        self.metadata = self.root / "metadata.json"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _write_metadata(self, packages: list[dict[str, object]]) -> None:
        self.metadata.write_text(json.dumps({
            "workspace_root": str(self.html_repo),
            "packages": packages,
        }), encoding="utf8")

    def _package(self) -> dict[str, object]:
        return {
            "name": PACKAGE,
            "version": VERSION,
            "source": CRATES_IO_SOURCE,
            "manifest_path": str(self.registry_source / "Cargo.toml"),
        }

    def test_registry_source_and_cache_archive_bind_the_same_physical_package(self) -> None:
        self._write_metadata([self._package()])
        source = _registry_source(self.metadata, self.html_repo, VERSION)
        self.assertEqual(source, self.registry_source)

        cargo_home = self.root / "cargo-home"
        source_parent = cargo_home / "registry" / "src" / "index.crates.io-physical" / f"{PACKAGE}-{VERSION}"
        source_parent.mkdir(parents=True)
        (source_parent / "Cargo.toml").write_text((self.registry_source / "Cargo.toml").read_text(), encoding="utf8")
        archive = cargo_home / "registry" / "cache" / "index.crates.io-physical" / f"{PACKAGE}-{VERSION}.crate"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"fixture archive")
        self.assertEqual(_cache_archive(source_parent, cargo_home), archive)

    def test_registry_source_rejects_workspace_or_package_substitution(self) -> None:
        package = self._package()
        self._write_metadata([package])
        with self.assertRaisesRegex(ValueError, "workspace"):
            _registry_source(self.metadata, self.root / "other", VERSION)
        package["source"] = "git+https://example.invalid/katana-svg-engine"
        self._write_metadata([package])
        with self.assertRaisesRegex(ValueError, "source"):
            _registry_source(self.metadata, self.html_repo, VERSION)
        package["source"] = CRATES_IO_SOURCE
        package["version"] = "0.0.1"
        self._write_metadata([package])
        with self.assertRaisesRegex(ValueError, "version"):
            _registry_source(self.metadata, self.html_repo, VERSION)

    def test_registry_source_rejects_duplicate_package_and_noncanonical_manifest(self) -> None:
        self._write_metadata([self._package(), self._package()])
        with self.assertRaisesRegex(ValueError, "single"):
            _registry_source(self.metadata, self.html_repo, VERSION)
        self._write_metadata([self._package()])
        manifest = self.registry_source / "Cargo.toml"
        link = self.registry_source / "Cargo.link"
        link.symlink_to(manifest)
        package = self._package()
        package["manifest_path"] = str(link)
        self._write_metadata([package])
        with self.assertRaisesRegex(ValueError, "canonical"):
            _registry_source(self.metadata, self.html_repo, VERSION)

    def test_cache_archive_rejects_unrelated_or_missing_cache(self) -> None:
        cargo_home = self.root / "cargo-home"
        source = cargo_home / "registry" / "src" / "index.crates.io-physical" / f"{PACKAGE}-{VERSION}"
        source.mkdir(parents=True)
        (source / "Cargo.toml").write_text("[package]\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "cache"):
            _cache_archive(source, cargo_home)
        archive = cargo_home / "registry" / "cache" / "index.crates.io-physical" / f"{PACKAGE}-{VERSION}.crate"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"fixture archive")
        with self.assertRaisesRegex(ValueError, "canonical"):
            _cache_archive(source / ".." / source.name, cargo_home)

    def test_collection_binding_rejects_a_same_bytes_replacement_and_wrong_parent(self) -> None:
        source = self.root / "record"
        source.write_bytes(b"collector output")
        original = _binding(source, "fixture")
        record = {"path": str(source), "digest": original.digest, "stamp": list(original.stamp)}
        self.assertEqual(_receipt_binding(record, self.root, "fixture"), original)
        with self.assertRaisesRegex(ValueError, "outside"):
            _receipt_binding(record, self.html_repo, "fixture")

        replacement = self.root / "replacement"
        replacement.write_bytes(source.read_bytes())
        replacement.replace(source)
        with self.assertRaisesRegex(ValueError, "identity changed"):
            _receipt_binding(record, self.root, "fixture")


if __name__ == "__main__":
    unittest.main()
