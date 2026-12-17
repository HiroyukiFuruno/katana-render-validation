from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from reference_cache import COMPLETE, input_key
from cache_retention import _recover_pending
from cache_retention_journal import reserve
from cache_types import CacheInputError


SCRIPT = Path(__file__).with_name("reference_cache.py")


class ReferenceCacheSafetyRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "cache"
        self.source = Path(self.temp.name) / "reference.png"
        self.source.write_bytes(b"reference")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_owner(
        self, operations: list[dict[str, object]], protected: list[Path] | None = None
    ) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        if protected is not None:
            environment["CARGO_CAPACITY_PROTECTED_REFS"] = json.dumps(
                [str(path.resolve()) for path in protected]
            )
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root)],
            input=json.dumps({"operations": operations}),
            text=True,
            capture_output=True,
            env=environment,
            timeout=10,
        )

    def inputs(self, digest: str) -> dict[str, object]:
        return {
            "renderer": "drawio",
            "fixture": "basic/example",
            "slot": {"renderer": "drawio", "fixture": "basic", "environment": "test"},
            "fixtureSha256": digest,
            "environment": {"browser": "browser-digest"},
        }

    def publish(self, values: dict[str, object]) -> dict[str, object]:
        return {
            "op": "publish",
            "key": input_key(values),
            "inputs": values,
            "files": [{"name": "reference.png", "source": str(self.source)}],
            "protectedKeys": [],
        }

    def test_physical_protected_reference_survives_retain(self) -> None:
        first_inputs = self.inputs("a" * 64)
        second_inputs = self.inputs("b" * 64)
        first_key = input_key(first_inputs)
        second_key = input_key(second_inputs)
        self.assertEqual(self.run_owner([self.publish(first_inputs)]).returncode, 0)
        second_publish = self.publish(second_inputs)
        second_publish["protectedKeys"] = [first_key]
        self.assertEqual(self.run_owner([second_publish]).returncode, 0)

        result = self.run_owner(
            [{
                "op": "retain",
                "slot": first_inputs["slot"],
                "currentKey": second_key,
                "protectedKeys": [],
            }],
            protected=[self.root / first_key],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.root.joinpath(first_key, COMPLETE).is_file())

    def test_publish_validation_failure_leaves_no_unmanaged_entry(self) -> None:
        values = self.inputs("c" * 64)
        key = input_key(values)
        protected_path = Path(self.temp.name) / "protected-output"
        protected_path.write_bytes(b"held")
        result = self.run_owner([self.publish(values)], protected=[protected_path])
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.root.joinpath(key).exists())
    def test_protected_reference_failure_preserves_existing_entry(self) -> None:
        values = self.inputs("protected-existing".ljust(64, "a")[:64])
        key = input_key(values)
        self.assertEqual(self.run_owner([self.publish(values)]).returncode, 0)
        entry = self.root / key / "reference.png"
        original = entry.read_bytes()
        protected_path = Path(self.temp.name) / "protected-output"
        protected_path.write_bytes(b"held")
        result = self.run_owner([self.publish(values)], protected=[protected_path])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(entry.read_bytes(), original)
        self.assertTrue((self.root / key).is_dir())
    def test_protected_corrupt_entry_is_not_replaced(self) -> None:
        values = self.inputs("d" * 64)
        key = input_key(values)
        self.assertEqual(self.run_owner([self.publish(values)]).returncode, 0)
        entry_file = self.root.joinpath(key, "reference.png")
        entry_file.write_bytes(b"corrupt-existing-entry")
        before_bytes = entry_file.read_bytes()
        before_inode = entry_file.stat().st_ino
        result = self.run_owner([self.publish(values)], protected=[self.root / key])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(entry_file.read_bytes(), before_bytes)
        self.assertEqual(entry_file.stat().st_ino, before_inode)

    def test_retain_recovers_partial_removal_and_respects_new_protection(self) -> None:
        first_inputs = self.inputs("e" * 64)
        second_inputs = self.inputs("f" * 64)
        first_key = input_key(first_inputs)
        second_key = input_key(second_inputs)
        names = [f"artifact-{index:05d}.bin" for index in range(5000)]
        bulk = self.publish(first_inputs)
        bulk["files"] = [{"name": name, "source": str(self.source)} for name in names]
        self.assertEqual(self.run_owner([bulk, self.publish(second_inputs)]).returncode, 0)
        unreserved = self.root / ("a" * 64)
        unreserved.mkdir()
        unreserved.joinpath("keep.txt").write_bytes(b"keep")
        operation = {
            "operations": [{
                "op": "retain",
                "slot": first_inputs["slot"],
                "currentKey": second_key,
                "protectedKeys": [],
            }]
        }
        environment = os.environ.copy()
        environment.pop("CARGO_CAPACITY_PROTECTED_REFS", None)
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--root", str(self.root)],
            text=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment,
        )
        assert process.stdin is not None
        process.stdin.write(json.dumps(operation))
        process.stdin.close()
        old_entry = self.root / first_key
        interrupted = False
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and process.poll() is None:
            if (self.root / ".reference-cache-retention.json").exists() and old_entry.exists():
                remaining = sum(1 for child in old_entry.iterdir() if child.name != ".complete.json")
                if 0 < remaining < len(names):
                    os.kill(process.pid, signal.SIGKILL)
                    interrupted = True
                    break
        process.wait(timeout=10)
        process.stdout.close()
        process.stderr.close()
        self.assertTrue(interrupted, "retain did not expose a partial deletion state")
        protected = self.root / first_key
        result = self.run_owner(
            [{"op": "retain", "slot": first_inputs["slot"], "currentKey": second_key}],
            protected=[protected],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(protected.exists())
        self.assertTrue(unreserved.joinpath("keep.txt").is_file())
        result = self.run_owner(
            [{"op": "retain", "slot": first_inputs["slot"], "currentKey": second_key}],
            protected=[],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(protected.exists())
        self.assertFalse((self.root / ".reference-cache-retention.json").exists())
        self.assertTrue(unreserved.joinpath("keep.txt").is_file())

    def test_pending_recovery_rejects_replaced_unmanaged_directory(self) -> None:
        key = "a" * 64
        original = self.root / key
        self.root.mkdir()
        original.mkdir()
        original.joinpath("owned.txt").write_bytes(b"owned")
        reserve(self.root, [original])
        original.rename(self.root / "moved-original")
        replacement = self.root / key
        replacement.mkdir()
        replacement.joinpath("unmanaged.txt").write_bytes(b"keep")
        with self.assertRaises(CacheInputError):
            _recover_pending(self.root, set())
        self.assertTrue(replacement.joinpath("unmanaged.txt").is_file())


if __name__ == "__main__":
    unittest.main()
