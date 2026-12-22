"""Apple Silicon command plan for katana-render-plantuml's CI workflow."""

from __future__ import annotations

from plan import Plan


def plantuml_plan() -> Plan:
    """Return every macOS-relevant inspection from ``plantuml.yml``."""
    return Plan(
        (
            ("graphviz", ("dot", "-V")),
            ("plantuml-install", ("just", "plantuml-install")),
            ("format", ("cargo", "fmt", "--all", "--", "--check")),
            (
                "clippy",
                ("cargo", "clippy", "--locked", "--all-targets", "--", "-D", "warnings"),
            ),
            (
                "plantuml-test",
                ("env", "KRR_PLANTUML_REQUIRE_FIXTURES=1", "just", "plantuml-test"),
            ),
            (
                "cli-smoke",
                (
                    "cargo",
                    "run",
                    "--locked",
                    "--bin",
                    "plantuml",
                    "--",
                    "plantuml",
                    "render",
                    "--input",
                    "tests/fixtures/plantuml/representative/01-sequence.puml",
                    "--output",
                    "__SCRATCH__/plantuml-sequence.svg",
                ),
            ),
            ("cli-svg", ("grep", "-q", "<svg", "__SCRATCH__/plantuml-sequence.svg")),
        ),
        (
            ("java", "21."),
            ("rustc", "1.100.1"),
            ("cargo", "1.100.1"),
            ("just", "1.59.0"),
        ),
    )
