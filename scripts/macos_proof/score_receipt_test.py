from __future__ import annotations

import base64
import hashlib
import json
import unittest
from unittest.mock import Mock, patch

from github_api import Request
from mermaid_projection import projection_bytes
from mermaid_projection_test import HEAD, HTML, projection
from plan import SCORE, plan_for
from receipt import body
from receipt_test import comment, expected, payload
from score_receipt import SCORE_BLOBS, check_steps
from verify import reusable


REPO = "yukiyukiyukihiro/" + SCORE[0]
WORKFLOW = SCORE[1]
BASE = "c" * 40


def scope():
    return dict(expected(), repo=REPO, workflow=WORKFLOW, head=HEAD, base=BASE)


def measured():
    plan = plan_for(REPO, WORKFLOW)
    value = dict(payload(), **plan.expected(scope()), score=projection())
    value["results"] = [dict(value["results"][0], name=label) for label, _ in plan.commands]
    value["results"][-1]["stdout"] = hashlib.sha256(projection_bytes(value["score"])).hexdigest()
    return value


def descriptor(commit=HTML):
    release = {"crate": "katana-render-html", "version": "0.4.26", "commit": commit, "sha256": "a" * 64}
    raw = json.dumps(release).encode()
    return dict(type="file", encoding="base64", path="scripts/mermaid/full-scoring-html-release.json",
                size=len(raw), content=base64.b64encode(raw).decode())


class ScoreReceiptTests(unittest.TestCase):
    def test_bound_summary_mandatory_for_scoring_only(self):
        value = measured()
        proof = value.pop("score")
        with self.assertRaises(ValueError):
            body(value)
        with self.assertRaises(ValueError):
            body(dict(payload(), score=proof))
        proof["languages"][0]["minimumScore"] = 99.5
        with self.assertRaises(ValueError):
            body(dict(value, score=proof))

    def test_only_reviewed_actions_allow_reuse(self):
        source = Mock()
        items = [dict(path=k, sha=v, type="blob", mode="100644") for k, v in SCORE_BLOBS.items()]
        tree = dict(sha=scope()["tree"], truncated=False, tree=items)
        source.api.return_value = tree
        check_steps(source, scope())
        for invalid in (dict(tree, truncated=True), dict(tree, tree=items[:-1]),
                        dict(tree, tree=[*items, items[0]]),
                        dict(tree, tree=[dict(items[0], mode="120000"), *items[1:]]),
                        dict(tree, tree=[dict(items[0], sha=HEAD), *items[1:]])):
            source.api.return_value = invalid
            with self.assertRaises(ValueError):
                check_steps(source, scope())

    @patch("verify.time.time", return_value=1102)
    def test_push_returns_original_score_and_rejects_other_html(self, _clock):
        request = Request(REPO, "push", "f" * 40, BASE, 0, WORKFLOW)
        source = Mock()
        source.read.return_value = (scope(), [dict(comment(), body=body(measured()))])
        source.api.return_value = descriptor()
        fields = {}
        self.assertTrue(reusable(request, source, output=fields))
        self.assertEqual(projection_bytes(projection()), (fields["score"] + "\n").encode())
        self.assertNotEqual(json.loads(fields["score"])["mermaidCommit"], request.revision)
        source.api.return_value = descriptor("d" * 40)
        with self.assertRaises(ValueError):
            reusable(request, source)

    def test_preflight_and_formal_checks_are_both_required(self):
        from mermaid_score import score_plan
        labels = dict(score_plan().commands)
        self.assertIn("--protect-root-producer", labels["native-preflight"])
        self.assertIn("score_full.sh", labels["full-score"][-1])
        self.assertIn("html-browser", labels)
        self.assertEqual(labels["font-observation"][:-1], labels["font-acceptance"])
        self.assertNotIn("--observe-before", labels["font-acceptance"])
        self.assertFalse(any("defaults write" in str(args) for args in labels.values()))
