"""Bind the GitHub CLI executable to a trusted host-provided fingerprint."""
from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path

from review_head_types import ReviewAdmissionError


def _stamp(value: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def _require_executable(path: Path, expected_sha256: str, target_root: Path, label: str) -> None:
    if (not path.is_absolute() or path.resolve(strict=True) != path or path.is_relative_to(target_root)
            or re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None):
        raise ReviewAdmissionError(f"trusted {label} identity is invalid")
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or os.name != "nt" and not before.st_mode & 0o111:
        raise ReviewAdmissionError(f"trusted {label} is not a regular file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags)
    digest = hashlib.sha256()
    with os.fdopen(descriptor, "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ReviewAdmissionError(f"trusted {label} changed during open")
        while block := stream.read(1024 * 1024):
            digest.update(block)
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ReviewAdmissionError(f"trusted {label} changed while reading")
    if _stamp(path.lstat()) != _stamp(before) or digest.hexdigest() != expected_sha256:
        raise ReviewAdmissionError(f"trusted {label} digest differs")


def require_github_cli(path: Path, expected_sha256: str, target_root: Path) -> None:
    _require_executable(path, expected_sha256, target_root, "GitHub CLI")


def require_git(path: Path, expected_sha256: str, target_root: Path) -> None:
    _require_executable(path, expected_sha256, target_root, "Git")
