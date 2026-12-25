"""Build a strict PR/push identity binding for local macOS proof reuse."""

from __future__ import annotations

import re


_SHA = re.compile(r"[0-9a-f]{40}\Z")
_OWNER = "yukiyukiyukihiro/"


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be text")
    return value


def _sha(value: object, label: str) -> str:
    value = _text(value, label)
    if _SHA.fullmatch(value) is None:
        raise ValueError(f"{label} must be a 40-character lowercase SHA")
    return value


def _integer(value: object, label: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def _repo(value: object, label: str) -> str:
    value = _text(value, label)
    if not value.startswith(_OWNER) or value.count("/") != 1:
        raise ValueError(f"{label} must be a yukiyukiyukihiro repository")
    return value


def _repository(row: dict[str, object], label: str) -> str:
    nested = _object(row.get("repo"), f"{label} object")
    return _repo(nested.get("full_name"), label)


def _branch(repo: str) -> str:
    return "master" if repo == "yukiyukiyukihiro/katana-render-runtime" else "main"


def _check_pr(repo: str, number: int, pr: dict[str, object]) -> tuple[str, str, str]:
    if _integer(pr.get("number"), "PR number") != number:
        raise ValueError("PR number differs")
    base = _object(pr.get("base"), "PR base")
    head = _object(pr.get("head"), "PR head")
    if _repository(base, "PR base repository") != repo or _repository(head, "PR head repository") != repo:
        raise ValueError("PR repository differs")
    if _text(base.get("ref"), "PR base branch") != _branch(repo):
        raise ValueError("PR base branch differs")
    base_sha = _sha(base.get("sha"), "PR base SHA")
    head_sha = _sha(head.get("sha"), "PR head SHA")
    return base_sha, head_sha, _text(pr.get("state"), "PR state")


def _check_commit(commit: dict[str, object], head: str, label: str) -> str:
    if _sha(commit.get("sha"), f"{label} SHA") != head:
        raise ValueError(f"{label} SHA differs")
    commit_body = _object(commit.get("commit"), f"{label} commit")
    tree = _object(commit_body.get("tree"), f"{label} tree")
    return _sha(tree.get("sha"), f"{label} tree SHA")


def _check_push(pr: dict[str, object], merged: dict[str, object], base: str, head: str, tree: str, revision: str) -> None:
    if _text(pr.get("state"), "PR state") != "closed" or pr.get("merged") is not True:
        raise ValueError("push requires a merged closed PR")
    if _sha(pr.get("merge_commit_sha"), "merge commit SHA") != revision:
        raise ValueError("merge commit SHA differs")
    merged_tree = _check_commit(merged, revision, "push commit")
    if merged_tree != tree:
        raise ValueError("push tree differs from PR head tree")
    parents = merged.get("parents")
    if not isinstance(parents, list) or len(parents) not in (1, 2):
        raise ValueError("push commit must be squash or merge")
    parent_shas = [_sha(_object(parent, "commit parent").get("sha"), "commit parent SHA") for parent in parents]
    if parent_shas[0] != base or (len(parent_shas) == 2 and parent_shas[1] != head):
        raise ValueError("push commit parents do not bind PR base/head")


def make_binding(
    repo: str, number: int, pr: dict[str, object], commit: dict[str, object], *,
    event: str, revision: str, base: str, merged: dict[str, object] | None = None,
) -> dict[str, object]:
    repo = _repo(repo, "repository")
    if not isinstance(event, str) or event not in {"pull_request", "push", "collect"}:
        raise ValueError("unsupported event")
    number = _integer(number, "PR number")
    revision = _sha(revision, "revision")
    base = _sha(base, "base SHA")
    pr_row = _object(pr, "PR")
    commit_row = _object(commit, "PR head commit")
    pr_base, head, state = _check_pr(repo, number, pr_row)
    if pr_base != base:
        raise ValueError("base SHA differs")
    tree = _check_commit(commit_row, head, "PR head commit")
    if revision != head and event != "push":
        raise ValueError("revision differs from PR head")
    if event == "collect":
        if state != "open" or pr_row.get("draft") is not True:
            raise ValueError("collect requires a draft open PR")
    elif event == "pull_request" and (state != "open" or pr_row.get("draft") is not False):
        raise ValueError("pull_request requires an open non-draft PR")
    elif event == "push":
        if merged is None:
            raise ValueError("push requires the merged commit")
        _check_push(pr_row, _object(merged, "merged commit"), base, head, tree, revision)
    return {"repo": repo, "pr": number, "base": base, "head": head, "tree": tree}
