from __future__ import annotations

import unittest

from native_coverage_dependency_report import validate_dependency_union_report
from native_coverage_result import CoveragePolicyError, CoverageResultError


ROOT = "/coverage/owner"
A = f"{ROOT}/src/a.rs"
B = f"{ROOT}/src/b.rs"
CONSUMER = "/coverage/consumer/src/a.rs"


def report(*rows: tuple[str, int, int]) -> dict[str, object]:
    def summary(count: int, covered: int) -> dict[str, object]:
        return {"lines": {
            "count": count,
            "covered": covered,
            "percent": covered * 100.0 / count if count else 0,
        }}

    return {
        "type": "llvm.coverage.json.export",
        "version": "2.0.1",
        "data": [{
            "totals": summary(sum(row[1] for row in rows), sum(row[2] for row in rows)),
            "files": [{"filename": name, "summary": summary(count, covered)}
                      for name, count, covered in rows],
        }],
    }


class DependencyUnionTest(unittest.TestCase):
    def validate(self, baseline: object, dependency: object, merged: object) -> dict[str, object]:
        return validate_dependency_union_report(
            baseline, dependency, merged, virtual_root=ROOT,
            source_paths=["src/a.rs", "src/b.rs"], owner="katana-svg-engine",
        )

    def test_uses_only_owner_files_and_normalizes_the_owners_relative_references(self) -> None:
        totals = self.validate(
            report((A, 4, 3), (B, 2, 2)),
            report((f"{ROOT}/src/../src/a.rs", 4, 2), (CONSUMER, 90, 0)),
            report((B, 2, 2), (A, 4, 4), (CONSUMER, 90, 0)),
        )
        self.assertEqual(totals, {"count": 6, "covered": 6, "unmeasured": 0, "percent": 100.0})

    def test_requires_mapped_dependency_source(self) -> None:
        with self.assertRaisesRegex(CoverageResultError, "dependency has no mappings"):
            self.validate(report((A, 4, 3)), report((CONSUMER, 4, 4)), report((A, 4, 4)))

    def test_rejects_partially_remapped_reports(self) -> None:
        physical = "/physical/owner"
        with self.assertRaisesRegex(CoverageResultError, "physical source root"):
            validate_dependency_union_report(
                report((A, 4, 3)),
                report((A, 4, 2), (f"{physical}/src/b.rs", 5, 0)),
                report((A, 4, 4)),
                virtual_root=ROOT, source_paths=["src/a.rs", "src/b.rs"], owner="svg",
                physical_roots=[physical],
            )

    def test_requires_owner_file_inventory_and_rejects_aliases(self) -> None:
        baseline = report((A, 4, 3))
        for name in (f"{ROOT}/src/unknown.rs", f"{ROOT}/src/../src/a.rs"):
            with self.subTest(name=name), self.assertRaisesRegex(CoverageResultError, "unexpected or duplicate"):
                self.validate(baseline, report((A, 4, 2)), report((A, 4, 4), (name, 1, 1)))
        with self.assertRaisesRegex(CoverageResultError, "filename escaping"):
            self.validate(baseline, report((A, 4, 2)), report((A, 4, 4), (f"{ROOT}/../a.rs", 1, 1)))

    def test_rejects_missing_files_or_lines_even_at_one_hundred_percent(self) -> None:
        baseline = report((A, 4, 3), (B, 2, 2))
        dependency = report((A, 4, 2))
        with self.assertRaisesRegex(CoverageResultError, "changes the measured file inventory"):
            self.validate(baseline, dependency, report((A, 4, 4)))
        with self.assertRaisesRegex(CoverageResultError, "drops line mappings"):
            self.validate(baseline, dependency, report((A, 3, 3), (B, 2, 2)))

    def test_strict_owner_threshold_rejects_gaps_even_if_consumer_adds_mappings(self) -> None:
        with self.assertRaisesRegex(CoveragePolicyError, "katana-svg-engine coverage does not satisfy 100/0"):
            self.validate(
                report((A, 4, 3)), report((A, 4, 2), (CONSUMER, 2, 2)),
                report((A, 4, 3), (CONSUMER, 20, 20)),
            )

    def test_reproduces_llvm_default_scope_without_relaxing_raw_inventory(self) -> None:
        ignored = (
            f"{ROOT}/tests.rs",
            f"{ROOT}/src/helper_tests.rs",
            f"{ROOT}/examples/generated.rs",
        )
        source_paths = ["src/a.rs", "tests.rs", "src/helper_tests.rs", "examples/generated.rs"]
        kwargs = {
            "virtual_root": ROOT,
            "source_paths": source_paths,
            "owner": "katana-svg-engine",
        }
        totals = validate_dependency_union_report(
            report((A, 4, 3), *((name, 1, 0) for name in ignored)),
            report((A, 4, 2), *((name, 1, 0) for name in ignored)),
            report((A, 4, 4), *((name, 1, 0) for name in ignored)),
            **kwargs,
        )
        self.assertEqual(totals, {"count": 4, "covered": 4, "unmeasured": 0, "percent": 100.0})

        with self.assertRaisesRegex(CoverageResultError, "unexpected or duplicate"):
            validate_dependency_union_report(
                report((A, 4, 3)),
                report((f"{ROOT}/tests/unknown.rs", 1, 1)),
                report((A, 4, 4)),
                **kwargs,
            )

    def test_rejects_raw_ignored_duplicates_and_disappearing_files_before_filtering(self) -> None:
        source_paths = ["src/a.rs", "tests.rs", "src/helper_tests.rs"]
        kwargs = {
            "virtual_root": ROOT,
            "source_paths": source_paths,
            "owner": "katana-svg-engine",
        }
        ignored = f"{ROOT}/tests.rs"
        with self.assertRaisesRegex(CoverageResultError, "unexpected or duplicate"):
            validate_dependency_union_report(
                report((A, 4, 4), (ignored, 1, 1), (ignored, 1, 1)),
                report((A, 4, 4), (ignored, 1, 1)),
                report((A, 4, 4), (ignored, 1, 1)),
                **kwargs,
            )
        with self.assertRaisesRegex(CoverageResultError, "changes the measured file inventory"):
            validate_dependency_union_report(
                report((A, 4, 4), (ignored, 1, 1)),
                report((A, 4, 4)),
                report((A, 4, 4)),
                **kwargs,
            )

    def test_keeps_test_support_and_dot_tests_as_production_files(self) -> None:
        source_paths = ["src/a.rs", "src/_test_support.rs", "src/file.with_dot_tests.rs"]
        kwargs = {
            "virtual_root": ROOT,
            "source_paths": source_paths,
            "owner": "katana-svg-engine",
        }
        support = f"{ROOT}/src/_test_support.rs"
        dotted = f"{ROOT}/src/file.with_dot_tests.rs"
        with self.assertRaisesRegex(CoveragePolicyError, "katana-svg-engine coverage does not satisfy 100/0"):
            validate_dependency_union_report(
                report((A, 4, 4), (support, 1, 1), (dotted, 1, 0)),
                report((A, 4, 4), (support, 1, 1), (dotted, 1, 0)),
                report((A, 4, 4), (support, 1, 1), (dotted, 1, 0)),
                **kwargs,
            )

    def test_rejects_empty_svg_scope_and_keeps_other_owner_unchanged(self) -> None:
        source_paths = ["tests.rs"]
        ignored = f"{ROOT}/tests.rs"
        with self.assertRaisesRegex(CoverageResultError, "no measured production files"):
            validate_dependency_union_report(
                report((ignored, 1, 1)), report((ignored, 1, 1)), report((ignored, 1, 1)),
                virtual_root=ROOT, source_paths=source_paths, owner="katana-svg-engine",
            )
        self.assertEqual(
            validate_dependency_union_report(
                report((ignored, 1, 1)), report((ignored, 1, 1)), report((ignored, 1, 1)),
                virtual_root=ROOT, source_paths=source_paths, owner="other-owner",
            ),
            {"count": 1, "covered": 1, "unmeasured": 0, "percent": 100.0},
        )
        with self.assertRaisesRegex(CoveragePolicyError, "other-owner coverage does not satisfy 100/0"):
            validate_dependency_union_report(
                report((A, 1, 0)), report((A, 1, 0)), report((A, 1, 0)),
                virtual_root=ROOT, source_paths=["src/a.rs"], owner="other-owner",
            )


if __name__ == "__main__":
    unittest.main()
