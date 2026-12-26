"""SVG と HTML のカバレッジ検査で失敗した工程を要約する。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from native_coverage_error_sites import paired_error_sites


def tail(path: Path, limit: int) -> str:
    if not path.is_file() or path.resolve() != path:
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - limit))
        return stream.read(limit).decode(errors="replace")


def measurement_stages(root: Path) -> list[str]:
    stages = [
        "package-svg", "stage-svg", "package-bridge", "stage-bridge", "paired-coverage",
        "pair/host-rustc", "pair/host-target-libdir", "pair/html-locked-metadata",
        "pair/resolve-shared-workspace", "pair/admit-shared-workspace-lock",
        "pair/collect-shared",
    ]
    attempts = root / "pair/workspace/tmp/quality/standalone-performance-coverage/root-nextest-attempts"
    for attempt in sorted(attempts.glob("*")):
        if re.fullmatch(r"[0-9a-f-]{36}", attempt.name) and attempt.resolve() == attempt:
            stages.extend(str(attempt.relative_to(root) / step) for step in (
                "llvm-cov-version", "nextest-version", "rustc-version", "metadata-before",
                "rustc-target-cfg", "tests", "nextest-export", "metadata-after", "rustc-target-cfg-after",
            ))
    return stages


def report(root: Path) -> None:
    stages = measurement_stages(root)
    failed = []
    stage_results = []
    paired_failure_classes = {
        "workspace-file-inventory": r"generated workspace file inventory differs from owner",
        "workspace-changed-source": r"generated workspace bytes differ:|generated root Cargo.toml differs",
        "workspace-nonregular-entry": r"generated workspace contains a (?:symlink directory|non-regular file)",
        "collection-receipt": r"collection receipt is invalid|collection binding|collection fields|admitted collection directory|single admitted attempt|physical identity changed after collection",
        "source-inventory": r"extracted crate file inventory differs|extracted crate source differs|coverage owner source differs",
        "shared-lock": r"shared coverage (?:lock differs|lock changed|selected an unbound version or checksum)",
        "shared-resolve-graph": r"metadata belongs to another workspace|metadata lacks the original owner roles|exactly one registry Bridge|resolve the same compiled SVG owner",
        "shared-suites": r"multiple owner compiler artifacts for one test executable|recorded test executable was not built from either owner package|must execute tests from both owner packages",
        "library-artifact-missing": r"production library artifact or terminal build event is absent",
        "library-artifact-ambiguous": r"production library artifact is ambiguous|measured Cargo (?:package|library target) is not unique",
        "library-artifact-origin": r"library was not built in the fixed target/profile output|Cargo artifact is not the admitted library|measured Cargo package origin differs",
        "cargo-events": r"Cargo (?:build did not finish successfully|output continues after the terminal build event|output contains duplicate JSON fields)|invalid Cargo build event JSON",
        "cargo-feature-or-closure": r"effective features differ|Cargo resolve|compiled (?:html|bridge) (?:package|identity)",
        "duplicate-bound-input": r"duplicate (?:bound input identity|profdata input digest)",
        "llvm-profdata": r"llvm-profdata (?:merge|produced no valid merged profile)",
        "llvm-cov": r"llvm-cov export",
        "coverage-filename": r"physical source root|filename escaping the owner root|unexpected or duplicate owner file",
        "coverage-inventory": r"no mappings from the owner source inventory|changes the measured file inventory|drops line mappings|source inventory is not canonical",
        "coverage-policy": r"coverage does not satisfy 100/0",
        "owner-revision": r"an owner revision changed|locked package inputs changed",
    }
    llvm_exit_files = []
    verification_root = root / "pair/verification"
    for owner in ("owner", "consumer", "combined"):
        for tool in ("llvm-profdata-merge", "llvm-cov-export"):
            path = verification_root / owner / f"{tool}.exit"
            if not path.is_file() or path.resolve() != path:
                continue
            try:
                with path.open("rb") as stream:
                    value = stream.read(16)
            except OSError:
                continue
            if re.fullmatch(rb"-?[0-9]{1,3}", value):
                llvm_exit_files.append({"scope": owner, "tool": tool, "exit": int(value)})
    collector_steps = {
        "llvm-cov-version", "nextest-version", "rustc-version", "metadata-before",
        "rustc-target-cfg", "tests", "nextest-export", "metadata-after", "rustc-target-cfg-after",
    }
    for stage in stages:
        stage_dir = root / stage
        try:
            result = json.loads(tail(stage_dir / "result.json", 1024))
        except (ValueError, OSError):
            continue
        if (not isinstance(result, dict) or set(result) != {"exit", "seconds"}
                or type(result["exit"]) is not int or type(result["seconds"]) not in (int, float)):
            continue
        stage_results.append({"stage": stage, "exit": result["exit"]})
        if result["exit"] == 0:
            continue
        stderr = tail(stage_dir / "stderr.raw", 65536)
        diagnostic = stderr + "\n" + tail(stage_dir / "stdout.raw", 65536)
        diagnostic = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", diagnostic)
        categories = [
            label for label, pattern in (
                ("disk-space", r"no space left on device|disk quota exceeded"),
                ("compiler", r"could not compile|error\[E[0-9]{4}\]"),
                ("missing-file", r"no such file or directory|couldn.t read"),
                ("test-results", r"test run failed|tests failed|test result: FAILED"),
                ("coverage", r"uncovered|unmeasured|llvm-cov export"),
                ("capacity-guard", r"capacity admission|capacity limit|capacity guard"),
                ("archive", r"archive.*failed|failed to export"),
                ("recording", r"nextest.*record|exactly one run UUID"),
                ("profile-inventory", r"attempt-bound LLVM profiles|duplicate LLVM profiles"),
                ("metadata-identity", r"metadata changed|different SVG source|members are not exactly"),
                ("physical-file", r"physical.*file|physical identity|changed while"),
            ) if re.search(pattern, diagnostic, re.IGNORECASE)
        ]
        collector_results = [
            {"stage": name, "exit": int(code)}
            for name, code in re.findall(
                r'"rootCoverageStage": "([a-z-]+)", "exit": (-?\d{1,3}), "logs":',
                diagnostic,
            ) if name in collector_steps
        ] if stage == "pair/collect-shared" else []
        paired_classes = [
            label for label, pattern in paired_failure_classes.items()
            if stage == "paired-coverage" and re.search(
                rf"(?mi)^paired coverage gate failed: [^\r\n]*(?:{pattern})", diagnostic
            )
        ]
        paired_error_format = None
        if stage == "paired-coverage":
            if "Traceback (most recent call last):" in stderr:
                paired_error_format = "traceback"
            elif re.search(r"(?m)^paired coverage gate failed: ", stderr):
                paired_error_format = "caught"
            else:
                paired_error_format = "unrecognized" if stderr else "empty"
        failures = re.findall(
            r"(?m)^\s*(?:FAIL|TIMEOUT|ABORT)\s+\[\s*[0-9.]+s\]\s+\(\s*\d+/\d+\)\s+"
            r"katana-(?:svg-engine|render-html)(?:::[A-Za-z0-9_-]+)?"
            r"\s+([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*){1,12})\s*$",
            diagnostic,
        )
        failed.append({
            "stage": stage,
            "exit": result["exit"],
            "categories": categories,
            "rustErrorCodes": sorted(set(re.findall(r"\berror\[(E[0-9]{4})\]", diagnostic))),
            "failedCases": sorted(set(failures))[:20],
            "collectorResults": collector_results,
            "pairedFailureClasses": paired_classes,
            "pairedErrorFormat": paired_error_format,
            "pairedErrorSites": paired_error_sites(stderr) if stage == "paired-coverage" else [],
            "osErrorNumbers": sorted(set(re.findall(r"\[Errno (\d{1,3})\]", diagnostic))),
        })
    print(json.dumps({
        "schema": "krr-native-coverage-failure-projection-v1",
        "stageResults": stage_results,
        "failedStages": failed,
        "llvmExitFiles": llvm_exit_files,
    }, sort_keys=True))



if __name__ == "__main__":
    report(Path(sys.argv[1]).resolve())
