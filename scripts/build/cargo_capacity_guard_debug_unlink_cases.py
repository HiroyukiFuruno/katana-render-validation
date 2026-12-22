from __future__ import annotations

import os
from cargo_capacity_guard_build_script_ownership import file_stamp
from cargo_capacity_guard_debug_fixture import DebugObjectFixture, _macho


class DebugUnlinkTests(DebugObjectFixture):
    def test_owned_unlink_rejects_unselected_or_unrecorded_absence(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        with self.assertRaisesRegex(RuntimeError, "outside exact selected ownership"):
            proof.record_owned_unlink(self.work_product)

        self.group_object.unlink()
        with self.assertRaisesRegex(
            RuntimeError, "admitted object changed or reappeared"
        ):
            proof.verify()
        proof.record_owned_unlink(self.group_object, file_stamp(alias.lstat()))
        proof.verify()

    def test_owned_unlink_detects_external_link_drift(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        self.record_first_owned_unlink(proof, alias)
        external = self.root / "external-after-owned-unlink.o"
        os.link(alias, external)
        with self.assertRaisesRegex(
            RuntimeError, "retained input changed|admitted object changed"
        ):
            proof.verify()
        external.unlink()

    def test_owned_unlink_detects_ctime_drift_after_record(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        self.record_first_owned_unlink(proof, alias)
        external = self.root / "temporary-ctime-alias.o"
        os.link(alias, external)
        external.unlink()
        with self.assertRaisesRegex(
            RuntimeError, "admitted object changed or reappeared"
        ):
            proof.verify()

    def test_owned_unlink_rejects_transition_ctime_drift_before_record(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        self.group_object.unlink()
        transition = file_stamp(alias.lstat())
        external = self.root / "transition-race-alias.o"
        os.link(alias, external)
        external.unlink()
        with self.assertRaisesRegex(RuntimeError, "alias changed after owned unlink"):
            proof.record_owned_unlink(self.group_object, transition)

    def test_owned_unlink_detects_replacement_drift(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        self.record_first_owned_unlink(proof, alias)
        alias.unlink()
        alias.write_bytes(_macho(1))
        with self.assertRaisesRegex(
            RuntimeError, "admitted object changed or reappeared"
        ):
            proof.verify()

    def test_owned_unlink_detects_tool_drift(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        self.record_first_owned_unlink(proof, alias)
        self.tool.write_bytes(b"changed tool")
        with self.assertRaisesRegex(RuntimeError, "LLVM tool changed"):
            proof.verify()

    def test_owned_unlink_detects_source_pin_drift(self) -> None:
        proof, _objects, _indexes, alias = self.selected_alias_group()
        self.record_first_owned_unlink(proof, alias)
        proof.input_check = lambda: (_ for _ in ()).throw(
            RuntimeError("source pin changed")
        )
        with self.assertRaisesRegex(RuntimeError, "source pin changed"):
            proof.verify()

    def test_snapshot_pins_endpoint_archive_incremental_and_namespace(self) -> None:
        proof = self.proof()
        self.capture(proof, (self.endpoint, self.archive, self.work_product))
        for path in (self.endpoint, self.archive, self.work_product):
            original = path.read_bytes()
            path.write_bytes(original + b"changed")
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(RuntimeError, "retained input"),
            ):
                proof.verify()
            path.write_bytes(original)
        proof = self.proof()
        self.capture(proof, (self.endpoint, self.archive, self.work_product))
        (self.deps / "new.o").write_bytes(_macho(1))
        with self.assertRaisesRegex(RuntimeError, "namespace"):
            proof.verify()

    def test_snapshot_rejects_symlink_and_hardlink_changes_to_retained_input(
        self,
    ) -> None:
        proof = self.proof()
        self.capture(proof, (self.endpoint,))
        replacement = self.root / "replacement"
        replacement.write_bytes(self.endpoint.read_bytes())
        self.endpoint.unlink()
        self.endpoint.symlink_to(replacement)
        with self.assertRaisesRegex(RuntimeError, "retained input"):
            proof.verify()
