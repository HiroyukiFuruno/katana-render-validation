from __future__ import annotations

import unittest

from browser_plan import browser_plan


BASE = "a" * 40


class BrowserPlanTests(unittest.TestCase):
    def test_workflow_commands_keep_order_and_grouped_inputs(self) -> None:
        plan = browser_plan(BASE)
        self.assertEqual(
            tuple(label for label, _ in plan.commands),
            (
                "bun-install", "source-lines-test", "source-lines", "chromium-install",
                "raster-process-evidence-tests", "raster-session-contract-tests",
                "native-build-producer-tests", "managed-native-build-tests",
                "official-renderer-tests", "reference-fixture-tests",
                "score-svg-input-tests", "browser-contract", "browser-geometry",
            ),
        )
        commands = dict(plan.commands)
        self.assertEqual(commands["source-lines"][-1], BASE)
        self.assertEqual(len(commands["managed-native-build-tests"]) - 4, 3)
        self.assertEqual(len(commands["official-renderer-tests"]) - 4, 5)
        self.assertEqual(len(commands["reference-fixture-tests"]) - 4, 6)
        self.assertEqual(len(commands["score-svg-input-tests"]) - 4, 45)

    def test_tools_follow_workflow_environment_order(self) -> None:
        self.assertEqual(
            browser_plan(BASE).tools,
            (("bun", "1.4.5"), ("just", "1."), ("python3", "3.15.3"),
             ("magick", "7."), ("node", "v26.")),
        )

    def test_invalid_base_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            browser_plan("A" * 40)
        with self.assertRaises(ValueError):
            browser_plan("not-a-sha")


if __name__ == "__main__":
    unittest.main()
