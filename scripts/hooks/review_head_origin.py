"""Load only source bytes already authenticated by the trusted runner."""
from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType

LOAD_ORDER = ("review_head_types", "review_head_source", "review_head_binary", "review_head_checkout",
              "review_head_threads", "review_head_formal", "review_head_receipts", "review_head_fallback",
              "review_head_admission", "review_head_github", "review_head_cli")


def load_verified_modules(directory: Path, sources: dict[str, bytes]) -> None:
    loaded: list[str] = []
    try:
        for name in LOAD_ORDER:
            if name in sys.modules or name not in sources:
                raise ValueError("trusted review module set differs")
            module = ModuleType(name)
            module.__file__ = str(directory / (name + ".py"))
            sys.modules[name] = module
            loaded.append(name)
            # WHY: execute the exact bytes already checked, never reopen a mutable module path.
            exec(compile(sources[name], module.__file__, "exec"), module.__dict__)
    except BaseException:
        for name in reversed(loaded):
            sys.modules.pop(name, None)
        raise
