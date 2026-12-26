use super::super::source::{call, ident, local, path_name_from_expr};

#[path = "renderer_warning_route.rs"]
mod warning_route;
pub(super) use warning_route::OutputGuard;

#[path = "renderer_resource_route_guards.rs"]
mod guards;
#[path = "renderer_resource_route_split.rs"]
mod split_script;

pub(super) fn require_resource(block: &syn::Block) -> Result<(), String> {
    guards::require_empty_guard(block)?;
    let syn::Expr::Match(dispatch) = local(block, 2, "resource")? else {
        return Err("backend-runtime-path:resource-load".into());
    };
    if !matches!(dispatch.expr.as_ref(), syn::Expr::MethodCall(value) if value.method == "read_resource"
        && value.args.is_empty() && ident(&value.receiver, "self"))
    {
        return Err("backend-runtime-path:resource-load".into());
    }
    let [success, failure] = dispatch.arms.as_slice() else {
        return Err("backend-runtime-path:resource-load".into());
    };
    if !guards::tuple_pattern(&success.pat, "Ok", "resource")
        || !ident(&success.body, "resource")
        || !guards::tuple_pattern(&failure.pat, "Err", "error")
        || !resource_error_return(&failure.body)
    {
        return Err("backend-runtime-path:resource-errors".into());
    }
    Ok(())
}

fn resource_error_return(body: &syn::Expr) -> bool {
    let syn::Expr::Return(value) = body else {
        return false;
    };
    let Some(syn::Expr::Tuple(tuple)) = value.expr.as_deref() else {
        return false;
    };
    tuple.elems.len() == 2
        && ident(&tuple.elems[1], "None")
        && super::super::syntax::call_expr_path(&tuple.elems[0], "Err", &["error"])
}

pub(super) fn require_resource_methods(
    file: &syn::File,
    renderer_module: &syn::File,
) -> Result<(), String> {
    let read = super::super::source::method(file, "MathJaxRenderer", "read_resource")?;
    let [syn::Stmt::Expr(syn::Expr::MethodCall(map), _)] = read.block.stmts.as_slice() else {
        return Err("backend-runtime-path:resource-load".into());
    };
    if map.method != "map_err"
        || map.args.len() != 1
        || !resource_load(&map.receiver, renderer_module)
        || !matches!(&map.args[0], syn::Expr::Closure(value) if value.inputs.len() == 1
            && matches!(value.inputs.first(), Some(syn::Pat::Ident(name)) if name.ident == "error")
            && matches!(value.body.as_ref(), syn::Expr::MethodCall(call) if call.method == "resource_error"
                && ident(&call.receiver, "self") && call.args.len() == 1 && ident(&call.args[0], "error")))
    {
        return Err("backend-runtime-path:resource-load".into());
    }
    require_resource_error(file)
}

fn resource_load(value: &syn::Expr, file: &syn::File) -> bool {
    let Some(load) = call(value) else {
        return false;
    };
    if path_name_from_expr(&load.func) != "runtime_resource_loader::load"
        || load.args.len() != 2
        || !ident(&load.args[0], "self.runtime_path")
    {
        return false;
    }
    let Some(bundled) = load.args.get(1).and_then(|value| match value {
        syn::Expr::MethodCall(value) => Some(value),
        _ => None,
    }) else {
        return false;
    };
    if bundled.method != "then_some"
        || !ident(&bundled.receiver, "self.bundled")
        || bundled.args.len() != 1
    {
        return false;
    }
    if crate::profile::RustFactsOwnerProfile::active().is_ok_and(|profile| {
        profile.source_layout == crate::profile::SourceLayout::Split
            && profile.package_name == "katana-mathjax-rust-facts"
    }) {
        return require_split_bundled_script(file, &bundled.args[0]);
    }
    ident(&bundled.args[0], "BundledResource::MathJax")
}

fn require_split_bundled_script(file: &syn::File, value: &syn::Expr) -> bool {
    let syn::Expr::Call(call) = value else {
        return false;
    };
    if !call.args.is_empty() {
        return false;
    }
    match path_name_from_expr(&call.func).as_str() {
        "crate::markdown::mathjax_renderer::MathJaxRendererOps::bundled_script" => {
            split_script::require_bundled_method(file)
        }
        "crate::markdown::mathjax_renderer::bundled_script" => {
            split_script::require_bundled_script(file)
        }
        _ => false,
    }
}

fn require_resource_error(file: &syn::File) -> Result<(), String> {
    let error = super::super::source::method(file, "MathJaxRenderer", "resource_error")?;
    if error.block.stmts.len() != 2 {
        return Err("backend-runtime-path:resource-errors".into());
    }
    let Some(syn::Stmt::Expr(syn::Expr::If(check), _)) = error.block.stmts.first() else {
        return Err("backend-runtime-path:resource-errors".into());
    };
    if check.else_branch.is_some()
        || !matches!(check.cond.as_ref(), syn::Expr::Binary(value)
        if matches!(value.op, syn::BinOp::Eq(_)) && matches!(value.left.as_ref(), syn::Expr::MethodCall(kind)
            if kind.method == "kind" && kind.args.is_empty() && ident(&kind.receiver, "error"))
        && ident(&value.right, "std::io::ErrorKind::NotFound"))
    {
        return Err("backend-runtime-path:resource-errors".into());
    }
    require_resource_error_outputs(&error.block, &check.then_branch)
}

fn require_resource_error_outputs(block: &syn::Block, missing: &syn::Block) -> Result<(), String> {
    let [syn::Stmt::Expr(syn::Expr::Return(missing), _)] = missing.stmts.as_slice() else {
        return Err("backend-runtime-path:resource-errors".into());
    };
    let Some(syn::Stmt::Expr(other, None)) = block.stmts.last() else {
        return Err("backend-runtime-path:resource-errors".into());
    };
    if !guards::error_format(missing.expr.as_deref(), true)
        || !guards::error_format(Some(other), false)
    {
        return Err("backend-runtime-path:resource-errors".into());
    }
    Ok(())
}

pub(super) fn require_render_binding(block: &syn::Block) -> Result<(), String> {
    let Some(syn::Stmt::Local(binding)) = block.stmts.get(2) else {
        return Err("backend-runtime-path:render-dispatch".into());
    };
    if !matches!(&binding.pat, syn::Pat::Tuple(value) if value.elems.len() == 2
        && matches!(&value.elems[0], syn::Pat::Ident(name) if name.ident == "result")
        && matches!(&value.elems[1], syn::Pat::Ident(name) if name.ident == "digest"))
        || !binding.init.as_ref().is_some_and(|init|
            matches!(init.expr.as_ref(), syn::Expr::MethodCall(call) if call.method == "render_block"
                && ident(&call.receiver, "self") && call.args.len() == 1 && ident(&call.args[0], "input")))
    {
        return Err("backend-runtime-path:render-dispatch".into());
    }
    Ok(())
}

#[cfg(test)]
#[path = "renderer_resource_route_tests.rs"]
mod tests;
