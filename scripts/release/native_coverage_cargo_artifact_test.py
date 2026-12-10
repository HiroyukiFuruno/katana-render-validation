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
    verify_resolved_dependency_closure,
)
from native_coverage_dependency_llvm import _bound_file
from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_coverage_target_cfg import CargoTargetCfg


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

    def test_identity_selection_admits_same_name_and_version_from_distinct_sources(self) -> None:
        local_root = self.root / "local"
        local_manifest = local_root / "Cargo.toml"
        local_manifest.parent.mkdir()
        local_manifest.write_text("[package]\n")
        local_library = {"name": "katana_svg_engine", "kind": ["lib"],
                         "src_path": str(local_root / "src/lib.rs")}
        local_id = "path+file:///owner#katana-svg-engine@0.4.26"
        local_row = {**self.package_row, "id": local_id, "source": None,
                     "manifest_path": str(local_manifest), "targets": [local_library]}
        local_artifact = {**self.artifact, "package_id": local_id,
                          "manifest_path": str(local_manifest), "target": local_library}
        metadata = self.binding(
            "metadata-duplicate.json",
            json.dumps({"packages": [self.package_row, local_row]}).encode(),
        )
        events = self.binding(
            "events-duplicate.jsonl",
            "\n".join(json.dumps(row) for row in [self.artifact, local_artifact, self.terminal]).encode(),
        )
        result = read_library_compilation(
            metadata=metadata, events=events, manifest=local_manifest,
            package=self.package, version=self.version, target=self.target,
            output_root=self.root, registry_dependency=False, select_by_identity=True,
        )
        self.assertEqual(result.features, ("default", "test-support"))

    def _resolved_fixture(self, directory: Path, *, registry: bool = False,
                          dependency_features: list[str] | None = None,
                          artifact_dependency_features: list[str] | None = None,
                          artifact_dependency_kind: str = "lib",
                          dev_only: bool = False,
                          include_dependency_artifact: bool = True) -> tuple[FileBinding, FileBinding, Path]:
        directory.mkdir(parents=True)
        root_id = ("registry+https://github.com/rust-lang/crates.io-index#"
                   if registry else "path+file:///owner#") + f"{self.package}@{self.version}"
        dependency_id = "registry+https://github.com/rust-lang/crates.io-index#dep@1.0.0"
        package = {**self.package_row, "id": root_id, "source": CRATES_IO_SOURCE if registry else None,
                   "dependencies": [{"name": "dep", "source": CRATES_IO_SOURCE, "req": "^1.0.0",
                                     "kind": None, "optional": False, "uses_default_features": True,
                                     "features": [], "target": None}]}
        dependency = {"name": "dep", "version": "1.0.0", "id": dependency_id,
                      "source": CRATES_IO_SOURCE, "manifest_path": str(directory / "dep-Cargo.toml"),
                      "targets": []}
        node = {"id": root_id, "features": ["default", "test-support"],
                "deps": [{"name": "dep", "pkg": dependency_id,
                          "dep_kinds": [{"kind": "dev" if dev_only else None, "target": None}]}]}
        dependency_node = {"id": dependency_id, "features": dependency_features or [], "deps": []}
        metadata = {"packages": [package, dependency], "resolve": {"nodes": [node, dependency_node]}}
        metadata_path = directory / "metadata.json"
        metadata_path.write_text(json.dumps(metadata), encoding="utf8")
        event_rows = [{"reason": "compiler-artifact", "package_id": root_id,
                       "target": {"name": "katana_svg_engine", "kind": ["lib"]},
                       "features": ["default", "test-support"]}]
        if include_dependency_artifact:
            event_rows.append({"reason": "compiler-artifact", "package_id": dependency_id,
                               "target": {"name": "dep", "kind": [artifact_dependency_kind]},
                               "features": (artifact_dependency_features if artifact_dependency_features is not None
                                             else dependency_features or [])})
        event_path = directory / "events.jsonl"
        event_path.write_text("\n".join(json.dumps(row) for row in event_rows), encoding="utf8")
        lock = directory / "Cargo.lock"
        checksum = "a" * 64
        root_lock = (
            f'[[package]]\nname = "{self.package}"\nversion = "{self.version}"\n'
            + (f'source = "{CRATES_IO_SOURCE}"\nchecksum = "{checksum}"\n' if registry else "")
        )
        lock.write_text(
            'version = 3\n\n' + root_lock + '\n[[package]]\nname = "dep"\nversion = "1.0.0"\n'
            f'source = "{CRATES_IO_SOURCE}"\nchecksum = "{checksum}"\n', encoding="utf8",
        )
        return self.binding_at(metadata_path), self.binding_at(event_path), lock

    def binding_at(self, path: Path):
        return _bound_file(f"{path}={hashlib.sha256(path.read_bytes()).hexdigest()}", "fixture")

    def _optional_dependency_fixture(
        self, directory: Path, *, optional: bool = True,
        feature_definition: str = "dep-alias?/feature",
    ) -> tuple[FileBinding, FileBinding, Path]:
        directory.mkdir(parents=True)
        root_id = "path+file:///owner#" + f"{self.package}@{self.version}"
        dependency_id = "registry+https://github.com/rust-lang/crates.io-index#dep-name@1.0.0"
        downstream_id = "registry+https://github.com/rust-lang/crates.io-index#downstream@1.0.0"
        alias = "dep_alias"
        package = {**self.package_row, "id": root_id, "source": None,
                   "dependencies": [{"name": "dep-name", "rename": "dep-alias", "source": CRATES_IO_SOURCE,
                                     "req": "^1.0.0",
                                     "kind": None, "optional": optional, "uses_default_features": True,
                                     "features": [], "target": None}],
                   "features": {"default": [feature_definition]}}
        dependency = {"name": "dep-name", "version": "1.0.0", "id": dependency_id,
                      "source": CRATES_IO_SOURCE, "manifest_path": str(directory / "dep-Cargo.toml"),
                      "targets": [], "dependencies": [{"name": "downstream", "source": CRATES_IO_SOURCE,
                                                         "req": "^1.0.0", "kind": None, "optional": False,
                                                         "uses_default_features": True, "features": [],
                                                         "target": None}]}
        downstream = {"name": "downstream", "version": "1.0.0", "id": downstream_id,
                      "source": CRATES_IO_SOURCE, "manifest_path": str(directory / "downstream-Cargo.toml"),
                      "targets": [], "dependencies": []}
        root_dependencies = [{"name": alias, "pkg": dependency_id,
                              "dep_kinds": [{"kind": None, "target": None}]}]
        root_node = {"id": root_id, "features": ["default"], "deps": root_dependencies}
        dependency_node = {"id": dependency_id, "features": ["feature"],
                           "deps": [{"name": "downstream", "pkg": downstream_id,
                                     "dep_kinds": [{"kind": None, "target": None}]}]}
        downstream_node = {"id": downstream_id, "features": [], "deps": []}
        metadata_path = directory / "metadata.json"
        metadata_path.write_text(json.dumps({"packages": [package, dependency, downstream],
                                             "resolve": {"nodes": [root_node, dependency_node,
                                                                      downstream_node]}}),
                                 encoding="utf8")
        events_path = directory / "events.jsonl"
        events_path.write_text(json.dumps({"reason": "compiler-artifact", "package_id": root_id,
                                           "target": {"name": "katana_svg_engine", "kind": ["lib"]},
                                           "profile": {"test": False},
                                           "features": ["default"]}), encoding="utf8")
        lock = directory / "Cargo.lock"
        checksum = "a" * 64
        lock.write_text(
            'version = 3\n\n[[package]]\nname = "katana-svg-engine"\nversion = "0.4.26"\n'
            '\n[[package]]\nname = "dep-name"\nversion = "1.0.0"\n'
            f'source = "{CRATES_IO_SOURCE}"\nchecksum = "{checksum}"\n'
            '\n[[package]]\nname = "downstream"\nversion = "1.0.0"\n'
            f'source = "{CRATES_IO_SOURCE}"\nchecksum = "{checksum}"\n', encoding="utf8",
        )
        return self.binding_at(metadata_path), self.binding_at(events_path), lock

    def test_resolved_closure_binds_lock_edges_and_compiler_artifacts(self) -> None:
        metadata, events, lock = self._resolved_fixture(self.root / "positive")
        result = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock, package=self.package,
            version=self.version, manifest=self.manifest,
        )
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0][0:2], ("dep", "1.0.0"))

    def test_resolved_closure_uses_artifact_features_and_rejects_missing_artifact(self) -> None:
        metadata, events, lock = self._resolved_fixture(
            self.root / "feature-drift", dependency_features=["declared"],
            artifact_dependency_features=["changed"],
        )
        changed = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock, package=self.package,
            version=self.version, manifest=self.manifest,
        )
        metadata, events, lock = self._resolved_fixture(
            self.root / "feature-baseline", dependency_features=["declared"],
            artifact_dependency_features=["declared"],
        )
        baseline = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock, package=self.package,
            version=self.version, manifest=self.manifest,
        )
        self.assertNotEqual(changed, baseline)

    def test_resolved_closure_fingerprint_rejects_dependency_checksum_drift(self) -> None:
        owner_metadata, owner_events, owner_lock = self._resolved_fixture(self.root / "checksum-owner")
        external_metadata, external_events, external_lock = self._resolved_fixture(self.root / "checksum-external")
        external_lock.write_text(external_lock.read_text().replace('checksum = "' + "a" * 64,
                                                                    'checksum = "' + "b" * 64),
                                 encoding="utf8")
        owner = verify_resolved_dependency_closure(
            metadata=owner_metadata, events=owner_events, lockfile=owner_lock,
            package=self.package, version=self.version, manifest=self.manifest,
        )
        external = verify_resolved_dependency_closure(
            metadata=external_metadata, events=external_events, lockfile=external_lock,
            package=self.package, version=self.version, manifest=self.manifest,
        )
        self.assertNotEqual(owner, external)

    def test_dev_only_edges_are_not_part_of_production_closure(self) -> None:
        metadata, events, lock = self._resolved_fixture(self.root / "dev-only", dev_only=True)
        result = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock, package=self.package,
            version=self.version, manifest=self.manifest,
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][0:2], (self.package, self.version))

    def test_compiler_target_kind_changes_the_closure_fingerprint(self) -> None:
        metadata, events, lock = self._resolved_fixture(self.root / "library-target")
        library = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock, package=self.package,
            version=self.version, manifest=self.manifest,
        )
        metadata, events, lock = self._resolved_fixture(
            self.root / "proc-macro-target", artifact_dependency_kind="proc-macro"
        )
        proc_macro = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock, package=self.package,
            version=self.version, manifest=self.manifest,
        )
        self.assertNotEqual(library, proc_macro)

    def test_lockfile_digest_binds_exact_consumer_bytes(self) -> None:
        metadata, events, lock = self._resolved_fixture(self.root / "consumer", registry=True)
        digest = hashlib.sha256(lock.read_bytes()).hexdigest()
        arguments = {
            "metadata": metadata, "events": events, "lockfile": lock, "package": self.package,
            "version": self.version, "manifest": self.manifest, "lock_sha256": digest,
        }
        verify_resolved_dependency_closure(**arguments)
        with lock.open("a", encoding="utf-8") as stream:
            stream.write("\n# changed after source verification\n")
        with self.assertRaisesRegex(CargoCoverageArtifactError, "differs from the verified source lock"):
            verify_resolved_dependency_closure(**arguments)

    def test_owner_only_test_target_does_not_change_production_closure(self) -> None:
        metadata, events, lock = self._resolved_fixture(self.root / "owner-tests")
        arguments = {
            "metadata": metadata, "lockfile": lock, "package": self.package,
            "version": self.version, "manifest": self.manifest,
        }
        expected = verify_resolved_dependency_closure(events=events, **arguments)
        root_event = json.loads(events.path.read_text().splitlines()[0])
        root_event["target"] = {"name": "svg_integration_test", "kind": ["test"]}
        with events.path.open("a", encoding="utf-8") as stream:
            stream.write("\n" + json.dumps(root_event) + "\n")
        self.assertEqual(verify_resolved_dependency_closure(events=self.binding_at(events.path), **arguments),
                         expected)

    def test_rejects_missing_dependency_artifact(self) -> None:
        metadata, events, lock = self._resolved_fixture(
            self.root / "missing-artifact", include_dependency_artifact=False
        )
        with self.assertRaisesRegex(CargoCoverageArtifactError, "lacks a compiler artifact"):
            verify_resolved_dependency_closure(
                metadata=metadata, events=events, lockfile=lock, package=self.package,
                version=self.version, manifest=self.manifest,
            )

    def test_inactive_optional_features_do_not_reach_unresolved_dependencies(self) -> None:
        metadata, events, lock = self._optional_dependency_fixture(self.root / "inactive")
        result = verify_resolved_dependency_closure(
            metadata=metadata, events=events, lockfile=lock,
            package=self.package, version=self.version, manifest=self.manifest,
        )
        self.assertEqual(tuple(row[0:2] for row in result), ((self.package, self.version),))

    def test_active_optional_features_require_their_compiler_artifact(self) -> None:
        for index, feature in enumerate(("dep:dep-alias", "dep-alias/feature")):
            metadata, events, lock = self._optional_dependency_fixture(
                self.root / f"active-{index}", feature_definition=feature,
            )
            with self.subTest(feature=feature):
                with self.assertRaisesRegex(CargoCoverageArtifactError,
                                             "resolved dependency lacks a compiler artifact"):
                    verify_resolved_dependency_closure(
                        metadata=metadata, events=events, lockfile=lock,
                        package=self.package, version=self.version, manifest=self.manifest,
                    )

    def test_mandatory_renamed_hyphenated_dependency_requires_its_artifact(self) -> None:
        metadata, events, lock = self._optional_dependency_fixture(
            self.root / "mandatory-renamed", optional=False,
        )
        with self.assertRaisesRegex(CargoCoverageArtifactError,
                                     "resolved dependency lacks a compiler artifact"):
            verify_resolved_dependency_closure(
                metadata=metadata, events=events, lockfile=lock,
                package=self.package, version=self.version, manifest=self.manifest,
            )


    def test_unknown_parent_feature_does_not_exempt_a_missing_dependency(self) -> None:
        metadata, events, lock = self._optional_dependency_fixture(self.root / "unknown-feature")
        event = json.loads(events.path.read_text())
        event["features"].append("undeclared")
        events.path.write_text(json.dumps(event))
        with self.assertRaisesRegex(CargoCoverageArtifactError, "lacks a compiler artifact"):
            verify_resolved_dependency_closure(
                metadata=metadata, events=self.binding_at(events.path), lockfile=lock,
                package=self.package, version=self.version, manifest=self.manifest,
            )

    def test_only_mandatory_declarations_for_the_compiled_platform_require_an_artifact(self) -> None:
        metadata, events, lock = self._optional_dependency_fixture(self.root / "target-variants")
        graph = json.loads(metadata.path.read_text())
        package = next(row for row in graph["packages"] if row["name"] == self.package)
        dependency = package["dependencies"][0]
        raw_linux = 'cfg(all(target_os = "linux", not(use_libc)))'
        libc_or_windows = 'cfg(any(windows, use_libc))'
        package["dependencies"] = [
            {**dependency, "target": raw_linux},
            {**dependency, "target": libc_or_windows, "optional": False},
        ]
        owner = next(row for row in graph["resolve"]["nodes"] if row["id"] == package["id"])
        owner["deps"][0]["dep_kinds"] = [
            {"kind": None, "target": raw_linux},
            {"kind": None, "target": libc_or_windows},
        ]
        metadata.path.write_text(json.dumps(graph))
        inputs = dict(metadata=self.binding_at(metadata.path), events=events, lockfile=lock,
                      package=self.package, version=self.version, manifest=self.manifest)
        linux = CargoTargetCfg.from_rustc(
            "x86_64-unknown-linux-gnu", 'target_arch="x86_64"\ntarget_os="linux"\nunix\n',
        )
        self.assertEqual(tuple(row[0] for row in verify_resolved_dependency_closure(**inputs, target_cfg=linux)),
                         (self.package,))
        for triple, cfg in (
            ("x86_64-unknown-linux-gnu", 'target_arch="x86_64"\ntarget_os="linux"\nunix\nuse_libc\n'),
            ("x86_64-pc-windows-msvc", 'target_arch="x86_64"\ntarget_os="windows"\nwindows\n'),
        ):
            with self.subTest(triple=triple):
                with self.assertRaisesRegex(CargoCoverageArtifactError, "lacks a compiler artifact"):
                    verify_resolved_dependency_closure(**inputs, target_cfg=CargoTargetCfg.from_rustc(triple, cfg))


if __name__ == "__main__":
    unittest.main()
