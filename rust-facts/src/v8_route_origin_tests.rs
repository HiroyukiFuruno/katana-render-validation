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

#[path = "v8_route_origin_contract_tests.rs"]
mod contract_tests;
