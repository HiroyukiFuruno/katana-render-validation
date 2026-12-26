use super::source::{RUST_INPUTS, Source, call, ident, record_fact};
use serde_json::Value;
use std::collections::BTreeMap;
use syn::spanned::Spanned;

const V8_SCRIPT_ORIGIN_ARG_COUNT: usize = 11;
const SCRIPT_COMPILE_ARG_COUNT: usize = 3;
const ORIGIN_SCOPE_INDEX: usize = 0;
const ORIGIN_NAME_INDEX: usize = 1;
const ORIGIN_ZERO_A_INDEX: usize = 2;
const ORIGIN_ZERO_B_INDEX: usize = 3;
const ORIGIN_FALSE_A_INDEX: usize = 4;
const ORIGIN_ZERO_C_INDEX: usize = 5;
const ORIGIN_NAME_INTO_INDEX: usize = 6;
const ORIGIN_FALSE_B_INDEX: usize = 7;
const ORIGIN_FALSE_C_INDEX: usize = 8;
const ORIGIN_FALSE_D_INDEX: usize = 9;
const ORIGIN_NONE_INDEX: usize = 10;
const DIAGRAM_JS_RUNTIME_INPUT_INDEX: usize = 5;
const V8_SCRIPT_INPUT_INDEX: usize = 6;
const LIBRARY_MODULE_INPUT_INDEX: usize = 7;

#[cfg(test)]
#[path = "v8_compile_tests.rs"]
mod tests;

pub(super) fn require_error_constants(
    file: &syn::File,
    expected: &[(&str, &str)],
) -> Result<(), String> {
    for (name, value) in expected {
        let found = file.items.iter().filter_map(|item| {
            let syn::Item::Const(item) = item else {
                return None;
            };
            (item.ident == *name).then_some(item.expr.as_ref())
        });
        if !found.into_iter().any(|expression| matches!(expression, syn::Expr::Lit(literal) if matches!(&literal.lit, syn::Lit::Str(text) if text.value() == *value))) {
            return Err("v8-compile-order:allocation-error".into());
        }
    }
    Ok(())
}

pub(super) fn inspect_compiler_helper(
    sources: &BTreeMap<&str, Source>,
    facts: &mut Vec<Value>,
) -> Result<(), String> {
    let source = &sources[RUST_INPUTS[DIAGRAM_JS_RUNTIME_INPUT_INDEX]];
    require_compiler_import(&source.ast)?;
    inspect_origin_helpers(sources, facts)
}

pub(super) fn inspect_split_compiler_helper(
    sources: &BTreeMap<&str, Source>,
    execution: &Source,
    facts: &mut Vec<Value>,
) -> Result<(), String> {
    let imports = execution.ast.items.iter().filter_map(|item| {
        let syn::Item::Use(item) = item else {
            return None;
        };
        let syn::UseTree::Path(root) = &item.tree else {
            return None;
        };
        if root.ident != "crate" {
            return None;
        }
        let syn::UseTree::Group(group) = root.tree.as_ref() else {
            return None;
        };
        Some(&group.items)
    });
    let count = imports.flatten().filter(|tree| {
        matches!(tree, syn::UseTree::Path(module) if module.ident == "v8_script"
            && matches!(module.tree.as_ref(), syn::UseTree::Name(name) if name.ident == "ScriptCompiler"))
    }).count();
    if count != 1 {
        return Err("v8-script-origin-helper:shared-runtime-import".into());
    }
    inspect_origin_helpers(sources, facts)
}

fn inspect_origin_helpers(
    sources: &BTreeMap<&str, Source>,
    facts: &mut Vec<Value>,
) -> Result<(), String> {
    let helper_path = RUST_INPUTS[V8_SCRIPT_INPUT_INDEX];
    let registration_path = RUST_INPUTS[LIBRARY_MODULE_INPUT_INDEX];
    let file = &sources[helper_path].ast;
    let helper = super::source::method(file, "ScriptCompiler", "compile_with_origin")?;
    validate_origin_helper(file, helper)?;
    let module = private_module(&sources[registration_path].ast)?;
    record_fact(facts, "v8-script-origin-helper", helper_path, helper.span());
    record_fact(
        facts,
        "v8-script-private-module",
        registration_path,
        module.span(),
    );
    Ok(())
}

fn validate_origin_helper(file: &syn::File, helper: &syn::ImplItemFn) -> Result<(), String> {
    if helper.block.stmts.len() != 2 {
        return Err("v8-script-origin-helper:statement-count".into());
    }
    let origin = super::source::local(&helper.block, 0, "origin")?;
    let constructor = if let Some(invocation) = call(origin)
        && super::source::path_name_from_expr(&invocation.func) == "Self::origin"
    {
        if invocation.args.len() != 2
            || !ident(&invocation.args[0], "scope")
            || !ident(&invocation.args[1], "origin_name")
        {
            return Err("v8-script-origin-helper:origin".into());
        }
        delegated_origin(file, helper).ok_or("v8-script-origin-helper:origin")?
    } else {
        origin
    };
    require_origin_constructor(constructor)?;
    let syn::Stmt::Expr(compiled, _) = &helper.block.stmts[1] else {
        return Err("v8-script-origin-helper:compile".into());
    };
    require_origin_compile(compiled)?;
    Ok(())
}

#[path = "v8_compile_helpers.rs"]
mod helpers;
use helpers::{
    delegated_origin, private_module, require_compiler_import, require_origin_compile,
    require_origin_constructor,
};
