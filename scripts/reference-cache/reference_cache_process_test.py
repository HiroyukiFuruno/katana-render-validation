from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest

from reference_cache import TEMP_MARKER, input_key, reject_symlink_ancestors
from reference_cache_test_support import ReferenceCacheTestCase


LOCK_SCRIPT = Path(__file__).with_name("cache_lock.py")
SCRIPT = Path(__file__).with_name("reference_cache.py")


class ReferenceCacheProcessTests(ReferenceCacheTestCase):
    def test_sigkill_during_materialize_is_recovered_on_retry(self) -> None:
        large_source = Path(self.temp.name) / "large.bin"
        large_source.write_bytes(b"x" * (128 * 1024 * 1024))
        large_inputs = {**self.inputs, "fixture": "large"}
        large_key = input_key(large_inputs)
        operation = {**self.publish_operation(), "key": large_key, "inputs": large_inputs, "files": [{"name": "large.bin", "source": str(large_source)}]}
        self.assertEqual(self.run_owner([operation]).returncode, 0)
        destination = Path(self.temp.name) / "large-materialized"
        materialize = {"op": "materialize", "key": large_key, "inputs": large_inputs, "expectedFiles": ["large.bin"], "destination": str(destination)}
        process = subprocess.Popen([sys.executable, str(SCRIPT), "--root", str(self.root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert process.stdin is not None
        process.stdin.write(json.dumps({"operations": [materialize]}))
        process.stdin.close()
        deadline = time.monotonic() + 10
        temp_path = None
        while time.monotonic() < deadline:
            found = list(destination.parent.glob(f".{destination.name}.cache-*"))
            registry = self.root / ".materialize-runs.json"
            has_identity = registry.is_file() and "temporaryIdentity" in registry.read_text()
            if found and has_identity:
                temp_path = found[0]
                break
            time.sleep(0.01)
        self.assertIsNotNone(temp_path)
        process.kill() if os.name == "nt" else os.kill(process.pid, signal.SIGKILL)
        process.wait(timeout=10)
        process.stdout.close()
        process.stderr.close()
        assert temp_path is not None
        self.assertFalse(destination.exists())
        self.assertTrue(temp_path.exists())
        result = self.run_owner([{"op": "prune", "maxBytes": 10**9, "protectedKeys": [large_key]}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(temp_path.exists())
        result = self.run_owner([materialize])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(destination.joinpath("large.bin").is_file())

    def test_competing_lock_fails_without_waiting(self) -> None:
        self.root.mkdir()
        self.assertEqual(self.run_owner([{"op": "key", "inputs": self.inputs}]).returncode, 0)
        lock = self.root / ".cache.lock"
        holder = subprocess.Popen([sys.executable, str(LOCK_SCRIPT), str(lock)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert holder.stdout is not None
        self.assertEqual(holder.stdout.readline().strip(), "READY")
        started = time.monotonic()
        result = self.run_owner([self.publish_operation()])
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(result.returncode, 75)
        assert holder.stdin is not None
        holder.stdin.close()
        holder.wait(timeout=5)
        holder.stdout.close()
        holder.stderr.close()

    @unittest.skipIf(os.name == "nt", "symlink fixture requires POSIX semantics")
    def test_symlink_entry_is_rejected(self) -> None:
        self.root.mkdir(parents=True)
        self.assertEqual(self.run_owner([{"op": "key", "inputs": self.inputs}]).returncode, 0)
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        self.root.joinpath(self.key).symlink_to(outside, target_is_directory=True)
        result = self.run_owner([self.publish_operation()])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stdout)

    def test_sigkill_releases_lock_and_stale_temp_is_reclaimed(self) -> None:
        self.root.mkdir()
        self.assertEqual(self.run_owner([{"op": "key", "inputs": self.inputs}]).returncode, 0)
        lock = self.root / ".cache.lock"
        holder = subprocess.Popen([sys.executable, str(LOCK_SCRIPT), str(lock)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert holder.stdout is not None
        self.assertEqual(holder.stdout.readline().strip(), "READY")
        holder.kill() if os.name == "nt" else os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=5)
        holder.stdin.close()
        holder.stdout.close()
        holder.stderr.close()
        stale = self.root / f".{self.key}.999999-abc123"
        stale.mkdir()
        stale.joinpath(TEMP_MARKER).write_text(json.dumps({"schema": "katana-reference-cache-entry-v1", "kind": "entry", "root": str(self.root.resolve()), "key": self.key}))
        unrelated = self.root / ".foreign-temp"
        unrelated.mkdir()
        old = time.time() - 7200
        os.utime(stale, (old, old))
        result = self.run_owner([self.publish_operation(), {"op": "prune", "maxBytes": 10**9}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(stale.exists())
        self.assertTrue(unrelated.exists())

    @unittest.skipIf(os.name == "nt", "symlink fixture requires POSIX semantics")
    def test_recovery_rejects_symlinked_destination_ancestors(self) -> None:
        self.root.mkdir()
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        managed_parent = Path(self.temp.name) / "managed-parent"
        managed_parent.mkdir()
        managed_parent.rmdir()
        managed_parent.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            reject_symlink_ancestors(managed_parent)
        self.assertTrue(outside.is_dir())
