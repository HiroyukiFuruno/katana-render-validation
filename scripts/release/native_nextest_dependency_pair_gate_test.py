from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import native_nextest_dependency_pair_gate as gate


class SharedPairBridgeInputsTests(unittest.TestCase):
    def test_bridge_registry_source_uses_bridge_package_name(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            cargo_home = root / "cargo"
            source = cargo_home / "registry/src/index/katana-diagram-bridge-0.1.0"
            source.mkdir(parents=True)
            self.assertEqual(
                gate._registry_directory(source, cargo_home, gate.BRIDGE_PACKAGE)[1].name,
                "katana-diagram-bridge-0.1.0",
            )

    def test_bridge_mode_requires_a_bridge_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            svg = root / "svg"
            html = root / "html"
            svg.mkdir()
            html.mkdir()
            with self.assertRaisesRegex(ValueError, "Bridge checkout"):
                gate.run_pair(
                    svg_repo=svg,
                    html_repo=html,
                    output=root / "out",
                    svg_archive=None,
                    shared_workspace=True,
                    include_bridge=True,
                )


if __name__ == "__main__":
    unittest.main()
