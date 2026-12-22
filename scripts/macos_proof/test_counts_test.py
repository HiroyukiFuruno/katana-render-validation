from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from test_counts import _kind, check_test_counts


CAPACITY_GUARD_COMMAND = (
    "python3", "-B", "-m", "unittest", "discover", "-s", "scripts/build",
    "-p", "cargo_capacity_guard*_test.py", "-v",
)
LLVM_CASES = (
    "cargo_capacity_guard_llvm_archives_cases.LLVMArchivesTests.test_actual_llvm_archive_map_and_finite_transaction_preserve_every_other_artifact",
    "cargo_capacity_guard_llvm_archives_cases.LLVMArchivesTests.test_actual_llvm_archive_consumer_rejects_linked_and_unlinks_unconsumed_rlib",
    "cargo_capacity_guard_llvm_archives_cases.LLVMArchivesTests.test_actual_llvm_missing_archive_pins_both_absences_during_finite_transaction",
    "cargo_capacity_guard_llvm_incremental_cases.LLVMIncrementalTests.test_actual_llvm_incremental_alias_group_uses_index_first_owned_purge",
    "cargo_capacity_guard_llvm_partial_cleanup_cases.LLVMPartialCleanupTests.test_insufficient_goal_still_proves_unconsumed_objects_and_preserves_consumers",
)


def command(argv: tuple[str, ...], name: str = "tests") -> list[tuple[str, tuple[str, ...]]]:
    return [(name, argv)]


def write_outputs(dest: Path, stdout: str, stderr: str = "", name: str = "tests") -> None:
    (dest / f"000-{name}.stdout").write_text(stdout)
    (dest / f"000-{name}.stderr").write_text(stderr)


class TestCounts(unittest.TestCase):
    def test_mermaid_workflow_commands_have_strict_count_kinds(self) -> None:
        self.assertEqual(_kind(("just", "source-lines-test")), "unittest")
        self.assertEqual(_kind(("just", "macos-browser-contract-test")), "playwright")
        self.assertEqual(_kind(("just", "mermaid-browser-geometry-test")), "playwright")

    def test_capacity_guard_requires_all_five_llvm_cases(self) -> None:
        commands = [("capacity-guard-tests", CAPACITY_GUARD_COMMAND)]
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            output = "".join(f"{case.split('.')[-1]} ({case}) ... ok\n" for case in LLVM_CASES)
            write_outputs(dest, output + "Ran 5 tests\nOK\n", name="capacity-guard-tests")
            check_test_counts(dest, commands)

            missing = "".join(f"{case.split('.')[-1]} ({case}) ... ok\n" for case in LLVM_CASES[:-1])
            write_outputs(dest, missing + "Ran 4 tests\nOK\n", name="capacity-guard-tests")
            with self.assertRaises(ValueError):
                check_test_counts(dest, commands)

    def test_capacity_guard_rejects_llvm_skip_even_when_other_test_passes(self) -> None:
        commands = [("capacity-guard-tests", CAPACITY_GUARD_COMMAND)]
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            output = "".join(f"{case.split('.')[-1]} ({case}) ... ok\n" for case in LLVM_CASES[:-1])
            output += f"{LLVM_CASES[-1].split('.')[-1]} ({LLVM_CASES[-1]}) ... skipped ('platform')\n"
            write_outputs(dest, output + "Ran 5 tests\nOK (skipped=1)\n", name="capacity-guard-tests")
            with self.assertRaises(ValueError):
                check_test_counts(dest, commands)

            write_outputs(dest, "Ran 8 tests\nOK (skipped=8)\n", name="capacity-guard-tests")
            with self.assertRaises(ValueError):
                check_test_counts(dest, commands)

    def test_rejects_missing_or_failed_summary_and_empty_svg_suite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            for summary in ("Ran 1 test\nFAILED (failures=1)", "Ran 0 tests\nOK", ""):
                write_outputs(dest, "", summary)
                with self.assertRaises(ValueError):
                    check_test_counts(dest, command(("python", "-m", "unittest", "discover")))

    def test_accepts_unittest_and_excludes_skips(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            write_outputs(dest, "Ran 3 tests\nOK (skipped=1)\n")
            check_test_counts(dest, command(("python3", "-B", "-m", "unittest", "discover")))

    def test_accepts_bun_and_cargo(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            write_outputs(dest, "2 pass\n1 skip\n")
            check_test_counts(dest, command(("bun", "test")))
            cargo = [("tests", ("cargo", "test"))]
            (dest / "000-tests.stdout").write_text(
                "test result: ok. 2 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out\n"
            )
            check_test_counts(dest, cargo)

    def test_zero_doc_tests_do_not_fail_a_command_with_unit_tests(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            write_outputs(dest, """test result: ok. 4 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
""")
            check_test_counts(dest, command(("cargo", "test")))

    def test_rejects_zero_executed_and_failures(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            write_outputs(dest, "Ran 1 test\nOK (skipped=1)\n")
            with self.assertRaises(ValueError):
                check_test_counts(dest, command(("python3", "-B", "-m", "unittest")))
            write_outputs(dest, "1 pass\n1 fail\n")
            with self.assertRaises(ValueError):
                check_test_counts(dest, command(("bun", "test")))

    def test_accepts_playwright_summary_with_ansi_and_singular_count(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            write_outputs(dest, "\x1b[32m1 passed (42ms)\x1b[0m\n")
            check_test_counts(dest, command(("just", "macos-browser-contract-test")))

    def test_rejects_playwright_zero_missing_failure_and_skip(self) -> None:
        command_spec = command(("just", "mermaid-browser-geometry-test"))
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            for output in ("", "0 passed (1ms)\n", "1 failed (1ms)\n", "1 skipped (1ms)\n"):
                write_outputs(dest, output)
                with self.assertRaises(ValueError):
                    check_test_counts(dest, command_spec)


if __name__ == "__main__":
    unittest.main()
