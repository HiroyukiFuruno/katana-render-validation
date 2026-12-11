from __future__ import annotations

import importlib.util
import hashlib
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).with_name("publish.py")
SPEC = importlib.util.spec_from_file_location("publish_crates", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
publish_crates = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publish_crates)


class PublishCratesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.owner = self.root / "release-owners.json"
        self.log = self.root / "cargo.log"
        self.published = self.root / "published"
        self.cargo = self.root / "cargo"
        self.cargo.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, pathlib, sys\n"
            "args=sys.argv[1:]\n"
            "pathlib.Path(os.environ['CARGO_LOG']).open('a').write(' '.join(args)+'\\n')\n"
            "if args[:2] == ['metadata','--locked']:\n"
            " print(pathlib.Path(os.environ['CARGO_METADATA']).read_text()); raise SystemExit(0)\n"
            "if args[0] == 'package': raise SystemExit(0)\n"
            "if args[0] == 'info': raise SystemExit(0 if args[1].split('@')[0] in pathlib.Path(os.environ['CARGO_PUBLISHED']).read_text().splitlines() else 1)\n"
            "if args[0] == 'publish':\n"
            " p=args[args.index('-p')+1]; pathlib.Path(os.environ['CARGO_PUBLISHED']).open('a').write(p+'\\n'); raise SystemExit(0)\n"
            "raise SystemExit(2)\n",
            encoding="utf-8",
        )
        self.cargo.chmod(0o755)
        self.env = os.environ.copy()
        self.env.update({
            "PATH": f"{self.root}:{self.env['PATH']}",
            "CARGO_LOG": str(self.log),
            "CARGO_METADATA": str(self.root / "metadata.json"),
            "CARGO_PUBLISHED": str(self.published),
            "GITHUB_REPOSITORY": "HiroyukiFuruno/katana-render-drawio",
            "GITHUB_WORKSPACE": str(self.workspace),
            "GITHUB_SHA": "a" * 40,
            "PUBLISH_VISIBILITY_DELAY_SECONDS": "0",
        })

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_renderer_workspace(self) -> None:
        self.env["GITHUB_REPOSITORY"] = "HiroyukiFuruno/katana-svg-engine"
        self.owner.write_bytes(Path(__file__).with_name("release-owners.json").read_bytes())
        bridge = self.workspace / "crates" / "katana-diagram-bridge"
        bridge.mkdir(parents=True)
        (self.workspace / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        (bridge / "Cargo.toml").write_text(
            '[dependencies]\nkatana-svg-engine = { path = "../..", version = "=0.4.26" }\n',
            encoding="utf-8",
        )
        svg = "path+file:///fixture#katana-svg-engine@0.4.26"
        drawing = "path+file:///fixture#katana-diagram-bridge@0.1.0"
        (self.root / "metadata.json").write_text(json.dumps({
            "workspace_root": str(self.workspace),
            "target_directory": str(self.workspace / "target"),
            "workspace_members": [svg, drawing],
            "packages": [
                {"id": svg, "name": "katana-svg-engine", "version": "0.4.26",
                 "manifest_path": str(self.workspace / "Cargo.toml"), "dependencies": []},
                {"id": drawing, "name": "katana-diagram-bridge", "version": "0.1.0",
                 "manifest_path": str(bridge / "Cargo.toml"),
                 "dependencies": [{"name": "katana-svg-engine", "path": str(self.workspace), "req": "=0.4.26"}]},
            ],
            "resolve": {"nodes": [
                {"id": svg, "deps": []},
                {"id": drawing, "deps": [{
                    "name": "katana-svg-engine", "pkg": svg,
                    "dep_kinds": [{"kind": None, "target": None}],
                }]},
            ]},
        }), encoding="utf-8")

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
        dependency = {"name": "katana-svg-engine", "source": publish_crates.CRATES_IO_SOURCE,
                      "req": "~0.4.25", "path": None, "rename": "svg-alias",
                      "kind": "dev", "target": 'cfg(target_os = "macos")'}
        (self.root / "metadata.json").write_text(json.dumps({
            "packages": [
                {"id": owner_id, "name": "katana-render-html", "version": "0.1.0",
                 "dependencies": [dependency]},
                {"id": dependency_id, "name": "katana-svg-engine", "version": "0.4.26",
                 "source": publish_crates.CRATES_IO_SOURCE, "dependencies": []},
            ],
            "resolve": {"nodes": [{"id": owner_id, "deps": [{
                "name": "svg_alias", "pkg": dependency_id,
                "dep_kinds": [{"kind": "dev", "target": dependency["target"]}],
            }]}]},
        }), encoding="utf-8")
        lock = self.workspace / "Cargo.lock"
        source = publish_crates.CRATES_IO_SOURCE
        lock.write_text(
            f'[[package]]\nname = "katana-svg-engine"\nversion = "0.4.26"\n'
            f'source = "{source}"\nchecksum = "{digest}"\n'
            '\n[[package]]\nname = "katana-svg-engine"\nversion = "0.4.26"\n'
            'source = "git+https://example.invalid/retained-source#cafe"\n',
            encoding="utf-8",
        )
        packages = [{"id": owner_id, "name": "katana-render-html", "dependencies": [dependency]}]
        with (patch.dict(os.environ, self.env, clear=True),
              patch.object(publish_crates, "_verify_registry_checksum") as verify):
            publish_crates.verify_owner_registry_dependencies(self.workspace, packages)
        verify.assert_called_once_with("katana-svg-engine", "0.4.26", digest, download=True)
        with self.assertRaisesRegex(publish_crates.PublicationError, "must use crates.io"):
            with patch.dict(os.environ, self.env, clear=True):
                publish_crates.verify_owner_registry_dependencies(
                    self.workspace, [{"id": owner_id, "dependencies": [{**dependency, "source": "registry+https://foreign.invalid"}]}],
                )
        lock.write_text(lock.read_text().replace(source, "registry+https://foreign.invalid"), encoding="utf-8")
        with (self.assertRaisesRegex(publish_crates.CoverageBindingError, "source is not crates.io"),
              patch.dict(os.environ, self.env, clear=True)):
            publish_crates.verify_owner_registry_dependencies(self.workspace, packages)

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
              self.assertRaisesRegex(publish_crates.PublicationError, "must use crates.io")):
            publish_crates.verify_owner_registry_dependencies(self.workspace, [package])

    def test_owner_dependency_resolution_rejects_missing_target(self) -> None:
        owner_id = "path+file:///fixture#katana-render-html@0.1.0"
        package = {"id": owner_id, "name": "katana-render-html", "dependencies": [{
            "name": "katana-svg-engine", "source": publish_crates.CRATES_IO_SOURCE, "req": "^0.4.26",
        }]}
        (self.root / "metadata.json").write_text(json.dumps({
            "packages": [], "resolve": {"nodes": [{"id": owner_id, "deps": [{
                "name": "katana-svg-engine", "pkg": "missing",
                "dep_kinds": [{"kind": None, "target": None}],
            }]}]},
        }), encoding="utf-8")
        with (patch.dict(os.environ, self.env, clear=True),
              self.assertRaisesRegex(publish_crates.PublicationError, "locked Cargo dependency must use crates.io")):
            publish_crates.verify_owner_registry_dependencies(self.workspace, [package])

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
              patch.object(publish_crates, "urlopen", side_effect=lambda *_args, **_kwargs: BytesIO(json.dumps(row).encode())),
              patch.object(publish_crates, "_run_cargo") as cargo):
            with self.assertRaisesRegex(publish_crates.PublicationError, "published bytes differ"):
                publish_crates.publish(self.workspace, packages, checked_target=package.parent)
        cargo.assert_not_called()

    def test_unregistered_bridge_repository_cannot_publish_separately(self) -> None:
        with self.assertRaisesRegex(publish_crates.PublicationError, "repository is not registered"):
            publish_crates.load_owner(
                Path(__file__).with_name("release-owners.json"),
                "HiroyukiFuruno/katana-diagram-bridge",
            )

    def test_published_version_must_match_packaged_bytes(self) -> None:
        target = self.root / "target"
        package = target / "package"
        package.mkdir(parents=True)
        (package / "drawio-assets-0.1.0.crate").write_bytes(b"verified package bytes")
        row = {"name": "drawio-assets", "vers": "0.1.0", "yanked": False, "cksum": "0" * 64}
        with patch.object(publish_crates, "urlopen", return_value=BytesIO(json.dumps(row).encode())):
            with self.assertRaisesRegex(publish_crates.PublicationError, "published bytes differ"):
                publish_crates.verify_registry_archive(target, "drawio-assets", "0.1.0")

    def test_actual_download_must_match_the_paired_package_checksum(self) -> None:
        package = b"checked coverage package"
        digest = hashlib.sha256(package).hexdigest()
        row = {"name": "katana-svg-engine", "vers": "0.4.26", "yanked": False, "cksum": digest}
        with patch.object(publish_crates, "urlopen", side_effect=[
            BytesIO(json.dumps(row).encode()), BytesIO(b"unexpected package bytes"),
        ]):
            with self.assertRaisesRegex(publish_crates.PublicationError, "downloaded bytes differ"):
                publish_crates._verify_registry_checksum("katana-svg-engine", "0.4.26", digest, download=True)

    def test_missing_sparse_index_version_is_not_published_even_if_cargo_info_succeeds(self) -> None:
        with (patch.object(publish_crates, "_run_cargo") as cargo,
              patch.object(publish_crates, "urlopen", return_value=BytesIO(
                  json.dumps({"name": "drawio-assets", "vers": "0.1.1", "yanked": False,
                              "cksum": "0" * 64}).encode()))):
            cargo.return_value.returncode = 0
            self.assertFalse(publish_crates._published("drawio-assets", "0.1.0"))
            cargo.assert_not_called()

    def test_sparse_index_404_is_not_published_but_transient_failure_is_fatal(self) -> None:
        from urllib.error import HTTPError

        missing = HTTPError("https://index.crates.io/dr/aw/drawio-assets", 404, "missing", {}, BytesIO())
        with patch.object(publish_crates, "urlopen", side_effect=missing):
            self.assertFalse(publish_crates._published("drawio-assets", "0.1.0"))
        transient = HTTPError("https://index.crates.io/dr/aw/drawio-assets", 503, "busy", {}, BytesIO())
        with patch.object(publish_crates, "urlopen", side_effect=transient):
            with self.assertRaisesRegex(publish_crates.PublicationError, "could not be verified"):
                publish_crates._published("drawio-assets", "0.1.0")

    def test_yanked_sparse_index_version_cannot_be_republished(self) -> None:
        row = {"name": "drawio-assets", "vers": "0.1.0", "yanked": True, "cksum": "0" * 64}
        with patch.object(publish_crates, "urlopen", return_value=BytesIO(json.dumps(row).encode())):
            with self.assertRaisesRegex(publish_crates.PublicationError, "yanked"):
                publish_crates._published("drawio-assets", "0.1.0")

    def test_malformed_sparse_index_is_fail_safe(self) -> None:
        with patch.object(publish_crates, "urlopen", return_value=BytesIO(b"not-json\n")):
            with self.assertRaisesRegex(publish_crates.PublicationError, "could not be verified"):
                publish_crates._published("drawio-assets", "0.1.0")

    def test_mismatched_candidate_archive_stops_before_cargo_publish(self) -> None:
        self.write_metadata()
        metadata_path = self.root / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        target = self.root / "target"
        (target / "package").mkdir(parents=True)
        (target / "package/drawio-assets-0.1.0.crate").write_bytes(b"unverified package")
        metadata["target_directory"] = str(target)
        metadata_path.write_text(json.dumps(metadata))
        binding = publish_crates.CoverageBinding("drawio-assets", "a" * 64, ())
        with (patch.dict(os.environ, self.env),
              patch.object(publish_crates, "bind_candidate_coverage", return_value=binding),
              patch.object(publish_crates, "publish") as publish):
            exit_code = publish_crates.main(["publish", "--owners", str(self.owner)])
        self.assertEqual(exit_code, 1)
        publish.assert_not_called()

    def write_metadata(self, *, path_dependency: bool = False) -> None:
        package_dir = self.workspace / "crates" / "drawio-assets"
        package_dir.mkdir(parents=True)
        (package_dir / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        package = {
            "id": "path+file:///fixture#drawio-assets@0.1.0",
            "name": "drawio-assets",
            "version": "0.1.0",
            "manifest_path": str(package_dir / "Cargo.toml"),
            "dependencies": [{"name": "foreign", "path": "../foreign"}] if path_dependency else [],
        }
        (self.root / "metadata.json").write_text(json.dumps({
            "workspace_root": str(self.workspace),
            "workspace_members": [package["id"]],
            "packages": [package],
        }), encoding="utf-8")
        self.owner.write_text(json.dumps({
            "HiroyukiFuruno/katana-render-drawio": {
                "packages": ["drawio-assets"],
                "checks": ["required-ci"],
                "manifests": ["crates/drawio-assets/Cargo.toml"],
            }
        }), encoding="utf-8")

    def invoke(
        self, command: str, *, token: str | None = None, package: str | None = None, receipt: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        environment = self.env.copy()
        if token is not None:
            environment["CARGO_REGISTRY_TOKEN"] = token
        arguments = ["python3", str(MODULE_PATH), command, "--owners", str(self.owner)]
        if package is not None:
            arguments.extend(["--package", package])
        if receipt is not None:
            arguments.extend(["--coverage-receipt", receipt])
        with patch.dict(os.environ, environment, clear=True):
            output = StringIO()
            errors = StringIO()

            def registry_response(_request: object, **_kwargs: object) -> BytesIO:
                _published_path = self.published
                package_name = str(_request.full_url).rsplit("/", 1)[-1]
                published = _published_path.read_text(encoding="utf-8").splitlines() if _published_path.exists() else []
                if package_name not in published:
                    return BytesIO(json.dumps({
                        "name": package_name,
                        "vers": "0.1.1",
                        "yanked": False,
                        "cksum": "0" * 64,
                    }).encode() + b"\n")
                return BytesIO(json.dumps({
                    "name": package_name,
                    "vers": "0.1.0",
                    "yanked": False,
                    "cksum": "0" * 64,
                }).encode() + b"\n")

            with (patch.object(publish_crates, "urlopen", side_effect=registry_response),
                  redirect_stdout(output), redirect_stderr(errors)):
                code = publish_crates.main(arguments[2:])
        return subprocess.CompletedProcess(arguments, code, output.getvalue(), errors.getvalue())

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
            "HiroyukiFuruno/katana-render-drawio": {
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


if __name__ == "__main__":
    unittest.main()
