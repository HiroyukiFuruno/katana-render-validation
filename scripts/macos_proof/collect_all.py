"""Draft のリポジトリ単位で、既存の Apple Silicon 検査を実行する。"""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

from consumer_workflow import REVIEWED, verify_consumer
from owner_identity import PREFIX, REPOSITORY
from plan import VERIFIED_WORKFLOWS, check_workflow, plan_for

RUNTIME = PREFIX + "katana-render-runtime"
RUNTIME_PRODUCER = Path("scripts/release/local_macos_evidence.py")


def workflows(root: Path, repo: str) -> tuple[str, ...]:
    if not REPOSITORY.fullmatch(repo):
        raise ValueError("expected the current repository owner")
    if repo == RUNTIME:
        if not (root / RUNTIME_PRODUCER).is_file():
            raise ValueError("missing KRR evidence producer")
        workflow = ".github/workflows/test-and-build.yml"
        if not (root / workflow).is_file():
            raise ValueError("missing KRR CI workflow")
        return (workflow,)
    project = repo.removeprefix(PREFIX)
    registry = VERIFIED_WORKFLOWS | REVIEWED
    paths = tuple(f".github/workflows/{stem}.yml" for name, stem in registry if name == project)
    if not paths:
        raise ValueError("no registered macOS workflow")
    linked = {
        f.relative_to(root).as_posix()
        for f in (root / ".github/workflows").iterdir()
        if f.is_file() and f.suffix in {".yml", ".yaml"} and b"/actions/macos-proof" in f.read_bytes()
    }
    if linked != set(paths):
        raise ValueError("registered workflows differ from the checkout")
    for path in paths:
        content = (root / path).read_bytes()
        scope = dict(repo=repo, workflow=path, workflow_sha256=hashlib.sha256(content).hexdigest())
        if (project, Path(path).stem) in REVIEWED:
            verify_consumer(scope, content)
        check_workflow(scope)
    return paths


def command_env(required: str | None) -> dict[str, str]:
    env = os.environ.copy()
    if not required:
        return env
    # 共有 CI は Python 系列が複数ある。実際の版と実行ファイルは各検査の前後にも確認する。
    series = ".".join(required.split(".")[:2])
    binary = shutil.which("python" + series)
    if not binary:
        return env
    executable = Path(subprocess.check_output(
        [binary, "-IB", "-c", "import sys\nprint(sys.executable)"], text=True,
    ).strip())
    for folder in (executable.parent, executable.parent.parent / "libexec/bin", Path(binary).parent):
        alias = folder / "python3"
        if alias.is_file() and alias.samefile(executable):
            env["PATH"] = str(folder) + os.pathsep + env["PATH"]
            break
    return env


def run(args: argparse.Namespace) -> None:
    root = Path.cwd()
    paths = workflows(root, args.repo)
    for path in paths:
        print(args.repo, path, flush=True)
    if args.check:
        return
    if not args.pr or args.pr < 1:
        raise ValueError("a positive Draft PR number is required")
    common = ["--repo", args.repo, "--pr", str(args.pr)]
    if args.publish:
        common.append("--publish")
    if args.repo == RUNTIME:
        subprocess.run([sys.executable, "-B", str(RUNTIME_PRODUCER), *common], check=True)
        return
    producer = Path(__file__).with_name("collect.py")
    base = subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", f"repos/{args.repo}/pulls/{args.pr}", "--jq", ".base.sha"],
        text=True,
    ).strip()
    for path in paths:
        plan = plan_for(args.repo, path, base=base)
        command = [sys.executable, "-B", str(producer), *common, "--workflow", path]
        if args.baseline:
            command.extend(["--baseline", str(args.baseline)])
        subprocess.run(command, env=command_env(dict(plan.tools).get("python3")), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int)
    parser.add_argument("--baseline", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only check local workflow registration")
    mode.add_argument("--publish", action="store_true", help="publish using the existing producer")
    run(parser.parse_args())
