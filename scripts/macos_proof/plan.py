"""Declarative command groups shared by the local producer and the verifier."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from consumer_workflow import REVIEWED


# 手順の変更時には、ローカルの検査内容が引き続き全ステップを満たすか確認する。
VERIFIED_WORKFLOWS = {
    ("katana-render-validation", "managed-validation-hooks"):
        "d43466c2db7ed491c85ff6477ccdb8e71d892829fe80be31e260db2262412d7f",
    ("katana-render-validation", "runtime-unused"):
        "064c0231b10a7708fcb29a6ee2779f581f20ccafc5cacfb88473af0cb42f4849",
    ("katana-render-validation", "cargo-capacity-guard"):
        "200534045d7e0ee8f432e4a1c9fffcef4c0e7c44281fdeef28c107debfc86598",
    ("katana-render-validation", "native-coverage"):
        "f6e1cea24a29a811c1e23b96f1a0180dd7b47ae3f83057c15981a117645a76ed",
    ("katana-render-validation", "rust-facts"):
        "6ee42bf3b4d4bae2bb15bf3e83620708cc392e0fb0e0b0b94072bdebe9c5af5d",
    ("katana-render-validation", "local-macos-evidence"):
        "600395c28a5ddc367069924e81208013cdc7b805111f6bafe32f9ccd1dacca85",
    ("katana-render-validation", "native-process-proof"):
        "f4bc1fcac88aef4fb7d2a7e709e12df376eaf556a99b80d2176425bdd4426d6a",
    ("katana-render-validation", "runtime-module-syntax"):
        "b2786690f5973e099d6ff1dde9312aeaf573dc89012f0d689d8d0f14f1ea72a4",
}


def check_workflow(scope: dict) -> None:
    name = scope["repo"].removeprefix("HiroyukiFuruno/")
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
    tools = (("rustc", "1.100.1"), ("cargo", "1.100.1"))
    if workspace:
        extra = (("svg-format", ("python", "scripts/svg_format.py")),
                 ("svg-format-test", ("python", "-m", "unittest", "discover", "-s", "scripts",
                                      "-p", "test_svg_format.py")))
        tools += (("python", "3."),)
    clippy = ("clippy", ("cargo", "clippy", "--locked", *workspace, "--all-targets", *features, "--", "-D", "warnings"))
    tests = ("test", ("cargo", "test", "--locked", *workspace, *targets, *features, *serial))
    return Plan((fmt, *extra, clippy, tests), tools)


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
    repo = repository.removeprefix("HiroyukiFuruno/")
    if repository != "HiroyukiFuruno/" + repo:
        raise ValueError("unregistered repository")
    if repo in NATIVE and workflow == f".github/workflows/{NATIVE[repo]}.yml":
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
