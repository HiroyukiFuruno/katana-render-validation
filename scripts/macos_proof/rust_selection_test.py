"""Keep the local and runner toolchain identical for each reviewed workflow."""

from dataclasses import replace
from pathlib import Path
import unittest

from collect import workspace_environment
from plan import plan_for
from tool_identity import rust_environment


def tools_for(repo, workflow):
    return plan_for("yukiyukiyukihiro/katana-" + repo,
                    ".github/workflows/" + workflow + ".yml", base="a" * 40)


class RustSelectionTests(unittest.TestCase):
    def test_new_owners_share_the_verified_toolchain(self):
        for repo, stem in (("render-drawio", "drawio"), ("svg-engine", "svg-engine")):
            plan = tools_for(repo, stem)
            with self.subTest(repo=repo):
                self.assertEqual(dict(plan.tools)["rustc"], "1.101.0")
                self.assertEqual(dict(plan.tools)["cargo"], "1.101.0")

    def test_validator_and_runner_agree(self):
        workflows = Path(__file__).resolve().parents[2] / ".github/workflows"
        for stem in ("cargo-capacity-guard", "native-coverage", "rust-facts"):
            workflow = (workflows / f"{stem}.yml").read_text()
            plan = tools_for("render-validation", stem)
            env = rust_environment(plan, {"PATH": "bin"})
            selected = env["RUSTUP_TOOLCHAIN"]
            self.assertEqual(selected, "1.101.0")
            self.assertEqual(workflow.count(f"toolchain: '{selected}'"), 1)

    def test_only_scoring_workspaces_override_the_parent_selection(self):
        for repo, stem, changes_directory in (
            ("render-validation", "cargo-capacity-guard", False),
            ("render-validation", "native-coverage", False),
            ("render-validation", "rust-facts", False),
            ("svg-engine", "svg-engine", False),
            ("render-drawio", "drawio", True),
            ("render-mermaid", "mermaid-full-scoring", True),
        ):
            scope = {"repo": f"yukiyukiyukihiro/katana-{repo}", "workflow": f".github/workflows/{stem}.yml"}
            plan = tools_for(repo, stem)
            original = {"PATH": "bin"}
            with self.subTest(stem=stem):
                result = workspace_environment(plan, scope, original)
                expected = dict(plan.tools)["rustc"] if changes_directory else None
                self.assertEqual(result.get("RUSTUP_TOOLCHAIN"), expected)
                self.assertNotIn("RUSTUP_TOOLCHAIN", original)

    def test_non_rust_steps_do_not_select_rust(self):
        plan = tools_for("render-validation", "runtime-module-syntax")
        self.assertEqual(rust_environment(plan, {"PATH": "bin"}), {"PATH": "bin"})

    def test_incomplete_pairs_are_rejected(self):
        plan = tools_for("svg-engine", "svg-engine")
        for name in ("rustc", "cargo"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                rust_environment(replace(plan, tools=((name, "1.101.0"),)), {})
