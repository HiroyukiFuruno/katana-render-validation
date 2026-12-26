from __future__ import annotations

import hashlib
import json
from pathlib import Path
import unittest

from coverage_binding import CoverageBindingError, bind_candidate_coverage
from coverage_binding_fixture import (
    BRIDGE_ARCHIVE, BRIDGE_SHA, HTML_SHA, SVG_ARCHIVE, SVG_SHA, VERSION, CoverageFixture,
)
from gate import _load_owners


class CoverageBindingTest(CoverageFixture):
    def test_binds_svg_bridge_and_html_predecessor_chain(self) -> None:
        lock = self._lock()
        lock_sha = hashlib.sha256(lock.read_bytes()).hexdigest()
        self.receipt.write_text(json.dumps(self._receipt_payload(lock_sha)), encoding="utf8")
        svg = bind_candidate_coverage(
            "yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
            [{"name": "katana-svg-engine", "version": VERSION}], self.receipt,
        )
        self.assertEqual(svg.own_sha256, SVG_ARCHIVE)
        bridge = bind_candidate_coverage(
            "yukiyukiyukihiro/katana-diagram-bridge", BRIDGE_SHA, self.root,
            [{"name": "katana-diagram-bridge", "version": "0.1.0"}], self.receipt,
        )
        self.assertEqual(bridge.prerequisites, (("katana-svg-engine", VERSION, SVG_ARCHIVE),))
        html = bind_candidate_coverage(
            "yukiyukiyukihiro/katana-render-html", HTML_SHA, self.root,
            [{"name": "katana-render-html", "version": VERSION}], self.receipt,
        )
        self.assertIsNone(html.own_package)
        self.assertEqual(len(html.prerequisites), 2)

    def test_binds_v2_shared_run_for_all_owner_roles(self) -> None:
        lock = self._lock()
        lock_sha = hashlib.sha256(lock.read_bytes()).hexdigest()
        self.receipt.write_text(json.dumps(self._v2_receipt_payload(lock_sha)), encoding="utf8")
        svg = bind_candidate_coverage(
            "yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
            [{"name": "katana-svg-engine", "version": VERSION}], self.receipt,
        )
        self.assertEqual(svg.own_sha256, SVG_ARCHIVE)
        bridge = bind_candidate_coverage(
            "yukiyukiyukihiro/katana-diagram-bridge", BRIDGE_SHA, self.root,
            [{"name": "katana-diagram-bridge", "version": "0.1.0"}], self.receipt,
        )
        self.assertEqual(bridge.prerequisites, (("katana-svg-engine", VERSION, SVG_ARCHIVE),))
        html = bind_candidate_coverage(
            "yukiyukiyukihiro/katana-render-html", HTML_SHA, self.root,
            [{"name": "katana-render-html", "version": VERSION}], self.receipt,
        )
        self.assertEqual(len(html.prerequisites), 2)

    def test_rejects_mixed_v1_and_v2_receipt_shapes(self) -> None:
        lock = self._lock()
        lock_sha = hashlib.sha256(lock.read_bytes()).hexdigest()
        payload = self._v2_receipt_payload(lock_sha)
        pair = dict(payload["pair"])
        pair["ownerRunId"] = "11111111-1111-1111-1111-111111111111"
        payload["pair"] = pair
        self.receipt.write_text(json.dumps(payload), encoding="utf8")
        with self.assertRaisesRegex(CoverageBindingError, "coverage pair schema differs"):
            bind_candidate_coverage("yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
                                    [{"name": "katana-svg-engine", "version": VERSION}], self.receipt)

    def test_v3_requires_positive_test_counts_from_each_coverage_owner(self) -> None:
        lock_sha = hashlib.sha256(self._lock().read_bytes()).hexdigest()
        payload = self._v2_receipt_payload(lock_sha)
        payload["schema"] = "krr-svg-html-candidate-coverage-v3"
        pair = dict(payload["pair"])
        payload["pair"] = pair
        pair.update({
            "schema": "krr-native-shared-dependency-coverage-v3",
            "bridgeCommit": BRIDGE_SHA,
            "bridgeArchiveSha256": BRIDGE_ARCHIVE,
            "bridgeSourceSha256": "7" * 64,
        })
        suites = dict(pair["suiteCounts"])
        bridge = [{"name": "katana-diagram-bridge", "version": "0.1.0"}]
        for tag, counts in (
            ("missing", suites),
            ("empty", suites | {"katana-diagram-bridge": 0}),
            ("bool", suites | {"katana-diagram-bridge": True}),
            ("unexpected", suites | {"katana-diagram-bridge": 10, "another-owner": 1}),
        ):
            with self.subTest(tag=tag):
                pair["suiteCounts"] = counts
                self.receipt.write_text(json.dumps(payload), encoding="utf8")
                with self.assertRaisesRegex(CoverageBindingError, "coverage suite counts are invalid"):
                    bind_candidate_coverage("yukiyukiyukihiro/katana-diagram-bridge", BRIDGE_SHA,
                                            self.root, bridge, self.receipt)
        pair["suiteCounts"] = suites | {"katana-diagram-bridge": 10}
        self.receipt.write_text(json.dumps(payload), encoding="utf8")
        binding = bind_candidate_coverage("yukiyukiyukihiro/katana-diagram-bridge", BRIDGE_SHA,
                                          self.root, bridge, self.receipt)
        self.assertIsNotNone(binding)
        self.assertEqual(binding.own_sha256, BRIDGE_ARCHIVE)
        self.assertEqual(binding.prerequisites, (("katana-svg-engine", VERSION, SVG_ARCHIVE),))
        for field, wrong in (("bridgeCommit", SVG_SHA), ("bridgeArchiveSha256", SVG_ARCHIVE)):
            with self.subTest(field=field):
                self.receipt.write_text(json.dumps(payload | {"pair": pair | {field: wrong}}), encoding="utf8")
                with self.assertRaisesRegex(CoverageBindingError, "coverage pair Bridge predecessor differs"):
                    bind_candidate_coverage("yukiyukiyukihiro/katana-diagram-bridge", BRIDGE_SHA,
                                            self.root, bridge, self.receipt)

    def test_rejects_invalid_v2_suite_counts_and_shared_fields(self) -> None:
        lock = self._lock()
        lock_sha = hashlib.sha256(lock.read_bytes()).hexdigest()
        for field, value, message in (
            ("suiteCounts", {"katana-svg-engine": 0, "katana-render-html": 84}, "suite counts"),
            ("sharedLockSha256", "not-a-sha", "shared Cargo.lock"),
            ("dependencyGraphSha256", "not-a-sha", "dependency graph"),
        ):
            with self.subTest(field=field):
                payload = self._v2_receipt_payload(lock_sha)
                pair = dict(payload["pair"])
                pair[field] = value
                payload["pair"] = pair
                self.receipt.write_text(json.dumps(payload), encoding="utf8")
                with self.assertRaisesRegex(CoverageBindingError, message):
                    bind_candidate_coverage("yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
                                            [{"name": "katana-svg-engine", "version": VERSION}], self.receipt)

    def test_unrelated_owner_without_receipt_is_unbound(self) -> None:
        binding = bind_candidate_coverage("yukiyukiyukihiro/katana-render-contract", "4" * 40,
                                         self.root, [{"name": "katana-render-contract", "version": VERSION}], None)
        self.assertIsNone(binding)

    def test_svg_publication_requires_platform_ci_and_full_paired_coverage(self) -> None:
        repository = "yukiyukiyukihiro/katana-svg-engine"
        _, _, workflows, _ = _load_owners(Path(__file__).with_name("release-owners.json"), repository)
        self.assertEqual(workflows, ["svg-engine.yml", "svg-coverage.yml"])
        lock_sha = hashlib.sha256(self._lock().read_bytes()).hexdigest()
        payload = self._receipt_payload(lock_sha)
        pair = dict(payload["pair"])
        payload["pair"] = pair
        for lines in (
            {"count": 10, "covered": 9, "percent": 90, "unmeasured": 0},
            {"count": 10, "covered": 10, "percent": 100, "unmeasured": 1},
        ):
            with self.subTest(lines=lines):
                pair["lines"] = lines
                self.receipt.write_text(json.dumps(payload), encoding="utf-8")
                with self.assertRaisesRegex(CoverageBindingError, "100/0 gate"):
                    bind_candidate_coverage(repository, SVG_SHA, self.root,
                                            [{"name": "katana-svg-engine", "version": VERSION}], self.receipt)

    def test_rejects_missing_receipt_source_mismatch_and_lock_mutation(self) -> None:
        with self.assertRaisesRegex(CoverageBindingError, "required"):
            bind_candidate_coverage("yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
                                    [{"name": "katana-svg-engine", "version": VERSION}], None)
        lock = self._lock()
        lock_sha = hashlib.sha256(lock.read_bytes()).hexdigest()
        self.receipt.write_text(json.dumps(self._receipt_payload(lock_sha)), encoding="utf8")
        invalid = self._receipt_payload(lock_sha)
        invalid_pair = dict(invalid["pair"])
        invalid_pair["dependencyRunId"] = invalid_pair["ownerRunId"]
        invalid["pair"] = invalid_pair
        self.receipt.write_text(json.dumps(invalid), encoding="utf8")
        with self.assertRaisesRegex(CoverageBindingError, "runs must differ"):
            bind_candidate_coverage("yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
                                    [{"name": "katana-svg-engine", "version": VERSION}], self.receipt)
        self.receipt.write_text(json.dumps(self._receipt_payload(lock_sha)), encoding="utf8")
        with self.assertRaisesRegex(CoverageBindingError, "source SHA"):
            bind_candidate_coverage("yukiyukiyukihiro/katana-svg-engine", "9" * 40, self.root,
                                    [{"name": "katana-svg-engine", "version": VERSION}], self.receipt)
        lock.write_text(lock.read_text() + "\n# mutation\n", encoding="utf8")
        with self.assertRaisesRegex(CoverageBindingError, "Cargo.lock differs"):
            bind_candidate_coverage("yukiyukiyukihiro/katana-render-html", HTML_SHA, self.root,
                                    [{"name": "katana-render-html", "version": VERSION}], self.receipt)

    def test_rejects_missing_or_invalid_validation_commit(self) -> None:
        lock = self._lock()
        lock_sha = hashlib.sha256(lock.read_bytes()).hexdigest()
        for value in (None, "not-a-commit", "A" * 40):
            with self.subTest(value=value):
                payload = self._receipt_payload(lock_sha)
                if value is None:
                    del payload["validationCommit"]
                else:
                    payload["validationCommit"] = value
                self.receipt.write_text(json.dumps(payload), encoding="utf8")
                with self.assertRaisesRegex(CoverageBindingError, "coverage receipt shape differs|validation commit"):
                    bind_candidate_coverage(
                        "yukiyukiyukihiro/katana-svg-engine", SVG_SHA, self.root,
                        [{"name": "katana-svg-engine", "version": VERSION}], self.receipt,
                    )


if __name__ == "__main__":
    unittest.main()
