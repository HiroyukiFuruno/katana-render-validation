import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from github_api import Repository, Request
from receipt import MARKER, accepted, body
from receipt_test import comment, expected, payload
from verify import main
from verify_test import BASE, CHECK, HEAD, REPO, WORKFLOW


class IdentityTests(unittest.TestCase):
    def test_public_projection(self):
        original = comment()
        for override in [
            {"user": {"login": "unrelated", "type": "User"}},
            {"user": {"login": "yukiyukiyukihiro", "type": "Bot"}},
            {"author_association": "COLLABORATOR"},
            {"created_at": "1970-01-01T00:00:00Z", "updated_at": "1970-01-01T00:00:00Z"},
            {"body": original["body"].replace('{"base":', '{"pr":101,"base":')},
            {"body": original["body"] + " "},
            {"body": MARKER + "\n" + json.dumps(payload())},
        ]:
            with self.subTest(fields=list(override)):
                self.assertFalse(accepted([original | override], expected(), 1200))
        self.assertFalse(accepted([original], expected(), 90000))
        self.assertFalse(accepted([original], expected(), 1099))
        for name, value in expected().items():
            changed = expected()
            changed[name] = 4 if name == "pr" else ["lint"] if name == "commands" else "0" * len(value)
            self.assertFalse(accepted([original], changed, 1200))

    def test_failed_or_partial_command_set(self):
        proof = payload()
        rows = proof["results"]
        for invalid in [
            {"results": rows[:-1]}, {"results": rows[::-1]}, {"results": rows * 2},
            {"results": [dict(rows[0], exit=False), rows[1]]},
            {"results": [dict(rows[0], exit=1), rows[1]]},
            {"results": [dict(rows[0], elapsed_ns=0), rows[1]]},
            {"platform": "darwin-x64"}, {"tools_sha256": "?"}, {"unexpected": "environment"},
        ]:
            with self.assertRaises(ValueError):
                body(proof | invalid)

    def test_publish_only_on_protected_branch(self):
        with self.assertRaises(ValueError):
            Request("other/katana-render-validation", "pull_request", HEAD, BASE, 10, WORKFLOW, CHECK)
        with self.assertRaises(ValueError):
            Request(REPO, "push", HEAD, BASE, 10, WORKFLOW)
        with self.assertRaises(ValueError):
            Request(REPO, "pull_request", HEAD, BASE, 10, "../workflow.yml", CHECK)

    def test_api_error_requests_hosted_runner(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "output"
            event = Path(folder) / "event"
            event.write_text(json.dumps({
                "number": 8, "repository": {"full_name": REPO},
                "pull_request": {"draft": False, "number": 8, "head": {"sha": HEAD}, "base": {"sha": BASE}},
            }))
            env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REPOSITORY": REPO,
                   "GITHUB_WORKFLOW_REF": f"{REPO}/{WORKFLOW}@refs/pull/8/merge", "GITHUB_SHA": CHECK,
                   "GITHUB_EVENT_PATH": str(event), "GITHUB_OUTPUT": str(target)}
            with patch.dict("os.environ", env, clear=True), patch.object(Repository, "api", side_effect=OSError) as api:
                self.assertEqual(main(), 0)
                api.assert_called_once_with("pulls/8")
            self.assertEqual(target.read_text(), "reuse=false\n")
