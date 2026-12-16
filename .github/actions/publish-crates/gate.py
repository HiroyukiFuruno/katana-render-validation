#!/usr/bin/env python3
"""Fail-closed gate for owner workflow-backed crate publication."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable
from urllib.parse import quote


SHA = re.compile(r"[0-9a-f]{40}\Z")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
Fetch = Callable[[str], object]
JsonObject = dict[str, object]


class GateError(ValueError):
    """Raised when publication cannot be bound to a current successful owner CI run."""


def _object(value: object, label: str) -> JsonObject:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise GateError(f"{label} must be an object")
    return value


def _string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise GateError(f"{label} must be a non-empty string")
    return value


def _positive(value: object, label: str) -> int:
    if type(value) is not int or value <= 0:
        raise GateError(f"{label} must be positive")
    return value


def _list_of_strings(value: object, label: str) -> list[str]:
    if not isinstance(value, list) or not value or any(not isinstance(item, str) or not item for item in value):
        raise GateError(f"{label} must be a non-empty string list")
    if len(set(value)) != len(value):
        raise GateError(f"{label} contains duplicates")
    return value


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise GateError(message)


def _job_attempt_matches(job: JsonObject, attempt: int) -> bool:
    """Accept older job payloads, but bind an advertised attempt strictly."""
    if "run_attempt" not in job:
        return True
    declared = job["run_attempt"]
    return type(declared) is int and declared == attempt


def _git(workspace: Path, *arguments: str) -> str:
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(workspace), *arguments],
            text=True, capture_output=True, check=False,
        )
    except OSError as error:
        raise GateError("git is unavailable") from error
    if result.returncode != 0:
        raise GateError("git checkout identity could not be verified")
    return result.stdout.strip()


def _load_owners(path: Path, repository: str) -> tuple[list[str], list[str], list[str], dict[str, list[str]]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GateError("release owner registry is unavailable or invalid") from error
    registry = _object(payload, "release owner registry")
    entry = _object(registry.get(repository), "release owner entry")
    if set(entry) - {"packages", "manifests", "checks", "mergedPrChecks", "coverageMode"} or any(key not in entry for key in ("packages", "manifests", "checks")):
        raise GateError("release owner entry fields differ from the fixed schema")
    if "coverageMode" in entry and entry["coverageMode"] not in ("paired", "owner-workspace"):
        raise GateError("release owner coverage mode differs from the fixed schema")
    merged: dict[str, list[str]] = {}
    if "mergedPrChecks" in entry:
        merged_value = _object(entry["mergedPrChecks"], "merged PR checks")
        for workflow, jobs in merged_value.items():
            merged[workflow] = _list_of_strings(jobs, f"merged PR checks for {workflow}")
    packages = _list_of_strings(entry["packages"], "release packages")
    manifests = _list_of_strings(entry["manifests"], "release manifests")
    _require(len(packages) == len(manifests), "release packages and manifests must be parallel")
    for manifest in manifests:
        path = Path(manifest)
        _require(not path.is_absolute() and ".." not in path.parts, "release manifest must be a relative path")
    return packages, manifests, _list_of_strings(entry["checks"], "release checks"), merged


def _local_binding(environment: dict[str, str]) -> tuple[str, str, Path]:
    repository = environment.get("GITHUB_REPOSITORY", "")
    reference = environment.get("GITHUB_REF", "")
    head = environment.get("GITHUB_SHA", "")
    workspace_text = environment.get("GITHUB_WORKSPACE", "")
    _require(REPOSITORY.fullmatch(repository) is not None, "GITHUB_REPOSITORY is invalid")
    _require(reference == "refs/heads/main", "publication requires refs/heads/main")
    _require(environment.get("GITHUB_REF_PROTECTED") == "true", "main is not protected")
    _require(SHA.fullmatch(head) is not None, "GITHUB_SHA must be a full lowercase commit SHA")
    workspace = Path(workspace_text)
    _require(workspace.is_absolute(), "GITHUB_WORKSPACE must be absolute")
    try:
        _require(workspace.resolve(strict=True) == workspace, "GITHUB_WORKSPACE must be canonical")
    except OSError as error:
        raise GateError("GITHUB_WORKSPACE is unavailable") from error
    root = _git(workspace, "rev-parse", "--show-toplevel")
    _require(Path(root).resolve(strict=True) == workspace, "GITHUB_WORKSPACE is not the checkout root")
    _require(_git(workspace, "rev-parse", "HEAD") == head, "checkout HEAD differs from GITHUB_SHA")
    _require(_git(workspace, "status", "--porcelain", "--untracked-files=all") == "", "checkout is not clean")
    return repository, head, workspace


def _workflow_run(fetch: Fetch, repository: str, sha: str, workflow: str, allowed_skips: list[str] | None = None) -> JsonObject:
    base = f"repos/{repository}"
    registration = _object(fetch(f"{base}/actions/workflows/{workflow}"), "workflow registration")
    _require(registration.get("path") == f".github/workflows/{workflow}", "workflow registration path differs")
    _require(registration.get("state") == "active", "workflow registration is not active")
    workflow_id = _positive(registration.get("id"), "workflow id")
    payload = _object(fetch(f"{base}/actions/workflows/{workflow}/runs?branch=main&event=push&per_page=100"), "workflow runs")
    rows = payload.get("workflow_runs")
    if not isinstance(rows, list):
        raise GateError("workflow run list is invalid")
    matching: list[JsonObject] = []
    for raw in rows:
        run = _object(raw, "workflow run")
        repository_row = _object(run.get("repository"), "workflow run repository")
        if (run.get("workflow_id") == workflow_id and run.get("head_sha") == sha
                and run.get("head_branch") == "main" and run.get("event") == "push"
                and repository_row.get("full_name") == repository and run.get("path") == f".github/workflows/{workflow}"):
            matching.append(run)
    _require(bool(matching), f"successful owner push workflow is absent: {workflow}")
    matching.sort(key=lambda row: (str(row.get("run_started_at", "")), _positive(row.get("id"), "workflow run id")))
    run = matching[-1]
    _require(run.get("status") == "completed" and run.get("conclusion") == "success", "latest owner workflow is not successful")
    run_id = _positive(run.get("id"), "workflow run id")
    attempt = _positive(run.get("run_attempt"), "workflow run attempt")
    jobs_payload = _object(fetch(f"{base}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100"), "workflow jobs")
    jobs = jobs_payload.get("jobs")
    _require(isinstance(jobs, list) and bool(jobs), "successful workflow has no jobs")
    allowed = set(allowed_skips or [])
    for raw_job in jobs:
        job = _object(raw_job, "workflow job")
        _require(job.get("run_id") == run_id and _job_attempt_matches(job, attempt)
                 and job.get("head_sha") == sha and job.get("status") == "completed",
                 "workflow has an incomplete or foreign job")
        if job.get("conclusion") == "skipped":
            _require(job.get("name") in allowed, "workflow has an unauthorized skipped job")
        else:
            _require(job.get("conclusion") == "success", "workflow has a non-successful job")
    return {"workflow": workflow, "runId": run_id, "attempt": attempt, "headSha": sha, "jobCount": len(jobs)}


def _merged_pr(fetch: Fetch, repository: str, sha: str) -> JsonObject:
    payload = fetch(f"repos/{repository}/commits/{sha}/pulls?state=closed&per_page=100")
    rows = payload if isinstance(payload, list) else _object(payload, "merged PR list").get("pulls")
    if not isinstance(rows, list):
        raise GateError("merged PR list is invalid")
    matches: list[JsonObject] = []
    for raw in rows:
        pull = _object(raw, "merged PR")
        base = _object(pull.get("base"), "merged PR base")
        head = _object(pull.get("head"), "merged PR head")
        base_repo = _object(base.get("repo"), "merged PR base repository")
        head_repo = _object(head.get("repo"), "merged PR head repository")
        if (pull.get("state") == "closed" and pull.get("merged_at") and pull.get("merge_commit_sha") == sha
                and base.get("ref") == "main" and base_repo.get("full_name") == repository
                and head_repo.get("full_name") == repository):
            matches.append(pull)
    _require(len(matches) == 1, "expected one merged PR for the main HEAD")
    pull = matches[0]
    _positive(pull.get("number"), "merged PR number")
    head = _object(pull.get("head"), "merged PR head")
    head_sha = _string(head.get("sha"), "merged PR head SHA")
    branch = _string(head.get("ref"), "merged PR head branch")
    _require(SHA.fullmatch(head_sha) is not None, "merged PR head SHA is invalid")
    _require(branch != "main", "merged PR head branch must be distinct from main")
    number = _positive(pull["number"], "merged PR number")
    detail = _object(fetch(f"repos/{repository}/pulls/{number}"), "merged PR detail")
    _require(detail.get("state") == "closed" and detail.get("merged") is True and detail.get("merge_commit_sha") == sha
             and detail.get("merged_at"), "merged PR detail is stale or unmerged")
    detail_base = _object(detail.get("base"), "merged PR detail base")
    detail_head = _object(detail.get("head"), "merged PR detail head")
    _require(detail_base.get("ref") == "main" and _object(detail_base.get("repo"), "merged PR detail base repository").get("full_name") == repository
             and _object(detail_head.get("repo"), "merged PR detail head repository").get("full_name") == repository
             and detail_head.get("sha") == head_sha, "merged PR detail repository/head binding differs")
    main_commit = _object(fetch(f"repos/{repository}/git/commits/{sha}"), "main commit")
    head_commit = _object(fetch(f"repos/{repository}/git/commits/{head_sha}"), "PR head commit")
    main_tree = _string(_object(main_commit.get("tree"), "main commit tree").get("sha"), "main tree SHA")
    head_tree = _string(_object(head_commit.get("tree"), "PR head commit tree").get("sha"), "PR head tree SHA")
    _require(SHA.fullmatch(main_tree) is not None and SHA.fullmatch(head_tree) is not None and main_tree == head_tree,
             "main Git tree differs from merged PR head tree")
    return {"number": number, "headSha": head_sha, "branch": branch, "tree": main_tree, "pull": detail}


def _unique_branch_pull(pulls: object, repository: str, branch: str, head_sha: str) -> JsonObject | None:
    if not isinstance(pulls, list) or len(pulls) >= 100:
        return None
    matches = []
    for row in pulls:
        pull = _object(row, "PR for workflow branch")
        head = _object(pull.get("head"), "workflow branch PR head")
        base = _object(pull.get("base"), "workflow branch PR base")
        if (head.get("ref") == branch and head.get("sha") == head_sha and base.get("ref") == "main"
                and _object(head.get("repo"), "workflow branch PR head repository").get("full_name") == repository
                and _object(base.get("repo"), "workflow branch PR base repository").get("full_name") == repository):
            matches.append(pull)
    return matches[0] if len(matches) == 1 else None


def _merged_pr_workflow(fetch: Fetch, repository: str, workflow: str, merged: JsonObject, jobs_required: list[str]) -> JsonObject:
    base = f"repos/{repository}"
    registration = _object(fetch(f"{base}/actions/workflows/{workflow}"), "workflow registration")
    _require(registration.get("path") == f".github/workflows/{workflow}" and registration.get("state") == "active", "workflow registration path differs")
    workflow_id = _positive(registration.get("id"), "workflow id")
    branch = str(merged["branch"])
    head_sha = str(merged["headSha"])
    payload = _object(fetch(f"{base}/actions/workflows/{workflow}/runs?event=pull_request&branch={quote(branch, safe='')}&per_page=100"), "PR workflow runs")
    rows = payload.get("workflow_runs")
    if not isinstance(rows, list):
        raise GateError("PR workflow run list is invalid")
    candidates: list[JsonObject] = []
    recovered: list[JsonObject] = []
    for raw in rows:
        run = _object(raw, "PR workflow run")
        repository_row = _object(run.get("repository"), "PR workflow repository")
        head_repository = run.get("head_repository")
        if not (run.get("workflow_id") == workflow_id and run.get("path") == f".github/workflows/{workflow}"
                and run.get("event") == "pull_request" and run.get("head_branch") == branch
                and run.get("head_sha") == head_sha
                and isinstance(head_repository, dict) and head_repository.get("full_name") == repository
                and repository_row.get("full_name") == repository):
            continue
        bindings = run.get("pull_requests")
        bound = isinstance(bindings, list) and any(
            isinstance(binding, dict) and binding.get("number") == merged["number"]
            and _object(binding.get("head"), "PR run head").get("sha") == head_sha for binding in bindings
        )
        if bound:
            candidates.append(run)
        elif bindings == []:
            recovered.append(run)
    if recovered:
        # 版付きブランチを再利用した場合も、同じHEADのmain向けPRを一意に照合する。
        owner = repository.split("/", 1)[0]
        head_query = quote(f"{owner}:{branch}", safe="")
        pulls = fetch(f"{base}/pulls?state=all&head={head_query}&per_page=100")
        pull = _unique_branch_pull(pulls, repository, branch, head_sha)
        if pull is not None and pull.get("number") == merged["number"]:
            detail = _object(merged.get("pull"), "merged PR detail")
            opened = _string(detail.get("created_at"), "merged PR creation time")
            closed = _string(detail.get("merged_at"), "merged PR merge time")
            for run in recovered:
                created = _string(run.get("created_at"), "PR workflow creation time")
                timestamps = (opened, created, closed)
                if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", t) for t in timestamps) and opened <= created <= closed:
                    candidates.append(run)
    _require(bool(candidates), "bound successful PR workflow is absent")
    candidates.sort(key=lambda row: (str(row.get("run_started_at", "")), _positive(row.get("id"), "PR run id")))
    run = candidates[-1]
    _require(run.get("status") == "completed" and run.get("conclusion") == "success", "latest bound PR workflow is not successful")
    run_id = _positive(run.get("id"), "PR run id")
    attempt = _positive(run.get("run_attempt"), "PR run attempt")
    jobs_payload = _object(fetch(f"{base}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100"), "PR workflow jobs")
    jobs = jobs_payload.get("jobs")
    _require(isinstance(jobs, list) and bool(jobs), "bound PR workflow has no jobs")
    for name in jobs_required:
        matches = [job for job in jobs if isinstance(job, dict) and job.get("name") == name]
        _require(len(matches) == 1, f"required PR job is absent or duplicated: {name}")
        job = matches[0]
        _require(job.get("run_id") == run_id and _job_attempt_matches(job, attempt)
                 and job.get("head_sha") == run.get("head_sha") and job.get("status") == "completed"
                 and job.get("conclusion") == "success", f"required PR job is not successful: {name}")
    return {"workflow": workflow, "runId": run_id, "attempt": attempt, "headSha": run.get("head_sha"), "jobCount": len(jobs)}


def _verify_merged_pr(fetch: Fetch, repository: str, sha: str, workflow: str, merged: JsonObject, jobs: list[str], before: JsonObject) -> None:
    current = _merged_pr(fetch, repository, sha)
    _require(current["number"] == merged["number"] and current["headSha"] == merged["headSha"] and current["branch"] == merged["branch"], "merged PR changed during verification")
    after = _merged_pr_workflow(fetch, repository, workflow, current, jobs)
    _require(after == before, "PR workflow generation changed during verification")


def verify(fetch: Fetch, environment: dict[str, str], owners_path: Path) -> JsonObject:
    repository, sha, workspace = _local_binding(environment)
    packages, manifests, checks, merged_pr_checks = _load_owners(owners_path, repository)
    for manifest in manifests:
        path = workspace / manifest
        try:
            _require(path.resolve(strict=True) == path and path.is_file() and not path.is_symlink(), f"release manifest is unavailable: {manifest}")
        except OSError as error:
            raise GateError(f"release manifest is unavailable: {manifest}") from error
    _require(not (set(merged_pr_checks) - set(checks)), "mergedPrChecks names an unregistered workflow")
    base = f"repos/{repository}"
    branch = _object(fetch(f"{base}/git/ref/heads/main"), "main branch ref")
    branch_object = _object(branch.get("object"), "main branch object")
    _require(branch_object.get("sha") == sha, "live main HEAD differs from clean checkout")
    runs = [_workflow_run(fetch, repository, sha, workflow, merged_pr_checks.get(workflow)) for workflow in checks]
    merged = _merged_pr(fetch, repository, sha) if merged_pr_checks else None
    merged_runs = []
    if merged is not None:
        for workflow, jobs in merged_pr_checks.items():
            merged_runs.append((workflow, jobs, _merged_pr_workflow(fetch, repository, workflow, merged, jobs)))
    branch_after = _object(fetch(f"{base}/git/ref/heads/main"), "main branch ref after verification")
    branch_after_object = _object(branch_after.get("object"), "main branch object after verification")
    _require(branch_after_object.get("sha") == sha, "main HEAD changed during verification")
    for before in runs:
        after = _workflow_run(fetch, repository, sha, str(before["workflow"]), merged_pr_checks.get(str(before["workflow"])))
        _require(after == before, "owner workflow generation changed during verification")
    for workflow, jobs, before in merged_runs:
        _verify_merged_pr(fetch, repository, sha, workflow, merged, jobs, before)
    return {"eligible": True, "repository": repository, "head": sha, "packages": packages, "manifests": manifests, "workflows": runs,
            "mergedPr": None if merged is None else {"number": merged["number"], "headSha": merged["headSha"], "branch": merged["branch"], "workflows": [row[2] for row in merged_runs]},
            "workspace": str(workspace)}


def _gh_fetch(path: str) -> object:
    if not os.environ.get("GH_TOKEN"):
        raise GateError("GH_TOKEN is required")
    try:
        result = subprocess.run(["gh", "api", path], text=True, capture_output=True, check=False, env=dict(os.environ))
    except OSError as error:
        raise GateError("gh is unavailable") from error
    if result.returncode != 0:
        raise GateError("GitHub API request failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise GateError("GitHub API returned invalid JSON") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--owners", type=Path, default=Path(__file__).with_name("release-owners.json"))
    args = parser.parse_args(argv)
    try:
        result = verify(_gh_fetch, dict(os.environ), args.owners)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (GateError, OSError, KeyError, TypeError) as error:
        print(f"crate publication gate rejected: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
