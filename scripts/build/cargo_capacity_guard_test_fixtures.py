from __future__ import annotations

import os
from pathlib import Path


def baseline_repository(fallback: Path) -> Path:
    return Path(os.environ.get("KATANA_CAPACITY_BASELINE", str(fallback))).resolve(strict=True)
