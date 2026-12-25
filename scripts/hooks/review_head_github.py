"""Fetch GitHub review state without exposing credentials or raw API data."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import cast

from review_head_admission import pull_identity, review_decision
from review_head_types import ReviewAdmissionError, strict_json

THREAD_QUERY = (
    "query($owner:String!,$repo:String!,$number:Int!,$endCursor:String){"
    "repository(owner:$owner,name:$repo){pullRequest(number:$number){"
    "reviewThreads(first:100,after:$endCursor){nodes{id isResolved}"
    "pageInfo{hasNextPage endCursor}}}}}"
)


def _request(executable: Path, arguments: list[str]) -> object:
    try:
        result = subprocess.run([str(executable), "api", "--hostname", "github.com", *arguments],
                                capture_output=True, text=True, encoding="utf-8", check=False, timeout=60)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as error:
        raise ReviewAdmissionError("GitHub review query failed") from error
    if result.returncode != 0:
        raise ReviewAdmissionError("GitHub review query failed")
    return strict_json(result.stdout)


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ReviewAdmissionError(label + " is invalid")
    return cast(dict[str, object], value)


def _pages(value: object) -> list[object]:
    if not isinstance(value, list) or not value:
        raise ReviewAdmissionError("GitHub REST pagination is incomplete")
    result: list[object] = []
    seen: set[int] = set()
    for page in value:
        if not isinstance(page, list):
            raise ReviewAdmissionError("GitHub REST pagination is incomplete")
        for item in page:
            if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0:
                raise ReviewAdmissionError("GitHub REST item identity is invalid")
            identifier = cast(int, item["id"])
            if identifier in seen:
                raise ReviewAdmissionError("GitHub REST item identity is duplicated")
            seen.add(identifier)
            result.append(item)
    return result


def _review_snapshot(executable: Path, name: str, owner: str, repo: str,
                     number: int) -> tuple[list[object], list[object], object]:
    path = f"repos/{name}/pulls/{number}"
    comments = _pages(_request(executable, ["--paginate", "--slurp", f"repos/{name}/issues/{number}/comments?per_page=100"]))
    reviews = _pages(_request(executable, ["--paginate", "--slurp", f"{path}/reviews?per_page=100"]))
    pages = _request(executable, ["graphql", "--paginate", "--slurp", "-f", f"query={THREAD_QUERY}",
                      "-F", f"owner={owner}", "-F", f"repo={repo}", "-F", f"number={number}",
                      "-F", "endCursor=null"])
    return comments, reviews, pages


def _snapshot_sha256(snapshot: tuple[list[object], list[object], object]) -> str:
    try:
        data = json.dumps(snapshot, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                          allow_nan=False).encode("ascii")
    except (TypeError, ValueError) as error:
        raise ReviewAdmissionError("GitHub review snapshot is invalid") from error
    return hashlib.sha256(data).hexdigest()


def authenticate_review(executable: Path, repository_id: int, number: int, base_sha: str, head_sha: str,
                        purpose: str) -> dict[str, object]:
    """Re-query GitHub and admit only the specified reviewed PR identity."""
    if type(repository_id) is not int or repository_id <= 0 or type(number) is not int or number <= 0:
        raise ReviewAdmissionError("expected repository or PR identity is invalid")
    repository = _object(_request(executable, [f"repositories/{repository_id}"]), "repository")
    name = repository.get("full_name")
    if (type(repository.get("id")) is not int or repository.get("id") != repository_id
            or not isinstance(name, str) or re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name) is None):
        raise ReviewAdmissionError("repository identity differs")
    owner, repo = name.split("/", 1)
    path = f"repos/{name}/pulls/{number}"
    before = _object(_request(executable, [path]), "pull request")
    identity = pull_identity(before, repository_id, number, base_sha, head_sha, purpose)
    snapshot = _review_snapshot(executable, name, owner, repo, number)
    middle = _request(executable, [path])
    if pull_identity(middle, repository_id, number, base_sha, head_sha, purpose) != identity:
        raise ReviewAdmissionError("pull request changed during review authentication")
    repeated = _review_snapshot(executable, name, owner, repo, number)
    after = _request(executable, [path])
    snapshot_sha = _snapshot_sha256(snapshot)
    if (pull_identity(after, repository_id, number, base_sha, head_sha, purpose) != identity
            or snapshot_sha != _snapshot_sha256(repeated)):
        raise ReviewAdmissionError("pull request changed during review authentication")
    decision = review_decision(*snapshot, before, head_sha)
    return {"repositoryId": repository_id, "repository": name, "pullRequest": number,
            "baseSha": base_sha, "headSha": head_sha, "purpose": purpose,
            "reviewSnapshotSha256": snapshot_sha, **decision}
