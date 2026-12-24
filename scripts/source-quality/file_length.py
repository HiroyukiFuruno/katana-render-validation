from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

MAX_LINES = 200
SOURCE_EXTENSIONS = frozenset({
    ".bash", ".c", ".cc", ".cjs", ".cpp", ".cs", ".css", ".cxx", ".dart", ".dockerfile", ".ex", ".exs",
    ".fs", ".fsx", ".go", ".h", ".hpp", ".html", ".hxx", ".java", ".js", ".jsx", ".just",
    ".kt", ".kts", ".lua", ".mjs", ".php", ".pl", ".psd1", ".ps1", ".psm1", ".py", ".r",
    ".rb", ".rs", ".scala", ".sh", ".sql", ".svelte", ".swift", ".ts", ".tsx", ".vue",
    ".yaml", ".yml", ".zig", ".zsh",
})
SOURCE_FILENAMES = frozenset({"Justfile", "justfile", "Makefile", "makefile", "Dockerfile"})


class FileLengthError(RuntimeError):
    pass


def _git_bytes(root: Path, args: list[str]) -> bytes:
    try:
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise FileLengthError(f"git query failed: {' '.join(args)}") from error


def _names(root: Path, args: list[str]) -> list[str]:
    try:
        return [name for name in _git_bytes(root, args).decode("utf-8").split("\0") if name]
    except UnicodeError as error:
        raise FileLengthError("git returned a non-UTF-8 path") from error


def _has_source_name(path: Path) -> bool:
    return path.name in SOURCE_FILENAMES or path.suffix.lower() in SOURCE_EXTENSIONS


def _included(path: Path, root: Path) -> bool:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        if path.is_symlink():
            raise FileLengthError(f"tracked source symlink escapes repository: {path}")
        return False
    if path.is_symlink() and not path.exists():
        raise FileLengthError(f"tracked source symlink is broken: {path}")
    if not path.is_file():
        return False
    if _has_source_name(path):
        return True
    try:
        return bool(path.stat().st_mode & 0o111) and b"\0" not in path.read_bytes()[:4096]
    except OSError as error:
        raise FileLengthError(f"cannot inspect source file: {path}") from error


def _full_files(root: Path) -> list[Path]:
    names = _names(root, ["ls-files", "-z"])
    names += _names(root, ["ls-files", "--others", "--exclude-standard", "-z"])
    files = {(root / name).absolute() for name in names if _included(root / name, root)}
    if not files:
        raise FileLengthError("no source files matched the inspection scope")
    return sorted(files)


def _changed_files(root: Path, base: str | None) -> list[Path]:
    queries = [["diff", "--name-only", "--diff-filter=ACMR", "-z"]]
    if base is not None:
        queries[0].append(base)
    queries[0].append("--")
    if base is None:
        queries.append(["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z", "--"])
    names = [name for query in queries for name in _names(root, query)]
    names += _names(root, ["ls-files", "--others", "--exclude-standard", "-z"])
    files = {(root / name).absolute() for name in names if _included(root / name, root)}
    return sorted(files)


def _index_files(root: Path) -> list[tuple[Path, int, bytes]]:
    unmerged = _git_bytes(root, ["ls-files", "--unmerged", "-z"])
    if unmerged:
        raise FileLengthError("staged inspection cannot run with unmerged index entries")
    staged_names = set(_names(root, [
        "diff", "--cached", "--no-renames", "--name-only", "--diff-filter=ACMR", "-z", "--",
    ]))
    if not staged_names:
        return []
    records = _git_bytes(root, ["ls-files", "--stage", "-z"])
    files: list[tuple[Path, int, bytes]] = []
    for record in records.split(b"\0"):
        if not record:
            continue
        metadata, name_bytes = record.split(b"\t", 1)
        mode_text, _object, _stage = metadata.decode("ascii").split()
        name = name_bytes.decode("utf-8", errors="strict")
        if name not in staged_names:
            continue
        path = root / name
        if int(mode_text, 8) == 0o120000:
            if _has_source_name(path):
                raise FileLengthError(f"staged source symlink is not inspectable: {path}")
            continue
        if not _has_source_name(path):
            if not (int(mode_text, 8) & 0o111):
                continue
        try:
            content = subprocess.run(
                ["git", "cat-file", "blob", _object],
                cwd=root,
                check=True,
                capture_output=True,
            ).stdout
        except (OSError, subprocess.CalledProcessError) as error:
            raise FileLengthError(f"staged file query failed: {path}") from error
        if b"\0" in content[:4096] and not _has_source_name(path):
            continue
        files.append((path.absolute(), _line_count_bytes(content, path), content))
    return files


def _line_count_bytes(content: bytes, path: Path) -> int:
    try:
        return len(content.decode("utf-8").splitlines())
    except UnicodeDecodeError as error:
        raise FileLengthError(f"cannot decode source file as UTF-8: {path}") from error


def _line_count(path: Path) -> int:
    try:
        return _line_count_bytes(path.read_bytes(), path)
    except OSError as error:
        raise FileLengthError(f"cannot read source file: {path}") from error


def find_violations(paths: list[Path], maximum: int = MAX_LINES) -> list[tuple[Path, int]]:
    return [(path, count) for path in paths if (count := _line_count(path)) > maximum]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enforce source file line limits")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--mode", choices=("full", "changed", "staged"), default="full")
    parser.add_argument("--base", help="git revision used by changed mode")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    options = parse_args(sys.argv[1:] if argv is None else argv)
    root = options.root.resolve()
    try:
        if options.mode == "staged":
            staged = _index_files(root)
            violations = [(path, count) for path, count, _content in staged if count > MAX_LINES]
            files = [path for path, _count, _content in staged]
        else:
            files = _full_files(root) if options.mode == "full" else _changed_files(root, options.base)
            violations = find_violations(files)
    except FileLengthError as error:
        print(f"file-length check error: {error}", file=sys.stderr)
        return 2
    print(f"file-length check: {len(files)} files, limit={MAX_LINES}, mode={options.mode}")
    for path, count in violations:
        print(f"{path.relative_to(root)}: {count} lines (limit {MAX_LINES})")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
