"""Verify review and candidate source using already authenticated tool modules."""
from __future__ import annotations

from pathlib import Path

from review_head_binary import require_git, require_github_cli
from review_head_checkout import require_checkout
from review_head_github import authenticate_review
from review_head_types import ReviewAdmissionError


def verify(target_root: Path, github_cli: Path, github_cli_sha256: str, git_executable: Path,
           git_sha256: str, tool_sha256: str,
           repository_id: int, pull_request: int, base_sha: str, head_sha: str,
           purpose: str) -> dict[str, object]:
    require_github_cli(github_cli, github_cli_sha256, target_root)
    require_git(git_executable, git_sha256, target_root)
    source_files = require_checkout(target_root, head_sha, git_executable=git_executable, verify_source=True)
    if type(source_files) is not int or source_files <= 0:
        raise ReviewAdmissionError("reviewed source verification did not complete")
    result = authenticate_review(github_cli, repository_id, pull_request, base_sha, head_sha, purpose)
    repository = result.get("repository")
    if not isinstance(repository, str):
        raise ReviewAdmissionError("reviewed repository is invalid")
    require_checkout(target_root, head_sha, repository, git_executable=git_executable)
    require_github_cli(github_cli, github_cli_sha256, target_root)
    require_git(git_executable, git_sha256, target_root)
    result["toolSourceSha256"] = tool_sha256
    result["githubCliSha256"] = github_cli_sha256
    result["gitSha256"] = git_sha256
    result["verifiedSourceFiles"] = source_files
    result["ignoredInputsVerified"] = False
    return result
