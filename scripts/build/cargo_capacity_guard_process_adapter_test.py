from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

import cargo_capacity_guard_process_adapter as adapter


class ProcessAdapterTests(unittest.TestCase):
    def test_measurement_command_preserves_text_stdout_and_lifecycle_owner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            logs = root / "logs"
            output = adapter.command(
                [sys.executable, "-c", "print('adapter-ok')"],
                text=True,
                cwd=root,
                env={"PATH": os.environ["PATH"]},
                role="metadata",
                log_directory=logs,
            )
            self.assertEqual(output, "adapter-ok\n")
            lifecycle = next(logs.glob("metadata-*/lifecycle.json"))
            self.assertTrue(lifecycle.is_file())


if __name__ == "__main__":
    unittest.main()
