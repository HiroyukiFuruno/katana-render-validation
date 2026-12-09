"""Shared repository capacity-state initialization boundary."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat

import cargo_capacity_guard as guard
import cargo_capacity_guard_state as capacity_state
from cargo_capacity_guard_lock import GuardLock


def _regular_or_absent(path: Path, label: str) -> bool:
    """Return whether path exists, rejecting links and non-regular entries."""
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise RuntimeError(f"{label} must be a regular file")
    return True


def _validate_tmp(root: Path) -> Path:
    temporary = root / "tmp"
    if temporary.is_symlink():
        raise RuntimeError("root/tmp must not be a symlink")
    if temporary.exists() and not temporary.is_dir():
        raise RuntimeError("root/tmp must be a directory")
    return temporary


def _existing_state(state_path: Path, root: Path, target: Path) -> bool:
    if not _regular_or_absent(state_path, "capacity state"):
        return False
    try:
        state = capacity_state.validate_state(
            json.loads(state_path.read_text(encoding="utf-8")), root, target
        )
        baseline = guard.validate_recorded_baseline(state, target)
        if baseline is None:
            raise RuntimeError("existing capacity state has no calibrated baseline")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RuntimeError, ValueError) as error:
        raise RuntimeError("existing capacity state is invalid") from error
    return True


def initialize(root_argument: str, *, repository_reference: bool = False) -> str:
    if not repository_reference and (
        os.environ.get("CI") != "true" or os.environ.get("GITHUB_ACTIONS") != "true"
    ):
        raise RuntimeError("CI=true and GITHUB_ACTIONS=true are required")

    root = Path(root_argument)
    if not root.is_absolute() or ".." in root.parts:
        raise RuntimeError("root must be canonical and absolute")
    target = root / "target"
    # 既存factoryでroot、target、policyを検証する。
    reference_state = capacity_state.create_repository_reference(root, target)
    temporary = _validate_tmp(root)
    state_path = root / capacity_state.REFERENCE_STATE_PATH
    write_path = state_path.with_suffix(state_path.suffix + ".tmp")
    lock_path = root / "tmp/.cargo-capacity-guard.lock"
    if temporary.exists():
        _regular_or_absent(lock_path, "capacity guard lock")
    if write_path.exists() or write_path.is_symlink():
        raise RuntimeError("capacity state temporary path already exists")

    # 固定ポリシーの確認後にtmpを作成する。
    temporary.mkdir(parents=True, exist_ok=True)
    with GuardLock(lock_path):
        if _existing_state(state_path, root, target):
            return "capacity state already exists; preserved"
        if write_path.exists() or write_path.is_symlink():
            raise RuntimeError("capacity state temporary path already exists")
        guard.save_state(state_path, reference_state)
        try:
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            capacity_state.validate_state(saved, root, target)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            raise RuntimeError("initialized capacity state failed validation") from error
    return "initialized repository capacity reference"
