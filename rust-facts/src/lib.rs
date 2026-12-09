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

pub fn inspect_root_with_profile(
    root: &Path,
    owner_profile: profile::RustFactsOwnerProfile,
    build_inputs: BuildInputs,
) -> Result<serde_json::Value, String> {
    profile::install(owner_profile)?;
    inspect_root_with_build_inputs(root, &build_inputs)
}

pub(crate) fn build_inputs() -> Result<BuildInputs, String> {
    if let Some(inputs) = CLI_BUILD_INPUTS.with(|inputs| inputs.borrow().clone()) {
        return Ok(inputs);
    }
    #[cfg(test)]
    if let Some(baseline) = env::var_os("KATANA_RUST_FACTS_BASELINE") {
        return BuildInputs::from_baseline(Path::new(&baseline));
    }
    Err("compiled Rust facts build inputs are required".into())
}

fn inspect_root(root: &Path) -> Result<serde_json::Value, String> {
    inspect_root_with_build_inputs(root, &build_inputs()?)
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
    let profile = profile::active()?;
    if profile.source_layout == profile::SourceLayout::Split
        && profile.package_name == "katana-mathjax-rust-facts"
    {
        for path in [MATHJAX_SPLIT_EXECUTION_INPUT, MATHJAX_SPLIT_WRAPPER_INPUT] {
            sources.insert(path, source::source(root, path)?);
        }
    }
    Ok(sources)
}

fn inspect_facts(
    sources: &BTreeMap<&'static str, source::Source>,
) -> Result<Vec<serde_json::Value>, String> {
    let mut facts = Vec::new();
    bundle::inspect_scripts(&sources[RUST_INPUTS[2]], &mut facts)?;
    consumer::inspect_callers(sources, &mut facts)?;
    let profile = profile::active()?;
    if profile.source_layout == profile::SourceLayout::Split
        && profile.package_name == "katana-mathjax-rust-facts"
    {
        call_binding::ResourceLoaderGuard::require_split_wrapper(
            &sources[MATHJAX_SPLIT_WRAPPER_INPUT].ast,
        )?;
    }
    default_route::inspect_overrides(sources, &mut facts)?;
    sort_facts(&mut facts);
    Ok(facts)
}

fn input_hashes(
    root: &Path,
    sources: &BTreeMap<&'static str, source::Source>,
) -> Result<BTreeMap<&'static str, String>, String> {
    let mut hashes = BTreeMap::new();
    for (path, source) in sources {
        hashes.insert(*path, source.sha256.clone());
    }
    for path in OPAQUE_INPUTS {
        hashes.insert(*path, source::opaque_sha256(root, path)?);
    }
    Ok(hashes)
}

fn sort_facts(facts: &mut [serde_json::Value]) {
    facts.sort_by(|left, right| {
        left["id"]
            .as_str()
            .cmp(&right["id"].as_str())
            .then(left["path"].as_str().cmp(&right["path"].as_str()))
    });
}

fn static_report(
    parser_version: String,
    facts: Vec<serde_json::Value>,
    hashes: BTreeMap<&'static str, String>,
) -> serde_json::Value {
    json!({
        "schema": "kdr-linter/mathjax-static-facts/v1",
        "status": "verified",
        "parser": {"crate": "syn", "resolvedVersion": parser_version, "features": ["full", "visit"], "spanLocations": true},
        "facts": facts,
        "inputSha256": hashes,
        "generatedGlobalVerified": false,
        "overrideContentVerified": false
    })
}

/// Runs the analyzer using the manifests embedded by the owner binary at compile time.
///
/// # Errors
/// Returns an error when the profile, source, or analyzed facts are invalid.
pub fn run_cli(build_inputs: BuildInputs) -> Result<(), String> {
    let mut args = env::args_os().skip(1).collect::<Vec<_>>();
    let profile = args.pop().ok_or(CLI_USAGE)?;
    let bytes = fs::read(profile).map_err(|error| format!("owner-profile-read:{error}"))?;
    run_cli_arguments(build_inputs, &args, &bytes)
}

/// Runs the analyzer with the profile embedded in the owner binary.
///
/// # Errors
/// Returns an error when the profile, source, or analyzed facts are invalid.
pub fn run_cli_with_embedded_profile(
    build_inputs: BuildInputs,
    profile: &str,
) -> Result<(), String> {
    let args = env::args_os().skip(1).collect::<Vec<_>>();
    run_cli_arguments(build_inputs, &args, profile.as_bytes())
}

const CLI_USAGE: &str = "usage: mathjax_consumer_facts [mode] <source> <owner-profile.json>";

fn run_cli_arguments(
    build_inputs: BuildInputs,
    args: &[OsString],
    profile: &[u8],
) -> Result<(), String> {
    if CLI_BUILD_INPUTS.with(|current| current.borrow().is_some()) {
        return Err("a Rust facts invocation is already active".into());
    }
    install_profile(profile)?;
    CLI_BUILD_INPUTS.with(|current| current.borrow_mut().replace(build_inputs));
    let result = run(args);
    CLI_BUILD_INPUTS.with(|current| current.borrow_mut().take());
    result
}

fn run(args: &[OsString]) -> Result<(), String> {
    match args {
        [mode, root] if mode == "--mermaid-classic-scripts" => {
            mermaid_classic_scripts::run(Path::new(root))
        }
        [mode, root] if mode == "--native-width-hash" => native_width_hash::run(Path::new(root)),
        [mode, manifest] if mode == "--macho-noso" => {
            macho_noso::MachoNoso::run(Path::new(manifest))
        }
        [root] => print_report(Path::new(root)),
        _ => Err(CLI_USAGE.into()),
    }
}

fn install_profile(bytes: &[u8]) -> Result<(), String> {
    let value: serde_json::Value =
        serde_json::from_slice(bytes).map_err(|error| format!("owner-profile-json:{error}"))?;
    let object = value
        .as_object()
        .ok_or_else(|| "owner-profile-object-required".to_string())?;
    let text = |name: &str| {
        object
            .get(name)
            .and_then(serde_json::Value::as_str)
            .map(PathBuf::from)
            .ok_or_else(|| format!("owner-profile-field:{name}"))
    };
    let paths = |name: &str| {
        object
            .get(name)
            .and_then(serde_json::Value::as_array)
            .ok_or_else(|| format!("owner-profile-array:{name}"))?
            .iter()
            .map(|value| {
                let object = value
                    .as_object()
                    .ok_or_else(|| format!("owner-profile-path:{name}"))?;
                let logical = object
                    .get("logical")
                    .and_then(serde_json::Value::as_str)
                    .ok_or_else(|| format!("owner-profile-logical:{name}"))?
                    .to_string();
                let path = object
                    .get("path")
                    .and_then(serde_json::Value::as_str)
                    .map(PathBuf::from)
                    .ok_or_else(|| format!("owner-profile-path:{name}"))?;
                let sha256 = object
                    .get("sha256")
                    .and_then(serde_json::Value::as_str)
                    .map(str::to_string);
                Ok(profile::ProfilePath {
                    logical,
                    path,
                    sha256,
                })
            })
            .collect::<Result<Vec<_>, String>>()
    };
    let package_name = object
        .get("packageName")
        .and_then(serde_json::Value::as_str)
        .ok_or_else(|| "owner-profile-field:packageName".to_string())?
        .to_string();
    let source_layout = match object.get("sourceLayout") {
        None => profile::SourceLayout::Baseline,
        Some(layout) if layout.as_str() == Some("split") => profile::SourceLayout::Split,
        Some(_) => return Err("owner-profile-field:sourceLayout".into()),
    };
    profile::install(profile::RustFactsOwnerProfile {
        package_name,
        source_layout,
        manifest_path: text("manifestPath")?,
        rust_inputs: paths("rustInputs")?,
        opaque_inputs: paths("opaqueInputs")?,
        cargo_lock: text("cargoLock")?,
        workspace_manifest: text("workspaceManifest")?,
        linter_manifest: text("linterManifest")?,
    })
}

fn print_report(root: &Path) -> Result<(), String> {
    let output = match inspect_root(root) {
        Ok(value) => value,
        Err(error) => json!({
            "schema": "kdr-linter/mathjax-static-facts/v1",
            "status": "rejected",
            "errors": [error]
        }),
    };
    println!("{output}");
    if output["status"] != "verified" {
        return Err("MathJax static route rejected".into());
    }
    Ok(())
}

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
