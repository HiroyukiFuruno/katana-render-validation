"""Exercise Cargo's own manifest and resolve normalization without registry access."""
from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

from publication_workspace import cargo_metadata, resolve_packages
from publication_contract import PublicationError
from publication_resolution import verify_owner_registry_dependencies


class CargoWorkspaceTest(unittest.TestCase):
    def _verify(
        self,
        section: str,
        *,
        custom: bool = False,
        renamed: bool = False,
        inherited: bool = False,
        workspace_version: str = "=0.4.43",
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            names = ["katana-svg-engine", "katana-diagram-bridge"]
            manifests = ["Cargo.toml", "bridge/Cargo.toml"]
            for name, manifest in zip(names, manifests, strict=True):
                package = root / manifest
                sources = package.parent / "src"
                sources.mkdir(parents=True)
                (sources / "lib.rs").write_text("", encoding="utf-8")
                package.write_text(
                    f'[package]\nname = "{name}"\nversion = "0.4.43"\nedition = "2021"\n',
                    encoding="utf-8",
                )
            with (root / "Cargo.toml").open("a", encoding="utf-8") as stream:
                stream.write('[workspace]\nmembers = ["bridge"]\n')
                if custom:
                    stream.write('[lib]\nname = "other_lib"\n')
                if inherited:
                    workspace_name = "engine-alias" if renamed else "katana-svg-engine"
                    workspace_package = (
                        ', package = "katana-svg-engine"' if renamed else ""
                    )
                    stream.write(
                        f'[workspace.dependencies]\n{workspace_name} = {{ path = "."{workspace_package}, '
                        f'version = "{workspace_version}" }}\n'
                    )
            if inherited:
                dependency = (
                    'engine-alias = { workspace = true }'
                    if renamed
                    else 'katana-svg-engine = { workspace = true }'
                )
            else:
                dependency = 'engine-alias = { package = "katana-svg-engine", ' if renamed else 'katana-svg-engine = { '
            with (root / "bridge/Cargo.toml").open("a", encoding="utf-8") as stream:
                stream.write(f'[{section}]\n' + dependency)
                if not inherited:
                    stream.write('path = "..", version = "0.4.43" }')
                stream.write("\n")
            subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
            packages = resolve_packages(root, cargo_metadata(root), names, manifests, owner_workspace=True)
            verify_owner_registry_dependencies(root, packages)

    def test_target_condition_spacing(self) -> None:
        self._verify("target.'cfg( unix )'.dependencies")

    def test_target_key_value_spacing(self) -> None:
        self._verify('target.\'cfg(target_os="macos")\'.dev-dependencies')

    def test_nondefault_library_target(self) -> None:
        self._verify("dependencies", custom=True)

    def test_dependency_rename_precedes_library_target(self) -> None:
        self._verify("dependencies", custom=True, renamed=True)

    def test_workspace_dependency_inherits_exact_path_version(self) -> None:
        self._verify("dependencies", inherited=True)

    def test_workspace_dependency_inherits_renamed_target_dev_compatible_version(self) -> None:
        self._verify(
            'target.\'cfg(target_os="macos")\'.dev-dependencies',
            inherited=True,
            renamed=True,
            workspace_version="0.4.43",
        )

    def test_workspace_dependency_rejects_lower_bound_version(self) -> None:
        with self.assertRaisesRegex(PublicationError, "external git/path dependency"):
            self._verify("dependencies", inherited=True, workspace_version="^0.4.25")

    def test_legacy_dev_dependency_section(self) -> None:
        self._verify("dev_dependencies", inherited=True)

    def test_legacy_target_build_dependency_section(self) -> None:
        self._verify("target.'cfg( unix )'.build_dependencies", renamed=True)

    def test_legacy_section_rejects_incorrect_lower_bound(self) -> None:
        with self.assertRaisesRegex(PublicationError, "external git/path dependency"):
            self._verify("build_dependencies", inherited=True, workspace_version="0.4.25")
