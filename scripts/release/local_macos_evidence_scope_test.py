from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

import local_macos_evidence as evidence


class RepositoryScopeTest(unittest.TestCase):
    def test_github_origin_yields_only_the_repository_slug(self) -> None:
        for origin in (
            "https://github.com/Owner/repository.git",
            "ssh://git@github.com:22/Owner/repository.git",
            "git@github.com:Owner/repository.git",
        ):
            with self.subTest(origin=origin):
                self.assertEqual(evidence.github_repository_from_origin(origin), "Owner/repository")
        for origin in (
            "https://example.org/Owner/repository.git",
            "https://github.com/team/Owner/repository",
            "git@github.com:Owner/..",
        ):
            with self.subTest(origin=origin), self.assertRaises(evidence.EvidenceError):
                evidence.github_repository_from_origin(origin)

    def test_nested_error_and_thread_scopes_restore_without_leak(self) -> None:
        previous_root, previous_workflow = evidence.ROOT, evidence.WORKFLOW
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            owners: list[tuple[Path, Path]] = []
            for index in range(2):
                root = base / f"owner-{index}"
                workflow = root / ".github/workflows/test-and-build.yml"
                workflow.parent.mkdir(parents=True)
                workflow.write_text(str(index), encoding="utf-8")
                owners.append((root, workflow))

            def inspect(owner: tuple[Path, Path]) -> str:
                root, workflow = owner
                with evidence.repository_scope(root):
                    self.assertEqual(evidence.repository_root(), root.resolve())
                    self.assertEqual(evidence.repository_workflow(), workflow.resolve())
                    with evidence.repository_scope(workflow=workflow):
                        self.assertEqual(evidence.repository_root(), root.resolve())
                    with self.assertRaises(evidence.EvidenceError):
                        with evidence.repository_scope(workflow=base / "missing"):
                            pass
                    self.assertEqual(evidence.repository_root(), root.resolve())
                    return evidence.repository_workflow().read_text(encoding="utf-8")

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(inspect, owners)), ["0", "1"])
        self.assertIs(evidence.ROOT, previous_root)
        self.assertIs(evidence.WORKFLOW, previous_workflow)


if __name__ == "__main__":
    unittest.main()
