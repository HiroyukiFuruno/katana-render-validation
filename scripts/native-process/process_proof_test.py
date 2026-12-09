from __future__ import annotations

import json
import sys
import tempfile
import unittest
from typing import get_type_hints
from pathlib import Path


import process_proof


class ProcessProofTests(unittest.TestCase):
    def test_worker_callback_annotations_resolve(self) -> None:
        annotations = get_type_hints(process_proof._measurement_command)
        self.assertIn("worker_environment_projection", annotations)
        self.assertIn("worker_runtime_identity", annotations)

    def test_lifecycle_serialization_matches_the_original_wire_bytes(self) -> None:
        self.assertEqual(process_proof.encoded({"marker": "日本語"}), b'{"marker":"\\u65e5\\u672c\\u8a9e"}')

    def test_child_exit_preserves_channels_and_lifecycle_ownership(self) -> None:
        with tempfile.TemporaryDirectory(prefix="krr-process-proof-") as temporary:
            root = Path(temporary)
            completed = process_proof._measurement_command(
                [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'out'); sys.stderr.buffer.write(b'err')"],
                role="metadata", log_directory=root, env={"PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(completed.stdout, b"out")
            self.assertEqual(completed.stderr, b"err")
            lifecycle_path = next(root.glob("metadata-*/lifecycle.json"))
            lifecycle = json.loads(lifecycle_path.read_text())
            self.assertEqual(lifecycle["schema"], "krr-performance-command-lifecycle-v1")
            self.assertTrue(lifecycle["groupClosed"])
            self.assertTrue(lifecycle["rawFdsClosed"])
            identity = lifecycle["identity"]
            self.assertEqual(identity["sessionId"], identity["pid"])
            self.assertEqual(identity["processGroupId"], identity["pid"])
            self.assertFalse(process_proof._measurement_group_exists(identity["pid"]))
            self.assertIsNone(lifecycle["failure"])
            self.assertIsNone(lifecycle["cleanupFailure"])

    def test_native_cli_binds_group_raw_channels_and_exit_to_evidence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="krr-process-proof-native-") as temporary:
            root = Path(temporary)
            environment = {"PATH": "/usr/bin:/bin"}
            evidence = process_proof.observe_native_cli_command(
                [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'cli-out'); sys.stderr.buffer.write(b'cli-err')"],
                role="metadata", log_directory=root / "logs", cwd=root, env=environment,
                attempt_token="a" * 64, label="synthetic-native", check=True,
            )
            self.assertEqual(evidence.observation["actualExit"], 0)
            self.assertEqual(evidence.observation["label"], "synthetic-native")
            self.assertEqual(evidence.observation["stdout"]["size"], len(b"cli-out"))
            self.assertEqual(evidence.observation["stderr"]["size"], len(b"cli-err"))
            lifecycle = json.loads(Path(evidence.lifecycle["path"]).read_text())
            self.assertTrue(lifecycle["groupClosed"])
            self.assertTrue(lifecycle["rawFdsClosed"])
            self.assertEqual(lifecycle["nativeRawFdClosure"]["holders"], [])
            self.assertTrue(lifecycle["nativeRawFdClosure"]["reaped"])


if __name__ == "__main__":
    unittest.main()
