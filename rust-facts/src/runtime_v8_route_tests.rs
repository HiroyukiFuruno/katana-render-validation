use super::test_support::Fixture;
use super::{RUST_INPUTS, mathjax_fixture};
use std::path::Path;

const MATHJAX_RUNTIME_PATH_RESOLVER_INDEX: usize = 3;
const DIAGRAM_JS_RUNTIME_INDEX: usize = 5;
const V8_SCRIPT_ORIGIN_HELPER_INDEX: usize = 6;
const LIB_MODULE_REGISTRATION_INDEX: usize = 7;
#[path = "runtime_v8_route_loaded_tests.rs"]
mod loaded_tests;
#[path = "runtime_resolver_lookup_mutations_tests.rs"]
mod lookup_mutations;
#[path = "runtime_v8_route_plantuml_tests.rs"]
mod plantuml_tests;

const RESOLVER_SHAPE_MUTATIONS: &[(&str, &str, &str)] = &[
    (
        "if let Some(path) = runtime_path {\n            return Ok(path);\n        }",
        "match runtime_path {\n            Some(path) => return Ok(path),\n            None => {}\n        }",
        "runtime-path-resolver:early-return",
    ),
    (
        "if let Some(path) = runtime_path {\n            return Ok(path);\n        }",
        "if runtime_path.is_some() { return Ok(PathBuf::new()); }",
        "runtime-path-resolver:early-return",
    ),
    (
        "match kind {",
        "let _extra = (); match kind {",
        "runtime-path-resolver:statement-count",
    ),
    (
        "|path| {",
        "|path, other| {",
        "runtime-path-resolver:plantuml-closure",
    ),
    (
        "DiagramKind::Mermaid => MermaidBinaryOps::resolve_mermaid_js(),",
        "DiagramKind::Mermaid => DrawioRendererOps::resolve_drawio_js(),",
        "runtime-path-resolver:arm:DiagramKind::Mermaid",
    ),
    (
        "return Ok(path);",
        "return Ok(PathBuf::new());",
        "runtime-path-resolver:early-return",
    ),
    (
        "            DiagramKind::PlantUml => Ok(plantuml_cache_dir\n                .map_or_else(PlantUmlRendererOps::default_jar_path, |path| {\n                    PlantUmlRendererOps::default_jar_path_for_cache_dir(&path)\n                })),\n",
        "",
        "runtime-path-resolver:dispatch-shape",
    ),
    (
        "            DiagramKind::MathJax => MathJaxRendererOps::resolve_mathjax_js(),\n",
        "            DiagramKind::MathJax => MathJaxRendererOps::resolve_mathjax_js(),\n            DiagramKind::Mermaid => MermaidBinaryOps::resolve_mermaid_js(),\n",
        "runtime-path-resolver:dispatch-shape",
    ),
    (
        "map_err(RenderError::RuntimeResolution)",
        "map_err()",
        "runtime-path-resolver:map-err",
    ),
    (
        "map_err(RenderError::RuntimeResolution)",
        "map_err(RenderError::RuntimeResolution, ForgedError::RuntimeResolution)",
        "runtime-path-resolver:map-err",
    ),
    (
        ".map_err(RenderError::RuntimeResolution)",
        "",
        "runtime-path-resolver:dispatch",
    ),
    (
        "map_err(RenderError::RuntimeResolution)",
        "map(RenderError::RuntimeResolution)",
        "runtime-path-resolver:map-err",
    ),
    (
        "DiagramKind::PlantUml => Ok(plantuml_cache_dir",
        "DiagramKind::PlantUml => Some(plantuml_cache_dir",
        "runtime-path-resolver:plantuml-arm",
    ),
    (
        "DiagramKind::PlantUml => Ok(plantuml_cache_dir",
        "DiagramKind::MathJax => Ok(plantuml_cache_dir",
        "runtime-path-resolver:arm:DiagramKind::PlantUml",
    ),
];

pub(super) fn reject_runtime_resolver_changes(
    fixture: &Fixture,
    repository: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    loaded_tests::reject_loaded_mutations(fixture)?;
    lookup_mutations::reject_changes(fixture, repository)?;
    reject_resolver_arm_and_dispatch(fixture, repository)?;
    reject_resolver_error_and_early_return(fixture, repository)
}

fn reject_resolver_arm_and_dispatch(
    fixture: &Fixture,
    repository: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let resolver = RUST_INPUTS[MATHJAX_RUNTIME_PATH_RESOLVER_INDEX];
    let original = repository.join(resolver);
    plantuml_tests::replace_legacy_resolver(
        fixture,
        resolver,
        "DiagramKind::MathJax => MathJaxRendererOps::resolve_mathjax_js(),",
        "DiagramKind::MathJax => FakeMathJaxOps::resolve_mathjax_js(),",
    )?;
    fixture.reject("runtime-path-resolver:arm:DiagramKind::MathJax")?;
    fixture.restore_from(resolver, &original)?;

    plantuml_tests::replace_legacy_resolver(
        fixture,
        resolver,
        "match kind {",
        "match runtime_path {",
    )?;
    fixture.reject("runtime-path-resolver:dispatch-shape")?;
    fixture.restore_from(resolver, &original)?;

    plantuml_tests::reject_mutations(fixture, resolver, &original)
}

fn reject_resolver_error_and_early_return(
    fixture: &Fixture,
    repository: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let resolver = RUST_INPUTS[MATHJAX_RUNTIME_PATH_RESOLVER_INDEX];
    let original = repository.join(resolver);
    plantuml_tests::replace_legacy_resolver(
        fixture,
        resolver,
        "map_err(RenderError::RuntimeResolution)",
        "map_err(ForgedError::RuntimeResolution)",
    )?;
    fixture.reject("runtime-path-resolver:map-err")?;
    fixture.restore_from(resolver, &original)?;

    plantuml_tests::replace_legacy_resolver(
        fixture,
        resolver,
        "if let Some(path) = runtime_path {",
        "if let Some(path) = None {",
    )?;
    fixture.reject("runtime-path-resolver:early-return")?;
    fixture.restore_from(resolver, &original)?;

    reject_resolver_shape_mutations(fixture, resolver, &original)
}

fn reject_resolver_shape_mutations(
    fixture: &Fixture,
    resolver: &str,
    original: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let source = std::fs::read_to_string(original)?;
    let source = source
        .split_once("pub fn resolve_with_plantuml_cache_dir")
        .ok_or("missing legacy resolver")?
        .1
        .split_once("#[cfg(test)]")
        .ok_or("missing test boundary")?
        .0;
    for (before, after, expected) in RESOLVER_SHAPE_MUTATIONS {
        assert_eq!(
            source.matches(*before).count(),
            1,
            "ambiguous mutation: {before}"
        );
        plantuml_tests::replace_legacy_resolver(fixture, resolver, before, after)?;
        fixture.reject(expected).map_err(|error| {
            format!("resolver mutation {before:?} -> {after:?} ({expected}): {error}")
        })?;
        fixture.restore_from(resolver, original)?;
    }
    loaded_tests::reject_non_match_dispatch_receiver(fixture, resolver, original)?;
    Ok(())
}

#[path = "runtime_v8_route_v8_tests.rs"]
mod v8_tests;

pub(super) fn reject_v8_and_registration_changes(
    fixture: &Fixture,
    repository: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    v8_tests::reject_v8_and_registration_changes(fixture, repository)
}
