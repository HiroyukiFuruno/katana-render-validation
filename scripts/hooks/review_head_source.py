"""Verify tracked candidate bytes directly against the reviewed Git tree."""
from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path, PurePosixPath

from review_head_types import ReviewAdmissionError


def _stamp(value: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def _path(root: Path, raw: bytes) -> Path:
    name = os.fsdecode(raw)
    parts = PurePosixPath(name)
    if (not name or "\\" in name or parts.is_absolute() or parts.as_posix() != name
            or any(part in {"", ".", ".."} for part in parts.parts)):
        raise ReviewAdmissionError("candidate tracked path is invalid")
    path = root.joinpath(*parts.parts)
    if path.parent.resolve(strict=True) != path.parent or not path.is_relative_to(root):
        raise ReviewAdmissionError("candidate tracked parent is not canonical")
    return path


def _blob_digest(path: Path, mode: bytes) -> str:
    before = path.lstat()
    if mode == b"120000" and stat.S_ISLNK(before.st_mode):
        data = os.fsencode(os.readlink(path))
        digest = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
    else:
        if (not stat.S_ISREG(before.st_mode) or mode == b"120000" and os.name != "nt"
                or mode not in {b"100644", b"100755", b"120000"}):
            raise ReviewAdmissionError("candidate tracked file type differs")
        if os.name != "nt" and bool(before.st_mode & 0o111) != (mode == b"100755"):
            raise ReviewAdmissionError("candidate tracked executable mode differs")
        digest_value = hashlib.sha1()
        digest_value.update(b"blob " + str(before.st_size).encode("ascii") + b"\0")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            if _stamp(os.fstat(stream.fileno())) != _stamp(before):
                raise ReviewAdmissionError("candidate tracked file changed during open")
            while block := stream.read(1024 * 1024):
                digest_value.update(block)
            if _stamp(os.fstat(stream.fileno())) != _stamp(before):
                raise ReviewAdmissionError("candidate tracked file changed while reading")
        digest = digest_value.hexdigest()
    if _stamp(path.lstat()) != _stamp(before):
        raise ReviewAdmissionError("candidate tracked file changed during verification")
    return digest


def verify_tracked_tree(root: Path, tree: bytes) -> int:
    """Require every regular file or symlink to equal its Git blob and mode."""
    if not tree.endswith(b"\0"):
        raise ReviewAdmissionError("candidate Git tree is incomplete")
    seen: set[bytes] = set()
    for row in tree.split(b"\0"):
        if not row:
            continue
        try:
            metadata, name = row.split(b"\t", 1)
            mode, kind, oid = metadata.split(b" ")
        except ValueError as error:
            raise ReviewAdmissionError("candidate Git tree is invalid") from error
        if (name in seen or kind != b"blob" or mode not in {b"100644", b"100755", b"120000"}
                or re.fullmatch(rb"[0-9a-f]{40}", oid) is None):
            raise ReviewAdmissionError("candidate Git tree contains an unsupported entry")
        seen.add(name)
        if _blob_digest(_path(root, name), mode).encode("ascii") != oid:
            raise ReviewAdmissionError("candidate tracked file differs from reviewed Git tree")
    if not seen:
        raise ReviewAdmissionError("candidate Git tree is empty")
    return len(seen)
