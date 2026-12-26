use super::native_width_hash;
use super::test_support::Fixture;

#[path = "native_width_hash_contract_tests.rs"]
mod contract_tests;
#[path = "native_width_hash_input_shape_tests.rs"]
mod input_shape_tests;
use input_shape_tests::INPUT_SHAPE_MUTATIONS;

const SVG_ID_SIGNATURE: &str = "fn svg_id(source: &str, preset: &DiagramColorPreset) -> String";
const CACHE_SIGNATURE: &str = "fn cache_file_path_with_zenuml_key(\n        source: &str,\n        mermaid_js: &Path,\n        preset: &DiagramColorPreset,\n        mode: DiagramRuntimeMode,\n        zenuml_plugin_key: (&str, &str),\n    ) -> PathBuf";
const SVG_SIGNATURE_MUTATIONS: &[(&str, &str)] = &[
    ("preset: &DiagramColorPreset", "preset: &Theme"),
    ("source: &str", "source: &mut str"),
    ("source: &str", "content: &str"),
    (
        "source: &str, preset: &DiagramColorPreset",
        "&self, preset: &DiagramColorPreset",
    ),
    (
        "preset: &DiagramColorPreset) -> String",
        "preset: &DiagramColorPreset, unused: bool) -> String",
    ),
    (") -> String", ") -> PathBuf"),
    (") -> String", ")"),
];
const CACHE_SIGNATURE_MUTATIONS: &[(&str, &str)] = &[
    ("source: &str", "content: &str"),
    ("source: &str", "source: &mut str"),
    ("mermaid_js: &Path", "mermaid_js: &str"),
    ("mermaid_js: &Path", "mermaid_js: Path"),
    ("mermaid_js: &Path", "mermaid_js: &std::path::Path"),
    ("mermaid_js: &Path", "mermaid_js: &&Path"),
    ("preset: &DiagramColorPreset", "preset: &Theme"),
    ("mode: DiagramRuntimeMode", "mode: bool"),
    (
        "mode: DiagramRuntimeMode",
        "runtime_mode: DiagramRuntimeMode",
    ),
    (
        "zenuml_plugin_key: (&str, &str)",
        "plugin_key: (&str, &str)",
    ),
    ("zenuml_plugin_key: (&str, &str)", "zenuml_plugin_key: &str"),
    (
        "zenuml_plugin_key: (&str, &str)",
        "zenuml_plugin_key: (&String, &str)",
    ),
    (
        "zenuml_plugin_key: (&str, &str)",
        "zenuml_plugin_key: (&str, &str, &str)",
    ),
    (
        "zenuml_plugin_key: (&str, &str),\n    ) -> PathBuf",
        "zenuml_plugin_key: (&str, &str),\n        unused: bool,\n    ) -> PathBuf",
    ),
    (") -> PathBuf", ") -> String"),
    (") -> PathBuf", ")"),
];

#[path = "native_width_hash_route_tests.rs"]
mod route_tests;
fn reject_shadowed_source_binding(
    fixture: &Fixture,
    svg: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    fixture.replace(
        svg,
        "super::hash_mermaid_source_and_preset(&mut hasher, source, preset)",
        "super::hash_mermaid_source_and_preset(&mut hasher, { let source = \"shadow\"; source }, preset)",
    )?;
    fixture.reject("svg-id-hash-route:shared-fields")?;
    fixture.restore(svg)?;
    Ok(())
}

fn reject_render_cache_changes(fixture: &Fixture) -> Result<(), Box<dyn std::error::Error>> {
    let cache = native_width_hash::HASH_INPUTS[2];
    fixture.replace(
        cache,
        "MERMAID_RENDER_CACHE_SCHEMA.hash(&mut hasher);\n        MERMAID_RUNTIME_BUNDLE_CHECKSUMS.hash(&mut hasher);",
        "MERMAID_RUNTIME_BUNDLE_CHECKSUMS.hash(&mut hasher);\n        MERMAID_RENDER_CACHE_SCHEMA.hash(&mut hasher);",
    )?;
    fixture.reject("render-cache-hash-route:prefix")?;
    fixture.restore(cache)?;
    fixture.replace(cache, "katana_mermaid_cache", "forged_mermaid_cache")?;
    fixture.reject("render-cache-hash-route:path")?;
    fixture.restore(cache)?;
    fixture.replace(
        cache,
        "preset.dark_mode.hash(&mut hasher);",
        "// missing dark mode hash",
    )?;
    fixture.reject("render-cache-hash-route:statement-count")?;
    fixture.restore(cache)?;
    fixture.replace(
        cache,
        "hasher.finish(),\n                mode.mermaid_cache_extension()",
        "hasher.finish(),\n                mode.forged_cache_extension()",
    )?;
    fixture.reject("render-cache-hash-route:filename")?;
    Ok(())
}
