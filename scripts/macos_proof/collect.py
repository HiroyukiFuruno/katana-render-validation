"""Collect an owner assertion on the Mac, leaving full command logs private."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

import owner_identity
import drawio_projection
from browser_workspace import browser_workspace
from execution import run_commands
from facts_workspace import facts_workspace
from fixtures import validation_fixtures
from github_api import Repository, Request
from java_runtime import bind_java_home
from plan import BROWSER, FACTS, Plan, check_workflow, plan_for
from receipt import accepted, body
from score_receipt import scoring
from test_counts import check_test_counts
from tool_identity import rust_environment, tool_identity

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from local_review_lock import review_lock


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def inspect_source(scope: dict) -> None:
    if (git("rev-parse", "HEAD") != scope["head"] or git("rev-parse", "HEAD^{tree}") != scope["tree"]
            or git("status", "--porcelain", "--untracked-files=all")
            or git("rev-parse", "--show-toplevel") != str(Path.cwd())):
        raise ValueError("require a clean checkout of the exact PR head")
    if hashlib.sha256(Path(scope["workflow"]).read_bytes()).hexdigest() != scope["workflow_sha256"]:
        raise ValueError("unexpected local workflow content")


def workspace_environment(plan: Plan, scope: dict, env: dict[str, str]) -> dict[str, str]:
    # 採点だけが一時作業先へ移る。通常検査は実際の選択版を照合し、コンパイラ設定を注入しない。
    if scoring(scope) or drawio_projection.applies(scope):
        return rust_environment(plan, env)
    return env


def measure(plan: Plan, scope: dict, dest: Path, baseline: Path | None) -> dict:
    root = Path.cwd()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("requires native Apple Silicon")
    version = platform.mac_ver()[0]
    if version.split(".")[0] not in {"26", "27"}:
        raise ValueError("unsupported macOS version")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "TMPDIR", "LANG") if k in os.environ}
    env.update(CI="true", PYTHONDONTWRITEBYTECODE="1")
    if "java" in dict(plan.tools):
        bind_java_home(env)
    env = workspace_environment(plan, scope, env)
    is_score = scoring(scope)
    if is_score:
        from mermaid_score import activate_launchers
    expected = plan.expected(scope)
    inspect_source(scope)
    tools = tool_identity(plan, env)
    with (dest / "source.json").open("x") as output:
        json.dump(expected, output, sort_keys=True)
    extra = {}
    start = int(time.time())
    with tempfile.TemporaryDirectory(prefix="scratch-", dir=dest) as directory:
        scratch = Path(directory)
        env.update(GITHUB_WORKSPACE=str(root), RUNNER_TEMP=directory)
        if any(args[0] == "cargo" for _, args in plan.commands):
            env["CARGO_TARGET_DIR"] = str(scratch / "target")
        commands = [(name, tuple(arg.replace("__SCRATCH__", str(scratch.relative_to(root))) for arg in args))
                    for name, args in plan.commands]
        with validation_fixtures(root, scope["workflow"], baseline, scratch) as setup:
            if "KATANA_CAPACITY_BASELINE" in setup:
                paths = [root / "scripts/build", root / "scripts/release",
                         Path(setup["KATANA_CAPACITY_BASELINE"]) / "scripts/build"]
                setup.update(__CARGO_TEMPORARY_BUILD_DIR_NEW_LAYOUT_OPT_OUT="1", RUSTFLAGS="-D warnings",
                             PYTHONPATH=os.pathsep.join(map(str, paths)))
            # 両ownerのJustfileは出力先をソース直下に固定しているため、専用の検査領域に閉じ込める。
            repo = scope["repo"].removeprefix(owner_identity.PREFIX)
            with ExitStack() as stack:
                work = root
                if is_score:
                    from mermaid_score import scoring_workspace
                    work, local = stack.enter_context(scoring_workspace(root, scope, scratch, env))
                    setup.update(local)
                elif drawio_projection.applies(scope):
                    from drawio_plan import drawio_workspace, read_proof
                    work, local = stack.enter_context(drawio_workspace(root, scope, dest))
                    setup.update(local)
                elif (repo, scope["workflow"]) == BROWSER:
                    work, browser = stack.enter_context(browser_workspace(root, scope, scratch))
                    setup.update(browser)
                elif FACTS.get(repo) == scope["workflow"]:
                    work = stack.enter_context(facts_workspace(root, scope["tree"]))
                results = run_commands(work, dest, commands, env | setup | {"GITHUB_WORKSPACE": str(work)},
                                       after_success=activate_launchers if is_score else None)
                check_test_counts(dest, commands)
                if is_score:
                    from mermaid_score import read_score
                    extra["score"] = read_score(dest, len(commands), scope["head"], setup["HTML_COMMIT"])
                elif drawio_projection.applies(scope):
                    extra["score"] = read_proof(dest, len(commands), scope["head"])
    for index, (name, _) in enumerate(commands):
        if name == "font-context":
            fonts = json.loads((dest / f"{index:03d}-{name}.stdout").read_bytes())
            if (fonts["schema"] != "krr-font-environment-v1" or fonts["cacheable"] is not True
                    or type(fonts["recordCount"]) is not int or fonts["recordCount"] < 1):
                raise ValueError("font inventory is not usable")
    inspect_source(scope)
    if (tool_identity(plan, env) != tools or plan.expected(scope) != expected
            or version != platform.mac_ver()[0]):
        raise ValueError("measurement inputs changed")
    return dict(expected, platform="darwin-arm64", os_version="macOS " + version,
                tools_sha256=tools, start=start, end=int(time.time()), results=results, **extra)


def collect(args: argparse.Namespace) -> None:
    source = Repository(args.repo)
    pr = source.api(f"pulls/{args.pr}")
    plan = plan_for(args.repo, args.workflow, base=pr["base"]["sha"])
    req = Request(args.repo, "collect", git("rev-parse", "HEAD"), pr["base"]["sha"], args.pr, args.workflow)
    initial, comments = source.read(req, comments=True)
    check_workflow(initial)
    if accepted(comments, plan.expected(initial), int(time.time())):
        print("Fresh local evidence already exists")
        return
    lock = Path.cwd() / ".moon/cache/krr-terminal-report.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.resolve() != lock:
        raise ValueError("lock cannot be redirected")
    with review_lock(lock):
        parent = Path.cwd() / "tmp/macos-evidence"
        parent.mkdir(parents=True, exist_ok=True)
        if parent.resolve(strict=True) != parent:
            raise ValueError("evidence directory cannot be redirected")
        dest = Path(tempfile.mkdtemp(dir=parent, prefix="owner-"))
        print("Private logs", dest, flush=True)
        payload = measure(plan, initial, dest, args.baseline)
    message = body(payload)
    with (dest / "receipt.txt").open("x") as proof:
        proof.write(message)
    if not args.publish:
        return
    current, comments = source.read(req, comments=True)
    inspect_source(initial)
    if current != initial or accepted(comments, plan.expected(initial), int(time.time())):
        raise ValueError("PR or receipt changed during the measurement")
    if not int(time.time()) - 86400 <= payload["start"] <= payload["end"] <= int(time.time()):
        raise ValueError("expired evidence")
    who = json.loads(subprocess.check_output(["gh", "api", "--hostname", "github.com", "user"]))
    if who["login"] != owner_identity.LOGIN or who["type"] != "User":
        raise ValueError("publication requires the owner")
    result = subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", f"repos/{args.repo}/issues/{args.pr}/comments",
         "--method", "POST", "--input", "-"], input=json.dumps({"body": message}).encode(),
    )
    comment = json.loads(result)
    final, comments = source.read(req, comments=True)
    if (initial != final or not accepted(comments, plan.expected(initial), int(time.time()))
            or not any(c["id"] == comment["id"] and c["body"] == message for c in comments)):
        raise ValueError("could not confirm the submitted evidence")
    print(comment["html_url"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--publish", action="store_true")
    collect(parser.parse_args())
