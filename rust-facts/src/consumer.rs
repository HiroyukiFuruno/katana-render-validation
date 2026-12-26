use super::call_binding::require_request_json;
use super::source::{RUST_INPUTS, Source, call, ident, method, record_fact};
use serde_json::Value;
use std::collections::BTreeMap;
use syn::spanned::Spanned;

#[path = "consumer_loaded_route.rs"]
mod loaded_route;

const RESOURCE_LOADER_INPUT_INDEX: usize = 9;
const V8_RUNTIME_INPUT_INDEX: usize = 5;
const REGISTRATION_INPUT_INDEX: usize = 7;
const RENDER_STATEMENTS: usize = 5;
const SCRIPTS_BUILD_STATEMENT_INDEX: usize = 2;
const RENDER_CALL_STATEMENT_INDEX: usize = 3;
const RESPONSE_MATCH_STATEMENT_INDEX: usize = 4;

pub(super) fn inspect_callers(
    sources: &BTreeMap<&str, Source>,
    facts: &mut Vec<Value>,
) -> Result<(), String> {
    inspect_mathjax_caller(sources, facts)?;
    let profile = super::profile::RustFactsOwnerProfile::active()?;
    if profile.source_layout == super::profile::SourceLayout::Split
        && profile.package_name == "katana-mathjax-rust-facts"
    {
        let path = super::source::MATHJAX_SPLIT_EXECUTION_INPUT;
        let execution = sources
            .get(path)
            .ok_or_else(|| "v8-script:split-input".to_string())?;
        super::v8_route::Evaluation::inspect_split(execution, path, facts)?;
        super::v8_compile::inspect_split_compiler_helper(sources, execution, facts)?;
        super::mermaid_classic_scripts::RealmInspector::require_split_realm(
            &sources[super::source::RUST_INPUTS[V8_RUNTIME_INPUT_INDEX]],
            &sources[super::source::RUST_INPUTS[REGISTRATION_INPUT_INDEX]],
            execution,
        )?;
        Ok(())
    } else {
        super::v8_route::inspect_v8_compile(sources, facts)
    }
}

fn inspect_mathjax_caller(
    sources: &BTreeMap<&str, Source>,
    facts: &mut Vec<Value>,
) -> Result<(), String> {
    let path = RUST_INPUTS[1];
    let render = method(&sources[path].ast, "MathJaxJsRuntimeOps", "render_bundle")?;
    let statements = &render.block.stmts;
    if statements.len() != RENDER_STATEMENTS {
        return Err("read-render-route:statement-count".into());
    }
    require_loader_routes(sources, path)?;
    require_request_input(&render.block)?;
    require_script_build(&render.block)?;
    let split_mathjax = {
        let profile = super::profile::RustFactsOwnerProfile::active()?;
        profile.source_layout == super::profile::SourceLayout::Split
            && profile.package_name == "katana-mathjax-rust-facts"
    };
    require_output_render(
        &render.block,
        if split_mathjax {
            "katana_diagram_bridge::DiagramV8Runtime::render"
        } else {
            "DiagramV8Runtime::render"
        },
    )?;
    require_response_match(&statements[RESPONSE_MATCH_STATEMENT_INDEX])?;
    record_fact(facts, "read-render-route", path, render.span());
    Ok(())
}

fn require_loader_routes(sources: &BTreeMap<&str, Source>, path: &str) -> Result<(), String> {
    loaded_route::require_source_input(&sources[RUST_INPUTS[0]].ast, &sources[path].ast)?;
    let loader = &sources[RUST_INPUTS[RESOURCE_LOADER_INPUT_INDEX]].ast;
    if super::profile::RustFactsOwnerProfile::active()?.source_layout
        == super::profile::SourceLayout::Split
    {
        super::call_binding::ResourceLoaderGuard::require_split_resource_loader(loader)?;
    } else {
        super::call_binding::ResourceLoaderGuard::require_resource_loader(loader)?;
    }
    super::call_binding::ResourceLoaderGuard::require_bytes(
        &sources[RUST_INPUTS[super::source::RESOURCE_BYTES_INPUT_INDEX]].ast,
    )
}

#[path = "consumer_route_guards.rs"]
mod route_guards;
pub(super) use route_guards::{local, require_direct_call};
#[cfg(test)]
pub(super) use route_guards::{require_args, require_call_arg};
use route_guards::{
    require_output_render, require_request_input, require_response_match, require_script_build,
};
