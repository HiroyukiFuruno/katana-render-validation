use super::*;

pub(super) fn plantuml_map_or_else(arm: &syn::Arm) -> Result<&syn::ExprMethodCall, String> {
    let Some(ok) = call(&arm.body) else {
        return Err("runtime-path-resolver:plantuml-arm".into());
    };
    if super::super::source::path_name_from_expr(&ok.func) != "Ok" || ok.args.len() != 1 {
        return Err("runtime-path-resolver:plantuml-arm".into());
    }
    let syn::Expr::MethodCall(map_or_else) = ok
        .args
        .first()
        .ok_or("runtime-path-resolver:plantuml-arm")?
    else {
        return Err("runtime-path-resolver:plantuml-arm".into());
    };
    if map_or_else.method != "map_or_else" || !ident(&map_or_else.receiver, "plantuml_cache_dir") {
        return Err("runtime-path-resolver:plantuml-map-or-else".into());
    }
    Ok(map_or_else)
}

pub(super) fn plantuml_cache_call(expression: &syn::Expr) -> Result<&syn::ExprCall, String> {
    let expression = match expression {
        syn::Expr::Block(block) if block.block.stmts.len() == 1 => {
            match block.block.stmts.first() {
                Some(syn::Stmt::Expr(expression, _)) => expression,
                _ => return Err("runtime-path-resolver:plantuml-cache".into()),
            }
        }
        expression => expression,
    };
    call(expression).ok_or_else(|| "runtime-path-resolver:plantuml-cache".into())
}
