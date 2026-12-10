from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import native_coverage_candidate_workflow as workflow


class CandidateBridgeInputsTests(unittest.TestCase):
    def test_candidate_version_rejects_a_foreign_owner_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "Cargo.toml"
            manifest.write_text(
                "[package]\nname = 'katana-render-html'\nversion = '0.4.26'\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "katana-diagram-bridge"):
                workflow._candidate_version(manifest.parent, workflow.BRIDGE)


if __name__ == "__main__":
    unittest.main()
