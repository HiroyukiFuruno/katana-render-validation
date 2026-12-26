"""HTMLのPR専用検査は、取り込んだPRで全件の成功を要求する。"""
from pathlib import Path
import unittest

import gate


REPOSITORY = "yukiyukiyukihiro/katana-render-html"
WORKFLOW = "html-native.yml"
PULL_ONLY = ("verify-performance", "Native paired HTML time and RSS nonregression", "preflight")
PULL = {"number": 24, "headSha": "a" * 40, "branch": "release/html"}
MAIN = "b" * 40


def fetch_jobs(pull, results):
    sha = PULL["headSha"] if pull else MAIN
    path = f".github/workflows/{WORKFLOW}"
    repository = {"full_name": REPOSITORY}

    def fetch(endpoint):
        if endpoint.endswith(f"actions/workflows/{WORKFLOW}"):
            return {"id": 12, "path": path, "state": "active"}
        if "/runs?" in endpoint:
            return {"workflow_runs": [{
                "workflow_id": 12, "path": path, "id": 50, "run_attempt": 1,
                "repository": repository, "head_repository": repository,
                "event": "pull_request" if pull else "push",
                "head_branch": PULL["branch"] if pull else "main", "head_sha": sha,
                "status": "completed", "conclusion": "success",
                "pull_requests": [{"number": PULL["number"], "head": {"sha": sha}}] if pull else [],
            }]}
        if "/runs/50/attempts/1/jobs?" in endpoint:
            return {"jobs": [
                {"run_id": 50, "head_sha": sha, "run_attempt": 1,
                 "status": "completed", "name": name, "conclusion": result}
                for name, result in results
            ]}
        raise AssertionError(endpoint)

    return fetch


class HtmlOwnerTests(unittest.TestCase):
    def setUp(self):
        owners = Path(__file__).with_name("release-owners.json")
        _, _, checks, required = gate._load_owners(owners, REPOSITORY)
        self.assertCountEqual(checks, [WORKFLOW, "html-coverage.yml"])
        self.assertEqual(set(required), {WORKFLOW})
        self.required = required[WORKFLOW]

    def test_push_allows_only_the_three_pull_request_jobs_to_be_skipped(self):
        jobs = [(name, "skipped") for name in PULL_ONLY] + [("verify-mac", "success")]
        gate._workflow_run(fetch_jobs(False, jobs), REPOSITORY, MAIN, WORKFLOW, self.required)
        self.assertCountEqual(self.required, PULL_ONLY)
        for name in ("verify-mac", "HTML Chrome fidelity (Linux x64)", "unknown"):
            with self.subTest(name=name), self.assertRaises(gate.GateError):
                fetch = fetch_jobs(False, jobs[:-1] + [(name, "skipped")])
                gate._workflow_run(fetch, REPOSITORY, MAIN, WORKFLOW, self.required)

    def test_merged_pr_requires_one_success_per_job(self):
        success = [(name, "success") for name in PULL_ONLY]
        gate._merged_pr_workflow(fetch_jobs(True, success), REPOSITORY, WORKFLOW, PULL, self.required)
        for name in PULL_ONLY:
            rest = [job for job in success if job[0] != name]
            for wrong in ([], [(name, "failure")], [(name, "skipped")], [(name, "success")] * 2):
                with self.subTest(name=name, wrong=wrong), self.assertRaises(gate.GateError):
                    fetch = fetch_jobs(True, rest + wrong)
                    gate._merged_pr_workflow(fetch, REPOSITORY, WORKFLOW, PULL, self.required)
