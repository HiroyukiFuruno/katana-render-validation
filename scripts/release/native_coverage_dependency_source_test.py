from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from native_coverage_dependency_source import (
    CRATES_IO_SOURCE,
    DependencySourceError,
    verify_dependency_source,
)


class DependencySourceTest(unittest.TestCase):
    package = "katana-svg-engine"
    version = "0.4.26"
    commit = "a" * 40

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name).resolve()
        self.owner = root / "owner"
        self.extraction = root / "extraction"
        self.archive = root / "input.crate"
        self.lockfile = root / "Cargo.lock"
        self.files = {
            ".cargo_vcs_info.json": json.dumps({"git": {"sha1": self.commit}, "path_in_vcs": ""}).encode(),
            "Cargo.toml": b"normalized package manifest",
            "Cargo.toml.orig": b"owner package manifest",
            "Cargo.lock": b"normalized lock",
            "src/lib.rs": b"pub fn render() {}",
            "fonts/approved.ttf": b"font bytes included by the renderer",
        }
        for name, data in self.files.items():
            self.write(self.extraction, name, data)
        for name in ("src/lib.rs", "fonts/approved.ttf"):
            self.write(self.owner, name, self.files[name])
        self.write(self.owner, "Cargo.toml", self.files["Cargo.toml.orig"])
        self.write(self.owner, "Cargo.lock", b"owner workspace lock")
        self.write(self.extraction, ".cargo-ok", b"registry extraction metadata")
        self.pack()

    def write(self, root: Path, name: str, data: bytes) -> None:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def pack(self, extra: str | None = None) -> None:
        prefix = f"{self.package}-{self.version}"
        with tarfile.open(self.archive, "w:gz") as archive:
            members = [(f"{prefix}/{name}", data) for name, data in self.files.items()]
            if extra is not None:
                members.append((f"{prefix}/{extra}", b"duplicate or outside"))
            for name, data in members:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        self.digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.lockfile.write_text(
            f'[[package]]\nname = "{self.package}"\nversion = "{self.version}"\n'
            f'source = "{CRATES_IO_SOURCE}"\nchecksum = "{self.digest}"\n', encoding="utf8",
        )

    def verify(self, owner_commit: str = commit):
        return verify_dependency_source(
            package=self.package, version=self.version, owner_commit=owner_commit,
            archive=self.archive, lockfile=self.lockfile, owner_root=self.owner, dependency_root=self.extraction,
        )

    def test_checks_actual_bytes_and_allows_cargo_normalization(self) -> None:
        result = self.verify()
        self.assertEqual(result.archive_sha256, self.digest)
        self.assertEqual(result.owner_commit, self.commit)
        self.assertEqual(result.rust_sources, ("src/lib.rs",))
        self.assertEqual(result.source_sha256, self.verify().source_sha256)

    def test_rejects_git_instead_of_crates_io_and_a_changed_archive(self) -> None:
        self.lockfile.write_text(self.lockfile.read_text().replace(CRATES_IO_SOURCE, "git+https://example.invalid"))
        with self.assertRaisesRegex(DependencySourceError, "does not uniquely resolve"):
            self.verify()
        self.pack()
        with self.archive.open("ab") as output:
            output.write(b"different archive")
        with self.assertRaisesRegex(DependencySourceError, "does not match Cargo.lock"):
            self.verify()

    def test_rejects_mismatched_owner_revision(self) -> None:
        with self.assertRaisesRegex(DependencySourceError, "revision differs"):
            self.verify(owner_commit="b" * 40)

    def test_rejects_modified_embedded_asset_in_the_owner(self) -> None:
        self.write(self.owner, "fonts/approved.ttf", b"different bytes")
        with self.assertRaisesRegex(DependencySourceError, "coverage owner source differs: fonts/approved.ttf"):
            self.verify()

    def test_rejects_extra_and_modified_extracted_source(self) -> None:
        self.write(self.extraction, "src/extra.rs", b"not a packaged source")
        with self.assertRaisesRegex(DependencySourceError, "inventory differs"):
            self.verify()
        (self.extraction / "src/extra.rs").unlink()
        self.write(self.extraction, "src/lib.rs", b"not the distributed code")
        with self.assertRaisesRegex(DependencySourceError, "extracted crate source differs: src/lib.rs"):
            self.verify()

    def test_rejects_duplicate_archive_members_or_traversal(self) -> None:
        for name in ("src/lib.rs", "../outside.rs"):
            with self.subTest(name=name):
                self.pack(extra=name)
                with self.assertRaisesRegex(DependencySourceError, "unsafe or duplicate"):
                    self.verify()


if __name__ == "__main__":
    unittest.main()
