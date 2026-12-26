"""Declarative command groups shared by the local producer and the verifier."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import owner_identity
from consumer_workflow import REVIEWED


RUST_RELEASE = "1.101.0"
RUST = (("rustc", RUST_RELEASE), ("cargo", RUST_RELEASE))


# 手順の変更時には、ローカルの検査内容が引き続き全ステップを満たすか確認する。
VERIFIED_WORKFLOWS = {
    ("katana-render-validation", "managed-validation-hooks"):
        "448b0d629f4eadef8e01abb7e7bc4bee635ec07019f3dfced7274ce08daae97f",
    ("katana-render-validation", "runtime-unused"):
        "15a3b265842a427fc8ef4029c2851110be07231fa9b6bcd8237b64dd4ce61ab3",
    ("katana-render-validation", "cargo-capacity-guard"):
        "340f4cfc5f7bde7fda420076efb63000c233db1f900d3cb3894d6d7318d52631",
    ("katana-render-validation", "native-coverage"):
        "43addda75719238983b5dfd6b31e367ed6ed55674829ad1e62cd65218803ea29",
    ("katana-render-validation", "rust-facts"):
        "68f9fc8687da1ab659ea4c80cf20122e594d6cca7f1eec20b8363bd01c7b43c6",
    ("katana-render-validation", "local-macos-evidence"):
        "7cfd73fe3604ffbcf37ac03f6340b861f22438f899e9ad43cb249e7c356b5fc3",
    ("katana-render-validation", "native-process-proof"):
        "48f6a0676e82d976d594ef107cdc07c526cc178de6f24ffcc3a1add23e8c0794",
    ("katana-render-validation", "runtime-module-syntax"):
        "b6719e7669fe58496a8c3633241dd5443c3a2c88f2e3b5418e88fec12eea33cf",
}


def check_workflow(scope: dict) -> None:
    name = scope["repo"].removeprefix(owner_identity.PREFIX)
    # 外部リポジトリはRepository.readが取得した原本と照合する。
    if (name, Path(scope["workflow"]).stem) in REVIEWED:
        return
    registered = VERIFIED_WORKFLOWS.get((name, Path(scope["workflow"]).stem))
    if not registered or scope["workflow_sha256"] != registered:
        raise ValueError("review command coverage for this workflow first")


@dataclass(frozen=True)
class Plan:
    commands: tuple[tuple[str, tuple[str, ...]], ...]
    tools: tuple[tuple[str, str], ...]

    def expected(self, scope: dict) -> dict:
        root = Path(__file__).resolve().parent
        code = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in root.glob("*.py") if not p.name.endswith("_test.py")}
        spec = json.dumps([self.commands, self.tools, code], sort_keys=True).encode()
        return dict(scope, plan_sha256=hashlib.sha256(spec).hexdigest(),
                    commands=[label for label, _ in self.commands])


def _rust(repo: str) -> Plan:
    workspace = ("--workspace",) if repo == "katana-svg-engine" else ()
    features = () if repo in {"katana-render-drawio", "katana-render-contract"} else ("--all-features",)
    targets = ("--all-targets",) if repo in {
        "katana-render-html", "katana-render-drawio", "katana-render-mermaid", "katana-render-mathjax"
    } else ()
    serial = ("--", "--test-threads=1") if repo in {
        "katana-render-html", "katana-render-drawio", "katana-render-mermaid"
    } else ()
    fmt = ("format", ("cargo", "fmt", "--all", "--", "--check"))
    extra = ()
    # 他の所有リポジトリの登録済み手順は、それぞれのCI更新時に移行する。
    tools = RUST if repo in {"katana-svg-engine", "katana-render-drawio"} else (
        ("rustc", "1.100.1"), ("cargo", "1.100.1"),
    )
    if workspace:
        extra = (("svg-format", ("python", "scripts/svg_format.py")),
                 ("svg-format-test", ("python", "-m", "unittest", "discover", "-s", "scripts",
                                      "-p", "test_svg_format.py")))
        tools += (("python", "3."),)
    clippy = ("clippy", ("cargo", "clippy", "--locked", *workspace, "--all-targets", *features, "--", "-D", "warnings"))
    tests = ("test", ("cargo", "test", "--locked", *workspace, *targets, *features, *serial))
    return Plan((fmt, *extra, clippy, tests), tools)


SCORE = ("katana-render-mermaid", ".github/workflows/mermaid-full-scoring.yml")
BROWSER = ("katana-render-mermaid", ".github/workflows/mermaid-official-browser.yml")


FACTS = {
    "katana-render-mathjax": ".github/workflows/mathjax-validation.yml",
    "katana-render-mermaid": ".github/workflows/mermaid-rust-facts.yml",
}


NATIVE = {
    "katana-svg-engine": "svg-engine",
    "katana-js-runtime": "js-runtime",
    "katana-diagram-bridge": "diagram-bridge",
    "katana-render-support": "runtime-support",
    "katana-render-contract": "contract",
    "katana-render-mermaid": "mermaid-native",
    "katana-render-drawio": "drawio",
    "katana-render-html": "html-native",
    "katana-render-mathjax": "mathjax",
}


def plan_for(repository: str, workflow: str, *, base: str = "") -> Plan:
    repo = repository.removeprefix(owner_identity.PREFIX)
    if repository != owner_identity.PREFIX + repo:
        raise ValueError("unregistered repository")
    if (repo, workflow) == SCORE:
        from mermaid_score import score_plan
        return score_plan()
    if (repo, workflow) == BROWSER:
        from browser_plan import browser_plan
        return browser_plan(base)
    if repo in FACTS and FACTS[repo] == workflow:
        from facts_plan import facts_plan
        return facts_plan(repo)
    if repo in NATIVE and workflow == f".github/workflows/{NATIVE[repo]}.yml":
        if repo == "katana-render-drawio":
            from drawio_plan import combined
            return combined(_rust(repo), base)
        return _rust(repo)
    if repo == "katana-render-plantuml" and workflow == ".github/workflows/plantuml.yml":
        from plantuml_plan import plantuml_plan
        return plantuml_plan()
    if repo == "katana-render-validation":
        if workflow == ".github/workflows/runtime-module-syntax.yml":
            return Plan((
                ("bun-install", ("bun", "install", "--frozen-lockfile")),
                ("module-syntax", ("bun", "test", "--path-ignore-patterns", "tmp/**",
                                   "./scripts/runtime-module-syntax/runtime_module_syntax_test.ts")),
            ), (("bun", "1.4.5"),))
        if workflow == ".github/workflows/native-process-proof.yml":
            return Plan((
                ("process-tests", ("python3", "-B", "-m", "unittest", "discover", "-s",
                                   "scripts/native-process", "-p", "*_test.py", "-v")),
            ), (("python3", "3.13."),))
        if (repo, Path(workflow).stem) in VERIFIED_WORKFLOWS:
            from validation_plan import validation_plan
            return validation_plan(Path(workflow).stem, base)
    raise ValueError("no local inspection plan for this workflow")
