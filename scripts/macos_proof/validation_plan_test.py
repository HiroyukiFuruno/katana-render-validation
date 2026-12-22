from __future__ import annotations

import unittest

from validation_plan import validation_plan


BASE = "a" * 40


class ValidationPlanTests(unittest.TestCase):
    def test_supported_workflows_have_explicit_commands(self) -> None:
        stems = (
            "managed-validation-hooks", "runtime-unused", "cargo-capacity-guard",
            "native-coverage", "rust-facts", "local-macos-evidence",
        )
        for stem in stems:
            plan = validation_plan(stem, BASE)
            self.assertTrue(plan.commands)
            self.assertTrue(all(label and argv and all(isinstance(arg, str) for arg in argv)
                                for label, argv in plan.commands))
        coverage = validation_plan("native-coverage", BASE)
        self.assertIn(("cargo-nextest", "0.9.148"), coverage.tools)
        self.assertIn(("cargo-llvm-cov", "0.9.4"), coverage.tools)

    def test_base_is_bound_into_changed_source_command(self) -> None:
        plan = validation_plan("managed-validation-hooks", BASE)
        command = dict(plan.commands)["changed-source-lengths"]
        self.assertEqual(command[-1], BASE)
        scratch = dict(validation_plan("runtime-unused", BASE).commands)["runtime-unused-build"]
        self.assertIn("__SCRATCH__/krr-runtime-unused", scratch)

    def test_coverage_font_context_keeps_standard_output_contract(self) -> None:
        command = dict(validation_plan("native-coverage", BASE).commands)["font-context"]
        self.assertEqual(command[-1], "font-context")

    def test_unknown_or_invalid_base_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validation_plan("unknown", BASE)
        with self.assertRaises(ValueError):
            validation_plan("rust-facts", "not-a-sha")


if __name__ == "__main__":
    unittest.main()
