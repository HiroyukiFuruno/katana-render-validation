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
    mutate_environment_name(&mut source);
    assert_eq!(
        require_resolver_body(&source).err().as_deref(),
        Some("runtime-path-resolver:split-env")
    );
}

fn mutate_environment_name(source: &mut syn::Block) {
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
