"""Only a verified, unchanged public projection may leave the local scoring host."""

from __future__ import annotations

import base64
import hashlib
import json
import re

import drawio_projection
from mermaid_projection import projection_bytes, validate_projection
import owner_identity
from plan import SCORE


def scoring(scope: dict) -> bool:
    return (scope.get("repo"), scope.get("workflow")) == (owner_identity.PREFIX + SCORE[0], SCORE[1])


def additional_fields(payload: dict) -> set[str]:
    drawio = drawio_projection.applies(payload)
    if not drawio and not scoring(payload):
        return set()
    score = payload.get("score")
    if not isinstance(score, dict):
        raise ValueError("score projection required")
    head = payload.get("head")
    if drawio:
        raw = drawio_projection.encode(drawio_projection.validate(score, head))
    else:
        raw = projection_bytes(validate_projection(score, head, score.get("htmlCommit")))
    rows = payload.get("results")
    if not isinstance(rows, list) or not rows or not isinstance(rows[-1], dict):
        raise ValueError("no public score observation")
    if (rows[-1].get("name") != "public-proof"
            or rows[-1].get("stdout") != hashlib.sha256(raw).hexdigest()):
        raise ValueError("score differs from the public proof")
    return {"score"}


# workflowファイル外のビルド手順もCIとローカルで同じ構成を確認する。
SCORE_BLOBS = {
    ".github/actions/mermaid-score/owners/action.yml": "47c786c72ccc098ebe096b5af67c6f4a7c4153f9",
    ".github/actions/mermaid-score/tools/action.yml": "900cab15133ae27cabae6d135320ce86da14e3d3",
    ".github/actions/mermaid-score/action.yml": "bbb5e0d69019424bcb69796daaeeada51d61dd83",
    "scripts/mermaid/score_full.sh": "29a16b613895bf3199d6b6e9425ddeb48b297c04",
    "scripts/mermaid/select_html_release.py": "e037530a4adf78f6cb12dc88bd664b3f3e358a39",
    "scripts/mermaid/score_rustup.py": "f53f485f3b5af74b92cd9e0eae191b64446e40b6",
    "scripts/mermaid/prepare_full_score_evidence.py": "536308500e4bfa0fe7049be327f65aa625bfc3ed",
}


def check_steps(source, scope: dict) -> None:
    tree = source.api(f'git/trees/{scope["tree"]}?recursive=1')
    if tree["truncated"] is not False or tree["sha"] != scope["tree"]:
        raise ValueError("incomplete score tree")
    remaining = dict(SCORE_BLOBS)
    for item in tree["tree"]:
        path = item["path"]
        if path not in SCORE_BLOBS:
            continue
        if (item["type"] != "blob" or item["mode"] not in ("100644", "100755")
                or item["sha"] != remaining.pop(path, None)):
            raise ValueError("unreviewed score step")
    if remaining:
        raise ValueError("missing score step")


def source_file(source, head: str, path: str) -> bytes:
    descriptor = source.api(f"contents/{path}?ref={head}")
    if descriptor["type"] != "file" or descriptor["encoding"] != "base64" or descriptor["path"] != path:
        raise ValueError("missing score input")
    raw = base64.b64decode(descriptor["content"].replace("\n", ""), validate=True)
    if len(raw) != descriptor["size"] or not raw:
        raise ValueError("incomplete score input")
    return raw


def verified_score(source, scope: dict, receipt: dict) -> str:
    # PR側とマージ後で版を付け替えず、判定に使った原本のSHAを保持する。
    head = scope["head"]
    raw = source_file(source, head, "scripts/mermaid/full-scoring-html-release.json")
    release = json.loads(raw)
    if (not isinstance(release, dict) or set(release) != {"crate", "version", "commit", "sha256"}
            or release["crate"] != "katana-render-html"
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release["version"])
            or not re.fullmatch(r"[a-f0-9]{64}", release["sha256"])):
        raise ValueError("invalid HTML release")
    payload = json.loads(receipt["body"].split("\n", 1)[1])
    score = validate_projection(payload["score"], head, release["commit"])
    return projection_bytes(score).decode("ascii").removesuffix("\n")
