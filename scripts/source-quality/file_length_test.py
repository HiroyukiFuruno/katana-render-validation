from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

import file_length


class FileLengthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "line test"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "line@test.invalid"], cwd=self.root, check=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write(self, name: str, lines: int, final_newline: bool = True) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(f"line-{index}" for index in range(lines))
        path.write_text(text + ("\n" if final_newline and lines else ""), encoding="utf-8")
        return path

    def commit(self, message: str = "base") -> None:
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "commit.gpgsign=false", "commit", "-qm", message], cwd=self.root, check=True)

    def test_boundary_and_extensionless_executable(self) -> None:
        valid = self.write("valid.py", 200, False)
        valid_dockerfile = self.write("Dockerfile", 200, False)
        invalid_cpp = self.write("invalid.cc", 201, False)
        invalid_css = self.write("invalid.css", 201, False)
        invalid_html = self.write("invalid.html", 201, False)
        invalid_dockerfile = self.write("runtime.Dockerfile", 201, False)
        invalid = self.write("invalid.sh", 201, False)
        executable = self.write("bin/tool", 201)
        executable.chmod(0o755)
        invalid_sources = [invalid_cpp, invalid_css, invalid_html, invalid_dockerfile, invalid, executable]
        self.commit()
        sources = file_length._full_files(self.root)
        self.assertIn(valid_dockerfile, sources)
        self.assertIn(valid, sources)
        self.assertCountEqual(file_length.find_violations(sources), [(p, 201) for p in invalid_sources])

    def test_full_scan_keeps_named_sources_and_excludes_build_output(self) -> None:
        self.write("vendor/kept.py", 201)
        self.write("generated/kept.ts", 201)
        self.write("target/ignored.py", 201)
        self.write("scripts/kept.py", 200)
        self.commit()
        self.assertEqual(len(file_length._full_files(self.root)), 4)

    def test_just_recipe_names_are_sources(self) -> None:
        justfile = self.write("Justfile", 201)
        extension = self.write("scripts/quality.just", 201)
        self.commit()
        self.assertEqual(
            file_length.find_violations(file_length._full_files(self.root)),
            [(justfile, 201), (extension, 201)],
        )

    def test_changed_mode_covers_staged_unstaged_rename_and_untracked(self) -> None:
        self.write("old.py", 1)
        self.commit()
        self.write("old.py", 2)
        subprocess.run(["git", "add", "old.py"], cwd=self.root, check=True)
        subprocess.run(["git", "mv", "old.py", "renamed.py"], cwd=self.root, check=True)
        self.write("unstaged.sh", 201)
        self.assertEqual(
            file_length._changed_files(self.root, None),
            [(self.root / "renamed.py").absolute(), (self.root / "unstaged.sh").absolute()],
        )

    def test_staged_mode_reads_index_not_worktree(self) -> None:
        self.write("index.py", 1)
        self.commit()
        self.write("index.py", 201)
        subprocess.run(["git", "add", "index.py"], cwd=self.root, check=True)
        self.write("index.py", 200)
        staged = file_length._index_files(self.root)
        self.assertEqual([(path, count) for path, count, _ in staged],
                         [((self.root / "index.py").absolute(), 201)])

        self.write("index.py", 200)
        subprocess.run(["git", "add", "index.py"], cwd=self.root, check=True)
        self.write("index.py", 201)
        staged = file_length._index_files(self.root)
        self.assertEqual([(path, count) for path, count, _ in staged],
                         [((self.root / "index.py").absolute(), 200)])

    def test_line_count_uses_unicode_boundaries_in_index_and_worktree(self) -> None:
        path = self.root / "unicode.py"
        path.write_bytes("\u2028".join("line" for _ in range(201)).encode("utf-8"))
        subprocess.run(["git", "add", "unicode.py"], cwd=self.root, check=True)
        staged = file_length._index_files(self.root)
        self.assertEqual([(item[0], item[1]) for item in staged], [(path.absolute(), 201)])
        self.assertEqual(file_length._line_count(path), 201)

    def test_invalid_utf8_fails_closed_in_staged_mode(self) -> None:
        path = self.root / "invalid.py"
        path.write_bytes(b"valid\n\xff\n")
        subprocess.run(["git", "add", "invalid.py"], cwd=self.root, check=True)
        with self.assertRaises(file_length.FileLengthError):
            file_length._index_files(self.root)

    def test_staged_mode_uses_only_changed_index_entries(self) -> None:
        unchanged = self.write("old.py", 201)
        self.write("old-workflow.yml", 201)
        self.commit()
        self.write("new.sql", 201)
        subprocess.run(["git", "add", "new.sql"], cwd=self.root, check=True)
        staged = file_length._index_files(self.root)
        self.assertEqual(
            [(path, count) for path, count, _ in staged],
            [((self.root / "new.sql").absolute(), 201)],
        )
        self.assertTrue(unchanged.exists())

    def test_staged_mode_handles_initial_commit_and_deletion(self) -> None:
        initial = self.write("Makefile", 201)
        subprocess.run(["git", "add", "Makefile"], cwd=self.root, check=True)
        self.assertEqual(
            [(path, count) for path, count, _ in file_length._index_files(self.root)],
            [((self.root / "Makefile").absolute(), 201)],
        )
        self.commit("initial")
        subprocess.run(["git", "rm", "-q", "Makefile"], cwd=self.root, check=True)
        self.assertEqual(file_length._index_files(self.root), [])
        self.assertFalse(initial.exists())

    def test_staged_mode_allows_non_source_only_changes(self) -> None:
        self.write("README", 201)
        subprocess.run(["git", "add", "README"], cwd=self.root, check=True)
        self.assertEqual(file_length._index_files(self.root), [])

    def test_staged_mode_handles_rename_and_workflow_sources(self) -> None:
        self.write("old.ps1", 201)
        self.commit()
        subprocess.run(["git", "mv", "old.ps1", "workflow.yml"], cwd=self.root, check=True)
        staged = file_length._index_files(self.root)
        self.assertEqual(
            [(path, count) for path, count, _ in staged],
            [((self.root / "workflow.yml").absolute(), 201)],
        )

    def test_staged_mode_rejects_conflict_index(self) -> None:
        self.write("conflict.py", 1)
        self.commit()
        subprocess.run(["git", "switch", "-q", "-c", "side"], cwd=self.root, check=True)
        self.write("conflict.py", 2)
        self.commit("side")
        subprocess.run(["git", "switch", "-q", "-"], cwd=self.root, check=True)
        self.write("conflict.py", 3)
        self.commit("main")
        merge = subprocess.run(["git", "merge", "side"], cwd=self.root, capture_output=True)
        self.assertNotEqual(merge.returncode, 0)
        with self.assertRaises(file_length.FileLengthError):
            file_length._index_files(self.root)

    def test_nul_safe_name_and_no_change_scope(self) -> None:
        self.write("space name.py", 1)
        self.write("line\nname.py", 1)
        self.commit()
        self.assertEqual(file_length._changed_files(self.root, None), [])
        self.write("space name.py", 2)
        self.write("line\nname.py", 2)
        self.assertEqual(
            file_length._changed_files(self.root, None),
            [(self.root / "line\nname.py").absolute(), (self.root / "space name.py").absolute()],
        )

    def test_broken_tracked_symlink_fails_closed(self) -> None:
        link = self.root / "broken.py"
        link.symlink_to("missing.py")
        self.commit()
        with self.assertRaises(file_length.FileLengthError):
            file_length._full_files(self.root)

    def test_empty_scope_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(file_length.FileLengthError):
                file_length._full_files(Path(empty))

    def test_new_language_source_exceeds_limit(self) -> None:
        for name in ("src/example.cs", "src/example.zig", "src/example.ex"):
            self.write(name, 201)
        violations = file_length.find_violations(file_length._full_files(self.root))
        self.assertEqual({path.name for path, _count in violations}, {"example.cs", "example.zig", "example.ex"})


if __name__ == "__main__":
    unittest.main()
