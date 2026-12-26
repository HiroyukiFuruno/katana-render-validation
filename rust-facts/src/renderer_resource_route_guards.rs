use crate::source::{call, ident, path_name};

pub(super) fn error_format(value: Option<&syn::Expr>, missing: bool) -> bool {
    let Some(syn::Expr::Macro(formatted)) = value else {
        return false;
    };
    let expected = if missing {
        "\"MathJax runtime asset is not installed: {}\", self.runtime_path.display()"
    } else {
        "\"MathJax runtime asset could not be read: {}: {error}\", self.runtime_path.display()"
    };
    path_name(&formatted.mac.path) == "format"
        && expected
            .parse::<proc_macro2::TokenStream>()
            .is_ok_and(|tokens| tokens.to_string() == formatted.mac.tokens.to_string())
}

pub(super) fn require_empty_guard(block: &syn::Block) -> Result<(), String> {
    let Some(syn::Stmt::Expr(syn::Expr::If(check), _)) = block.stmts.get(1) else {
        return Err("backend-runtime-path:empty-source".into());
    };
    if check.else_branch.is_some()
        || !matches!(check.cond.as_ref(), syn::Expr::MethodCall(empty)
            if empty.method == "is_empty" && empty.args.is_empty()
            && matches!(empty.receiver.as_ref(), syn::Expr::MethodCall(trim)
                if trim.method == "trim" && trim.args.is_empty() && ident(&trim.receiver, "block.source")))
    {
        return Err("backend-runtime-path:empty-source".into());
    }
    require_empty_return(&check.then_branch)
}

fn require_empty_return(block: &syn::Block) -> Result<(), String> {
    let [syn::Stmt::Expr(syn::Expr::Return(value), _)] = block.stmts.as_slice() else {
        return Err("backend-runtime-path:empty-source".into());
    };
    let Some(syn::Expr::Tuple(tuple)) = value.expr.as_deref() else {
        return Err("backend-runtime-path:empty-source".into());
    };
    if tuple.elems.len() != 2 || !ident(&tuple.elems[1], "None") {
        return Err("backend-runtime-path:empty-source".into());
    }
    let Some(err) = call(&tuple.elems[0]) else {
        return Err("backend-runtime-path:empty-source".into());
    };
    if crate::source::path_name_from_expr(&err.func) != "Err"
        || err.args.len() != 1
        || !matches!(&err.args[0], syn::Expr::MethodCall(value) if value.method == "to_string"
            && value.args.is_empty() && matches!(value.receiver.as_ref(), syn::Expr::Lit(lit)
                if matches!(&lit.lit, syn::Lit::Str(text) if text.value() == "MathJax source is empty")))
    {
        return Err("backend-runtime-path:empty-source".into());
    }
    Ok(())
}

pub(super) fn tuple_pattern(pattern: &syn::Pat, variant: &str, name: &str) -> bool {
    matches!(pattern, syn::Pat::TupleStruct(value) if value.path.is_ident(variant)
        && value.elems.len() == 1
        && matches!(value.elems.first(), Some(syn::Pat::Ident(binding)) if binding.ident == name))
}
