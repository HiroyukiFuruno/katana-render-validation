use super::{Fixture, OPAQUE_INPUTS, RUST_INPUTS, inspect_root, repository_root};

#[path = "materializer_consumer_guard_tests.rs"]
mod consumer_guard_tests;
#[path = "materializer_shared_readback_helper_tests.rs"]
mod helper_tests;
#[path = "materializer_pin_contract_tests.rs"]
mod pin_contract_tests;

const HELPER: &str = "crates/katana-render-runtime/src/markdown/runtime_assets.rs";
const OWNER_CONTEXT_VARIANT_COUNT: usize = 5;
const SHARED: &str = "RuntimeAsset::exists_with_matching_bytes(path, |existing| {\n            Ok(existing == MathJaxRuntimeScripts::runtime_source().as_bytes())\n        })";
const LEGACY: &str = "match std::fs::read(path) {\n            Ok(existing) => Ok(existing == MathJaxRuntimeScripts::runtime_source().as_bytes()),\n            Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(false),\n            Err(error) => Err(runtime_asset_error(error)),\n        }";
const RESERVED_TYPE_DECLARATIONS: &[&str] = &[
    "struct Path;",
    "enum Path { Forged }",
    "struct String;",
    "enum Result<T,E> { Ok(T), Err(E) }",
    "struct FnOnce;",
    "union Path { marker: () }",
    "extern crate forged as std;",
];

pub(super) fn fixture() -> Result<Fixture, Box<dyn std::error::Error>> {
    let paths = RUST_INPUTS
        .iter()
        .chain(OPAQUE_INPUTS)
        .copied()
        .collect::<Vec<_>>();
    Fixture::copy_mathjax_inputs(&paths)
}

pub(super) fn legacy_readback(fixture: &Fixture, renderer: &str) -> std::io::Result<()> {
    fixture.replace(renderer, SHARED, LEGACY)
}

pub(super) fn reject_mutations(
    fixture: &Fixture,
    path: &str,
    cases: &[(&str, &str, &str)],
) -> Result<(), Box<dyn std::error::Error>> {
    for (before, after, issue) in cases {
        fixture.replace(path, before, after)?;
        fixture.reject(issue)?;
        fixture.restore(path)?;
        inspect_root(fixture.root())?;
    }
    Ok(())
}

pub(super) fn reject_owner_context_variants(
    fixture: &Fixture,
    cases: &[(&str, &str, &str, &str)],
) -> Result<(), Box<dyn std::error::Error>> {
    for (path, owner, fake, issue) in cases {
        let before = format!("impl {owner} {{");
        for after in owner_context_variants(owner, fake) {
            reject_mutations(fixture, path, &[(&before, &after, issue)])?;
        }
    }
    Ok(())
}

fn owner_context_variants(owner: &str, fake: &str) -> [String; OWNER_CONTEXT_VARIANT_COUNT] {
    [
        format!("#[cfg(any())] impl {owner} {{"),
        format!("impl self::{owner} {{"),
        format!("impl {owner} {{}}\nimpl {owner} {{"),
        format!("type AssetAlias = {owner};\nimpl AssetAlias {{ {fake} }}\nimpl {owner} {{"),
        format!("impl self::{owner} {{ {fake} }}\n#[cfg(any())] impl {owner} {{"),
    ]
}

#[path = "materializer_body_contract_tests.rs"]
mod materializer_body_contract_tests;
#[path = "materializer_caller_binding_tests.rs"]
mod materializer_caller_binding_tests;
