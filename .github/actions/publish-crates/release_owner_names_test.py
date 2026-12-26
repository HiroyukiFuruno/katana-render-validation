from __future__ import annotations

import json
from pathlib import Path
import unittest

from gate import GateError, _load_owners
from publication_contract import PublicationError, load_owner


class ReleaseOwnerNamesTest(unittest.TestCase):
    owners = Path(__file__).with_name("release-owners.json")

    def test_gate_and_publication_agree_on_current_repositories(self) -> None:
        registered = json.loads(self.owners.read_text(encoding="utf-8"))
        self.assertIn("yukiyukiyukihiro/katana-render-contract", registered)
        self.assertIn("yukiyukiyukihiro/katana-js-runtime", registered)
        for repository, entry in registered.items():
            with self.subTest(repository=repository):
                self.assertEqual(repository.split("/")[0], "yukiyukiyukihiro")
                packages, manifests, checks, _ = _load_owners(self.owners, repository)
                self.assertEqual(packages, entry["packages"])
                self.assertEqual(manifests, entry["manifests"])
                self.assertEqual(checks, entry["checks"])
                self.assertEqual(load_owner(self.owners, repository), (packages, checks, manifests))

    def test_former_and_unregistered_owners_cannot_publish(self) -> None:
        for owner in ("HiroyukiFuruno", "another-owner"):
            repository = f"{owner}/katana-render-contract"
            with self.subTest(repository=repository):
                with self.assertRaises(GateError):
                    _load_owners(self.owners, repository)
                with self.assertRaises(PublicationError):
                    load_owner(self.owners, repository)
