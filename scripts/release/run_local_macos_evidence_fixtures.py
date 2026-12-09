from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


BASELINE_SHA = "805d199265c015b515af11f3e5db640a59203d04"
CANDIDATE_FILES = (
    "local_macos_evidence.py",
    "local_macos_evidence_test.py",
    "local_macos_workflow_contract_test.py",
    "local_macos_nextest_test.py",
    "draft_ci_contract_test.py",
    "local_macos_tool_provenance.py",
    "local_macos_tool_provenance_test.py",
    "local_macos_evidence_scope_test.py",
    "workflow_contract_layout.py",
    "verify_completed_release_context.py",
    "verify_completed_release_context_test.py",
    "verify_completed_owner_context_test.py",
)
BASELINE_FILES = (
    "Cargo.toml",
    "Justfile",
    ".github/workflows/test-and-build.yml",
    ".github/workflows/release-preflight.yml",
    ".github/workflows/release.yml",
    ".github/workflows/release-publish-retry.yml",
    "scripts/release/verify_ci_quality_evidence.py",
    "scripts/release/html_fidelity_policy.py",
    "scripts/release/html-performance-publication-mode.sh",
)


def _baseline_root() -> Path:
    value = os.environ.get("KATANA_VALIDATION_BASELINE")
    if not value:
        raise RuntimeError("KATANA_VALIDATION_BASELINE is required")
    root = Path(value).resolve(strict=True)
    revision = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(root), "rev-parse", "HEAD"], text=True,
    ).strip()
    if revision != BASELINE_SHA:
        raise RuntimeError("KATANA_VALIDATION_BASELINE must be checked out at the pinned KRR revision")
    return root


def _git_show(root: Path, path: str) -> bytes:
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), "show", f"{BASELINE_SHA}:{path}"])


def _stage(root: Path, baseline: Path) -> Path:
    stage = root / "scripts/release"
    stage.mkdir(parents=True)
    source = Path(__file__).resolve().parent
    for name in CANDIDATE_FILES:
        shutil.copyfile(source / name, stage / name)
    for path in BASELINE_FILES:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_git_show(baseline, path))
    return stage


def main() -> int:
    baseline = _baseline_root()
    with tempfile.TemporaryDirectory(prefix="krr-local-macos-fixtures-") as temporary:
        root = Path(temporary)
        stage = _stage(root, baseline)
        command = [
            sys.executable,
            "-B",
            "-m",
            "unittest",
            "discover",
            "-s",
            str(stage),
            "-p",
            "*_test.py",
            "--failfast",
        ]
        environment = dict(os.environ)
        environment["PYTHONPATH"] = str(stage)
        environment["KATANA_VALIDATION_BASELINE"] = str(baseline)
        completed = subprocess.run(
            command,
            cwd=root,
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )
        output = completed.stdout + completed.stderr
        print(f"fixture-argv={' '.join(command)}")
        print(output, end="")
        return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
