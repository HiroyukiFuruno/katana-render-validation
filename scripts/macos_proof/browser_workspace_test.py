import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import browser_workspace as browser_workspace_module
from browser_workspace import browser_workspace


class BrowserWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "mermaid"
        self.svg = Path(self.temp.name) / "svg-engine"
        self.scratch = Path(self.temp.name) / "scratch"
        self.root.mkdir()
        self.svg.mkdir()
        self.scratch.mkdir()
        self._init_repo(self.root)
        self._init_repo(self.svg)
        (self.root / "README.md").write_text("base\n", encoding="utf-8")
        self._git(self.root, "add", "README.md")
        self._git(self.root, "commit", "-m", "base")
        self.base = self._git(self.root, "rev-parse", "HEAD")
        (self.root / "README.md").write_text("head\n", encoding="utf-8")
        self._git(self.root, "commit", "-am", "head")
        self.head = self._git(self.root, "rev-parse", "HEAD")
        self.tree = self._git(self.root, "rev-parse", "HEAD^{tree}")
        (self.svg / "engine.svg").write_text("<svg/>\n", encoding="utf-8")
        self._git(self.svg, "add", "engine.svg")
        self._git(self.svg, "commit", "-m", "svg")
        self.svg_commit = self._git(self.svg, "rev-parse", "HEAD")

    def _init_repo(self, path: Path) -> None:
        self._git(path, "init", "-q", "--template=")
        self._git(path, "config", "commit.gpgSign", "false")
        self._git(path, "config", "user.email", "test@example.invalid")
        self._git(path, "config", "user.name", "Browser Workspace Test")

    @staticmethod
    def _git(path: Path, *args: str) -> str:
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(path), *args],
            text=True,
        ).strip()

    def _scope(self) -> dict[str, str]:
        return {"head": self.head, "tree": self.tree, "base": self.base}

    def _patched_constants(self, legacy: str):
        return patch.multiple(
            browser_workspace_module,
            LEGACY_BASE=legacy,
            SVG_SOURCE=self.svg.as_uri(),
            SVG_COMMIT=self.svg_commit,
        )

    def test_creates_independent_head_tree_and_fetch_head_setup(self):
        with self._patched_constants(self.base):
            with browser_workspace(self.root, self._scope(), self.scratch) as (work, setup):
                self.assertNotEqual(work, self.root)
                self.assertEqual(self._git(work, "rev-parse", "HEAD"), self.head)
                self.assertEqual(self._git(work, "rev-parse", "HEAD^{tree}"), self.tree)
                svg_checkout = Path(setup["KATANA_SVG_ENGINE_SOURCE_REPO"])
                self.assertEqual(self._git(svg_checkout, "rev-parse", "FETCH_HEAD"), self.svg_commit)
                self.assertEqual(self._git(work, "diff", "--name-only", self.base), "README.md")
                self.assertEqual(self._git(work, "status", "--porcelain"), "")
                held = work
        self.assertFalse(held.exists())
        self.assertTrue(self.scratch.exists())

    def test_rejects_writes_and_reclaims_copy(self):
        with self._patched_constants(self.base), self.assertRaises(ValueError):
            with browser_workspace(self.root, self._scope(), self.scratch) as (work, _):
                (work / "README.md").write_text("changed\n", encoding="utf-8")
        self.assertFalse(work.exists())
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "head\n")

    def test_rejects_legacy_revision_newer_than_base(self):
        with self._patched_constants(self.head):
            with self.assertRaises(subprocess.CalledProcessError):
                with browser_workspace(self.root, self._scope(), self.scratch):
                    pass

    def test_rejects_scope_tree_that_is_not_head_tree(self):
        scope = self._scope()
        scope["head"] = self.base
        with self._patched_constants(self.base):
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                with browser_workspace(self.root, scope, self.scratch):
                    pass

    def test_rejects_modified_tracked_input_before_copy(self):
        (self.root / "README.md").write_text("local change\n", encoding="utf-8")
        with self._patched_constants(self.base):
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                with browser_workspace(self.root, self._scope(), self.scratch):
                    pass


if __name__ == "__main__":
    unittest.main()
