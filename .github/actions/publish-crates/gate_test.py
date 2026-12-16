from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gate


class GateTests(unittest.TestCase):
    sha = "a" * 40

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        (self.root / "release-owners.json").write_text(
            json.dumps({"HiroyukiFuruno/example": {"packages": ["example"], "manifests": ["Cargo.toml"], "checks": ["publish.yml"]}}),
        )
        (self.root / "Cargo.toml").write_text("[package]\nname='example'\n")
        self.environment = {
            "GITHUB_REPOSITORY": "HiroyukiFuruno/example", "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": self.sha, "GITHUB_WORKSPACE": str(self.root),
            "GITHUB_REF_PROTECTED": "true",
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def api(self, *, conclusion: str = "success", job_conclusion: str | None = None, changed: bool = False,
            job_attempt: int | None = 2):
        if job_conclusion is None:
            job_conclusion = conclusion
        run = {"id": 17, "run_attempt": 2, "workflow_id": 9, "path": ".github/workflows/publish.yml",
               "head_sha": self.sha, "head_branch": "main", "event": "push", "status": "completed",
               "conclusion": conclusion, "run_started_at": "2026-12-10T00:00:00Z",
               "repository": {"full_name": "HiroyukiFuruno/example"}}
        def fetch(path: str) -> object:
            if path.endswith("git/ref/heads/main"):
                ref_calls = getattr(fetch, "ref_calls", 0)
                fetch.ref_calls = ref_calls + 1
                return {"object": {"sha": "b" * 40 if changed and ref_calls else self.sha}}
            if path.endswith("actions/workflows/publish.yml"):
                return {"id": 9, "path": ".github/workflows/publish.yml", "state": "active"}
            if "/commits/" in path and "/pulls?" in path:
                return []
            if "/runs?" in path:
                return {"workflow_runs": [run]}
            if "jobs" in path:
                job = {"run_id": 17, "head_sha": self.sha, "status": "completed", "conclusion": job_conclusion}
                if job_attempt is not None:
                    job["run_attempt"] = job_attempt
                return {"jobs": [job]}
            raise AssertionError(path)
        return fetch

    @patch.object(gate, "_git")
    def test_accepts_current_clean_head_and_successful_owner_run(self, git: object) -> None:
        git.side_effect = [str(self.root), self.sha, ""]
        result = gate.verify(self.api(), self.environment, self.root / "release-owners.json")
        self.assertTrue(result["eligible"])
        self.assertEqual(result["workflows"][0]["runId"], 17)

    @patch.object(gate, "_git")
    def test_rejects_non_main_ref(self, git: object) -> None:
        self.environment["GITHUB_REF"] = "refs/heads/release/x"
        with self.assertRaisesRegex(gate.GateError, "refs/heads/main"):
            gate.verify(self.api(), self.environment, self.root / "release-owners.json")

    @patch.object(gate, "_git")
    def test_rejects_dirty_checkout(self, git: object) -> None:
        git.side_effect = [str(self.root), self.sha, " M Cargo.toml"]
        with self.assertRaisesRegex(gate.GateError, "not clean"):
            gate.verify(self.api(), self.environment, self.root / "release-owners.json")

    @patch.object(gate, "_git")
    def test_rejects_failed_job(self, git: object) -> None:
        git.side_effect = [str(self.root), self.sha, ""]
        with self.assertRaisesRegex(gate.GateError, "non-successful job"):
            gate.verify(self.api(job_conclusion="failure"), self.environment, self.root / "release-owners.json")

    def test_accepts_owner_job_payload_without_optional_attempt_field(self) -> None:
        result = gate._workflow_run(self.api(job_attempt=None), "HiroyukiFuruno/example", self.sha, "publish.yml")
        self.assertEqual(result["attempt"], 2)

    def test_rejects_owner_job_payload_with_foreign_attempt(self) -> None:
        with self.assertRaisesRegex(gate.GateError, "incomplete or foreign job"):
            gate._workflow_run(self.api(job_attempt=1), "HiroyukiFuruno/example", self.sha, "publish.yml")

    def test_rejects_non_integer_attempt_values_even_when_equal_to_the_expected_attempt(self) -> None:
        for value in (True, 1.0, "1", None):
            with self.subTest(value=value):
                self.assertFalse(gate._job_attempt_matches({"run_attempt": value}, 1))

    @patch.object(gate, "_git")
    def test_rejects_branch_change_after_verification(self, git: object) -> None:
        git.side_effect = [str(self.root), self.sha, ""]
        with self.assertRaisesRegex(gate.GateError, "changed during verification"):
            gate.verify(self.api(changed=True), self.environment, self.root / "release-owners.json")

    def test_rejects_invalid_owner_registry(self) -> None:
        path = self.root / "bad.json"
        path.write_text(json.dumps({"HiroyukiFuruno/example": {"packages": [], "manifests": [], "checks": []}}))
        with self.assertRaisesRegex(gate.GateError, "release packages"):
            gate._load_owners(path, "HiroyukiFuruno/example")

    @patch.object(gate, "_git")
    def test_does_not_authorize_unimplemented_merged_pr_exception(self, git: object) -> None:
        git.side_effect = [str(self.root), self.sha, ""]
        path = self.root / "html-owners.json"
        path.write_text(json.dumps({"HiroyukiFuruno/example": {
            "packages": ["example"], "manifests": ["Cargo.toml"], "checks": ["publish.yml"],
            "mergedPrChecks": {"publish.yml": ["preflight"]},
        }}))
        with self.assertRaisesRegex(gate.GateError, "expected one merged PR"):
            gate.verify(self.api(), self.environment, path)

    @patch.object(gate, "_git")
    def test_accepts_html_merged_pr_jobs_and_matching_trees(self, git: object) -> None:
        git.side_effect = [str(self.root), self.sha, ""]
        path = self.root / "html-owners.json"
        path.write_text(json.dumps({"HiroyukiFuruno/example": {
            "packages": ["example"], "manifests": ["Cargo.toml"], "checks": ["html-native.yml"],
            "mergedPrChecks": {"html-native.yml": ["preflight", "Native paired HTML time and RSS nonregression"]},
        }}))
        head_sha = "c" * 40
        tree = "d" * 40

        def fetch(path_text: str) -> object:
            if path_text.endswith("git/ref/heads/main"):
                return {"object": {"sha": self.sha}}
            if path_text.endswith("actions/workflows/html-native.yml"):
                return {"id": 12, "path": ".github/workflows/html-native.yml", "state": "active"}
            if "/runs?branch=main&event=push" in path_text:
                return {"workflow_runs": [{"id": 20, "run_attempt": 1, "workflow_id": 12,
                    "path": ".github/workflows/html-native.yml", "head_sha": self.sha, "head_branch": "main",
                    "event": "push", "status": "completed", "conclusion": "success", "run_started_at": "2026-12-10T00:00:00Z",
                    "repository": {"full_name": "HiroyukiFuruno/example"}}]}
            if "/actions/runs/20/" in path_text:
                return {"jobs": [{"name": "preflight", "run_id": 20, "run_attempt": 1,
                                  "head_sha": self.sha, "status": "completed", "conclusion": "skipped"},
                    {"name": "native", "run_id": 20, "run_attempt": 1, "head_sha": self.sha,
                     "status": "completed", "conclusion": "success"}]}
            if "/commits/" in path_text and "/pulls?" in path_text:
                return [{"number": 8, "state": "closed", "merged_at": "2026-12-10T00:00:00Z", "merge_commit_sha": self.sha,
                    "base": {"ref": "main", "repo": {"full_name": "HiroyukiFuruno/example"}},
                    "head": {"ref": "release/html", "sha": head_sha, "repo": {"full_name": "HiroyukiFuruno/example"}}}]
            if path_text.endswith("pulls/8"):
                return {"number": 8, "state": "closed", "merged": True, "merged_at": "2026-12-10T00:00:00Z",
                    "merge_commit_sha": self.sha, "base": {"ref": "main", "repo": {"full_name": "HiroyukiFuruno/example"}},
                    "head": {"ref": "release/html", "sha": head_sha, "repo": {"full_name": "HiroyukiFuruno/example"}}}
            if path_text.endswith(f"git/commits/{self.sha}") or path_text.endswith(f"git/commits/{head_sha}"):
                return {"sha": path_text.rsplit("/", 1)[1], "tree": {"sha": tree}}
            if "runs?event=pull_request" in path_text:
                return {"workflow_runs": [{"id": 21, "run_attempt": 2, "workflow_id": 12,
                    "path": ".github/workflows/html-native.yml", "head_sha": head_sha, "head_branch": "release/html",
                    "event": "pull_request", "status": "completed", "conclusion": "success", "run_started_at": "2026-12-10T00:00:01Z",
                    "head_repository": {"full_name": "HiroyukiFuruno/example"},
                    "repository": {"full_name": "HiroyukiFuruno/example"}, "pull_requests": [{"number": 8, "head": {"sha": head_sha}}]}]}
            if "/actions/runs/21/" in path_text:
                return {"jobs": [{"name": "preflight", "run_id": 21, "run_attempt": 2, "head_sha": head_sha,
                                  "status": "completed", "conclusion": "success"},
                    {"name": "Native paired HTML time and RSS nonregression", "run_id": 21, "run_attempt": 2,
                     "head_sha": head_sha, "status": "completed", "conclusion": "success"}]}
            raise AssertionError(path_text)

        result = gate.verify(fetch, self.environment, path)
        self.assertEqual(result["mergedPr"]["number"], 8)

    def test_recovers_only_one_exact_pr_when_workflow_bindings_are_empty(self) -> None:
        repo = "HiroyukiFuruno/example"
        head_sha = "c" * 40
        repository = {"full_name": repo}
        head = {"ref": "release/html", "sha": head_sha, "repo": repository}
        pull = {"number": 8, "head": head, "base": {"ref": "main", "repo": repository},
                "created_at": "2026-12-10T00:00:00Z", "merged_at": "2026-12-12T00:00:00Z"}
        merged = {"number": 8, "headSha": head_sha, "branch": "release/html", "pull": pull}
        workflow = "html-native.yml"
        registration = {"id": 12, "path": f".github/workflows/{workflow}", "state": "active"}
        run = {"id": 21, "run_attempt": 2, "workflow_id": 12, "path": registration["path"],
               "head_sha": head_sha, "head_branch": "release/html", "head_repository": repository,
               "event": "pull_request", "status": "completed", "conclusion": "success",
               "created_at": "2026-12-11T00:00:00Z", "repository": repository, "pull_requests": []}
        jobs = {"jobs": [{"name": "preflight", "run_id": 21, "run_attempt": 2, "head_sha": head_sha,
                          "status": "completed", "conclusion": "success"}]}

        def verify(rows: list[dict], run_changes: dict) -> dict:
            def fetch(url: str) -> object:
                if url.endswith(f"/actions/workflows/{workflow}"):
                    return registration
                if "runs?event=pull_request" in url:
                    return {"workflow_runs": [{**run, **run_changes}]}
                if url.endswith("/pulls?state=all&head=HiroyukiFuruno%3Arelease%2Fhtml&per_page=100"):
                    return rows
                if url.endswith("/actions/runs/21/attempts/2/jobs?per_page=100"):
                    return jobs
                self.fail(f"unexpected API call: {url}")
            return gate._merged_pr_workflow(fetch, repo, workflow, merged, ["preflight"])

        self.assertEqual(verify([pull], {})["runId"], 21)
        previous = {**pull, "number": 7, "head": {**head, "sha": "f" * 40}}
        self.assertEqual(verify([previous, pull], {})["runId"], 21)
        for rows, change in (
            ([pull, {**pull, "number": 9}], {}),
            ([previous] * 99 + [pull], {}),
            ([{**pull, "base": {"ref": "release/other", "repo": repository}}], {}),
            ([pull], {"head_sha": "e" * 40}),
            ([pull], {"head_sha": "e" * 40, "pull_requests": [{"number": 8, "head": {"sha": head_sha}}]}),
            ([pull], {"head_repository": {"full_name": "elsewhere/example"}}),
            ([pull], {"created_at": "2026-12-09T00:00:00Z"}),
            ([pull], {"pull_requests": [{"number": 9, "head": {"sha": head_sha}}]}),
        ):
            with self.subTest(rows=rows, change=change):
                with self.assertRaisesRegex(gate.GateError, "bound successful PR workflow is absent"):
                    verify(rows, change)

    def test_merged_pr_job_attempt_field_is_optional_but_bound_when_present(self) -> None:
        merged = {"number": 8, "headSha": "c" * 40, "branch": "release/html"}
        run = {"id": 21, "run_attempt": 2, "workflow_id": 12, "path": ".github/workflows/html-native.yml",
               "head_sha": merged["headSha"], "head_branch": "release/html", "event": "pull_request",
               "head_repository": {"full_name": "HiroyukiFuruno/example"},
               "status": "completed", "conclusion": "success", "repository": {"full_name": "HiroyukiFuruno/example"},
               "pull_requests": [{"number": 8, "head": {"sha": merged["headSha"]}}]}

        def fetch(path: str) -> object:
            if path.endswith("actions/workflows/html-native.yml"):
                return {"id": 12, "path": ".github/workflows/html-native.yml", "state": "active"}
            if "runs?event=pull_request" in path:
                return {"workflow_runs": [run]}
            if "jobs" in path:
                return {"jobs": [{"name": "preflight", "run_id": 21, "head_sha": run["head_sha"],
                                  "status": "completed", "conclusion": "success"}]}
            raise AssertionError(path)

        result = gate._merged_pr_workflow(fetch, "HiroyukiFuruno/example", "html-native.yml", merged, ["preflight"])
        self.assertEqual(result["attempt"], 2)

        def foreign_fetch(path: str) -> object:
            if "jobs" in path:
                return {"jobs": [{"name": "preflight", "run_id": 21, "run_attempt": 1,
                                  "head_sha": run["head_sha"], "status": "completed", "conclusion": "success"}]}
            return fetch(path)

        with self.assertRaisesRegex(gate.GateError, "required PR job is not successful"):
            gate._merged_pr_workflow(foreign_fetch, "HiroyukiFuruno/example", "html-native.yml", merged, ["preflight"])


if __name__ == "__main__":
    unittest.main()
