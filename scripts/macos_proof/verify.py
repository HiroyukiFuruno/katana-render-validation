"""Route a GitHub Actions job only after checking two stable observations."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import drawio_projection
from github_api import Repository, Request
from plan import check_workflow, plan_for
from receipt import matching_receipt
from score_receipt import scoring, verified_score


def event_request(env: dict[str, str], event: dict) -> Request:
    name = env["GITHUB_EVENT_NAME"]
    repo = env["GITHUB_REPOSITORY"]
    workflow, _, ref = env["GITHUB_WORKFLOW_REF"].partition("@")
    if not workflow.startswith(repo + "/") or not ref or event["repository"]["full_name"] != repo:
        raise ValueError("workflow repository differs")
    workflow = workflow.removeprefix(repo + "/")
    if name == "pull_request":
        pr = event["pull_request"]
        if pr["draft"] is not False or pr["number"] != event["number"]:
            raise ValueError("not a ready PR")
        return Request(repo, name, pr["head"]["sha"], pr["base"]["sha"], event["number"],
                       workflow, env["GITHUB_SHA"])
    if name == "push":
        branch = "master" if repo == "yukiyukiyukihiro/katana-render-runtime" else "main"
        if (event["ref"] != "refs/heads/" + branch or env["GITHUB_REF"] != event["ref"]
                or event["after"] != env["GITHUB_SHA"] or env["GITHUB_REF_PROTECTED"] != "true"
                or event["forced"] is not False or event["deleted"] is not False):
            raise ValueError("not an ordinary protected branch push")
        return Request(repo, name, event["after"], event["before"], 0, workflow)
    raise ValueError("unsupported event")


def reusable(request: Request, source: Repository, *, output: dict | None = None) -> bool:
    plan = plan_for(request.repo, request.workflow, base=request.base)
    first, comments = source.read(request, comments=True)
    check_workflow(first)
    expected = plan.expected(first)
    receipt = matching_receipt(comments, expected, int(time.time()))
    if receipt is None:
        return False
    last, confirmed = source.read(request, comments=True)
    # レビューBotの投稿は検査対象外。証跡そのものは投稿IDも含め、両回とも同一でなければならない。
    if first != last or receipt != matching_receipt(confirmed, expected, int(time.time())):
        return False
    if scoring(first) or drawio_projection.applies(first):
        verify = drawio_projection.verified if drawio_projection.applies(first) else verified_score
        projection = verify(source, first, receipt)
        if output is not None:
            output["score"] = projection
    return True


def main() -> int:
    fields = {}
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        request = event_request(dict(os.environ), event)
        use = reusable(request, Repository(request.repo), output=fields)
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError,
            AttributeError, OverflowError, RecursionError) as error:
        print("Local verification unavailable:", type(error).__name__, file=sys.stderr)
        use = False
    print("Verified Apple Silicon evidence" if use else "Run the hosted Apple Silicon checks")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        if use and "score" in fields:
            print("score=" + fields["score"], file=output)
        print("reuse=" + str(use).lower(), file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
