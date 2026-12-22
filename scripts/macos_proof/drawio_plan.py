"""Run the native and scoring jobs as one receipt for drawio.yml."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
from typing import Iterator

from browser_workspace import _attach_history, _git
from drawio_projection import encode, validate
from facts_workspace import facts_workspace
from plan import Plan


LEGACY_BASE = "dd8dbc4eaf9a46902a440c8d063f7b94a80deba9"


def combined(native: Plan, base: str) -> Plan:
    # ローカル側でOS設定を変更せず、日本語が第一言語であることを確認する。
    locale = ('test "$(defaults read NSGlobalDomain AppleLocale)" = ja_JP && '
              'defaults read NSGlobalDomain AppleLanguages | sed -n 2p | grep -Eq '
              r"""'^[[:space:]]*"ja-JP",?[[:space:]]*$'""")
    projection = 'python3 -EB "$REPORT_SCRIPT" "$SCORE_HEAD" "$SCORE_TREE" "$REPORT_DEST"'
    return Plan(native.commands + (
        ("bun-install", ("bun", "install", "--frozen-lockfile")),
        ("length-tests", ("just", "source-lines-test")),
        ("lengths", ("just", "source-lines", base)),
        ("bundle", ("bun", "run", "scripts/runtime-bundles/bundle-runtime.ts",
                    "--check", "--classic-generation-evidence")),
        ("chromium", ("bun", "run", "--bun", "playwright", "install", "chromium")),
        ("imagemagick", ("magick", "-version")),
        ("language", ("bash", "-ec", locale)),
        ("build", ("just", "drawio-build")),
        ("script-tests", ("bun", "test", "--path-ignore-patterns", "tmp/**", "./scripts/drawio/")),
        ("generator", ("bash", "-ec",
                       'digest="$(bun scripts/drawio/official-generator-fingerprint.ts)"; '
                       '[[ "$digest" =~ ^[0-9a-f]{64}$ ]] && echo "$digest" || exit 1')),
        ("representative", ("just", "drawio-compare-ci")),
        ("full", ("just", "drawio-compare-full")),
        ("public-proof", ("bash", "-ec", projection)),
    ), native.tools + (
        ("node", "v26.15.1"), ("bun", "1.4.5"), ("python3", "3.15.3"), ("just", "1."), ("magick", "7."),
    ))


@contextmanager
def drawio_workspace(root: Path, scope: dict, dest: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    cache = root / ".cache/drawio-official"
    if cache.resolve() != cache:
        raise ValueError("invalid official image cache")
    with facts_workspace(root, scope["tree"]) as work:
        _attach_history(root, work, scope, legacy_base=LEGACY_BASE)
        yield work, {
            "DRAWIO_REFERENCE_CACHE_ROOT": str(cache),
            "REPORT_SCRIPT": str(Path(__file__).resolve().with_name("drawio_projection.py")),
            "REPORT_DEST": str(dest / "scoring"),
            "SCORE_HEAD": scope["head"],
            "SCORE_TREE": scope["tree"],
        }
        if _git(work, "rev-parse", "HEAD") != scope["head"] or _git(work, "write-tree") != scope["tree"]:
            raise ValueError("Draw.io source changed during inspection")


def read_proof(dest: Path, count: int, head: str) -> dict:
    output = (dest / f"{count - 1:03d}-public-proof.stdout").read_bytes()
    value = validate(json.loads(output), head)
    if output != encode(value):
        raise ValueError("unexpected Draw.io proof encoding")
    return value
