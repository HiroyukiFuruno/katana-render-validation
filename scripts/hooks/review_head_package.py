"""Install the review admission tool into a dedicated external directory."""
from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path

def _stamp(value: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def package_tool(source: Path, target: Path, destination: Path) -> str:
    from review_head_trusted_runner import MODULES, fingerprint_tool

    if (not source.is_absolute() or source.resolve(strict=True) != source or not source.is_dir()
            or not target.is_absolute() or target.resolve(strict=True) != target or not target.is_dir()
            or not destination.is_absolute() or destination.parent.resolve(strict=True) != destination.parent
            or destination.is_relative_to(target) or source.is_relative_to(target)):
        raise ValueError("review tool packaging paths are invalid")
    os.mkdir(destination, 0o700)
    created: list[tuple[Path, int, int]] = []
    try:
        for name in MODULES:
            original = source / (name + ".py")
            before = original.lstat()
            if not stat.S_ISREG(before.st_mode) or original.resolve(strict=True) != original:
                raise ValueError("review tool source is not a canonical regular file")
            data = original.read_bytes()
            if _stamp(before) != _stamp(original.lstat()):
                raise ValueError("review tool source changed during packaging")
            output = destination / original.name
            descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                info = os.fstat(stream.fileno())
                created.append((output, info.st_dev, info.st_ino))
                stream.write(data)
        return fingerprint_tool(destination, target, 1)
    except BaseException:
        for path, device, inode in reversed(created):
            try:
                info = path.lstat()
                if stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == (device, inode):
                    path.unlink()
            except FileNotFoundError:
                pass
        try:
            destination.rmdir()
        except OSError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--target-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if sys.flags.isolated != 1:
            raise ValueError("review tool packaging requires isolated Python")
        source = Path(__file__).resolve(strict=True).parent
        sys.path.insert(0, str(source))
        print(package_tool(source, args.target_root, args.output_dir))
    except (OSError, ValueError):
        print("review tool packaging failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
