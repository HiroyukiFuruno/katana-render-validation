"""Bind the local candidate checkout to the reviewed GitHub commit."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from review_head_source import verify_tracked_tree
from review_head_types import ReviewAdmissionError


def _git(root: Path, executable: Path, *arguments: str) -> bytes:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    command = [str(executable), "--no-replace-objects", "--no-optional-locks", "-c", "core.fsmonitor=false", *arguments]
    try:
        result = subprocess.run(command, cwd=root, env=environment, capture_output=True,
                                check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReviewAdmissionError("candidate Git query failed") from error
    if result.returncode != 0:
        raise ReviewAdmissionError("candidate Git query failed")
    return result.stdout


def _remote_name(value: str) -> str:
    for prefix in ("https://github.com/", "ssh://git@github.com/", "git@github.com:"):
        if value.startswith(prefix):
            name = value.removeprefix(prefix).removesuffix(".git").strip("/")
            if re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name) is not None:
                return name.lower()
    raise ReviewAdmissionError("candidate repository remote is invalid")


def _require_clean(root: Path, executable: Path) -> None:
    if (_git(root, executable, "status", "--porcelain=v1", "--untracked-files=all")
            or _git(root, executable, "for-each-ref", "--format=%(refname)", "refs/replace/")):
        raise ReviewAdmissionError("candidate checkout is dirty or has replacement refs")
    for option in ("-v", "-f"):
        entries = _git(root, executable, "ls-files", option, "-z").split(b"\0")
        if any(len(entry) < 3 or entry[0:1] != b"H" or entry[1:2] != b" " for entry in entries if entry):
            raise ReviewAdmissionError("candidate index has unsupported flags")


def require_checkout(root: Path, head: str, repository: str | None = None, *,
                     git_executable: Path, verify_source: bool = False) -> int | None:
    if (not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir()
            or not git_executable.is_absolute() or re.fullmatch(r"[0-9a-f]{40}", head) is None):
        raise ReviewAdmissionError("candidate checkout identity is invalid")
    try:
        top = Path(_git(root, git_executable, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve(strict=True)
        current = _git(root, git_executable, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
        remote = _git(root, git_executable, "remote", "get-url", "origin").decode("utf-8").strip()
    except UnicodeError as error:
        raise ReviewAdmissionError("candidate Git identity is invalid") from error
    if top != root or current != head:
        raise ReviewAdmissionError("candidate checkout HEAD differs")
    name = _remote_name(remote)
    if repository is not None and name != repository.lower():
        raise ReviewAdmissionError("candidate repository differs from reviewed repository")
    _require_clean(root, git_executable)
    if not verify_source:
        return None
    count = verify_tracked_tree(root, _git(root, git_executable, "ls-tree", "-r", "-z", head))
    if _git(root, git_executable, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip() != head:
        raise ReviewAdmissionError("candidate checkout HEAD changed during verification")
    _require_clean(root, git_executable)
    return count
