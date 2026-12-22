from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch
from cargo_capacity_guard_debug_object_ownership import DebugObjectOwnership, debug_object_paths
from cargo_capacity_guard_debug_fixture import DebugObjectFixture, _macho, _symtab


class ArchiveSnapshotTests(DebugObjectFixture):
    def test_capture_archives_tool_and_source_pins_are_verified(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "archive reader is unavailable"):
            self.proof().capture_archives(
                self.census(), (), (frozenset({self.archive}),)
            )
        source = self.root / "source-pin"
        source.write_bytes(b"stable")

        def check_source() -> None:
            if source.read_bytes() != b"stable":
                raise RuntimeError("source input changed")

        def query(argv: list[str]) -> str:
            return "member.o\n" if argv[-2] == "-t" else _symtab()

        proof = DebugObjectOwnership(
            self.target,
            self.tool_pin,
            query,
            check_source,
            archive_tool=self.archive_tool_pin,
        )
        candidate = self.deps / "libsource.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        group = frozenset({candidate})
        proof.capture_archives(self.census(), (), (group,))
        source.write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "source input changed"):
            proof.verify()

        proof = self.archive_proof()
        candidate = self.deps / "libtool-pin.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        proof.capture_archives(self.census(), (), (frozenset({candidate}),))
        self.archive_tool.write_bytes(b"changed archive reader")
        with self.assertRaisesRegex(RuntimeError, "LLVM tool changed"):
            proof.verify()

    def test_capture_archives_pins_missing_archive_and_literal_pair(self) -> None:
        candidate = self.deps / "libunrelated.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        missing = self.deps / "missing-consumer.a"
        literal = Path(f"{missing}(member.o)")

        def query(argv: list[str]) -> str:
            if argv[-2] == "-t":
                return "member.o\n"
            return _symtab(str(literal))

        proof = self.archive_proof(query)
        group = frozenset({candidate})
        self.assertEqual(proof.capture_archives(self.census(), (), (group,)), group)
        snapshot = proof.snapshot
        self.assertIsNotNone(snapshot)
        if snapshot is None:
            self.fail("archive snapshot did not activate")
        self.assertTrue({missing, literal}.issubset(snapshot.missing))
        self.assertIn(
            (self.endpoint, missing, "member.o", literal), snapshot.archive_references
        )
        missing.write_bytes(b"appeared")
        with self.assertRaisesRegex(RuntimeError, "previously missing input appeared"):
            proof.verify()

    def test_archive_snapshot_rejects_unexpected_namespace_entry(self) -> None:
        candidate = self.deps / "libnamespace.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        proof = self.archive_proof()
        proof.capture_archives(self.census(), (), (frozenset({candidate}),))
        (self.deps / "unexpected-entry").write_bytes(b"namespace drift")
        with self.assertRaisesRegex(RuntimeError, "namespace changed"):
            proof.verify()

    def test_external_thin_archive_and_dangling_alias_fail_closed(self) -> None:
        thin = self.root / "external.a"
        thin.write_bytes(b"!<thin>\n")
        proof = self.proof(lambda _: _symtab(str(thin) + "(member.o)"))
        with self.assertRaisesRegex(RuntimeError, "not a full archive"):
            self.capture(proof)
        alias = self.root / "alias.o"
        alias.symlink_to(self.root / "missing.o")
        with self.assertRaisesRegex(RuntimeError, "untracked alias"):
            debug_object_paths(_symtab(str(alias)))

    def test_missing_target_archive_and_literal_are_pinned_against_reappearance(
        self,
    ) -> None:
        archive = self.deps / "missing.a"
        literal = self.deps / "missing.a(member.o)"
        for revived in (archive, literal):
            proof = self.proof(lambda _: _symtab(str(literal)))
            self.capture(proof)
            self.assertIsNotNone(proof.snapshot)
            if proof.snapshot is None:
                self.fail("finite proof did not activate")
            self.assertTrue({archive, literal}.issubset(proof.snapshot.missing))
            revived.write_bytes(_macho(1))
            with self.assertRaisesRegex(
                RuntimeError, "previously missing input appeared"
            ):
                proof.verify()
            revived.unlink()

    def test_missing_archive_rejects_existing_or_symlink_literal_fallback(self) -> None:
        literal = self.deps / "missing.a(member.o)"
        literal.write_bytes(_macho(1))
        with self.assertRaisesRegex(RuntimeError, "literal fallback exists"):
            self.capture(self.proof(lambda _: _symtab(str(literal))))
        literal.unlink()
        literal.symlink_to(self.object)
        with self.assertRaises(RuntimeError):
            self.capture(self.proof(lambda _: _symtab(str(literal))))

    def test_missing_external_archive_and_permission_errors_fail_closed(self) -> None:
        literal = self.root / "missing.a(member.o)"
        with self.assertRaisesRegex(RuntimeError, "missing archive is outside target"):
            self.capture(self.proof(lambda _: _symtab(str(literal))))
        archive = self.deps / "missing.a"
        literal = self.deps / "missing.a(member.o)"
        lstat = Path.lstat

        def denied(path: Path) -> os.stat_result:
            if path == archive:
                raise PermissionError("archive unreadable")
            return lstat(path)

        with patch.object(Path, "lstat", denied), self.assertRaises(PermissionError):
            self.capture(self.proof(lambda _: _symtab(str(literal))))

    def test_missing_archive_noncanonical_literal_fallback_fails_closed(self) -> None:
        literal = str(self.deps / "missing.a") + "(member/../../outside.o)"
        with self.assertRaisesRegex(RuntimeError, "literal is not canonical"):
            self.capture(self.proof(lambda _: _symtab(literal)))
