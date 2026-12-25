from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_head_trusted_runner import MODULES


def tool_digest() -> str:
    root = Path(__file__).resolve().parent
    rows: list[tuple[str, str, int]] = []
    for name in MODULES:
        data = (root / (name + ".py")).read_bytes()
        rows.append((name + ".py", hashlib.sha256(data).hexdigest(), len(data)))
    return hashlib.sha256(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()


class ReviewToolOriginTest(unittest.TestCase):
    def test_verified_bytes_are_used_even_if_path_changes_before_import(self) -> None:
        source = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target, tool = root / "target", root / "tool"
            target.mkdir()
            tool.mkdir()
            for name in MODULES:
                (tool / (name + ".py")).write_bytes((source / (name + ".py")).read_bytes())
            code = "\n".join((
                "import sys",
                "from pathlib import Path",
                "sys.path.insert(0, sys.argv[1])",
                "from review_head_trusted_runner import _read_tool, _load_verified_cli, measure_tool",
                "sys.path.pop(0)",
                "tool, target, expected = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]",
                "digest, sources = _read_tool(tool, target, 1)",
                "assert digest == expected",
                "marker = tool.parent / 'executed'",
                "(tool / 'review_head_formal.py').write_text(f\"open({str(marker)!r}, 'w').write('ran')\\n\")",
                "assert callable(_load_verified_cli(tool, sources).verify)",
                "assert not marker.exists()",
                "try: measure_tool(tool, target, expected, 1)",
                "except ValueError: pass",
                "else: raise AssertionError('modified tool was accepted')",
            ))
            result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(source), str(tool),
                                     str(target), tool_digest()], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
