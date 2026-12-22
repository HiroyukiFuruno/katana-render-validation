"""Regression checks for hosted fallback when the local-proof job is unusable."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from plan import VERIFIED_WORKFLOWS


ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = "katana-render-validation"
EXPECTED_IF = (
    "if: ${{ !cancelled() && "
    "(github.event_name == 'push' || github.event.pull_request.draft == false) }}"
)
VERIFIED_MAC = (
    "matrix.platform == 'macOS arm64' && "
    "needs.verify-mac.result == 'success' && "
    "needs.verify-mac.outputs.reuse == 'true'"
)
EXPECTED_RUNNER = "runs-on: ${{ " + VERIFIED_MAC + " && 'ubuntu-latest' || matrix.os }}"
EXPECTED_TESTS = (
    "matrix.platform != 'macOS arm64' || needs.verify-mac.result != 'success' || "
    "needs.verify-mac.outputs.reuse != 'true'"
)


def workflow_paths() -> tuple[Path, ...]:
    stems = sorted(
        stem for (repository, stem) in VERIFIED_WORKFLOWS if repository == REPOSITORY
    )
    return tuple(ROOT / ".github/workflows" / f"{stem}.yml" for stem in stems)


def dependent_job(text: str) -> list[str]:
    jobs = re.finditer(
        r"(?ms)^  (?P<name>[A-Za-z0-9_-]+):\n(?P<body>.*?)(?=^  [A-Za-z0-9_-]+:|\Z)",
        text,
    )
    for match in jobs:
        if re.search(r"^    needs: verify-mac$", match.group("body"), re.MULTILINE):
            return [line.strip() for line in match.group(0).splitlines()]
    raise AssertionError("workflow has no job depending on verify-mac")


class WorkflowFallback(unittest.TestCase):
    def test_all_registered_workflows_use_cancel_safe_draft_gate(self):
        paths = workflow_paths()
        self.assertEqual(len(paths), 8)
        for path in paths:
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file())
                self.assertIn(EXPECTED_IF, dependent_job(path.read_text()))

    def test_only_successful_mac_reuse_selects_ubuntu(self):
        for path in workflow_paths():
            with self.subTest(path=path.name):
                block = dependent_job(path.read_text())
                self.assertIn(EXPECTED_RUNNER, block)
                self.assertIn("if: " + VERIFIED_MAC, block)

    def test_verify_mac_failure_or_skip_runs_the_normal_runner(self):
        for path in workflow_paths():
            with self.subTest(path=path.name):
                block = dependent_job(path.read_text())
                self.assertIn("if: &run-tests " + EXPECTED_TESTS, block)
                self.assertGreaterEqual(block.count("if: *run-tests"), 1)

    def test_windows_special_case_keeps_the_failure_fallback(self):
        path = ROOT / ".github/workflows/rust-facts.yml"
        block = dependent_job(path.read_text())
        self.assertIn(f"if: runner.os != 'Windows' && ({EXPECTED_TESTS})", block)


if __name__ == "__main__":
    unittest.main()
