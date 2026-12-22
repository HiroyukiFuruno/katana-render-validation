"""Match reviewed consumer workflows while binding each exact action revision."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path


# 共通actionのコミットは利用側で確定する。手順の照合時だけこの1箇所を正規化する。
_ACTION = re.compile(
    rb"(?m)^(        uses: HiroyukiFuruno/katana-render-validation/\.github/actions/macos-proof@)"
    rb"[a-f0-9]{40}$"
)
REVIEWED = {
    ("katana-render-html", "html-native"):
        "f70ada58d633f03e4d58cd7a8f4a3422cee72619badf7dc1b86ee6dfcc46f55f",
    ("katana-render-mermaid", "mermaid-full-scoring"):
        "24d5a59fa431828f5a6e27e1482dd2d50f13455efa2caca271b9c1f74132ab89",
    ("katana-render-mermaid", "mermaid-official-browser"):
        "f608f5cdd119d9bd6b81f4b9c91bdaa2308e0266df19f90441ad6a40b0782c68",
    ("katana-render-mathjax", "mathjax-validation"):
        "831018469cb7d8771306866cf764c1eba8aa825c27c8fbed52ea4dddb05d8270",
    ("katana-render-mermaid", "mermaid-rust-facts"):
        "2fe6d4d3b34a66ad50acbb649099f3c72c180e5d377a252b53a1899b2efb60a2",
    ("katana-svg-engine", "svg-engine"):
        "60e775e5644721f6426426fc4a100edebe5c77e22fd149859d3ee231353cc0f9",
    ("katana-render-support", "runtime-support"):
        "18e4ffbc361a6eaa10dbcd1cd88210c41133339b6efb421704f3f0ccab3aac6f",
    ("katana-render-contract", "contract"):
        "076c2d46694d045e927b5d7c8a9144027c916aba10bef6845e886b573b050235",
    ("katana-js-runtime", "js-runtime"):
        "823fdea5defb905206782854d79c8ab3ee67d3d65bd1a8150a1933977ef93ef8",
    ("katana-diagram-bridge", "diagram-bridge"):
        "d38df766688266b8ebf63bf288aedfa1a9705182dfa1492f625d1d36663aca74",
    ("katana-render-mermaid", "mermaid-native"):
        "669a775b996d82fb932415e70c9f5f9a9d528fc19fa3f212f02ebd66328031e0",
    ("katana-render-mathjax", "mathjax"):
        "a6f582e856c57ae82fcf14ecec819ba9fdbc62bd4a657259584598aa1cfb222c",
    ("katana-render-drawio", "drawio"):
        "4855bb7e4936ebe7f8ff348c404d45cfeae091ae720eb410dda6fa0e7b329109",
    ("katana-render-plantuml", "plantuml"):
        "8ac5abe949ac495680948155b2de912dfae523c8118c9250fb761d27a70c2e54",
}


def reviewed_digest(content: bytes) -> str:
    canonical, count = _ACTION.subn(lambda m: m[1] + b"0" * 40, content)
    if count != 1:
        raise ValueError("expected exactly one revision-bound verifier")
    return hashlib.sha256(canonical).hexdigest()


def verify_consumer(scope: dict, content: bytes) -> None:
    name = scope["repo"].removeprefix("HiroyukiFuruno/")
    expected = REVIEWED.get((name, Path(scope["workflow"]).stem))
    if not expected or expected != reviewed_digest(content):
        raise ValueError("consumer workflow has not been reviewed")
    # 証跡には正規化前の完全な手順を記録する。
    if hashlib.sha256(content).hexdigest() != scope["workflow_sha256"]:
        raise ValueError("workflow bytes differ from receipt")
