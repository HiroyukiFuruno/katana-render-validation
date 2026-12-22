"""Materialize an immutable Git-tree view for macOS facts generation."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
from typing import Iterator


_TREE_RE = re.compile(r"[0-9a-f]{40}\Z")
_MODES = {"100644": 0o644, "100755": 0o755}


def _git(root: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(root), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.stdout


def _tracked(root: Path) -> set[str]:
    return {item.decode("utf-8") for item in _git(root, "ls-files", "-z").split(b"\0") if item}


def _tree_entries(root: Path, tree: str) -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for record in _git(root, "ls-tree", "-rz", "--full-tree", tree).split(b"\0"):
        if not record:
            continue
        header, separator, raw_path = record.partition(b"\t")
        fields = header.split()
        if not separator or len(fields) != 3:
            raise ValueError("malformed Git tree entry")
        mode, kind, oid = (field.decode("ascii", "strict") for field in fields)
        path = raw_path.decode("utf-8", "strict")
        if kind != "blob" or mode not in _MODES or not re.fullmatch(r"[0-9a-f]{40}", oid):
            raise ValueError("tree contains a non-regular file")
        relative = PurePosixPath(path)
        if relative.is_absolute() or ".." in relative.parts or "." in relative.parts:
            raise ValueError("tree path escapes workspace")
        if not path or path in entries:
            raise ValueError("tree contains a duplicate path")
        entries[path] = (oid, mode)
    return entries


def _safe_path(root: Path, relative: str) -> Path:
    candidate = root / Path(*PurePosixPath(relative).parts)
    resolved_root = root.resolve()
    resolved = candidate.resolve(strict=False)
    if resolved != resolved_root / relative or resolved_root not in resolved.parents:
        raise ValueError("tracked path escapes workspace")
    return candidate


def _blob_id(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def _verify(root: Path, entries: dict[str, tuple[str, str]], *, git_root: bool) -> None:
    if git_root and _tracked(root) != set(entries):
        raise ValueError("tracked files differ from requested Git tree")
    for relative, (oid, mode) in entries.items():
        source = _safe_path(root, relative)
        info = os.lstat(source)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ValueError("tracked path is not a regular file")
        if bool(info.st_mode & 0o111) != (mode == "100755"):
            raise ValueError("tracked file mode differs from Git tree")
        data = source.read_bytes()
        if _blob_id(data) != oid:
            raise ValueError("tracked file differs from Git tree blob")


def _copy(root: Path, destination: Path, entries: dict[str, tuple[str, str]]) -> None:
    for relative, (_, mode) in entries.items():
        source = _safe_path(root, relative)
        target = _safe_path(destination, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        os.chmod(target, _MODES[mode])


@contextmanager
def facts_workspace(root: Path, tree: str) -> Iterator[Path]:
    """Yield a temporary copy of ``root`` exactly as represented by ``tree``."""
    if not isinstance(root, Path) or not root.is_dir():
        raise ValueError("root must be a directory Path")
    if not isinstance(tree, str) or not _TREE_RE.fullmatch(tree):
        raise ValueError("tree must be a 40-character lowercase Git object id")
    if _git(root, "cat-file", "-t", tree).strip() != b"tree":
        raise ValueError("expected a Git tree")
    entries = _tree_entries(root, tree)
    if not entries:
        raise ValueError("empty Git tree")
    _verify(root, entries, git_root=True)
    with tempfile.TemporaryDirectory(prefix="krr-macos-facts-") as temporary:
        destination = Path(temporary).resolve()
        _copy(root, destination, entries)
        _verify(destination, entries, git_root=False)
        try:
            yield destination
        finally:
            _verify(destination, entries, git_root=False)
