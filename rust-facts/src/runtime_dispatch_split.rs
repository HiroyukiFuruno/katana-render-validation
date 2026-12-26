use crate::source::{call, ident, local, path_name_from_expr};
use crate::syntax::call_expr_path;

pub(super) fn require_resolver_body(block: &syn::Block) -> Result<(), String> {
    const EXPECTED_STATEMENTS: usize = 6;
    const KIND_INDEX: usize = 0;
    const ENV_INDEX: usize = 1;
    const BUNDLED_INDEX: usize = 2;
    const PATH_INDEX: usize = 3;
    const RENDERER_INDEX: usize = 4;
    if block.stmts.len() != EXPECTED_STATEMENTS {
        return Err("runtime-path-resolver:split-statement-count".into());
    }
    if !valid_split_kind(&block.stmts[KIND_INDEX]) {
        return Err("runtime-path-resolver:split-kind".into());
    }
    let env = local(block, ENV_INDEX, "env_value")?;
    let syn::Expr::If(env) = env else {
        return Err("runtime-path-resolver:split-env".into());
    };
    if !valid_split_env(env) {
        return Err("runtime-path-resolver:split-env".into());
    }
    if !valid_bundled(local(block, BUNDLED_INDEX, "bundled")?) {
        return Err("runtime-path-resolver:split-bundled".into());
    }
    require_split_path(local(block, PATH_INDEX, "path")?)?;
    require_split_renderer(local(block, RENDERER_INDEX, "renderer")?)?;
    if !valid_split_result(block.stmts.last()) {
        return Err("runtime-path-resolver:split-result".into());
    }
    Ok(())
}

fn valid_split_kind(statement: &syn::Stmt) -> bool {
    let syn::Stmt::Expr(syn::Expr::If(kind), _) = statement else {
        return false;
    };
    matches!(kind.cond.as_ref(), syn::Expr::Binary(value)
        if matches!(value.op, syn::BinOp::Ne(_)) && ident(&value.left, "kind")
            && ident(&value.right, "DiagramKind::MathJax")
            && kind.else_branch.is_none()
            && matches!(&kind.then_branch.stmts[..], [syn::Stmt::Expr(syn::Expr::Return(value), _)] if value.expr.as_deref().is_some_and(|value| call_expr_path(value, "Err", &["RenderError::UnsupportedKind"]))))
}

fn valid_split_env(value: &syn::ExprIf) -> bool {
    matches!(value.cond.as_ref(), syn::Expr::MethodCall(call)
        if call.method == "is_none" && call.args.is_empty() && ident(&call.receiver, "runtime_path")
            && matches!(&value.then_branch.stmts[..], [syn::Stmt::Expr(expr, _)] if require_mathjax_env_call(expr))
            && matches!(&value.else_branch, Some((_, expression)) if matches!(expression.as_ref(), syn::Expr::Block(block) if matches!(block.block.stmts.as_slice(), [syn::Stmt::Expr(expr, _)] if ident(expr, "None")))))
}

fn valid_bundled(expression: &syn::Expr) -> bool {
    matches!(expression, syn::Expr::Binary(value)
        if matches!(value.op, syn::BinOp::And(_))
            && matches!(value.left.as_ref(), syn::Expr::MethodCall(call) if call.method == "is_none" && call.args.is_empty() && ident(&call.receiver, "runtime_path"))
            && matches!(value.right.as_ref(), syn::Expr::MethodCall(call) if call.method == "is_none" && call.args.is_empty() && ident(&call.receiver, "env_value")))
}

fn valid_split_result(statement: Option<&syn::Stmt>) -> bool {
    let Some(syn::Stmt::Expr(value, _)) = statement else {
        return false;
    };
    let Some(ok) = call(value) else {
        return false;
    };
    path_name_from_expr(&ok.func) == "Ok"
        && ok.args.len() == 1
        && matches!(&ok.args[0], syn::Expr::Tuple(tuple) if tuple.elems.len() == 2
            && ident(&tuple.elems[0], "path")
            && matches!(&tuple.elems[1], syn::Expr::Call(boxed) if path_name_from_expr(&boxed.func) == "Box::new" && boxed.args.len() == 1 && ident(&boxed.args[0], "renderer")))
}

fn require_mathjax_env_call(expression: &syn::Expr) -> bool {
    let Some(value) = call(expression) else {
        return false;
    };
    path_name_from_expr(&value.func) == "std::env::var_os"
        && value.args.len() == 1
        && matches!(&value.args[0], syn::Expr::Lit(literal) if matches!(&literal.lit, syn::Lit::Str(value) if value.value() == "MATHJAX_JS"))
}

fn require_split_path(expression: &syn::Expr) -> Result<(), String> {
    let syn::Expr::Match(value) = expression else {
        return Err("runtime-path-resolver:split-path".into());
    };
    if !ident(&value.expr, "runtime_path") || value.arms.len() != 2 {
        return Err("runtime-path-resolver:split-path".into());
    }
    let Some(syn::Arm {
        pat: syn::Pat::TupleStruct(some),
        body,
        ..
    }) = value.arms.first()
    else {
        return Err("runtime-path-resolver:split-path".into());
    };
    if !some.path.is_ident("Some")
        || some.elems.len() != 1
        || !matches!(&some.elems[0], syn::Pat::Ident(value) if value.ident == "path")
        || !ident(body, "path")
    {
        return Err("runtime-path-resolver:split-path".into());
    }
    let selected = &value.arms[1];
    if !matches!(&selected.pat, syn::Pat::Ident(name) if name.ident == "None") {
        return Err("runtime-path-resolver:split-path".into());
    }
    require_resolved_path(selected.body.as_ref())
}

fn require_resolved_path(body: &syn::Expr) -> Result<(), String> {
    let expression = match body {
        syn::Expr::Try(value) => value.expr.as_ref(),
        value => value,
    };
    let syn::Expr::MethodCall(map) = expression else {
        return Err("runtime-path-resolver:split-path".into());
    };
    let Some(resolve) = call(map.receiver.as_ref()) else {
        return Err("runtime-path-resolver:split-path".into());
    };
    if map.method != "map_err"
        || map.args.len() != 1
        || !ident(&map.args[0], "RenderError::RuntimeResolution")
        || path_name_from_expr(&resolve.func) != "MathJaxRendererOps::resolve_mathjax_js_with_env"
        || resolve.args.len() != 2
        || !ident(&resolve.args[0], "env_value")
        || !call_expr_path(
            &resolve.args[1],
            "MathJaxRendererOps::default_install_path",
            &[],
        )
    {
        return Err("runtime-path-resolver:split-path".into());
    }
    Ok(())
}

fn require_split_renderer(expression: &syn::Expr) -> Result<(), String> {
    let syn::Expr::If(value) = expression else {
        return Err("runtime-path-resolver:split-renderer".into());
    };
    if !ident(&value.cond, "bundled")
        || value.then_branch.stmts.len() != 1
        || value.else_branch.is_none()
    {
        return Err("runtime-path-resolver:split-renderer".into());
    }
    let branches = renderer_branches(value)?;
    for (expr, name) in branches {
        require_renderer_call(expr, name)?;
    }
    Ok(())
}

fn renderer_branches(value: &syn::ExprIf) -> Result<[(&syn::Expr, &str); 2], String> {
    let then = value
        .then_branch
        .stmts
        .first()
        .and_then(|statement| match statement {
            syn::Stmt::Expr(expression, None) => Some(expression),
            _ => None,
        })
        .ok_or("runtime-path-resolver:split-renderer")?;
    let other = value
        .else_branch
        .as_ref()
        .and_then(|(_, expression)| match expression.as_ref() {
            syn::Expr::Block(block) => match block.block.stmts.as_slice() {
                [syn::Stmt::Expr(expression, None)] => Some(expression),
                _ => None,
            },
            _ => None,
        })
        .ok_or("runtime-path-resolver:split-renderer")?;
    Ok([
        (then, "MathJaxRenderer::with_bundled_runtime_path"),
        (other, "MathJaxRenderer::with_runtime_path"),
    ])
}

fn require_renderer_call(expression: &syn::Expr, name: &str) -> Result<(), String> {
    let Some(call) = call(expression) else {
        return Err("runtime-path-resolver:split-renderer".into());
    };
    if path_name_from_expr(&call.func) != name
        || call.args.len() != 1
        || !matches!(&call.args[0], syn::Expr::MethodCall(clone) if clone.method == "clone" && clone.args.is_empty() && ident(&clone.receiver, "path"))
    {
        return Err("runtime-path-resolver:split-renderer".into());
    }
    Ok(())
}

#[cfg(test)]
#[path = "runtime_dispatch_split_tests.rs"]
mod tests;
