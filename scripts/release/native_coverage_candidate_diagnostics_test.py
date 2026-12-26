"""固定した診断項目と、公開される集計値の回帰を検査する。"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from native_coverage_candidate_diagnostics import report


class CandidateDiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def result(self) -> dict[str, object]:
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            report(self.root)
        return json.loads(stream.getvalue())

    def stage(self, name: str, code: int, diagnostic: str = "") -> None:
        path = self.root / name
        path.mkdir(parents=True)
        data = {"exit": code, "seconds": 1.5}
        (path / "result.json").write_text(json.dumps(data))
        (path / "stderr.raw").write_text(diagnostic)

    def test_empty_and_incomplete_stages(self) -> None:
        stage = self.root / "package-svg"
        stage.mkdir()
        (stage / "result.json").write_text("{}")
        self.assertEqual(self.result(), {
            "schema": "krr-native-coverage-failure-projection-v1",
            "stageResults": [], "failedStages": [], "llvmExitFiles": [],
        })

    def test_preserves_order_and_classifies_compiler_output(self) -> None:
        self.stage("stage-svg", 1, "error[E0308] sample-name\nerror[E0308]")
        self.stage("package-svg", 0)
        result = self.result()
        self.assertEqual(result["stageResults"], [
            {"stage": "package-svg", "exit": 0}, {"stage": "stage-svg", "exit": 1},
        ])
        self.assertNotIn("sample-name", json.dumps(result))
        self.assertEqual(result["failedStages"], [{
            "stage": "stage-svg", "exit": 1, "categories": ["compiler"],
            "rustErrorCodes": ["E0308"], "failedCases": [], "collectorResults": [],
            "pairedFailureClasses": [], "pairedErrorFormat": None,
            "pairedErrorSites": [], "osErrorNumbers": [],
        }])

    def test_coverage_and_llvm_exit_code_are_reported_separately(self) -> None:
        self.stage("paired-coverage", 1, "paired coverage gate failed: coverage does not satisfy 100/0")
        exit_file = self.root / "pair/verification/owner/llvm-cov-export.exit"
        exit_file.parent.mkdir(parents=True)
        exit_file.write_text("2")
        result = self.result()
        self.assertEqual(result["llvmExitFiles"], [
            {"scope": "owner", "tool": "llvm-cov-export", "exit": 2},
        ])
        self.assertIn('"coverage-policy"', json.dumps(result["failedStages"]))
