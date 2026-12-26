use super::*;

const MATHJAX_RESOURCE_LOADER_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "RuntimeAsset::drawio()",
        "RuntimeAsset::mermaid()",
        "resource-loader:drawio-source",
    ),
    (
        "diagram_runtime/generated/mathjax-runtime.min.js",
        "other.js",
        "resource-loader:mathjax-source",
    ),
    (
        "BundledResource::MathJax => {",
        "BundledResource::Drawio => {",
        "resource-loader:mathjax-role",
    ),
    (
        "return Ok(include_str!(\n                    \"diagram_runtime/generated/mathjax-runtime.min.js\"\n                ));",
        "return Ok(other);",
        "resource-loader:mathjax-source",
    ),
];

#[test]
fn mathjax_loader_rejects_changed_source_and_digest_binding()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    fixture.reject_unique_mutations(RUST_INPUTS[9], SHARED_RESOURCE_LOADER_MUTATIONS)?;
    fixture.reject_unique_mutations(RUST_INPUTS[9], MATHJAX_RESOURCE_LOADER_MUTATIONS)
}
