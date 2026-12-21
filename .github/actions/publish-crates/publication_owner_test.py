from __future__ import annotations

import json
import os
from unittest.mock import patch

import publish as publish_crates
import coverage_binding
import publication_registry
from publication_contract import PublicationError
from publication_resolution import verify_owner_registry_dependencies
from publication_test_support import PublicationTestSupport


class PublicationOwnerTest(PublicationTestSupport):
    def test_owner_workspace_verifies_both_published_packages_together(self) -> None:
        self.write_renderer_workspace()
        with patch.object(publish_crates, "bind_candidate_coverage") as bind_paired:
            result = self.invoke("check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "package --locked --registry crates-io -p katana-svg-engine -p katana-diagram-bridge",
            self.log.read_text(encoding="utf-8").splitlines(),
        )
        bind_paired.assert_not_called()

    def test_owner_workspace_rejects_unbound_path_versions_before_packaging(self) -> None:
        self.write_renderer_workspace()
        bridge = self.workspace / "crates" / "katana-diagram-bridge" / "Cargo.toml"
        bridge.write_text(
            '[dependencies]\nkatana-svg-engine = { path = "../..", version = "0.4.26" }\n',
            encoding="utf-8",
        )
        result = self.invoke("check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("external git/path dependency", result.stderr)
        self.assertNotIn("package --locked", self.log.read_text(encoding="utf-8"))

    def test_owner_workspace_rejects_paired_receipt(self) -> None:
        self.write_renderer_workspace()
        result = self.invoke("check", receipt="does-not-exist.json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("owner-workspace publication does not accept paired coverage", result.stderr)
        self.assertNotIn("package --locked", self.log.read_text(encoding="utf-8"))

    def test_owner_workspace_binds_dependency_to_published_archive(self) -> None:
        digest = "d" * 64
        owner_id = "path+file:///fixture#katana-render-html@0.1.0"
        dependency_id = "registry+https://github.com/rust-lang/crates.io-index#katana-svg-engine@0.4.26"
        dependency = {"name": "katana-svg-engine", "source": coverage_binding.CRATES_IO_SOURCE,
                      "req": "~0.4.25", "path": None, "rename": "svg-alias",
                      "kind": "dev", "target": 'cfg(target_os = "macos")'}
        (self.root / "metadata.json").write_text(json.dumps({
            "packages": [
                {"id": owner_id, "name": "katana-render-html", "version": "0.1.0",
                 "dependencies": [dependency]},
                {"id": dependency_id, "name": "katana-svg-engine", "version": "0.4.26",
                 "source": coverage_binding.CRATES_IO_SOURCE, "dependencies": []},
            ],
            "resolve": {"nodes": [{"id": owner_id, "deps": [{
                "name": "svg_alias", "pkg": dependency_id,
                "dep_kinds": [{"kind": "dev", "target": dependency["target"]}],
            }]}]},
        }), encoding="utf-8")
        lock = self.workspace / "Cargo.lock"
        source = coverage_binding.CRATES_IO_SOURCE
        lock.write_text(
            f'[[package]]\nname = "katana-svg-engine"\nversion = "0.4.26"\n'
            f'source = "{source}"\nchecksum = "{digest}"\n'
            '\n[[package]]\nname = "katana-svg-engine"\nversion = "0.4.26"\n'
            'source = "git+https://example.invalid/retained-source#cafe"\n',
            encoding="utf-8",
        )
        packages = [{"id": owner_id, "name": "katana-render-html", "dependencies": [dependency]}]
        with (patch.dict(os.environ, self.env, clear=True),
              patch.object(publication_registry, "_verify_registry_checksum") as verify):
            verify_owner_registry_dependencies(self.workspace, packages)
        verify.assert_called_once_with("katana-svg-engine", "0.4.26", digest, download=True)
        with self.assertRaisesRegex(PublicationError, "must use crates.io"):
            with patch.dict(os.environ, self.env, clear=True):
                verify_owner_registry_dependencies(
                    self.workspace, [{"id": owner_id, "dependencies": [{**dependency, "source": "registry+https://foreign.invalid"}]}],
                )
        lock.write_text(lock.read_text().replace(source, "registry+https://foreign.invalid"), encoding="utf-8")
        with (self.assertRaisesRegex(coverage_binding.CoverageBindingError, "source is not crates.io"),
              patch.dict(os.environ, self.env, clear=True)):
            verify_owner_registry_dependencies(self.workspace, packages)

    def test_owner_dependency_rejects_dev_git_edges(self) -> None:
        owner_id = "path+file:///fixture#katana-render-html@0.1.0"
        dependency_id = "git+https://example.invalid/old#katana-old@0.1.1"
        package = {"id": owner_id, "name": "katana-render-html", "dependencies": [{
            "name": "katana-old", "source": dependency_id, "req": "^0.1.1", "kind": "dev",
        }]}
        (self.root / "metadata.json").write_text(json.dumps({
            "packages": [{"id": dependency_id, "name": "katana-old", "version": "0.1.1", "source": dependency_id}],
            "resolve": {"nodes": [{"id": owner_id, "deps": [{
                "name": "katana-old", "pkg": dependency_id,
                "dep_kinds": [{"kind": "dev", "target": None}],
            }]}]},
        }), encoding="utf-8")
        with (patch.dict(os.environ, self.env, clear=True),
              self.assertRaisesRegex(PublicationError, "must use crates.io")):
            verify_owner_registry_dependencies(self.workspace, [package])

    def test_owner_dependency_resolution_rejects_missing_target(self) -> None:
        owner_id = "path+file:///fixture#katana-render-html@0.1.0"
        package = {"id": owner_id, "name": "katana-render-html", "dependencies": [{
            "name": "katana-svg-engine", "source": coverage_binding.CRATES_IO_SOURCE, "req": "^0.4.26",
        }]}
        (self.root / "metadata.json").write_text(json.dumps({
            "packages": [], "resolve": {"nodes": [{"id": owner_id, "deps": [{
                "name": "katana-svg-engine", "pkg": "missing",
                "dep_kinds": [{"kind": None, "target": None}],
            }]}]},
        }), encoding="utf-8")
        with (patch.dict(os.environ, self.env, clear=True),
              self.assertRaisesRegex(PublicationError, "locked Cargo dependency must use crates.io")):
            verify_owner_registry_dependencies(self.workspace, [package])
