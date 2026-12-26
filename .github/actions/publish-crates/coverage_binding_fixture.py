from __future__ import annotations

from pathlib import Path
import tempfile
import unittest



SVG_SHA = "1" * 40
BRIDGE_SHA = "2" * 40
HTML_SHA = "3" * 40
VALIDATION_SHA = "4" * 40
SVG_ARCHIVE = "a" * 64
BRIDGE_ARCHIVE = "b" * 64
VERSION = "0.4.26"
SOURCE = "registry+https://github.com/rust-lang/crates.io-index"


class CoverageFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="coverage-binding-")
        self.root = Path(self.temporary.name).resolve()
        self.receipt = self.root / "coverage.json"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _lock(self, *, include_bridge: bool = True) -> Path:
        rows = [
            f'[[package]]\nname = "katana-svg-engine"\nversion = "{VERSION}"\nsource = "{SOURCE}"\nchecksum = "{SVG_ARCHIVE}"\n',
        ]
        if include_bridge:
            rows.append(
                f'[[package]]\nname = "katana-diagram-bridge"\nversion = "0.1.0"\nsource = "{SOURCE}"\nchecksum = "{BRIDGE_ARCHIVE}"\n'
            )
        path = self.root / "Cargo.lock"
        path.write_text("version = 4\n\n" + "\n".join(rows), encoding="utf8")
        return path

    def _receipt_payload(self, lock_sha: str) -> dict[str, object]:
        return {
            "schema": "krr-svg-html-candidate-coverage-v1",
            "validationCommit": VALIDATION_SHA,
            "ownerCommits": {"svg": SVG_SHA, "bridge": BRIDGE_SHA, "html": HTML_SHA},
            "bridgeArchiveSha256": BRIDGE_ARCHIVE,
            "pair": {
                "schema": "krr-native-dependency-coverage-pair-v1",
                "package": "katana-svg-engine",
                "version": VERSION,
                "archiveSha256": SVG_ARCHIVE,
                "ownerCommit": SVG_SHA,
                "htmlCommit": HTML_SHA,
                "lockSha256": lock_sha,
                "ownerRunId": "11111111-1111-1111-1111-111111111111",
                "dependencyRunId": "22222222-2222-2222-2222-222222222222",
                "sourceSha256": "c" * 64,
                "rustcFactsSha256": "d" * 64,
                "compilation": {"target": "x86_64-unknown-linux-gnu"},
                "lines": {"count": 10, "covered": 10, "percent": 100, "unmeasured": 0},
            },
        }

    def _v2_receipt_payload(self, lock_sha: str) -> dict[str, object]:
        payload = self._receipt_payload(lock_sha)
        pair = dict(payload["pair"])
        pair.pop("ownerRunId")
        pair.pop("dependencyRunId")
        pair.update({
            "schema": "krr-native-shared-dependency-coverage-v2",
            "runId": "11111111-1111-1111-1111-111111111111",
            "suiteCounts": {"katana-svg-engine": 12, "katana-render-html": 84},
            "sharedLockSha256": "e" * 64,
            "dependencyGraphSha256": "f" * 64,
        })
        payload["schema"] = "krr-svg-html-candidate-coverage-v2"
        payload["pair"] = pair
        return payload
