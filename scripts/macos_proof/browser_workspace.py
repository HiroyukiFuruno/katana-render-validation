"""Bind an isolated Mermaid working directory to its PR history and SVG inputs."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import re
import subprocess
from typing import Iterator

import owner_identity
from facts_workspace import facts_workspace


LEGACY_BASE = "9958b7ac340bbadd642dbbb58d51866d354e2099"
SVG_SOURCE = f"https://github.com/{owner_identity.PREFIX}katana-svg-engine.git"
SVG_COMMIT = "ab6002d8b2a7b3a93eb7a8ea2f1693bd9863cf15"


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(root), *args],
        text=True, stderr=subprocess.PIPE,
    ).strip()


def _attach_history(root: Path, work: Path, scope: dict, *, legacy_base: str) -> None:
    head, base = scope["head"], scope["base"]
    if not all(re.fullmatch(r"[0-9a-f]{40}", value) for value in (head, base)):
        raise ValueError("invalid browser revision")
    # 行数検査が読む履歴とindexは検査用コピーに限定する。
    _git(work, "init", "--quiet", "--template=")
    _git(work, "fetch", "--no-tags", "--no-recurse-submodules", root.as_uri(), head)
    if (_git(work, "rev-parse", "FETCH_HEAD") != head
            or _git(work, "rev-parse", "FETCH_HEAD^{tree}") != scope["tree"]
            or _git(work, "rev-parse", "--is-shallow-repository") != "false"):
        raise ValueError("incomplete browser history")
    # 旧基準を含まないbaseではCIが別の比較元を選ぶため、ローカル結果を使わない。
    _git(work, "merge-base", "--is-ancestor", legacy_base, base)
    _git(work, "merge-base", "--is-ancestor", base, head)
    _git(work, "update-ref", "HEAD", head)
    _git(work, "read-tree", head)


def _svg_source(scratch: Path) -> Path:
    fixture = scratch / "katana-svg-source-fixtures"
    fixture.mkdir()
    _git(fixture, "init", "--quiet", "--template=")
    _git(fixture, "fetch", "--depth", "1", "--no-tags", "--no-recurse-submodules", SVG_SOURCE, SVG_COMMIT)
    if _git(fixture, "rev-parse", "FETCH_HEAD") != SVG_COMMIT:
        raise ValueError("SVG fixture commit changed")
    return fixture


@contextmanager
def browser_workspace(root: Path, scope: dict, scratch: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    with facts_workspace(root, scope["tree"]) as work:
        _attach_history(root, work, scope, legacy_base=LEGACY_BASE)
        fixture = _svg_source(scratch)
        yield work, {"KATANA_SVG_ENGINE_SOURCE_REPO": str(fixture)}
        if (_git(work, "rev-parse", "HEAD") != scope["head"]
                or _git(work, "write-tree") != scope["tree"]
                or _git(fixture, "rev-parse", "FETCH_HEAD") != SVG_COMMIT):
            raise ValueError("browser source changed during inspection")
