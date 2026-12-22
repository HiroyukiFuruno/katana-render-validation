from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch
import cargo_capacity_guard_debug_object_ownership as debug_ownership
from cargo_capacity_guard_build_script_ownership import file_stamp
from cargo_capacity_guard_debug_fixture import DebugObjectFixture, _symtab


class DebugAliasTests(DebugObjectFixture):
    def test_closed_alias_group_requires_exact_indexes_and_owned_unlink_records(
        self,
    ) -> None:
        objects, indexes, groups = self.closed_alias_group()
        proof = self.proof()
        self.assertEqual(
            self.capture(proof, candidates=objects, groups=groups), objects
        )
        expected_aliases: dict[tuple[int, int], set[Path]] = {}
        for path, stamp in proof.expected.items():
            expected_aliases.setdefault(stamp[:2], set()).add(path)
        self.assertEqual(
            proof.expected_aliases,
            {inode: frozenset(paths) for inode, paths in expected_aliases.items()},
        )
        with self.assertRaisesRegex(RuntimeError, "complete object/index groups"):
            proof.validate_selection(objects)
        with self.assertRaisesRegex(RuntimeError, "complete object/index groups"):
            proof.validate_selection(frozenset({self.group_object}) | indexes)
        with self.assertRaisesRegex(
            RuntimeError, "object-only selection and its exact indexes"
        ):
            proof.validate_selection(objects | indexes | {self.work_product})
        selected = objects | indexes
        proof.validate_selection(selected)
        for path in (self.group_object, next(iter(objects - {self.group_object}))):
            path.unlink()
            remaining_aliases = [
                alias for alias in objects if alias != path and alias.exists()
            ]
            transition = (
                file_stamp(remaining_aliases[0].lstat()) if remaining_aliases else None
            )
            proof.record_owned_unlink(path, transition)
            proof.verify()
        for path in indexes:
            path.unlink()
            proof.record_owned_unlink(path)
            proof.verify()

    def test_capture_rejects_open_or_nonidentical_object_groups_and_missing_index(
        self,
    ) -> None:
        objects, indexes, groups = self.closed_alias_group()
        external_alias = self.root / "external-alias.o"
        os.link(self.group_object, external_alias)
        with self.assertRaisesRegex(RuntimeError, "alias closure"):
            self.capture(self.proof(), candidates=objects, groups=groups)

        external_alias.unlink()
        proof = self.proof()
        mismatched = ((frozenset({self.group_object, self.endpoint}), indexes),)
        with self.assertRaisesRegex(RuntimeError, "identity differs"):
            self.capture(proof, candidates=objects | {self.endpoint}, groups=mismatched)

        proof = self.proof()
        missing_index = ((objects, frozenset({next(iter(indexes))})),)
        with self.assertRaisesRegex(RuntimeError, "index closure differs"):
            self.capture(proof, candidates=objects, groups=missing_index)

    def test_capture_rejects_protected_or_directly_consumed_alias_as_whole_group(
        self,
    ) -> None:
        objects, indexes, groups = self.closed_alias_group()
        alias = next(iter(objects - {self.group_object}))
        proof = self.proof()
        self.assertEqual(
            self.capture(proof, references=(alias,), candidates=objects, groups=groups),
            frozenset(),
        )
        self.assertIsNone(proof.snapshot)

        for consumed in objects:

            def query(_: list[str], consumed: Path = consumed) -> str:
                return _symtab(str(consumed))

            proof = self.proof(query)
            with self.subTest(consumed=consumed):
                self.assertEqual(
                    self.capture(proof, candidates=objects, groups=groups), frozenset()
                )
                self.assertIsNone(proof.snapshot)

    def test_mixed_index_selection_rejects_before_any_unlink(self) -> None:
        proof = self.proof()
        self.capture(proof)
        with self.assertRaisesRegex(RuntimeError, "object-only selection"):
            proof.validate_selection(frozenset({self.object, self.work_product}))
        self.assertTrue(self.object.exists())
        self.assertTrue(self.work_product.exists())

    def test_insufficient_objects_do_not_activate_or_admit_partial_cleanup(
        self,
    ) -> None:
        proof = self.proof()
        with patch.object(
            debug_ownership,
            "_header",
            side_effect=AssertionError("unneeded header read"),
        ):
            result = proof.capture(
                self.census(),
                (),
                frozenset({self.object}),
                needed_bytes=self.object.stat().st_blocks * 512 + 1,
            )
        self.assertEqual(result, frozenset())
        self.assertIsNone(proof.snapshot)
        proof.validate_selection(frozenset({self.work_product}))
        self.assertTrue(self.object.exists())
