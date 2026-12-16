const ORIGIN_INITIALIZER: &str = concat!(
    "        let origin = v8::ScriptOrigin::new(\n",
    "            scope,\n            origin_name.into(),\n            0,\n            0,\n",
    "            false,\n            0,\n            Some(origin_name.into()),\n            false,\n",
    "            false,\n            false,\n            None,\n        );\n",
);
const ORIGIN_COMPILE: &str = "        v8::Script::compile(scope, source, Some(&origin))";
const REGISTRY_ORIGIN_SOURCE: &str = r#"
pub(crate) struct ScriptCompiler;

impl ScriptCompiler {
    pub(crate) fn compile_with_origin<'scope>(
        scope: &mut v8::PinScope<'scope, '_>,
        source: v8::Local<'scope, v8::String>,
        origin_name: v8::Local<'scope, v8::String>,
    ) -> Option<v8::Local<'scope, v8::Script>> {
        let origin = Self::origin(scope, origin_name);
        v8::Script::compile(scope, source, Some(&origin))
    }

    fn origin<'scope>(
        scope: &mut v8::PinScope<'scope, '_>,
        origin_name: v8::Local<'scope, v8::String>,
    ) -> v8::ScriptOrigin<'scope> {
        v8::ScriptOrigin::new(
            scope,
            origin_name.into(),
            0,
            0,
            false,
            0,
            Some(origin_name.into()),
            false,
            false,
            false,
            None,
        )
    }
}
"#;
const ORIGIN_HELPER_BODY: &str = concat!(
    "        let origin = v8::ScriptOrigin::new(\n",
    "            scope,\n            origin_name.into(),\n            0,\n            0,\n",
    "            false,\n            0,\n            Some(origin_name.into()),\n            false,\n",
    "            false,\n            false,\n            None,\n        );\n",
    "        v8::Script::compile(scope, source, Some(&origin))\n"
);
const ORIGIN_HELPER_SHAPE_CASES: &[(&str, &str, &str)] = &[
    (
        "fn compile_with_origin<'scope>(",
        "fn renamed_compile_with_origin<'scope>(",
        "missing-method:ScriptCompiler::compile_with_origin",
    ),
    (
        ORIGIN_HELPER_BODY,
        "",
        "v8-script-origin-helper:statement-count",
    ),
    (
        "let origin = v8::ScriptOrigin::new(",
        "v8::ScriptOrigin::new(",
        "route-statement:origin",
    ),
    (
        "let origin = v8::ScriptOrigin::new(",
        "let other = v8::ScriptOrigin::new(",
        "route-binding:origin",
    ),
    (
        ORIGIN_INITIALIZER,
        "        let origin;\n",
        "route-initializer:origin",
    ),
    (
        ORIGIN_INITIALIZER,
        "        let origin = origin_name;\n",
        "v8-script-origin-helper:origin",
    ),
    (
        "v8::ScriptOrigin::new(",
        "Some(",
        "v8-script-origin-helper:origin",
    ),
    (
        ORIGIN_COMPILE,
        "        let compiled = v8::Script::compile(scope, source, Some(&origin));",
        "v8-script-origin-helper:compile",
    ),
    (
        ORIGIN_COMPILE,
        "        v8::Script::compile(scope, source, None)",
        "v8-script-origin-helper:compile",
    ),
    (
        ORIGIN_COMPILE,
        "        source",
        "v8-script-origin-helper:compile",
    ),
];

#[test]
fn v8_route_ast_linter_rejects_origin_helper_statement_shapes() -> Result<(), String> {
    let mut sources = crate::v8_route::test_support::actual_sources()?;
    assert_eq!(
        crate::v8_compile::inspect_compiler_helper(&sources, &mut Vec::new()),
        Ok(())
    );
    let root = crate::test_support::repository_root().map_err(|error| error.to_string())?;
    let path = crate::source::RUST_INPUTS[6];
    let text = std::fs::read_to_string(root.join(path)).map_err(|error| error.to_string())?;
    let original = sources.get(path).ok_or("missing V8 source")?.ast.clone();
    for (before, after, expected) in ORIGIN_HELPER_SHAPE_CASES {
        if text.matches(before).count() != 1 {
            return Err(format!(
                "expected a unique V8 AST mutation anchor: {before}"
            ));
        }
        let changed = text.replacen(before, after, 1);
        sources.get_mut(path).ok_or("missing V8 source")?.ast =
            syn::parse_file(&changed).map_err(|error| error.to_string())?;
        assert_eq!(
            crate::v8_compile::inspect_compiler_helper(&sources, &mut Vec::new())
                .err()
                .as_deref(),
            Some(*expected)
        );
        sources.get_mut(path).ok_or("missing V8 source")?.ast = original.clone();
    }
    Ok(())
}

#[test]
fn v8_route_accepts_the_registry_runtime_origin_helper_shape() -> Result<(), String> {
    let mut sources = crate::v8_route::test_support::actual_sources()?;
    let path = crate::source::RUST_INPUTS[6];
    sources.insert(path, crate::source::parsed_source(REGISTRY_ORIGIN_SOURCE)?);

    assert_eq!(
        crate::v8_compile::inspect_compiler_helper(&sources, &mut Vec::new()),
        Ok(())
    );
    Ok(())
}

#[test]
fn v8_route_rejects_registry_origin_helper_mutations() -> Result<(), String> {
    for (before, after, expected) in [
        (
            "let origin = Self::origin(scope, origin_name);",
            "let origin = Self::other(scope, origin_name);",
            "v8-script-origin-helper:origin",
        ),
        (
            "Self::origin(scope, origin_name)",
            "Self::origin(origin_name, scope)",
            "v8-script-origin-helper:origin",
        ),
        (
            "            Some(origin_name.into()),",
            "            Some(other_name.into()),",
            "v8-script-origin-helper:origin",
        ),
        (
            "    fn origin<'scope>(",
            "    pub(crate) fn origin<'scope>(",
            "v8-script-origin-helper:origin",
        ),
        (
            "    fn origin<'scope>(",
            "    #[cfg(test)]\n    fn origin<'scope>(",
            "v8-script-origin-helper:origin",
        ),
    ] {
        let mut sources = crate::v8_route::test_support::actual_sources()?;
        let path = crate::source::RUST_INPUTS[6];
        if REGISTRY_ORIGIN_SOURCE.matches(before).count() != 1 {
            return Err(format!(
                "expected a unique registry source mutation anchor: {before}"
            ));
        }
        let changed = REGISTRY_ORIGIN_SOURCE.replacen(before, after, 1);
        sources.insert(path, crate::source::parsed_source(&changed)?);
        assert_eq!(
            crate::v8_compile::inspect_compiler_helper(&sources, &mut Vec::new())
                .err()
                .as_deref(),
            Some(expected)
        );
    }
    Ok(())
}

#[test]
fn v8_route_rejects_a_different_run_exception_handler() -> Result<(), String> {
    let mut sources = crate::v8_route::test_support::actual_sources()?;
    let root = crate::test_support::repository_root().map_err(|error| error.to_string())?;
    let path = crate::source::RUST_INPUTS[5];
    let text = std::fs::read_to_string(root.join(path)).map_err(|error| error.to_string())?;
    let before = "script.run(scope).ok_or_else(|| exception_message(scope))";
    assert_eq!(text.matches(before).count(), 1);
    let changed = text.replacen(before, "script.run(scope).ok_or_else(|| other(scope))", 1);
    sources
        .get_mut(path)
        .ok_or("missing V8 runtime source")?
        .ast = syn::parse_file(&changed).map_err(|error| error.to_string())?;
    assert_eq!(
        crate::v8_route::inspect_v8_compile(&sources, &mut Vec::new())
            .err()
            .as_deref(),
        Some("v8-compile-order:run")
    );
    Ok(())
}

#[test]
fn v8_compiler_import_accepts_a_non_import_before_it() -> Result<(), String> {
    let mut sources = crate::v8_route::test_support::actual_sources()?;
    let root = crate::test_support::repository_root().map_err(|error| error.to_string())?;
    let path = crate::source::RUST_INPUTS[5];
    let text = std::fs::read_to_string(root.join(path)).map_err(|error| error.to_string())?;
    sources
        .get_mut(path)
        .ok_or("missing V8 runtime source")?
        .ast = syn::parse_file(&format!("const OTHER: () = ();\n{text}"))
        .map_err(|error| error.to_string())?;
    assert_eq!(
        crate::v8_compile::inspect_compiler_helper(&sources, &mut Vec::new()),
        Ok(())
    );
    Ok(())
}
