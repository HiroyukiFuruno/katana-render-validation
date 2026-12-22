"""Collect and bind the private Draw.io score reports."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path


FIELDS = ("slug", "score", "canvasRmseScore", "canvasMaeScore", "contentRmseScore",
          "contentMaeScore", "contentPhashScore", "rawDimensionScore", "minScore",
          "exceptionReason", "passed")
METRICS = ("canvasMaeScore", "contentMaeScore", "rawDimensionScore")
TIMING = ("**/timing/*.json", "**/timing/*.sha256")
FULL = ("full-plan.json", "logs/*.log", "*/pipeline-summary.json")


def _assert_path(root: Path, path: Path) -> None:
    current = root
    for part in path.relative_to(root).parts:
        current /= part
        if current.is_symlink():
            raise ValueError("symlink in report path")
    if not path.is_file():
        raise ValueError("report is not a regular file")


def _report_files(root: Path) -> tuple[list[Path], list[Path]]:
    representative = sorted(root.glob("tmp/krr-drawio-ci.*/representative/comparison/scores.json"))
    full = sorted(root.glob("tmp/krr-drawio-full.*/*/comparison/scores.json"))
    if len(representative) != 1 or len(full) != 25:
        raise ValueError("expected one representative and 25 full score reports")
    if len({path.parents[2] for path in full}) != 1:
        raise ValueError("full reports must come from one run")
    for path in representative + full:
        _assert_path(root, path)
    return representative, full


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    value = dict(items)
    if len(items) != len(value):
        raise ValueError("duplicate field in score")
    return value


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError("scores.json must be an array of objects")
    rows = [row for row in value if isinstance(row, dict)]
    if any(set(row) != set(FIELDS) for row in rows):
        raise ValueError("unsupported score row schema")
    return rows


def _number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"invalid {label}")
    return float(value)


def _score(row: dict[str, object]) -> list[float]:
    slug = row["slug"]
    if not isinstance(slug, str) or not slug or row["passed"] is not True:
        raise ValueError("score row is not passed")
    if row["exceptionReason"] != "" or row["minScore"] != 99:
        raise ValueError("score row threshold or exception differs")
    values = [_number(row[field], field) for field in METRICS]
    score = _number(row["score"], "score")
    if score != min(values) or not all(99 <= v <= 100 for v in values):
        raise ValueError("score does not equal the visual minimum")
    for key in ("canvasRmseScore", "contentRmseScore", "contentPhashScore"):
        _number(row[key], key)
    return values


def _supporting(run: Path, root: Path) -> list[Path]:
    selected: list[Path] = []
    patterns = TIMING + FULL if run.name.startswith("krr-drawio-full.") else TIMING
    for pattern in patterns:
        for path in run.glob(pattern):
            _assert_path(root, path)
            selected.append(path)
    return selected


def _copy_digest(files: list[tuple[Path, Path]], output: Path, checked: dict[Path, bytes]) -> str:
    if output.exists() or output.is_symlink():
        raise ValueError("output must be new")
    output.mkdir(parents=True)
    digest = hashlib.sha256()
    for source, relative in sorted(files, key=lambda item: item[1].as_posix()):
        data = checked[source] if source in checked else source.read_bytes()
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as handle:
            handle.write(data)
        name = relative.as_posix().encode()
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def read_reports(root: Path, inventory: list[str], output: Path) -> tuple[list[list[float]], str]:
    """Validate one CI/full run and privately retain only its CI evidence."""
    if len(inventory) != 630 or len(set(inventory)) != 630:
        raise ValueError("inventory must contain 630 unique keys")
    representative, full = _report_files(root)
    reports = representative + full
    checked = {report: report.read_bytes() for report in reports}
    rows: list[tuple[str, list[float]]] = []
    for report in reports:
        parsed = json.loads(checked[report], object_pairs_hook=_unique)
        for row in _rows(parsed):
            slug = row["slug"]
            if not isinstance(slug, str):
                raise ValueError("slug must be text")
            key = f"{report.parents[1].name}/{slug}"
            rows.append((key, _score(row)))
    if len(rows) != 630 or len({key for key, _ in rows}) != 630:
        raise ValueError("score reports contain missing or duplicate entries")
    found = {key: values for key, values in rows}
    if set(found) != set(inventory):
        raise ValueError("score inventory mismatch")
    files = [(path, Path("scores") / path.relative_to(root / "tmp")) for path in reports]
    for run in (representative[0].parents[2], full[0].parents[2]):
        files.extend((path, Path("evidence") / path.relative_to(root / "tmp"))
                     for path in _supporting(run, root))
    return [found[key] for key in inventory], _copy_digest(files, output, checked)
