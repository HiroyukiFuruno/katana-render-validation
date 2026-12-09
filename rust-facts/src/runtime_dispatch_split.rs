use crate::source::{call, ident, local, path_name_from_expr};
use crate::syntax::call_expr_path;

pub(super) fn require_resolver_body(block: &syn::Block) -> Result<(), String> {
    if block.stmts.len() != 6 {
        return Err("runtime-path-resolver:split-statement-count".into());
    }
    let syn::Stmt::Expr(syn::Expr::If(kind), _) = &block.stmts[0] else {
        return Err("runtime-path-resolver:split-kind".into());
    };
    if !matches!(kind.cond.as_ref(), syn::Expr::Binary(value)
        if matches!(value.op, syn::BinOp::Ne(_)) && ident(&value.left, "kind")
            && ident(&value.right, "DiagramKind::MathJax")
        && kind.else_branch.is_none()
        && matches!(&kind.then_branch.stmts[..], [syn::Stmt::Expr(syn::Expr::Return(value), _)] if value.expr.as_deref().is_some_and(|value| call_expr_path(value, "Err", &["RenderError::UnsupportedKind"]))))
    {
        return Err("runtime-path-resolver:split-kind".into());
    }
    let env = local(block, 1, "env_value")?;
    let syn::Expr::If(env) = env else {
        return Err("runtime-path-resolver:split-env".into());
    };
    if !matches!(env.cond.as_ref(), syn::Expr::MethodCall(value)
        if value.method == "is_none" && value.args.is_empty() && ident(&value.receiver, "runtime_path")
        && matches!(&env.then_branch.stmts[..], [syn::Stmt::Expr(value, _)] if require_mathjax_env_call(value))
        && matches!(&env.else_branch, Some((_, value)) if matches!(value.as_ref(), syn::Expr::Block(value) if matches!(value.block.stmts.as_slice(), [syn::Stmt::Expr(expr, _)] if ident(expr, "None")))))
    {
        return Err("runtime-path-resolver:split-env".into());
    }
    let bundled = local(block, 2, "bundled")?;
    if !matches!(bundled, syn::Expr::Binary(value)
        if matches!(value.op, syn::BinOp::And(_))
            && matches!(value.left.as_ref(), syn::Expr::MethodCall(call) if call.method == "is_none" && call.args.is_empty() && ident(&call.receiver, "runtime_path"))
            && matches!(value.right.as_ref(), syn::Expr::MethodCall(call) if call.method == "is_none" && call.args.is_empty() && ident(&call.receiver, "env_value")))
    {
        return Err("runtime-path-resolver:split-bundled".into());
    }
    require_split_path(local(block, 3, "path")?)?;
    require_split_renderer(local(block, 4, "renderer")?)?;
    let Some(syn::Stmt::Expr(value, _)) = block.stmts.last() else {
        return Err("runtime-path-resolver:split-result".into());
    };
    let Some(ok) = call(value) else {
        return Err("runtime-path-resolver:split-result".into());
    };
    if path_name_from_expr(&ok.func) != "Ok"
        || ok.args.len() != 1
        || !matches!(&ok.args[0], syn::Expr::Tuple(tuple) if tuple.elems.len() == 2
            && ident(&tuple.elems[0], "path")
            && matches!(&tuple.elems[1], syn::Expr::Call(boxed) if path_name_from_expr(&boxed.func) == "Box::new" && boxed.args.len() == 1 && ident(&boxed.args[0], "renderer")))
    {
        return Err("runtime-path-resolver:split-result".into());
    }
    Ok(())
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
    let expression = match selected.body.as_ref() {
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
    let then = value
        .then_branch
        .stmts
        .first()
        .and_then(|s| match s {
            syn::Stmt::Expr(e, None) => Some(e),
            _ => None,
        })
        .ok_or("runtime-path-resolver:split-renderer")?;
    let other = value
        .else_branch
        .as_ref()
        .and_then(|(_, e)| match e.as_ref() {
            syn::Expr::Block(b) => match b.block.stmts.as_slice() {
                [syn::Stmt::Expr(expression, None)] => Some(expression),
                _ => None,
            },
            _ => None,
        })
        .ok_or("runtime-path-resolver:split-renderer")?;
    for (expr, name) in [
        (then, "MathJaxRenderer::with_bundled_runtime_path"),
        (other, "MathJaxRenderer::with_runtime_path"),
    ] {
        let Some(call) = call(expr) else {
            return Err("runtime-path-resolver:split-renderer".into());
        };
        if path_name_from_expr(&call.func) != name
            || call.args.len() != 1
            || !matches!(&call.args[0], syn::Expr::MethodCall(clone) if clone.method == "clone" && clone.args.is_empty() && ident(&clone.receiver, "path"))
        {
            return Err("runtime-path-resolver:split-renderer".into());
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::require_resolver_body;

    fn baseline() -> syn::Block {
        syn::parse_str(
            r#"{
                if kind != DiagramKind::MathJax {
                    return Err(RenderError::UnsupportedKind);
                }
                let env_value = if runtime_path.is_none() {
                    std::env::var_os("MATHJAX_JS")
                } else {
                    None
                };
                let bundled = runtime_path.is_none() && env_value.is_none();
                let path = match runtime_path {
                    Some(path) => path,
                    None => MathJaxRendererOps::resolve_mathjax_js_with_env(
                        env_value,
                        MathJaxRendererOps::default_install_path(),
                    ).map_err(RenderError::RuntimeResolution)?,
                };
                let renderer = if bundled {
                    MathJaxRenderer::with_bundled_runtime_path(path.clone())
                } else {
                    MathJaxRenderer::with_runtime_path(path.clone())
                };
                Ok((path, Box::new(renderer)))
            }"#,
        )
        .expect("synthetic resolver block parses")
    }

    #[test]
    fn split_resolver_rejects_environment_name_mutation() {
        let mut source = baseline();
        let syn::Stmt::Local(local) = &mut source.stmts[1] else {
            panic!("expected environment local");
        };
        let syn::Local {
            init: Some(init), ..
        } = local
        else {
            panic!("expected environment initializer");
        };
        let syn::Expr::If(branch) = init.expr.as_mut() else {
            panic!("expected environment branch");
        };
        let syn::Stmt::Expr(expression, _) = &mut branch.then_branch.stmts[0] else {
            panic!("expected environment expression");
        };
        let syn::Expr::Call(call) = expression else {
            panic!("expected environment call");
        };
        let syn::Expr::Lit(literal) = &mut call.args[0] else {
            panic!("expected environment literal");
        };
        let syn::Lit::Str(value) = &mut literal.lit else {
            panic!("expected environment string");
        };
        *value = syn::LitStr::new("MATHJAX_JS_CHANGED", value.span());
        assert_eq!(
            require_resolver_body(&source).err().as_deref(),
            Some("runtime-path-resolver:split-env")
        );
    }

    #[test]
    fn split_resolver_rejects_bundled_selector_mutation() {
        let mut source = baseline();
        let syn::Stmt::Local(local) = &mut source.stmts[2] else {
            panic!("expected bundled local");
        };
        let Some(init) = &mut local.init else {
            panic!("expected bundled initializer");
        };
        let syn::Expr::Binary(binary) = init.expr.as_mut() else {
            panic!("expected bundled binary");
        };
        binary.op = syn::BinOp::Or(syn::token::OrOr::default());
        assert_eq!(
            require_resolver_body(&source).err().as_deref(),
            Some("runtime-path-resolver:split-bundled")
        );
    }

    #[test]
    fn split_resolver_rejects_kind_else_branch() {
        let mut source = baseline();
        let syn::Stmt::Expr(syn::Expr::If(kind), _) = &mut source.stmts[0] else {
            panic!("expected kind guard");
        };
        let extra: syn::ExprIf =
            syn::parse_str("if true { return Err(RenderError::UnsupportedKind); } else { None }")
                .expect("synthetic else parses");
        kind.else_branch = extra.else_branch;
        assert_eq!(
            require_resolver_body(&source).err().as_deref(),
            Some("runtime-path-resolver:split-kind")
        );
    }

    #[test]
    fn split_resolver_rejects_semicolonized_renderer_tail() {
        let mut source = baseline();
        let syn::Stmt::Local(local) = &mut source.stmts[4] else {
            panic!("expected renderer local");
        };
        let Some(init) = &mut local.init else {
            panic!("expected renderer initializer");
        };
        let syn::Expr::If(renderer) = init.expr.as_mut() else {
            panic!("expected renderer branch");
        };
        let syn::Stmt::Expr(_, semi) = &mut renderer.then_branch.stmts[0] else {
            panic!("expected bundled renderer tail");
        };
        *semi = Some(syn::token::Semi::default());
        assert_eq!(
            require_resolver_body(&source).err().as_deref(),
            Some("runtime-path-resolver:split-renderer")
        );
    }

    #[test]
    fn split_resolver_rejects_semicolonized_external_renderer_tail() {
        let mut source = baseline();
        let syn::Stmt::Local(local) = &mut source.stmts[4] else {
            panic!("expected renderer local");
        };
        let Some(init) = &mut local.init else {
            panic!("expected renderer initializer");
        };
        let syn::Expr::If(renderer) = init.expr.as_mut() else {
            panic!("expected renderer branch");
        };
        let Some((_, expression)) = renderer.else_branch.as_mut() else {
            panic!("expected external renderer branch");
        };
        let syn::Expr::Block(other) = expression.as_mut() else {
            panic!("expected external renderer block");
        };
        let syn::Stmt::Expr(_, semi) = &mut other.block.stmts[0] else {
            panic!("expected external renderer tail");
        };
        *semi = Some(syn::token::Semi::default());
        assert_eq!(
            require_resolver_body(&source).err().as_deref(),
            Some("runtime-path-resolver:split-renderer")
        );
    }
}
