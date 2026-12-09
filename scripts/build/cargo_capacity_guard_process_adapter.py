"""Narrow adapter to the canonical shared native process proof."""
from __future__ import annotations

import importlib.util
import io
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal, overload

MeasurementRole = Literal["tool-query", "metadata", "preflight", "build", "worker"]
_PROCESS_PROOF_PATH = (
    Path(__file__).resolve().parents[1] / "native-process/process_proof.py"
)


def _load_process_proof():
    path = _PROCESS_PROOF_PATH
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise RuntimeError("shared native process proof path is not canonical")
    spec = importlib.util.spec_from_file_location("_krr_shared_process_proof", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("shared native process proof is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if Path(module.__file__).resolve(strict=True) != path:
        raise RuntimeError("shared native process proof has a foreign origin")
    return module


@overload
def command(args: Sequence[str], *, text: Literal[True], cwd: Path | None = None,
            env: Mapping[str, str] | None = None, role: MeasurementRole,
            log_directory: Path) -> str: ...


@overload
def command(args: Sequence[str], *, text: Literal[False] = False, cwd: Path | None = None,
            env: Mapping[str, str] | None = None, role: MeasurementRole,
            log_directory: Path) -> bytes: ...


def command(args: Sequence[str], *, text: bool = False, cwd: Path | None = None,
            env: Mapping[str, str] | None = None, role: MeasurementRole,
            log_directory: Path) -> str | bytes:
    process_proof = _load_process_proof()
    result = process_proof._measurement_command(
        args, role=role, log_directory=log_directory, cwd=cwd, env=env,
    )
    output = result.stdout
    if not isinstance(output, bytes):
        raise ValueError("shared measurement stdout must be bytes")
    if text:
        with io.TextIOWrapper(io.BytesIO(output)) as stream:
            return stream.read()
    return output
