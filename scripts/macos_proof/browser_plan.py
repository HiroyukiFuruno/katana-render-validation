"""Apple Silicon command plan for Mermaid's official browser workflow."""

from __future__ import annotations

import re

from plan import Plan


SHA40 = re.compile(r"^[0-9a-f]{40}$")


def _bun_tests(*paths: str) -> tuple[str, ...]:
    return ("bun", "test", "--path-ignore-patterns", "tmp/**", *paths)


def browser_plan(base: str) -> Plan:
    """Return every command in Mermaid's macOS official browser workflow."""
    if not SHA40.fullmatch(base):
        raise ValueError("base must be a lowercase 40-character SHA")
    return Plan(
        (
            ("bun-install", ("bun", "install", "--frozen-lockfile")),
            ("source-lines-test", ("just", "source-lines-test")),
            ("source-lines", ("just", "source-lines", base)),
            (
                "chromium-install",
                ("bun", "run", "--bun", "node_modules/playwright/cli.js", "install", "chromium"),
            ),
            (
                "raster-process-evidence-tests",
                ("python3", "-B", "-m", "unittest", "scripts/mermaid/produce_raster_process_evidence_test.py"),
            ),
            (
                "raster-session-contract-tests",
                ("python3", "-B", "-m", "unittest", "scripts/mermaid/mermaid_just_raster_session_contract_test.py"),
            ),
            (
                "native-build-producer-tests",
                ("python3", "-B", "-m", "unittest", "discover", "-s", "scripts/mermaid",
                 "-p", "native_cli_build_producer_test.py", "--failfast"),
            ),
            (
                "managed-native-build-tests",
                _bun_tests(
                    "./scripts/mermaid/native_cli_managed_build_test.ts",
                    "./scripts/mermaid/native_cli_managed_build_reader_test.ts",
                    "./scripts/mermaid/native_cli_managed_frozen_build_test.ts",
                ),
            ),
            (
                "official-renderer-tests",
                _bun_tests(
                    "./scripts/mermaid/official_renderer_i18n_test.ts",
                    "./scripts/mermaid/official_renderer_provenance_test.ts",
                    "./scripts/mermaid/official_raw_metrics_diagnostic_test.ts",
                    "./scripts/mermaid/dom_css_font_variables_raw_producer_test.ts",
                    "./scripts/mermaid/dom_plain_text_mermaid_runtime_test.ts",
                ),
            ),
            (
                "reference-fixture-tests",
                _bun_tests(
                    "./scripts/mermaid/official_reference_mode_test.ts",
                    "./scripts/mermaid/class_reference_gate_test.ts",
                    "./scripts/mermaid/class_reference_integrity_test.ts",
                    "./scripts/mermaid/diagram_update_fixtures_test.ts",
                    "./scripts/mermaid/diagram_update_markdown_assets_test.ts",
                    "./scripts/mermaid/diagram_update_markdown_reference_test.ts",
                ),
            ),
            (
                "score-svg-input-tests",
                _bun_tests(
                    "./scripts/mermaid/rasterize_svg_fonts_test.ts",
                    "./scripts/mermaid/rasterize_svg_input_test.ts",
                    "./scripts/mermaid/raster_producer_observation_test.ts",
                    "./scripts/mermaid/raster_comparison_binding_test.ts",
                    "./scripts/mermaid/raster_comparison_roles_test.ts",
                    "./scripts/mermaid/historical_raster_comparison_test.ts",
                    "./scripts/mermaid/historical-official-admission_test.ts",
                    "./scripts/mermaid/historical-official-preflight_test.ts",
                    "./scripts/mermaid/historical-official-preflight-files_test.ts",
                    "./scripts/mermaid/reference_pair_repository_historical_test.ts",
                    "./scripts/mermaid/managed-full-historical-argv_test.ts",
                    "./scripts/mermaid/raster_historical_session_test.ts",
                    "./scripts/mermaid/raster_comparison_inventory_test.ts",
                    "./scripts/mermaid/raster_production_binding_test.ts",
                    "./scripts/mermaid/strict_svg_external_images_test.ts",
                    "./scripts/mermaid/svg_normalizer_general_contract_test.ts",
                    "./scripts/mermaid/svg_sequence_activation_fixes_test.ts",
                    "./scripts/mermaid/reference_score_policy_test.ts",
                    "./scripts/mermaid/reference_svg_geometry_test.ts",
                    "./scripts/mermaid/native_frame_build_proof_test.ts",
                    "./scripts/mermaid/native_frame_capture_context_test.ts",
                    "./scripts/mermaid/native_frame_evidence_test.ts",
                    "./scripts/mermaid/native_product_score_test.ts",
                    "./scripts/mermaid/native-render-batch_test.ts",
                    "./scripts/mermaid/native_render_provenance_options_test.ts",
                    "./scripts/mermaid/native_render_provenance_test.ts",
                    "./scripts/mermaid/reference_pair_repository_test.ts",
                    "./scripts/mermaid/reference_pair_strict_provenance_test.ts",
                    "./scripts/mermaid/historical-official-reuse_test.ts",
                    "./scripts/mermaid/historical-official-plan_test.ts",
                    "./scripts/mermaid/layered-official-routing_test.ts",
                    "./scripts/mermaid/official-reference-fixture-stage_test.ts",
                    "./scripts/mermaid/official-reference-layer-view_test.ts",
                    "./scripts/mermaid/mermaid_pair_manifest_test.ts",
                    "./scripts/mermaid/split_markdown_fixtures_test.ts",
                    "./scripts/mermaid/reference_score_connection_test.ts",
                    "./scripts/mermaid/normalize-parallel_test.ts",
                    "./scripts/mermaid/normalize-comparison_test.ts",
                    "./scripts/mermaid/normalize-signal_test.ts",
                    "./scripts/mermaid/rasterize-svg-browser-lifecycle_test.ts",
                    "./scripts/mermaid/rasterize-svg-diagnostic_test.ts",
                    "./scripts/mermaid/svg-marker-browser-capture_test.ts",
                    "./scripts/mermaid/managed_full_compare_test.ts",
                    "./scripts/mermaid/score-diagnostics_test.ts",
                    "./scripts/mermaid/native_classic_capture_test.ts",
                ),
            ),
            ("browser-contract", ("just", "macos-browser-contract-test")),
            ("browser-geometry", ("just", "mermaid-browser-geometry-test")),
        ),
        (
            ("bun", "1.4.5"),
            ("just", "1."),
            ("python3", "3.15.3"),
            ("magick", "7."),
            ("node", "v26."),
        ),
    )
