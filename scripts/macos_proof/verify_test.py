from __future__ import annotations

import hashlib
import unittest
from pathlib import Path
from unittest.mock import patch

from github_api import Repository, Request
from plan import NATIVE, VERIFIED_WORKFLOWS, check_workflow, plan_for
from receipt import body
from receipt_test import comment, payload
from verify import event_request, reusable


ROOT = Path(__file__).resolve().parents[2]
REPO = "HiroyukiFuruno/katana-render-validation"
WORKFLOW = ".github/workflows/runtime-module-syntax.yml"
HEAD, BASE, CHECK = "1" * 40, "2" * 40, "3" * 40
REQUEST = Request(REPO, "pull_request", HEAD, BASE, 10, WORKFLOW, CHECK)


def scope():
    workflow_hash = hashlib.sha256((ROOT / WORKFLOW).read_bytes()).hexdigest()
    return dict(repo=REPO, pr=10, head=HEAD, base=BASE, tree="4" * 40,
                workflow=WORKFLOW, workflow_sha256=workflow_hash)


def endorsed():
    proof = payload()
    proof.update(plan_for(REPO, WORKFLOW).expected(scope()))
    for row, name in zip(proof["results"], proof["commands"], strict=True):
        row["name"] = name
    owner = comment()
    owner["body"] = body(proof)
    return owner


class Verification(unittest.TestCase):
    def test_stable_observation_only(self):
        owner = endorsed()
        repository = Repository(REPO)
        with patch("time.time", return_value=1200), patch.object(repository, "read") as read:
            read.return_value = scope(), [owner]
            self.assertTrue(reusable(REQUEST, repository))
            self.assertEqual(read.call_count, 2)
            read.side_effect = [(scope(), [owner]), (scope(), [])]
            self.assertFalse(reusable(REQUEST, repository))
            read.side_effect = [(scope(), [owner]), ({**scope(), "tree": "0" * 40}, [owner])]
            self.assertFalse(reusable(REQUEST, repository))

    def test_reuses_when_unrelated_comments_change_between_reads(self):
        owner = endorsed()
        owner["id"] = 101
        first_unrelated = {
            "id": 201,
            "body": "review bot started",
            "user": {"login": "review-bot", "type": "Bot"},
        }
        second_unrelated = {
            "id": 201,
            "body": "review bot finished",
            "user": {"login": "review-bot", "type": "Bot"},
        }
        repository = Repository(REPO)
        with patch("time.time", return_value=1200), patch.object(repository, "read") as read:
            read.side_effect = [
                (scope(), [first_unrelated, owner]),
                (scope(), [owner, second_unrelated]),
            ]
            self.assertTrue(reusable(REQUEST, repository))

    def test_rejects_target_evidence_replacement_edit_duplicate_or_loss(self):
        owner = endorsed()
        owner["id"] = 101
        repository = Repository(REPO)
        cases = []

        replacement = dict(owner, id=102)
        cases.append(("replacement", [replacement]))

        edited = dict(owner, updated_at="1970-01-01T00:18:21Z")
        cases.append(("edited", [edited]))

        cases.append(("duplicate", [owner, replacement]))
        cases.append(("missing", []))

        for label, confirmed in cases:
            with self.subTest(label=label), patch("time.time", return_value=1200), patch.object(
                repository, "read", side_effect=[(scope(), [owner]), (scope(), confirmed)]
            ):
                self.assertFalse(reusable(REQUEST, repository))

    def test_changed_checks_or_expired_comment(self):
        owner = endorsed()
        repository = Repository(REPO)
        with patch.object(repository, "read", return_value=(scope(), [owner])):
            self.assertFalse(reusable(REQUEST, repository))
        with self.assertRaises(ValueError):
            check_workflow({**scope(), "workflow_sha256": "a" * 64})
        with self.assertRaises(ValueError):
            plan_for(REPO, ".github/workflows/unregistered.yml")

    def test_authoritative_push_only(self):
        env = dict(GITHUB_EVENT_NAME="push", GITHUB_REPOSITORY=REPO,
                   GITHUB_WORKFLOW_REF=f"{REPO}/{WORKFLOW}@refs/heads/main",
                   GITHUB_REF="refs/heads/main", GITHUB_SHA=CHECK, GITHUB_REF_PROTECTED="true")
        event = dict(repository={"full_name": REPO}, before=BASE, after=CHECK,
                     ref=env["GITHUB_REF"], forced=False, deleted=False)
        req = event_request(env, event)
        self.assertEqual(req.event, "push")
        for override in ({"ref": "refs/heads/release/test"}, {"after": HEAD}, {"forced": True}):
            with self.assertRaises(ValueError):
                event_request(env, {**event, **override})
        with self.assertRaises(ValueError):
            event_request(dict(env, GITHUB_REF_PROTECTED="false"), event)

    def test_match_workflow_and_runner(self):
        for (name, stem), digest in VERIFIED_WORKFLOWS.items():
            if name != REPO.split("/")[1]:
                continue
            path = f".github/workflows/{stem}.yml"
            raw = (ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
            text = raw.decode()
            self.assertIn("needs: verify-mac", text)
            self.assertIn("steps.local.outcome == 'success'", text)
            self.assertIn("needs.verify-mac.outputs.reuse == 'true' && 'ubuntu-latest' || matrix.os", text)
            self.assertIn("platform: macOS arm64", text)
            self.assertIn("matrix.platform != 'macOS arm64' || needs.verify-mac.outputs.reuse != 'true'", text)
            self.assertIn("os: macos-latest", text)
            commands = plan_for(REPO, path, base=BASE).commands
            self.assertTrue(commands)
            if stem in {"native-process-proof", "runtime-module-syntax"}:
                for _, argv in commands:
                    self.assertIn(" ".join(argv), text.replace("'", ""))

    def test_registered_native_commands_are_different(self):
        def command_map(name):
            return dict(plan_for(f"HiroyukiFuruno/{name}", f".github/workflows/{NATIVE[name]}.yml").commands)
        self.assertIn("--workspace", command_map("katana-svg-engine")["test"])
        self.assertIn("svg-format-test", command_map("katana-svg-engine"))
        self.assertNotIn("--all-features", command_map("katana-render-drawio")["test"])
        self.assertIn("--test-threads=1", command_map("katana-render-html")["test"])
        self.assertEqual(command_map("katana-render-contract")["test"], ("cargo", "test", "--locked"))
