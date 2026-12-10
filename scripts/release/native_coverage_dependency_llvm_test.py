from __future__ import annotations

import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import native_coverage_dependency_llvm as coverage


class DependencyLlvmTests(unittest.TestCase):
    def write(self, path: Path, data: bytes) -> str:
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def bindings(self, root: Path) -> dict[str, str]:
        return {
            "profdata": str(root / "one.profraw") + "=" + self.write(root / "one.profraw", b"one"),
            "binary": str(root / "binary") + "=" + self.write(root / "binary", b"binary"),
            "profdata_tool": str(root / "llvm-profdata") + "=" + self.write(root / "llvm-profdata", b"profdata"),
            "cov_tool": str(root / "llvm-cov") + "=" + self.write(root / "llvm-cov", b"cov"),
        }

    def test_rejects_duplicate_profile_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            data = self.write(root / "one.profraw", b"one")
            with self.assertRaisesRegex(coverage.DependencyCoverageError, "duplicate"):
                coverage.merge_and_export(
                    profdata=[f"{root / 'one.profraw'}={data}", f"{root / 'one.profraw'}={data}"],
                    binary=f"{root / 'binary'}={self.write(root / 'binary', b'binary')}",
                    llvm_profdata=f"{root / 'llvm-profdata'}={self.write(root / 'llvm-profdata', b'profdata')}",
                    llvm_cov=f"{root / 'llvm-cov'}={self.write(root / 'llvm-cov', b'cov')}",
                    output_dir=root,
                )

    def test_rejects_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            paths = self.bindings(root)
            (root / "llvm-cov-export.stdout").write_text("existing")
            with self.assertRaisesRegex(coverage.DependencyCoverageError, "already exists"):
                coverage.merge_and_export(
                    profdata=[paths["profdata"]], binary=paths["binary"],
                    llvm_profdata=paths["profdata_tool"], llvm_cov=paths["cov_tool"], output_dir=root,
                )

    def test_rejects_invalid_export_and_preserves_the_raw_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            paths = self.bindings(root)
            merged = root / "merged.profdata"
            def run(command, *, cwd, stdout, stderr, check):
                if "merge" in command:
                    merged.write_bytes(b"merged")
                else:
                    stdout.write(b"{}\n")
                return subprocess.CompletedProcess(command, 0)
            with patch.object(coverage.subprocess, "run", side_effect=run), self.assertRaisesRegex(
                coverage.DependencyCoverageError, "schema is invalid"
            ):
                coverage.merge_and_export(
                    profdata=[paths["profdata"]], binary=paths["binary"],
                    llvm_profdata=paths["profdata_tool"], llvm_cov=paths["cov_tool"], output_dir=root,
                )
            self.assertEqual((root / "llvm-cov-export.stdout").read_bytes(), b"{}\n")

    def test_passes_additional_objects_to_export(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            paths = self.bindings(root)
            object_path = root / "object"
            object_spec = f"{object_path}={self.write(object_path, b'object')}"
            merged = root / "merged.profdata"
            calls: list[list[str]] = []

            def run(command, *, cwd, stdout, stderr, check):
                calls.append(command)
                if "merge" in command:
                    merged.write_bytes(b"merged")
                else:
                    stdout.write(b'{"type":"llvm.coverage.json.export","data":[]}')
                return subprocess.CompletedProcess(command, 0)

            with patch.object(coverage.subprocess, "run", side_effect=run):
                coverage.merge_and_export(
                    profdata=[paths["profdata"]], binary=[paths["binary"]], objects=[object_spec],
                    llvm_profdata=paths["profdata_tool"], llvm_cov=paths["cov_tool"], output_dir=root,
                )
            self.assertIn("--object", calls[1])
            self.assertIn(str(object_path), calls[1])

    def test_records_each_tool_invocation_without_printing_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            paths = self.bindings(root)
            merged = root / "merged.profdata"

            def run(command, *, cwd, stdout, stderr, check):
                if "merge" in command:
                    merged.write_bytes(b"merged")
                    self.assertTrue((root / "llvm-profdata-merge.argv.json").is_file())
                    stdout.write(b"merge-out\r\n")
                else:
                    self.assertTrue((root / "llvm-cov-export.argv.json").is_file())
                    stdout.write(b'{"type":"llvm.coverage.json.export","data":[]}\n')
                return subprocess.CompletedProcess(command, 0)

            with patch.object(coverage.subprocess, "run", side_effect=run):
                result = coverage.merge_and_export(
                    profdata=[paths["profdata"]], binary=paths["binary"],
                    llvm_profdata=paths["profdata_tool"], llvm_cov=paths["cov_tool"], output_dir=root,
                )
            for stem in ("llvm-profdata-merge", "llvm-cov-export"):
                for suffix in ("argv.json", "stdout", "stderr", "exit"):
                    self.assertTrue((root / f"{stem}.{suffix}").is_file())
            self.assertEqual((root / "llvm-profdata-merge.stdout").read_bytes(), b"merge-out\r\n")
            self.assertEqual(result["export"], str(root / "llvm-cov-export.stdout"))


if __name__ == "__main__":
    unittest.main()
