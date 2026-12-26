use crate::source::{find_free_function, path_name, path_name_from_expr};

pub(super) fn require_bundled_script(file: &syn::File) -> bool {
    let Some(function) = find_free_function(file, "bundled_script") else {
        return false;
    };
    let syn::ReturnType::Type(_, output) = &function.sig.output else {
        return false;
    };
    let syn::Type::Path(output) = output.as_ref() else {
        return false;
    };
    if !function.sig.inputs.is_empty() || path_name(&output.path) != "BundledScript" {
        return false;
    }
    let [syn::Stmt::Expr(syn::Expr::Closure(callback), None)] = function.block.stmts.as_slice()
    else {
        return false;
    };
    if callback.capture.is_some() || !callback.inputs.is_empty() {
        return false;
    }
    matches!(callback.body.as_ref(), syn::Expr::Call(call)
        if path_name_from_expr(&call.func) == "Ok"
            && call.args.len() == 1
            && matches!(call.args.first(), Some(syn::Expr::Call(source))
                if path_name_from_expr(&source.func) == "MathJaxRuntimeScripts::runtime_source"
                    && source.args.is_empty()))
}

#[cfg(test)]
mod tests {
    use super::require_bundled_script;

    #[test]
    fn bundled_script_requires_a_unique_definition() -> Result<(), syn::Error> {
        let source = "fn bundled_script() -> BundledScript { || Ok(MathJaxRuntimeScripts::runtime_source()) }";
        assert!(require_bundled_script(&syn::parse_file(source)?));
        assert!(!require_bundled_script(&syn::parse_file("")?));
        let duplicate = format!("{source} {source}");
        assert!(!require_bundled_script(&syn::parse_file(&duplicate)?));
        Ok(())
    }
}
