from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from reference_cache import input_key


SCRIPT = Path(__file__).with_name("reference_cache.py")


class ReferenceCacheTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "cache"
        self.source = Path(self.temp.name) / "fixture.png"
        self.source.write_bytes(b"reference image")
        self.inputs = {
            "renderer": "drawio",
            "fixture": "basic/a",
            "slot": {"renderer": "drawio", "fixture": "basic/a", "environment": "mac-arm64"},
            "fixtureSha256": "a" * 64,
            "inventorySha256": "b" * 64,
            "assets": {"drawio": "c" * 64},
            "environment": {"browser": "d" * 64},
        }
        self.key = input_key(self.inputs)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_owner(self, operations: list[dict[str, object]]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root)],
            input=json.dumps({"operations": operations}),
            text=True,
            capture_output=True,
            timeout=10,
        )

    def publish_operation(self) -> dict[str, object]:
        return {
            "op": "publish",
            "key": self.key,
            "inputs": self.inputs,
            "files": [{"name": "a.png", "source": str(self.source)}],
            "protectedKeys": [],
        }
