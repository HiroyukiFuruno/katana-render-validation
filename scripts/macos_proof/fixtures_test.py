import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures import validation_fixtures


class FixturesTest(unittest.TestCase):
    def test_unknown_workflow_is_empty_without_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with validation_fixtures(root, ".github/workflows/other.yml", None, root) as updates:
                self.assertEqual(updates, {})

    def test_known_workflow_requires_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(ValueError):
                with validation_fixtures(root, ".github/workflows/rust-facts.yml", None, root):
                    pass

    def test_rejects_non_path_workflow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(ValueError):
                with validation_fixtures(root, 3, None, root):
                    pass

    def test_stages_fixed_revision_and_returns_only_expected_env(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = root / "baseline"
            scratch = root / "scratch"
            baseline.mkdir()
            scratch.mkdir()
            with patch("fixtures._git_root", return_value=baseline), patch("fixtures._stage") as stage:
                with validation_fixtures(root, ".github/workflows/rust-facts.yml", baseline, scratch) as updates:
                    self.assertEqual(set(updates), {"KATANA_RUST_FACTS_BASELINE"})
                    self.assertEqual(stage.call_args.args[0], baseline)


if __name__ == "__main__":
    unittest.main()
