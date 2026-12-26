use super::*;

pub(in super::super) fn inspect_constructor(
    source: &Source,
    name: &str,
    cow: &str,
) -> Result<(), String> {
    let constructor = method(&source.ast, "DiagramRuntimeScript", name)?;
    scripts::parameters(&constructor.sig, &["name", "code"])?;
    let [Stmt::Expr(Expr::Struct(value), None)] = constructor.block.stmts.as_slice() else {
        return Err("mermaid-classic-realm:constructor".into());
    };
    if !value.path.is_ident("Self") || value.rest.is_some() || value.fields.len() != 2 {
        return Err("mermaid-classic-realm:constructor".into());
    }
    for (field, expected) in value.fields.iter().zip(["name", "code"]) {
        match (&field.member, expected) {
            (syn::Member::Named(member), "name")
                if member == "name" && ident(&field.expr, "name") => {}
            (syn::Member::Named(member), "code") if member == "code" => {
                require_direct_call(&field.expr, cow, &["code"], REALM)?
            }
            _ => return Err("mermaid-classic-realm:constructor".into()),
        }
    }
    Ok(())
}
