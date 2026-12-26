use super::super::source;

pub(super) fn tuple_binding(pattern: &syn::Pat, variant: &str, binding: &str) -> bool {
    matches!(pattern, syn::Pat::TupleStruct(value) if source::path_name(&value.path) == variant && value.elems.len() == 1 && matches!(value.elems.first(), Some(syn::Pat::Ident(value)) if value.ident == binding))
}
pub(super) fn require_diagram_block(block: &syn::Block) -> Result<(), String> {
    let expression = super::local(block, 0)?;
    let syn::Expr::Struct(value) = expression else {
        return Err("backend-runtime-path:block".into());
    };
    if source::path_name(&value.path) != "DiagramBlock" || value.fields.len() != 2 {
        return Err("backend-runtime-path:block".into());
    }
    let kind = value
        .fields
        .iter()
        .find(|field| matches!(&field.member, syn::Member::Named(name) if name == "kind"));
    let source = value
        .fields
        .iter()
        .find(|field| matches!(&field.member, syn::Member::Named(name) if name == "source"));
    if !kind.is_some_and(|field| {
        source::path_name_from_expr(&field.expr) == "crate::markdown::DiagramKind::MathJax"
    }) || !source.is_some_and(|field| method_chain(&field.expr, "clone", "input.source"))
    {
        return Err("backend-runtime-path:block-fields".into());
    }
    Ok(())
}
fn method_chain(expression: &syn::Expr, method_name: &str, receiver: &str) -> bool {
    matches!(expression, syn::Expr::MethodCall(call) if call.method == method_name && call.args.is_empty() && source::path_name_from_expr(&call.receiver) == receiver)
}

pub(super) fn require_dispatch_arms(dispatch: &syn::ExprMatch, split: bool) -> Result<(), String> {
    let [success, warning] = dispatch.arms.as_slice() else {
        return Err("backend-runtime-path:render-dispatch".into());
    };
    if !tuple_binding(&success.pat, "Ok", "svg")
        || if split {
            !super::split_output::require_bound_success(&success.body)
        } else {
            !super::resource_route::OutputGuard::require_bound_success(&success.body)
        }
        || !tuple_binding(&warning.pat, "Err", "warning")
        || if split {
            !super::split_output::require_bound_warning(&warning.body)
        } else {
            !super::resource_route::OutputGuard::require_bound_warning(&warning.body)
        }
    {
        return Err("backend-runtime-path:render-arm-flow".into());
    }
    Ok(())
}
