import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mermaid_html


COMMIT = "a" * 40


class HtmlSourceTests(unittest.TestCase):
    def _fake_run(self, command, *, cwd=None, env=None):
        selector = ["-B", "scripts/mermaid/select_html_release.py"]
        if command[1:3] == selector:
            Path(env["GITHUB_OUTPUT"]).write_text(f"commit={COMMIT}\n", encoding="utf-8")
            return ""
        if command[-3:] == ["init", "--quiet", "--template="]:
            return ""
        if command[-2:] == ["rev-parse", "HEAD"]:
            return COMMIT + "\n"
        if command[-2:] == ["rev-parse", "refs/katana/html-split-source"]:
            return mermaid_html.KRR_REFERENCE + "\n"
        return ""

    def test_checks_selector_and_owner_contract(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
                mermaid_html, "_run", side_effect=self._fake_run):
            root = Path(folder)
            work = root / "mermaid"
            (work / "scripts/mermaid").mkdir(parents=True)
            (work / "scripts/mermaid/select_html_release.py").write_text("", encoding="utf-8")
            with mermaid_html.html_source(work, root / "scratch", {}) as (owner, commit):
                self.assertEqual(commit, COMMIT)
                self.assertEqual(owner.name, "html-owner")

    def test_rejects_extra_selector_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / "output"
            work = root / "mermaid"
            (work / "scripts/mermaid").mkdir(parents=True)
            (work / "scripts/mermaid/select_html_release.py").write_text("", encoding="utf-8")
            def invalid(command, *, cwd=None, env=None):
                Path(env["GITHUB_OUTPUT"]).write_text(f"commit={COMMIT}\nextra\n", encoding="utf-8")
                return ""
            with patch.object(mermaid_html, "_run", side_effect=invalid):
                with self.assertRaises(ValueError):
                    with mermaid_html.html_source(work, root / "scratch", {}):
                        self.fail("invalid selector was accepted")

    def test_rejects_dirty_owner(self):
        with patch.object(mermaid_html, "_git", side_effect=["", "?? changed\n"]):
            with self.assertRaises(ValueError):
                mermaid_html._assert_clean(Path("/owner"))


if __name__ == "__main__":
    unittest.main()
