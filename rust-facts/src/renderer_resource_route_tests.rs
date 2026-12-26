use super::*;

fn module_source(callback: &str) -> syn::File {
    syn::parse_file(&format!(
        "fn bundled_script() -> BundledScript {{ {callback} }}"
    ))
    .expect("synthetic bundled script source parses")
}

fn bundled_call() -> syn::Expr {
    syn::parse_str("crate::markdown::mathjax_renderer::bundled_script()")
        .expect("bundled script call parses")
}

#[test]
fn split_bundled_script_requires_the_runtime_source_callback() {
    let source = module_source("|| Ok(MathJaxRuntimeScripts::runtime_source())");
    assert!(require_split_bundled_script(&source, &bundled_call()));
}

#[test]
fn split_bundled_script_rejects_callback_body_variants() {
    for callback in [
        "|| Ok(other)",
        "|| { Ok(MathJaxRuntimeScripts::runtime_source()) }",
        "|| Ok(OtherRuntimeScripts::runtime_source())",
    ] {
        let source = module_source(callback);
        assert!(!require_split_bundled_script(&source, &bundled_call()));
    }
}
