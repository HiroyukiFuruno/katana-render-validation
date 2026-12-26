use super::*;

pub(super) fn require_request_input(block: &syn::Block) -> Result<(), String> {
    require_local_call(block, 0, "request", "MathJaxRenderRequest::new")?;
    require_args(
        local(block, 0)?,
        &["source", "preset", "display"],
        "read-render-route",
    )?;
    require_request_json(local(block, 1)?)
}

pub(super) fn require_script_build(block: &syn::Block) -> Result<(), String> {
    require_local_call(
        block,
        SCRIPTS_BUILD_STATEMENT_INDEX,
        "scripts",
        "MathJaxRuntimeScripts::build",
    )?;
    require_args(
        local(block, SCRIPTS_BUILD_STATEMENT_INDEX)?,
        &["mathjax_source", "request_json"],
        "read-render-route",
    )
}

pub(super) fn require_output_render(block: &syn::Block, callee: &str) -> Result<(), String> {
    require_local_call(block, RENDER_CALL_STATEMENT_INDEX, "output", callee)?;
    require_call_arg(
        local(block, RENDER_CALL_STATEMENT_INDEX)?,
        0,
        "scripts",
        "read-render-route",
    )
}

pub(super) fn require_response_match(statement: &syn::Stmt) -> Result<(), String> {
    let syn::Stmt::Expr(syn::Expr::Match(response), _) = statement else {
        return Err("read-render-route:response-match".into());
    };
    require_direct_call(
        &response.expr,
        "parse_response",
        &["output"],
        "read-render-route",
    )?;
    require_response_arms(response)
}

fn require_response_arms(expression: &syn::ExprMatch) -> Result<(), String> {
    let [svg, error] = expression.arms.as_slice() else {
        return Err("read-render-route:response-arms".into());
    };
    require_pattern_field(&svg.pat, "Svg", "svg")?;
    require_pattern_field(&error.pat, "Error", "message")?;
    require_direct_call(&svg.body, "Ok", &["svg"], "read-render-route")?;
    require_direct_call(&error.body, "Err", &["message"], "read-render-route")
}

fn require_pattern_field(pattern: &syn::Pat, variant: &str, field: &str) -> Result<(), String> {
    let syn::Pat::Struct(pattern) = pattern else {
        return Err("read-render-route:response-pattern".into());
    };
    let path = crate::source::path_name(&pattern.path);
    if !path.ends_with(variant) || pattern.fields.len() != 1 {
        return Err("read-render-route:response-pattern".into());
    }
    if !matches!(&*pattern.fields[0].pat, syn::Pat::Ident(binding) if binding.ident == field) {
        return Err("read-render-route:response-binding".into());
    }
    Ok(())
}

fn require_local_call(
    block: &syn::Block,
    index: usize,
    name: &str,
    callee: &str,
) -> Result<(), String> {
    let expression = crate::source::local(block, index, name)?;
    if crate::source::call_path(expression).as_deref() != Some(callee) {
        return Err(format!("read-render-route:binding:{name}"));
    }
    Ok(())
}

pub(in super::super) fn local(block: &syn::Block, index: usize) -> Result<&syn::Expr, String> {
    let Some(syn::Stmt::Local(local)) = block.stmts.get(index) else {
        return Err("route-statement".into());
    };
    local
        .init
        .as_ref()
        .map(|init| init.expr.as_ref())
        .ok_or_else(|| "route-initializer".into())
}

pub(in super::super) fn require_call_arg(
    expression: &syn::Expr,
    index: usize,
    name: &str,
    id: &str,
) -> Result<(), String> {
    let call = call(expression).ok_or_else(|| format!("{id}:call"))?;
    if call
        .args
        .get(index)
        .is_some_and(|argument| ident(argument, name))
    {
        Ok(())
    } else {
        Err(format!("{id}:argument:{name}"))
    }
}

pub(in super::super) fn require_args(
    expression: &syn::Expr,
    names: &[&str],
    id: &str,
) -> Result<(), String> {
    let call = call(expression).ok_or_else(|| format!("{id}:call"))?;
    if call.args.len() != names.len() {
        return Err(format!("{id}:argument-count"));
    }
    for (argument, name) in call.args.iter().zip(names) {
        if !ident(argument, name) {
            return Err(format!("{id}:argument:{name}"));
        }
    }
    Ok(())
}

pub(in super::super) fn require_direct_call(
    expression: &syn::Expr,
    callee: &str,
    args: &[&str],
    id: &str,
) -> Result<(), String> {
    if crate::source::call_path(expression).as_deref() != Some(callee) {
        return Err(format!("{id}:callee:{callee}"));
    }
    require_args(expression, args, id)
}
