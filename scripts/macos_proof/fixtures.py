"""Prepare sparse historical KRR fixtures without touching the source checkout."""

from __future__ import annotations

from contextlib import contextmanager
import subprocess
import tarfile
from io import BytesIO
from pathlib import Path
from typing import Iterator


BASELINE_SHA = "805d199265c015b515af11f3e5db640a59203d04"
LOCAL_MACOS_HISTORICAL_SHA = "b62e80f27b40f669b6c0497db28130da4d06eaab"
_ENV_BY_WORKFLOW = {
    ".github/workflows/native-coverage.yml": "KATANA_VALIDATION_BASELINE",
    ".github/workflows/cargo-capacity-guard.yml": "KATANA_CAPACITY_BASELINE",
    ".github/workflows/rust-facts.yml": "KATANA_RUST_FACTS_BASELINE",
    ".github/workflows/local-macos-evidence.yml": "KATANA_VALIDATION_BASELINE",
}
_FILES = {
    "native-coverage.yml": (
        ".github/workflows/test-and-build.yml",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/ast_linter_materialization_test_support.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/bundle_private_ast_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/default_route_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/default_materialize_private_ast_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/macho_noso_tests_private.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/runtime_dispatch_private_ast_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/v8_route_test_support.rs",
        "scripts/build/capacity-reference.json",
    ),
    "cargo-capacity-guard.yml": (
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/ast_linter_materialization_test_support.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/bundle_private_ast_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/default_route_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/default_materialize_private_ast_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/macho_noso_tests_private.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/runtime_dispatch_private_ast_tests.rs",
        "crates/kdr-linter/src/bin/mathjax_consumer_facts/v8_route_test_support.rs",
        "scripts/build/cargo_capacity_guard_native_cli_observation.py",
    ),
    "rust-facts.yml": (
        "Cargo.toml", "Cargo.lock", "crates/kdr-linter/Cargo.toml",
        "crates/katana-render-runtime/src/**/*.rs",
        "crates/katana-render-runtime/src/markdown/diagram_runtime/generated/mathjax-runtime.min.js",
        "crates/katana-render-runtime/src/markdown/diagram_runtime/source/mathjax/runtime_definition.ts",
        "crates/katana-render-runtime/src/markdown/mathjax_renderer/js_runtime/render_mathjax.js",
        "scripts/runtime-bundles/runtime-bundle-definitions.ts",
    ),
    "local-macos-evidence.yml": (
        "Cargo.toml", "Justfile", ".github/workflows/test-and-build.yml",
        ".github/workflows/release-preflight.yml", ".github/workflows/release.yml",
        ".github/workflows/release-publish-retry.yml",
        "scripts/release/verify_ci_quality_evidence.py",
        "scripts/release/html_fidelity_policy.py",
        "scripts/release/html-performance-publication-mode.sh",
    ),
}


def _run(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(root), *args], text=True,
    ).strip()


def _git_root(root: Path) -> Path:
    actual = Path(_run(root, "rev-parse", "--show-toplevel")).resolve()
    if actual != root.resolve():
        raise ValueError("baseline is not the requested Git root")
    _run(root, "cat-file", "-e", f"{BASELINE_SHA}^{{commit}}")
    return actual


def _paths(pattern: str, baseline: Path) -> list[str]:
    if "*" not in pattern:
        return [pattern]
    marker = "/**/*.rs"
    if not pattern.endswith(marker):
        raise ValueError("unsupported fixture glob")
    prefix = pattern.removesuffix(marker)
    candidates = _run(baseline, "ls-tree", "-r", "--name-only", BASELINE_SHA, "--", prefix).splitlines()
    return [path for path in candidates if path.startswith(prefix + "/") and path.endswith(".rs")]


def _stage(baseline: Path, destination: Path, workflow: str) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    _run(destination.parent, "init", "--bare", str(destination))
    objects = Path(_run(baseline, "rev-parse", "--path-format=absolute", "--git-path", "objects"))
    (destination / "objects/info/alternates").write_text(str(objects) + "\n", encoding="utf-8")
    (destination / "HEAD").write_text(f"{BASELINE_SHA}\n", encoding="utf-8")
    if _run(destination, "rev-parse", "HEAD") != BASELINE_SHA:
        raise ValueError("fixture Git HEAD differs")
    patterns = _FILES[Path(workflow).name]
    expected = {relative for pattern in patterns for relative in _paths(pattern, baseline)}
    pathspecs = [pattern if "*" not in pattern else pattern.removesuffix("/**/*.rs") for pattern in patterns]
    archive = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(baseline), "archive", "--format=tar", BASELINE_SHA, "--", *pathspecs]
    )
    found: set[str] = set()
    with tarfile.open(fileobj=BytesIO(archive), mode="r:") as source:
        for member in source.getmembers():
            name = member.name
            if name not in expected:
                continue
            if not member.isfile() or Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("fixture archive contains a non-regular or unsafe file")
            target = destination / name
            if destination.resolve() not in target.resolve().parents:
                raise ValueError("fixture path escapes scratch")
            target.parent.mkdir(parents=True, exist_ok=True)
            handle = source.extractfile(member)
            if handle is None:
                raise ValueError("fixture archive file is unreadable")
            target.write_bytes(handle.read())
            found.add(name)
    if found != expected:
        raise ValueError("fixture archive omitted a sparse file")


@contextmanager
def validation_fixtures(
    root: Path, workflow: str, baseline: Path | None, scratch: Path,
) -> Iterator[dict[str, str]]:
    if not isinstance(workflow, str):
        raise ValueError("workflow must be text")
    if workflow not in _ENV_BY_WORKFLOW:
        yield {}
        return
    if baseline is None or not isinstance(baseline, Path):
        raise ValueError("baseline Git root is required")
    if not isinstance(root, Path) or not isinstance(scratch, Path):
        raise ValueError("root and scratch must be paths")
    baseline_root = _git_root(baseline.resolve(strict=True))
    if workflow == ".github/workflows/local-macos-evidence.yml":
        _run(baseline_root, "cat-file", "-e", f"{LOCAL_MACOS_HISTORICAL_SHA}^{{commit}}")
        parent = _run(baseline_root, "rev-parse", f"{LOCAL_MACOS_HISTORICAL_SHA}^")
        _run(baseline_root, "cat-file", "-e", f"{parent}^{{commit}}")
    if not root.is_dir() or not scratch.is_dir():
        raise ValueError("root and scratch must be directories")
    destination = scratch / Path(workflow).stem
    _stage(baseline_root, destination, workflow)
    yield {_ENV_BY_WORKFLOW[workflow]: str(destination)}
