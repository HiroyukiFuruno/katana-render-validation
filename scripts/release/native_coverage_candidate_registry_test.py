from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_coverage_candidate_registry import _append_candidate, _index_record


class CandidateRegistryIndexTest(unittest.TestCase):
    def _package(self) -> dict[str, object]:
        return {
            "name": "katana-svg-engine",
            "version": "0.4.26",
            "dependencies": [
                {
                    "name": "svgtypes",
                    "req": "=0.16.2",
                    "source": CRATES_IO_SOURCE,
                    "kind": None,
                    "rename": None,
                    "optional": False,
                    "uses_default_features": True,
                    "features": ["serde"],
                    "target": None,
                },
                {
                    "name": "svgtypes",
                    "req": "^1.2",
                    "source": None,
                    "kind": "dev",
                    "rename": "svg_alias",
                    "optional": True,
                    "uses_default_features": False,
                    "features": ["extra"],
                    "target": "cfg(unix)",
                },
            ],
            "features": {"test-support": ["dep:svgtypes"], "full": []},
            "links": "svg-engine",
            "rust_version": "1.96.0",
        }

    def test_converts_registry_metadata_without_losing_dependency_contract(self) -> None:
        package = self._package()
        record = _index_record(package, "a" * 64)
        self.assertEqual(record, {
            "name": "katana-svg-engine",
            "vers": "0.4.26",
            "cksum": "a" * 64,
            "deps": [
                {
                    "name": "svgtypes",
                    "req": "=0.16.2",
                    "features": ["serde"],
                    "optional": False,
                    "default_features": True,
                    "target": None,
                    "kind": "normal",
                    "package": None,
                    "registry": None,
                },
                {
                    "name": "svg_alias",
                    "req": "^1.2",
                    "features": ["extra"],
                    "optional": True,
                    "default_features": False,
                    "target": "cfg(unix)",
                    "kind": "dev",
                    "package": "svgtypes",
                    "registry": None,
                },
            ],
            "features": {"test-support": ["dep:svgtypes"], "full": []},
            "links": "svg-engine",
            "rust_version": "1.96.0",
            "yanked": False,
        })

    def test_accepts_nullable_source_only_for_an_ordinary_registry_dependency(self) -> None:
        package = self._package()
        package["dependencies"] = [{
            "name": "serde",
            "req": "^1",
            "source": None,
            "kind": None,
            "rename": None,
            "optional": False,
            "uses_default_features": True,
            "features": [],
            "target": None,
        }]
        self.assertEqual(_index_record(package, "b" * 64)["deps"][0]["name"], "serde")

    def test_rejects_unsupported_package_name_and_dependency_origins(self) -> None:
        package = self._package()
        package["name"] = "untrusted-crate"
        with self.assertRaisesRegex(ValueError, "candidate"):
            _index_record(package, "c" * 64)

        for field, value in (("source", "git+https://example.invalid/repo"),
                             ("path", "../svgtypes"),
                             ("registry", "https://example.invalid/index")):
            package = self._package()
            dependency = dict(package["dependencies"][0])
            dependency[field] = value
            package["dependencies"] = [dependency]
            with self.assertRaisesRegex(ValueError, "dependency"):
                _index_record(package, "d" * 64)

    def test_rejects_malformed_metadata_types(self) -> None:
        for key, value in (("name", 1), ("version", None), ("dependencies", {}),
                           ("features", []), ("links", 3), ("rust_version", [])):
            package = self._package()
            package[key] = value
            with self.assertRaises(ValueError):
                _index_record(package, "e" * 64)

    def test_keeps_existing_index_versions_and_resumes_a_pre_index_interruption(self) -> None:
        with tempfile.TemporaryDirectory(prefix="coverage-local-registry-") as tmp:
            root = Path(tmp).resolve()
            registry = root / "registry"
            index = registry / "index/ka/ta/katana-svg-engine"
            index.parent.mkdir(parents=True)
            older = b'{"name":"katana-svg-engine","vers":"0.4.25"}\n'
            index.write_bytes(older)
            archive = root / "katana-svg-engine-0.4.26.crate"
            archive.write_bytes(b"fixture candidate archive")
            checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
            record = _index_record(self._package(), checksum)
            interrupted = registry / archive.name
            interrupted.write_bytes(archive.read_bytes())
            inode = interrupted.stat().st_ino

            installed, entry_digest = _append_candidate(registry, archive, record)
            appended = installed.read_bytes()
            self.assertEqual(installed, index)
            self.assertTrue(appended.startswith(older))
            self.assertEqual(hashlib.sha256(appended[len(older):]).hexdigest(), entry_digest)
            self.assertEqual(interrupted.stat().st_ino, inode)
            with self.assertRaisesRegex(ValueError, "already exists"):
                _append_candidate(registry, archive, record)
            self.assertEqual(index.read_bytes(), appended)
            self.assertEqual(interrupted.stat().st_ino, inode)


if __name__ == "__main__":
    unittest.main()
