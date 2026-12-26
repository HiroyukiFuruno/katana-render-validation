import unittest

from binding import make_binding


BASE = "1" * 40
HEAD = "2" * 40
TREE = "3" * 40
PUSH = "4" * 40
REPO = "yukiyukiyukihiro/katana-render-html"


def pr(*, state="open", draft=False, merge_commit_sha=None):
    return {"number": 7, "state": state, "draft": draft, "merge_commit_sha": merge_commit_sha,
            "base": {"ref": "main", "sha": BASE, "repo": {"full_name": REPO}},
            "head": {"sha": HEAD, "repo": {"full_name": REPO}}}


def commit(sha=HEAD, tree=TREE, parents=None):
    row = {"sha": sha, "commit": {"tree": {"sha": tree}}}
    if parents is not None:
        row["parents"] = [{"sha": value} for value in parents]
    return row


class BindingTest(unittest.TestCase):
    def test_pull_request_binding(self):
        self.assertEqual(make_binding(REPO, 7, pr(), commit(), event="pull_request", revision=HEAD, base=BASE),
                         {"repo": REPO, "pr": 7, "base": BASE, "head": HEAD, "tree": TREE})

    def test_collect_requires_draft(self):
        self.assertEqual(make_binding(REPO, 7, pr(draft=True), commit(), event="collect", revision=HEAD, base=BASE)["head"], HEAD)

    def test_push_accepts_squash_parent(self):
        push_pr = pr(state="closed", draft=False, merge_commit_sha=PUSH)
        push_pr["merged"] = True
        merged = commit(PUSH, parents=[BASE])
        self.assertEqual(make_binding(REPO, 7, push_pr, commit(), event="push", revision=PUSH, base=BASE, merged=merged)["tree"], TREE)

    def test_rejects_wrong_tree_and_parent(self):
        push_pr = pr(state="closed", draft=False, merge_commit_sha=PUSH)
        push_pr["merged"] = True
        with self.assertRaises(ValueError):
            make_binding(REPO, 7, push_pr, commit(), event="push", revision=PUSH, base=BASE, merged=commit(PUSH, tree=BASE, parents=[BASE]))
        with self.assertRaises(ValueError):
            make_binding(REPO, 7, push_pr, commit(), event="push", revision=PUSH, base=BASE, merged=commit(PUSH, parents=[HEAD]))

    def test_rejects_bool_and_wrong_branch(self):
        with self.assertRaises(ValueError):
            make_binding(REPO, True, pr(), commit(), event="pull_request", revision=HEAD, base=BASE)
        wrong = pr()
        wrong["base"]["ref"] = "master"
        with self.assertRaises(ValueError):
            make_binding(REPO, 7, wrong, commit(), event="pull_request", revision=HEAD, base=BASE)

    def test_rejects_draft_pull_and_foreign_merge_parent(self):
        with self.assertRaises(ValueError):
            make_binding(REPO, 7, pr(draft=True), commit(), event="pull_request", revision=HEAD, base=BASE)
        push_pr = pr(state="closed", draft=False, merge_commit_sha=PUSH)
        push_pr["merged"] = True
        foreign = "5" * 40
        with self.assertRaises(ValueError):
            make_binding(REPO, 7, push_pr, commit(), event="push", revision=PUSH, base=BASE,
                         merged=commit(PUSH, parents=[BASE, foreign]))
        foreign_pr = pr()
        foreign_pr["head"]["repo"]["full_name"] = "yukiyukiyukihiro/other"
        with self.assertRaises(ValueError):
            make_binding(REPO, 7, foreign_pr, commit(), event="pull_request", revision=HEAD, base=BASE)

    def test_accepts_two_parent_merge(self):
        push_pr = pr(state="closed", draft=False, merge_commit_sha=PUSH)
        push_pr["merged"] = True
        result = make_binding(REPO, 7, push_pr, commit(), event="push", revision=PUSH, base=BASE,
                              merged=commit(PUSH, parents=[BASE, HEAD]))
        self.assertEqual(result["head"], HEAD)


if __name__ == "__main__":
    unittest.main()
