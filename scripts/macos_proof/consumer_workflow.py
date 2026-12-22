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
    ("katana-svg-engine", "svg-engine"):
        "6e57dad2f326071b838bfd436070333667e1cfaf96c9973c5c5373139ca31a05",
    ("katana-render-support", "runtime-support"):
        "fe4306f234374d3f05f1cabaa8726da940c98e42e9f8bd74a7c6011c826cba9e",
    ("katana-render-contract", "contract"):
        "0edcf5d93d8ac8140b11ad304294b8db67c8330e0bd5163cdf203348bf89ccac",
    ("katana-js-runtime", "js-runtime"):
        "3c1f79198204db579b3273404971d07eb5de049148482833a0732bae21251e0a",
    ("katana-diagram-bridge", "diagram-bridge"):
        "bb1dddee82e26c0d75c27abf76d4fe91f6cae6a059cb4c032a0c90b728aef0d3",
    ("katana-render-mermaid", "mermaid-native"):
        "e6315e75b59a2bf5de8cddbc3316b8a8135f79ff0e069ae2a8b6fb2f9c638310",
    ("katana-render-mathjax", "mathjax"):
        "5690279b0a4bc7ac9533c1d397dcee62cd85db9d20e56c308cde8824ef9d3fc6",
    ("katana-render-drawio", "drawio"):
        "4453ce5a99ba61f4b4f87b38a24cae4b50fd07978c34a441210620683fb9c06a",
    ("katana-render-plantuml", "plantuml"):
        "2e22cdf7e03b5a83df0ad9d0db810629a0c7fc5361e0f4cdbf74a0b67ea9aff2",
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
