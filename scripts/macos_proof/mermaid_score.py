"""Run preflight and both official score inventories on one isolated Apple Silicon host."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import time
from typing import Iterator

from browser_workspace import LEGACY_BASE, _attach_history, _git
from facts_workspace import facts_workspace
from mermaid_html import html_source
from mermaid_projection import projection_bytes, validate_projection
from plan import Plan


def score_plan() -> Plan:
    tests = ("python3", "-B", "-m", "unittest", "discover", "-s")
    japanese = ("bun", "scripts/mermaid/score-japanese-preflight.ts")
    return Plan((
        ("bun-install", ("bun", "install", "--frozen-lockfile")),
        ("html-install", ("bash", "-ec", 'cd "$HTML_OWNER_ROOT" && bun install --frozen-lockfile')),
        ("cargo-fetch", ("rtk", "proxy", "cargo", "fetch", "--locked")),
        ("diagnostic-tests", (*tests, "scripts/mermaid", "-p", "score_*_test.py")),
        ("rustup-launchers", ("bash", "-ec", 'python3 -B scripts/mermaid/score_rustup.py "$HTML_OWNER_ROOT"')),
        ("observation-tests", (*tests, "scripts/build", "-p", "cargo_capacity_guard_native_cli_contract_test.py")),
        ("capacity", ("just", "capacity-admission")),
        ("native-preflight", ("just", "--command", "python3", "-B", "scripts/hooks/run_locked_command.py",
                              "--protect-root-producer", "--", "python3", "-B",
                              "scripts/mermaid/score_native_preflight.py")),
        ("chromium", ("bun", "run", "--bun", "node_modules/playwright/cli.js", "install", "chromium")),
        ("font-observation", (*japanese, "--observe-before")),
        ("font-acceptance", japanese),
        ("html-browser", ("bash", "-ec", 'cd "$HTML_OWNER_ROOT" && just browser-install')),
        ("full-score", ("bash", "-ec", 'bash scripts/mermaid/score_full.sh "$CONTROL" "$HTML_OWNER_ROOT" '
                        '"$HTML_COMMIT" "$MERMAID_COMMIT" "$RUN_LABEL"')),
        ("public-proof", ("bash", "-ec", 'cat "$CONTROL/public-proof.json"')),
    ), (
        ("bun", "1.4.5"), ("python3", "3.15.3"), ("node", "v26.15.1"), ("uv", "0.13.0"),
        ("rustc", "1.100.1"), ("cargo", "1.100.1"), ("rtk", "1.3.0"),
        ("bash", "5."), ("just", "1."), ("magick", "7."),
    ))


def score_environment(plan: Plan, env: dict[str, str]) -> dict[str, str]:
    # 一時ディレクトリごとのRustup選択で同じ版が別の実体を指すことを防ぐ。
    tools = dict(plan.tools)
    if tools["rustc"] != tools["cargo"]:
        raise ValueError("scoring requires one Rust toolchain")
    return dict(env, RUSTUP_TOOLCHAIN=tools["rustc"])


def activate_launchers(name: str, env: dict[str, str]) -> None:
    if name != "rustup-launchers":
        return
    scratch = Path(env["RUNNER_TEMP"])
    path = Path(env.pop("GITHUB_PATH"))
    if path.is_symlink() or path != scratch / "launcher-path":
        raise ValueError("unexpected Rustup launcher output")
    line, = path.read_text().splitlines()
    directory = Path(line)
    if directory.resolve(strict=True) != directory or directory.parent != scratch:
        raise ValueError("unexpected Rustup launcher directory")
    tools = [directory / tool for tool in ("rustup", "cargo", "rustc")]
    if (not all(tool.is_symlink() and tool.is_file() for tool in tools)
            or len({tool.resolve(strict=True) for tool in tools}) != 1):
        raise ValueError("inconsistent Rustup launchers")
    env["PATH"] = line + ":" + env["PATH"]


@contextmanager
def scoring_workspace(root: Path, scope: dict, scratch: Path,
                      env: dict[str, str]) -> Iterator[tuple[Path, dict[str, str]]]:
    with facts_workspace(root, scope["tree"]) as work:
        _attach_history(root, work, scope, legacy_base=LEGACY_BASE)
        (work / "tmp").mkdir(exist_ok=True)
        with html_source(work, scratch, env) as (html, commit):
            label = f'mermaid-full-{scope["pr"]}-{time.time_ns()}'
            control = work / "tmp/quality" / label
            control.mkdir(mode=0o700, parents=True)
            # 個人の言語設定を変更せず、両言語の実描画が一致した場合だけ採用する。
            yield work, dict(HTML_OWNER_ROOT=str(html), HTML_COMMIT=commit, CONTROL=str(control),
                             MERMAID_COMMIT=scope["head"], RUN_LABEL=label,
                             GITHUB_PATH=str(scratch / 'launcher-path'))
            if _git(work, "rev-parse", "HEAD") != scope["head"] or _git(work, "write-tree") != scope["tree"]:
                raise ValueError("Mermaid score source changed")


def read_score(dest: Path, count: int, head: str, html: str) -> dict:
    raw = (dest / f"{count - 1:03d}-public-proof.stdout").read_bytes()
    value = validate_projection(json.loads(raw), head, html)
    if projection_bytes(value) != raw:
        raise ValueError("unexpected public proof encoding")
    return value
