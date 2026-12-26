"""計測の失敗を、公開できるファイル名・行番号・種類に写す。"""
from __future__ import annotations

import ast
import re
from pathlib import Path


def paired_error_sites(stderr: str) -> list[dict[str, str | int]]:
    source_root = Path.cwd() / "html/node_modules/katana-render-validation/scripts/release"
    source_names = (
        "native_nextest_dependency_pair_gate.py", "native_nextest_dependency_collect.py",
        "native_coverage_cargo_artifact.py", "native_coverage_dependency_llvm.py",
        "native_coverage_dependency_source.py", "native_coverage_nextest_recording.py",
        "native_coverage_shared_dependency.py", "native_coverage_shared_workspace.py",
        "native_coverage_dependency_report.py", "native_coverage_result.py",
    )
    errors = re.findall(r"(?m)^paired coverage gate failed: ([^\r\n]*)$", stderr)
    frames = re.findall(r'(?m)^\s+File "[^"\n]*/([a-z0-9_]+\.py)", line ([0-9]{1,5}), in [a-zA-Z0-9_<>]+$', stderr)
    sites = set()
    for source_name in source_names:
        source = source_root / source_name
        try:
            if not source.is_file() or source.resolve() != source:
                continue
            with source.open("rb") as stream:
                content = stream.read(262145)
            if len(content) > 262144:
                continue
            tree = ast.parse(content)
        except (OSError, SyntaxError, ValueError, RecursionError):
            continue
        if "Traceback (most recent call last):" in stderr:
            sites.update((source_name, int(line), "traceback") for name, line in frames
                         if name == source_name and 1 <= int(line) <= content.count(b"\n") + 1)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call) or not node.exc.args:
                continue
            message = node.exc.args[0]
            if isinstance(message, ast.Constant) and isinstance(message.value, str):
                matched = message.value in errors
            elif isinstance(message, ast.JoinedStr):
                literals = [part.value for part in message.values if isinstance(part, ast.Constant)]
                pattern = "".join(re.escape(part.value) if isinstance(part, ast.Constant) else r"[^\r\n]*"
                                  for part in message.values)
                matched = sum(map(len, literals)) >= 16 and any(re.fullmatch(pattern, error) for error in errors)
            else:
                matched = False
            if matched:
                sites.add((source_name, node.lineno, "raised-message"))
    return [{"file": name, "line": line, "kind": kind} for name, line, kind in sorted(sites)[:20]]
