"""Bind every Draw.io score to an ordered fixture inventory without publishing private logs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re


import owner_identity

FIXTURES = "tests/fixtures/drawio/"
BASELINE = FIXTURES + "representative/score-baseline.json"
SCHEMA = "krr-drawio-native-score-v1"
PROCEDURE = {
    BASELINE: "fe51488c7066f6687ef680d6bfaa4f7768ef205c",
    "Justfile": "c82622e9ee9784a105b3826ee1b378a1154e2ad2",
    "scripts/drawio/reference-score.ts": "6c219b8f5553ae10c8beb54b4580387696494352",
}


def applies(scope: dict) -> bool:
    return (scope.get("repo"), scope.get("workflow")) == (
        owner_identity.PREFIX + "katana-render-drawio", ".github/workflows/drawio.yml",
    )


def encode(data: object) -> bytes:
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def inventory(entries) -> tuple[list[str], str]:
    files = {}
    remaining = PROCEDURE.copy()
    for name, oid, mode in entries:
        if name not in PROCEDURE and not (name.startswith(FIXTURES) and name.endswith(".drawio")):
            continue
        if mode not in {"100644", "100755"} or not re.fullmatch("[a-f0-9]{40}", oid):
            raise ValueError("invalid Draw.io input")
        if name in PROCEDURE:
            if remaining.pop(name, None) != oid:
                raise ValueError("review changed Draw.io scoring steps or thresholds")
            continue
        relative = PurePosixPath(name.removeprefix(FIXTURES))
        group = "-".join(relative.parent.parts)
        key = f"{group}/{relative.stem}"
        if not group or key in files:
            raise ValueError("ambiguous Draw.io input")
        files[key] = (name, oid, mode)
    representatives = sum(k.startswith("representative/") for k in files)
    if (remaining or representatives != 20 or len(files) != 630
            or len({k.partition("/")[0] for k in files}) != 26):
        raise ValueError("expected the representative set and all 25 Draw.io domains")
    return sorted(files), hashlib.sha256(encode(files)).hexdigest()


def validate(score: object, head: str) -> dict:
    keys = {"schema", "head", "fixtures", "reports", "metrics"}
    if not isinstance(score, dict) or set(score) != keys or score["schema"] != SCHEMA or score["head"] != head:
        raise ValueError("unexpected Draw.io score or source")
    for key in ("fixtures", "reports"):
        if not isinstance(score[key], str) or not re.fullmatch("[a-f0-9]{64}", score[key]):
            raise ValueError("invalid Draw.io manifest digest")
    rows = score["metrics"]
    if not isinstance(rows, list) or len(rows) != 630:
        raise ValueError("incomplete Draw.io proof")
    # 代表の追加下限が空であることはPROCEDUREで確認する。3指標の最小値が各画像の得点。
    for row in rows:
        if (not isinstance(row, list) or len(row) != 3
                or not all(type(n) in (float, int) and 99 <= n <= 100 for n in row)):
            raise ValueError("invalid or below-threshold Draw.io score")
    return score


def verified(source, scope: dict, receipt: dict) -> str:
    tree = source.api(f'git/trees/{scope["tree"]}?recursive=1')
    if tree["truncated"] is not False or tree["sha"] != scope["tree"]:
        raise ValueError("incomplete Draw.io tree")
    _, digest = inventory((r["path"], r["sha"], r["mode"]) for r in tree["tree"] if r["type"] == "blob")
    score = validate(json.loads(receipt["body"].split("\n", 1)[1])["score"], scope["head"])
    if digest != score["fixtures"]:
        raise ValueError("Draw.io score is for different inputs")
    return encode(score).decode("ascii").removesuffix("\n")


def produce(head: str, tree: str, private: Path) -> None:
    from drawio_reports import read_reports
    from facts_workspace import _tree_entries

    root = Path.cwd()
    items = _tree_entries(root, tree)
    keys, digest = inventory((k, *v) for k, v in items.items())
    rows, reports = read_reports(root, keys, private)
    score = dict(schema=SCHEMA, head=head, fixtures=digest, reports=reports, metrics=rows)
    print(encode(validate(score, head)).decode("ascii"), end="")


if __name__ == "__main__":
    import sys

    produce(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
