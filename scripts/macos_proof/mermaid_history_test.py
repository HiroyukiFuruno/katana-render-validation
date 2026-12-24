"""Test read-only reuse of the split source and isolated Rustup selection."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mermaid_html
from mermaid_score import activate_launchers, score_plan
from tool_identity import rust_environment


class ScoreToolsTests(unittest.TestCase):
    def test_same_toolchain_for_both_owner_directories(self):
        original = {"PATH": "local", "RUSTUP_TOOLCHAIN": "stable"}
        plan = score_plan()
        selected = rust_environment(plan, original)
        self.assertEqual(selected["RUSTUP_TOOLCHAIN"], dict(plan.tools)["rustc"])
        self.assertEqual(selected["PATH"], "local")
        self.assertEqual(original["RUSTUP_TOOLCHAIN"], "stable")
        with self.assertRaisesRegex(ValueError, "one Rust toolchain"):
            rust_environment(replace(plan, tools=(("cargo", "old"), ("rustc", "new"))), original)

    def test_native_tools_are_selected_only_after_both_installs(self):
        names = [key for key, _ in score_plan().commands]
        for label in ("bun-install", "html-install", "cargo-fetch", "diagnostic-tests"):
            self.assertLess(names.index(label), names.index("rustup-launchers"))
        for label in ("observation-tests", "capacity", "native-preflight", "full-score"):
            self.assertLess(names.index("rustup-launchers"), names.index(label))

    def test_activate_only_the_verified_directory_once(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp).resolve()
            directory = scratch / "tools"
            directory.mkdir()
            path = scratch / "launcher-path"
            path.write_text(str(directory) + "\n")
            env = dict(PATH="orig", GITHUB_PATH=str(path), RUNNER_TEMP=str(scratch))
            activate_launchers("bun-install", env)
            self.assertEqual(env["PATH"], "orig")
            with self.assertRaises(ValueError):
                activate_launchers("rustup-launchers", dict(env))
            dispatcher = scratch / "rustup"
            dispatcher.touch()
            for tool in ("cargo", "rustc", "rustup"):
                (directory / tool).symlink_to(dispatcher)
            path.write_text(str(directory.parent) + "\n")
            with self.assertRaises(ValueError):
                activate_launchers("rustup-launchers", dict(env))
            path.write_text(str(directory) + "\n")
            activate_launchers("rustup-launchers", env)
            self.assertNotIn("GITHUB_PATH", env)
            self.assertEqual(env["PATH"], f"{directory}:orig")


class RuntimeHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "katana-render-runtime"
        self.owner = self.root / "scratch" / "html-owner"
        self.owner.mkdir(parents=True)
        for directory in (self.root, self.owner):
            mermaid_html._git(directory, "init", "--quiet", "--template=")
        self.alternate = self.owner / ".git/objects/info/alternates"
        mermaid_html._git(self.root, "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                          "commit", "--no-gpg-sign", "--allow-empty", "-m", "fixture")
        self.revision = mermaid_html._git(self.root, "rev-parse", "HEAD").strip()

    def test_fixed_ref_readable_even_when_owned_only_by_parent(self):
        with patch.object(mermaid_html, "KRR_REFERENCE", self.revision):
            mermaid_html._borrow_runtime_history(self.owner)
        self.assertEqual(self.alternate.read_text(), str(self.root / ".git/objects") + "\n")
        self.assertEqual(mermaid_html._git(self.owner, "cat-file", "-t", self.revision).strip(), "commit")
        self.assertFalse((self.root / ".git/objects/info/alternates").exists())
        self.assertEqual(mermaid_html._git(self.root, "rev-parse", "HEAD").strip(), self.revision)
        self.assertFalse(mermaid_html._git(self.owner, "for-each-ref"))

    def test_missing_and_shallow_sources_do_not_become_alternates(self):
        mermaid_html._borrow_runtime_history(self.owner)
        self.assertFalse(self.alternate.exists())
        (self.root / ".git/shallow").write_text(self.revision + "\n")
        with patch.object(mermaid_html, "KRR_REFERENCE", self.revision):
            mermaid_html._borrow_runtime_history(self.owner)
        self.assertFalse(self.alternate.exists())

    def test_existing_object_source_is_never_overwritten(self):
        self.alternate.write_text("existing\n")
        with patch.object(mermaid_html, "KRR_REFERENCE", self.revision):
            with self.assertRaises(FileExistsError):
                mermaid_html._borrow_runtime_history(self.owner)
        self.assertEqual(self.alternate.read_text(), "existing\n")
