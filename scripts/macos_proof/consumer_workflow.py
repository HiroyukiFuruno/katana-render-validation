"""Match reviewed consumer workflows while binding each exact action revision."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path


import owner_identity

# 共通actionは同じ公開コミットで使う。証跡には常に実際の指定を残す。
_ACTION = re.compile(
    rb"(?m)^(        uses: " + re.escape(owner_identity.PREFIX.encode("ascii")) +
    rb"katana-render-validation/\.github/actions/"
    rb"(macos-proof|linux-fonts)@)([a-f0-9]{40})$"
)
REVIEWED = {
    ("katana-render-html", "html-native"):
        "055f165f832da2c8a54005992501b6d14f0339485cb1fdcead5c5c68b672ab1b",
    ("katana-render-mermaid", "mermaid-full-scoring"):
        "092559c335b3dcd556b56c6a463692623f659dc3e498a00d324e48170dba3cb3",
    ("katana-render-mermaid", "mermaid-official-browser"):
        "c96dac824a7d19196d80e700638482fb4ff5a0097503efd86d284b6f47d4d5a8",
    ("katana-render-mathjax", "mathjax-validation"):
        "0ac85852dd72220d6bf480715bf21a2786ef268c12ffe05568acf247c365946f",
    ("katana-render-mermaid", "mermaid-rust-facts"):
        "e7cc1937b4b4a8e60ee7c6f9827cf10e33cc2031c2bcd6e72b73f7a7b72fd616",
    ("katana-svg-engine", "svg-engine"):
        "b811d9393eb82badbd1df4657882b7ef2d3f28accdc712eb93a13b28ded1a42a",
    ("katana-render-support", "runtime-support"):
        "cdc222922e4d84fe90427f7156bfae3c557cb30410ef3eac91ec1aa49084fbb3",
    ("katana-render-contract", "contract"):
        "a07c7ea2e731a6b4e339c2193c72a9ccb68146600568bdded262f170379faf28",
    ("katana-js-runtime", "js-runtime"):
        "63eb2cddf29c5931186ca78c347abb39f8f87a1b99b5c015e09e23d4b3a65d3c",
    ("katana-diagram-bridge", "diagram-bridge"):
        "5f9bca19abc560db689462ed0ec3c59ae357904284beef9c64a5bc619b27b078",
    ("katana-render-mermaid", "mermaid-native"):
        "a7901df5e2225ac4047ac7c7caf78a2ff1cfe7166b582fb66787eccce9109659",
    ("katana-render-mathjax", "mathjax"):
        "97cbb473ac9068361dbe1aa02a8f52ddc9c0b1ae0a43214be0c6b779141d49da",
    ("katana-render-drawio", "drawio"):
        "ebee66ce62d9436d2c02a0d70f52e4c8d60e32fa4efbbb740084d6a463e81f12",
    ("katana-render-plantuml", "plantuml"):
        "7752abe4734df3344bf473af23505702d98f2d0175884fa1affee5a5b3815258",
}


def reviewed_digest(content: bytes) -> str:
    actions = _ACTION.findall(content)
    names = [name for _, name, _ in actions]
    if names.count(b"macos-proof") != 1:
        raise ValueError("expected exactly one revision-bound verifier")
    if names.count(b"linux-fonts") > 1 or len({revision for _, _, revision in actions}) != 1:
        raise ValueError("expected a single shared validation revision")
    canonical = _ACTION.sub(lambda m: m[1] + b"0" * 40, content)
    return hashlib.sha256(canonical).hexdigest()


def verify_consumer(scope: dict, content: bytes) -> None:
    name = scope["repo"].removeprefix(owner_identity.PREFIX)
    expected = REVIEWED.get((name, Path(scope["workflow"]).stem))
    if not expected or expected != reviewed_digest(content):
        raise ValueError("consumer workflow has not been reviewed")
    # 証跡には正規化前の完全な手順を記録する。
    if hashlib.sha256(content).hexdigest() != scope["workflow_sha256"]:
        raise ValueError("workflow bytes differ from receipt")
