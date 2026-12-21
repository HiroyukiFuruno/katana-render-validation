from __future__ import annotations

import json

from publication_test_support import PublicationTestSupport


class PublicationWorkspaceTest(PublicationTestSupport):
    def _workspace(self, manifest_version: str = "0.4.26", metadata_requirement: str = "^0.4.26") -> None:
        self.write_renderer_workspace()
        manifest = self.workspace / "crates/katana-diagram-bridge/Cargo.toml"
        manifest.write_text(
            f'[dependencies]\nkatana-svg-engine = {{ path = "../..", version = "{manifest_version}" }}\n',
            encoding="utf-8",
        )
        metadata = json.loads((self.root / "metadata.json").read_text())
        metadata["packages"][1]["dependencies"][0]["req"] = metadata_requirement
        (self.root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")

    def _check(self) -> tuple[int, str]:
        result = self.invoke("check")
        return result.returncode, result.stderr

    def test_owner_workspace_accepts_normal_manifest_version_with_caret_metadata(self) -> None:
        self._workspace(manifest_version="0.4.26")
        code, error = self._check()
        self.assertEqual(code, 0, error)

    def test_owner_workspace_accepts_caret_manifest_version_with_caret_metadata(self) -> None:
        self._workspace(manifest_version="^0.4.26")
        code, error = self._check()
        self.assertEqual(code, 0, error)

    def test_owner_workspace_rejects_lower_version_requirement(self) -> None:
        self._workspace(manifest_version="^0.4.25", metadata_requirement="^0.4.25")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("external git/path dependency", error)

    def test_owner_workspace_rejects_wildcard_version_requirement(self) -> None:
        self._workspace(manifest_version="*", metadata_requirement="*")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("external git/path dependency", error)

    def test_owner_workspace_rejects_external_path_dependency(self) -> None:
        self._workspace()
        manifest = self.workspace / "crates/katana-diagram-bridge/Cargo.toml"
        manifest.write_text('[dependencies]\nkatana-svg-engine = { path = "../foreign", version = "^0.4.26" }\n', encoding="utf-8")
        metadata = json.loads((self.root / "metadata.json").read_text())
        metadata["packages"][1]["dependencies"][0]["path"] = str(self.workspace / "foreign")
        (self.root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("external git/path dependency", error)

    def test_owner_workspace_rejects_git_dependency(self) -> None:
        self._workspace()
        manifest = self.workspace / "crates/katana-diagram-bridge/Cargo.toml"
        manifest.write_text('[dependencies]\nkatana-svg-engine = { git = "https://example.invalid/engine", version = "^0.4.26" }\n', encoding="utf-8")
        metadata = json.loads((self.root / "metadata.json").read_text())
        dependency = metadata["packages"][1]["dependencies"][0]
        dependency["git"] = "https://example.invalid/engine"
        dependency["source"] = "git+https://example.invalid/engine#deadbeef"
        (self.root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("external git/path dependency", error)

    def test_owner_workspace_rejects_different_locked_resolution_id(self) -> None:
        self._workspace()
        metadata = json.loads((self.root / "metadata.json").read_text())
        metadata["resolve"]["nodes"][1]["deps"][0]["pkg"] = "path+file:///fixture#forged@0.4.26"
        (self.root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("locked Cargo dependency does not match workspace predecessor", error)

    def test_owner_workspace_rejects_different_resolved_version(self) -> None:
        self._workspace()
        metadata = json.loads((self.root / "metadata.json").read_text())
        metadata["packages"][0]["version"] = "0.4.25"
        (self.root / "resolution.json").write_text(json.dumps(metadata), encoding="utf-8")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("locked Cargo dependency does not match workspace predecessor", error)
        self.assertNotIn("package --locked", self.log.read_text(encoding="utf-8"))

    def test_owner_workspace_checks_the_dev_resolution_separately(self) -> None:
        self._workspace()
        manifest = self.workspace / "crates/katana-diagram-bridge/Cargo.toml"
        with manifest.open("a", encoding="utf-8") as stream:
            stream.write('[dev-dependencies]\nkatana-svg-engine = { path = "../..", version = "0.4.26" }\n')
        metadata = json.loads((self.root / "metadata.json").read_text())
        dependencies = metadata["packages"][1]["dependencies"]
        dependencies.append({**dependencies[0], "kind": "dev"})
        resolved = metadata["resolve"]["nodes"][1]["deps"]
        resolved.append({**resolved[0], "dep_kinds": [{"kind": "dev", "target": None}]})
        (self.root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        code, error = self._check()
        self.assertEqual(code, 0, error)
        resolved[-1]["pkg"] = metadata["packages"][1]["id"]
        (self.root / "resolution.json").write_text(json.dumps(metadata), encoding="utf-8")
        code, error = self._check()
        self.assertEqual(code, 1)
        self.assertIn("locked Cargo dependency does not match workspace predecessor", error)
