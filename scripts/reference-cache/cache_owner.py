"""Public command-line owner of the cache lock."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from local_review_lock import review_lock
from cache_operations import run_batch
from cache_types import CacheInputError
from cache_validation import cache_root

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--lock")
    args = parser.parse_args()
    try:
        root_argument = Path(args.root)
        if not root_argument.is_absolute():
            raise CacheInputError("cache root must be absolute")
        if root_argument.exists() and root_argument.is_symlink():
            raise CacheInputError("cache root must not be a symlink")
        root_argument.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = Path(args.lock) if args.lock else root_argument / ".cache.lock"
        if not lock.is_absolute() or lock.parent != root_argument:
            raise CacheInputError("lock must be directly below cache root")
        request = json.load(sys.stdin)
        operations = request.get("operations") if isinstance(request, dict) else None
        if not isinstance(operations, list) or any(not isinstance(item, dict) for item in operations):
            raise CacheInputError("request requires an operations array")
        with review_lock(lock):
            result = run_batch(cache_root(args.root), operations)
        json.dump({"ok": True, "results": result}, sys.stdout)
        sys.stdout.write("\n")
        return 0
    except Exception as error:
        json.dump({"ok": False, "error": f"{type(error).__name__}: {error}"}, sys.stdout)
        sys.stdout.write("\n")
        return 75 if type(error).__name__ == "ReviewError" else 1
