from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from reference_cache_test_support import ReferenceCacheTestCase


SCRIPT = Path(__file__).with_name("reference_cache.py")


class ReferenceCachePruneSafetyTests(ReferenceCacheTestCase):
    def test_sigkill_partial_prune_is_recovered_on_next_prune(self) -> None:
        names = [f"artifact-{index:05d}.bin" for index in range(5000)]
        operation = self.publish_operation()
        operation["files"] = [{"name": name, "source": str(self.source)} for name in names]
        self.assertEqual(self.run_owner([operation]).returncode, 0)
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--root", str(self.root)],
            text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        assert process.stdin is not None
        process.stdin.write(json.dumps({"operations": [{"op": "prune", "maxBytes": 0}]}))
        process.stdin.close()
        entry = self.root / self.key
        interrupted = False
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and process.poll() is None:
            journal = self.root / ".reference-cache-retention.json"
            if journal.exists() and entry.exists():
                remaining = sum(1 for child in entry.iterdir() if child.name != ".complete.json")
                if 0 < remaining < len(names):
                    os.kill(process.pid, signal.SIGKILL)
                    interrupted = True
                    break
        process.wait(timeout=10)
        process.stdout.close()
        process.stderr.close()
        self.assertTrue(interrupted, "prune did not expose a partial deletion state")
        result = self.run_owner([{"op": "prune", "maxBytes": 0}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(entry.exists())
        self.assertFalse((self.root / ".reference-cache-retention.json").exists())


if __name__ == "__main__":
    import unittest

    unittest.main()
