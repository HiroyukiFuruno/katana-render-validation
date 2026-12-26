use super::*;

pub(in super::super) fn default_allocation(
    expression: &Expr,
    callee: &str,
    prefix: &[&str],
) -> Result<(), String> {
    let call = call(expression).ok_or("mermaid-classic-realm:allocation")?;
    if !ident(&call.func, callee)
        || call.args.len() != prefix.len() + 1
        || !call
            .args
            .iter()
            .zip(prefix)
            .all(|(arg, name)| ident(arg, name))
    {
        return Err("mermaid-classic-realm:allocation".into());
    }
    require_direct_call(
        call.args.last().ok_or("mermaid-classic-realm:allocation")?,
        "Default::default",
        &[],
        REALM,
    )
}

pub(in super::super) fn inspect_loop(
    statement: Option<&Stmt>,
    evaluate: &str,
) -> Result<(), String> {
    let Some(Stmt::Expr(Expr::ForLoop(loop_), None)) = statement else {
        return Err("mermaid-classic-realm:loop".into());
    };
    if loop_.label.is_some()
        || !ident(&loop_.expr, "scripts")
        || !matches!(loop_.pat.as_ref(), syn::Pat::Ident(binding) if binding.ident == "script" && binding.subpat.is_none())
        || loop_.body.stmts.len() != 1
    {
        return Err("mermaid-classic-realm:loop".into());
    }
    let Some(Stmt::Expr(Expr::Assign(assignment), Some(_))) = loop_.body.stmts.first() else {
        return Err("mermaid-classic-realm:evaluate".into());
    };
    if !ident(&assignment.left, "rendered") {
        return Err("mermaid-classic-realm:evaluate".into());
    }
    require_direct_call(&assignment.right, evaluate, &["scope", "script"], REALM)
}
