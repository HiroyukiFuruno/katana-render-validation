#!/usr/bin/env python3
"""Reproduce the locked release candidates before running the SVG/HTML coverage pair."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tomllib

from native_coverage_dependency_llvm import _bound_file
from native_coverage_dependency_source import HEX40, VERSION, _locked_package
from native_coverage_published_registry import stage_published_dependencies
from native_nextest_dependency_collect import _canonical_directory, _cargo_command, _run
from native_nextest_dependency_pair_gate import _clean_revision

SVG = "katana-svg-engine"
BRIDGE = "katana-diagram-bridge"
VALIDATION = "katana-render-validation"


def _check_validation_pin(repo: Path, revision: str) -> None:
    with (repo / "package.json").open("rb") as source:
        dependencies = json.load(source).get("devDependencies")
    expected = f"github:HiroyukiFuruno/{VALIDATION}#{revision}"
    if not isinstance(dependencies, dict) or dependencies.get(VALIDATION) != expected:
        raise ValueError("owner validation pin differs from the paired coverage workflow")


def _candidate_version(repo: Path, name: str) -> str:
    with (repo / "Cargo.toml").open("rb") as manifest:
        package = tomllib.load(manifest).get("package")
    if not isinstance(package, dict) or package.get("name") != name or package.get("publish") is False:
        raise ValueError(f"{name} checkout must contain the publishable candidate manifest")
    version = package.get("version")
    if not isinstance(version, str) or VERSION.fullmatch(version) is None:
        raise ValueError(f"{name} candidate version is invalid")
    return version


def _package_candidate(
    output: Path, registry: Path, repo: Path, environment: dict[str, str],
    *, lane: str, name: str, version: str, commit: str, digest: str,
) -> Path:
    target = output / f"{lane}-package-target"
    argv = [*_cargo_command(), "package", "--locked", "--offline", "--no-verify",
            "--package", name, "--target-dir", str(target)]
    _run(output, f"package-{lane}", argv, repo, environment)
    crate = target / "package" / f"{name}-{version}.crate"
    _bound_file(f"{crate}={digest}", f"locked {lane} package")
    script = Path(__file__).with_name("native_coverage_candidate_registry.py")
    receipt_dir = output / f"{lane}-candidate"
    _run(output, f"stage-{lane}", [
        sys.executable, "-B", str(script), "--registry", str(registry), "--archive", str(crate),
        "--package", name, "--version", version, "--owner-commit", commit, "--sha256", digest,
        "--output", str(receipt_dir),
    ], repo, environment)
    receipt = json.loads((receipt_dir / "result.json").read_bytes())
    if receipt.get("archiveSha256") != digest or receipt.get("ownerCommit") != commit:
        raise ValueError(f"{lane} registry receipt differs from the locked candidate")
    return crate


def _write_receipt(path: Path, receipt: dict[str, object]) -> None:
    with path.open("x", encoding="utf-8") as file:
        json.dump(receipt, file, sort_keys=True)
        file.write("\n")


def run(
    *, svg: Path, bridge: Path, html: Path, validation_commit: str, output: Path,
) -> dict[str, object]:
    if HEX40.fullmatch(validation_commit) is None:
        raise ValueError("the validation dependency must be pinned to a full commit")
    repos = {lane: _canonical_directory(repo, f"{lane} checkout")
             for lane, repo in (("svg", svg), ("bridge", bridge), ("html", html))}
    if any(repo.is_relative_to(other) for lane, repo in repos.items()
           for other_lane, other in repos.items() if lane != other_lane):
        raise ValueError("release candidates require independent checkouts")
    if (not output.is_absolute() or output.resolve() != output
            or any(output.is_relative_to(repo) for repo in repos.values())):
        raise ValueError("candidate validation output must be canonical and outside the owner checkouts")
    _check_validation_pin(svg, validation_commit)
    _check_validation_pin(html, validation_commit)
    svg_version = _candidate_version(svg, SVG)
    bridge_version = _candidate_version(bridge, BRIDGE)
    svg_lock, bridge_lock, html_lock = (repo / "Cargo.lock" for repo in (svg, bridge, html))
    html_digest, svg_sha = _locked_package(html_lock, SVG, svg_version)
    _, bridge_sha = _locked_package(html_lock, BRIDGE, bridge_version)
    _, bridge_svg_sha = _locked_package(bridge_lock, SVG, svg_version)
    if bridge_svg_sha != svg_sha:
        raise ValueError("bridge and HTML lock different SVG package checksums")

    output.mkdir(mode=0o700)
    environment = dict(os.environ)
    revisions = {lane: _clean_revision(output, f"{lane}-candidate-input", repo, environment)
                 for lane, repo in repos.items()}
    registry = output / "registry"
    snapshot = stage_published_dependencies(registry, (svg_lock, bridge_lock, html_lock),
                                            frozenset({(SVG, svg_version), (BRIDGE, bridge_version)}))
    _write_receipt(output / "published-locked-dependencies.json", snapshot)
    cargo_home = output / "cargo-home"
    cargo_home.mkdir(mode=0o700)
    (cargo_home / "config.toml").write_text(
        '[source.crates-io]\nreplace-with = "krr-release-candidates"\n'
        '[source.krr-release-candidates]\nlocal-registry = ' + json.dumps(str(registry), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    environment.update(CARGO_HOME=str(cargo_home), CARGO_NET_OFFLINE="true")
    svg_crate = _package_candidate(output, registry, svg, environment, lane="svg", name=SVG,
                                   version=svg_version, commit=revisions["svg"], digest=svg_sha)
    bridge_crate = _package_candidate(output, registry, bridge, environment, lane="bridge", name=BRIDGE,
                                      version=bridge_version, commit=revisions["bridge"], digest=bridge_sha)
    pair = output / "pair"
    script = Path(__file__).with_name("native_nextest_dependency_pair_gate.py")
    _run(output, "paired-coverage", [sys.executable, "-B", str(script), "--svg-repo", str(svg),
                                    "--html-repo", str(html), "--bridge-repo", str(bridge),
                                    "--svg-archive", str(svg_crate), "--bridge-archive", str(bridge_crate),
                                    "--shared-workspace", "--include-bridge",
                                    "--output", str(pair)], html, environment)
    paired = json.loads((pair / "result.json").read_bytes())
    bridge_source_sha = paired.get("bridgeSourceSha256")
    if (paired.get("archiveSha256") != svg_sha or paired.get("bridgeArchiveSha256") != bridge_sha
            or paired.get("bridgeCommit") != revisions["bridge"]
            or not isinstance(bridge_source_sha, str) or len(bridge_source_sha) != 64
            or paired.get("lockSha256") != html_digest
            or paired.get("ownerCommit") != revisions["svg"] or paired.get("htmlCommit") != revisions["html"]):
        raise ValueError("paired coverage result differs from the prepared release candidates")
    if _clean_revision(output, "bridge-candidate-after", bridge, environment) != revisions["bridge"]:
        raise ValueError("bridge revision changed during candidate validation")
    receipt = {"schema": "krr-svg-html-candidate-coverage-v3", "validationCommit": validation_commit,
               "ownerCommits": revisions, "bridgeArchiveSha256": bridge_sha, "pair": paired}
    _write_receipt(output / "result.json", receipt)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg-repo", type=Path, required=True)
    parser.add_argument("--bridge-repo", type=Path, required=True)
    parser.add_argument("--html-repo", type=Path, required=True)
    parser.add_argument("--validation-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        receipt = run(svg=args.svg_repo, bridge=args.bridge_repo, html=args.html_repo,
                      validation_commit=args.validation_commit, output=args.output)
        print(json.dumps(receipt, sort_keys=True))
        return 0
    except (OSError, ValueError) as error:
        print(f"candidate coverage failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
