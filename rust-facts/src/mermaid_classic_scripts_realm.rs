use super::super::consumer::require_direct_call;
use super::super::source::{Source, call, ident, local, method, record_fact};
use super::{INPUTS, REALM_INPUT_INDEX, macro_statement, scripts, tail};
use serde_json::Value;
use syn::{Expr, Stmt, spanned::Spanned};

const REALM: &str = "mermaid-classic-realm";
const CLASSIC_REALM_STATEMENTS: usize = 11;
const REALM_ISOLATE_STATEMENT_INDEX: usize = 1;
const REALM_SCOPE_MACRO_INDEX: usize = 2;
const REALM_CONTEXT_STATEMENT_INDEX: usize = 3;
const REALM_CONTEXT_SCOPE_STATEMENT_INDEX: usize = 4;
const REALM_TC_SCOPE_MACRO_INDEX: usize = 5;
const REALM_FONT_INSTALL_STATEMENT_INDEX: usize = 6;
const SHARED_CONTEXT_STATEMENTS: usize = 5;
const RUNTIME_CONTEXT_STATEMENTS: usize = 8;
const LOOP_BODY_OFFSET: usize = 3;

pub(crate) struct RealmInspector;

pub(super) fn inspect_realm(source: &Source, facts: &mut Vec<Value>) -> Result<(), String> {
    let render = method(&source.ast, "DiagramV8Runtime", "render")?;
    scripts::parameters(&render.sig, &["scripts"])?;
    let block = &render.block;
    if block.stmts.len() != CLASSIC_REALM_STATEMENTS {
        return Err("mermaid-classic-realm:statement-count".into());
    }
    initialize(block, "Self::ensure_initialized", 0)?;
    context_scope(block, 0)?;
    render_scripts(block, REALM_FONT_INSTALL_STATEMENT_INDEX, "evaluate")?;
    inspect_constructor(source, "borrowed", "Cow::Borrowed")?;
    inspect_constructor(source, "owned", "Cow::Owned")?;
    record_fact(
        facts,
        "mermaid-classic-shared-realm-loop",
        INPUTS[REALM_INPUT_INDEX],
        render.span(),
    );
    Ok(())
}

pub(super) fn inspect_split_realm(
    bridge: &Source,
    runtime: &Source,
    execution: &Source,
    bridge_path: &str,
    facts: &mut Vec<Value>,
) -> Result<(), String> {
    let render = RealmInspector::require_split_realm(bridge, runtime, execution)?;
    record_fact(
        facts,
        "mermaid-classic-shared-realm-loop",
        bridge_path,
        render.span(),
    );
    Ok(())
}

impl RealmInspector {
    pub(crate) fn require_split_realm<'a>(
        bridge: &'a Source,
        runtime: &Source,
        execution: &Source,
    ) -> Result<&'a syn::ImplItemFn, String> {
        let render = method(&bridge.ast, "DiagramV8Runtime", "render")?;
        validate_bridge_render(render)?;
        validate_runtime_context(runtime, execution)?;
        inspect_constructor(execution, "borrowed", "Cow::Borrowed")?;
        inspect_constructor(execution, "owned", "Cow::Owned")?;
        Ok(render)
    }
}

fn validate_bridge_render(render: &syn::ImplItemFn) -> Result<(), String> {
    scripts::parameters(&render.sig, &["scripts"])?;
    let [Stmt::Expr(render_in_context, None)] = render.block.stmts.as_slice() else {
        return Err("mermaid-classic-realm:shared-context-call".into());
    };
    let context = call(render_in_context).ok_or("mermaid-classic-realm:shared-context-call")?;
    let Some(Expr::Closure(closure)) = context.args.first() else {
        return Err("mermaid-classic-realm:shared-context-closure".into());
    };
    let Expr::Block(closure_body) = closure.body.as_ref() else {
        return Err("mermaid-classic-realm:shared-context-body".into());
    };
    if !ident(&context.func, "JsRuntime::with_context")
        || context.args.len() != 1
        || closure.capture.is_some()
        || closure.inputs.len() != 1
        || !matches!(closure.inputs.first(), Some(syn::Pat::Ident(binding))
            if binding.ident == "scope" && binding.subpat.is_none() && binding.mutability.is_none())
        || closure_body.block.stmts.len() != SHARED_CONTEXT_STATEMENTS
    {
        return Err("mermaid-classic-realm:shared-context-closure".into());
    }
    render_scripts(&closure_body.block, 0, "JsRuntime::evaluate")
}

fn validate_runtime_context(runtime: &Source, execution: &Source) -> Result<(), String> {
    let context = method(&runtime.ast, "JsRuntime", "with_context")?;
    let block = &context.block;
    if block.stmts.len() != RUNTIME_CONTEXT_STATEMENTS
        || !matches!(block.stmts.get(1), Some(Stmt::Item(syn::Item::Use(item)))
            if matches!(&item.tree, syn::UseTree::Rename(alias)
                if alias.ident == "private_v8" && alias.rename == "v8"))
    {
        return Err("mermaid-classic-realm:shared-context-setup".into());
    }
    initialize(block, "Self::initialize", 1)?;
    context_scope(block, 1)?;
    require_direct_call(tail(block)?, "execute", &["scope"], REALM)?;
    let evaluate = method(&runtime.ast, "JsRuntime", "evaluate")?;
    let [Stmt::Expr(delegate, None)] = evaluate.block.stmts.as_slice() else {
        return Err("mermaid-classic-realm:shared-evaluate".into());
    };
    let target = crate::v8_route::Evaluation::split(&execution.ast)?;
    target.require_delegate(delegate)
}

fn initialize(block: &syn::Block, callee: &str, offset: usize) -> Result<(), String> {
    let Some(Stmt::Expr(initialize, Some(_))) = block.stmts.first() else {
        return Err("mermaid-classic-realm:initialize".into());
    };
    require_direct_call(initialize, callee, &[], REALM)?;
    default_allocation(
        local(block, REALM_ISOLATE_STATEMENT_INDEX + offset, "isolate")?,
        "v8::Isolate::new",
        &[],
    )?;
    macro_statement(
        block.stmts.get(REALM_SCOPE_MACRO_INDEX + offset),
        "v8::scope!(let handle_scope, &mut isolate);",
    )?;
    default_allocation(
        local(block, REALM_CONTEXT_STATEMENT_INDEX + offset, "context")?,
        "v8::Context::new",
        &["handle_scope"],
    )
}

fn context_scope(block: &syn::Block, offset: usize) -> Result<(), String> {
    let Expr::Reference(reference) = local(
        block,
        REALM_CONTEXT_SCOPE_STATEMENT_INDEX + offset,
        "context_scope",
    )?
    else {
        return Err("mermaid-classic-realm:context-scope".into());
    };
    if reference.mutability.is_none() {
        return Err("mermaid-classic-realm:context-scope".into());
    }
    require_direct_call(
        &reference.expr,
        "v8::ContextScope::new",
        &["handle_scope", "context"],
        REALM,
    )?;
    macro_statement(
        block.stmts.get(REALM_TC_SCOPE_MACRO_INDEX + offset),
        "v8::tc_scope!(let scope, &mut **context_scope);",
    )
}

fn render_scripts(block: &syn::Block, first: usize, evaluate: &str) -> Result<(), String> {
    let Some(Stmt::Expr(install, Some(_))) = block.stmts.get(first) else {
        return Err("mermaid-classic-realm:install".into());
    };
    require_direct_call(install, "diagram_font_bridge::install", &["scope"], REALM)?;
    let Some(Stmt::Expr(install, Some(_))) = block.stmts.get(first + 1) else {
        return Err("mermaid-classic-realm:geometry-install".into());
    };
    require_direct_call(
        install,
        "diagram_geometry_bridge::install",
        &["scope"],
        "mermaid-classic-realm:geometry-install",
    )?;
    require_direct_call(
        local(block, first + 2, "rendered")?,
        "String::new",
        &[],
        REALM,
    )?;
    inspect_loop(block.stmts.get(first + LOOP_BODY_OFFSET), evaluate)?;
    require_direct_call(tail(block)?, "Ok", &["rendered"], REALM)
}

#[path = "mermaid_classic_scripts_realm_helpers.rs"]
mod realm_helpers;
pub(super) use realm_helpers::{default_allocation, inspect_loop};
#[path = "mermaid_classic_scripts_constructor.rs"]
mod constructor;
pub(super) use constructor::inspect_constructor;
