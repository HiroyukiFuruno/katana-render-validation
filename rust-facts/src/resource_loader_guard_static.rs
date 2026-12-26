use super::*;

pub(super) fn require_static_branch(
    block: &Block,
    bundled_call: &str,
    bundled_args: &[&str],
) -> Result<(), String> {
    let [Stmt::Expr(Expr::Call(source), None)] = block.stmts.as_slice() else {
        return Err("resource-loader:source".into());
    };
    if !ident(&source.func, "ResourceSource::Static")
        || source.args.len() != 1
        || !matches!(&source.args[0], Expr::Try(value)
            if crate::syntax::call_expr_path(&value.expr, bundled_call, bundled_args))
    {
        return Err("resource-loader:source".into());
    }
    Ok(())
}
