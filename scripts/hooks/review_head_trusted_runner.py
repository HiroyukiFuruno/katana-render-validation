"""Run review admission from a verified installation outside the candidate checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

MODULES = ("review_head_admission", "review_head_binary", "review_head_checkout", "review_head_cli", "review_head_fallback",
           "review_head_formal", "review_head_github", "review_head_origin", "review_head_receipts",
           "review_head_source", "review_head_threads", "review_head_trusted_runner", "review_head_types")


def _stamp(value: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def _read_tool(directory: Path, target: Path, isolated: int) -> tuple[str, dict[str, bytes]]:
    if (isolated != 1 or not target.is_absolute() or target.resolve(strict=True) != target or not target.is_dir()
            or not directory.is_absolute() or directory.resolve(strict=True) != directory
            or directory.is_relative_to(target)):
        raise ValueError("trusted tool invocation is invalid")
    directory_stamp = directory.lstat()
    if not stat.S_ISDIR(directory_stamp.st_mode):
        raise ValueError("trusted tool installation is not a directory")
    expected_names = {name + ".py" for name in MODULES}
    if {entry.name for entry in directory.iterdir()} != expected_names:
        raise ValueError("trusted tool installation contains unexpected files")
    records: list[tuple[str, str, int]] = []
    sources: dict[str, bytes] = {}
    for name in MODULES:
        path = directory / (name + ".py")
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or path.resolve(strict=True) != path:
            raise ValueError("trusted review module is not a canonical regular file")
        data = path.read_bytes()
        if _stamp(before) != _stamp(path.lstat()):
            raise ValueError("trusted review module changed during authentication")
        sources[name] = data
        records.append((name + ".py", hashlib.sha256(data).hexdigest(), len(data)))
    encoded = json.dumps(records, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if (_stamp(directory_stamp) != _stamp(directory.lstat())
            or {entry.name for entry in directory.iterdir()} != expected_names):
        raise ValueError("trusted tool installation changed during authentication")
    return hashlib.sha256(encoded).hexdigest(), sources


def fingerprint_tool(directory: Path, target: Path, isolated: int) -> str:
    return _read_tool(directory, target, isolated)[0]


def measure_tool(directory: Path, target: Path, expected_sha256: str, isolated: int) -> str:
    if re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None:
        raise ValueError("trusted tool digest is invalid")
    actual = fingerprint_tool(directory, target, isolated)
    if actual != expected_sha256:
        raise ValueError("trusted review tool source differs")
    return actual


class _Loader(Protocol):
    def load_verified_modules(self, directory: Path, sources: dict[str, bytes]) -> None: ...


class _ReviewCli(Protocol):
    def verify(self, target_root: Path, github_cli: Path, github_cli_sha256: str, git_executable: Path,
               git_sha256: str, tool_sha256: str,
               repository_id: int, pull_request: int, base_sha: str, head_sha: str,
               purpose: str) -> dict[str, object]: ...

    def require_checkout(self, root: Path, head: str, repository: str | None = None, *,
                         git_executable: Path, verify_source: bool = False) -> int | None: ...

    def require_git(self, path: Path, expected_sha256: str, target_root: Path) -> None: ...


def _load_verified_cli(directory: Path, sources: dict[str, bytes]) -> _ReviewCli:
    if "review_head_origin" in sys.modules:
        raise ValueError("trusted review loader is already present")
    module = ModuleType("review_head_origin")
    module.__file__ = str(directory / "review_head_origin.py")
    sys.modules["review_head_origin"] = module
    try:
        # WHY: the loader runs only the immutable bytes covered by the external tool digest.
        exec(compile(sources["review_head_origin"], module.__file__, "exec"), module.__dict__)
        cast(_Loader, module).load_verified_modules(directory, sources)
        return cast(_ReviewCli, sys.modules["review_head_cli"])
    except BaseException:
        sys.modules.pop("review_head_origin", None)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repository-id", type=int, required=True)
    parser.add_argument("--pull-request", type=int, required=True)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--purpose", choices=("validation", "release"), required=True)
    parser.add_argument("--target-root", type=Path, required=True)
    parser.add_argument("--tool-source-sha256", required=True)
    parser.add_argument("--github-cli", type=Path, required=True)
    parser.add_argument("--github-cli-sha256", required=True)
    parser.add_argument("--git-executable", type=Path, required=True)
    parser.add_argument("--git-sha256", required=True)
    args = parser.parse_args()
    try:
        script = Path(__file__).resolve(strict=True)
        directory = script.parent
        digest, sources = _read_tool(directory, args.target_root, sys.flags.isolated)
        if digest != args.tool_source_sha256:
            raise ValueError("trusted review tool source differs")
        cli = _load_verified_cli(directory, sources)
        result = cli.verify(args.target_root, args.github_cli, args.github_cli_sha256,
                            args.git_executable, args.git_sha256, digest,
                            args.repository_id, args.pull_request, args.base_sha, args.head_sha, args.purpose)
        expected = {"repositoryId", "repository", "pullRequest", "baseSha", "headSha", "purpose",
                    "reviewSnapshotSha256", "toolSourceSha256", "reviewComplete", "unresolvedThreads",
                    "changesRequested", "verifiedSourceFiles", "githubCliSha256", "gitSha256", "ignoredInputsVerified"}
        if (set(result) != expected or type(result.get("repositoryId")) is not int
                or result.get("repositoryId") != args.repository_id
                or type(result.get("pullRequest")) is not int or result.get("pullRequest") != args.pull_request
                or result.get("baseSha") != args.base_sha
                or result.get("headSha") != args.head_sha or result.get("purpose") != args.purpose
                or result.get("toolSourceSha256") != args.tool_source_sha256
                or result.get("githubCliSha256") != args.github_cli_sha256
                or result.get("gitSha256") != args.git_sha256
                or result.get("ignoredInputsVerified") is not False
                or result.get("reviewComplete") is not True or type(result.get("unresolvedThreads")) is not int
                or result.get("unresolvedThreads") != 0 or type(result.get("changesRequested")) is not int
                or result.get("changesRequested") != 0 or not isinstance(result.get("repository"), str)
                or type(result.get("verifiedSourceFiles")) is not int
                or cast(int, result["verifiedSourceFiles"]) <= 0
                or not isinstance(result.get("reviewSnapshotSha256"), str)
                or re.fullmatch(r"[0-9a-f]{64}", cast(str, result["reviewSnapshotSha256"])) is None):
            raise ValueError("review admission subprocess result differs")
        measure_tool(directory, args.target_root, args.tool_source_sha256, sys.flags.isolated)
        cli.require_git(args.git_executable, args.git_sha256, args.target_root)
        cli.require_checkout(args.target_root, args.head_sha, cast(str, result["repository"]),
                             git_executable=args.git_executable)
        cli.require_git(args.git_executable, args.git_sha256, args.target_root)
    except (OSError, ValueError, ImportError, SyntaxError, TypeError):
        print("review admission failed", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
