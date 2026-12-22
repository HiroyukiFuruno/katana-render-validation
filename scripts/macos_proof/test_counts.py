"""Validate that explicit test commands actually executed tests."""

from __future__ import annotations

import ast
import re
from pathlib import Path


_UNITTEST_RAN = re.compile(r"^Ran (\d+) tests?\b", re.M)
_UNITTEST_SKIPPED = re.compile(r"\bskipped\s*=\s*(\d+)\b")
_BUN_COUNT = re.compile(r"^\s*(\d+)\s+(pass(?:ed)?|fail(?:ed)?|skip(?:ped)?)\s*$", re.M | re.I)
_BUN_RAN = re.compile(r"\bRan\s+(\d+)\s+tests?\b", re.I)
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_PLAYWRIGHT_COUNT = re.compile(r"^\s*(\d+)\s+(passed|failed|skipped)\b", re.M | re.I)
_CARGO_RESULT = re.compile(
    r"test result:\s*\S+\.\s*(\d+)\s+passed;\s*(\d+)\s+failed;\s*"
    r"(\d+)\s+ignored;\s*(\d+)\s+measured;\s*(\d+)\s+filtered out",
    re.I,
)


def _kind(argv: tuple[str, ...]) -> str | None:
    if argv and argv[0] in {"python", "python3"}:
        start = 2 if argv[1:2] == ("-B",) else 1
        if argv[start:start + 2] == ("-m", "unittest"):
            return "unittest"
    if argv == ("env", "KRR_PLANTUML_REQUIRE_FIXTURES=1", "just", "plantuml-test"):
        return "cargo"
    if argv in {("just", "mathjax-owned-evidence-check"), ("just", "rust-facts-owner-check")}:
        return "bun"
    if argv == ("just", "source-lines-test"):
        return "unittest"
    if argv in {
        ("just", "macos-browser-contract-test"),
        ("just", "mermaid-browser-geometry-test"),
    }:
        return "playwright"
    if len(argv) >= 2 and argv[:2] == ("bun", "test"):
        return "bun"
    if len(argv) >= 2 and argv[:2] == ("cargo", "test"):
        return "cargo"
    return None


def _counts(kind: str, text: str) -> tuple[int, int] | None:
    if kind == "unittest":
        matches = _UNITTEST_RAN.findall(text)
        if not matches or not re.search(r"^OK(?:$| \()", text, re.M):
            return None
        ran = int(matches[-1])
        skipped = sum(int(value) for value in _UNITTEST_SKIPPED.findall(text[text.rfind("Ran "):]))
        return max(ran - skipped, 0), 0
    if kind == "bun":
        passed = failed = skipped = 0
        for match in _BUN_COUNT.finditer(text):
            value = int(match.group(1))
            label = match.group(2).lower()
            if label.startswith("pass"):
                passed += value
            elif label.startswith("fail"):
                failed += value
            else:
                skipped += value
        if passed or failed or skipped or _BUN_RAN.search(text):
            return passed + failed, failed
        return None
    if kind == "playwright":
        normalized = _ANSI_ESCAPE.sub("", text)
        counts = [(int(value), label.lower()) for value, label in _PLAYWRIGHT_COUNT.findall(normalized)]
        if not counts:
            return None
        passed = sum(value for value, label in counts if label == "passed")
        failed = sum(value for value, label in counts if label == "failed")
        skipped = sum(value for value, label in counts if label == "skipped")
        if skipped:
            return passed + failed, failed + skipped
        return passed + failed, failed
    results = _CARGO_RESULT.findall(text)
    if not results:
        return None
    passed = sum(int(row[0]) for row in results)
    failed = sum(int(row[1]) for row in results)
    return passed + failed, failed


def _require_llvm_cases(stderr: str, stdout: str) -> None:
    # 実機でだけ動作する検査を、実装の完全名と突き合わせる。
    root = Path(__file__).resolve().parents[1] / "build"
    required = set()
    for path in root.glob("cargo_capacity_guard_llvm_*_cases.py"):
        for node in ast.parse(path.read_bytes()).body:
            if not isinstance(node, ast.ClassDef):
                continue
            for method in node.body:
                if isinstance(method, ast.FunctionDef) and method.name.startswith("test_"):
                    full = f"{path.stem}.{node.name}.{method.name}"
                    required.add(f"{method.name} ({full}) ... ok")
    lines = (stderr + "\n" + stdout).splitlines()
    if len(required) < 5 or any(lines.count(row) != 1 for row in required):
        raise ValueError("missing or incomplete native LLVM tests")
    if any(_UNITTEST_SKIPPED.search(row) for row in lines if row.startswith("OK (")):
        raise ValueError("skipped capacity guard tests")


def check_test_counts(dest: Path, commands: list[tuple[str, tuple[str, ...]]]) -> None:
    """Reject successful-looking evidence where an explicit test ran zero cases."""
    for index, (name, argv) in enumerate(commands):
        kind = _kind(argv)
        if kind is None:
            continue
        prefix = f"{index:03d}-{name}"
        try:
            stdout = (dest / f"{prefix}.stdout").read_text()
            stderr = (dest / f"{prefix}.stderr").read_text()
        except OSError as error:
            raise ValueError(f"missing output for {name}") from error
        counts = _counts(kind, stdout + "\n" + stderr)
        if counts is None:
            raise ValueError(f"could not find test summary for {name}")
        executed, failed = counts
        if failed:
            raise ValueError(f"test failures in {name}")
        if executed == 0:
            raise ValueError(f"no tests executed in {name}")
        if name == "capacity-guard-tests":
            _require_llvm_cases(stderr, stdout)
