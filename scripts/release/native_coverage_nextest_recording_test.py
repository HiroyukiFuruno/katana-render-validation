from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

import native_coverage_nextest_recording as recording


class NextestRecordingTests(unittest.TestCase):
    run_id = str(uuid.uuid4())

    def create(self, *, suite_count: int = 1, parent: str | None = None, status: str = "completed") -> tuple[Path, Path, str]:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        target = root / "target" / "llvm-cov-target"
        target.mkdir(parents=True)
        binary = target / "debug" / "deps" / "suite"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"real binary")
        manifest = {"format-version": {"major": 1, "minor": 0}, "run": {
            "run-id": self.run_id, "store-format-version": 2, "store-format-minor-version": 1,
            "nextest-version": "0.9.148", "started-at": "", "last-written-at": "", "duration-secs": 0,
            "cli-args": [], "build-scope-args": [], "env-vars": {}, "parent-run-id": parent, "sizes": {},
            "status": {"status": status, "initial-run-count": suite_count, "passed": suite_count, "failed": 0, "exit-code": 0},
        }}
        manifest_bytes = json.dumps(manifest).encode()
        suites = []
        for index in range(suite_count):
            suites.append({"binary-id": f"suite-{index}", "binary-path": str(binary), "testcases": {
                "one": {"filter-match": {"status": "matches"}},
                "two": {"filter-match": {"status": "mismatch"}},
            }})
        inner = root / "store.zip"
        with zipfile.ZipFile(inner, "w") as archive:
            listing = {"rust-build-meta": {"target-directory": str(target)},
                       "rust-suites": {suite["binary-id"]: suite for suite in suites}}
            archive.writestr("meta/test-list.json", json.dumps(listing))
        store = root / "recording.zip"
        with zipfile.ZipFile(store, "w") as archive:
            archive.writestr("manifest.json", manifest_bytes)
            archive.writestr("store.zip", inner.read_bytes())
        return store, target, hashlib.sha256(store.read_bytes()).hexdigest()

    def test_reads_one_matching_suite_and_canonical_binary(self) -> None:
        store, target, digest = self.create()
        result = recording.read_recording(store, digest, self.run_id, target)
        self.assertEqual(result["matchedTests"], 1)

    def test_rejects_parent_retry(self) -> None:
        store, target, digest = self.create(parent=str(uuid.uuid4()))
        with self.assertRaisesRegex(recording.NextestRecordingError, "retry"):
            recording.read_recording(store, digest, self.run_id, target)

    def test_rejects_ambiguous_matching_suites(self) -> None:
        store, target, digest = self.create(suite_count=2)
        with self.assertRaisesRegex(recording.NextestRecordingError, "duplicate Nextest binary identity"):
            recording.read_recording(store, digest, self.run_id, target)

    def test_rejects_unknown_filter_status(self) -> None:
        store, target, digest = self.create()
        root = store.parent
        with zipfile.ZipFile(store, "r") as original:
            manifest = original.read("manifest.json")
        inner = root / "mutated-store.zip"
        with zipfile.ZipFile(inner, "w") as archive:
            listing = {"rust-build-meta": {"target-directory": str(target)}, "rust-suites": {
                "x": {"binary-id": "x", "binary-path": "/bad",
                      "testcases": {"case": {"filter-match": {"status": "unknown"}}}},
            }}
            archive.writestr("meta/test-list.json", json.dumps(listing))
        with zipfile.ZipFile(store, "w") as archive:
            archive.writestr("manifest.json", manifest)
            archive.writestr("store.zip", inner.read_bytes())
        digest = hashlib.sha256(store.read_bytes()).hexdigest()
        with self.assertRaisesRegex(recording.NextestRecordingError, "filter-match"):
            recording.read_recording(store, digest, self.run_id, target)

    def test_rejects_binary_outside_target(self) -> None:
        store, target, digest = self.create()
        root = store.parent
        outside = target.parent / "outside"
        outside.write_bytes(b"outside")
        with zipfile.ZipFile(store, "r") as original:
            manifest = original.read("manifest.json")
        inner = root / "mutated-store.zip"
        with zipfile.ZipFile(inner, "w") as archive:
            listing = {"rust-build-meta": {"target-directory": str(target)}, "rust-suites": {
                "x": {"binary-id": "x", "binary-path": str(outside),
                      "testcases": {"case": {"filter-match": {"status": "matches"}}}},
            }}
            archive.writestr("meta/test-list.json", json.dumps(listing))
        with zipfile.ZipFile(store, "w") as archive:
            archive.writestr("manifest.json", manifest)
            archive.writestr("store.zip", inner.read_bytes())
        digest = hashlib.sha256(store.read_bytes()).hexdigest()
        with self.assertRaisesRegex(recording.NextestRecordingError, "outside"):
            recording.read_recording(store, digest, self.run_id, target)

    def test_rejects_a_different_coverage_target(self) -> None:
        store, target, digest = self.create()
        with self.assertRaisesRegex(recording.NextestRecordingError, "target directory differs"):
            recording.read_recording(store, digest, self.run_id, target.parent)


if __name__ == "__main__":
    unittest.main()
