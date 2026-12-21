"""Exercise Cargo's own manifest and resolve normalization without registry access."""
from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

from publication_workspace import cargo_metadata, resolve_packages
from publication_resolution import verify_owner_registry_dependencies


class CargoWorkspaceTest(unittest.TestCase):
    def _verify(self, section: str, *, custom: bool = False, renamed: bool = False) -> None:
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
            dependency = 'engine-alias = { package = "katana-svg-engine", ' if renamed else 'katana-svg-engine = { '
            with (root / "bridge/Cargo.toml").open("a", encoding="utf-8") as stream:
                stream.write(f'[{section}]\n' + dependency + 'path = "..", version = "0.4.43" }\n')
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
