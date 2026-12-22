"""Mac-specific CI steps for the two Rust facts consumers."""

from __future__ import annotations

from plan import Plan


_TOOLCHAIN = (("rustc", "1.100.1"), ("cargo", "1.100.1"), ("bun", "1.4.5"), ("just", "1."))
_INSTALL = ("bun-install", ("bun", "install", "--frozen-lockfile"))
_UNIT = ("python3", "-B", "-m", "unittest", "discover", "-s")


def facts_plan(repo: str) -> Plan:
    if repo == "katana-render-mathjax":
        return Plan((
            _INSTALL,
            ("import-pin", ("just", "mathjax-import-pin-preflight")),
            ("host-prebuild", ("just", "rust-facts-host-prebuild")),
            ("audit-tests", ("just", "mathjax-owned-evidence-check")),
        ), _TOOLCHAIN)
    if repo == "katana-render-mermaid":
        return Plan((
            _INSTALL,
            ("native-tests", ("bun", "test", "--path-ignore-patterns", "tmp/**",
                              "./scripts/mermaid/native-source-manifest_test.ts",
                              "./scripts/mermaid/native-cli-process_test.ts")),
            ("recipe-tests", (*_UNIT, "scripts/mermaid", "-p", "native_cli_build_bindings_test.py")),
            ("path-tests", (*_UNIT, "scripts/build", "-p", "cargo_capacity_guard_native_cli_observation_test.py")),
            ("owner-tests", ("just", "rust-facts-owner-check")),
        ), (*_TOOLCHAIN, ("python3", "3.15.3")))
    raise ValueError("unknown Rust facts consumer")
