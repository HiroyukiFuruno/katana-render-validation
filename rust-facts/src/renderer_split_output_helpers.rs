use crate::source::{call, ident, path_name, path_name_from_expr};

const FROM_DIAGRAM_RESULT_ARGS: usize = 5;
const SUCCESS_RUNTIME_INDEX: usize = 2;
const SUCCESS_PACKAGE_INDEX: usize = 3;
const SUCCESS_CHECKSUM_INDEX: usize = 4;
const FROM_RAW_STRING_ARGS: usize = 6;
const WARNING_INPUT_SOURCE_INDEX: usize = 1;
const WARNING_WARNING_INDEX: usize = 2;
const WARNING_RUNTIME_INDEX: usize = 3;
const WARNING_PACKAGE_INDEX: usize = 4;
const WARNING_CHECKSUM_INDEX: usize = 5;

pub(super) fn require_success_base(base: &syn::ExprCall) -> bool {
    path_name_from_expr(&base.func) == "RenderOutputFactory::from_diagram_result"
        && base.args.len() == FROM_DIAGRAM_RESULT_ARGS
        && ident(&base.args[0], "input")
        && matches!(&base.args[1], syn::Expr::Call(value) if path_name_from_expr(&value.func) == "DiagramResult::Ok" && value.args.len() == 1 && ident(&value.args[0], "svg"))
        && ident(&base.args[SUCCESS_RUNTIME_INDEX], "runtime")
        && ident(&base.args[SUCCESS_PACKAGE_INDEX], "PACKAGE_VERSION")
        && ident(
            &base.args[SUCCESS_CHECKSUM_INDEX],
            "RUNTIME_BUNDLES_CHECKSUM",
        )
}

pub(super) fn require_success_closure(closure: &syn::ExprClosure) -> bool {
    closure.inputs.len() == 1
        && matches!(closure.inputs.first(), Some(syn::Pat::Ident(name)) if name.ident == "output")
}

pub(super) fn require_warning_key(key: &syn::ExprMacro) -> bool {
    let expected = "\"error:{}:{warning}\", digest.as_deref().unwrap_or(\"\")";
    path_name(&key.mac.path) == "format"
        && expected
            .parse::<proc_macro2::TokenStream>()
            .is_ok_and(|tokens| tokens.to_string() == key.mac.tokens.to_string())
}

pub(super) fn require_warning_result(expression: &syn::Expr) -> bool {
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
    require_warning_render(&bound.args[0])
}

fn require_warning_render(expression: &syn::Expr) -> bool {
    let Some(render) = call(expression) else {
        return false;
    };
    path_name_from_expr(&render.func) == "RenderOutputFactory::from_raw_string"
        && render.args.len() == FROM_RAW_STRING_ARGS
        && ident(&render.args[0], "input")
        && matches!(&render.args[WARNING_INPUT_SOURCE_INDEX], syn::Expr::MethodCall(value) if value.method == "clone" && value.args.is_empty() && path_name_from_expr(&value.receiver) == "input.source")
        && ident(&render.args[WARNING_WARNING_INDEX], "warning")
        && ident(&render.args[WARNING_RUNTIME_INDEX], "runtime")
        && ident(&render.args[WARNING_PACKAGE_INDEX], "PACKAGE_VERSION")
        && ident(
            &render.args[WARNING_CHECKSUM_INDEX],
            "RUNTIME_BUNDLES_CHECKSUM",
        )
}
