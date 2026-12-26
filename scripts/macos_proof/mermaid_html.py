"""Obtain the exact HTML source used by Mermaid macOS scoring."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import os
import re
import subprocess
import sys
from typing import Iterator


import owner_identity

HTML_REPOSITORY = f"https://github.com/{owner_identity.PREFIX}katana-render-html.git"
KRR_REPOSITORY = f"https://github.com/{owner_identity.PREFIX}katana-render-runtime.git"
KRR_REFERENCE = "805d199265c015b515af11f3e5db640a59203d04"
COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")


def _run(args: list[str], *, cwd: Path | None = None,
         env: dict[str, str] | None = None) -> str:
    result = subprocess.run(args, cwd=cwd, env=env, check=True,
                            capture_output=True, text=True)
    return result.stdout


def _selected_commit(work: Path, output: Path, env: dict[str, str]) -> str:
    command = [sys.executable, "-B", "scripts/mermaid/select_html_release.py"]
    _run(command, cwd=work, env=env)
    contents = output.read_text(encoding="utf-8")
    match = re.fullmatch(r"commit=([0-9a-f]{40})\n", contents)
    if match is None:
        raise ValueError("HTML selector did not emit one exact commit")
    return match.group(1)


def _git(repo: Path, *args: str) -> str:
    clean = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "LANG", "TMPDIR") if k in os.environ}
    return _run(["git", "-c", "core.hooksPath=/dev/null", "--no-replace-objects",
                 "-C", str(repo), *args], cwd=repo, env=clean)


def _borrow_runtime_history(owner: Path) -> None:
    # 分離元の履歴が手元にある場合だけ一時repoから読み、同じ固定refを公式remoteで確認する。
    for root in owner.parents:
        if root.name != "katana-render-runtime":
            continue
        gitdir = root / ".git"
        objects = gitdir / "objects"
        if (not objects.is_dir() or objects.resolve() != objects
                or (gitdir / "shallow").exists() or (objects / "info/alternates").exists()
                or "\n" in str(objects) or "\r" in str(objects)):
            return
        try:
            if _git(root, "cat-file", "-t", KRR_REFERENCE).strip() != "commit":
                return
        except subprocess.CalledProcessError:
            return
        with (owner / ".git/objects/info/alternates").open("x", encoding="utf-8") as out:
            out.write(str(objects) + "\n")
        return


def _verify_owner(owner: Path, commit: str) -> None:
    _assert_clean(owner)
    if _git(owner, "rev-parse", "HEAD").strip() != commit:
        raise ValueError("HTML owner HEAD differs from selected commit")
    _git(owner, "merge-base", "--is-ancestor", commit,
         "refs/remotes/origin/main")
    if _git(owner, "rev-parse", "refs/katana/html-split-source").strip() != KRR_REFERENCE:
        raise ValueError("KRR validation reference differs from workflow pin")


def _assert_clean(owner: Path) -> None:
    try:
        _git(owner, "diff", "--exit-code", "--quiet", "HEAD", "--")
    except subprocess.CalledProcessError as error:
        raise ValueError("HTML owner tracked worktree is dirty") from error
    if _git(owner, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("HTML owner worktree has untracked files")


@contextmanager
def html_source(work: Path, scratch: Path,
                env: dict[str, str]) -> Iterator[tuple[Path, str]]:
    """Yield a checked-out HTML owner and its exact protected revision."""
    script = work / "scripts/mermaid/select_html_release.py"
    if not work.is_dir() or not script.is_file():
        raise ValueError("Mermaid work directory lacks the HTML selector")
    owner = scratch / "html-owner"
    if owner.exists():
        raise ValueError("HTML owner scratch directory already exists")
    scratch.mkdir(parents=True, exist_ok=True)
    owner_env = dict(env)
    owner_env["REQUESTED_HTML_COMMIT"] = ""
    owner_env["GITHUB_EVENT_NAME"] = "push"
    output = scratch / "html-selection-output"
    owner_env["GITHUB_OUTPUT"] = str(output)
    commit = _selected_commit(work, output, owner_env)
    owner.mkdir()
    _git(owner, "init", "--quiet", "--template=")
    _git(owner, "remote", "add", "origin", HTML_REPOSITORY)
    _git(owner, "fetch", "--no-tags", "--no-recurse-submodules",
         "--no-write-fetch-head", "origin", "main:refs/remotes/origin/main")
    _git(owner, "merge-base", "--is-ancestor", commit,
         "refs/remotes/origin/main")
    _git(owner, "switch", "--detach", commit)
    _borrow_runtime_history(owner)
    _git(owner, "fetch", "--no-tags", "--no-recurse-submodules",
         "--no-write-fetch-head", KRR_REPOSITORY,
         f"{KRR_REFERENCE}:refs/katana/html-split-source")
    _verify_owner(owner, commit)
    try:
        yield owner, commit
    finally:
        _verify_owner(owner, commit)
