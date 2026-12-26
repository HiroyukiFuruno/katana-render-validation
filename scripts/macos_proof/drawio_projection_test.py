"""One proof must cover native checks and every scored Draw.io input."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from consumer_workflow import REVIEWED
from drawio_plan import read_proof
from drawio_projection import PROCEDURE, SCHEMA, encode, inventory, verified
from github_api import Request
from plan import plan_for
from receipt import body
from receipt_test import comment, expected, payload
from score_receipt import additional_fields
from verify import reusable


HEAD = "a" * 40
TREE = "b" * 40
BASE = "c" * 40
SCOPE = dict(repo="yukiyukiyukihiro/katana-render-drawio", workflow=".github/workflows/drawio.yml",
             head=HEAD, tree=TREE, base=BASE)


def inputs():
    groups = ["representative"] * 20 + [f"official/domain-{i % 25}" for i in range(610)]
    items = dict(PROCEDURE)
    items.update({f"tests/fixtures/drawio/{g}/f{i}.drawio": f"{i:040x}" for i, g in enumerate(groups)})
    return [(k, v, "100644") for k, v in items.items()]


class Source:
    def __init__(self):
        self.files = inputs()
        self.truncated = False

    def api(self, path):
        if path != f"git/trees/{TREE}?recursive=1":
            raise AssertionError("unexpected source")
        rows = [dict(type="blob", mode=m, path=k, sha=v) for k, v, m in self.files]
        return dict(truncated=self.truncated, sha=TREE, tree=rows)


class DrawioProjectionTest(unittest.TestCase):
    def setUp(self):
        self.source = Source()
        _, digest = inventory(self.source.files)
        self.score = dict(schema=SCHEMA, head=HEAD, fixtures=digest, reports="d" * 64,
                          metrics=[[99.5, 99, 100] for _ in range(630)])
        row = dict(name="public-proof", stdout=hashlib.sha256(encode(self.score)).hexdigest())
        self.payload = dict(SCOPE, score=self.score, results=[row])

    def test_one_workflow_covers_native_and_both_scores(self):
        self.assertRegex(REVIEWED[("katana-render-drawio", "drawio")], r"^[a-f0-9]{64}$")
        plan = plan_for(SCOPE["repo"], SCOPE["workflow"], base=BASE)
        steps = dict(plan.commands)
        self.assertEqual(steps["lengths"], ("just", "source-lines", BASE))
        self.assertIn("test", steps)
        self.assertEqual(steps["representative"], ("just", "drawio-compare-ci"))
        self.assertEqual(steps["full"], ("just", "drawio-compare-full"))
        self.assertEqual(plan.commands[-1][0], "public-proof")
        self.assertEqual(additional_fields(self.payload), {"score"})
        with self.assertRaises(ValueError):
            additional_fields({k: v for k, v in self.payload.items() if k != "score"})

    @patch("verify.time.time", return_value=1102)
    def test_pr_and_merge_require_all_commands_and_return_same_artifact(self, _clock):
        scope = dict(expected(), **SCOPE)
        plan = plan_for(scope["repo"], scope["workflow"], base=BASE)
        proof = dict(payload(), **plan.expected(scope), score=self.score)
        proof["results"] = [dict(proof["results"][0], name=name) for name, _ in plan.commands]
        proof["results"][-1].update(self.payload["results"][-1])
        owner = dict(comment(), body=body(proof))
        self.assertLess(len(owner["body"]), 65536)
        for request in (
            Request(scope["repo"], "pull_request", HEAD, BASE, scope["pr"], scope["workflow"], "e" * 40),
            Request(scope["repo"], "push", "f" * 40, BASE, 0, scope["workflow"]),
        ):
            output = {}
            with patch.object(self.source, "read", create=True, return_value=(scope, [owner])) as read:
                self.assertTrue(reusable(request, self.source, output=output))
                self.assertEqual(read.call_count, 2)
                self.assertEqual(output["score"].encode() + b"\n", encode(self.score))
                read.side_effect = [(scope, [owner]), (scope, [])]
                self.assertFalse(reusable(request, self.source))
        for name in ("test", "full", "representative"):
            bad = copy.deepcopy(proof)
            bad["results"] = [r for r in bad["results"] if r["name"] != name]
            with self.assertRaises(ValueError):
                body(bad)

    def test_checks_each_metric_and_binds_actual_stdout(self):
        for n in (False, 98.999, 100.001, None, float("nan"), float("inf")):
            for index in range(3):
                value = copy.deepcopy(self.payload)
                value["score"]["metrics"][-1][index] = n
                with self.assertRaises(ValueError):
                    additional_fields(value)
        self.score["metrics"][0][2] = 99
        with self.assertRaisesRegex(ValueError, "public proof"):
            additional_fields(self.payload)
        self.score["metrics"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            additional_fields(self.payload)

    def test_projection_must_be_exact_and_public(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            output = dest / "003-public-proof.stdout"
            output.write_bytes(encode(self.score))
            self.assertEqual(read_proof(dest, 4, HEAD), self.score)
            with self.assertRaises(ValueError):
                read_proof(dest, 4, BASE)
            for bad in (encode(self.score) + b" ", encode(dict(self.score, environment="private"))):
                output.write_bytes(bad)
                with self.assertRaises(ValueError):
                    read_proof(dest, 4, HEAD)

    def test_verifier_rejects_changed_inputs_and_incomplete_trees(self):
        message = dict(body="receipt\n" + json.dumps(self.payload))
        self.assertEqual(verified(self.source, SCOPE, message).encode() + b"\n", encode(self.score))
        self.source.truncated = True
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verified(self.source, SCOPE, message)
        self.source.truncated = False
        for index in (0, -1):
            path, _, mode = self.source.files[index]
            self.source.files[index] = (path, BASE, mode)
            with self.assertRaises(ValueError):
                verified(self.source, SCOPE, message)
            self.source.files = inputs()

    def test_inventory_rejects_missing_duplicate_symlink_or_wrong_group(self):
        files = inputs()
        name, oid, _ = files[-1]
        for items in (files[:-1], files + files[-1:], files[:-1] + [(name, oid, "120000")],
                      files[:-1] + [("tests/fixtures/drawio/representative/extra.drawio", oid, "100644")]):
            with self.assertRaises(ValueError):
                inventory(items)
