use super::*;

const RENDER_ROUTE_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "let output = DiagramV8Runtime::render(&scripts)?;\n        match parse_response(&output)? {",
        "let output = DiagramV8Runtime::render(&scripts)?;\n        let _route_contract = &output;\n        match parse_response(&output)? {",
        "read-render-route:statement-count",
    ),
    (
        "MathJaxRuntimeResponse::Error { message } => Err(message),",
        "MathJaxRuntimeResponse::Error { message: other } => Err(other),",
        "read-render-route:response-binding",
    ),
    (
        "MathJaxRuntimeResponse::Svg { svg } => Ok(svg),",
        "MathJaxRuntimeResponse::Svg(svg) => Ok(svg),",
        "read-render-route:response-pattern",
    ),
    (
        "MathJaxRuntimeResponse::Svg { svg } => Ok(svg),",
        "MathJaxRuntimeResponse::Error { svg } => Ok(svg),",
        "read-render-route:response-pattern",
    ),
    (
        "MathJaxRuntimeResponse::Error { message } => Err(message),",
        "MathJaxRuntimeResponse::Error { message } => Err(message),\n            _ => Err(\"unexpected response\".to_string()),",
        "read-render-route:response-arms",
    ),
    (
        "MathJaxRuntimeResponse::Error { message } => Err(message),",
        "",
        "read-render-route:response-arms",
    ),
    (
        "let scripts = MathJaxRuntimeScripts::build(mathjax_source, &request_json);",
        "let scripts = MathJaxRuntimeScripts::build(&request_json, mathjax_source);",
        "read-render-route:argument:mathjax_source",
    ),
    (
        "let output = DiagramV8Runtime::render(&scripts)?;",
        "let output = DiagramV8Runtime::render(&request_json)?;",
        "read-render-route:argument:scripts",
    ),
    (
        "match parse_response(&output)? {\n            MathJaxRuntimeResponse::Svg { svg } => Ok(svg),\n            MathJaxRuntimeResponse::Error { message } => Err(message),\n        }",
        "if output.is_empty() { Ok(String::new()) } else { Err(String::new()) }",
        "read-render-route:response-match",
    ),
];

const REQUEST_JSON_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "request.to_json_value().to_string()",
        "request",
        "read-render-route:request-json",
    ),
    (
        "request.to_json_value().to_string()",
        "(request.to_json_value()).to_string()",
        "read-render-route:request-json",
    ),
    (
        "request.to_json_value().to_string()",
        "other.to_json_value().to_string()",
        "read-render-route:request-json",
    ),
    (
        "request.to_json_value().to_string()",
        "request.to_json_value(other).to_string()",
        "read-render-route:request-json",
    ),
    (
        "request.to_json_value().to_string()",
        "request.to_json_value().to_string(other)",
        "read-render-route:request-json",
    ),
];
#[test]
fn rejects_request_json_from_wrong_receiver_or_call_arguments()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    reject_mutations(
        &fixture,
        RUST_INPUTS[MATHJAX_JS_RUNTIME_INDEX],
        REQUEST_JSON_MUTATIONS,
    )
}

#[test]
fn rejects_render_route_statement_and_response_shape_changes()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = mathjax_fixture()?;
    reject_mutations(
        &fixture,
        RUST_INPUTS[MATHJAX_JS_RUNTIME_INDEX],
        RENDER_ROUTE_MUTATIONS,
    )
}
