"""Match reviewed consumer workflows while binding each exact action revision."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path


# 旧ownerは既存のレビュー済みworkflowとの互換入力としてのみ許可する。
# 証跡には常に実際の指定を残し、digestではowner移行だけを同一契約として束ねる。
_ACTION = re.compile(
    rb"(?m)^(        uses: )(HiroyukiFuruno|yukiyukiyukihiro)"
    rb"(/katana-render-validation/\.github/actions/(macos-proof|linux-fonts)@)([a-f0-9]{40})$"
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
        "4c7f11349973c23b3f0b7e9fce63e275a7a28b0c87ebbf47a203c7321f873190",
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
        "7bea776fceb99f3c853dd4761d0175692d116b041741e8be543df9e465daf997",
    ("katana-render-plantuml", "plantuml"):
        "8ac5abe949ac495680948155b2de912dfae523c8118c9250fb761d27a70c2e54",
}


def reviewed_digest(content: bytes) -> str:
    actions = _ACTION.findall(content)
    names = [name for _, _, _, name, _ in actions]
    if names.count(b"macos-proof") != 1:
        raise ValueError("expected exactly one revision-bound verifier")
    if names.count(b"linux-fonts") > 1 or len({revision for _, _, _, _, revision in actions}) != 1:
        raise ValueError("expected a single shared validation revision")
    canonical = _ACTION.sub(lambda m: m[1] + b"HiroyukiFuruno" + m[3] + b"0" * 40, content)
    return hashlib.sha256(canonical).hexdigest()


def verify_consumer(scope: dict, content: bytes) -> None:
    name = scope["repo"].removeprefix("yukiyukiyukihiro/")
    expected = REVIEWED.get((name, Path(scope["workflow"]).stem))
    if not expected or expected != reviewed_digest(content):
        raise ValueError("consumer workflow has not been reviewed")
    # 証跡には正規化前の完全な手順を記録する。
    if hashlib.sha256(content).hexdigest() != scope["workflow_sha256"]:
        raise ValueError("workflow bytes differ from receipt")
