use crate::source::{call, ident, local, path_name, path_name_from_expr};

pub(super) fn require_bound_success(value: &syn::Expr) -> bool {
    let syn::Expr::MethodCall(map) = value else {
        return false;
    };
    let Some(base) = call(map.receiver.as_ref()) else {
        return false;
    };
    if map.method != "map"
        || map.args.len() != 1
        || path_name_from_expr(&base.func) != "RenderOutputFactory::from_diagram_result"
        || base.args.len() != 5
        || !ident(&base.args[0], "input")
        || !matches!(&base.args[1], syn::Expr::Call(value) if path_name_from_expr(&value.func) == "DiagramResult::Ok" && value.args.len() == 1 && ident(&value.args[0], "svg"))
        || !ident(&base.args[2], "runtime")
        || !ident(&base.args[3], "PACKAGE_VERSION")
        || !ident(&base.args[4], "RUNTIME_BUNDLES_CHECKSUM")
    {
        return false;
    }
    let Some(closure) = map.args.first().and_then(|value| match value {
        syn::Expr::Closure(value) => Some(value),
        _ => None,
    }) else {
        return false;
    };
    if closure.inputs.len() != 1
        || !matches!(closure.inputs.first(), Some(syn::Pat::Ident(name)) if name.ident == "output")
    {
        return false;
    }
    let Some(bound) = call(&closure.body) else {
        return false;
    };
    path_name_from_expr(&bound.func) == "RenderOutputFactory::bind_resource"
        && bound.args.len() == 2
        && ident(&bound.args[0], "output")
        && matches!(&bound.args[1], syn::Expr::MethodCall(value) if value.method == "as_deref" && value.args.is_empty() && ident(&value.receiver, "digest"))
}

pub(super) fn require_bound_warning(value: &syn::Expr) -> bool {
    let syn::Expr::Block(block) = value else {
        return false;
    };
    if block.block.stmts.len() != 2 {
        return false;
    }
    let Ok(key) = local(&block.block, 0, "error_key") else {
        return false;
    };
    let syn::Expr::Macro(format) = key else {
        return false;
    };
    let expected = "\"error:{}:{warning}\", digest.as_deref().unwrap_or(\"\")";
    if path_name(&format.mac.path) != "format"
        || !expected
            .parse::<proc_macro2::TokenStream>()
            .is_ok_and(|tokens| tokens.to_string() == format.mac.tokens.to_string())
    {
        return false;
    }
    let Some(syn::Stmt::Expr(expression, _)) = block.block.stmts.last() else {
        return false;
    };
    let Some(ok) = call(expression) else {
        return false;
    };
    let Some(bound) = ok.args.first().and_then(call) else {
        return false;
    };
    let Some(key) = bound.args.get(1).and_then(call) else {
        return false;
    };
    if path_name_from_expr(&ok.func) != "Ok"
        || ok.args.len() != 1
        || path_name_from_expr(&bound.func) != "RenderOutputFactory::bind_resource"
        || bound.args.len() != 2
        || path_name_from_expr(&key.func) != "Some"
        || key.args.len() != 1
        || !ident(&key.args[0], "error_key")
    {
        return false;
    }
    let Some(render) = call(&bound.args[0]) else {
        return false;
    };
    path_name_from_expr(&render.func) == "RenderOutputFactory::from_raw_string"
        && render.args.len() == 6
        && ident(&render.args[0], "input")
        && matches!(&render.args[1], syn::Expr::MethodCall(value) if value.method == "clone" && value.args.is_empty() && path_name_from_expr(&value.receiver) == "input.source")
        && ident(&render.args[2], "warning")
        && ident(&render.args[3], "runtime")
        && ident(&render.args[4], "PACKAGE_VERSION")
        && ident(&render.args[5], "RUNTIME_BUNDLES_CHECKSUM")
}

#[cfg(test)]
mod tests {
    use super::{require_bound_success, require_bound_warning};

    #[test]
    fn split_output_rejects_frozen_digest_mutation() {
        let expression = syn::parse_str::<syn::Expr>(
            "RenderOutputFactory::from_diagram_result(input, DiagramResult::Ok(svg), runtime, PACKAGE_VERSION, OTHER_CHECKSUM).map(|output| RenderOutputFactory::bind_resource(output, digest.as_deref()))",
        )
        .expect("synthetic success expression parses");
        assert!(!require_bound_success(&expression));
    }

    #[test]
    fn split_output_rejects_failed_output_mutation() {
        let expression = syn::parse_str::<syn::Expr>(
            r#"{
                let error_key = format!("error:{}:{warning}", digest.as_deref().unwrap_or(""));
                Ok(RenderOutputFactory::bind_resource(
                    RenderOutputFactory::from_raw_string(input, input.source, warning, runtime, PACKAGE_VERSION, RUNTIME_BUNDLES_CHECKSUM),
                    Some(error_key),
                ))
            }"#,
        )
        .expect("synthetic warning expression parses");
        assert!(!require_bound_warning(&expression));
    }
}
