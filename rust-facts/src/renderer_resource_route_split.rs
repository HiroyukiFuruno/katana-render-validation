use crate::source::{find_free_function, path_name, path_name_from_expr};

pub(super) fn require_bundled_script(file: &syn::File) -> bool {
    if !bundled_methods(file).is_empty() {
        return false;
    }
    let Some(function) = find_free_function(file, "bundled_script") else {
        return false;
    };
    require_bundled_definition(&function.sig, &function.block)
}

pub(super) fn require_bundled_method(file: &syn::File) -> bool {
    if file
        .items
        .iter()
        .any(|item| matches!(item, syn::Item::Fn(f) if f.sig.ident == "bundled_script"))
    {
        return false;
    }
    let methods = bundled_methods(file);
    let [function] = methods.as_slice() else {
        return false;
    };
    require_bundled_definition(&function.sig, &function.block)
}

fn bundled_methods(file: &syn::File) -> Vec<&syn::ImplItemFn> {
    crate::ast_lookup::matching_methods(file, "MathJaxRendererOps", None, "bundled_script")
}

fn require_bundled_definition(signature: &syn::Signature, block: &syn::Block) -> bool {
    let syn::ReturnType::Type(_, output) = &signature.output else {
        return false;
    };
    let syn::Type::Path(output) = output.as_ref() else {
        return false;
    };
    if !signature.inputs.is_empty() || path_name(&output.path) != "BundledScript" {
        return false;
    }
    let [syn::Stmt::Expr(syn::Expr::Closure(callback), None)] = block.stmts.as_slice() else {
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

    #[test]
    fn bundled_method_requires_the_renderer_owner() -> Result<(), syn::Error> {
        let source = syn::parse_file(
            "impl MathJaxRendererOps { fn bundled_script() -> BundledScript { || Ok(MathJaxRuntimeScripts::runtime_source()) } }",
        )?;
        assert!(super::require_bundled_method(&source));
        assert!(!require_bundled_script(&source));
        let mut repeated = source.clone();
        repeated.items.extend(source.items);
        assert!(!super::require_bundled_method(&repeated));
        Ok(())
    }
}
