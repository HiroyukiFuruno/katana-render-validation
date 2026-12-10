from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from typing import cast
import zipfile
from pathlib import Path

from native_coverage_dependency_llvm import FileBinding, _file_stamp
from native_coverage_dependency_pair import Collection
from native_coverage_shared_dependency import _suite_binaries, verify_shared_lock
from native_nextest_coverage_commands import OWNER_PACKAGES


CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"


def binding(path: Path) -> FileBinding:
    return FileBinding(
        path=path,
        digest=hashlib.sha256(path.read_bytes()).hexdigest(),
        stamp=_file_stamp(path, "fixture"),
    )


def lock_file(path: Path, rows: list[dict[str, str | None]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["version = 3", ""]
    for row in rows:
        lines.extend(["[[package]]"])
        for key in ("name", "version", "source", "checksum"):
            value = row.get(key)
            if value is not None:
                lines.append(f'{key} = {json.dumps(value)}')
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def nextest_archive(root: Path, target: Path, run_id: str, binaries: list[tuple[str, Path]]) -> Path:
    manifest = {
        "format-version": {"major": 1, "minor": 0},
        "run": {
            "run-id": run_id,
            "store-format-version": 2,
            "store-format-minor-version": 1,
            "nextest-version": "0.9.148",
            "started-at": "",
            "last-written-at": "",
            "duration-secs": 0,
            "cli-args": [],
            "build-scope-args": [],
            "env-vars": {},
            "parent-run-id": None,
            "sizes": {},
            "status": {
                "status": "completed",
                "initial-run-count": len(binaries),
                "passed": len(binaries),
                "failed": 0,
                "exit-code": 0,
            },
        },
    }
    suites = {
        suite_id: {
            "binary-id": suite_id,
            "binary-path": str(binary),
            "testcases": {"case": {"filter-match": {"status": "matches"}}},
        }
        for suite_id, binary in binaries
    }
    store = io.BytesIO()
    with zipfile.ZipFile(store, "w") as archive:
        archive.writestr(
            "meta/test-list.json",
            json.dumps({"rust-build-meta": {"target-directory": str(target)}, "rust-suites": suites}),
        )
    archive_path = root / "nextest-recording.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("store.zip", store.getvalue())
    return archive_path


def metadata_for(workspace: Path, svg_manifest: Path, html_manifest: Path, svg_id: str, html_id: str,
                 bridge_id: str, bridge_source: str, svg_binary: Path, html_binary: Path,
                 *, local_bridge_manifest: Path | None = None, local_bridge_id: str | None = None,
                 bridge_binary: Path | None = None) -> dict[str, object]:
    document: dict[str, object] = {
        "workspace_root": str(workspace),
        "packages": [
            {"id": svg_id, "name": OWNER_PACKAGES["svg"], "version": "0.4.26", "source": None,
             "manifest_path": str(svg_manifest)},
            {"id": html_id, "name": OWNER_PACKAGES["html"], "version": "0.4.26", "source": None,
             "manifest_path": str(html_manifest)},
            {"id": bridge_id, "name": OWNER_PACKAGES["bridge"], "version": "0.1.0", "source": bridge_source,
             "manifest_path": str(workspace / "registry" / "Cargo.toml")},
        ],
        "resolve": {
            "nodes": [
                {"id": html_id, "deps": [
                    {"name": "katana-svg-engine", "pkg": svg_id,
                     "dep_kinds": [{"kind": None, "target": None}]},
                    {"name": "katana-diagram-bridge", "pkg": bridge_id,
                     "dep_kinds": [{"kind": None, "target": None}]},
                ]},
                {"id": bridge_id, "deps": [
                    {"name": "katana-svg-engine", "pkg": svg_id,
                     "dep_kinds": [{"kind": None, "target": None}]},
                ]},
                {"id": svg_id, "deps": []},
            ]
        },
        "target": {"svg": str(svg_binary), "html": str(html_binary)},
    }
    if local_bridge_manifest is not None or local_bridge_id is not None or bridge_binary is not None:
        if local_bridge_manifest is None or local_bridge_id is None or bridge_binary is None:
            raise AssertionError("local Bridge fixture is incomplete")
        cast(list[dict[str, object]], document["packages"]).append(
            {"id": local_bridge_id, "name": OWNER_PACKAGES["bridge"], "version": "0.1.0", "source": None,
             "manifest_path": str(local_bridge_manifest)},
        )
        cast(dict[str, object], document["resolve"])["nodes"].append(
            {"id": local_bridge_id, "deps": [
                {"name": "katana-svg-engine", "pkg": svg_id,
                 "dep_kinds": [{"kind": None, "target": None}]},
            ]},
        )
        cast(dict[str, object], document["target"])["bridge"] = str(bridge_binary)
    return document


class SharedLockTests(unittest.TestCase):
    def test_accepts_registry_rows_bound_by_either_original_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            registry = {"name": "serde", "version": "1.0.0", "source": CRATES_IO,
                        "checksum": "a" * 64}
            html_only = {"name": "html-only", "version": "2.0.0", "source": CRATES_IO,
                         "checksum": "b" * 64}
            svg_lock = lock_file(root / "svg" / "Cargo.lock", [registry])
            html_lock = lock_file(root / "html" / "Cargo.lock", [html_only])
            shared = lock_file(root / "Cargo.lock", [
                {"name": OWNER_PACKAGES["svg"], "version": "0.4.26", "source": None, "checksum": None},
                {"name": OWNER_PACKAGES["html"], "version": "0.4.26", "source": None, "checksum": None},
                registry,
                html_only,
            ])
            self.assertEqual(verify_shared_lock(shared, svg_lock, html_lock),
                             hashlib.sha256(shared.read_bytes()).hexdigest())

    def test_rejects_unbound_version_or_checksum_and_extra_local_package(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            registry = {"name": "serde", "version": "1.0.0", "source": CRATES_IO,
                        "checksum": "a" * 64}
            svg_lock = lock_file(root / "svg" / "Cargo.lock", [registry])
            html_lock = lock_file(root / "html" / "Cargo.lock", [registry])

            def shared(rows: list[dict[str, str | None]]) -> Path:
                return lock_file(root / "Cargo.lock", rows)

            owners = [
                {"name": OWNER_PACKAGES["svg"], "version": "0.4.26", "source": None, "checksum": None},
                {"name": OWNER_PACKAGES["html"], "version": "0.4.26", "source": None, "checksum": None},
            ]
            with self.assertRaisesRegex(ValueError, "unbound version or checksum"):
                verify_shared_lock(shared(owners + [{**registry, "version": "9.9.9"}]), svg_lock, html_lock)
            with self.assertRaisesRegex(ValueError, "unbound version or checksum"):
                verify_shared_lock(shared(owners + [{**registry, "checksum": "c" * 64}]), svg_lock, html_lock)
            with self.assertRaisesRegex(ValueError, "exactly the admitted local owner packages"):
                verify_shared_lock(shared(owners + [{"name": "rogue-owner", "version": "1.0.0",
                                                     "source": None, "checksum": None}]), svg_lock, html_lock)

    def test_accepts_the_optional_bridge_owner_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            registry = {"name": "serde", "version": "1.0.0", "source": CRATES_IO,
                        "checksum": "a" * 64}
            svg_lock = lock_file(root / "svg" / "Cargo.lock", [registry])
            html_lock = lock_file(root / "html" / "Cargo.lock", [registry])
            bridge_lock = lock_file(root / "bridge" / "Cargo.lock", [registry])
            shared = lock_file(root / "Cargo.lock", [
                {"name": OWNER_PACKAGES["svg"], "version": "0.4.26", "source": None, "checksum": None},
                {"name": OWNER_PACKAGES["html"], "version": "0.4.26", "source": None, "checksum": None},
                {"name": OWNER_PACKAGES["bridge"], "version": "0.1.0", "source": None, "checksum": None},
                registry,
            ])
            self.assertEqual(
                verify_shared_lock(shared, svg_lock, html_lock, bridge_lock),
                hashlib.sha256(shared.read_bytes()).hexdigest(),
            )


class SuiteBinaryTests(unittest.TestCase):
    def fixture(self, *, recorded_mode: str = "both", duplicate_events: bool = False,
                include_bridge: bool = False
                ) -> tuple[Collection, Path, dict[str, object]]:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        workspace = root / "workspace"
        svg_manifest = workspace / "svg" / "Cargo.toml"
        html_manifest = workspace / "html" / "Cargo.toml"
        svg_manifest.parent.mkdir(parents=True)
        html_manifest.parent.mkdir(parents=True)
        bridge_manifest = workspace / "bridge" / "Cargo.toml"
        if include_bridge:
            bridge_manifest.parent.mkdir(parents=True)
        svg_manifest.write_text("[package]\nname='katana-svg-engine'\n", encoding="utf-8")
        html_manifest.write_text("[package]\nname='katana-render-html'\n", encoding="utf-8")
        (workspace / "registry").mkdir()
        target = workspace / "target" / "debug" / "deps"
        target.mkdir(parents=True)
        svg_binary = target / "svg-tests"
        html_binary = target / "html-tests"
        svg_binary.write_bytes(b"svg test binary")
        html_binary.write_bytes(b"html test binary")
        svg_binary.chmod(0o755)
        html_binary.chmod(0o755)
        bridge_binary = target / "bridge-tests"
        if include_bridge:
            bridge_binary.write_bytes(b"bridge test binary")
            bridge_binary.chmod(0o755)
        external_binary = target / "external-tests"
        external_binary.write_bytes(b"external test binary")
        external_binary.chmod(0o755)
        svg_id = "path+file:///workspace/svg#katana-svg-engine@0.4.26"
        html_id = "path+file:///workspace/html#katana-render-html@0.4.26"
        bridge_id = "registry+https://github.com/rust-lang/crates.io-index#katana-diagram-bridge@0.1.0"
        local_bridge_id = "path+file:///workspace/bridge#katana-diagram-bridge@0.1.0"
        metadata = metadata_for(workspace, svg_manifest, html_manifest, svg_id, html_id, bridge_id,
                                CRATES_IO, svg_binary, html_binary,
                                local_bridge_manifest=bridge_manifest if include_bridge else None,
                                local_bridge_id=local_bridge_id if include_bridge else None,
                                bridge_binary=bridge_binary if include_bridge else None)
        metadata_path = root / "cargo-metadata.json"
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        default_events = [(svg_id, str(svg_binary)), (html_id, str(html_binary))]
        if include_bridge:
            default_events.append((local_bridge_id, str(bridge_binary)))
        if duplicate_events:
            default_events.append((html_id, str(svg_binary)))
        event_path = root / "cargo-events.jsonl"
        event_path.write_text("".join(json.dumps({"reason": "compiler-artifact", "package_id": package,
                                                   "executable": executable}) + "\n"
                                         for package, executable in default_events), encoding="utf-8")
        run_id = "11111111-1111-1111-1111-111111111111"
        recorded = {
            "both": [("svg-suite", svg_binary), ("html-suite", html_binary)],
            "svg-only": [("svg-suite", svg_binary)],
            "external": [("svg-suite", svg_binary), ("html-suite", external_binary)],
        }[recorded_mode]
        if include_bridge and recorded_mode == "both":
            recorded.append(("bridge-suite", bridge_binary))
        archive = nextest_archive(root, workspace / "target", run_id, recorded)
        collection = Collection(
            cargo_metadata=binding(metadata_path), cargo_events=binding(event_path),
            nextest_archive=binding(archive), nextest_run_id=run_id,
            target_directory=workspace / "target", profiles=(),
        )
        return collection, workspace, metadata

    def test_binds_both_owner_suites_and_shared_svg_graph(self) -> None:
        collection, workspace, metadata = self.fixture()
        nodes = {row["id"]: row for row in metadata["resolve"]["nodes"]}  # type: ignore[index]
        packages = {row["id"]: row for row in metadata["packages"]}  # type: ignore[index]
        bridge_id = next(key for key, row in packages.items() if row["name"] == OWNER_PACKAGES["bridge"])
        html_id = next(key for key, row in packages.items() if row["name"] == OWNER_PACKAGES["html"])
        svg_id = next(key for key, row in packages.items() if row["name"] == OWNER_PACKAGES["svg"])

        def normal_targets(origin: str) -> set[str]:
            return {edge["pkg"] for edge in nodes[origin]["deps"]
                    if any(kind["kind"] is None and kind["target"] is None
                           for kind in edge["dep_kinds"])}

        self.assertEqual(normal_targets(html_id), {svg_id, bridge_id})
        self.assertEqual(normal_targets(bridge_id), {svg_id})
        bins, counts = _suite_binaries(collection, workspace)
        self.assertEqual(set(bins), {OWNER_PACKAGES["svg"], OWNER_PACKAGES["html"]})
        self.assertEqual(counts, {OWNER_PACKAGES["svg"]: 1, OWNER_PACKAGES["html"]: 1})
        self.assertEqual(len(bins[OWNER_PACKAGES["svg"]]), 1)
        self.assertEqual(len(bins[OWNER_PACKAGES["html"]]), 1)

    def test_binds_three_owner_suites_and_local_bridge_graph(self) -> None:
        collection, workspace, _ = self.fixture(include_bridge=True)
        bins, counts = _suite_binaries(collection, workspace, include_bridge=True)
        self.assertEqual(set(bins), {
            OWNER_PACKAGES["svg"], OWNER_PACKAGES["html"], OWNER_PACKAGES["bridge"],
        })
        self.assertEqual(counts, {
            OWNER_PACKAGES["svg"]: 1, OWNER_PACKAGES["html"]: 1, OWNER_PACKAGES["bridge"]: 1,
        })

    def test_rejects_missing_owner_suite(self) -> None:
        collection, workspace, _ = self.fixture(recorded_mode="svg-only")
        with self.assertRaisesRegex(ValueError, "both owner packages"):
            _suite_binaries(collection, workspace)

    def test_rejects_external_recorded_binary(self) -> None:
        collection, workspace, _ = self.fixture(recorded_mode="external")
        with self.assertRaisesRegex(ValueError, "not built from either owner package"):
            _suite_binaries(collection, workspace)

    def test_rejects_duplicate_owner_artifact(self) -> None:
        collection, workspace, _ = self.fixture(duplicate_events=True)
        with self.assertRaisesRegex(ValueError, "multiple owner compiler artifacts"):
            _suite_binaries(collection, workspace)


if __name__ == "__main__":
    unittest.main()
