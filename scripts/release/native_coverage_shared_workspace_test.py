from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import native_coverage_shared_workspace as shared


class SharedWorkspaceTests(unittest.TestCase):
    def _checkout(self, root: Path, name: str, *, extra_profile: bool = False) -> Path:
        checkout = root / name
        checkout.mkdir()
        (checkout / "src").mkdir()
        package = {"svg": "katana-svg-engine", "html": "katana-render-html", "bridge": "katana-diagram-bridge"}.get(name, "katana-render-html")
        profile_extra = '\n[profile.release]\ndebug = 1\n' if extra_profile else ""
        dev_debug = "debug = 1\n" if name == "html" else ""
        manifest = (
            f"[package]\nname = {package!r}\nversion = '0.1.0'\n\n"
            "[workspace]\nresolver = '2'\n\n"
            f"[profile.dev]\n{dev_debug}\n"
            "[profile.dev.package.harfrust]\nopt-level = 2\n\n"
            "[profile.dev.package.read-fonts]\nopt-level = 2\n\n"
            "[profile.dev.package.font-types]\nopt-level = 2\n\n"
            "[profile.krr-coverage]\ninherits = 'dev'\ndebug = 0\nincremental = false\n"
            f"{profile_extra}\n"
            "[[test]]\nname = 'fixture'\npath = 'tests/fixture.rs'\n"
        )
        (checkout / "Cargo.toml").write_text(manifest, encoding="utf-8")
        (checkout / "Cargo.lock").write_bytes(b"owner lock bytes\n")
        (checkout / "src/lib.rs").write_bytes(f"// {name}\n".encode())
        (checkout / "tests").mkdir()
        (checkout / "tests/fixture.rs").write_bytes(b"#[test]\nfn fixture() {}\n")
        self._git(checkout, "init", "-q")
        self._git(checkout, "config", "user.email", "fixture@example.invalid")
        self._git(checkout, "config", "user.name", "fixture")
        self._git(checkout, "add", ".")
        self._git(checkout, "commit", "-qm", "fixture")
        return checkout

    @staticmethod
    def _git(root: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    def test_prepare_and_verify_preserve_tracked_bytes_and_targets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = self._checkout(root, "svg")
            html = self._checkout(root, "html")
            (html / ".moon/cache.lock").parent.mkdir(parents=True)
            (html / ".moon/cache.lock").write_bytes(b"ignored local cache")
            (html / "node_modules/package.json").parent.mkdir()
            (html / "node_modules/package.json").write_bytes(b"ignored local dependency")
            output = root / "output"

            svg_out, html_out = shared.prepare_shared_workspace(output, svg, html)

            self.assertEqual(svg_out, output / "svg")
            self.assertEqual(html_out, output / "html")
            self.assertNotIn("[workspace]", (html_out / "Cargo.toml").read_text())
            self.assertNotIn("[profile.", (html_out / "Cargo.toml").read_text())
            root_manifest = (output / "Cargo.toml").read_text()
            self.assertIn('resolver = "2"', root_manifest)
            self.assertIn('katana-svg-engine = { path = "svg" }', root_manifest)
            self.assertEqual((svg_out / "Cargo.lock").read_bytes(), b"owner lock bytes\n")
            self.assertFalse((output / "Cargo.lock").exists())
            self.assertEqual(
                (html_out / "tests/fixture.rs").read_bytes(),
                (html / "tests/fixture.rs").read_bytes(),
            )
            shared.verify_shared_workspace(output, svg, html)

            (html_out / "src/lib.rs").write_bytes(b"changed\n")
            with self.assertRaisesRegex(shared.SharedWorkspaceError, "generated workspace bytes differ"):
                shared.verify_shared_workspace(output, svg, html)

    def test_rejects_unadmitted_profile_and_tracked_modification(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = self._checkout(root, "svg", extra_profile=True)
            html = self._checkout(root, "html")
            with self.assertRaisesRegex(shared.SharedWorkspaceError, "unexpected profile"):
                shared.prepare_shared_workspace(root / "output", svg, html)

            clean_root = root / "clean"
            clean_root.mkdir()
            svg = self._checkout(clean_root, "svg")
            (svg / "src/lib.rs").write_bytes(b"modified\n")
            with self.assertRaisesRegex(shared.SharedWorkspaceError, "owner checkout is not clean"):
                shared.prepare_shared_workspace(root / "output-2", svg, html)

    def test_rejects_existing_output_and_tracked_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = self._checkout(root, "svg")
            html = self._checkout(root, "html")
            output = root / "output"
            output.mkdir()
            with self.assertRaisesRegex(shared.SharedWorkspaceError, "does not exist"):
                shared.prepare_shared_workspace(output, svg, html)

            link_root = root / "link-svg"
            self._checkout(root, "link-source")
            link_root.mkdir()
            (link_root / "Cargo.toml").symlink_to(root / "link-source/Cargo.toml")
            self._git(link_root, "init", "-q")
            self._git(link_root, "config", "user.email", "fixture@example.invalid")
            self._git(link_root, "config", "user.name", "fixture")
            self._git(link_root, "add", "Cargo.toml")
            self._git(link_root, "commit", "-qm", "symlink")
            with self.assertRaisesRegex(shared.SharedWorkspaceError, "symlinks"):
                shared.prepare_shared_workspace(root / "output-3", link_root, html)

    def test_three_member_workspace_preserves_bridge_snapshot_and_svg_only_patch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = self._checkout(root, "svg")
            html = self._checkout(root, "html")
            bridge = self._checkout(root, "bridge")
            output = root / "output"

            svg_out, html_out, bridge_out = shared.prepare_shared_workspace(
                output, svg, html, bridge=bridge
            )

            self.assertEqual((svg_out, html_out, bridge_out),
                             (output / "svg", output / "html", output / "bridge"))
            root_manifest = (output / "Cargo.toml").read_text()
            self.assertIn('members = ["svg", "html", "bridge"]', root_manifest)
            self.assertIn('katana-svg-engine = { path = "svg" }', root_manifest)
            self.assertNotIn("katana-diagram-bridge = { path", root_manifest)
            self.assertEqual((bridge_out / "src/lib.rs").read_bytes(), (bridge / "src/lib.rs").read_bytes())
            shared.verify_shared_workspace(output, svg, html, bridge=bridge)


if __name__ == "__main__":
    unittest.main()
