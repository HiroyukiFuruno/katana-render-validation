"""Regression tests for Draw.io report collection."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from drawio_reports import read_reports


def _inventory() -> list[str]:
    keys = [f"representative/{index:03d}" for index in range(20)]
    for category in range(25):
        count = 25 if category < 10 else 24
        keys.extend(f"c{category:02d}/{index:03d}" for index in range(count))
    return keys


def _row(slug: str, **changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "slug": slug, "score": 99.5, "canvasRmseScore": 99.8, "canvasMaeScore": 99.5,
        "contentRmseScore": 99.9, "contentMaeScore": 99.7, "contentPhashScore": 98.0,
        "rawDimensionScore": 100, "minScore": 99, "exceptionReason": "", "passed": True,
    }
    row.update(changes)
    return row


def _fixture(root: Path) -> None:
    representative = root / "tmp/krr-drawio-ci.1/representative/comparison/scores.json"
    representative.parent.mkdir(parents=True)
    representative.write_text(json.dumps([_row(f"{index:03d}") for index in range(20)]))
    for category in range(25):
        count = 25 if category < 10 else 24
        report = root / f"tmp/krr-drawio-full.1/c{category:02d}/comparison/scores.json"
        report.parent.mkdir(parents=True)
        report.write_text(json.dumps([_row(f"{index:03d}") for index in range(count)]))
    ci = root / "tmp/krr-drawio-ci.1"
    full = root / "tmp/krr-drawio-full.1"
    (ci / "representative/timing").mkdir()
    (ci / "representative/timing/input.json").write_text("timing")
    (ci / "representative/timing/input.sha256").write_text("digest")
    (full / "logs").mkdir()
    (full / "logs/drawio-compare-c00.log").write_text("stdout")
    (full / "full-plan.json").write_text("plan")
    (full / "c00/pipeline-summary.json").write_text("summary")
    (full / "blog.png").write_bytes(b"do not copy")


class DrawioReportsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        _fixture(self.root)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_reads_99_5_rows_in_inventory_order_and_copies_fixed_files(self) -> None:
        values, digest = read_reports(self.root, _inventory(), self.root / "out")
        self.assertEqual(values[0], [99.5, 99.7, 100.0])
        self.assertEqual(len(values), 630)
        self.assertEqual(len(digest), 64)
        self.assertFalse((self.root / "out/evidence/krr-drawio-full.1/blog.png").exists())
        self.assertEqual(5, sum(p.is_file() for p in (self.root / "out/evidence").rglob("*")))
        self.assertEqual(26, len(list((self.root / "out/scores").rglob("scores.json"))))
        (self.root / "tmp/krr-drawio-full.1/full-plan.json").write_text("new plan")
        _, changed = read_reports(self.root, _inventory(), self.root / "new")
        self.assertNotEqual(digest, changed)

    def test_rejects_invalid_rows_and_missing_or_duplicate_keys(self) -> None:
        report = self.root / "tmp/krr-drawio-ci.1/representative/comparison/scores.json"
        rows = json.loads(report.read_text())
        for changes in ({"passed": False}, {"score": 99.6}, {"canvasMaeScore": float("nan")},
                        {"rawDimensionScore": 101}, {"minScore": 98}, {"exceptionReason": "ignored"}):
            report.write_text(json.dumps([_row(f"{index:03d}", **changes) for index in range(20)]))
            with self.assertRaises(ValueError):
                read_reports(self.root, _inventory(), self.root / "out")
        for data in (json.dumps(rows[:-1] + [rows[0]]), json.dumps(rows[:-1]),
                     json.dumps(rows).replace('"score":', '"score": 97, "score":', 1)):
            report.write_text(data)
            with self.assertRaises(ValueError):
                read_reports(self.root, _inventory(), self.root / "out")

    def test_rejects_symlinked_score_report(self) -> None:
        report = self.root / "tmp/krr-drawio-ci.1/representative/comparison/scores.json"
        target = report.with_name("real-scores.json")
        report.rename(target)
        report.symlink_to(target.name)
        with self.assertRaises(ValueError):
            read_reports(self.root, _inventory(), self.root / "out")


if __name__ == "__main__":
    unittest.main()
