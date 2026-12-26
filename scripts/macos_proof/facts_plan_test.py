from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plan import FACTS, NATIVE, plan_for
from test_counts import check_test_counts


class FactsPlanTests(unittest.TestCase):
    def test_rust_facts_proof_is_separate_from_native_tests(self):
        for repo, path in FACTS.items():
            full = "yukiyukiyukihiro/" + repo
            native = plan_for(full, f".github/workflows/{NATIVE[repo]}.yml")
            facts = plan_for(full, path)
            self.assertNotEqual(native.expected({})["plan_sha256"], facts.expected({})["plan_sha256"])
            self.assertEqual(facts.commands[0], ("bun-install", ("bun", "install", "--frozen-lockfile")))
            self.assertEqual(dict(facts.tools)["bun"], "1.4.5")
            for other in set(FACTS.values()) - {path}:
                with self.assertRaises(ValueError):
                    plan_for(full, other)

    def test_reviewed_recipes_match_mac_steps(self):
        math = "katana-render-mathjax"
        mermaid = "katana-render-mermaid"
        plan = plan_for("yukiyukiyukihiro/" + math, FACTS[math])
        self.assertEqual([cmd for _, cmd in plan.commands[1:]], [
            ("just", "mathjax-import-pin-preflight"),
            ("just", "rust-facts-host-prebuild"),
            ("just", "mathjax-owned-evidence-check"),
        ])
        plan = plan_for("yukiyukiyukihiro/" + mermaid, FACTS[mermaid])
        self.assertEqual(dict(plan.tools)["python3"], "3.15.3")
        self.assertEqual([cmd[-1] for _, cmd in plan.commands[1:]], [
            "./scripts/mermaid/native-cli-process_test.ts", "native_cli_build_bindings_test.py",
            "cargo_capacity_guard_native_cli_observation_test.py", "rust-facts-owner-check",
        ])
        self.assertIn("./scripts/mermaid/native-source-manifest_test.ts", plan.commands[1][1])

    def test_wrapped_bun_tests_must_actually_run(self):
        with TemporaryDirectory() as td:
            dest = Path(td)
            (dest / "000-check.stdout").write_text("")
            for target in ("mathjax-owned-evidence-check", "rust-facts-owner-check"):
                steps = [("check", ("just", target))]
                for summary in ["", "0 pass\n0 fail", "2 pass\n1 fail"]:
                    (dest / "000-check.stderr").write_text(summary)
                    with self.assertRaises(ValueError):
                        check_test_counts(dest, steps)
                (dest / "000-check.stderr").write_text("12 pass\n0 fail")
                check_test_counts(dest, steps)
