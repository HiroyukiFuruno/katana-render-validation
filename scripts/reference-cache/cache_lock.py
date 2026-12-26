"""Hold the shared validation OS lock until stdin closes."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from local_review_lock import review_lock


def main() -> int:
    if len(sys.argv) != 2:
        return 64
    path = Path(sys.argv[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with review_lock(path):
            sys.stdout.write("READY\n")
            sys.stdout.flush()
            sys.stdin.buffer.read()
    except Exception as error:
        sys.stderr.write(f"{error}\n")
        return 75
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
