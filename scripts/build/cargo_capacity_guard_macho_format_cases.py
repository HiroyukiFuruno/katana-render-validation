from __future__ import annotations

from pathlib import Path
import shutil
import sys
from collections.abc import Sequence
from unittest.mock import patch
import cargo_capacity_guard_debug_object_ownership as debug_ownership
from cargo_capacity_guard_build_script_ownership import source_pin
from cargo_capacity_guard_debug_object_ownership import DebugObjectOwnership, debug_object_paths, macho_kind, create_debug_object_ownership
from cargo_capacity_guard_debug_fixture import DebugObjectFixture, _symtab


class MachOFormatTests(DebugObjectFixture):
    def test_macho_kind_distinguishes_object_endpoint_and_non_macho(self) -> None:
        self.assertEqual(macho_kind(self.object), 1)
        self.assertEqual(macho_kind(self.endpoint), 2)
        text = self.root / "text"
        text.write_bytes(b"plain")
        self.assertIsNone(macho_kind(text))

    def test_debug_paths_accept_exact_n_oso_and_ignore_archive_members(self) -> None:
        direct = self.root / "direct.o"
        archive = self.root / "libx.rlib(member.o)"
        result = debug_object_paths(_symtab(str(direct), str(archive)))
        self.assertEqual(result, frozenset({direct}))

    def test_debug_paths_preserve_archive_member_literal(self) -> None:
        archive = self.deps / "libx.rlib"
        direct, archives = debug_ownership._debug_paths(_symtab(f"{archive}(member.o)"))
        self.assertEqual(direct, frozenset())
        self.assertEqual(
            archives, frozenset({(archive, "member.o", Path(f"{archive}(member.o)"))})
        )

    def test_debug_paths_reject_bad_framing_records_and_noncanonical_paths(
        self,
    ) -> None:
        cases = (
            "bad\n",
            "----------------------------------------------------------------------\nSymbol table for:\n[ 1] 0 66 (N_OSO) malformed\n",
            "----------------------------------------------------------------------\nSymbol table for:\n[ 1] 0 66 N_OSO malformed\n",
            _symtab("relative.o"),
            _symtab(str(self.root / ".." / self.root.name / "x.o")),
        )
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(RuntimeError):
                debug_object_paths(raw)

    def test_debug_paths_reject_unsupported_universal_macho(self) -> None:
        universal = self.root / "universal"
        universal.write_bytes(b"\xca\xfe\xba\xbe" + b"\0" * 12)
        with self.assertRaisesRegex(RuntimeError, "universal"):
            macho_kind(universal)

    def test_capture_rejects_query_error(self) -> None:
        proof = self.proof(
            lambda _: (_ for _ in ()).throw(RuntimeError("LLVM query failed"))
        )
        with self.assertRaisesRegex(RuntimeError, "LLVM query failed"):
            self.capture(proof, (self.endpoint,))

    def test_compact_records_skip_llvm_unless_diagnostic_comparison_is_requested(self) -> None:
        query_calls: list[list[str]] = []

        def query(argv: list[str]) -> str:
            query_calls.append(argv)
            return _symtab(str(self.protected))

        def compact(paths: Sequence[Path]) -> dict[Path, tuple[str, ...]]:
            return {path: (str(self.object),) for path in paths}

        normal = DebugObjectOwnership(
            self.target, self.tool_pin, query, lambda: None, compact_query=compact
        )
        self.capture(normal)
        self.assertEqual(query_calls, [])

        diagnostic = DebugObjectOwnership(
            self.target, self.tool_pin, query, lambda: None,
            compact_query=compact, compare_compact=True,
        )
        with self.assertRaisesRegex(RuntimeError, "compact Mach-O differs from dsymutil"):
            self.capture(diagnostic)
        self.assertEqual(len(query_calls), 1)

        with self.assertRaisesRegex(ValueError, "requires compact records"):
            DebugObjectOwnership(
                self.target, self.tool_pin, query, lambda: None, compare_compact=True
            )

    def test_factory_requires_darwin_and_both_llvm_tools(self) -> None:
        for platform, available, expected in (
            ("linux", True, None),
            ("darwin", False, None),
        ):
            with (
                self.subTest(platform=platform, available=available),
                patch(
                    "cargo_capacity_guard_debug_object_ownership.sys.platform", platform
                ),
                patch(
                    "cargo_capacity_guard_debug_object_ownership.shutil.which",
                    return_value="/usr/bin/tool" if available else None,
                ),
            ):
                self.assertIs(
                    create_debug_object_ownership(
                        self.target, lambda _: str(self.tool), lambda: None
                    ),
                    expected,
                )

    def test_factory_resolves_archive_reader_only_when_enabled(self) -> None:
        calls: list[list[str]] = []
        finder = self.root / "xcrun"
        finder.write_bytes(b"finder")

        def query(argv: list[str]) -> str:
            calls.append(argv)
            return str(self.archive_tool if argv[-1] == "ar" else self.tool)

        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(shutil, "which", return_value="/usr/bin/tool"),
            patch(
                "cargo_capacity_guard_debug_object_ownership._official_tool_pin",
                side_effect=lambda path: source_pin(finder if path == Path("/usr/bin/xcrun") else path),
            ),
        ):
            ordinary = create_debug_object_ownership(self.target, query, lambda: None)
            self.assertIsNotNone(ordinary)
            if ordinary is None:
                self.fail("ordinary LLVM proof was unavailable")
            self.assertIsNone(ordinary.archive_tool)
            self.assertFalse(any(argv[-1] == "ar" for argv in calls))

            calls.clear()
            archive_enabled = create_debug_object_ownership(
                self.target, query, lambda: None, archives=True
            )
            self.assertIsNotNone(archive_enabled)
            if archive_enabled is None:
                self.fail("archive LLVM proof was unavailable")
            self.assertEqual(archive_enabled.archive_tool, self.archive_tool_pin)
            self.assertTrue(any(argv[-1] == "ar" for argv in calls))
