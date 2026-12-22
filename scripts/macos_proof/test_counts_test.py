from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from test_counts import check_test_counts


def command(argv: tuple[str, ...], name: str = "tests") -> list[tuple[str, tuple[str, ...]]]:
    return [(name, argv)]


def write_outputs(dest: Path, stdout: str, stderr: str = "") -> None:
    (dest / "000-tests.stdout").write_text(stdout)
    (dest / "000-tests.stderr").write_text(stderr)


class TestCounts(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
