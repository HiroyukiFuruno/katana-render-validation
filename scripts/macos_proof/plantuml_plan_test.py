from __future__ import annotations

import unittest

from plantuml_plan import plantuml_plan


class PlantUmlPlanTests(unittest.TestCase):
    def test_macos_plan_keeps_all_non_linux_workflow_checks(self) -> None:
        plan = plantuml_plan()
        self.assertEqual(
            tuple(label for label, _ in plan.commands),
            (
                "graphviz",
                "plantuml-install",
                "format",
                "clippy",
                "plantuml-test",
                "cli-smoke",
                "cli-svg",
            ),
        )
        self.assertNotIn("plantuml-reference-output", dict(plan.commands))
        self.assertNotIn("plantuml-compare-ci", dict(plan.commands))

    def test_fixture_requirement_and_smoke_output_are_explicit(self) -> None:
        commands = dict(plantuml_plan().commands)
        self.assertEqual(
            commands["plantuml-test"],
            ("env", "KRR_PLANTUML_REQUIRE_FIXTURES=1", "just", "plantuml-test"),
        )
        smoke = commands["cli-smoke"]
        self.assertIn("--locked", smoke)
        self.assertIn("tests/fixtures/plantuml/representative/01-sequence.puml", smoke)
        self.assertEqual(smoke[-1], "__SCRATCH__/plantuml-sequence.svg")
        self.assertEqual(commands["cli-svg"], ("grep", "-q", "<svg", smoke[-1]))

    def test_required_tool_versions_are_bound(self) -> None:
        self.assertEqual(
            plantuml_plan().tools,
            (("java", "21."), ("rustc", "1.100.1"), ("cargo", "1.100.1"), ("just", "1.59.0")),
        )


if __name__ == "__main__":
    unittest.main()
