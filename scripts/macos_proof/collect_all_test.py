"""リポジトリ別の実行範囲と既存の検査入口を確認する。"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import collect_all
from consumer_workflow import REVIEWED
from owner_identity import PREFIX, default_branch
from plan import VERIFIED_WORKFLOWS


class LocalWorkflowSelection(unittest.TestCase):
    def test_shared_workflows_follow_the_committed_ci(self):
        root = Path(__file__).resolve().parents[2]
        paths = collect_all.workflows(root, PREFIX + "katana-render-validation")
        self.assertEqual(len(paths), 8)
        self.assertEqual({Path(p).stem for p in paths}, {stem for _, stem in VERIFIED_WORKFLOWS})

    def test_per_repository_count_and_owner(self):
        self.assertEqual(PREFIX, "yukiyukiyukihiro/")
        self.assertEqual(len(REVIEWED), 14)
        self.assertEqual(len({repo for repo, _ in REVIEWED}), 10)
        self.assertEqual(default_branch(collect_all.RUNTIME), "master")
        self.assertEqual(default_branch(PREFIX + "katana-render-validation"), "main")

    def test_drift_detected_before_any_execution(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            workflows = root / ".github/workflows"
            workflows.mkdir(parents=True)
            (workflows / "contract.yml").write_text("name: contract\n")
            with self.assertRaisesRegex(ValueError, "differ from the checkout"):
                collect_all.workflows(root, PREFIX + "katana-render-contract")

    def test_runtime_delegates_to_its_existing_producer(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / collect_all.RUNTIME_PRODUCER
            local.parent.mkdir(parents=True)
            local.touch()
            workflow = root / ".github/workflows/test-and-build.yml"
            workflow.parent.mkdir(parents=True)
            workflow.touch()
            paths = collect_all.workflows(root, collect_all.RUNTIME)
            self.assertEqual(paths, (".github/workflows/test-and-build.yml",))
        args = argparse.Namespace(repo=collect_all.RUNTIME, pr=42, publish=True, check=False)
        with patch.object(collect_all, "workflows", return_value=paths), patch("subprocess.run") as run:
            collect_all.run(args)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][2:], [
            str(collect_all.RUNTIME_PRODUCER), "--repo", collect_all.RUNTIME, "--pr", "42", "--publish",
        ])

    def test_local_inventory_does_not_run_or_publish(self):
        args = argparse.Namespace(repo=PREFIX + "katana-render-validation", check=True)
        with patch("subprocess.run") as run, patch("builtins.print"), patch.object(
            Path, "cwd", return_value=Path(__file__).resolve().parents[2],
        ):
            collect_all.run(args)
        run.assert_not_called()
