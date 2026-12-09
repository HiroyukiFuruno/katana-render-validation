from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import local_macos_evidence as mac
import verify_completed_release_context as gate
import verify_completed_release_context_test as inherited


WORKFLOW = ".github/workflows/html-native.yml"


class CompletedOwnerContextTest(unittest.TestCase):
    def test_explicit_owner_workflow_and_branch_keep_parent_and_preflight_binding(self) -> None:
        fixture = inherited.CompletedReleaseContextTest()
        fixture.setUp()
        inherited.object_at(fixture.pull, "base")["ref"] = "main"
        fixture.preflight["path"] = WORKFLOW
        workflow_api = f"{inherited.BASE}/actions/workflows/test-and-build.yml"
        inherited.json_object(fixture.responses[workflow_api])["path"] = WORKFLOW
        responses = {
            path.replace("/test-and-build.yml", "/html-native.yml"): value
            for path, value in fixture.responses.items()
        }

        def fetch(path: str) -> object:
            return responses[path]

        def binding() -> tuple[int, str, str]:
            return gate.verified_merged_pr_binding(
                fetch, inherited.REPO, inherited.HEAD, workflow_path=WORKFLOW, base_ref="main",
            )

        self.assertEqual(binding(), (7, inherited.BASE_SHA, inherited.PR_HEAD))
        fixture.preflight["path"] = gate.CI_PATH
        with self.assertRaisesRegex(ValueError, "preflight workflow identity"):
            binding()
        fixture.preflight["path"] = WORKFLOW
        inherited.object_at(fixture.pull, "base")["ref"] = "master"
        with self.assertRaisesRegex(ValueError, "repository/base mismatch"):
            binding()

    def test_owner_scope_requires_its_explicit_branch_and_workflow_bytes(self) -> None:
        fixture = inherited.CompletedReleaseContextTest()
        fixture.setUp()
        inherited.object_at(fixture.pull, "base")["ref"] = "main"
        with self.assertRaises(mac.EvidenceError):
            mac.validate_pr(fixture.pull, inherited.REPO, 7, merge_head=inherited.HEAD)
        self.assertEqual(
            mac.validate_pr(
                fixture.pull, inherited.REPO, 7, merge_head=inherited.HEAD, base_ref="main",
            ),
            (inherited.BASE_SHA, inherited.PR_HEAD),
        )
        with tempfile.TemporaryDirectory() as temporary:
            workflow = Path(temporary) / "html-native.yml"
            workflow.write_bytes(b"name: HTML native\n")
            approved_sha = mac.workflow_digest(workflow)
            self.assertFalse(mac.workflow_scope_supported(workflow))
            self.assertTrue(mac.workflow_scope_supported(workflow, expected_sha256=approved_sha))
            workflow.write_bytes(b"name: Different workflow\n")
            self.assertFalse(mac.workflow_scope_supported(workflow, expected_sha256=approved_sha))
