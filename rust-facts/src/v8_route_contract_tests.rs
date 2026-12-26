use super::*;

#[test]
fn v8_route_ast_linter_rejects_malformed_case_source() {
    assert!(super::test_support::parse_rejections(INVALID_CASE).is_err());
}

#[test]
fn v8_route_ast_linter_rejects_allocation_shape_drift() -> Result<(), String> {
    assert_rejections(
        &super::test_support::actual_evaluate_block()?,
        ALLOCATION_CASES,
    )
}

#[test]
fn v8_route_ast_linter_rejects_execution_shape_drift() -> Result<(), String> {
    assert_rejections(
        &super::test_support::actual_evaluate_block()?,
        EXECUTION_CASES,
    )
}

#[test]
fn v8_route_ast_linter_accepts_parenthesized_adapter() -> Result<(), String> {
    let mut block = super::test_support::actual_evaluate_block()?;
    block.stmts[COMPILE_STATEMENT_INDEX] = syn::parse_quote!(
        let script = (ScriptCompiler::compile_with_origin(scope, source, origin_name)
            .ok_or_else(|| exception_message(scope)))?;
    );
    assert_eq!(require_compile(&block), Ok(()));
    Ok(())
}

#[test]
fn v8_route_ast_linter_reports_missing_source_function() -> Result<(), String> {
    let mut sources = super::test_support::actual_sources()?;
    let runtime = sources
        .get_mut(RUST_INPUTS[DIAGRAM_JS_RUNTIME_INPUT_INDEX])
        .ok_or("missing real V8 source")?;
    runtime.ast.items.retain(
        |item| !matches!(item, syn::Item::Fn(function) if function.sig.ident == "evaluate"),
    );
    assert_eq!(
        super::inspect_v8_compile(&sources, &mut Vec::new())
            .err()
            .as_deref(),
        Some("missing-function:evaluate")
    );
    Ok(())
}

#[test]
fn v8_route_ast_linter_reports_source_constant_drift() -> Result<(), String> {
    let mut sources = super::test_support::actual_sources()?;
    let runtime = sources
        .get_mut(RUST_INPUTS[DIAGRAM_JS_RUNTIME_INPUT_INDEX])
        .ok_or("missing real V8 source")?;
    let constant = runtime
        .ast
        .items
        .iter_mut()
        .find_map(|item| match item {
            syn::Item::Const(item) if item.ident == "SOURCE_ALLOC_ERR" => Some(item),
            _ => None,
        })
        .ok_or("missing source allocation error constant")?;
    constant.expr = syn::parse_quote!("wrong allocation error");
    assert_eq!(
        super::inspect_v8_compile(&sources, &mut Vec::new())
            .err()
            .as_deref(),
        Some("v8-compile-order:allocation-error")
    );
    Ok(())
}
