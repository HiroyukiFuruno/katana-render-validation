from __future__ import annotations

import os
from pathlib import Path
from cargo_capacity_guard_build_script_ownership import file_stamp
from cargo_capacity_guard_debug_fixture import DebugObjectFixture, _macho, _symtab


class ArchiveAdmissionTests(DebugObjectFixture):
    def test_capture_archives_admits_only_unconsumed_rlib_and_owned_unlink(
        self,
    ) -> None:
        candidate = self.deps / "libunconsumed.rlib"
        candidate.write_bytes(self.archive.read_bytes())

        def consumed_query(argv: list[str]) -> str:
            return (
                _symtab(f"{self.archive}(member.o)")
                if "--symtab" in argv
                else "member.o\n"
            )

        proof = self.archive_proof(consumed_query)
        files = self.census()
        group = frozenset({candidate})
        self.assertEqual(
            proof.capture_archives(files, (self.endpoint,), (group,)), group
        )
        snapshot = proof.snapshot
        self.assertIsNotNone(snapshot)
        if snapshot is None:
            self.fail("archive consumer snapshot did not activate")
        self.assertEqual(snapshot.archive_groups, (group,))
        self.assertEqual(
            dict(snapshot.archives)[candidate], file_stamp(candidate.lstat())
        )
        self.assertIn(
            (
                self.endpoint,
                self.archive,
                "member.o",
                Path(f"{self.archive}(member.o)"),
            ),
            snapshot.archive_references,
        )
        self.assertIn(self.archive, dict(snapshot.retained))
        self.assertNotIn(candidate, dict(snapshot.retained))
        proof.validate_selection(group)
        candidate.unlink()
        proof.record_owned_unlink(candidate)
        proof.verify()
        self.assertIn(candidate, proof.absent)

    def test_capture_archives_rejects_any_linked_archive_alias(self) -> None:
        candidate = self.deps / "liblinked.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        alias = self.deps / "liblinked-alias.rlib"
        os.link(candidate, alias)

        def query(argv: list[str]) -> str:
            if "--symtab" in argv:
                return _symtab(f"{alias}(member.o)")
            return "member.o\n"

        proof = self.archive_proof(query)
        group = frozenset({candidate, alias})
        self.assertEqual(
            proof.capture_archives(self.census(), (), (group,)), frozenset()
        )
        self.assertIsNone(proof.snapshot)

    def test_capture_archives_requires_complete_exact_group_selection(self) -> None:
        candidate = self.deps / "libalias.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        alias = self.deps / "libalias-copy.rlib"
        os.link(candidate, alias)
        group = frozenset({candidate, alias})
        proof = self.archive_proof()
        self.assertEqual(proof.capture_archives(self.census(), (), (group,)), group)
        with self.assertRaisesRegex(RuntimeError, "complete archive groups"):
            proof.validate_selection(frozenset({candidate}))
        proof.validate_selection(group)
        candidate.unlink()
        with self.assertRaisesRegex(
            RuntimeError, "transition is missing or unexpected"
        ):
            proof.record_owned_unlink(candidate)
        proof.record_owned_unlink(candidate, file_stamp(alias.lstat()))
        proof.verify()
        alias.unlink()
        proof.record_owned_unlink(alias)
        proof.verify()

    def test_capture_archives_rejects_candidate_type_and_incomplete_alias_closure(
        self,
    ) -> None:
        for suffix in (".a", ".dylib", ".o"):
            candidate = self.deps / f"unowned{suffix}"
            candidate.write_bytes(b"!<arch>\n" if suffix == ".a" else _macho(1))
            with (
                self.subTest(suffix=suffix),
                self.assertRaisesRegex(RuntimeError, "rlib ownership"),
            ):
                self.archive_proof().capture_archives(
                    self.census(), (), (frozenset({candidate}),)
                )
        candidate = self.deps / "libexternal-alias.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        external = self.root / "external-alias.rlib"
        os.link(candidate, external)
        with self.assertRaisesRegex(RuntimeError, "alias closure"):
            self.archive_proof().capture_archives(
                self.census(), (), (frozenset({candidate}),)
            )

    def test_capture_archives_rejects_missing_protected_and_nonmatching_member(
        self,
    ) -> None:
        candidate = self.deps / "libcandidate.rlib"
        candidate.write_bytes(self.archive.read_bytes())
        group = frozenset({candidate})
        proof = self.archive_proof()
        with self.assertRaisesRegex(RuntimeError, "census is incomplete"):
            proof.capture_archives(
                self.census(), (), (frozenset({self.deps / "missing.rlib"}),)
            )
        proof = self.archive_proof()
        self.assertEqual(
            proof.capture_archives(self.census(), (candidate,), (group,)), frozenset()
        )
        self.assertIsNone(proof.snapshot)

        def mismatch(argv: list[str]) -> str:
            if "--symtab" in argv:
                return _symtab(f"{self.archive}(other.o)")
            return "member.o\n"

        with self.assertRaisesRegex(RuntimeError, "member is missing"):
            self.archive_proof(mismatch).capture_archives(self.census(), (), (group,))

    def test_capture_archives_rejects_invalid_archive_and_propagates_reader_failure(
        self,
    ) -> None:
        candidate = self.deps / "libthin.rlib"
        candidate.write_bytes(b"!<thin>\nmember")
        with self.assertRaisesRegex(RuntimeError, "not a full archive"):
            self.archive_proof().capture_archives(
                self.census(), (), (frozenset({candidate}),)
            )
        candidate.write_bytes(b"!<arch>\n")
        with self.assertRaisesRegex(RuntimeError, "member listing is invalid"):
            self.archive_proof(
                lambda argv: "" if argv[-2] == "-t" else _symtab()
            ).capture_archives(self.census(), (), (frozenset({candidate}),))
        candidate.write_bytes(self.archive.read_bytes())

        def failed_reader(argv: list[str]) -> str:
            if argv[-2] == "-t":
                raise RuntimeError("ar -t failed")
            return _symtab()

        with self.assertRaisesRegex(RuntimeError, "ar -t failed"):
            self.archive_proof(failed_reader).capture_archives(
                self.census(), (), (frozenset({candidate}),)
            )
