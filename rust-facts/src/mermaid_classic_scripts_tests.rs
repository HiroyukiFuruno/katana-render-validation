use super::mermaid_classic_scripts::{self, INPUTS};
use super::test_support::Fixture;
use serde_json::Value;
const SCRIPT_PRODUCER_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "            DiagramRuntimeScript::borrowed(\"mermaid-runtime.min.js\", MERMAID_RUNTIME),",
        "            MERMAID_RUNTIME,",
        "mermaid-scripts:entry",
    ),
    (
        "            DiagramRuntimeScript::borrowed(\"mermaid-zenuml.min.js\", zenuml_bundle),\n",
        "",
        "mermaid-scripts:base-count",
    ),
    (
        "diagram_type == MermaidDiagramType::Zenuml",
        "diagram_type != MermaidDiagramType::Zenuml",
        "mermaid-scripts:forward",
    ),
    (
        "            request_json,\n            diagram_type",
        "            bundle,\n            diagram_type",
        "mermaid-scripts:forward",
    ),
    (
        "if uses_zenuml_runtime {",
        "if false {",
        "mermaid-scripts:zen-branch",
    ),
    (
        "if uses_zenuml_runtime {",
        "if !uses_zenuml_runtime {",
        "mermaid-scripts:zen-branch",
    ),
    (
        "let mut scripts = vec![",
        "return Vec::new();\n        let mut scripts = vec![",
        "mermaid-scripts:body",
    ),
    (
        "\"mermaid-runtime.min.js\", MERMAID_RUNTIME",
        "\"mermaid-runtime.min.js\", ZENUML_RUNTIME",
        "mermaid-scripts:entry-code",
    ),
    (
        "\"mermaid.min.js\", bundle",
        "\"mermaid.min.js\", zenuml_bundle",
        "mermaid-scripts:entry-code",
    ),
    (
        "DiagramRuntimeScript::borrowed(\"mermaid.min.js\", bundle)",
        "DiagramRuntimeScript::owned(\"mermaid.min.js\", bundle)",
        "mermaid-scripts:entry",
    ),
    (
        "\"zenuml-runtime.min.js\",",
        "\"unknown-runtime.min.js\",",
        "mermaid-scripts:entry",
    ),
    (
        "render_script(request_json)",
        "render_script(bundle)",
        "mermaid-scripts:argument",
    ),
    (
        "katanaRunMermaidRuntime({request_json});",
        "katanaRunMermaidRuntime({});",
        "mermaid-scripts:format",
    ),
    (
        "katanaRunMermaidRuntime({request_json});",
        "fakeRuntime({request_json});",
        "mermaid-scripts:format",
    ),
    (
        "format!(\"katanaRunMermaidRuntime({request_json});\")",
        "format!(\"{:?}\", \"katanaRunMermaidRuntime({request_json});\")",
        "mermaid-scripts:format",
    ),
    (
        "env!(\"OUT_DIR\")",
        "env!(\"HOME\")",
        "mermaid-scripts:plugin-env",
    ),
    (
        "../diagram_runtime/generated/mermaid-runtime.min.js",
        "../diagram_runtime/generated/zenuml-runtime.min.js",
        "mermaid-scripts:include-path",
    ),
    (
        "        scripts\n    }",
        "        Vec::new()\n    }",
        "mermaid-scripts:tail",
    ),
];
const LIVE_CALLER_BINDING_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "request.to_json_value().to_string()",
        "request.to_json_value()",
        "read-render-route:request-json",
    ),
    (
        "MermaidRuntimeScripts::build(bundle, &request_json, request.diagram_type)",
        "MermaidRuntimeScripts::build(bundle, &bundle, request.diagram_type)",
        "mermaid-request-route:argument",
    ),
    (
        "DiagramV8Runtime::render(&scripts)",
        "DiagramV8Runtime::render(&other_scripts)",
        "mermaid-request-route:argument",
    ),
    (
        "let scripts = MermaidRuntimeScripts::build",
        "return Err(String::new());\n        let scripts = MermaidRuntimeScripts::build",
        "mermaid-request-route:statement-count",
    ),
    (
        "MermaidRenderRequest::new(source, preset)",
        "MermaidRenderRequest::new({ let source = \"shadow\"; source }, preset)",
        "mermaid-request-route:argument",
    ),
    (
        "let request_json =",
        "let request_json @ shadow =",
        "mermaid-request-route:binding:request_json",
    ),
];
const REALM_CONTEXT_SCOPE_REJECTION: &str = "mermaid-classic-realm:context-scope";
const REALM_LOOP_REJECTION: &str = "mermaid-classic-realm:loop";
const REALM_ALLOCATION_REJECTION: &str = "mermaid-classic-realm:allocation";
const REALM_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "let context_scope = &mut v8::ContextScope::new(handle_scope, context);\n        v8::tc_scope!(let scope, &mut **context_scope);\n        diagram_font_bridge::install(scope)?;",
        "let context_scope = &v8::ContextScope::new(handle_scope, context);\n        v8::tc_scope!(let scope, &mut **context_scope);\n        diagram_font_bridge::install(scope)?;",
        REALM_CONTEXT_SCOPE_REJECTION,
    ),
    (
        "for script in scripts",
        "for script in other_scripts",
        REALM_LOOP_REJECTION,
    ),
    (
        "Self::ensure_initialized();\n\n        let mut isolate = v8::Isolate::new(Default::default());",
        "Self::ensure_initialized();\n\n        let mut isolate = v8::OtherIsolate::new(Default::default());",
        REALM_ALLOCATION_REJECTION,
    ),
];

#[path = "mermaid_classic_script_contract_tests.rs"]
mod script_contract_tests;

#[path = "mermaid_classic_scripts_ast_linter_tests.rs"]
mod ast_linter;
#[path = "mermaid_classic_capture_tests.rs"]
mod capture;
#[path = "mermaid_classic_geometry_bridge_tests.rs"]
mod geometry_bridge;
#[path = "mermaid_classic_resource_tests.rs"]
mod resource;
fn reject_mutations(
    fixture: &Fixture,
    path: &str,
    cases: &[(&str, &str, &str)],
) -> Result<(), Box<dyn std::error::Error>> {
    for (original, replacement, rejection) in cases {
        fixture.replace(path, original, replacement)?;
        fixture.reject(rejection)?;
        fixture.restore(path)?;
        mermaid_classic_scripts::inspect_root(fixture.root())?;
    }
    Ok(())
}
