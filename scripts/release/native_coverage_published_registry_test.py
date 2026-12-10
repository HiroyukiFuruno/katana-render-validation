from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from native_coverage_dependency_source import CRATES_IO_SOURCE
from native_coverage_published_registry import PublishedRegistryError, stage_published_dependencies


PACKAGE = "katana-svg-engine"
VERSION = "0.4.26"
ARCHIVE = b"published-crate-fixture"
CHECKSUM = hashlib.sha256(ARCHIVE).hexdigest()
INDEX_LINE = json.dumps({"name": PACKAGE, "vers": VERSION, "cksum": CHECKSUM,
                         "deps": [], "features": {}, "links": None,
                         "rust_version": "1.96.0", "yanked": False},
                        separators=(",", ":")).encode() + b"\n"


class PublishedRegistryTest(unittest.TestCase):
    def _lock(self, root: Path, name: str, *, source: str | None = CRATES_IO_SOURCE,
              checksum: str | None = CHECKSUM) -> Path:
        lock = root / name
        package = {"name": PACKAGE, "version": VERSION, "source": source}
        if checksum is not None:
            package["checksum"] = checksum
        lock.write_text("version = 4\n\n" + "[[package]]\n" +
                        "name = \"katana-svg-engine\"\nversion = \"0.4.26\"\n" +
                        (f"source = \"{source}\"\n" if source is not None else "") +
                        (f"checksum = \"{checksum}\"\n" if checksum is not None else ""), encoding="utf8")
        return lock

    def test_stages_official_index_and_archive_from_multiple_locks(self) -> None:
        with tempfile.TemporaryDirectory(prefix="published-registry-") as temporary:
            root = Path(temporary).resolve()
            first = self._lock(root, "first.lock")
            second = self._lock(root, "second.lock")
            calls: list[str] = []

            def download(request: object, timeout: int) -> object:
                url = request.full_url
                calls.append(url)
                return _Response(INDEX_LINE if "index.crates.io" in url else ARCHIVE)

            registry = root / "registry"
            with patch("native_coverage_published_registry.urlopen", side_effect=download):
                result = stage_published_dependencies(registry, (first, second), frozenset())
            self.assertEqual(result["count"], 1)
            self.assertEqual(len(result["lockfiles"]), 2)
            self.assertEqual(len(calls), 2)
            self.assertEqual(
                (registry / "index/ka/ta/katana-svg-engine").read_bytes(), INDEX_LINE,
            )
            self.assertEqual(
                (registry / "katana-svg-engine-0.4.26.crate").read_bytes(), ARCHIVE,
            )

    def test_candidates_are_excluded_but_git_sources_and_checksum_conflicts_reject(self) -> None:
        with tempfile.TemporaryDirectory(prefix="published-registry-") as temporary:
            root = Path(temporary).resolve()
            lock = self._lock(root, "candidate.lock")
            registry = root / "registry"
            with patch("native_coverage_published_registry.urlopen") as download:
                result = stage_published_dependencies(registry, (lock,), frozenset({(PACKAGE, VERSION)}))
            self.assertEqual(result["count"], 0)
            download.assert_not_called()
            self._lock(root, "git.lock", source="git+https://example.invalid/repo", checksum=None)
            with self.assertRaisesRegex(PublishedRegistryError, "outside crates.io"):
                stage_published_dependencies(root / "git-registry", (root / "git.lock",), frozenset())
            conflicting = self._lock(root, "conflicting.lock", checksum="a" * 64)
            with self.assertRaisesRegex(PublishedRegistryError, "checksum differs"):
                stage_published_dependencies(root / "conflicting-registry", (lock, conflicting), frozenset())

    def test_preserves_all_locked_versions_in_a_single_lowercase_index(self) -> None:
        with tempfile.TemporaryDirectory(prefix="published-registry-") as temporary:
            root = Path(temporary).resolve()
            lock = self._lock(root, "first.lock")
            original = lock.read_text()
            version = "0.4.25+upstream.1"
            other = root / "other.lock"
            other.write_text(original.replace(VERSION, version))
            rows = INDEX_LINE + INDEX_LINE.replace(VERSION.encode(), version.encode())
            responses = [_Response(rows), _Response(ARCHIVE), _Response(ARCHIVE)]
            registry = root / "registry"
            with patch("native_coverage_published_registry.urlopen", side_effect=responses):
                result = stage_published_dependencies(registry, (lock, other), frozenset())
            self.assertEqual(result["count"], 2)
            index = registry / "index/ka/ta/katana-svg-engine"
            self.assertEqual([json.loads(line)["vers"] for line in index.read_bytes().splitlines()],
                             [version, VERSION])
            self.assertEqual((registry / f"{PACKAGE}-{version}.crate").read_bytes(), ARCHIVE)

    def test_failed_download_leaves_no_registry_snapshot(self) -> None:
        with tempfile.TemporaryDirectory(prefix="published-registry-") as temporary:
            root = Path(temporary).resolve()
            lock = self._lock(root, "failed.lock")
            registry = root / "registry"
            with patch("native_coverage_published_registry.urlopen", side_effect=[_Response(INDEX_LINE), OSError("offline")]):
                with self.assertRaisesRegex(PublishedRegistryError, "download failed"):
                    stage_published_dependencies(registry, (lock,), frozenset())
            self.assertFalse(registry.exists())
            self.assertEqual(list(root.glob(".registry-*")), [])


class _Response:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        result, self.body = self.body, b""
        return result


if __name__ == "__main__":
    unittest.main()
