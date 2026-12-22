"""Apple Silicon command plans matching validation workflows."""

from __future__ import annotations

import re

from plan import Plan


SHA40 = re.compile(r"^[0-9a-f]{40}$")
PYTHON_313 = ("python3", "3.13.")
BUN = ("bun", "1.4.5")
RUST = (("rustc", "1.100.1"), ("cargo", "1.100.1"))


def _commands(stem: str, base: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if not SHA40.fullmatch(base):
        raise ValueError("base must be a lowercase 40-character SHA")
    if stem == "managed-validation-hooks":
        return (
            ("source-quality-tests", ("python3", "-B", "-m", "unittest", "discover",
                                       "-s", "scripts/source-quality", "-p", "file_length_test.py", "-v")),
            ("macos-proof-tests", ("python3", "-B", "-m", "unittest", "discover",
                                    "-s", "scripts/macos_proof", "-p", "*_test.py", "-v")),
            ("changed-source-lengths", ("python3", "-B", "scripts/source-quality/file_length.py",
                                         "--mode", "changed", "--base", base)),
            ("hook-tests", ("python3", "-B", "-m", "unittest", "discover",
                             "-s", "scripts/hooks", "-p", "*_test.py", "-v")),
        )
    if stem == "runtime-unused":
        return (
            ("bun-install", ("bun", "install", "--frozen-lockfile")),
            ("runtime-unused-build", ("bun", "build", "--target", "bun", "--outdir",
                                       "__SCRATCH__/krr-runtime-unused",
                                       "scripts/runtime-bundles/runtime-unused-biome.ts",
                                       "scripts/runtime-bundles/runtime-unused-context.ts",
                                       "scripts/runtime-bundles/runtime-unused-import-scan.ts",
                                       "scripts/runtime-bundles/runtime-unused-origin.ts",
                                       "scripts/runtime-bundles/runtime-unused-source-map.ts",
                                       "scripts/runtime-bundles/runtime-source-provenance.ts",
                                       "scripts/runtime-bundles/runtime-fragment-transform.ts")),
            ("runtime-unused-tests", ("bun", "test",
                                       "./scripts/runtime-bundles/runtime-unused-biome_test.ts",
                                       "./scripts/runtime-bundles/runtime-unused-context_test.ts")),
        )
    if stem == "cargo-capacity-guard":
        return (
            ("capacity-guard-tests", ("python3", "-B", "-m", "unittest", "discover",
                                       "-s", "scripts/build", "-p", "cargo_capacity_guard*_test.py", "-v")),
        )
    if stem == "native-coverage":
        return (
            ("coverage-contract-tests", ("python3", "-B", "-m", "unittest", "discover",
                                          "-s", "scripts/release", "-p", "*coverage*_test.py", "-v")),
            ("coverage-profile-tests", ("python3", "-B", "-m", "unittest", "discover",
                                         "-s", "scripts/release", "-p", "runtime_script_profiles_test.py", "-v")),
            ("nextest-retry-tests", ("python3", "-B", "-m", "unittest", "discover",
                                      "-s", "scripts/release", "-p", "native_nextest_retry*_test.py", "-v")),
            ("font-context", ("python3", "-B", "scripts/release/native_coverage_result_cli.py",
                               "--repo", ".", "font-context")),
        )
    if stem == "rust-facts":
        return (
            ("rust-facts-format", ("cargo", "fmt", "--manifest-path", "rust-facts/Cargo.toml",
                                    "--all", "--", "--check")),
            ("rust-facts-clippy", ("cargo", "clippy", "--manifest-path", "rust-facts/Cargo.toml",
                                    "--locked", "--all-targets", "--all-features", "--", "-D", "warnings")),
            ("rust-facts-tests", ("cargo", "test", "--manifest-path", "rust-facts/Cargo.toml",
                                   "--locked", "--all-targets", "--all-features")),
            ("bun-install", ("bun", "install", "--frozen-lockfile")),
            ("rust-facts-host-tests", ("bun", "test", "--path-ignore-patterns", "tmp/**",
                                        "./scripts/native-build/rust-facts-host-cargo-target_test.ts")),
        )
    if stem == "local-macos-evidence":
        return (
            ("frozen-macos-evidence-fixtures", ("python3", "-B",
                                                 "scripts/release/run_local_macos_evidence_fixtures.py")),
        )
    raise ValueError(f"unknown validation workflow: {stem}")


def validation_plan(stem: str, base: str) -> Plan:
    """Return explicit argv and tool versions for one supported workflow."""
    commands = _commands(stem, base)
    tools_by_workflow = {
        "managed-validation-hooks": (("python3", "3.15.3"),),
        "runtime-unused": (BUN,),
        "cargo-capacity-guard": (*RUST, PYTHON_313, ("cargo-sweep", "0.8.0")),
        "native-coverage": (*RUST, PYTHON_313, BUN, ("cargo-nextest", "0.9.148"), ("cargo-llvm-cov", "0.9.4")),
        "rust-facts": (*RUST, BUN, ("just", "1.59.0")),
        "local-macos-evidence": (PYTHON_313, BUN),
    }
    tools = tools_by_workflow[stem]
    return Plan(commands, tools)
