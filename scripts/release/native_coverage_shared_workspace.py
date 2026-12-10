"""Prepare and verify a two-owner Cargo workspace for shared coverage checks."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tomllib
from typing import Any


class SharedWorkspaceError(ValueError):
    """Raised when an owner checkout or generated workspace is not admissible."""


_OWNER_NAMES = ("svg", "html")
_EXPECTED_PACKAGES = {"svg": "katana-svg-engine", "html": "katana-render-html", "bridge": "katana-diagram-bridge"}
_ALLOWED_UNTRACKED_ROOTS = (".moon", "node_modules")
_PROFILE_PACKAGE_SETTINGS = ("harfrust", "read-fonts", "font-types")


def _canonical_directory(path: Path, label: str) -> Path:
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir():
        raise SharedWorkspaceError(f"{label} must be a canonical directory")
    return path


def _canonical_new_output(path: Path) -> Path:
    if not path.is_absolute() or path.exists():
        raise SharedWorkspaceError("output must be an absolute path that does not exist")
    parent = path.parent
    if parent.resolve(strict=True) != parent or not parent.is_dir():
        raise SharedWorkspaceError("output parent must be a canonical directory")
    return path


def _safe_relative(raw: str) -> PurePosixPath:
    relative = PurePosixPath(raw)
    if (not raw or relative.is_absolute() or ".." in relative.parts or "\\" in raw
            or relative == PurePosixPath(".")):
        raise SharedWorkspaceError("git contains an unsafe tracked path")
    return relative


def _run_git(root: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], check=False, capture_output=True)
    except OSError as error:
        raise SharedWorkspaceError("git is unavailable") from error
    if result.returncode != 0:
        raise SharedWorkspaceError("git checkout cannot be inspected")
    return result.stdout


def _assert_clean(root: Path) -> None:
    raw = _run_git(root, "status", "--porcelain=v1", "--untracked-files=all", "-z")
    for record in raw.split(b"\0"):
        if not record:
            continue
        status = record[:2].decode("ascii", errors="strict")
        if status == "??":
            path = record[3:].decode("utf-8", errors="strict")
            if path.split("/", 1)[0] in _ALLOWED_UNTRACKED_ROOTS:
                continue
        raise SharedWorkspaceError("owner checkout is not clean")


def _snapshot(root: Path) -> dict[str, tuple[int, bytes]]:
    _assert_clean(root)
    raw = _run_git(root, "ls-files", "--stage", "-z")
    records: dict[str, tuple[int, bytes]] = {}
    for item in raw.split(b"\0"):
        if not item:
            continue
        try:
            metadata, encoded_path = item.split(b"\t", 1)
            mode_text = metadata.split(b" ", 1)[0].decode("ascii")
            mode = int(mode_text, 8)
            relative_text = encoded_path.decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise SharedWorkspaceError("git tracked entry is malformed") from error
        if mode not in (0o100644, 0o100755):
            raise SharedWorkspaceError("tracked gitlinks and symlinks are not supported")
        relative = _safe_relative(relative_text)
        if relative_text in records:
            raise SharedWorkspaceError("git tracked path is duplicated")
        physical = root.joinpath(*relative.parts)
        try:
            resolved = physical.resolve(strict=True)
            metadata = physical.lstat()
            if resolved != physical or not stat.S_ISREG(metadata.st_mode):
                raise SharedWorkspaceError("tracked worktree entry is not a regular file")
            data = physical.read_bytes()
        except OSError as error:
            raise SharedWorkspaceError("tracked worktree entry is unavailable") from error
        records[relative_text] = (mode, data)
    _assert_clean(root)
    return records


def _toml(path: Path, data: bytes) -> dict[str, Any]:
    try:
        value = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SharedWorkspaceError(f"{path} is not valid TOML") from error
    if not isinstance(value, dict):
        raise SharedWorkspaceError(f"{path} TOML root is invalid")
    return value


def _profile_document(manifests: dict[str, tuple[Path, bytes]]) -> bytes:
    parsed = {name: _toml(path, data) for name, (path, data) in manifests.items()}
    for owner, document in parsed.items():
        package = document.get("package")
        if not isinstance(package, dict) or package.get("name") != _EXPECTED_PACKAGES[owner]:
            raise SharedWorkspaceError("owner package identity differs")
        workspace = document.get("workspace")
        if workspace != {"resolver": "2"}:
            raise SharedWorkspaceError("owner workspace stanza differs")

    profiles = {owner: document.get("profile") for owner, document in parsed.items()}
    if any(not isinstance(value, dict) for value in profiles.values()):
        raise SharedWorkspaceError("owner profile stanza is missing")
    svg_profile = profiles["svg"]
    html_profile = profiles["html"]
    assert isinstance(svg_profile, dict) and isinstance(html_profile, dict)
    if set(svg_profile) != {"dev", "krr-coverage"} or set(html_profile) != {"dev", "krr-coverage"}:
        raise SharedWorkspaceError("owner has an unexpected profile")

    svg_dev = dict(svg_profile["dev"])
    html_dev = dict(html_profile["dev"])
    svg_packages = svg_dev.pop("package", None)
    html_packages = html_dev.pop("package", None)
    if not isinstance(svg_packages, dict) or not isinstance(html_packages, dict):
        raise SharedWorkspaceError("owner dev package profile is missing")
    if svg_packages != html_packages or set(svg_packages) != set(_PROFILE_PACKAGE_SETTINGS):
        raise SharedWorkspaceError("owner dev package profiles differ")
    if svg_dev != {} or html_dev != {"debug": 1}:
        raise SharedWorkspaceError("owner dev profiles differ beyond the allowed debug setting")
    if svg_profile["krr-coverage"] != html_profile["krr-coverage"]:
        raise SharedWorkspaceError("owner coverage profiles differ")
    bridge_profile = profiles.get("bridge")
    if bridge_profile is not None:
        if not isinstance(bridge_profile, dict) or set(bridge_profile) != {"dev", "krr-coverage"}:
            raise SharedWorkspaceError("bridge has an unexpected profile")
        bridge_dev = dict(bridge_profile["dev"])
        bridge_packages = bridge_dev.pop("package", None)
        if bridge_dev != {} or bridge_packages != svg_packages:
            raise SharedWorkspaceError("bridge dev profile differs from the owner profile")
        if bridge_profile["krr-coverage"] != svg_profile["krr-coverage"]:
            raise SharedWorkspaceError("bridge coverage profile differs")
    coverage = svg_profile["krr-coverage"]
    if not isinstance(coverage, dict) or coverage != {"inherits": "dev", "debug": 0, "incremental": False}:
        raise SharedWorkspaceError("coverage profile is not the admitted profile")

    def value(value: object) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, str):
            return json.dumps(value, ensure_ascii=True)
        raise SharedWorkspaceError("profile value is not a deterministic scalar")

    members = ["svg", "html"] + (["bridge"] if "bridge" in manifests else [])
    lines = ["[workspace]", f"members = [{', '.join(json.dumps(member) for member in members)}]", 'resolver = "2"', "", "[profile.dev]"]
    lines.append("debug = 1")
    for package_name in _PROFILE_PACKAGE_SETTINGS:
        settings = svg_packages.get(package_name)
        if not isinstance(settings, dict):
            raise SharedWorkspaceError("owner package profile setting is missing")
        lines.extend(["", f"[profile.dev.package.{package_name}]"])
        for key in sorted(settings):
            lines.append(f"{key} = {value(settings[key])}")
    lines.extend(["", "[profile.krr-coverage]"])
    for key in ("inherits", "debug", "incremental"):
        lines.append(f"{key} = {value(coverage[key])}")
    lines.extend(["", "[patch.crates-io]", 'katana-svg-engine = { path = "svg" }', ""])
    return ("\n".join(lines)).encode("utf-8")


def _strip_workspace_and_profiles(raw: bytes) -> bytes:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SharedWorkspaceError("Cargo.toml is not UTF-8") from error
    lines = text.splitlines(keepends=True)
    output: list[str] = []
    skip = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[[") and stripped.endswith("]]"):
            skip = False
        elif stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            skip = section == "workspace" or section == "profile" or section.startswith("profile.")
        if not skip:
            output.append(line)
    stripped_raw = "".join(output).encode("utf-8")
    manifest = Path("Cargo.toml")
    expected = _toml(manifest, raw)
    expected.pop("workspace", None)
    expected.pop("profile", None)
    if _toml(manifest, stripped_raw) != expected:
        raise SharedWorkspaceError("validation workspace changed owner manifest settings")
    return stripped_raw


def _copy_snapshot(snapshot: dict[str, tuple[int, bytes]], destination: Path) -> None:
    for relative_text, (mode, data) in snapshot.items():
        relative = _safe_relative(relative_text)
        target = destination.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as file:
            file.write(data)
        target.chmod(stat.S_IMODE(mode))


def _member_files(root: Path) -> dict[str, tuple[int, bytes]]:
    files: dict[str, tuple[int, bytes]] = {}
    for current, directories, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in directories:
            if (current_path / name).is_symlink():
                raise SharedWorkspaceError("generated workspace contains a symlink directory")
        for name in names:
            path = current_path / name
            if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
                raise SharedWorkspaceError("generated workspace contains a non-regular file")
            relative = path.relative_to(root).as_posix()
            files[relative] = (stat.S_IMODE(path.stat().st_mode), path.read_bytes())
    return files


def _verify_member(snapshot: dict[str, tuple[int, bytes]], source_manifest: bytes, destination: Path) -> None:
    expected = dict(snapshot)
    expected["Cargo.toml"] = (0o100644, _strip_workspace_and_profiles(source_manifest))
    actual = _member_files(destination)
    if set(actual) != set(expected):
        raise SharedWorkspaceError("generated workspace file inventory differs from owner")
    for relative, (mode, data) in expected.items():
        actual_mode, actual_data = actual[relative]
        if actual_mode != stat.S_IMODE(mode) or actual_data != data:
            raise SharedWorkspaceError(f"generated workspace bytes differ: {relative}")


def prepare_shared_workspace(output: Path, svg: Path, html: Path, *, bridge: Path | None = None) -> tuple[Path, ...]:
    """Copy two clean owner checkouts into a deterministic validation workspace."""
    output = _canonical_new_output(output)
    roots = {"svg": _canonical_directory(svg, "svg"), "html": _canonical_directory(html, "html")}
    if bridge is not None:
        roots["bridge"] = _canonical_directory(bridge, "bridge")
    snapshots = {name: _snapshot(root) for name, root in roots.items()}
    manifests = {name: (roots[name] / "Cargo.toml", snapshots[name]["Cargo.toml"][1]) for name in roots}
    root_manifest = _profile_document(manifests)
    output.mkdir(mode=0o700)
    try:
        for name in roots:
            destination = output / name
            destination.mkdir()
            _copy_snapshot(snapshots[name], destination)
            manifest = destination / "Cargo.toml"
            manifest.write_bytes(_strip_workspace_and_profiles(manifests[name][1]))
            manifest.chmod(0o644)
        (output / "Cargo.toml").write_bytes(root_manifest)
        (output / "Cargo.toml").chmod(0o644)
    except (OSError, SharedWorkspaceError):
        shutil.rmtree(output, ignore_errors=True)
        raise
    result = (output / "svg", output / "html")
    return result + ((output / "bridge",) if bridge is not None else ())


def verify_shared_workspace(output: Path, svg: Path, html: Path, *, bridge: Path | None = None) -> None:
    """Fail closed if a prepared workspace no longer matches its owner checkouts."""
    output = _canonical_directory(output, "output")
    roots = {"svg": _canonical_directory(svg, "svg"), "html": _canonical_directory(html, "html")}
    if bridge is not None:
        roots["bridge"] = _canonical_directory(bridge, "bridge")
    snapshots = {name: _snapshot(root) for name, root in roots.items()}
    manifests = {name: (roots[name] / "Cargo.toml", snapshots[name]["Cargo.toml"][1]) for name in roots}
    expected_root = _profile_document(manifests)
    root_manifest = output / "Cargo.toml"
    if root_manifest.resolve(strict=True) != root_manifest or root_manifest.read_bytes() != expected_root:
        raise SharedWorkspaceError("generated root Cargo.toml differs")
    for name in roots:
        member = output / name
        if member.resolve(strict=True) != member or not member.is_dir():
            raise SharedWorkspaceError("generated owner directory is missing")
        _verify_member(snapshots[name], manifests[name][1], member)


__all__ = ["SharedWorkspaceError", "prepare_shared_workspace", "verify_shared_workspace"]
