from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from native_coverage_cargo_artifact import (
    CargoCoverageArtifactError,
    read_library_compilation,
    require_same_library_compilation,
)
from native_coverage_dependency_llvm import _bound_file
from native_coverage_dependency_source import CRATES_IO_SOURCE


class CargoCoverageArtifactTest(unittest.TestCase):
    target = "aarch64-apple-darwin"
    package = "katana-svg-engine"
    version = "0.4.26"

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.manifest = self.root / "Cargo.toml"
        self.manifest.write_text("[package]\n")
        archive = self.root / self.target / "krr-coverage/deps/engine.rlib"
        archive.parent.mkdir(parents=True)
        archive.touch()
        library = {"name": "katana_svg_engine", "kind": ["lib"],
                   "src_path": str(self.root / "src/lib.rs")}
        self.package_row = {"name": self.package, "version": self.version, "id": "fixture registry id",
                            "source": CRATES_IO_SOURCE, "manifest_path": str(self.manifest), "targets": [library]}
        self.artifact = {"reason": "compiler-artifact", "package_id": self.package_row["id"],
                         "target": library, "manifest_path": str(self.manifest), "executable": None,
                         "profile": {"opt_level": "0", "debuginfo": 0, "debug_assertions": True,
                                     "overflow_checks": True, "test": False},
                         "features": ["test-support", "default"], "filenames": [str(archive)]}
        self.terminal = {"reason": "build-finished", "success": True}

    def binding(self, name: str, content: bytes):
        path = self.root / name
        path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        return _bound_file(f"{path}={digest}", "fixture")

    def read(self, rows: list[dict] | None = None, registry: bool = True):
        metadata = self.binding("metadata.json", json.dumps({"packages": [self.package_row]}).encode())
        records = rows if rows is not None else [self.artifact, self.terminal]
        events = self.binding("build.jsonl", "\n".join(json.dumps(row) for row in records).encode())
        return read_library_compilation(
            metadata=metadata, events=events, manifest=self.manifest, package=self.package,
            version=self.version, target=self.target, output_root=self.root, registry_dependency=registry,
        )

    def test_uses_the_real_library_artifact_instead_of_the_declarations_or_test_artifact(self) -> None:
        test_artifact = {**self.artifact, "features": ["different-test-features"],
                         "profile": {**self.artifact["profile"], "test": True}}
        result = self.read([test_artifact, self.artifact, self.terminal])
        self.assertEqual(result.features, ("default", "test-support"))
        self.assertEqual(result.debuginfo, 0)
        with self.assertRaisesRegex(CargoCoverageArtifactError, "effective features differ"):
            require_same_library_compilation(result, replace(result, features=("default",)))
        with self.assertRaisesRegex(CargoCoverageArtifactError, "profile"):
            require_same_library_compilation(result, replace(result, debuginfo=2))

    def test_rejects_duplicate_library_or_incomplete_build(self) -> None:
        with self.assertRaisesRegex(CargoCoverageArtifactError, "artifact is ambiguous"):
            self.read([self.artifact, self.artifact, self.terminal])
        with self.assertRaisesRegex(CargoCoverageArtifactError, "terminal build event is absent"):
            self.read([self.artifact])
        with self.assertRaisesRegex(CargoCoverageArtifactError, "continues after"):
            self.read([self.artifact, self.terminal, self.artifact])

    def test_rejects_a_different_registry_or_target_profile_path(self) -> None:
        with self.assertRaisesRegex(CargoCoverageArtifactError, "package origin differs"):
            self.read(registry=False)
        self.artifact["filenames"] = [str(self.root / "debug/deps/engine.rlib")]
        with self.assertRaisesRegex(CargoCoverageArtifactError, "fixed target/profile"):
            self.read()


if __name__ == "__main__":
    unittest.main()
