#[path = "ast_lookup.rs"]
mod ast_lookup;
#[path = "bundle.rs"]
mod bundle;
#[path = "call_binding.rs"]
mod call_binding;
#[path = "canonical_path.rs"]
mod canonical_path;
#[path = "consumer.rs"]
mod consumer;
#[path = "default_materialize.rs"]
mod default_materialize;
#[path = "default_route.rs"]
mod default_route;
#[path = "macho_noso.rs"]
mod macho_noso;
#[path = "macho_noso_binary.rs"]
mod macho_noso_binary;
#[path = "macho_noso_parser_pin.rs"]
mod macho_noso_parser_pin;
#[path = "materializer.rs"]
mod materializer;
#[path = "materializer_body.rs"]
mod materializer_body;
#[path = "materializer_readback.rs"]
mod materializer_readback;
#[path = "mermaid_classic_scripts.rs"]
mod mermaid_classic_scripts;
#[path = "native_width_hash.rs"]
mod native_width_hash;
#[path = "profile.rs"]
pub mod profile;
#[path = "renderer_trait.rs"]
mod renderer_trait;
#[path = "runtime_dispatch.rs"]
mod runtime_dispatch;
#[path = "source.rs"]
mod source;
#[path = "syntax.rs"]
mod syntax;
#[cfg(test)]
#[path = "syntax_tests.rs"]
mod syntax_tests;
#[path = "v8_compile.rs"]
mod v8_compile;
#[path = "v8_route.rs"]
mod v8_route;

use serde_json::json;
use source::{
    MATHJAX_SPLIT_EXECUTION_INPUT, MATHJAX_SPLIT_WRAPPER_INPUT, OPAQUE_INPUTS, RUST_INPUTS,
};
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::env;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone)]
pub struct BuildInputs {
    pub cargo_lock: String,
    pub workspace_manifest: String,
    pub linter_manifest: String,
}

impl BuildInputs {
    #[cfg(test)]
    fn from_baseline(root: &Path) -> Result<Self, String> {
        let root = root
            .canonicalize()
            .map_err(|error| format!("baseline-root:{error}"))?;
        let read = |relative: &str| {
            let path = root.join(relative);
            if path
                .canonicalize()
                .map_err(|error| format!("baseline-input:{error}"))?
                != path
            {
                return Err(format!("baseline-input-not-canonical:{relative}"));
            }
            fs::read_to_string(path)
                .map_err(|error| format!("baseline-input-read:{relative}:{error}"))
        };
        Ok(Self {
            cargo_lock: read("Cargo.lock")?,
            workspace_manifest: read("Cargo.toml")?,
            linter_manifest: read("crates/kdr-linter/Cargo.toml")?,
        })
    }
}

thread_local! {
    static CLI_BUILD_INPUTS: RefCell<Option<BuildInputs>> = const { RefCell::new(None) };
}

fn inspect_root_with_build_inputs(
    root: &Path,
    build_inputs: &BuildInputs,
) -> Result<serde_json::Value, String> {
    let root = canonical_root(root)?;
    let sources = read_sources(&root)?;
    let parser_version = source::parser_pin(
        &root,
        &build_inputs.cargo_lock,
        &build_inputs.workspace_manifest,
        &build_inputs.linter_manifest,
    )?;
    let facts = inspect_facts(&sources)?;
    let hashes = input_hashes(&root, &sources)?;
    Ok(static_report(parser_version, facts, hashes))
}

impl BuildInputs {
    pub fn inspect_root_with_profile(
        root: &Path,
        owner_profile: profile::RustFactsOwnerProfile,
        build_inputs: BuildInputs,
    ) -> Result<serde_json::Value, String> {
        profile::RustFactsOwnerProfile::install(owner_profile)?;
        inspect_root_with_build_inputs(root, &build_inputs)
    }

    fn current() -> Result<BuildInputs, String> {
        if let Some(inputs) = CLI_BUILD_INPUTS.with(|inputs| inputs.borrow().clone()) {
            return Ok(inputs);
        }
        #[cfg(test)]
        if let Some(baseline) = env::var_os("KATANA_RUST_FACTS_BASELINE") {
            return BuildInputs::from_baseline(Path::new(&baseline));
        }
        Err("compiled Rust facts build inputs are required".into())
    }
}

fn inspect_root(root: &Path) -> Result<serde_json::Value, String> {
    inspect_root_with_build_inputs(root, &BuildInputs::current()?)
}

fn canonical_root(root: &Path) -> Result<PathBuf, String> {
    root.canonicalize()
        .map_err(|error| format!("invalid-root:{error}"))
}

fn read_sources(root: &Path) -> Result<BTreeMap<&'static str, source::Source>, String> {
    let mut sources = BTreeMap::new();
    for path in RUST_INPUTS {
        sources.insert(*path, source::source(root, path)?);
    }
    let profile = profile::RustFactsOwnerProfile::active()?;
    if profile.source_layout == profile::SourceLayout::Split
        && profile.package_name == "katana-mathjax-rust-facts"
    {
        for path in [MATHJAX_SPLIT_EXECUTION_INPUT, MATHJAX_SPLIT_WRAPPER_INPUT] {
            sources.insert(path, source::source(root, path)?);
        }
    }
    Ok(sources)
}

#[path = "lib_fact_report.rs"]
mod fact_report;
use fact_report::{input_hashes, inspect_facts, static_report};
#[path = "cli.rs"]
mod cli;
pub use cli::RustFactsCli;
#[cfg(test)]
#[path = "macho_noso_test_support.rs"]
mod macho_noso_test_support;
#[cfg(test)]
#[path = "macho_noso_tests.rs"]
mod macho_noso_tests;
#[cfg(test)]
#[path = "ast_linter_tests.rs"]
mod mathjax_facts_ast_linter_tests;
#[cfg(test)]
#[path = "mermaid_classic_scripts_tests.rs"]
mod mermaid_classic_scripts_ast_linter_tests;
#[cfg(test)]
#[path = "native_width_hash_tests.rs"]
mod native_width_hash_ast_linter_tests;
#[cfg(test)]
#[path = "opaque_hash_tests.rs"]
mod opaque_hash_tests;
#[cfg(test)]
#[path = "test_support.rs"]
mod test_support;
#[cfg(test)]
#[path = "test_support_verdict_tests.rs"]
mod test_support_verdict_tests;
