import hashlib
import unittest
from unittest.mock import patch

from consumer_workflow import REVIEWED, reviewed_digest, verify_consumer
from plan import BROWSER, SCORE, FACTS, plan_for


WORKFLOW = b"        uses: yukiyukiyukihiro/katana-render-validation/.github/actions/macos-proof@" + b"a" * 40
LEGACY_WORKFLOW = WORKFLOW.replace(b"yukiyukiyukihiro", b"HiroyukiFuruno")
CONTENT = WORKFLOW + b"\n      - run: cargo test --locked\n"


def scope(content):
    return {
        "repo": "yukiyukiyukihiro/katana-render-contract",
        "workflow": ".github/workflows/contract.yml",
        "workflow_sha256": hashlib.sha256(content).hexdigest(),
    }


class ConsumerWorkflows(unittest.TestCase):
    def test_html_native_plan_covers_rust_only(self):
        self.assertIn(("katana-render-html", "html-native"), REVIEWED)
        plan = plan_for("yukiyukiyukihiro/katana-render-html", ".github/workflows/html-native.yml")
        self.assertEqual(plan.commands, (
            ("format", ("cargo", "fmt", "--all", "--", "--check")),
            ("clippy", ("cargo", "clippy", "--locked", "--all-targets", "--all-features", "--", "-D", "warnings")),
            ("test", ("cargo", "test", "--locked", "--all-targets", "--all-features", "--", "--test-threads=1")),
        ))

    def test_only_exact_action_commit_may_change_at_registration(self):
        cases = [b"", WORKFLOW.replace(b"a" * 40, b"main"), WORKFLOW + b"\n" + WORKFLOW,
                 WORKFLOW.replace(b"yukiyukiyukihiro", b"another")]
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                reviewed_digest(raw)

    def test_legacy_owner_keeps_reviewed_digest_and_new_owner_is_usable(self):
        self.assertEqual(reviewed_digest(LEGACY_WORKFLOW), reviewed_digest(WORKFLOW))
        key = ("katana-render-contract", "contract")
        legacy_content = CONTENT.replace(WORKFLOW, LEGACY_WORKFLOW)
        with patch.dict(REVIEWED, {key: reviewed_digest(legacy_content)}):
            verify_consumer(scope(legacy_content), legacy_content)

    def test_bind_exact_source_and_registration(self):
        key = ("katana-render-contract", "contract")
        changed = CONTENT.replace(b"a" * 40, b"e" * 40)
        different_test = CONTENT.replace(b"--locked", b"")
        with patch.dict(REVIEWED, {key: reviewed_digest(CONTENT)}):
            verify_consumer(scope(CONTENT), CONTENT)
            verify_consumer(scope(changed), changed)
            with self.assertRaises(ValueError):
                verify_consumer(scope(CONTENT), changed)
            with self.assertRaises(ValueError):
                verify_consumer(scope(different_test), different_test)
            with self.assertRaises(ValueError):
                verify_consumer(dict(scope(CONTENT), workflow=".github/workflows/other.yml"), CONTENT)

    def test_font_action_must_share_the_verifier_revision(self):
        fonts = WORKFLOW.replace(b"macos-proof", b"linux-fonts")
        pair = CONTENT + fonts + b"\n"
        changed = pair.replace(b"a" * 40, b"b" * 40)
        with patch.dict(REVIEWED, {("katana-render-contract", "contract"): reviewed_digest(pair)}):
            verify_consumer(scope(pair), pair)
            verify_consumer(scope(changed), changed)
            for invalid in (
                CONTENT,
                pair + fonts,
                pair.replace(b"linux-fonts", b"unreviewed"),
                pair.replace(b"a" * 40, b"b" * 40, 1),
                pair.replace(b"linux-fonts@" + b"a" * 40, b"linux-fonts@main"),
            ):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    verify_consumer(scope(invalid), invalid)
            with self.assertRaisesRegex(ValueError, "workflow bytes differ"):
                verify_consumer(scope(pair), changed)
        with self.assertRaises(ValueError):
            reviewed_digest(fonts)

    def test_registered_groups_are_supported(self):
        for repo, stem in REVIEWED:
            path = f".github/workflows/{stem}.yml"
            plan = plan_for("yukiyukiyukihiro/" + repo, path, base="a" * 40)
            if FACTS.get(repo) == path or (repo, path) in {BROWSER, SCORE}:
                self.assertIn("bun-install", dict(plan.commands))
                self.assertIn("just", dict(plan.tools))
            else:
                self.assertIn("clippy", dict(plan.commands))
            self.assertTrue(any("test" in label for label, _ in plan.commands))
