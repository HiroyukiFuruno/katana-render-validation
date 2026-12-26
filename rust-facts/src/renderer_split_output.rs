use crate::source::{call, find_local, ident, path_name_from_expr};

#[path = "renderer_split_output_helpers.rs"]
mod helpers;

pub(super) fn require_bound_success(value: &syn::Expr) -> bool {
    let syn::Expr::MethodCall(map) = value else {
        return false;
    };
    let Some(base) = call(map.receiver.as_ref()) else {
        return false;
    };
    if map.method != "map" || map.args.len() != 1 || !helpers::require_success_base(base) {
        return false;
    }
    let Some(closure) = map.args.first().and_then(|value| match value {
        syn::Expr::Closure(value) => Some(value),
        _ => None,
    }) else {
        return false;
    };
    if !helpers::require_success_closure(closure) {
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
    let Some(key) = find_local(&block.block, 0, "error_key") else {
        return false;
    };
    let syn::Expr::Macro(format) = key else {
        return false;
    };
    if !helpers::require_warning_key(format) {
        return false;
    }
    let Some(syn::Stmt::Expr(expression, _)) = block.block.stmts.last() else {
        return false;
    };
    helpers::require_warning_result(expression)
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
