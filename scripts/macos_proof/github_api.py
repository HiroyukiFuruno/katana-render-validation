"""Read the owner PR and its base and head directly from the GitHub API."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
from dataclasses import dataclass

import owner_identity
from binding import make_binding
from consumer_workflow import verify_consumer
from score_receipt import check_steps, scoring


@dataclass(frozen=True)
class Request:
    repo: str
    event: str
    revision: str
    base: str
    number: int
    workflow: str
    checkout: str = ""

    def __post_init__(self) -> None:
        if not owner_identity.REPOSITORY.fullmatch(self.repo):
            raise ValueError("unknown owner")
        if not re.fullmatch(r"\.github/workflows/[a-z0-9-]+\.yml", self.workflow):
            raise ValueError("invalid workflow")
        if self.event not in {"push", "pull_request", "collect"}:
            raise ValueError("unknown event")
        if self.event == "push":
            if self.number != 0:
                raise ValueError("push must resolve its associated PR")
        elif type(self.number) is not int or self.number < 1:
            raise ValueError("expected PR number")
        for sha in [self.revision, self.base] + ([self.checkout] if self.event == "pull_request" else []):
            if not re.fullmatch("[a-f0-9]{40}", sha) or sha == "0" * 40:
                raise ValueError("invalid commit identity")


class Repository:
    def __init__(self, name: str) -> None:
        if not owner_identity.REPOSITORY.fullmatch(name):
            raise ValueError("untrusted repository")
        self.name = name

    def api(self, endpoint: str, *, pages: bool = False):
        command = ["gh", "api", "--hostname", "github.com", "repos/" + self.name + "/" + endpoint]
        if pages:
            command.extend(["--paginate", "--slurp"])
        result = subprocess.run(command, check=True, capture_output=True, timeout=60)
        data = json.loads(result.stdout)
        if pages:
            if not isinstance(data, list) or not all(isinstance(page, list) for page in data):
                raise ValueError("missing API page")
            return [entry for page in data for entry in page]
        if not isinstance(data, dict):
            raise ValueError("invalid response")
        return data

    def number(self, request: Request) -> int:
        if request.event != "push":
            return request.number
        associated = self.api(f"commits/{request.revision}/pulls?per_page=100", pages=True)
        numbers = [pr["number"] for pr in associated if pr.get("merge_commit_sha") == request.revision]
        if len(numbers) != 1 or type(numbers[0]) is not int or numbers[0] < 1:
            raise ValueError("no unique merged pull request")
        return numbers[0]

    def read(self, request: Request, *, comments: bool) -> tuple[dict, list]:
        if request.repo != self.name:
            raise ValueError("wrong repository")
        number = self.number(request)
        pr = self.api(f"pulls/{number}")
        head = pr["head"]["sha"]
        if not re.fullmatch("[0-9a-f]{40}", head):
            raise ValueError("invalid PR head")
        revision = request.revision
        merged = self.api(f"commits/{revision}") if request.event == "push" else None
        scope = make_binding(self.name, number, pr, self.api(f"commits/{head}"),
                             event=request.event, revision=revision, base=request.base, merged=merged)
        # PRの検査対象に、手元で実行していないbase側の変更が混ざる場合は再利用しない。
        comparison = self.api(f"compare/{request.base}...{head}")
        if comparison["status"] != "ahead" or comparison["merge_base_commit"]["sha"] != request.base:
            raise ValueError("PR does not contain current base")
        if request.event == "pull_request":
            check = self.api(f"commits/{request.checkout}")
            if check["sha"] != request.checkout or check["commit"]["tree"]["sha"] != scope["tree"]:
                raise ValueError("GitHub merge tree differs")
        descriptor = self.api(f"contents/{request.workflow}?ref={head}")
        if descriptor["type"] != "file" or descriptor["encoding"] != "base64":
            raise ValueError("workflow must be a file")
        content = base64.b64decode(descriptor["content"].replace("\n", ""), validate=True)
        if len(content) != descriptor["size"] or not content:
            raise ValueError("incomplete workflow")
        scope.update(workflow=request.workflow, workflow_sha256=hashlib.sha256(content).hexdigest())
        if self.name != owner_identity.PREFIX + "katana-render-validation":
            verify_consumer(scope, content)
            if scoring(scope):
                check_steps(self, scope)
        rows = self.api(f"issues/{number}/comments?per_page=100", pages=True) if comments else []
        return scope, rows
